from datetime import UTC, datetime

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import update

from app.api.deps import CurrentUser, OptionalUser, SessionDep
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
from app.models import RefreshToken, User, UserRole
from app.schemas.auth import ForgotPasswordIn, LoginIn, RegisterIn, ResetPasswordIn
from app.schemas.user import MeOut
from app.services import auth_service, mfa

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
    verified = False
    if user.totp_enabled_at is not None:
        if not body.code:
            raise HTTPException(status.HTTP_428_PRECONDITION_REQUIRED, "Enter your two-factor code")
        if not mfa.check(user, body.code):
            await count_event("login-failed", body.email, 3600)
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "That code isn't right")
        verified = True
    user.last_login_at = datetime.now(UTC)
    await auth_service.start_session(
        session, response, user, request.headers.get("user-agent"), mfa=verified
    )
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


# --- Two-factor sign-in (admins) ---


class MfaStatus(BaseModel):
    enabled: bool
    required: bool
    verified: bool  # this session passed the check


class MfaSetupOut(BaseModel):
    secret: str
    uri: str
    qr_svg: str


class MfaCodeIn(BaseModel):
    code: str = Field(min_length=6, max_length=32)


class MfaDisableIn(MfaCodeIn):
    password: str = Field(min_length=1, max_length=128)


class MfaEnabledOut(BaseModel):
    recovery_codes: list[str]


def _admin_only(user: User) -> None:
    if not user.has_role(UserRole.ADMIN):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Admin access required")


@router.get("/mfa", response_model=MfaStatus)
async def mfa_status(user: CurrentUser, request: Request) -> MfaStatus:
    _admin_only(user)
    return MfaStatus(
        enabled=user.totp_enabled_at is not None,
        required=mfa.needed(user),
        verified=bool(getattr(request.state, "mfa", False)),
    )


@router.post("/mfa/setup", response_model=MfaSetupOut)
async def mfa_setup(user: CurrentUser, request: Request, session: SessionDep) -> MfaSetupOut:
    _admin_only(user)
    if user.totp_enabled_at is not None and not getattr(request.state, "mfa", False):
        raise HTTPException(status.HTTP_403_FORBIDDEN, mfa.REQUIRED_MESSAGE)
    secret, uri, svg = mfa.begin_setup(user)
    await session.commit()
    return MfaSetupOut(secret=secret, uri=uri, qr_svg=svg)


@router.post("/mfa/enable", response_model=MfaEnabledOut)
async def mfa_enable(
    body: MfaCodeIn, user: CurrentUser, request: Request, response: Response, session: SessionDep
) -> MfaEnabledOut:
    _admin_only(user)
    await enforce_rate_limit(request, "mfa", str(user.id), 10)
    if user.totp_secret is None or user.totp_enabled_at is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Start the setup first")
    if not mfa.check(user, body.code):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "That code isn't right")
    user.totp_enabled_at = datetime.now(UTC)
    codes = mfa.new_recovery_codes(user)
    # Other devices signed in without a code stop working; this one carries on, now verified.
    await session.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
    )
    await auth_service.start_session(
        session, response, user, request.headers.get("user-agent"), mfa=True
    )
    await session.commit()
    return MfaEnabledOut(recovery_codes=codes)


@router.post("/mfa/disable", status_code=status.HTTP_204_NO_CONTENT)
async def mfa_disable(
    body: MfaDisableIn, user: CurrentUser, request: Request, session: SessionDep
) -> None:
    _admin_only(user)
    await enforce_rate_limit(request, "mfa", str(user.id), 10)
    if mfa.required_for_admins():
        raise HTTPException(status.HTTP_409_CONFLICT, "Two-factor sign-in is required for admins")
    if user.totp_enabled_at is None:
        return
    if not getattr(request.state, "mfa", False):
        raise HTTPException(status.HTTP_403_FORBIDDEN, mfa.REQUIRED_MESSAGE)
    if not await check_password(body.password, user.password_hash) or not mfa.check(
        user, body.code
    ):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Incorrect password or code")
    mfa.disable(user)
    await session.commit()
