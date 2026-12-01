"""Seller catalogue rules: product sync, publishing, pricing (plan §4, §5.10)."""

import math
import secrets
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.storage import public_url
from app.models import (
    Category,
    FulfilmentType,
    PriceHistory,
    Product,
    ProductStatus,
    ProductVariant,
    SellerProfile,
    VerificationStatus,
)
from app.schemas.product import (
    CategoryRef,
    ImageOut,
    ProductIn,
    ProductListItem,
    ProductOut,
    VariantOut,
)
from app.services.seller_service import slugify

MAX_IMAGES = 10


class CatalogError(Exception):
    pass


def _now() -> datetime:
    return datetime.now(UTC)


def product_query():
    return select(Product).options(
        selectinload(Product.variants),
        selectinload(Product.images),
        selectinload(Product.category),
        selectinload(Product.seller),
    )


async def get_seller_product(session: AsyncSession, seller_id: UUID, product_id: UUID) -> Product:
    product = await session.scalar(
        product_query()
        .where(Product.id == product_id, Product.seller_id == seller_id)
        .execution_options(populate_existing=True)
    )
    if product is None:
        raise LookupError("Product not found")
    return product


async def unique_product_slug(session: AsyncSession, title: str) -> str:
    base = slugify(title)[:60].strip("-") or "product"
    while True:
        slug = f"{base}-{secrets.token_hex(3)}"
        if not await session.scalar(select(Product.id).where(Product.slug == slug)):
            return slug


async def ensure_leaf_category(session: AsyncSession, category_id: UUID) -> Category:
    category = await session.get(Category, category_id)
    if category is None or not category.is_active:
        raise CatalogError("Choose a valid category")
    if category.parent_id is None:
        raise CatalogError("Choose a specific category, not just the department")
    return category


def variant_label(values: dict[str, str], options: list[dict]) -> str:
    if not values:
        return "Default"
    order = [o["name"] for o in options] or list(values)
    return " / ".join(values[n] for n in order if n in values)


def record_price_change(
    session: AsyncSession, variant: ProductVariant, new_price: int, user_id: UUID | None
) -> None:
    if variant.price == new_price:
        return
    if variant.id is not None and variant.price is not None:
        session.add(
            PriceHistory(
                variant_id=variant.id,
                old_price=variant.price,
                new_price=new_price,
                changed_by_id=user_id,
                changed_at=_now(),
            )
        )
    variant.price = new_price
    variant.price_updated_at = _now()
    # Keep the hidden offer floor valid when the price drops below it.
    if variant.min_offer_price is not None and variant.min_offer_price > new_price:
        variant.min_offer_price = new_price
    if variant.compare_at_price is not None and variant.compare_at_price <= new_price:
        variant.compare_at_price = None


def apply_product_input(
    session: AsyncSession, product: Product, body: ProductIn, user_id: UUID
) -> None:
    for field in (
        "title", "category_id", "description", "brand", "condition", "tags",
        "fulfilment_type", "lead_time_days", "is_negotiable", "allow_instalments",
        "is_returnable",
    ):  # fmt: skip
        setattr(product, field, getattr(body, field))
    product.options = [o.model_dump() for o in body.options]

    existing = {v.id: v for v in product.variants}
    keep: list[ProductVariant] = []
    for position, v in enumerate(body.variants):
        variant = existing.get(v.id) if v.id else None
        if v.id and variant is None:
            raise CatalogError("A variant in your request doesn't belong to this product")
        if variant is None:
            variant = ProductVariant(price=v.price, price_updated_at=_now())
            product.variants.append(variant)
        else:
            record_price_change(session, variant, v.price, user_id)
        variant.option_values = v.option_values
        variant.sku = v.sku
        variant.compare_at_price = v.compare_at_price
        variant.min_offer_price = v.min_offer_price
        variant.stock_quantity = v.stock_quantity
        variant.is_active = v.is_active
        variant.position = position
        keep.append(variant)
    # Variants removed from the form are deleted. Once orders exist (Phase 6) they'll be
    # deactivated instead, since order lines reference them.
    for variant in list(product.variants):
        if variant not in keep:
            product.variants.remove(variant)


