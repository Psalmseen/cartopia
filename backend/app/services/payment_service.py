"""Starting and confirming payments, webhooks and refunds (plan §5.11)."""

import logging
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import queue
from app.core.config import settings
from app.models import (
    Order,
    OrderStatus,
    Payment,
    PaymentPurpose,
    PaymentStatus,
    QuoteStatus,
    Refund,
    RefundStatus,
    User,
)
from app.services import order_service, paystack, quote_service, stock
from app.services.errors import OrderError
from app.services.platform import Outbox, audit, naira, notify_admins

logger = logging.getLogger("cartopia.payments")

MAX_REFUND_ATTEMPTS = 5


async def start(
    session: AsyncSession,
    payment: Payment,
    buyer: User,
    order: Order,
    return_base: str | None = None,
) -> str:
    """Create the checkout page for a committed, pending payment. `return_base` is where the
    buyer comes back to afterwards (a store's own address, or the marketplace by default)."""
    url = await paystack.initialize(
        buyer.email,
        payment.amount,
        payment.reference,
        f"{return_base or settings.frontend_url}/checkout/success",
        {"order": order.reference},
    )
    payment.authorization_url = url
    await session.commit()
    return url


async def confirm(session: AsyncSession, reference: str) -> Payment | None:
    """Settle a payment from what the provider says (never from the browser or the webhook body).
    Safe to call any number of times, from the redirect, the webhook and the reconcile job."""
    payment = await session.scalar(select(Payment).where(Payment.reference == reference))
    if payment is None or payment.status in (PaymentStatus.SUCCESS, PaymentStatus.MISMATCH):
        return payment
    data = await paystack.verify(reference)

    order = await order_service.load_order(session, payment.order_id, lock=True)
    await session.refresh(payment)
    if payment.status in (PaymentStatus.SUCCESS, PaymentStatus.MISMATCH):
        await session.commit()
        return payment

    status = data.get("status")
    if status != "success":
        if status in ("failed", "reversed"):
            payment.status = PaymentStatus.FAILED
        await session.commit()  # "abandoned"/"pending": the buyer may still pay
        return payment

    outbox = Outbox()
    payment.provider_id = str(data.get("id") or "") or None
    payment.channel = data.get("channel")
    if data.get("amount") != payment.amount or data.get("currency") != settings.currency:
        payment.status = PaymentStatus.MISMATCH
        audit(session, "payment", payment.id, "pending", "mismatch", None,
              f"{data.get('amount')} {data.get('currency')}")  # fmt: skip
        await notify_admins(
            session,
            outbox,
            "Payment amount mismatch",
            f"{order.reference}: expected {naira(payment.amount)}. Check it before refunding.",
            f"attention:{payment.id}",
        )
    else:
        payment.status = PaymentStatus.SUCCESS
        payment.paid_at = datetime.now(UTC)
        audit(session, "payment", payment.id, "pending", "success")
        if payment.purpose == PaymentPurpose.BALANCE:
            so = order.seller_orders[0]
            if order.status == OrderStatus.PAID and order_service.owes_balance(so):
                await order_service.mark_balance_paid(session, order, payment, outbox)
            else:
                await _refund_whole(
                    session, order, payment, "This balance was no longer due", outbox
                )
        elif order.status == OrderStatus.PENDING_PAYMENT:
            await order_service.mark_paid(session, order, payment, outbox)
        elif order.status == OrderStatus.CANCELLED:
            await _late_payment(session, order, payment, outbox)
        else:  # a second payment for an order that's already paid
            await _refund_whole(session, order, payment, "Duplicate payment", outbox)
    await session.commit()
    await outbox.send()
    await queue.enqueue("process_refunds")
    return payment


async def _late_payment(session, order: Order, payment: Payment, outbox: Outbox) -> None:
    """Money arrived after the order expired: honour it if the goods are still there."""
    if order.quote_id is not None:
        quote = await quote_service.lock(session, order.quote_id)
        if quote.status == QuoteStatus.ACTIVE:  # the quote is still holding the units
            await order_service.mark_paid(session, order, payment, outbox)
            return
        # A pre-order price that lapsed, or a quote now being paid another way, is over.
        lapsed = quote.status in (QuoteStatus.EXPIRED, QuoteStatus.CANCELLED)
        if quote.preorder or not lapsed:
            await _refund_whole(session, order, payment, "Paid after the quote ended", outbox)
            return
    lines = [(i.variant_id, i.quantity, i.title) for so in order.seller_orders for i in so.items]
    if all(variant_id for variant_id, _, _ in lines):
        savepoint = await session.begin_nested()
        try:
            await stock.reserve(session, lines)
        except OrderError:
            await savepoint.rollback()
        else:
            await savepoint.commit()
            await order_service.mark_paid(session, order, payment, outbox)
            return
    await _refund_whole(session, order, payment, "Paid after the order expired", outbox)


