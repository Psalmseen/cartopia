from datetime import UTC, datetime

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app.api.deps import OptionalUser, SessionDep
from app.core.config import settings
from app.core.rate_limit import (
    count_event,
    enforce_rate_limit,
    enforce_shared_limit,
    over_limit,
    too_many,
)
from app.core.security import (
    REFRESH_COOKIE,
    check_password,
    clear_auth_cookies,
    make_password_hash,
)
from app.crud.user import get_user_by_email, get_user_with_profile
from app.models import User
from app.schemas.auth import ForgotPasswordIn, LoginIn, RegisterIn, ResetPasswordIn
from app.schemas.user import MeOut
from app.services import auth_service

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=MeOut, status_code=status.HTTP_201_CREATED)
async def register(body: RegisterIn, request: Request, response: Response, session: SessionDep):
    await enforce_rate_limit(request, "register", "-", settings.login_rate_limit_per_minute)
    if await get_user_by_email(session, body.email):
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists")
    user = User(
        email=body.email,
        password_hash=await make_password_hash(body.password),
        full_name=body.full_name,
        phone=body.phone,
        last_login_at=datetime.now(UTC),
        terms_accepted_at=datetime.now(UTC) if body.accept_terms else None,
    )
    session.add(user)
    await session.flush()
    await auth_service.start_session(session, response, user, request.headers.get("user-agent"))
    await session.commit()
    return await get_user_with_profile(session, user.id)


@router.post("/login", response_model=MeOut)
async def login(body: LoginIn, request: Request, response: Response, session: SessionDep):
    await enforce_rate_limit(request, "login-ip", "-", settings.login_rate_limit_per_address)
    await enforce_rate_limit(request, "login", body.email, settings.login_rate_limit_per_minute)
    # Guessing one account's password from many addresses.
    if await over_limit("login-failed", body.email, settings.login_failures_per_hour):
        raise too_many(3600)
    user = await get_user_by_email(session, body.email)
    matches = await check_password(body.password, user.password_hash if user else None)
    if not matches or not (user and user.is_active):
        await count_event("login-failed", body.email, 3600)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Incorrect email or password")
    user.last_login_at = datetime.now(UTC)
    await auth_service.start_session(session, response, user, request.headers.get("user-agent"))
    await session.commit()
    return await get_user_with_profile(session, user.id)


@router.post("/refresh", response_model=MeOut)
async def refresh(request: Request, response: Response, session: SessionDep):
    raw = request.cookies.get(REFRESH_COOKIE)
    if not raw:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not signed in")
    try:
        user = await auth_service.rotate_refresh_token(
            session, response, raw, request.headers.get("user-agent")
        )
    except auth_service.InvalidRefreshToken:
        expired = JSONResponse(
            {"detail": "Session expired. Please sign in again."},
            status_code=status.HTTP_401_UNAUTHORIZED,
        )
        clear_auth_cookies(expired)
        return expired
    await session.commit()
    return await get_user_with_profile(session, user.id)


class SessionOut(BaseModel):
    user: MeOut | None


@router.get("/session", response_model=SessionOut)
async def current_session(
    request: Request, response: Response, session: SessionDep, user: OptionalUser
) -> SessionOut:
    """Who's signed in, always 200. Renews an expired access token from the refresh cookie, so
    the app needs one request on load and signed-out visitors don't trigger 401s."""
    if user is not None:
        return SessionOut(user=MeOut.model_validate(user))
    raw = request.cookies.get(REFRESH_COOKIE)
    if not raw:
        return SessionOut(user=None)
    try:
        renewed = await auth_service.rotate_refresh_token(
            session, response, raw, request.headers.get("user-agent")
        )
    except auth_service.InvalidRefreshToken:
        clear_auth_cookies(response)
        return SessionOut(user=None)
    await session.commit()
    return SessionOut(user=MeOut.model_validate(await get_user_with_profile(session, renewed.id)))


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(request: Request, response: Response, session: SessionDep) -> None:
    if raw := request.cookies.get(REFRESH_COOKIE):
        await auth_service.revoke_refresh_token(session, raw)
        await session.commit()
    clear_auth_cookies(response)


@router.post("/forgot-password", status_code=status.HTTP_202_ACCEPTED)
async def forgot_password(
    body: ForgotPasswordIn, request: Request, session: SessionDep, background: BackgroundTasks
) -> dict:
    await enforce_rate_limit(request, "forgot-ip", "-", 20, window=3600)
    await enforce_rate_limit(request, "forgot", body.email, 5)
    # Nobody's inbox can be flooded, however many addresses the requests come from.
    await enforce_shared_limit("forgot-email", body.email, 5, window=3600)
    user = await get_user_by_email(session, body.email)
    if user and user.is_active:
        await auth_service.send_password_reset(session, user, background)
    # Same response either way, so the endpoint can't be used to discover accounts.
    return {"detail": "If that email has an account, we've sent a reset link."}


@router.post("/reset-password", status_code=status.HTTP_204_NO_CONTENT)
async def reset_password(body: ResetPasswordIn, request: Request, session: SessionDep) -> None:
    await enforce_rate_limit(request, "reset", "-", 10)
    if not await auth_service.reset_password(session, body.token, body.password):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "This reset link is invalid or has expired."
        )
