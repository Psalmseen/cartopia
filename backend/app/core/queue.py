"""Enqueue background jobs for the ARQ worker."""

import logging
from typing import Any

from arq import create_pool
from arq.connections import ArqRedis, RedisSettings

from app.core.config import settings

logger = logging.getLogger("cartopia.queue")
_pool: ArqRedis | None = None


async def enqueue(job: str, *args: Any, defer_seconds: int = 0) -> None:
    """Never fails the request that triggered it; a lost job is only a missed notification."""
    global _pool
    try:
        if _pool is None:
            _pool = await create_pool(RedisSettings.from_dsn(str(settings.redis_url)))
        await _pool.enqueue_job(job, *args, _defer_by=defer_seconds or None)
    except Exception:
        logger.exception("Could not enqueue %s", job)


async def close_queue() -> None:
    global _pool
    if _pool is not None:
        await _pool.aclose()
        _pool = None
