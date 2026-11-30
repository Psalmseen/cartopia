"""Carrying a sign-in to a store's own domain.

Cookies can't be shared with a seller's domain, and the seller controls that domain's DNS: they
could point it at their own server and receive whatever cookies the browser holds for it. So
what's set there is deliberately weak. It is a separate kind of token that only says who the
shopper is (first name, and which account browsing counts towards). The rest of the API refuses
it, and it stops working when they sign out of Cartopia.
"""

import hashlib
import json
import secrets
from datetime import UTC, datetime, timedelta
from uuid import UUID

import jwt
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.redis import redis_client
from app.core.security import JWT_ALGORITHM, hash_token
from app.models import RefreshToken, User

COOKIE = "cartopia_sf"
NONCE_COOKIE = "cartopia_sfn"
TOKEN_TTL = timedelta(days=7)
CODE_SECONDS = 60
NONCE_SECONDS = 600


def state_for(nonce: str) -> str:
    return hashlib.sha256(nonce.encode()).hexdigest()


def safe_path(value: str) -> str:
    """A path on the same site: never another address."""
    if (
        not value.startswith("/")
        or value.startswith("//")
        or "\\" in value
        or any(ord(c) < 32 or ord(c) == 127 for c in value)
        or len(value) > 500
    ):
        return "/"
    return value


async def session_family(session: AsyncSession, refresh_cookie: str) -> UUID | None:
    return await session.scalar(
        select(RefreshToken.family_id).where(RefreshToken.token_hash == hash_token(refresh_cookie))
    )


async def create_code(user_id: UUID, family_id: UUID, hostname: str, state: str, path: str) -> str:
    code = secrets.token_urlsafe(32)
    payload = {
        "user": str(user_id),
        "family": str(family_id),
        "host": hostname,
        "state": state,
        "path": path,
    }
    await redis_client.set(f"handoff:{hash_token(code)}", json.dumps(payload), ex=CODE_SECONDS)
    return code


async def redeem(code: str, hostname: str, nonce: str) -> tuple[str, str] | None:
    """(token for the domain's cookie, path to return to). A code works once, only on the domain
    it was made for, and only in the browser that started the sign-in."""
    raw = await redis_client.getdel(f"handoff:{hash_token(code)}")
    if raw is None:
        return None
    data = json.loads(raw)
    if data["host"] != hostname or not secrets.compare_digest(data["state"], state_for(nonce)):
        return None
    now = datetime.now(UTC)
    token = jwt.encode(
        {
            "sub": data["user"],
            "fam": data["family"],
            "host": hostname,
            "type": "storefront",
            "iat": now,
            "exp": now + TOKEN_TTL,
        },
        settings.secret_key,
        algorithm=JWT_ALGORITHM,
    )
    return token, data["path"]


async def shopper(session: AsyncSession, token: str | None, hostname: str | None) -> User | None:
    """Who a domain's cookie belongs to, if it's still good there."""
    if not token or not hostname:
        return None
    try:
        data = jwt.decode(token, settings.secret_key, algorithms=[JWT_ALGORITHM])
    except jwt.PyJWTError:
        return None
    if data.get("type") != "storefront" or data.get("host") != hostname:
        return None
    signed_in = await session.scalar(
        select(RefreshToken.id)
        .where(RefreshToken.family_id == UUID(data["fam"]), RefreshToken.revoked_at.is_(None))
        .limit(1)
    )
    if signed_in is None:
        return None
    user = await session.get(User, UUID(data["sub"]))
    return user if user and user.is_active else None
