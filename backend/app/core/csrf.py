"""CSRF defence for cookie auth: SameSite=Lax cookies plus an Origin check on unsafe methods.

Browsers always send `Origin` on cross-site POST/PUT/PATCH/DELETE; if it's present it must be
one of our frontends. Requests without `Origin` (server-to-server, curl, tests) are allowed;
they can't carry a victim's cookies via a browser anyway.

Store subdomains ({slug}.cartopia.ng) and stores' own domains are trusted only for the few
unsafe endpoints a storefront actually calls, not for account or seller actions.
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
        is_store_domain: Callable[[str], Awaitable[bool]],
    ) -> None:
        super().__init__(app)
        self.allowed = set(allowed_origins)
        self.storefront_origin = re.compile(storefront_origin_pattern)
        self.storefront_paths = storefront_paths
        self.is_store_domain = is_store_domain

    async def _permitted(self, origin: str, path: str) -> bool:
        if origin in self.allowed:
            return True
        if path not in self.storefront_paths:
            return False
        return bool(self.storefront_origin.fullmatch(origin)) or await self.is_store_domain(origin)

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        origin = request.headers.get("origin")
        if (
            request.method not in SAFE_METHODS
            and origin
            and not await self._permitted(origin, request.url.path)
        ):
            return JSONResponse({"detail": "Cross-site request blocked"}, status_code=403)
        return await call_next(request)
