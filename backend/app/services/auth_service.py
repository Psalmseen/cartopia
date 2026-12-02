from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from fastapi import BackgroundTasks, Response
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.security import (
    create_access_token,
    hash_token,
    make_password_hash,
    new_opaque_token,
    set_auth_cookies,
)
from app.models import PasswordResetToken, RefreshToken, User
from app.services.email_service import send_email


class InvalidRefreshToken(Exception):
    pass


# Two tabs refreshing at the same moment both present the same token; the second one arrives
# just after it was rotated. Within this window that's treated as a race, not token theft.
REUSE_GRACE = timedelta(seconds=30)


def _now() -> datetime:
    return datetime.now(UTC)


async def start_session(
    session: AsyncSession,
    response: Response,
    user: User,
    user_agent: str | None,
    family_id: UUID | None = None,
    mfa: bool = False,
) -> None:
    """Issue a fresh access + refresh token pair and set them as cookies."""
    raw, digest = new_opaque_token()
    session.add(
        RefreshToken(
            user_id=user.id,
            family_id=family_id or uuid4(),
            token_hash=digest,
            created_at=_now(),
            expires_at=_now() + timedelta(days=settings.refresh_token_ttl_days),
            user_agent=(user_agent or "")[:255] or None,
            mfa=mfa,
        )
    )
    set_auth_cookies(response, create_access_token(user.id, user.roles, mfa), raw)


def refresh_access_only(response: Response, user: User, mfa: bool = False) -> None:
    """Re-issue just the access token, e.g. after roles change."""
    set_auth_cookies(response, create_access_token(user.id, user.roles, mfa), None)


async def rotate_refresh_token(
    session: AsyncSession, response: Response, raw: str, user_agent: str | None
) -> User:
    token = await session.scalar(
        select(RefreshToken).where(RefreshToken.token_hash == hash_token(raw)).with_for_update()
    )
    if token is None or token.expires_at <= _now():
        raise InvalidRefreshToken
    if token.revoked_at is not None:
        if _now() - token.revoked_at > REUSE_GRACE:
            # A long-rotated token was replayed: assume theft and kill the whole family.
            await revoke_family(session, token.family_id)
            await session.commit()
            raise InvalidRefreshToken
        if await _family_revoked(session, token.family_id):
            raise InvalidRefreshToken  # e.g. the user logged out in the meantime

    user = await session.get(User, token.user_id)
    if user is None or not user.is_active:
        raise InvalidRefreshToken
    token.revoked_at = token.revoked_at or _now()
    await start_session(
        session, response, user, user_agent, family_id=token.family_id, mfa=token.mfa
    )
    return user


async def _family_revoked(session: AsyncSession, family_id: UUID) -> bool:
    """True when no live token remains in the family (logout or theft response)."""
    live = await session.scalar(
        select(RefreshToken.id)
        .where(RefreshToken.family_id == family_id, RefreshToken.revoked_at.is_(None))
        .limit(1)
    )
    return live is None


async def revoke_family(session: AsyncSession, family_id: UUID) -> None:
    await session.execute(
        update(RefreshToken)
        .where(RefreshToken.family_id == family_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=_now())
    )


async def revoke_refresh_token(session: AsyncSession, raw: str) -> None:
    token = await session.scalar(
        select(RefreshToken).where(RefreshToken.token_hash == hash_token(raw))
    )
    if token is not None:
        await revoke_family(session, token.family_id)


async def revoke_all_sessions(session: AsyncSession, user_id: UUID) -> None:
    await session.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=_now())
    )


async def send_password_reset(
    session: AsyncSession, user: User, background: BackgroundTasks
) -> None:
    """The email goes out after the response, so how long a request takes doesn't reveal
    whether an account exists."""
    raw, digest = new_opaque_token()
    session.add(
        PasswordResetToken(
            user_id=user.id,
            token_hash=digest,
            expires_at=_now() + timedelta(minutes=settings.password_reset_ttl_minutes),
        )
    )
    await session.commit()
    link = f"{settings.frontend_url}/reset-password?token={raw}"
    background.add_task(
        send_email,
        user.email,
        "Reset your Cartopia password",
        f"Hi {user.full_name.split()[0]},\n\n"
        f"Use this link to set a new password. It expires in "
        f"{settings.password_reset_ttl_minutes} minutes:\n\n{link}\n\n"
        "If you didn't ask for this, you can ignore this email.\n\n— Cartopia",
    )


async def reset_password(session: AsyncSession, raw: str, new_password: str) -> bool:
    token = await session.scalar(
        select(PasswordResetToken)
        .where(PasswordResetToken.token_hash == hash_token(raw))
        .with_for_update()
    )
    if token is None or token.used_at is not None or token.expires_at <= _now():
        return False
    user = await session.get(User, token.user_id)
    if user is None:
        return False
    user.password_hash = await make_password_hash(new_password)
    token.used_at = _now()
    await revoke_all_sessions(session, user.id)
    await session.commit()
    return True
