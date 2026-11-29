"""Branded storefronts: public reads for the store site, and the seller's brand kit editor."""

from typing import Annotated

from fastapi import APIRouter, File, Form, HTTPException, Path, Response, UploadFile, status

from app.api.deps import SellerUser, SessionDep
from app.core.storage import UploadRejected
from app.models import SellerProfile, Storefront, User, VerificationStatus
from app.schemas.storefront import (
    AssetKind,
    PublicStorefront,
    SellerStorefront,
    StorefrontConfigIn,
)
from app.services import storefront_service as svc

router = APIRouter(tags=["storefronts"])


async def _public_seller(session: SessionDep, slug: str) -> SellerProfile:
    seller = await svc.verified_seller(session, slug)
    if seller is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Store not found")
    return seller


@router.get("/storefronts/{slug}", response_model=PublicStorefront)
async def public_storefront(slug: str, session: SessionDep) -> PublicStorefront:
    """What `{slug}.cartopia.ng` renders: published branding only, for verified stores only."""
    seller = await _public_seller(session, slug)
    config, updated = await svc.live_config(session, seller)
    categories = await svc.store_categories(session, seller.id)
    return PublicStorefront(
        slug=seller.slug,
        store_name=seller.store_name,
        city=seller.city,
        state=seller.state,
        config=svc.config_out(config),
        categories=categories,
        product_count=sum(c.count for c in categories),
        updated_at=updated,
    )


@router.get("/storefronts/{slug}/icon/{size}.png", response_class=Response)
async def storefront_icon(slug: str, size: Annotated[int, Path()], session: SessionDep):
    if size not in (180, 192, 512):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown icon size")
    seller = await _public_seller(session, slug)
    config, _ = await svc.live_config(session, seller)
    return Response(
        svc.app_icon(config, seller.store_name, size),
        media_type="image/png",
        headers={"Cache-Control": "public, max-age=300"},
    )


# ---------- seller editor ----------


def _seller(user: User) -> SellerProfile:
    if user.seller_profile is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Set up your seller profile first")
    return user.seller_profile


def _editor_view(seller: SellerProfile, storefront: Storefront) -> SellerStorefront:
    published = storefront.published_config
    return SellerStorefront(
        slug=seller.slug,
        store_name=seller.store_name,
        verified=seller.verification_status == VerificationStatus.VERIFIED,
        draft=svc.config_out(storefront.draft_config),
        published=svc.config_out(published) if published else None,
        published_at=storefront.published_at,
        has_unpublished_changes=svc.has_unpublished_changes(storefront),
    )


@router.get("/seller/storefront", response_model=SellerStorefront)
async def my_storefront(user: SellerUser, session: SessionDep) -> SellerStorefront:
    seller = _seller(user)
    storefront = await svc.get_or_create(session, seller)
    await session.commit()
    return _editor_view(seller, storefront)


@router.put("/seller/storefront/draft", response_model=SellerStorefront)
async def save_draft(
    body: StorefrontConfigIn, user: SellerUser, session: SessionDep
) -> SellerStorefront:
    seller = _seller(user)
    storefront = await svc.get_or_create(session, seller)
    svc.save_draft(storefront, body)
    await session.commit()
    return _editor_view(seller, storefront)


@router.post("/seller/storefront/publish", response_model=SellerStorefront)
async def publish(user: SellerUser, session: SessionDep) -> SellerStorefront:
    """Make the draft live. Unverified sellers can publish; the store appears once verified."""
    seller = _seller(user)
    storefront = await svc.get_or_create(session, seller)
    svc.publish(storefront)
    await session.commit()
    return _editor_view(seller, storefront)


@router.post("/seller/storefront/assets", response_model=SellerStorefront)
async def upload_asset(
    user: SellerUser,
    session: SessionDep,
    kind: Annotated[AssetKind, Form()],
    file: Annotated[UploadFile, File()],
) -> SellerStorefront:
    seller = _seller(user)
    storefront = await svc.get_or_create(session, seller)
    try:
        key = svc.store_asset(await file.read(), kind, seller.id)
    except UploadRejected as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(e)) from None
    previous = storefront.draft_config
    storefront.draft_config = {**previous, svc.ASSET_KEY[kind]: key}
    svc.delete_unreferenced(previous, storefront)
    await session.commit()
    return _editor_view(seller, storefront)


@router.delete("/seller/storefront/assets/{kind}", response_model=SellerStorefront)
async def remove_asset(kind: AssetKind, user: SellerUser, session: SessionDep) -> SellerStorefront:
    seller = _seller(user)
    storefront = await svc.get_or_create(session, seller)
    previous = storefront.draft_config
    storefront.draft_config = {k: v for k, v in previous.items() if k != svc.ASSET_KEY[kind]}
    svc.delete_unreferenced(previous, storefront)
    await session.commit()
    return _editor_view(seller, storefront)
