"""Seller catalogue: products, variants, images and pricing (plan Phase 2)."""

import asyncio
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, File, Form, HTTPException, Query, Response, UploadFile, status
from sqlalchemy import func, or_, select

from app.api.deps import SellerUser, SessionDep
from app.core.storage import UploadRejected
from app.models import (
    PriceHistory,
    Product,
    ProductImage,
    ProductStatus,
    ProductVariant,
    SellerProfile,
    User,
)
from app.schemas.product import (
    BulkPriceIn,
    BulkPriceResult,
    ImageOrderIn,
    PriceHistoryOut,
    PriceUpdateIn,
    ProductIn,
    ProductOut,
    ProductPage,
    StockUpdateIn,
    VariantOut,
)
from app.services import catalog_service as svc
from app.services.image_service import delete_product_image, process_product_image

router = APIRouter(prefix="/seller", tags=["seller catalogue"])


def _seller(user: User) -> SellerProfile:
    if user.seller_profile is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Set up your seller profile first")
    return user.seller_profile


async def _product(session, user: User, product_id: UUID) -> Product:
    try:
        return await svc.get_seller_product(session, _seller(user).id, product_id)
    except LookupError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Product not found") from None


def _bad(e: Exception) -> HTTPException:
    return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(e))


async def _reload(session, user: User, product_id: UUID) -> ProductOut:
    return svc.product_out(await _product(session, user, product_id))


