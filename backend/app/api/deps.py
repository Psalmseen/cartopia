from collections.abc import Callable, Coroutine
from typing import Annotated, Any
from uuid import UUID

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.security import ACCESS_COOKIE, decode_access_token
from app.db.session import get_session
from app.models import SellerProfile, User, UserRole

SessionDep = Annotated[AsyncSession, Depends(get_session)]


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
    async def checker(user: CurrentUser) -> User:
        if not user.has_role(role):
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"{role.value.title()} access required")
        return user

    return checker


SellerUser = Annotated[User, Depends(require_role(UserRole.SELLER))]
AdminUser = Annotated[User, Depends(require_role(UserRole.ADMIN))]
