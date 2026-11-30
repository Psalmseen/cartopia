"""Chasing and defaulting second instalments (plan §5.10)."""

from datetime import UTC, datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import SellerOrder
from app.services import order_service
from app.services.platform import Outbox, naira

# Days before the due date; the stage reached is remembered so each is sent once.
REMINDERS = (3, 1, 0)


def reminder_stage(due_at: datetime, now: datetime) -> int:
    return sum(now >= due_at - timedelta(days=days) for days in REMINDERS)


async def remind(session: AsyncSession, so: SellerOrder, outbox: Outbox) -> bool:
    """Send the latest reminder that's due, if it hasn't gone yet."""
    plan = so.plan
    if not order_service.owes_balance(so) or plan.due_at is None:
        return False
    stage = reminder_stage(plan.due_at, datetime.now(UTC))
    if stage <= plan.reminder_stage:
        return False
    plan.reminder_stage = stage
    when = "today" if stage == len(REMINDERS) else f"by {plan.due_at:%d %b}"
    await outbox.add(
        session,
        so.order.buyer_id,
        "balance_due",
        f"Balance due {when}",
        f"Pay {naira(plan.balance_amount)} on {so.number} {when}, or the order is cancelled "
        f"and the {naira(plan.fee_amount)} fee is kept.",
        f"/account/orders/{so.order_id}",
        group_key=f"balance:{so.id}",
    )
    return True


async def default(session: AsyncSession, so: SellerOrder, outbox: Outbox, grace_hours: int) -> bool:
    """The balance never came: cancel, refund the first payment less the agreed fee."""
    plan = so.plan
    if not order_service.owes_balance(so) or plan.due_at is None:
        return False
    if plan.due_at + timedelta(hours=grace_hours) > datetime.now(UTC):
        return False
    if order_service.sourcing_overdue(so):
        return False  # the seller is late too: no fee; the buyer can cancel for a full refund
    await order_service.cancel_and_refund(
        session, so, None, "The balance wasn't paid in time", outbox, keep_fee=True
    )
    return True
