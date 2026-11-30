"""Branded storefronts: public reads for the store site, and the seller's editor."""

import asyncio
from typing import Annotated

from fastapi import (
    APIRouter,
    File,
    Form,
    HTTPException,
    Path,
    Query,
    Response,
    UploadFile,
    status,
)

from app.api.deps import SellerUser, SessionDep
from app.core.storage import UploadRejected
from app.models import SellerProfile, Storefront, User, VerificationStatus
from app.schemas.storefront import (
    AssetKind,
    CollectionSection,
    PublicStorefront,
    ResolvedDomain,
    SectionId,
    SectionOptions,
    SellerStorefront,
    StoreCollection,
    StorefrontConfigIn,
    StoreLayoutOut,
)
from app.services import domain_service, section_service
from app.services import storefront_service as svc
from app.services.errors import OrderError
from app.services.subscription_service import is_premium

router = APIRouter(tags=["storefronts"])


async def _public_seller(session: SessionDep, slug: str) -> SellerProfile:
    seller = await svc.verified_seller(session, slug)
    if seller is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Store not found")
    return seller


@router.get("/storefronts/resolve", response_model=ResolvedDomain)
async def resolve_domain(
    session: SessionDep, host: Annotated[str, Query(max_length=253)]
) -> ResolvedDomain:
    """Which store a seller's own domain shows (used by the web server to route requests)."""
    found = await domain_service.resolve(session, host)
    if found is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No store uses this domain")
    return ResolvedDomain(slug=found[0], redirect=found[1])


@router.get("/storefronts/{slug}", response_model=PublicStorefront)
async def public_storefront(slug: str, session: SessionDep) -> PublicStorefront:
    """What `{slug}.cartopia.ng` renders: published branding only, for verified stores only."""
    seller = await _public_seller(session, slug)
    config, updated = await svc.live_config(session, seller)
    categories = await svc.store_categories(session, seller.id)
    storefront = await svc.find(session, seller.id)
    return PublicStorefront(
        slug=seller.slug,
        store_name=seller.store_name,
        city=seller.city,
        state=seller.state,
        config=svc.config_out(config),
        categories=categories,
        product_count=sum(c.count for c in categories),
        updated_at=updated,
        premium=is_premium(storefront),
        domain=await domain_service.active_hostname(session, storefront),
    )


async def _live_sections(session: SessionDep, seller: SellerProfile) -> list:
    """The published sections of a premium store; other stores use the standard layout."""
    storefront = await svc.find(session, seller.id)
    if not is_premium(storefront) or storefront.published_config is None:
        return []
    return svc.sections_of(storefront.published_config)


@router.get("/storefronts/{slug}/layout", response_model=StoreLayoutOut)
async def storefront_layout(slug: str, session: SessionDep) -> StoreLayoutOut:
    seller = await _public_seller(session, slug)
    sections = [s for s in await _live_sections(session, seller) if not s.hidden]
    if not sections:
        return StoreLayoutOut(sections=None)
    return StoreLayoutOut(sections=await section_service.resolve(session, seller, sections))


@router.get("/storefronts/{slug}/collections/{section_id}", response_model=StoreCollection)
async def storefront_collection(
    slug: str, section_id: SectionId, session: SessionDep
) -> StoreCollection:
    seller = await _public_seller(session, slug)
    for section in await _live_sections(session, seller):
        if section.id == section_id and isinstance(section, CollectionSection):
            if section.hidden:
                break
            products = await section_service.collection_products(
                session, seller, section, section_service.COLLECTION_PAGE
            )
            return StoreCollection(title=section.title or "Collection", products=products)
    raise HTTPException(status.HTTP_404_NOT_FOUND, "Collection not found")


@router.get("/storefronts/{slug}/icon/{size}.png", response_class=Response)
async def storefront_icon(slug: str, size: Annotated[int, Path()], session: SessionDep):
    if size not in (180, 192, 512):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown icon size")
    seller = await _public_seller(session, slug)
    config, _ = await svc.live_config(session, seller)
    return Response(
        await asyncio.to_thread(svc.app_icon, config, seller.store_name, size),
        media_type="image/png",
        headers={"Cache-Control": "public, max-age=300"},
    )


