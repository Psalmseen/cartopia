"""Pilot controls: who may apply to sell, a pause on checkout, and whether payments are live."""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.api.deps import AdminUser, SessionDep
from app.models import SellerInvite, User
from app.services import pilot, seller_invites

router = APIRouter(tags=["pilot"])


class PlatformStatus(BaseModel):
    checkout_paused: bool
    payments_mode: Literal["live", "test"]


@router.get("/platform/status", response_model=PlatformStatus)
async def platform_status(session: SessionDep) -> PlatformStatus:
    """Public: the checkout shows a notice while paused, and while payments are only a test."""
    return PlatformStatus(
        checkout_paused=await pilot.flag(session, "checkout_paused"),
        payments_mode=pilot.payments_mode(),
    )


class PilotOut(PlatformStatus):
    seller_invite_only: bool
    manual_payouts: bool


class PilotIn(BaseModel):
    seller_invite_only: bool | None = None
    checkout_paused: bool | None = None
    manual_payouts: bool | None = None


async def _pilot(session) -> PilotOut:
    return PilotOut(
        seller_invite_only=await pilot.flag(session, "seller_invite_only"),
        checkout_paused=await pilot.flag(session, "checkout_paused"),
        manual_payouts=await pilot.flag(session, "manual_payouts"),
        payments_mode=pilot.payments_mode(),
    )


@router.get("/admin/pilot", response_model=PilotOut)
async def read_pilot(_: AdminUser, session: SessionDep) -> PilotOut:
    return await _pilot(session)


@router.put("/admin/pilot", response_model=PilotOut)
async def write_pilot(body: PilotIn, admin: AdminUser, session: SessionDep) -> PilotOut:
    for key, value in body.model_dump(exclude_none=True).items():
        await pilot.set_flag(session, key, value, admin.id)
    await session.commit()
    return await _pilot(session)


class InviteOut(BaseModel):
    id: UUID
    code: str
    note: str
    state: seller_invites.State
    created_at: datetime
    expires_at: datetime
    used_by: str | None = Field(default=None, description="Email of whoever used it")
    used_at: datetime | None = None


class InviteIn(BaseModel):
    note: str = Field(default="", max_length=80)
    days: int = Field(default=14, ge=1, le=60)


def _out(invite: SellerInvite, used_by: str | None = None) -> InviteOut:
    return InviteOut(
        id=invite.id,
        code=invite.code,
        note=invite.note,
        state=seller_invites.state(invite),
        created_at=invite.created_at,
        expires_at=invite.expires_at,
        used_by=used_by,
        used_at=invite.used_at,
    )


@router.get("/admin/seller-invites", response_model=list[InviteOut])
async def list_invites(
    _: AdminUser,
    session: SessionDep,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
) -> list[InviteOut]:
    invites = list(
        await session.scalars(
            select(SellerInvite).order_by(SellerInvite.created_at.desc()).limit(limit)
        )
    )
    users = {
        u.id: u.email
        for u in await session.scalars(
            select(User).where(User.id.in_([i.used_by_id for i in invites if i.used_by_id]))
        )
    }
    return [_out(i, users.get(i.used_by_id) if i.used_by_id else None) for i in invites]


@router.post("/admin/seller-invites", response_model=InviteOut, status_code=201)
async def create_invite(body: InviteIn, admin: AdminUser, session: SessionDep) -> InviteOut:
    invite = await seller_invites.create(session, admin, body.note, body.days)
    await session.commit()
    return _out(invite)


@router.post("/admin/seller-invites/{invite_id}/revoke", response_model=InviteOut)
async def revoke_invite(invite_id: UUID, admin: AdminUser, session: SessionDep) -> InviteOut:
    invite = await session.get(SellerInvite, invite_id)
    if invite is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Invite not found")
    await seller_invites.revoke(session, invite, admin)
    await session.commit()
    return _out(invite)
