from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import api_router
from app.core.config import settings
from app.core.csrf import OriginCheckMiddleware
from app.core.hardening import (
    BodyLimitMiddleware,
    GatewayMiddleware,
    GlobalRateLimitMiddleware,
    SecurityHeadersMiddleware,
)
from app.core.observability import (
    RequestContextMiddleware,
    configure_logging,
    init_error_reporting,
)
from app.core.queue import close_queue
from app.core.redis import redis_client
from app.core.storage import StoredFiles, public_storage
from app.db.session import SessionLocal, engine
from app.services import domain_service


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    yield
    await close_queue()
    await redis_client.aclose()
    await engine.dispose()


async def is_store_domain(origin: str) -> bool:
    """Whether a browser origin is a store's working custom domain."""
    hostname = urlsplit(origin).hostname
    if not hostname or origin != settings.host_url(hostname):
        return False
    async with SessionLocal() as session:
        found = await domain_service.resolve(session, hostname)
    return found is not None and not found[1]


def create_app() -> FastAPI:
    configure_logging()
    init_error_reporting("api")
    # The interactive API reference is for development; the live site doesn't publish it.
    public_docs = not settings.is_production
    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        debug=settings.debug,
        lifespan=lifespan,
        openapi_url=f"{settings.api_v1_prefix}/openapi.json" if public_docs else None,
        docs_url=f"{settings.api_v1_prefix}/docs" if public_docs else None,
        redoc_url=None,
    )
    # Middleware added last runs first:
    # request id → gateway → headers → CORS → rate limit → origin check → body limit.
    # The body limit is innermost so its error isn't wrapped by the middleware around it.
    app.add_middleware(BodyLimitMiddleware)
    app.add_middleware(
        OriginCheckMiddleware,
        allowed_origins=settings.cors_origin_list,
        storefront_origin_pattern=settings.storefront_origin_pattern,
        storefront_paths={
            f"{settings.api_v1_prefix}/{path}" for path in ("events", "storefront-session")
        },
        subdomain_paths={
            f"{settings.api_v1_prefix}/{path}"
            for path in (
                # Signing in and shopping on a store's own subdomain.
                "auth/login",
                "auth/register",
                "auth/logout",
                "auth/refresh",
                "auth/forgot-password",
                "auth/reset-password",
                "cart",
                "availability-requests",
                "offers",
                # Buying and looking after an order from the store's own address.
                "checkout",
                "quotes",
                "returns",
                "disputes",
                "reviews",
                "conversations",
                "me/addresses",
                "me/orders",
                "me/seller-orders",
                "me/returns",
                "me/review-prompts",
                "me/notifications",
            )
        },
        is_store_domain=is_store_domain,
    )
    app.add_middleware(GlobalRateLimitMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,  # cookie-based auth (see plan §3)
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Request-ID", "Retry-After"],
    )
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(GatewayMiddleware)
    app.add_middleware(RequestContextMiddleware)
    app.include_router(api_router, prefix=settings.api_v1_prefix)
    # Public media (product images).
    public_storage.root.mkdir(parents=True, exist_ok=True)
    app.mount("/media", StoredFiles(public_storage), name="media")
    return app


app = create_app()
