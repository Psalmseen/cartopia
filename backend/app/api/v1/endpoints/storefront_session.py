"""Signing in on a store's own domain (see `handoff_service` for why it's limited).

1. On the domain, `/storefront-session/start` remembers a one-off value in a cookie and sends
   the shopper to Cartopia.
2. There they agree, and Cartopia makes a code that works once, for 60 seconds.
3. Back on the domain, `/storefront-session/complete` swaps the code for the domain's cookie.

The web server tells us which domain a request came through with `X-Storefront-Host`.
"""

import secrets
from typing import Annotated
from urllib.parse import urlencode

from fastapi import APIRouter, Header, HTTPException, Query, Request, Response, status
from fastapi.responses import RedirectResponse

from app.api.deps import CurrentUser, SessionDep
from app.core.config import settings
from app.core.rate_limit import enforce_rate_limit
from app.core.security import REFRESH_COOKIE
from app.models import SellerProfile
from app.schemas.storefront import CheckoutUrl, HandoffIn, HandoffInfo, StorefrontShopper
from app.services import domain_service, storefront_service
from app.services import handoff_service as handoff

router = APIRouter(tags=["storefront session"])

StoreHost = Annotated[str | None, Header(alias="x-storefront-host", max_length=253)]


async def _store_on(session: SessionDep, hostname: str | None) -> SellerProfile:
    found = await domain_service.resolve(session, hostname) if hostname else None
    if found is None or found[1]:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No store uses this domain")
    return await storefront_service.verified_seller(session, found[0])


def _cookie_options() -> dict:
    # Host-only: no `domain`, so it belongs to the store's domain alone.
    return {"httponly": True, "secure": settings.cookie_secure, "samesite": "lax", "path": "/"}


@router.get("/storefront-session/start", include_in_schema=False)
async def start(
    session: SessionDep,
    x_storefront_host: StoreHost = None,
    return_path: Annotated[str, Query(alias="return", max_length=500)] = "/",
):
    await _store_on(session, x_storefront_host)
    nonce = secrets.token_urlsafe(32)
    query = urlencode(
        {
            "domain": x_storefront_host,
            "state": handoff.state_for(nonce),
            "return": handoff.safe_path(return_path),
        }
    )
    response = RedirectResponse(f"{settings.frontend_url}/handoff?{query}", status_code=303)
    response.set_cookie(
        handoff.NONCE_COOKIE, nonce, max_age=handoff.NONCE_SECONDS, **_cookie_options()
    )
    return response


@router.get("/me/handoff", response_model=HandoffInfo)
async def handoff_info(
    user: CurrentUser, session: SessionDep, domain: Annotated[str, Query(max_length=253)]
) -> HandoffInfo:
    seller = await _store_on(session, domain)
    return HandoffInfo(domain=domain, store_name=seller.store_name)


@router.post("/me/handoff", response_model=CheckoutUrl)
async def approve_handoff(
    body: HandoffIn, request: Request, user: CurrentUser, session: SessionDep
) -> CheckoutUrl:
    """The shopper agreed to be signed in on the store's domain. Returns where to go."""
    await enforce_rate_limit(request, "handoff", str(user.id), 20)
    await _store_on(session, body.domain)
    cookie = request.cookies.get(REFRESH_COOKIE)
    family = await handoff.session_family(session, cookie) if cookie else None
    if family is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sign in again to continue")
    code = await handoff.create_code(
        user.id, family, body.domain, body.state, handoff.safe_path(body.return_path)
    )
    path = f"{settings.api_v1_prefix}/storefront-session/complete?{urlencode({'code': code})}"
    return CheckoutUrl(url=settings.host_url(body.domain, path))


@router.get("/storefront-session/complete", include_in_schema=False)
async def complete(
    request: Request,
    session: SessionDep,
    code: Annotated[str, Query(max_length=100)],
    x_storefront_host: StoreHost = None,
):
    await _store_on(session, x_storefront_host)
    nonce = request.cookies.get(handoff.NONCE_COOKIE)
    result = await handoff.redeem(code, x_storefront_host, nonce) if nonce else None
    if result is None:
        return RedirectResponse("/?signin=failed", status_code=303)
    token, path = result
    response = RedirectResponse(path, status_code=303)
    response.set_cookie(
        handoff.COOKIE,
        token,
        max_age=int(handoff.TOKEN_TTL.total_seconds()),
        **_cookie_options(),
    )
    response.delete_cookie(handoff.NONCE_COOKIE, path="/")
    return response


@router.get("/storefront-session", response_model=StorefrontShopper)
async def current(
    request: Request, session: SessionDep, x_storefront_host: StoreHost = None
) -> StorefrontShopper:
    user = await handoff.shopper(session, request.cookies.get(handoff.COOKIE), x_storefront_host)
    return StorefrontShopper(name=user.full_name.split()[0] if user else None)


@router.delete("/storefront-session", status_code=status.HTTP_204_NO_CONTENT)
async def sign_out(response: Response) -> None:
    response.delete_cookie(handoff.COOKIE, path="/")
