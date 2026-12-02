"""Seller onboarding (the /sell wizard): profile → KYC documents → submit for review."""

import asyncio
from typing import Annotated
from uuid import UUID

from fastapi import (
    APIRouter,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
    status,
)
from fastapi.responses import FileResponse

from app.api.deps import CurrentUser, SessionDep
from app.core.storage import UploadRejected, storage, validate_upload
from app.crud.user import get_user_with_profile
from app.models import DocumentType, SellerDocument, SellerProfile, User, UserRole
from app.schemas.seller import (
    SLUG_RE,
    InviteCheck,
    SellerProfileIn,
    SellerProfileOut,
    SignupStatus,
    SlugAvailability,
)
from app.services import auth_service, pilot, seller_invites, seller_service

router = APIRouter(prefix="/sellers", tags=["sellers"])


def profile_out(profile: SellerProfile) -> SellerProfileOut:
    return SellerProfileOut.model_validate(
        {
            **{
                c: getattr(profile, c) for c in SellerProfileOut.model_fields if hasattr(profile, c)
            },
            "documents": profile.documents,
            "required_documents": seller_service.required_documents(profile),
        }
    )


def _my_profile(user: User) -> SellerProfile:
    if user.seller_profile is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "You haven't started a seller profile yet")
    return user.seller_profile


def _editable(profile: SellerProfile) -> None:
    try:
        seller_service.ensure_editable(profile)
    except seller_service.SellerStateError as e:
        raise HTTPException(status.HTTP_409_CONFLICT, str(e)) from None


@router.get("/signup-status", response_model=SignupStatus)
async def signup_status(session: SessionDep) -> SignupStatus:
    """Whether applying to sell needs an invite link (public: the Sell page asks)."""
    return SignupStatus(invite_only=await pilot.flag(session, "seller_invite_only"))


@router.get("/invite/{code}", response_model=InviteCheck)
async def check_invite(code: str, session: SessionDep) -> InviteCheck:
    return InviteCheck(valid=await seller_invites.is_open(session, code))


@router.get("/slug-availability", response_model=SlugAvailability)
async def check_slug(
    session: SessionDep, user: CurrentUser, slug: Annotated[str, Query(max_length=40)]
) -> SlugAvailability:
    slug = slug.strip().lower()
    ok = bool(SLUG_RE.match(slug)) and await seller_service.slug_available(
        session, slug, user.seller_profile
    )
    return SlugAvailability(slug=slug, available=ok)


@router.post("/me", response_model=SellerProfileOut, status_code=status.HTTP_201_CREATED)
async def become_seller(
    body: SellerProfileIn,
    user: CurrentUser,
    session: SessionDep,
    response: Response,
    request: Request,
) -> SellerProfileOut:
    """Adds the seller role to the current account and creates a draft seller profile."""
    if user.seller_profile is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "You already have a seller profile")
    if body.slug and not await seller_service.slug_available(session, body.slug, None):
        raise HTTPException(status.HTTP_409_CONFLICT, "That store link is taken")
    if not user.has_role(UserRole.ADMIN) and await pilot.flag(session, "seller_invite_only"):
        try:
            await seller_invites.consume(session, body.invite_code, user)
        except seller_invites.InviteError as e:
            raise HTTPException(e.status, e.detail) from None
    data = body.model_dump(exclude={"invite_code"})
    data["slug"] = body.slug or await seller_service.unique_slug(session, body.store_name, None)
    session.add(SellerProfile(user_id=user.id, **data))
    if not user.has_role(UserRole.SELLER):
        user.roles = [*user.roles, UserRole.SELLER.value]
    await session.commit()

    fresh = await get_user_with_profile(session, user.id)
    assert fresh and fresh.seller_profile
    # The new token carries the seller role.
    auth_service.refresh_access_only(response, fresh, getattr(request.state, "mfa", False))
    return profile_out(fresh.seller_profile)


