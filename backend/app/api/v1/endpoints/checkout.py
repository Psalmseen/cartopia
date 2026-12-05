"""Checkout, payment status and the Paystack webhook (plan §5.11)."""

import json
import logging
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, status
from sqlalchemy import select

from app.api.deps import CurrentUser, SessionDep, checkout_return_base
from app.core.rate_limit import enforce_rate_limit
from app.models import Order, OrderStatus, Payment, PaymentStatus
from app.schemas.commerce import CheckoutIn, CheckoutOut, PaymentStatusOut
from app.services import (
    order_service,
    payment_service,
    payout_service,
    paystack,
    pilot,
    subscription_service,
)
from app.services.platform import Outbox

logger = logging.getLogger("cartopia.checkout")
router = APIRouter(tags=["checkout"])


def _unavailable(e: paystack.PaymentError) -> HTTPException:
    return HTTPException(status.HTTP_502_BAD_GATEWAY, f"Payment couldn't start. {e}")


async def require_checkout_open(session) -> None:
    """An admin can pause new checkouts; orders already started can still be paid."""
    if await pilot.flag(session, "checkout_paused"):
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Checkout is paused for a short while. Please try again soon.",
        )


def require_payments() -> None:
    if not paystack.configured():
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "Payments aren't set up on this server yet."
        )


@router.post("/checkout", response_model=CheckoutOut, status_code=201)
async def checkout(body: CheckoutIn, request: Request, user: CurrentUser, session: SessionDep):
    """Create an order from the cart, hold its stock and open the payment page."""
    await enforce_rate_limit(request, "checkout", str(user.id), 10)
    require_payments()
    await require_checkout_open(session)
    outbox = Outbox()
    try:
        order, payment = await order_service.create_order(
            session, user, body.address_id, body.expected_total, body.store_slug, outbox
        )
    except order_service.OrderError as e:
        raise HTTPException(e.status, e.detail) from None
    return await open_payment(session, user, order, payment, outbox, checkout_return_base(request))


async def open_payment(
    session,
    user,
    order: Order,
    payment: Payment,
    outbox: Outbox,
    return_base: str | None = None,
) -> CheckoutOut:
    """Save a new order, then open its payment page."""
    order_id, reference = order.id, order.reference
    await session.commit()
    await outbox.send()
    try:
        url = await payment_service.start(session, payment, user, order, return_base)
    except paystack.PaymentError as e:
        # No payment page: release what the order was holding straight away.
        order = await order_service.load_order(session, order_id, lock=True)
        outbox = Outbox()
        if order.status == OrderStatus.PENDING_PAYMENT:
            await order_service.cancel_unpaid(
                session, order, None, "Payment couldn't start", outbox
            )
        await session.commit()
        await outbox.send()
        raise _unavailable(e) from None
    return CheckoutOut(order_id=order_id, reference=reference, payment_url=url)


@router.post("/me/orders/{order_id}/pay", response_model=CheckoutOut)
async def pay_again(order_id: UUID, request: Request, user: CurrentUser, session: SessionDep):
    """A fresh payment page for an unpaid order that hasn't expired."""
    await enforce_rate_limit(request, "checkout", str(user.id), 10)
    owner = await session.scalar(select(Order.buyer_id).where(Order.id == order_id))
    if owner != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Order not found")
    order = await order_service.load_order(session, order_id, lock=True)
    if order.status != OrderStatus.PENDING_PAYMENT or order.expires_at <= order_service.now():
        raise HTTPException(status.HTTP_409_CONFLICT, "This order can no longer be paid")
    payment = order_service.new_payment(order)
    session.add(payment)
    await session.commit()
    try:
        url = await payment_service.start(
            session, payment, user, order, checkout_return_base(request)
        )
    except paystack.PaymentError as e:
        raise _unavailable(e) from None
    return CheckoutOut(order_id=order.id, reference=order.reference, payment_url=url)


@router.post("/me/orders/{order_id}/pay-balance", response_model=CheckoutOut)
async def pay_balance(order_id: UUID, request: Request, user: CurrentUser, session: SessionDep):
    """The second instalment."""
    await enforce_rate_limit(request, "checkout", str(user.id), 10)
    require_payments()
    owner = await session.scalar(select(Order.buyer_id).where(Order.id == order_id))
    if owner != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Order not found")
    order = await order_service.load_order(session, order_id, lock=True)
    try:
        payment = order_service.balance_payment(order)
    except order_service.OrderError as e:
        raise HTTPException(e.status, e.detail) from None
    session.add(payment)
    await session.commit()
    try:
        url = await payment_service.start(
            session, payment, user, order, checkout_return_base(request)
        )
    except paystack.PaymentError as e:
        raise _unavailable(e) from None
    return CheckoutOut(order_id=order.id, reference=order.reference, payment_url=url)


@router.get("/payments/{reference}", response_model=PaymentStatusOut)
async def payment_status(reference: str, request: Request, user: CurrentUser, session: SessionDep):
    """Called when the buyer returns from the payment page: confirms with the provider."""
    await enforce_rate_limit(request, "payment-status", str(user.id), 60)
    payment = await session.scalar(
        select(Payment)
        .join(Order, Order.id == Payment.order_id)
        .where(Payment.reference == reference, Order.buyer_id == user.id)
    )
    if payment is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Payment not found")
    if payment.status == PaymentStatus.PENDING:
        try:
            await payment_service.confirm(session, reference)
        except paystack.PaymentError as e:
            logger.warning("Verify failed for %s: %s", reference, e)
            await session.rollback()
    payment = await session.scalar(
        select(Payment)
        .where(Payment.reference == reference)
        .execution_options(populate_existing=True)
    )
    order = await session.get(Order, payment.order_id, populate_existing=True)
    return PaymentStatusOut(
        reference=reference,
        status=payment.status.value,
        order_id=order.id,
        order_reference=order.reference,
        order_status=order.status,
        purpose=payment.purpose,
        store_slug=order.store_slug,
    )


@router.post("/payments/webhook", include_in_schema=False)
async def webhook(request: Request, session: SessionDep) -> dict:
    """Signed events from Paystack. Any failure returns an error so Paystack retries."""
    body = await request.body()
    if len(body) > 200_000 or not paystack.valid_signature(
        body, request.headers.get("x-paystack-signature")
    ):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid signature")
    try:
        event = json.loads(body)
        name, data = str(event["event"]), dict(event["data"])
    except (ValueError, KeyError, TypeError):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Malformed event") from None

    if name == "charge.success":
        # Only the reference is trusted; the amount and status are re-read from Paystack.
        # It pays for an order, a first month of Premium, or a monthly renewal.
        reference = str(data.get("reference") or "")
        if (
            await payment_service.confirm(session, reference) is None
            and await subscription_service.confirm(session, reference) is None
        ):
            await subscription_service.renewal(session, reference)
    elif name in ("transfer.success", "transfer.failed", "transfer.reversed"):
        await payout_service.transfer_event(session, name, data)
    elif name in ("refund.processed", "refund.failed"):
        await payment_service.refund_event(session, name, data)
    elif name.startswith(("subscription.", "invoice.")):
        await subscription_service.event(session, data)
    return {"received": True}
