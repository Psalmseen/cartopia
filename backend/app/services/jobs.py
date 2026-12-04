"""Timed work (plan §9): every job is safe to run repeatedly and to retry."""

import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.core import queue
from app.core.config import settings
from app.db.session import SessionLocal
from app.models import (
    OPEN_DISPUTE,
    OPEN_RETURN,
    CustomDomain,
    Dispute,
    FulfilmentStatus,
    Offer,
    OfferStatus,
    Order,
    OrderStatus,
    Payment,
    PaymentPlan,
    PaymentStatus,
    Payout,
    PayoutStatus,
    PlanStatus,
    PurchaseRequest,
    Quote,
    QuoteStatus,
    Refund,
    RefundStatus,
    RequestStatus,
    Return,
    SellerOrder,
    SellerSubscription,
    Storefront,
    StorefrontPlan,
    SubscriptionStatus,
)
from app.services import (
    availability_service,
    dispute_service,
    domain_service,
    instalment_service,
    offer_service,
    order_service,
    payment_service,
    payout_service,
    paystack,
    pilot,
    quote_service,
    recommendation_service,
    return_service,
    subscription_service,
)
from app.services.errors import OrderError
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
            outbox = Outbox()
            if order.status == OrderStatus.PENDING_PAYMENT:
                await order_service.cancel_unpaid(
                    session, order, None, "Payment not received", outbox
                )
                expired += 1
            await session.commit()
            await outbox.send()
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


async def advance_returns() -> int:
    """Move on every return whose current step has run out of time."""
    done = 0
    due = await _ids(
        select(Return.id).where(
            Return.status.in_(OPEN_RETURN), Return.deadline_at <= datetime.now(UTC)
        )
    )
    for return_id in due:
        async with SessionLocal() as session:
            outbox = Outbox()
            r, _ = await return_service.load(session, return_id)
            if not await return_service.advance(session, outbox, r):
                await session.rollback()
                continue
            await session.commit()
            await outbox.send()
            done += 1
    return done


async def advance_disputes() -> int:
    """Move on every dispute whose current step has run out of time."""
    done = 0
    due = await _ids(
        select(Dispute.id).where(
            Dispute.status.in_(OPEN_DISPUTE), Dispute.deadline_at <= datetime.now(UTC)
        )
    )
    for dispute_id in due:
        async with SessionLocal() as session:
            outbox = Outbox()
            d, so = await dispute_service.load(session, dispute_id)
            if not await dispute_service.advance(session, outbox, d, so):
                await session.rollback()
                continue
            await session.commit()
            await outbox.send()
            done += 1
    return done