def publish_blockers(product: Product, seller: SellerProfile) -> list[str]:
    blockers = []
    if seller.verification_status != VerificationStatus.VERIFIED:
        blockers.append("Your store must be verified before products go live")
    if not product.images:
        blockers.append("Add at least one photo")
    if not any(v.is_active for v in product.variants):
        blockers.append("At least one variant must be available")
    if len(product.description.strip()) < 20:
        blockers.append("Write a description of at least 20 characters")
    return blockers


def set_status(product: Product, seller: SellerProfile, status: ProductStatus) -> None:
    if status == ProductStatus.ACTIVE:
        if blockers := publish_blockers(product, seller):
            raise CatalogError(blockers[0])
        product.published_at = product.published_at or _now()
    product.status = status


def round_price(kobo: float, round_to_naira: int) -> int:
    step = round_to_naira * 100
    return max(step, math.floor(kobo / step + 0.5) * step)


def bulk_new_price(current: int, mode: str, value: float, round_to_naira: int) -> int:
    if mode == "percent":
        raw = current * (1 + value / 100)
    elif mode == "amount":
        raw = current + value
    else:
        raw = value
    return round_price(raw, round_to_naira)


# ---------- serialisers ----------


def image_out(img) -> ImageOut:
    return ImageOut(
        id=img.id,
        url=public_url(img.key_full),
        thumb_url=public_url(img.key_thumb),
        width=img.width,
        height=img.height,
        alt=img.alt,
        position=img.position,
    )


def variant_out(v: ProductVariant, options: list[dict]) -> VariantOut:
    return VariantOut(
        id=v.id,
        option_values=v.option_values,
        label=variant_label(v.option_values, options),
        sku=v.sku,
        price=v.price,
        compare_at_price=v.compare_at_price,
        min_offer_price=v.min_offer_price,
        stock_quantity=v.stock_quantity,
        is_active=v.is_active,
        price_updated_at=v.price_updated_at,
    )


def product_out(p: Product) -> ProductOut:
    return ProductOut(
        id=p.id,
        title=p.title,
        slug=p.slug,
        short_code=p.short_code,
        description=p.description,
        brand=p.brand,
        condition=p.condition,
        tags=p.tags,
        category=CategoryRef.model_validate(p.category),
        fulfilment_type=p.fulfilment_type,
        lead_time_days=p.lead_time_days,
        is_negotiable=p.is_negotiable,
        allow_instalments=p.allow_instalments,
        is_returnable=p.is_returnable,
        options=p.options,
        status=p.status,
        published_at=p.published_at,
        created_at=p.created_at,
        updated_at=p.updated_at,
        variants=[variant_out(v, p.options) for v in p.variants],
        images=[image_out(i) for i in p.images],
        publish_blockers=publish_blockers(p, p.seller),
    )


def list_item(p: Product) -> ProductListItem:
    prices = [v.price for v in p.variants if v.is_active] or [v.price for v in p.variants] or [0]
    stock = (
        None
        if p.fulfilment_type == FulfilmentType.ON_REQUEST
        else sum(v.stock_quantity or 0 for v in p.variants if v.is_active)
    )
    return ProductListItem(
        id=p.id,
        title=p.title,
        slug=p.slug,
        short_code=p.short_code,
        status=p.status,
        fulfilment_type=p.fulfilment_type,
        is_negotiable=p.is_negotiable,
        thumb_url=public_url(p.images[0].key_thumb) if p.images else None,
        price_min=min(prices),
        price_max=max(prices),
        total_stock=stock,
        updated_at=p.updated_at,
        variants=[variant_out(v, p.options) for v in p.variants],
    )


async def status_counts(session: AsyncSession, seller_id: UUID) -> dict[str, int]:
    rows = await session.execute(
        select(Product.status, func.count())
        .where(Product.seller_id == seller_id)
        .group_by(Product.status)
    )
    counts = {s.value: 0 for s in ProductStatus}
    for status, n in rows:
        counts[status.value] = n
    return counts