# ---------- seller editor ----------


def _seller(user: User) -> SellerProfile:
    if user.seller_profile is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Set up your seller profile first")
    return user.seller_profile


async def _editor_view(
    session: SessionDep, seller: SellerProfile, storefront: Storefront
) -> SellerStorefront:
    published = storefront.published_config
    return SellerStorefront(
        slug=seller.slug,
        store_name=seller.store_name,
        verified=seller.verification_status == VerificationStatus.VERIFIED,
        draft=svc.seller_config_out(storefront.draft_config),
        published=svc.seller_config_out(published) if published else None,
        published_at=storefront.published_at,
        has_unpublished_changes=svc.has_unpublished_changes(storefront),
        premium=is_premium(storefront),
        domain=await domain_service.active_hostname(session, storefront),
    )


@router.get("/seller/storefront", response_model=SellerStorefront)
async def my_storefront(user: SellerUser, session: SessionDep) -> SellerStorefront:
    seller = _seller(user)
    storefront = await svc.get_or_create(session, seller)
    await session.commit()
    return await _editor_view(session, seller, storefront)


@router.put("/seller/storefront/draft", response_model=SellerStorefront)
async def save_draft(
    body: StorefrontConfigIn, user: SellerUser, session: SessionDep
) -> SellerStorefront:
    seller = _seller(user)
    storefront = await svc.get_or_create(session, seller)
    storefront.draft_config = _merged(storefront, body)
    await session.commit()
    return await _editor_view(session, seller, storefront)


def _merged(storefront: Storefront, body: StorefrontConfigIn) -> dict:
    try:
        return svc.merge_draft(storefront, body, premium=is_premium(storefront))
    except OrderError as e:
        raise HTTPException(e.status, e.detail) from None


@router.post("/seller/storefront/preview", response_model=StoreLayoutOut)
async def preview_layout(
    body: StorefrontConfigIn, user: SellerUser, session: SessionDep
) -> StoreLayoutOut:
    """What unsaved sections would show. Nothing is stored."""
    seller = _seller(user)
    storefront = await svc.get_or_create(session, seller)
    sections = svc.sections_of(_merged(storefront, body))
    resolved = (
        await section_service.resolve(session, seller, sections)
        if sections and is_premium(storefront)
        else None
    )
    await session.commit()
    return StoreLayoutOut(sections=resolved)


@router.get("/seller/storefront/options", response_model=SectionOptions)
async def section_options(user: SellerUser, session: SessionDep) -> SectionOptions:
    return await section_service.options(session, _seller(user))


@router.post("/seller/storefront/publish", response_model=SellerStorefront)
async def publish(user: SellerUser, session: SessionDep) -> SellerStorefront:
    """Make the draft live. Unverified sellers can publish; the store appears once verified."""
    seller = _seller(user)
    storefront = await svc.get_or_create(session, seller)
    stale = svc.publish(storefront)
    await session.commit()
    await asyncio.to_thread(svc.delete_files, stale)
    return await _editor_view(session, seller, storefront)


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
        key = await asyncio.to_thread(svc.store_asset, await file.read(), kind, seller.id)
    except UploadRejected as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(e)) from None
    previous = storefront.draft_config
    storefront.draft_config = {**previous, svc.ASSET_KEY[kind]: key}
    stale = svc.unreferenced(previous, storefront)
    await session.commit()
    await asyncio.to_thread(svc.delete_files, stale)
    return await _editor_view(session, seller, storefront)


@router.delete("/seller/storefront/assets/{kind}", response_model=SellerStorefront)
async def remove_asset(kind: AssetKind, user: SellerUser, session: SessionDep) -> SellerStorefront:
    seller = _seller(user)
    storefront = await svc.get_or_create(session, seller)
    previous = storefront.draft_config
    storefront.draft_config = {k: v for k, v in previous.items() if k != svc.ASSET_KEY[kind]}
    stale = svc.unreferenced(previous, storefront)
    await session.commit()
    await asyncio.to_thread(svc.delete_files, stale)
    return await _editor_view(session, seller, storefront)