@router.get("/me", response_model=SellerProfileOut | None)
async def read_my_profile(user: CurrentUser) -> SellerProfileOut | None:
    """The current user's seller profile, or null if they haven't started one (a normal state,
    so it's not reported as an error)."""
    return profile_out(user.seller_profile) if user.seller_profile else None


@router.patch("/me", response_model=SellerProfileOut)
async def update_my_profile(
    body: SellerProfileIn, user: CurrentUser, session: SessionDep
) -> SellerProfileOut:
    profile = _my_profile(user)
    _editable(profile)
    data = body.model_dump(exclude={"invite_code"})
    if body.slug and body.slug != profile.slug:
        if not await seller_service.slug_available(session, body.slug, profile):
            raise HTTPException(status.HTTP_409_CONFLICT, "That store link is taken")
    else:
        data["slug"] = profile.slug
    for field, value in data.items():
        setattr(profile, field, value)
    await session.commit()
    fresh = await get_user_with_profile(session, user.id)
    assert fresh and fresh.seller_profile
    return profile_out(fresh.seller_profile)


@router.post("/me/documents", response_model=SellerProfileOut)
async def upload_document(
    user: CurrentUser,
    session: SessionDep,
    doc_type: Annotated[DocumentType, Form()],
    file: Annotated[UploadFile, File()],
) -> SellerProfileOut:
    """Upload (or replace) one KYC document. JPG, PNG, WEBP or PDF up to the size limit."""
    profile = _my_profile(user)
    _editable(profile)
    data = await file.read()
    try:
        content_type, ext = validate_upload(data)
    except UploadRejected as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(e)) from None

    for existing in [d for d in profile.documents if d.doc_type == doc_type]:
        await asyncio.to_thread(storage.delete, existing.storage_key)
        profile.documents.remove(existing)
    await session.flush()

    key = await asyncio.to_thread(storage.save, f"kyc/{profile.id}", data, ext)
    profile.documents.append(
        SellerDocument(
            doc_type=doc_type,
            storage_key=key,
            original_name=(file.filename or f"{doc_type.value}.{ext}")[:255],
            content_type=content_type,
            size_bytes=len(data),
        )
    )
    await session.commit()
    fresh = await get_user_with_profile(session, user.id)
    assert fresh and fresh.seller_profile
    return profile_out(fresh.seller_profile)


@router.delete("/me/documents/{doc_id}", response_model=SellerProfileOut)
async def delete_document(doc_id: UUID, user: CurrentUser, session: SessionDep):
    profile = _my_profile(user)
    _editable(profile)
    doc = next((d for d in profile.documents if d.id == doc_id), None)
    if doc is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found")
    await asyncio.to_thread(storage.delete, doc.storage_key)
    profile.documents.remove(doc)
    await session.commit()
    fresh = await get_user_with_profile(session, user.id)
    assert fresh and fresh.seller_profile
    return profile_out(fresh.seller_profile)


@router.get("/me/documents/{doc_id}/file", response_class=FileResponse)
async def my_document_file(doc_id: UUID, user: CurrentUser) -> FileResponse:
    profile = _my_profile(user)
    doc = next((d for d in profile.documents if d.id == doc_id), None)
    if doc is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found")
    return await document_response(doc)


@router.post("/me/submit", response_model=SellerProfileOut)
async def submit_for_review(user: CurrentUser, session: SessionDep) -> SellerProfileOut:
    profile = _my_profile(user)
    try:
        seller_service.submit(profile)
    except seller_service.SellerStateError as e:
        raise HTTPException(status.HTTP_409_CONFLICT, str(e)) from None
    await session.commit()
    fresh = await get_user_with_profile(session, user.id)
    assert fresh and fresh.seller_profile
    return profile_out(fresh.seller_profile)


async def document_response(doc: SellerDocument) -> FileResponse:
    path = await asyncio.to_thread(storage.path_for, doc.storage_key)
    if not path.exists():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "File missing from storage")
    return FileResponse(
        path,
        media_type=doc.content_type,
        filename=doc.original_name,
        content_disposition_type="inline",
        headers={"Cache-Control": "private, no-store"},
    )
