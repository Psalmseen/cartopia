"""Releasing escrow to sellers through Paystack transfers (plan §5.11)."""

import logging
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models import (
    FulfilmentStatus,
    LedgerType,
    Payout,
    PayoutAccount,
    PayoutStatus,
    SellerOrder,
    SellerProfile,
)
from app.services import ledger, order_service, paystack
from app.services.platform import Outbox, audit, naira

logger = logging.getLogger("cartopia.payouts")

OTP_MESSAGE = "Paystack asked for a one-time code. Turn off transfer OTP in the Paystack dashboard."


def new_reference() -> str:
    return f"ctpo-{uuid4().hex}"  # Paystack: 16-50 lowercase letters, digits, - or _


async def complete(session: AsyncSession, so: SellerOrder, outbox: Outbox) -> Payout:
    """The return window closed with nothing open: the held money becomes a payout."""
    if so.status != FulfilmentStatus.DELIVERED or so.not_received_at:
        raise order_service.OrderError("This order isn't ready to be completed")
    order_service.set_status(session, so, FulfilmentStatus.COMPLETED, None)
    so.completed_at = datetime.now(UTC)
    amount = await ledger.balance(session, so.id)
    account = await session.get(PayoutAccount, so.seller_id)
    payout = Payout(
        seller_order_id=so.id,
        seller_id=so.seller_id,
        amount=max(0, amount),
        reference=new_reference(),
        status=PayoutStatus.PENDING if account else PayoutStatus.AWAITING_ACCOUNT,
    )
    session.add(payout)
    if not account:
        await outbox.add(
            session,
            so.seller.user_id,
            "payout_account",
            "Add your bank account to get paid",
            f"{naira(payout.amount)} from {so.number} is waiting for you.",
            "/seller/payouts",
            group_key="payout-account",
        )
    return payout


async def _lock(session: AsyncSession, **where) -> Payout | None:
    return await session.scalar(
        select(Payout)
        .filter_by(**where)
        .options(selectinload(Payout.seller_order), selectinload(Payout.seller))
        .with_for_update(of=Payout)
        .execution_options(populate_existing=True)
    )


async def _succeed(session, payout: Payout, outbox: Outbox) -> None:
    if payout.status == PayoutStatus.SUCCESS:
        return
    audit(session, "payout", payout.id, payout.status.value, "success", None, payout.reference)
    payout.status = PayoutStatus.SUCCESS
    payout.paid_at = datetime.now(UTC)
    payout.failure_reason = None
    await ledger.record(
        session, payout.seller_order, LedgerType.PAYOUT, -payout.amount, payout.reference
    )
    await outbox.add(
        session,
        payout.seller.user_id,
        "payout_sent",
        f"{naira(payout.amount)} sent to your bank",
        f"Payout for {payout.seller_order.number}.",
        "/seller/payouts",
        group_key=f"payout:{payout.id}",
    )


async def _fail(session, payout: Payout, reason: str, outbox: Outbox) -> None:
    audit(session, "payout", payout.id, payout.status.value, "failed", None, reason)
    payout.status = PayoutStatus.FAILED
    payout.failure_reason = reason[:300]
    await order_service._notify_admins(
        session,
        outbox,
        "Payout failed",
        f"{payout.seller_order.number}: {reason}",
        f"attention:{payout.id}",
    )


async def _apply(session, payout: Payout, state: str | None, outbox: Outbox) -> None:
    if state == "success":
        await _succeed(session, payout, outbox)
    elif state in ("failed", "reversed", "rejected", "abandoned", "blocked"):
        await _fail(session, payout, f"The bank transfer {state}", outbox)
    elif state == "otp":
        await _fail(session, payout, OTP_MESSAGE, outbox)
    else:
        payout.status = PayoutStatus.PROCESSING


async def process(session: AsyncSession, payout_id: UUID) -> None:
    """Send one pending payout. The same reference is used for every try of this transfer, and an
    unknown outcome is looked up before anything is sent again."""
    payout = await _lock(session, id=payout_id)
    if payout is None or payout.status != PayoutStatus.PENDING:
        await session.rollback()
        return
    outbox = Outbox()
    account = await session.get(PayoutAccount, payout.seller_id)
    if payout.amount == 0:
        await _succeed(session, payout, outbox)
    elif account is None:
        payout.status = PayoutStatus.AWAITING_ACCOUNT
    else:
        try:
            existing = await paystack.find_transfer(payout.reference) if payout.attempts else None
            if existing:
                await _apply(session, payout, existing.get("status"), outbox)
            else:
                payout.recipient_code = account.recipient_code
                payout.attempts += 1
                payout.status = PayoutStatus.PROCESSING
                await session.commit()  # record the intent before money moves
                payout = await _lock(session, id=payout_id)
                if payout.status != PayoutStatus.PROCESSING:
                    return
                result = await paystack.transfer(
                    payout.amount,
                    payout.recipient_code,
                    payout.reference,
                    f"Cartopia {payout.seller_order.number}",
                )
                await _apply(session, payout, result.get("status"), outbox)
        except paystack.PaymentError as e:
            if e.ambiguous:  # may or may not have gone: the reconcile job will find out
                payout.failure_reason = str(e)[:300]
            else:
                await _fail(session, payout, str(e), outbox)
    await session.commit()
    await outbox.send()


