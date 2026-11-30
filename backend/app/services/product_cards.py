"""The product card shown in listings, search results and recommendation rails."""

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.storage import public_url
from app.models import ProductImage, ProductVariant
from app.schemas.marketplace import ProductCard


async def cards(session: AsyncSession, rows) -> list[ProductCard]:
    """Listing cards for `(Product, SellerProfile)` rows, in the same order."""
    ids = [prod.id for prod, _ in rows]
    if not ids:
        return []
    covers = dict(
        (
            await session.execute(
                select(ProductImage.product_id, ProductImage.key_thumb).where(
                    ProductImage.product_id.in_(ids), ProductImage.position == 0
                )
            )
        ).all()
    )
    variant_stats = {
        pid: (compare, updated)
        for pid, compare, updated in (
            await session.execute(
                select(
                    ProductVariant.product_id,
                    func.max(ProductVariant.compare_at_price),
                    func.max(ProductVariant.price_updated_at),
                )
                .where(ProductVariant.product_id.in_(ids), ProductVariant.is_active)
                .group_by(ProductVariant.product_id)
            )
        ).all()
    }
    return [
        ProductCard(
            id=prod.id,
            slug=prod.slug,
            title=prod.title,
            thumb_url=public_url(covers[prod.id]) if prod.id in covers else None,
            price_min=prod.price_min or 0,
            price_max=prod.price_max or 0,
            compare_at_price=variant_stats.get(prod.id, (None, None))[0],
            condition=prod.condition,
            fulfilment_type=prod.fulfilment_type,
            lead_time_days=prod.lead_time_days,
            is_negotiable=prod.is_negotiable,
            allow_instalments=prod.allow_instalments,
            in_stock=prod.in_stock,
            rating_avg=float(prod.rating_avg) if prod.rating_avg is not None else None,
            rating_count=prod.rating_count,
            price_updated_at=variant_stats.get(prod.id, (None, None))[1],
            store_name=seller.store_name,
            store_slug=seller.slug,
            store_state=seller.state,
        )
        for prod, seller in rows
    ]
