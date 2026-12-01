"""Public marketplace: categories, listing/search with facets, autocomplete, product page."""

import asyncio
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Header, HTTPException, Query, Request, status
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.api.deps import OptionalUser, SessionDep
from app.core.config import settings
from app.core.rate_limit import limit_visitor
from app.models import (
    Category,
    FulfilmentType,
    Product,
    ProductCondition,
    ProductStatus,
    VerificationStatus,
)
from app.schemas.marketplace import ProductSearchResult, SortOption, Suggestion
from app.schemas.product import (
    CategoryNode,
    CategoryRef,
    PublicProductOut,
    PublicSeller,
    PublicVariant,
    ShortLinkOut,
)
from app.services import catalog_service as svc
from app.services import recommendation_service, search_service, share_images

router = APIRouter(tags=["catalogue"])


@router.get("/categories", response_model=list[CategoryNode])
async def category_tree(session: SessionDep) -> list[CategoryNode]:
    departments = await session.scalars(
        select(Category)
        .where(Category.parent_id.is_(None), Category.is_active)
        .options(selectinload(Category.children))
        .order_by(Category.sort_order)
    )
    return [
        CategoryNode(
            id=d.id,
            name=d.name,
            slug=d.slug,
            icon=d.icon,
            children=[
                CategoryNode(id=c.id, name=c.name, slug=c.slug, icon=c.icon)
                for c in d.children
                if c.is_active
            ],
        )
        for d in departments
    ]


class CategoryPage(CategoryNode):
    parent: CategoryRef | None = None


@router.get("/categories/{slug}", response_model=CategoryPage)
async def category_detail(slug: str, session: SessionDep) -> CategoryPage:
    cat = await session.scalar(
        select(Category)
        .where(Category.slug == slug, Category.is_active)
        .options(selectinload(Category.children), selectinload(Category.parent))
    )
    if cat is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Category not found")
    siblings = (
        cat.children
        if cat.parent_id is None
        else (
            await session.scalars(
                select(Category)
                .where(Category.parent_id == cat.parent_id, Category.is_active)
                .order_by(Category.sort_order)
            )
        ).all()
    )
    return CategoryPage(
        id=cat.id,
        name=cat.name,
        slug=cat.slug,
        icon=cat.icon,
        parent=CategoryRef.model_validate(cat.parent) if cat.parent else None,
        children=[
            CategoryNode(id=c.id, name=c.name, slug=c.slug, icon=c.icon)
            for c in siblings
            if c.is_active
        ],
    )


@router.get("/products", response_model=ProductSearchResult)
async def list_products(
    request: Request,
    session: SessionDep,
    user: OptionalUser,
    q: Annotated[str | None, Query(max_length=100)] = None,
    category: Annotated[str | None, Query(description="Department or category slug")] = None,
    min_price: Annotated[int | None, Query(ge=0, description="kobo")] = None,
    max_price: Annotated[int | None, Query(ge=0, description="kobo")] = None,
    condition: Annotated[list[ProductCondition] | None, Query()] = None,
    fulfilment: FulfilmentType | None = None,
    negotiable: bool = False,
    instalments: bool = False,
    state: Annotated[list[str] | None, Query()] = None,
    store: str | None = None,
    in_stock: bool = False,
    top_rated: Annotated[bool, Query(description="Rated 4 stars or more")] = False,
    sort: SortOption | None = None,
    page: Annotated[int, Query(ge=1, le=500)] = 1,
    limit: Annotated[int, Query(ge=1, le=60)] = 24,
    x_session_id: Annotated[UUID | None, Header()] = None,
) -> ProductSearchResult:
    """Marketplace listing and search. Default order is personalised ("recommended") when the
    visitor has browsing history, otherwise by popularity; with `q` it's by relevance."""
    if q:
        await limit_visitor(request, "search", settings.search_rate_limit_per_minute)
    category_ids: list[UUID] = []
    if category:
        found, category_ids = await search_service.category_ids_for_slug(session, category)
        if found is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Category not found")
    params = search_service.SearchParams(
        q=(q or "").strip() or None,
        category_ids=category_ids,
        min_price=min_price,
        max_price=max_price,
        conditions=condition or [],
        fulfilment=fulfilment,
        negotiable=negotiable,
        instalments=instalments,
        states=state or [],
        store_slug=store,
        in_stock_only=in_stock,
        top_rated=top_rated,
        sort=sort,
        page=page,
        limit=limit,
    )
    return await search_service.search_products(
        session, params, recommendation_service.Visitor(user, x_session_id)
    )


