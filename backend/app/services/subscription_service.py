"""Premium storefront subscriptions, billed monthly through Paystack (plan §5.14).

As with other payments, nothing a browser or webhook body says is believed: the reference or
subscription code is looked up with the provider. `Storefront.premium_until` is the single fact
visitors' pages check, so premium lapses on time even if a job or webhook is late.
"""

import logging
import secrets
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models import (
    BillingPlan,
    SellerProfile,
    SellerSubscription,
    Storefront,
    StorefrontPlan,
    SubscriptionCharge,
    SubscriptionStatus,
    User,
    VerificationStatus,
)
from app.services import paystack, storefront_service
from app.services.errors import OrderError
from app.services.platform import Outbox, audit, get_settings, naira, notify_admins

logger = logging.getLogger("cartopia.subscriptions")

# Used until the provider says when the next charge is due.
PERIOD = timedelta(days=31)
# A charge is due on the period's last day; give it this long before trusting the next date.
CHARGE_ALLOWANCE = timedelta(days=1)
CHECKOUT_REUSE = timedelta(hours=1)
LIVE = (SubscriptionStatus.ACTIVE, SubscriptionStatus.NON_RENEWING, SubscriptionStatus.PAST_DUE)
PROVIDER_STATUS = {
    "active": SubscriptionStatus.ACTIVE,
    "non-renewing": SubscriptionStatus.NON_RENEWING,
    "attention": SubscriptionStatus.PAST_DUE,
    "cancelled": SubscriptionStatus.ENDED,
    "completed": SubscriptionStatus.ENDED,
}


def _now() -> datetime:
    return datetime.now(UTC)