async def complete_orders() -> int:
    """Close orders whose return window has passed with nothing open, creating payouts."""
    async with SessionLocal() as session:
        days = (await get_settings(session))["return_window_days"]
        if await pilot.flag(session, "manual_payouts"):
            days = settings.manual_final_payout_days  # the admin pays by hand, soon after
    ids = await _ids(
        select(SellerOrder.id).where(
            SellerOrder.status == FulfilmentStatus.DELIVERED,
            SellerOrder.delivered_at <= datetime.now(UTC) - timedelta(days=days),
            SellerOrder.not_received_at.is_(None),
            ~SellerOrder.returns.any(Return.status.in_(OPEN_RETURN)),
            ~SellerOrder.disputes.any(Dispute.status.in_(OPEN_DISPUTE)),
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
                if await action(session, so, outbox) is False:  # nothing was due
                    await session.rollback()
                    continue
            except OrderError:
                await session.rollback()
                continue
            await session.commit()
            await outbox.send()
            done += 1
    return done


# ---------- requests, offers and quotes ----------


async def _each_row(model, where: list, action) -> int:
    """Apply `action` to each matching row, locked, in its own transaction."""
    done = 0
    for row_id in await _ids(select(model.id).where(*where)):
        async with SessionLocal() as session:
            outbox = Outbox()
            row = await session.get(model, row_id, with_for_update=True)
            if row is None or not await action(session, outbox, row):
                await session.rollback()
                continue
            await session.commit()
            await outbox.send()
            done += 1
    return done


async def remind_requests() -> int:
    return await _each_row(
        PurchaseRequest,
        [
            PurchaseRequest.status == RequestStatus.PENDING,
            PurchaseRequest.reminded_at.is_(None),
        ],
        availability_service.remind,
    )


async def expire_requests() -> int:
    return await _each_row(
        PurchaseRequest,
        [
            PurchaseRequest.status == RequestStatus.PENDING,
            PurchaseRequest.respond_by <= datetime.now(UTC),
        ],
        availability_service.expire,
    )


async def expire_offers() -> int:
    return await _each_row(
        Offer,
        [Offer.status == OfferStatus.OPEN, Offer.expires_at <= datetime.now(UTC)],
        offer_service.expire,
    )


async def expire_quotes() -> int:
    async def expire(session, outbox, quote) -> bool:
        if quote.status != QuoteStatus.ACTIVE or quote.expires_at > datetime.now(UTC):
            return False
        await quote_service.release(session, outbox, quote, QuoteStatus.EXPIRED)
        await outbox.chat(
            session,
            quote.buyer_id,
            quote.conversation_id,
            "Your quote expired",
            "Ask the seller for a new one if you still want it.",
        )
        return True

    return await _each_row(
        Quote,
        [Quote.status == QuoteStatus.ACTIVE, Quote.expires_at <= datetime.now(UTC)],
        expire,
    )


# ---------- instalments ----------


def _owing(*where):
    return (
        select(PaymentPlan.seller_order_id)
        .join(SellerOrder, SellerOrder.id == PaymentPlan.seller_order_id)
        .where(PaymentPlan.status == PlanStatus.PARTIALLY_PAID, *where)
    )


async def instalment_reminders() -> int:
    soon = datetime.now(UTC) + timedelta(days=max(instalment_service.REMINDERS))
    return await _each_seller_order(
        await _ids(_owing(PaymentPlan.due_at <= soon)), instalment_service.remind
    )


async def default_instalments() -> int:
    async with SessionLocal() as session:
        grace = (await get_settings(session))["instalment_grace_hours"]
    late = datetime.now(UTC) - timedelta(hours=grace)
    overdue = []
    for seller_order_id in await _ids(_owing(PaymentPlan.due_at <= late)):
        async with SessionLocal() as session:
            references = await session.scalars(
                select(Payment.reference)
                .join(SellerOrder, SellerOrder.order_id == Payment.order_id)
                .where(
                    SellerOrder.id == seller_order_id,
                    Payment.status == PaymentStatus.PENDING,
                    Payment.authorization_url.is_not(None),
                )
            )
            try:  # last look: don't default a balance that was in fact paid
                for reference in list(references):
                    await payment_service.confirm(session, reference)
            except paystack.PaymentError:
                continue
        overdue.append(seller_order_id)
    done = await _each_seller_order(
        overdue, lambda s, so, out: instalment_service.default(s, so, out, grace)
    )
    if done:
        await queue.enqueue("process_refunds")
        await queue.enqueue("process_payouts")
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


async def refresh_embeddings() -> int:
    """Describe new and edited products for "similar items"."""
    total = 0
    while True:
        async with SessionLocal() as session:
            done = await recommendation_service.refresh_embeddings(session)
        total += done
        if done < 500:
            return total


async def build_recommendations() -> int:
    """The nightly "shoppers like you" rebuild."""
    await refresh_embeddings()
    async with SessionLocal() as session:
        return await recommendation_service.build_collaborative(session)


# ---------- premium storefronts ----------


async def sync_subscriptions() -> int:
    """Catch up on first payments and renewals whose webhooks never reached us."""
    now = datetime.now(UTC)
    references = await _ids(
        select(SellerSubscription.reference).where(
            SellerSubscription.status == SubscriptionStatus.PENDING,
            SellerSubscription.authorization_url.is_not(None),
            SellerSubscription.created_at <= now - timedelta(minutes=2),
            SellerSubscription.created_at >= now - timedelta(days=2),
        )
    )
    for reference in references:
        async with SessionLocal() as session:
            try:
                await subscription_service.confirm(session, reference)
            except paystack.PaymentError as e:
                logger.warning("Could not verify %s: %s", reference, e)
    due = await _ids(
        select(SellerSubscription.id).where(
            SellerSubscription.status.in_(subscription_service.LIVE),
            SellerSubscription.code.is_(None)
            | (SellerSubscription.current_period_end <= now + timedelta(days=1)),
        )
    )
    for subscription_id in due:
        async with SessionLocal() as session:
            try:
                await subscription_service.sync(session, subscription_id)
            except paystack.PaymentError as e:
                logger.warning("Could not sync subscription %s: %s", subscription_id, e)
    return len(references) + len(due)


async def lapse_premium() -> int:
    """Tell sellers whose premium has run out (visitors' pages already treat it as over)."""
    sellers = await _ids(
        select(Storefront.seller_id).where(
            Storefront.plan == StorefrontPlan.PREMIUM,
            Storefront.premium_until <= datetime.now(UTC),
        )
    )
    for seller_id in sellers:
        async with SessionLocal() as session:
            outbox = Outbox()
            await subscription_service.apply(session, seller_id, outbox)
            await session.commit()
            await outbox.send()
    return len(sellers)


async def check_domains() -> int:
    async with SessionLocal() as session:
        due = await domain_service.due_for_check(session)
    for domain_id in due:
        async with SessionLocal() as session:
            outbox = Outbox()
            domain = await session.get(CustomDomain, domain_id, with_for_update=True)
            if domain is None:
                continue
            await domain_service.check(session, outbox, domain, scheduled=True)
            await session.commit()
            await outbox.send()
    return len(due)


async def run_all() -> dict[str, int]:
    """In dependency order, for the ops script and tests."""
    return {
        "payments": await reconcile_payments(),
        "expired": await expire_unpaid_orders(),
        "request_reminders": await remind_requests(),
        "requests_expired": await expire_requests(),
        "offers_expired": await expire_offers(),
        "quotes_expired": await expire_quotes(),
        "instalment_reminders": await instalment_reminders(),
        "instalments_defaulted": await default_instalments(),
        "auto_delivered": await auto_confirm_deliveries(),
        "disputes": await advance_disputes(),
        "returns": await advance_returns(),
        "completed": await complete_orders(),
        "payouts": await process_payouts(),
        "refunds": await process_refunds(),
        "recommendations": await build_recommendations(),
        "subscriptions": await sync_subscriptions(),
        "premium_lapsed": await lapse_premium(),
        "domains": await check_domains(),
    }