async def _refund_whole(session, order: Order, payment: Payment, reason: str, outbox) -> None:
    session.add(Refund(payment_id=payment.id, amount=payment.amount, reason=reason))
    await outbox.add(
        session,
        order.buyer_id,
        "refund",
        f"Refunding {naira(payment.amount)}",
        f"{reason}. The money goes back to your original payment method.",
        f"/account/orders/{order.id}",
        group_key=f"refund:{payment.id}",
    )


# ---------- refunds ----------


async def _lock_refund(session: AsyncSession, refund_id: UUID, skip: bool = False):
    return await session.scalar(
        select(Refund)
        .where(Refund.id == refund_id)
        .with_for_update(skip_locked=skip)
        .execution_options(populate_existing=True)
    )


async def _find_at_provider(session: AsyncSession, refund: Refund, payment: Payment) -> dict | None:
    """This refund as the provider knows it, if an earlier attempt reached them."""
    claimed = set(
        await session.scalars(
            select(Refund.provider_id).where(
                Refund.provider_id.is_not(None), Refund.id != refund.id
            )
        )
    )
    for found in await paystack.list_refunds(payment.provider_id):
        if found.get("status") == "failed":
            continue
        found_id = str(found.get("id"))
        if found_id == refund.provider_id or (
            refund.provider_id is None
            and found.get("amount") == refund.amount
            and found_id not in claimed
        ):
            return found
    return None


async def process_refund(session: AsyncSession, refund_id: UUID) -> None:
    """Send one queued refund to the provider, without ever sending it twice: it's claimed
    (status `processing`) before the call, and looked up before any second attempt."""
    refund = await _lock_refund(session, refund_id, skip=True)
    if refund is None or refund.status != RefundStatus.QUEUED:
        await session.rollback()
        return
    payment = await session.get(Payment, refund.payment_id)
    try:
        if refund.attempts and (found := await _find_at_provider(session, refund, payment)):
            _apply_refund(refund, found)
            await session.commit()
            return
        refund.attempts += 1
        refund.status = RefundStatus.PROCESSING
        await session.commit()
        result = await paystack.create_refund(payment.reference, refund.amount, refund.reason)
    except paystack.PaymentError as e:
        refund = await _lock_refund(session, refund_id)
        if refund.status != RefundStatus.PROCESSED:
            refund.last_error = str(e)[:300]
            if e.ambiguous and refund.attempts < MAX_REFUND_ATTEMPTS:
                refund.status = RefundStatus.QUEUED  # try again later, after looking it up
            else:
                refund.status = RefundStatus.FAILED
                audit(session, "refund", refund.id, "processing", "failed", None, str(e))
        await session.commit()
        return
    refund = await _lock_refund(session, refund_id)
    refund.provider_id = str(result.get("id") or "") or refund.provider_id
    refund.last_error = None
    await session.commit()


async def reconcile_refunds(
    session: AsyncSession, older_than: timedelta = timedelta(minutes=10)
) -> None:
    """Resolve refunds stuck in processing (missed webhook or a crash mid-request)."""
    cutoff = datetime.now(UTC) - older_than
    ids = list(
        await session.scalars(
            select(Refund.id).where(
                Refund.status == RefundStatus.PROCESSING, Refund.updated_at <= cutoff
            )
        )
    )
    for refund_id in ids:
        refund = await _lock_refund(session, refund_id, skip=True)
        if refund is None or refund.status != RefundStatus.PROCESSING:
            await session.rollback()
            continue
        payment = await session.get(Payment, refund.payment_id)
        try:
            found = await _find_at_provider(session, refund, payment)
        except paystack.PaymentError:
            await session.rollback()
            continue
        if found:
            _apply_refund(refund, found)
        elif refund.provider_id is None:  # never arrived
            refund.status = RefundStatus.QUEUED
        await session.commit()


def _apply_refund(refund: Refund, data: dict) -> None:
    refund.provider_id = str(data.get("id") or "") or refund.provider_id
    state = data.get("status")
    if state == "processed":
        refund.status = RefundStatus.PROCESSED
    elif state == "failed":
        refund.status = RefundStatus.FAILED
    else:
        refund.status = RefundStatus.PROCESSING


async def refund_event(session: AsyncSession, event: str, data: dict) -> None:
    """refund.processed / refund.failed webhooks."""
    reference = data.get("transaction_reference")
    payment = await session.scalar(select(Payment).where(Payment.reference == reference))
    if payment is None:
        return
    refunds = list(
        await session.scalars(
            select(Refund).where(Refund.payment_id == payment.id).with_for_update()
        )
    )
    provider_id = str(data.get("id") or "")
    match = next((r for r in refunds if provider_id and r.provider_id == provider_id), None)
    if match is None:  # not every event carries the id: match on the amount
        amount = int(data.get("amount") or 0)
        match = next(
            (
                r
                for r in refunds
                if r.amount == amount and r.status in (RefundStatus.PROCESSING, RefundStatus.QUEUED)
            ),
            None,
        )
    if match is None or match.status == RefundStatus.PROCESSED:
        return
    new = RefundStatus.PROCESSED if event == "refund.processed" else RefundStatus.FAILED
    audit(session, "refund", match.id, match.status.value, new.value)
    match.status = new
    await session.commit()
