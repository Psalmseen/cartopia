"""Append-only money ledger (plan §5.11). Each event is recorded at most once."""

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import LedgerEntry, LedgerType, Payout, PayoutStatus, SellerOrder

SETTLED = (PayoutStatus.SUCCESS, PayoutStatus.CANCELLED)


async def record(
    session: AsyncSession, seller_order: SellerOrder, type_: LedgerType, amount: int, ref: str
) -> None:
    if amount == 0:
        return
    await session.execute(
        insert(LedgerEntry)
        .values(
            seller_order_id=seller_order.id,
            seller_id=seller_order.seller_id,
            type=type_,
            amount=amount,
            ref=ref,
        )
        .on_conflict_do_nothing(constraint="uq_ledger_entry")
    )


async def balance(session: AsyncSession, seller_order_id: UUID) -> int:
    """What the ledger says is held for this seller order."""
    return await session.scalar(
        select(func.coalesce(func.sum(LedgerEntry.amount), 0)).where(
            LedgerEntry.seller_order_id == seller_order_id
        )
    )


async def commission_taken(session: AsyncSession, seller_order_id: UUID) -> int:
    """Commission charged so far, net of anything given back."""
    return -await session.scalar(
        select(func.coalesce(func.sum(LedgerEntry.amount), 0)).where(
            LedgerEntry.seller_order_id == seller_order_id,
            LedgerEntry.type.in_([LedgerType.COMMISSION, LedgerType.COMMISSION_REVERSAL]),
        )
    )


async def available(session: AsyncSession, seller_order_id: UUID) -> int:
    """Held money not already promised to a payout. Negative means the seller owes it back."""
    promised = await session.scalar(
        select(func.coalesce(func.sum(Payout.amount), 0)).where(
            Payout.seller_order_id == seller_order_id, Payout.status.not_in(SETTLED)
        )
    )
    return await balance(session, seller_order_id) - promised


async def positions(session: AsyncSession, seller_id: UUID) -> dict[UUID, int]:
    """`available` for each of a seller's orders."""
    held = (
        await session.execute(
            select(LedgerEntry.seller_order_id, func.sum(LedgerEntry.amount))
            .where(LedgerEntry.seller_id == seller_id)
            .group_by(LedgerEntry.seller_order_id)
        )
    ).all()
    promised = dict(
        (
            await session.execute(
                select(Payout.seller_order_id, func.sum(Payout.amount))
                .where(Payout.seller_id == seller_id, Payout.status.not_in(SETTLED))
                .group_by(Payout.seller_order_id)
            )
        ).all()
    )
    return {so_id: int(total) - int(promised.get(so_id, 0)) for so_id, total in held}
