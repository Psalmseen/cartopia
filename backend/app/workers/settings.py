"""ARQ worker entrypoint: `arq app.workers.settings.WorkerSettings`.

Background jobs (push/email, quote/offer/instalment expiry, payouts, recommendation builds)
are registered here as the phases land.
"""

import contextlib
import logging
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any, ClassVar
from uuid import UUID

from arq import cron
from arq.connections import RedisSettings

from app.core import metrics
from app.core.config import settings
from app.core.observability import configure_logging, init_error_reporting, report_error
from app.db.session import SessionLocal
from app.services import jobs, notification_service

logger = logging.getLogger("cartopia.worker")


async def heartbeat(ctx: dict[str, Any]) -> str:
    """Records that the worker is alive and scheduling works (see metrics)."""
    now = datetime.now(UTC).isoformat()
    await metrics.record_heartbeat()
    logger.info("worker heartbeat %s", now)
    return now


@contextlib.asynccontextmanager
async def watched(name: str) -> AsyncIterator[None]:
    """Counts a job's outcome and reports a failure. ARQ still sees the error."""
    try:
        yield
    except Exception as error:
        await metrics.record_outcome("jobs", name, "failed")
        report_error(error)
        raise
    await metrics.record_outcome("jobs", name, "ok")


async def deliver_notification(ctx: dict[str, Any], notification_id: str) -> dict:
    async with watched("deliver_notification"), SessionLocal() as session:
        return await notification_service.deliver(session, UUID(notification_id))


async def startup(ctx: dict[str, Any]) -> None:
    configure_logging()
    init_error_reporting("worker")
    await metrics.record_heartbeat()


def _job(fn):
    """Adapt a job to ARQ's `(ctx)` signature, keeping its name."""

    async def run(ctx: dict[str, Any]) -> int:
        async with watched(fn.__name__):
            return await fn()

    run.__name__ = run.__qualname__ = fn.__name__
    return run


PERIODIC = {
    jobs.reconcile_payments: set(range(1, 60, 5)),
    jobs.expire_unpaid_orders: set(range(2, 60, 5)),
    jobs.auto_confirm_deliveries: set(range(3, 60, 15)),
    jobs.complete_orders: set(range(4, 60, 15)),
    jobs.process_payouts: set(range(0, 60, 5)),
    jobs.process_refunds: set(range(0, 60, 5)),
    jobs.advance_disputes: set(range(7, 60, 10)),
    jobs.advance_returns: set(range(4, 60, 10)),
    jobs.remind_requests: set(range(6, 60, 15)),
    jobs.expire_requests: set(range(1, 60, 5)),
    jobs.expire_offers: set(range(2, 60, 5)),
    jobs.expire_quotes: set(range(3, 60, 5)),
    jobs.instalment_reminders: {10, 40},
    jobs.default_instalments: {20, 50},
    jobs.refresh_embeddings: set(range(2, 60, 5)),
    jobs.sync_subscriptions: {8, 38},
    jobs.lapse_premium: {9, 39},
    jobs.check_domains: set(range(5, 60, 10)),
}


class WorkerSettings:
    redis_settings = RedisSettings.from_dsn(str(settings.redis_url))
    on_startup = startup
    health_check_interval = 60  # `arq --check` reads this; used as the container health check
    functions: ClassVar[list[Any]] = [
        heartbeat,
        deliver_notification,
        # Also enqueued right after a payment or cancellation, so money moves promptly.
        _job(jobs.process_payouts),
        _job(jobs.process_refunds),
    ]
    cron_jobs: ClassVar[list[Any]] = [
        cron(heartbeat, minute={0, 15, 30, 45}),
        *(cron(_job(fn), minute=minutes) for fn, minutes in PERIODIC.items()),
        # 02:30 UTC (03:30 in Nigeria), when few people are shopping.
        cron(_job(jobs.build_recommendations), hour={2}, minute={30}, timeout=1800),
    ]
