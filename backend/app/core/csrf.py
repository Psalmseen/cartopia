"""CSRF defence for cookie auth: SameSite=Lax cookies plus an Origin check on unsafe methods.

Browsers always send `Origin` on cross-site POST/PUT/PATCH/DELETE; if it's present it must be
one of our frontends. Requests without `Origin` (server-to-server, curl, tests) are allowed;
they can't carry a victim's cookies via a browser anyway.

Store subdomains ({slug}.cartopia.ng) are ours, so they may also sign shoppers in and out, use
the cart and ask sellers (`subdomain_paths`). A seller's own domain is trusted only for the two
endpoints a storefront needs there (`storefront_paths`: browsing events and the limited domain
sign-in), because the seller controls that domain's DNS. Neither is trusted for account settings,
payouts, two-factor or seller actions. Each entry is a path prefix: it covers the path itself and
anything below it.
"""

import re
from collections.abc import Awaitable, Callable

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


class OriginCheckMiddleware(BaseHTTPMiddleware):
    def __init__(
        self,
        app,
        allowed_origins: list[str],
        storefront_origin_pattern: str,
        storefront_paths: set[str],
        subdomain_paths: set[str],
        is_store_domain: Callable[[str], Awaitable[bool]],
    ) -> None:
        super().__init__(app)
        self.allowed = set(allowed_origins)
        self.storefront_origin = re.compile(storefront_origin_pattern)
        self.storefront_paths = storefront_paths
        self.subdomain_paths = storefront_paths | subdomain_paths
        self.is_store_domain = is_store_domain

    async def _permitted(self, origin: str, path: str) -> bool:
        if origin in self.allowed:
            return True

        def covers(paths: set[str]) -> bool:
            return any(path == p or path.startswith(f"{p}/") for p in paths)

        if self.storefront_origin.fullmatch(origin):
            return covers(self.subdomain_paths)
        return covers(self.storefront_paths) and await self.is_store_domain(origin)

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        origin = request.headers.get("origin")
        if (
            request.method not in SAFE_METHODS
            and origin
            and not await self._permitted(origin, request.url.path)
        ):
            return JSONResponse({"detail": "Cross-site request blocked"}, status_code=403)
        return await call_next(request)
