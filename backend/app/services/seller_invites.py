"""Invitations to apply as a seller."""

import secrets
from datetime import UTC, datetime, timedelta
from typing import Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import SellerInvite, User
from app.services.platform import audit

State = Literal["open", "used", "expired", "revoked"]
INVITE_ONLY_MESSAGE = (
    "Selling on Cartopia is by invitation for now. Ask us for an invite link, then open it."
)


class InviteError(Exception):
    def __init__(self, detail: str, status: int = 403) -> None:
        super().__init__(detail)
        self.detail, self.status = detail, status


def state(invite: SellerInvite, now: datetime | None = None) -> State:
    if invite.revoked_at:
        return "revoked"
    if invite.used_at:
        return "used"
    return "expired" if invite.expires_at <= (now or datetime.now(UTC)) else "open"


async def create(session: AsyncSession, admin: User, note: str, days: int) -> SellerInvite:
    invite = SellerInvite(
        code=secrets.token_urlsafe(9),
        note=" ".join(note.split())[:80],
        created_by_id=admin.id,
        expires_at=datetime.now(UTC) + timedelta(days=days),
    )
    session.add(invite)
    await session.flush()
    audit(session, "seller_invite", invite.id, None, "open", admin.id, invite.note)
    return invite


async def by_code(session: AsyncSession, code: str | None, lock: bool = False):
    if not code:
        return None
    query = select(SellerInvite).where(SellerInvite.code == code.strip())
    return await session.scalar(query.with_for_update() if lock else query)


async def is_open(session: AsyncSession, code: str | None) -> bool:
    invite = await by_code(session, code)
    return invite is not None and state(invite) == "open"


async def consume(session: AsyncSession, code: str | None, user: User) -> None:
    """Uses the invitation up for this person, or says why it can't be used."""
    invite = await by_code(session, code, lock=True)
    if invite is None:
        raise InviteError(INVITE_ONLY_MESSAGE)
    current = state(invite)
    if current != "open":
        raise InviteError(
            {
                "used": "This invite link has already been used.",
                "expired": "This invite link has expired. Ask us for a new one.",
                "revoked": "This invite link is no longer valid. Ask us for a new one.",
            }[current]
        )
    invite.used_by_id = user.id
    invite.used_at = datetime.now(UTC)
    audit(session, "seller_invite", invite.id, "open", "used", user.id)


async def revoke(session: AsyncSession, invite: SellerInvite, admin: User) -> None:
    if state(invite) == "open":
        invite.revoked_at = datetime.now(UTC)
        audit(session, "seller_invite", invite.id, "open", "revoked", admin.id)
