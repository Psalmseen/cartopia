"""Public catalogue reads. The full marketplace listing/search arrives in Phase 3."""

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.api.deps import SessionDep
from app.models import Category, FulfilmentType, Product, ProductStatus, VerificationStatus
from app.schemas.product import (
    CategoryNode,
    CategoryRef,
    PublicProductOut,
    PublicSeller,
    PublicVariant,
)
from app.services import catalog_service as svc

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


@router.get("/products/{slug}", response_model=PublicProductOut)
async def public_product(slug: str, session: SessionDep) -> PublicProductOut:
    p = await session.scalar(svc.product_query().where(Product.slug == slug))
    if (
        p is None
        or p.status != ProductStatus.ACTIVE
        or p.seller.verification_status != VerificationStatus.VERIFIED
    ):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Product not found")
    on_request = p.fulfilment_type == FulfilmentType.ON_REQUEST
    return PublicProductOut(
        id=p.id,
        title=p.title,
        slug=p.slug,
        description=p.description,
        brand=p.brand,
        condition=p.condition,
        category=CategoryRef.model_validate(p.category),
        fulfilment_type=p.fulfilment_type,
        lead_time_days=p.lead_time_days,
        is_negotiable=p.is_negotiable,
        allow_instalments=p.allow_instalments,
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
        seller=PublicSeller(
            store_name=p.seller.store_name,
            slug=p.seller.slug,
            state=p.seller.state,
            city=p.seller.city,
        ),
    )