async def reconcile(session: AsyncSession, older_than: timedelta = timedelta(minutes=10)) -> int:
    """Resolve transfers stuck in processing (missed webhook, crash or timeout)."""
    cutoff = datetime.now(UTC) - older_than
    ids = list(
        await session.scalars(
            select(Payout.id).where(
                Payout.status == PayoutStatus.PROCESSING, Payout.updated_at <= cutoff
            )
        )
    )
    for payout_id in ids:
        payout = await _lock(session, id=payout_id)
        if payout is None or payout.status != PayoutStatus.PROCESSING:
            await session.rollback()
            continue
        outbox = Outbox()
        try:
            found = await paystack.find_transfer(payout.reference)
        except paystack.PaymentError:
            await session.rollback()
            continue
        if found is None:  # never reached the provider: safe to send, with the same reference
            payout.status = PayoutStatus.PENDING
        else:
            await _apply(session, payout, found.get("status"), outbox)
        await session.commit()
        await outbox.send()
    return len(ids)


async def transfer_event(session: AsyncSession, event: str, data: dict) -> None:
    """transfer.success / transfer.failed / transfer.reversed webhooks."""
    payout = await _lock(session, reference=str(data.get("reference") or ""))
    if payout is None:
        return
    outbox = Outbox()
    if event == "transfer.success":
        await _succeed(session, payout, outbox)
    elif payout.status == PayoutStatus.SUCCESS:
        if event == "transfer.reversed":  # the bank sent it back: we hold the money again
            await ledger.record(
                session,
                payout.seller_order,
                LedgerType.PAYOUT_REVERSAL,
                payout.amount,
                payout.reference,
            )
            await _fail(session, payout, "The bank reversed this transfer", outbox)
    elif payout.status != PayoutStatus.FAILED:
        await _fail(session, payout, f"The bank transfer {event.split('.')[1]}", outbox)
    await session.commit()
    await outbox.send()


async def retry(session: AsyncSession, payout_id: UUID, admin_id: UUID) -> Payout:
    """Admin retry of a failed payout. Checks the old transfer first; only a confirmed failure
    gets a fresh reference."""
    payout = await _lock(session, id=payout_id)
    if payout is None:
        raise order_service.OrderError("Payout not found", 404)
    if payout.status != PayoutStatus.FAILED:
        raise order_service.OrderError("Only failed payouts can be retried")
    outbox = Outbox()
    found = await paystack.find_transfer(payout.reference)
    reversed_here = payout.paid_at is not None
    if found and found.get("status") == "success" and not reversed_here:
        await _succeed(session, payout, outbox)
    elif found and found.get("status") in ("pending", "received", "queued"):
        payout.status = PayoutStatus.PROCESSING
    else:
        if found is not None:  # the reference is used up
            payout.reference = new_reference()
            payout.attempts = 0
        account = await session.get(PayoutAccount, payout.seller_id)
        audit(session, "payout", payout.id, "failed", "pending", admin_id, "retry")
        payout.status = PayoutStatus.PENDING if account else PayoutStatus.AWAITING_ACCOUNT
        payout.failure_reason = None
        payout.paid_at = None
    await session.commit()
    await outbox.send()
    return payout


async def save_account(
    session: AsyncSession, seller: SellerProfile, bank_code: str, account_number: str
) -> PayoutAccount:
    """Verify the account with the provider, then store only what's needed to pay it."""
    banks = {b["code"]: b["name"] for b in await paystack.banks()}
    if bank_code not in banks:
        raise order_service.OrderError("Choose a bank from the list", 422)
    name = await paystack.resolve_account(account_number, bank_code)
    recipient = await paystack.create_recipient(name, account_number, bank_code)
    account = await session.get(PayoutAccount, seller.id)
    if account is None:
        account = PayoutAccount(seller_id=seller.id)
        session.add(account)
    account.bank_code = bank_code
    account.bank_name = banks[bank_code]
    account.account_name = name
    account.account_last4 = account_number[-4:]
    account.recipient_code = recipient
    await session.execute(
        update(Payout)
        .where(Payout.seller_id == seller.id, Payout.status == PayoutStatus.AWAITING_ACCOUNT)
        .values(status=PayoutStatus.PENDING)
    )
    return account
