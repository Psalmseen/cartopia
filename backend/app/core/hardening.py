"""Protection applied to every request: an overall rate limit, a body size cap and security
headers. All are plain ASGI middleware, so they also cover errors and streamed bodies."""

import hmac
import ipaddress
import logging

from redis.exceptions import RedisError
from starlette.datastructures import Headers, MutableHeaders
from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core import rate_limit
from app.core.config import settings

logger = logging.getLogger("cartopia.hardening")


class GatewayMiddleware:
    """For hosts where the API has a public address but only the web server should use it.

    With GATEWAY_SECRET set, every request must carry it, except health checks and the payment
    provider's webhook (which is signed). The web server also says which address the visitor came
    from; its own calls, with none, count as internal. Without the secret set, this does nothing.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app
        prefix = settings.api_v1_prefix
        self.open_paths = (
            f"{prefix}/health",
            f"{prefix}/health/ready",
            f"{prefix}/payments/webhook",
        )

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        secret = settings.gateway_secret.get_secret_value()
        if (
            not secret
            or scope["type"] not in ("http", "websocket")
            or scope["path"] in self.open_paths
        ):
            await self.app(scope, receive, send)
            return
        headers = Headers(scope=scope)
        if not hmac.compare_digest(headers.get("x-gateway-secret", "").encode(), secret.encode()):
            if scope["type"] == "websocket":
                await send({"type": "websocket.close", "code": 1008})
                return
            await JSONResponse({"detail": "Not found"}, 404)(scope, receive, send)
            return
        try:
            address = str(ipaddress.ip_address(headers.get("x-client-ip", "")))
        except ValueError:
            address = "127.0.0.1"
        private = (b"x-gateway-secret", b"x-client-ip")
        scope = {
            **scope,
            "client": (address, 0),
            "headers": [(k, v) for k, v in scope["headers"] if k not in private],
        }
        await self.app(scope, receive, send)


class GlobalRateLimitMiddleware:
    """A generous per-address ceiling that stops scraping and floods. Tighter limits on sign-in,
    search, chat and offers live with those endpoints.

    Only public addresses are counted: pages rendered by the web server call the API from inside
    the private network, all from one address. Payment webhooks are never limited.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app
        prefix = settings.api_v1_prefix
        self.exempt = (f"{prefix}/payments/webhook", f"{prefix}/health")

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["path"].startswith(settings.api_v1_prefix):
            address = scope["client"][0] if scope.get("client") else ""
            if rate_limit.is_public(address) and not scope["path"].startswith(self.exempt):
                try:
                    count = await rate_limit.hit_address(address, "all")
                except RedisError:
                    # Better to serve unlimited than to go down with Redis.
                    logger.exception("Rate limit unavailable")
                    count = 0
                if count > settings.api_rate_limit_per_minute:
                    error = rate_limit.too_many(60)
                    response = JSONResponse(
                        {"detail": error.detail}, error.status_code, headers=error.headers
                    )
                    await response(scope, receive, send)
                    return
        await self.app(scope, receive, send)


class BodyLimitMiddleware:
    """Refuses oversized requests before they are read into memory.

    File uploads may be as large as the biggest allowed video; everything else is small JSON.
    Each upload endpoint still checks its own, tighter limit.
    """

    OVERHEAD = 1024 * 1024  # multipart boundaries and form fields

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    def _limit(self, content_type: str) -> int:
        if content_type.startswith("multipart/form-data"):
            biggest = max(settings.max_upload_mb, settings.max_video_mb)
            return biggest * 1024 * 1024 + self.OVERHEAD
        return self.OVERHEAD

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = Headers(scope=scope)
        limit = self._limit(headers.get("content-type", ""))
        declared = headers.get("content-length", "")
        if declared.isdigit() and int(declared) > limit:
            response = JSONResponse({"detail": "That request is too large."}, 413)
            await response(scope, receive, send)
            return
        seen = 0

        async def counted() -> Message:
            nonlocal seen
            message = await receive()
            if message["type"] == "http.request":
                seen += len(message.get("body", b""))
                if seen > limit:  # no (or a false) Content-Length
                    raise HTTPException(413, "That request is too large.")
            return message

        await self.app(scope, counted, send)


class SecurityHeadersMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        path = scope["path"]
        signed_in = "cartopia_" in Headers(scope=scope).get("cookie", "")

        async def with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers.setdefault("X-Content-Type-Options", "nosniff")
                headers.setdefault("X-Frame-Options", "DENY")
                headers.setdefault("Referrer-Policy", "no-referrer")
                if path.startswith(settings.api_v1_prefix):
                    if not path.startswith(f"{settings.api_v1_prefix}/docs"):
                        headers.setdefault(
                            "Content-Security-Policy",
                            "default-src 'none'; frame-ancestors 'none'",
                        )
                    if signed_in:  # never let a shared cache keep someone's data
                        headers.setdefault("Cache-Control", "no-store")
            await send(message)

        await self.app(scope, receive, with_headers)
