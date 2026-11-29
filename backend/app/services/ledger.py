"""Append-only money ledger (plan §5.11). Each event is recorded at most once."""

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import LedgerEntry, LedgerType, SellerOrder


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


async def balance(session: AsyncSession, seller_order_id) -> int:
    """What the platform still holds for this seller order."""
    return await session.scalar(
        select(func.coalesce(func.sum(LedgerEntry.amount), 0)).where(
            LedgerEntry.seller_order_id == seller_order_id
        )
    )
