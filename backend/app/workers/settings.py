"""ARQ worker entrypoint: `arq app.workers.settings.WorkerSettings`.

Background jobs (push/email, quote/offer/instalment expiry, payouts, recommendation builds)
are registered here as the phases land.
"""

import logging
from datetime import UTC, datetime
from typing import Any, ClassVar
from uuid import UUID

from arq import cron
from arq.connections import RedisSettings

from app.core.config import settings
from app.db.session import SessionLocal
from app.services import notification_service

logger = logging.getLogger("cartopia.worker")


async def heartbeat(ctx: dict[str, Any]) -> str:
    """Example cron job. Proves the worker is alive and scheduling works."""
    now = datetime.now(UTC).isoformat()
    logger.info("worker heartbeat %s", now)
    return now


async def deliver_notification(ctx: dict[str, Any], notification_id: str) -> dict:
    async with SessionLocal() as session:
        return await notification_service.deliver(session, UUID(notification_id))


class WorkerSettings:
    redis_settings = RedisSettings.from_dsn(str(settings.redis_url))
    functions: ClassVar[list[Any]] = [heartbeat, deliver_notification]
    cron_jobs: ClassVar[list[Any]] = [cron(heartbeat, minute={0, 15, 30, 45})]
