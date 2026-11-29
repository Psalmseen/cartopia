from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.api.v1.router import api_router
from app.core.config import settings
from app.core.csrf import OriginCheckMiddleware
from app.core.queue import close_queue
from app.core.redis import redis_client
from app.core.storage import public_storage
from app.db.session import engine


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    yield
    await close_queue()
    await redis_client.aclose()
    await engine.dispose()


def create_app() -> FastAPI:
    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        debug=settings.debug,
        lifespan=lifespan,
        openapi_url=f"{settings.api_v1_prefix}/openapi.json",
        docs_url=f"{settings.api_v1_prefix}/docs",
        redoc_url=None,
    )
    app.add_middleware(
        OriginCheckMiddleware,
        allowed_origins=settings.cors_origin_list,
        storefront_origin_pattern=settings.storefront_origin_pattern,
        storefront_paths={f"{settings.api_v1_prefix}/events"},
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,  # cookie-based auth (see plan §3)
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(api_router, prefix=settings.api_v1_prefix)
    # Public media (product images). In production a CDN / object storage serves these instead.
    public_storage.root.mkdir(parents=True, exist_ok=True)
    app.mount("/media", StaticFiles(directory=public_storage.root), name="media")
    return app


app = create_app()
