"""Taking and returning stock. Pre-order variants have no stock to track."""

from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import FulfilmentType, Product, ProductVariant
from app.services.errors import OrderError


async def reserve(session: AsyncSession, lines: list[tuple[UUID, int, str]]) -> None:
    """Atomically take stock for (variant, quantity, title) lines; all or nothing within the
    caller's transaction. Ordered by id so concurrent checkouts can't deadlock."""
    for variant_id, quantity, title in sorted(lines, key=lambda x: str(x[0])):
        taken = await session.execute(
            update(ProductVariant)
            .where(ProductVariant.id == variant_id, ProductVariant.stock_quantity >= quantity)
            .values(stock_quantity=ProductVariant.stock_quantity - quantity)
            .execution_options(synchronize_session=False)
        )
        if taken.rowcount != 1:
            raise OrderError(f"Not enough stock left for {title}")


async def release(session: AsyncSession, lines: list[tuple[UUID | None, int]]) -> None:
    """Put (variant, quantity) lines back on the shelf."""
    for variant_id, quantity in sorted(lines, key=lambda x: str(x[0])):
        if variant_id is None:
            continue
        in_stock = (
            select(ProductVariant.id)
            .join(Product, Product.id == ProductVariant.product_id)
            .where(
                ProductVariant.id == variant_id,
                Product.fulfilment_type == FulfilmentType.IN_STOCK,
            )
        )
        await session.execute(
            update(ProductVariant)
            .where(ProductVariant.id.in_(in_stock))
            .values(stock_quantity=ProductVariant.stock_quantity + quantity)
            .execution_options(synchronize_session=False)
        )