@router.get("/search/suggest", response_model=list[Suggestion])
async def suggest(
    request: Request,
    session: SessionDep,
    q: Annotated[str, Query(max_length=100)],
    store: str | None = None,
) -> list[Suggestion]:
    """Autocomplete: products (typo-tolerant), categories and stores."""
    await limit_visitor(request, "suggest", settings.search_rate_limit_per_minute)
    return await search_service.suggest(session, q, store)


async def _live_product(session, slug: str) -> Product:
    p = await session.scalar(svc.product_query().where(Product.slug == slug))
    if (
        p is None
        or p.status != ProductStatus.ACTIVE
        or p.seller.verification_status != VerificationStatus.VERIFIED
    ):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Product not found")
    return p


@router.get("/products/short/{code}", response_model=ShortLinkOut)
async def short_link(code: str, session: SessionDep) -> ShortLinkOut:
    """Which product a short link (cartopia.ng/p/abc123) points to."""
    slug = await session.scalar(
        select(Product.slug).where(
            Product.short_code == code.lower(),
            Product.status == ProductStatus.ACTIVE,
        )
    )
    if slug is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Product not found")
    return ShortLinkOut(slug=slug)


@router.get("/products/{slug}/share-image", response_class=FileResponse)
async def share_picture(
    slug: str,
    request: Request,
    session: SessionDep,
    size: Annotated[Literal["story", "square", "link"], Query(alias="format")] = "story",
) -> FileResponse:
    """A picture of the product to share: tall for a WhatsApp Status, square, or the small
    preview shown under a pasted link. Drawn once, then served from storage."""
    await limit_visitor(request, "share-image", 60)
    p = await _live_product(session, slug)
    active = [v for v in p.variants if v.is_active]
    prices = [v.price for v in active] or [0]
    if p.fulfilment_type == FulfilmentType.ON_REQUEST:
        availability = f"Pre-order · ready in about {p.lead_time_days or 7} days"
    else:
        availability = "In stock" if any((v.stock_quantity or 0) > 0 for v in active) else ""
    info = share_images.ShareInfo(
        product_id=str(p.id),
        title=p.title,
        price_min=min(prices),
        price_max=max(prices),
        store_name=p.seller.store_name,
        place=f"{p.seller.city}, {p.seller.state}",
        availability=availability or "Ask the seller about availability",
        short_code=p.short_code,
        link=f"{settings.frontend_url}/p/{p.short_code}",
        photo_key=p.images[0].key_full if p.images else None,
    )
    path = await asyncio.to_thread(share_images.share_image, size, info)
    return FileResponse(
        path, media_type="image/jpeg", headers={"Cache-Control": "public, max-age=300"}
    )


@router.get("/products/{slug}", response_model=PublicProductOut)
async def public_product(slug: str, session: SessionDep) -> PublicProductOut:
    p = await _live_product(session, slug)
    on_request = p.fulfilment_type == FulfilmentType.ON_REQUEST
    return PublicProductOut(
        id=p.id,
        title=p.title,
        slug=p.slug,
        short_code=p.short_code,
        description=p.description,
        brand=p.brand,
        condition=p.condition,
        category=CategoryRef.model_validate(p.category),
        fulfilment_type=p.fulfilment_type,
        lead_time_days=p.lead_time_days,
        is_negotiable=p.is_negotiable,
        allow_instalments=p.allow_instalments,
        is_returnable=p.is_returnable,
        options=p.options,
        variants=[
            PublicVariant(
                id=v.id,
                option_values=v.option_values,
                label=svc.variant_label(v.option_values, p.options),
                price=v.price,
                compare_at_price=v.compare_at_price,
                in_stock=on_request or (v.stock_quantity or 0) > 0,
                price_updated_at=v.price_updated_at,
            )
            for v in p.variants
            if v.is_active
        ],
        images=[svc.image_out(i) for i in p.images],
        rating_avg=float(p.rating_avg) if p.rating_avg is not None else None,
        rating_count=p.rating_count,
        seller=PublicSeller(
            store_name=p.seller.store_name,
            slug=p.seller.slug,
            state=p.seller.state,
            city=p.seller.city,
        ),
    )
