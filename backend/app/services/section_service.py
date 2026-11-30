"""Fills a premium store's page sections with what they show (plan §5.14)."""

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.storage import public_url
from app.models import Product, ProductImage, ProductStatus, Review, SellerProfile
from app.schemas.marketplace import ProductCard
from app.schemas.storefront import (
    CollectionSection,
    FeaturedSection,
    ProductsSection,
    ResolvedSection,
    ReviewsSection,
    Section,
    SectionOptionProduct,
    SectionOptions,
    StoreReview,
)
from app.services import product_cards, search_service, storefront_service
from app.services.review_service import buyer_display_name

COLLECTION_PAGE = 60
OPTION_PRODUCTS = 300


def _listed(seller: SellerProfile):
    return [Product.seller_id == seller.id, Product.status == ProductStatus.ACTIVE]


async def _cards(
    session: AsyncSession, seller: SellerProfile, *where, limit: int
) -> list[ProductCard]:
    products = await session.scalars(
        select(Product)
        .where(*_listed(seller), *where)
        .order_by(Product.view_count.desc(), Product.published_at.desc(), Product.id)
        .limit(limit)
    )
    return await product_cards.cards(session, [(p, seller) for p in products])


async def collection_products(
    session: AsyncSession, seller: SellerProfile, section: CollectionSection, limit: int
) -> list[ProductCard]:
    if section.category:
        _, ids = await search_service.category_ids_for_slug(session, section.category)
        return await _cards(session, seller, Product.category_id.in_(ids), limit=limit)
    if section.tag:
        return await _cards(session, seller, Product.tags.contains([section.tag]), limit=limit)
    return []


async def _featured(session, seller: SellerProfile, ids: list[UUID]) -> list[ProductCard]:
    cards = {c.id: c for c in await _cards(session, seller, Product.id.in_(ids), limit=len(ids))}
    return [cards[i] for i in dict.fromkeys(ids) if i in cards]  # the seller's order


async def _reviews(session: AsyncSession, seller: SellerProfile, section: ReviewsSection):
    """The latest written reviews, whatever their rating, beside the store's overall average."""
    visible = [Review.seller_id == seller.id, Review.hidden_at.is_(None)]
    average, count = (
        await session.execute(select(func.avg(Review.rating), func.count()).where(*visible))
    ).one()
    rows = await session.execute(
        select(Review, Product.title, Product.slug)
        .join(Product, Product.id == Review.product_id)
        .where(*visible, Review.comment != "", Product.status == ProductStatus.ACTIVE)
        .options(selectinload(Review.buyer))
        .order_by(Review.created_at.desc(), Review.id)
        .limit(section.limit)
    )
    items = [
        StoreReview(
            rating=r.rating,
            comment=r.comment,
            reviewer=buyer_display_name(r.buyer),
            product_title=title,
            product_slug=slug,
        )
        for r, title, slug in rows
    ]
    return items, round(float(average), 1) if average is not None else None, count


async def resolve(
    session: AsyncSession, seller: SellerProfile, sections: list[Section]
) -> list[ResolvedSection]:
    resolved = []
    for section in sections:
        if section.hidden:
            continue
        out = ResolvedSection(section=section)
        if isinstance(section, FeaturedSection) and section.product_ids:
            out.products = await _featured(session, seller, section.product_ids)
        elif isinstance(section, CollectionSection):
            out.products = await collection_products(session, seller, section, section.limit)
        elif isinstance(section, ProductsSection):
            out.products = await _cards(session, seller, limit=section.limit)
        elif isinstance(section, ReviewsSection):
            out.reviews, out.rating_average, out.rating_count = await _reviews(
                session, seller, section
            )
        resolved.append(out)
    return resolved


async def options(session: AsyncSession, seller: SellerProfile) -> SectionOptions:
    listed = _listed(seller)
    tags = await session.scalars(
        select(func.unnest(Product.tags).label("tag")).where(*listed).distinct().order_by("tag")
    )
    rows = await session.execute(
        select(Product.id, Product.title, ProductImage.key_thumb)
        .outerjoin(
            ProductImage, (ProductImage.product_id == Product.id) & (ProductImage.position == 0)
        )
        .where(*listed)
        .order_by(Product.title)
        .limit(OPTION_PRODUCTS)
    )
    return SectionOptions(
        categories=await storefront_service.store_categories(session, seller.id),
        tags=list(tags),
        products=[
            SectionOptionProduct(id=i, title=t, thumb_url=public_url(k) if k else None)
            for i, t, k in rows
        ],
    )
