from typing import Literal

from fastapi import APIRouter, Depends, Response, status
from pydantic import BaseModel
from sqlalchemy import text

from app.api.deps import SessionDep, internal_only
from app.core import metrics
from app.core.config import settings
from app.core.redis import redis_client

router = APIRouter(tags=["health"])


class LiveResponse(BaseModel):
    status: Literal["ok"] = "ok"
    service: str
    environment: str


class ReadyResponse(BaseModel):
    status: Literal["ok", "degraded"]
    database: bool
    redis: bool


@router.get("/health", response_model=LiveResponse)
async def liveness() -> LiveResponse:
    """The process is up. Doesn't touch dependencies."""
    return LiveResponse(service=settings.app_name, environment=settings.environment)


@router.get("/health/ready", response_model=ReadyResponse)
async def readiness(session: SessionDep, response: Response) -> ReadyResponse:
    """Checks the API can reach PostgreSQL and Redis."""
    try:
        await session.execute(text("SELECT 1"))
        db_ok = True
    except Exception:
        db_ok = False

    try:
        redis_ok = bool(await redis_client.ping())
    except Exception:
        redis_ok = False

    ok = db_ok and redis_ok
    if not ok:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return ReadyResponse(status="ok" if ok else "degraded", database=db_ok, redis=redis_ok)


@router.get("/internal/metrics", include_in_schema=False, dependencies=[Depends(internal_only)])
async def prometheus_metrics() -> Response:
    """Scraped from inside the private network (see docs/DEPLOYMENT.md)."""
    return Response(await metrics.render(), media_type=metrics.CONTENT_TYPE)