def _when(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def is_premium(storefront: Storefront | None) -> bool:
    return bool(
        storefront and storefront.premium_until and storefront.premium_until > datetime.now(UTC)
    )


async def price(session: AsyncSession) -> int:
    """Monthly price in kobo for new subscriptions."""
    return (await get_settings(session))["premium_price_naira"] * 100


async def live(session: AsyncSession, seller_id: UUID) -> SellerSubscription | None:
    return await session.scalar(
        select(SellerSubscription).where(
            SellerSubscription.seller_id == seller_id, SellerSubscription.status.in_(LIVE)
        )
    )


async def _lock(session: AsyncSession, *where) -> SellerSubscription | None:
    return await session.scalar(
        select(SellerSubscription)
        .where(*where)
        .with_for_update()
        .execution_options(populate_existing=True)
    )


async def _owner(session: AsyncSession, seller_id: UUID) -> tuple[SellerProfile, User]:
    seller = await session.get(SellerProfile, seller_id)
    return seller, await session.get(User, seller.user_id)


# ---------- entitlement ----------


async def apply(session: AsyncSession, seller_id: UUID, outbox: Outbox) -> Storefront:
    """Work out how long premium lasts from the subscriptions, and tell the seller when it
    switches on or off. Safe to call any number of times."""
    seller, _ = await _owner(session, seller_id)
    storefront = await storefront_service.get_or_create(session, seller)
    await session.refresh(storefront, with_for_update=True)
    grace = timedelta(days=(await get_settings(session))["premium_grace_days"])
    rows = await session.scalars(
        select(SellerSubscription).where(
            SellerSubscription.seller_id == seller_id,
            SellerSubscription.current_period_end.is_not(None),
        )
    )
    renewing = (SubscriptionStatus.ACTIVE, SubscriptionStatus.PAST_DUE)
    until = max(
        (r.current_period_end + (grace if r.status in renewing else timedelta()) for r in rows),
        default=None,
    )
    storefront.premium_until = until
    on = until is not None and until > _now()
    if on and storefront.plan != StorefrontPlan.PREMIUM:
        storefront.plan = StorefrontPlan.PREMIUM
        audit(session, "storefront", storefront.id, "free", "premium")
        await outbox.add(
            session,
            seller.user_id,
            "premium",
            "Premium is on",
            "Arrange your store's pages and connect your own domain.",
            "/seller/storefront",
            group_key=f"premium:{storefront.id}",
        )
    elif not on and storefront.plan == StorefrontPlan.PREMIUM:
        storefront.plan = StorefrontPlan.FREE
        audit(session, "storefront", storefront.id, "premium", "free")
        await outbox.add(
            session,
            seller.user_id,
            "premium",
            "Premium has ended",
            "Your store shows the standard layout on its Cartopia address. Your sections and "
            "domain are saved for when you subscribe again.",
            "/seller/storefront/plan",
            group_key=f"premium:{storefront.id}",
        )
    return storefront


# ---------- starting ----------


async def _billing_plan(session: AsyncSession, amount: int) -> BillingPlan:
    plan = await session.get(BillingPlan, amount)
    if plan is None:
        made = await paystack.create_plan(f"Cartopia Premium {naira(amount)} monthly", amount)
        await session.execute(
            insert(BillingPlan)
            .values(amount=amount, code=made["plan_code"], provider_id=str(made["id"]))
            .on_conflict_do_nothing()
        )
        await session.commit()
        plan = await session.get(BillingPlan, amount)
    return plan


async def start(session: AsyncSession, seller: SellerProfile, user: User) -> str:
    """The provider's checkout page for a first monthly payment."""
    if seller.verification_status != VerificationStatus.VERIFIED:
        raise OrderError("Premium opens once your seller verification is approved.", 403)
    seller_id, email = seller.id, user.email
    # A payment we haven't heard about yet must be found before offering to pay again.
    unpaid = list(
        await session.scalars(
            select(SellerSubscription.reference).where(
                SellerSubscription.seller_id == seller_id,
                SellerSubscription.status == SubscriptionStatus.PENDING,
                SellerSubscription.authorization_url.is_not(None),
                SellerSubscription.created_at >= _now() - timedelta(days=2),
            )
        )
    )
    for reference in unpaid:
        await confirm(session, reference)
    amount = await price(session)
    plan = await _billing_plan(session, amount)
    # One checkout at a time per seller, so two clicks can't start two subscriptions.
    await session.execute(
        select(SellerProfile.id).where(SellerProfile.id == seller_id).with_for_update()
    )
    if current := await live(session, seller_id):
        if current.status == SubscriptionStatus.NON_RENEWING:
            raise OrderError("You cancelled this subscription. Resume it instead.")
        raise OrderError("You already have Premium.")
    recent = await session.scalar(
        select(SellerSubscription)
        .where(
            SellerSubscription.seller_id == seller_id,
            SellerSubscription.status == SubscriptionStatus.PENDING,
            SellerSubscription.plan_code == plan.code,
            SellerSubscription.authorization_url.is_not(None),
            SellerSubscription.created_at >= _now() - CHECKOUT_REUSE,
        )
        .order_by(SellerSubscription.created_at.desc())
        .limit(1)
    )
    if recent:
        url = recent.authorization_url
        await session.commit()
        return url
    reference = f"ctsub-{secrets.token_hex(12)}"
    url = await paystack.initialize(
        email,
        amount,
        reference,
        f"{settings.frontend_url}/seller/storefront/plan",
        {"seller": str(seller_id)},
        plan=plan.code,
    )
    session.add(
        SellerSubscription(
            seller_id=seller_id,
            amount=amount,
            plan_code=plan.code,
            reference=reference,
            authorization_url=url,
        )
    )
    await session.commit()
    return url


async def confirm(session: AsyncSession, reference: str) -> SellerSubscription | None:
    """Settle a first payment from what the provider says. Returns None if the reference isn't
    a subscription's first payment. Safe to call any number of times."""
    row = await session.scalar(
        select(SellerSubscription).where(SellerSubscription.reference == reference)
    )
    if row is None or row.status != SubscriptionStatus.PENDING:
        return row
    data = await paystack.verify(reference)
    # The seller lock orders this against `start` and against another payment settling.
    await session.execute(
        select(SellerProfile.id).where(SellerProfile.id == row.seller_id).with_for_update()
    )
    row = await _lock(session, SellerSubscription.id == row.id)
    if row.status != SubscriptionStatus.PENDING:
        await session.commit()
        return row
    status = data.get("status")
    if status != "success":
        if status in ("failed", "reversed"):
            row.status = SubscriptionStatus.ENDED
        await session.commit()  # "abandoned": they may still pay
        return row

    outbox = Outbox()
    row.customer_id = str((data.get("customer") or {}).get("id") or "") or None
    problem = None
    if data.get("amount") != row.amount or data.get("currency") != settings.currency:
        problem = f"paid {data.get('amount')} {data.get('currency')}, expected {row.amount}"
    elif await live(session, row.seller_id):
        problem = "a second subscription was paid while one is running"
    if problem:
        row.status = SubscriptionStatus.ENDED
        audit(session, "subscription", row.id, "pending", "ended", None, problem)
        seller, _ = await _owner(session, row.seller_id)
        await notify_admins(
            session,
            outbox,
            "Check a Premium payment",
            f"{seller.store_name}: {problem}. Reference {reference}. Refund it and cancel the "
            "subscription at the payment provider.",
            f"attention:{row.id}",
        )
    else:
        row.status = SubscriptionStatus.ACTIVE
        row.current_period_end = _now() + PERIOD
        audit(session, "subscription", row.id, "pending", "active")
        await _record_charge(session, row, reference, row.amount, _when(data.get("paid_at")))
        await session.flush()
        await apply(session, row.seller_id, outbox)
    await session.commit()
    await outbox.send()
    if row.status == SubscriptionStatus.ACTIVE:
        try:  # best effort: learns the subscription's code and next charge date
            await sync(session, row.id)
        except paystack.PaymentError as e:
            logger.warning("Could not sync subscription %s: %s", row.id, e)
            await session.rollback()
        await session.refresh(row)
    return row


async def _record_charge(session, row, reference: str, amount: int, paid_at) -> bool:
    result = await session.execute(
        insert(SubscriptionCharge)
        .values(
            subscription_id=row.id, reference=reference, amount=amount, paid_at=paid_at or _now()
        )
        .on_conflict_do_nothing(index_elements=["reference"])
        .returning(SubscriptionCharge.id)
    )
    return result.scalar() is not None


# ---------- keeping up with the provider ----------


async def _find_code(session: AsyncSession, row: SellerSubscription) -> bool:
    """The provider creates the subscription after the first payment; look for its code."""
    plan = await session.scalar(select(BillingPlan).where(BillingPlan.code == row.plan_code))
    if plan is None or row.customer_id is None:
        return False
    claimed = set(
        await session.scalars(
            select(SellerSubscription.code).where(SellerSubscription.code.is_not(None))
        )
    )
    found = [
        s
        for s in await paystack.subscriptions(row.customer_id, plan.provider_id)
        if s.get("subscription_code") not in claimed and s.get("status") in PROVIDER_STATUS
    ]
    if not found:
        return False
    newest = max(found, key=lambda s: str(s.get("createdAt") or ""))
    row.code = newest["subscription_code"]
    return True


async def sync(
    session: AsyncSession, subscription_id: UUID, *, charged_at: datetime | None = None
) -> None:
    """Bring one running subscription into line with the provider. `charged_at` is set when a
    renewal payment has just been verified, which is what extends the paid period."""
    row = await _lock(session, SellerSubscription.id == subscription_id)
    if row is None or row.status not in LIVE:
        await session.commit()
        return
    first_look = row.code is None
    if first_look and not await _find_code(session, row):
        await session.commit()
        return
    data = await paystack.subscription(row.code)
    status = PROVIDER_STATUS.get(str(data.get("status")))
    if status is None:
        await session.commit()
        return
    row.email_token = data.get("email_token") or row.email_token
    upcoming = _when(data.get("next_payment_date"))
    end = row.current_period_end
    if charged_at:
        paid_to = upcoming if upcoming and upcoming > charged_at else charged_at + PERIOD
        end = max(end or paid_to, paid_to)
    elif first_look and upcoming:
        end = upcoming
    elif (
        status == SubscriptionStatus.ACTIVE
        and upcoming
        and end
        and upcoming > end
        and _now() >= end + CHARGE_ALLOWANCE
    ):
        end = upcoming  # we missed the payment notice, and the provider reports no failure
    row.current_period_end = end
    if status == SubscriptionStatus.NON_RENEWING and end and end <= _now():
        status = SubscriptionStatus.ENDED
    outbox = Outbox()
    if status != row.status:
        audit(session, "subscription", row.id, row.status.value, status.value)
        if status == SubscriptionStatus.PAST_DUE:
            seller, _ = await _owner(session, row.seller_id)
            await outbox.add(
                session,
                seller.user_id,
                "premium",
                "We couldn't charge your card",
                "Update your card soon to keep Premium.",
                "/seller/storefront/plan",
                group_key=f"billing:{row.id}",
            )
        row.status = status
    await session.flush()
    await apply(session, row.seller_id, outbox)
    await session.commit()
    await outbox.send()


async def renewal(session: AsyncSession, reference: str) -> None:
    """A successful charge that isn't a first payment or an order: a monthly renewal."""
    if await session.scalar(
        select(SubscriptionCharge.id).where(SubscriptionCharge.reference == reference)
    ):
        return
    try:
        data = await paystack.verify(reference)
    except paystack.PaymentError as e:
        if e.ambiguous:
            raise  # let the provider deliver the event again
        return  # not a charge it knows
    customer = str((data.get("customer") or {}).get("id") or "")
    plan = data.get("plan")
    if isinstance(plan, dict):
        plan = plan.get("plan_code")
    plan = plan or (data.get("plan_object") or {}).get("plan_code")
    if data.get("status") != "success" or not customer or not plan:
        return
    row = await _lock(
        session,
        SellerSubscription.customer_id == customer,
        SellerSubscription.plan_code == plan,
        SellerSubscription.status.in_(LIVE),
    )
    if row is None or data.get("amount") != row.amount or data.get("currency") != settings.currency:
        logger.warning("Unmatched subscription charge %s", reference)
        await session.commit()
        return
    paid_at = _when(data.get("paid_at")) or _now()
    await _record_charge(session, row, reference, row.amount, paid_at)
    await session.flush()
    await sync(session, row.id, charged_at=paid_at)


async def event(session: AsyncSession, data: dict) -> None:
    """A `subscription.*` or `invoice.*` webhook: look the subscription up again."""
    nested = data.get("subscription") if isinstance(data.get("subscription"), dict) else {}
    code = str(data.get("subscription_code") or nested.get("subscription_code") or "")
    row_id = await session.scalar(
        select(SellerSubscription.id).where(SellerSubscription.code == code)
    )
    if row_id:
        await sync(session, row_id)
        return
    # A code we haven't seen: it belongs to a subscription still waiting for one.
    waiting = await session.scalars(
        select(SellerSubscription.id).where(
            SellerSubscription.code.is_(None), SellerSubscription.status.in_(LIVE)
        )
    )
    for waiting_id in list(waiting):
        await sync(session, waiting_id)


# ---------- the seller's choices ----------


async def _manageable(session: AsyncSession, seller_id: UUID) -> SellerSubscription:
    row = await live(session, seller_id)
    if row is None:
        raise OrderError("You don't have a Premium subscription.", 404)
    if row.code is None:
        await sync(session, row.id)
        await session.refresh(row)
    if row.code is None or row.email_token is None:
        raise OrderError("Your subscription is still being set up. Try again in a minute.")
    return row


async def set_renewal(session: AsyncSession, seller_id: UUID, *, renew: bool) -> None:
    """Cancel (premium stays until the paid period ends) or resume."""
    row = await _manageable(session, seller_id)
    if renew:
        if row.status != SubscriptionStatus.NON_RENEWING:
            raise OrderError("This subscription is already set to renew.")
        if row.current_period_end and row.current_period_end <= _now():
            raise OrderError("This subscription has ended. Subscribe again.")
    elif row.status == SubscriptionStatus.NON_RENEWING:
        raise OrderError("This subscription is already cancelled.")
    await paystack.set_subscription(row.code, row.email_token, enabled=renew)
    row = await _lock(session, SellerSubscription.id == row.id)
    status = SubscriptionStatus.ACTIVE if renew else SubscriptionStatus.NON_RENEWING
    if row.status != status:
        audit(session, "subscription", row.id, row.status.value, status.value)
        row.status = status
    await session.flush()
    outbox = Outbox()
    await apply(session, seller_id, outbox)
    await session.commit()
    await outbox.send()


async def manage_link(session: AsyncSession, seller_id: UUID) -> str:
    row = await _manageable(session, seller_id)
    return await paystack.subscription_manage_link(row.code)
