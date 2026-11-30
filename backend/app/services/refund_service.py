"""Giving money back on a seller order that stays open: returns and disputes (plan §5.11)."""

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import LedgerType, Payment, PaymentStatus, Refund, SellerOrder
from app.services import ledger
from app.services.errors import OrderError


async def refunded(session: AsyncSession, so: SellerOrder) -> int:
    """What has already gone back to the buyer from this seller order."""
    return await session.scalar(
        select(func.coalesce(func.sum(Refund.amount), 0)).where(Refund.seller_order_id == so.id)
    )


async def give_back(
    session: AsyncSession,
    so: SellerOrder,
    amount: int,
    reason: str,
    *,
    commission: int | None = None,
    return_id: UUID | None = None,
    dispute_id: UUID | None = None,
) -> int:
    """Refund `amount` to the charges that took it and take it, less commission, out of what's
    held for the seller. A shortfall (after an early release) becomes the seller's debt.

    Never returns more than the order still owes. `commission` defaults to the same share of
    the remaining commission as `amount` is of the remaining value. The caller holds the order
    lock. Returns the amount actually refunded."""
    left = so.subtotal - await refunded(session, so)
    amount = min(amount, left)
    if amount <= 0:
        raise OrderError("There's nothing left to refund on this order")
    taken = await ledger.commission_taken(session, so.id)
    if commission is None:
        commission = taken * amount // left
    commission = max(0, min(commission, taken))
    refunded_whole = select(Refund.payment_id).where(Refund.seller_order_id.is_(None))
    payments = list(
        await session.scalars(
            select(Payment)
            .where(
                Payment.order_id == so.order_id,
                Payment.status == PaymentStatus.SUCCESS,
                Payment.id.not_in(refunded_whole),  # duplicates are already going back
            )
            .order_by(Payment.paid_at)
        )
    )
    if so.plan is None:
        payments = payments[:1]  # one payment can cover several stores
    remaining = amount
    for payment in reversed(payments):  # newest first
        already = await session.scalar(
            select(func.coalesce(func.sum(Refund.amount), 0)).where(Refund.payment_id == payment.id)
        )
        part = min(payment.amount - already, remaining)
        if part <= 0:
            continue
        row = Refund(
            payment_id=payment.id,
            seller_order_id=so.id,
            return_id=return_id,
            dispute_id=dispute_id,
            amount=part,
            reason=reason,
        )
        session.add(row)
        await session.flush()
        await ledger.record(session, so, LedgerType.REFUND, -part, str(row.id))
        remaining -= part
    if remaining:
        raise OrderError("The payments for this order don't cover this refund")
    await ledger.record(
        session,
        so,
        LedgerType.COMMISSION_REVERSAL,
        commission,
        f"{'return' if return_id else 'dispute'}:{return_id or dispute_id}",
    )
    return amount