@router.get("/products", response_model=ProductPage)
async def list_products(
    user: SellerUser,
    session: SessionDep,
    status_: Annotated[ProductStatus | None, Query(alias="status")] = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ProductPage:
    seller = _seller(user)
    where = [Product.seller_id == seller.id]
    if status_:
        where.append(Product.status == status_)
    if q:
        like = f"%{q.strip()}%"
        where.append(or_(Product.title.ilike(like), Product.brand.ilike(like)))
    total = await session.scalar(select(func.count()).select_from(Product).where(*where))
    rows = await session.scalars(
        svc.product_query()
        .where(*where)
        .order_by(Product.updated_at.desc())
        .limit(limit)
        .offset(offset)
    )
    return ProductPage(
        items=[svc.list_item(p) for p in rows],
        total=total or 0,
        counts=await svc.status_counts(session, seller.id),
    )


@router.post("/products", response_model=ProductOut, status_code=status.HTTP_201_CREATED)
async def create_product(body: ProductIn, user: SellerUser, session: SessionDep) -> ProductOut:
    seller = _seller(user)
    try:
        await svc.ensure_leaf_category(session, body.category_id)
    except svc.CatalogError as e:
        raise _bad(e) from None
    product = Product(
        seller_id=seller.id,
        slug=await svc.unique_product_slug(session, body.title),
        status=ProductStatus.DRAFT,
        variants=[],
        images=[],
    )
    session.add(product)
    svc.apply_product_input(session, product, body, user.id)
    await session.commit()
    return await _reload(session, user, product.id)


@router.get("/products/{product_id}", response_model=ProductOut)
async def get_product(product_id: UUID, user: SellerUser, session: SessionDep) -> ProductOut:
    return svc.product_out(await _product(session, user, product_id))


@router.put("/products/{product_id}", response_model=ProductOut)
async def update_product(
    product_id: UUID, body: ProductIn, user: SellerUser, session: SessionDep
) -> ProductOut:
    product = await _product(session, user, product_id)
    try:
        await svc.ensure_leaf_category(session, body.category_id)
        svc.apply_product_input(session, product, body, user.id)
        if product.status == ProductStatus.ACTIVE and svc.publish_blockers(product, product.seller):
            product.status = ProductStatus.DRAFT  # e.g. all variants switched off
    except svc.CatalogError as e:
        raise _bad(e) from None
    await session.commit()
    return await _reload(session, user, product_id)


@router.delete("/products/{product_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_product(product_id: UUID, user: SellerUser, session: SessionDep) -> Response:
    product = await _product(session, user, product_id)
    if product.status != ProductStatus.DRAFT:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Only drafts can be deleted. Archive it instead."
        )
    for img in product.images:
        await asyncio.to_thread(delete_product_image, img.key_full, img.key_thumb)
    await session.delete(product)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


async def _set_status(product_id: UUID, user: User, session, new: ProductStatus) -> ProductOut:
    product = await _product(session, user, product_id)
    try:
        svc.set_status(product, product.seller, new)
    except svc.CatalogError as e:
        raise HTTPException(status.HTTP_409_CONFLICT, str(e)) from None
    await session.commit()
    return await _reload(session, user, product_id)


@router.post("/products/{product_id}/publish", response_model=ProductOut)
async def publish(product_id: UUID, user: SellerUser, session: SessionDep) -> ProductOut:
    return await _set_status(product_id, user, session, ProductStatus.ACTIVE)


@router.post("/products/{product_id}/unpublish", response_model=ProductOut)
async def unpublish(product_id: UUID, user: SellerUser, session: SessionDep) -> ProductOut:
    return await _set_status(product_id, user, session, ProductStatus.DRAFT)


@router.post("/products/{product_id}/archive", response_model=ProductOut)
async def archive(product_id: UUID, user: SellerUser, session: SessionDep) -> ProductOut:
    return await _set_status(product_id, user, session, ProductStatus.ARCHIVED)


# ---------- images ----------


@router.post("/products/{product_id}/images", response_model=ProductOut)
async def upload_image(
    product_id: UUID,
    user: SellerUser,
    session: SessionDep,
    file: Annotated[UploadFile, File()],
    alt: Annotated[str | None, Form(max_length=140)] = None,
) -> ProductOut:
    product = await _product(session, user, product_id)
    if len(product.images) >= svc.MAX_IMAGES:
        raise HTTPException(status.HTTP_409_CONFLICT, f"You can add up to {svc.MAX_IMAGES} photos")
    try:
        stored = await asyncio.to_thread(
            process_product_image, await file.read(), f"products/{product.id}"
        )
    except UploadRejected as e:
        raise _bad(e) from None
    product.images.append(
        ProductImage(
            key_full=stored.key_full,
            key_thumb=stored.key_thumb,
            width=stored.width,
            height=stored.height,
            alt=alt,
            position=len(product.images),
        )
    )
    await session.commit()
    return await _reload(session, user, product_id)


@router.put("/products/{product_id}/images/order", response_model=ProductOut)
async def reorder_images(
    product_id: UUID, body: ImageOrderIn, user: SellerUser, session: SessionDep
) -> ProductOut:
    product = await _product(session, user, product_id)
    by_id = {i.id: i for i in product.images}
    if set(body.image_ids) != set(by_id):
        raise _bad(ValueError("Send every image id exactly once"))
    for position, image_id in enumerate(body.image_ids):
        by_id[image_id].position = position
    await session.commit()
    return await _reload(session, user, product_id)


@router.delete("/products/{product_id}/images/{image_id}", response_model=ProductOut)
async def delete_image(
    product_id: UUID, image_id: UUID, user: SellerUser, session: SessionDep
) -> ProductOut:
    product = await _product(session, user, product_id)
    image = next((i for i in product.images if i.id == image_id), None)
    if image is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Image not found")
    if product.status == ProductStatus.ACTIVE and len(product.images) == 1:
        raise HTTPException(status.HTTP_409_CONFLICT, "Live products need at least one photo")
    await asyncio.to_thread(delete_product_image, image.key_full, image.key_thumb)
    product.images.remove(image)
    for position, img in enumerate(product.images):
        img.position = position
    await session.commit()
    return await _reload(session, user, product_id)


# ---------- variants: quick price / stock edits ----------


async def _variant(session, user: User, variant_id: UUID) -> tuple[ProductVariant, Product]:
    seller = _seller(user)
    variant = await session.get(ProductVariant, variant_id)
    product = await session.get(Product, variant.product_id) if variant else None
    if variant is None or product is None or product.seller_id != seller.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Variant not found")
    return variant, product


@router.patch("/variants/{variant_id}/price", response_model=VariantOut)
async def update_price(
    variant_id: UUID, body: PriceUpdateIn, user: SellerUser, session: SessionDep
) -> VariantOut:
    variant, product = await _variant(session, user, variant_id)
    if body.compare_at_price is not None and body.compare_at_price <= body.price:
        raise _bad(ValueError("The 'was' price must be higher than the selling price"))
    svc.record_price_change(session, variant, body.price, user.id)
    variant.compare_at_price = body.compare_at_price
    await session.commit()
    await session.refresh(variant)
    return svc.variant_out(variant, product.options)


@router.patch("/variants/{variant_id}/stock", response_model=VariantOut)
async def update_stock(
    variant_id: UUID, body: StockUpdateIn, user: SellerUser, session: SessionDep
) -> VariantOut:
    variant, product = await _variant(session, user, variant_id)
    if product.fulfilment_type.value == "on_request":
        raise HTTPException(status.HTTP_409_CONFLICT, "Pre-order products don't track stock")
    variant.stock_quantity = body.stock_quantity
    await session.commit()
    await session.refresh(variant)
    return svc.variant_out(variant, product.options)


@router.post("/variants/bulk-price", response_model=BulkPriceResult)
async def bulk_price(body: BulkPriceIn, user: SellerUser, session: SessionDep) -> BulkPriceResult:
    """Change many prices at once, e.g. "+10%, rounded to the nearest ₦100" when costs rise."""
    seller = _seller(user)
    rows = (
        await session.execute(
            select(ProductVariant, Product)
            .join(Product, Product.id == ProductVariant.product_id)
            .where(ProductVariant.id.in_(body.variant_ids), Product.seller_id == seller.id)
        )
    ).all()
    if len(rows) != len(set(body.variant_ids)):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Some variants weren't found")
    for variant, _ in rows:
        new = svc.bulk_new_price(variant.price, body.mode, body.value, body.round_to_naira)
        svc.record_price_change(session, variant, new, user.id)
    await session.commit()
    out = []
    for variant, product in rows:
        await session.refresh(variant)
        out.append(svc.variant_out(variant, product.options))
    return BulkPriceResult(updated=len(out), variants=out)


@router.get("/variants/{variant_id}/price-history", response_model=list[PriceHistoryOut])
async def price_history(variant_id: UUID, user: SellerUser, session: SessionDep):
    await _variant(session, user, variant_id)
    rows = await session.scalars(
        select(PriceHistory)
        .where(PriceHistory.variant_id == variant_id)
        .order_by(PriceHistory.changed_at.desc())
        .limit(50)
    )
    return list(rows)
