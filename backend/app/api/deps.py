import re
from collections.abc import Callable, Coroutine
from typing import Annotated, Any
from uuid import UUID

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import settings
from app.core.security import ACCESS_COOKIE, decode_access_token
from app.db.session import get_session
from app.models import SellerProfile, User, UserRole
from app.services import mfa

SessionDep = Annotated[AsyncSession, Depends(get_session)]


def checkout_return_base(request: Request) -> str:
    """Where the payment page sends the buyer back to: the store's own subdomain if they paid from
    there, otherwise the marketplace. Only addresses of the form <store>.<our domain> count, so
    no other address can be named."""
    origin = request.headers.get("origin", "")
    if re.fullmatch(settings.storefront_origin_pattern, origin):
        return origin
    return settings.frontend_url


def internal_only(request: Request) -> None:
    """For server-to-server endpoints. The proxy already hides `/internal`; this also refuses
    anything that arrived through a proxy, in case it is ever configured wrongly."""
    if "x-forwarded-for" in request.headers:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not Found")


def _token_from_request(request: Request) -> str | None:
    if token := request.cookies.get(ACCESS_COOKIE):
        return token
    auth = request.headers.get("Authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:]
    return None


async def get_optional_user(request: Request, session: SessionDep) -> User | None:
    token = _token_from_request(request)
    payload = decode_access_token(token) if token else None
    if not payload:
        return None
    request.state.mfa = bool(payload.get("mfa"))
    user = await session.scalar(
        select(User)
        .where(User.id == UUID(payload["sub"]))
        .options(selectinload(User.seller_profile).selectinload(SellerProfile.documents))
    )
    return user if user and user.is_active else None


async def get_current_user(user: Annotated[User | None, Depends(get_optional_user)]) -> User:
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not signed in")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]
OptionalUser = Annotated[User | None, Depends(get_optional_user)]


def require_role(role: UserRole) -> Callable[..., Coroutine[Any, Any, User]]:
    async def checker(user: CurrentUser, request: Request) -> User:
        if not user.has_role(role):
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"{role.value.title()} access required")
        if role is UserRole.ADMIN and mfa.needed(user) and not getattr(request.state, "mfa", False):
            raise HTTPException(status.HTTP_403_FORBIDDEN, mfa.REQUIRED_MESSAGE)
        return user

    return checker


SellerUser = Annotated[User, Depends(require_role(UserRole.SELLER))]
AdminUser = Annotated[User, Depends(require_role(UserRole.ADMIN))]
