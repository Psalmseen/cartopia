"""Timed work (plan §9): every job is safe to run repeatedly and to retry."""

import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.db.session import SessionLocal
from app.models import (
    FulfilmentStatus,
    Order,
    OrderStatus,
    Payment,
    PaymentStatus,
    Payout,
    PayoutStatus,
    Refund,
    RefundStatus,
    SellerOrder,
)
from app.services import order_service, payment_service, payout_service, paystack
from app.services.platform import Outbox, get_settings

logger = logging.getLogger("cartopia.jobs")


async def _ids(query) -> list:
    async with SessionLocal() as session:
        return list(await session.scalars(query))


async def reconcile_payments() -> int:
    """Confirm payments whose webhook and redirect never reached us."""
    now = datetime.now(UTC)
    references = await _ids(
        select(Payment.reference).where(
            Payment.status == PaymentStatus.PENDING,
            Payment.authorization_url.is_not(None),
            Payment.created_at <= now - timedelta(minutes=2),
            Payment.created_at >= now - timedelta(days=2),
        )
    )
    for reference in references:
        async with SessionLocal() as session:
            try:
                await payment_service.confirm(session, reference)
            except paystack.PaymentError as e:
                logger.warning("Could not verify %s: %s", reference, e)
    return len(references)


async def expire_unpaid_orders() -> int:
    """Release stock held by checkouts that weren't paid in time."""
    ids = await _ids(
        select(Order.id).where(
            Order.status == OrderStatus.PENDING_PAYMENT, Order.expires_at <= datetime.now(UTC)
        )
    )
    expired = 0
    for order_id in ids:
        async with SessionLocal() as session:
            references = await session.scalars(
                select(Payment.reference).where(
                    Payment.order_id == order_id,
                    Payment.status == PaymentStatus.PENDING,
                    Payment.authorization_url.is_not(None),
                )
            )
            try:  # last look: don't expire something that was in fact paid
                for reference in list(references):
                    await payment_service.confirm(session, reference)
            except paystack.PaymentError:
                continue  # try again on the next run
            order = await order_service.load_order(session, order_id, lock=True)
            if order.status == OrderStatus.PENDING_PAYMENT:
                await order_service.cancel_unpaid(session, order, None, "Payment not received")
                expired += 1
            await session.commit()
    return expired


async def auto_confirm_deliveries() -> int:
    async with SessionLocal() as session:
        days = (await get_settings(session))["auto_confirm_days"]
    ids = await _ids(
        select(SellerOrder.id).where(
            SellerOrder.status == FulfilmentStatus.SHIPPED,
            SellerOrder.shipped_at <= datetime.now(UTC) - timedelta(days=days),
            SellerOrder.not_received_at.is_(None),
        )
    )
    return await _each_seller_order(
        ids,
        lambda s, so, out: order_service.mark_delivered(s, so, "auto", None, out),
    )


async def complete_orders() -> int:
    """Close orders whose return window has passed with nothing open, creating payouts."""
    async with SessionLocal() as session:
        days = (await get_settings(session))["return_window_days"]
    ids = await _ids(
        select(SellerOrder.id).where(
            SellerOrder.status == FulfilmentStatus.DELIVERED,
            SellerOrder.delivered_at <= datetime.now(UTC) - timedelta(days=days),
            SellerOrder.not_received_at.is_(None),
        )
    )
    return await _each_seller_order(ids, payout_service.complete)


async def _each_seller_order(ids: list, action) -> int:
    done = 0
    for seller_order_id in ids:
        async with SessionLocal() as session:
            outbox = Outbox()
            so = await order_service.lock_seller_order(session, seller_order_id)
            try:  # re-checked under the lock: the buyer may have acted meanwhile
                await action(session, so, outbox)
            except order_service.OrderError:
                await session.rollback()
                continue
            await session.commit()
            await outbox.send()
            done += 1
    return done


async def process_payouts() -> int:
    async with SessionLocal() as session:
        await payout_service.reconcile(session)
    ids = await _ids(select(Payout.id).where(Payout.status == PayoutStatus.PENDING))
    for payout_id in ids:
        async with SessionLocal() as session:
            await payout_service.process(session, payout_id)
    return len(ids)


async def process_refunds() -> int:
    async with SessionLocal() as session:
        await payment_service.reconcile_refunds(session)
    ids = await _ids(select(Refund.id).where(Refund.status == RefundStatus.QUEUED))
    for refund_id in ids:
        async with SessionLocal() as session:
            await payment_service.process_refund(session, refund_id)
    return len(ids)


async def run_all() -> dict[str, int]:
    """In dependency order, for the ops script and tests."""
    return {
        "payments": await reconcile_payments(),
        "expired": await expire_unpaid_orders(),
        "auto_delivered": await auto_confirm_deliveries(),
        "completed": await complete_orders(),
        "payouts": await process_payouts(),
        "refunds": await process_refunds(),
    }
