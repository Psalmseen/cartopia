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
from app.services import jobs, notification_service

logger = logging.getLogger("cartopia.worker")


async def heartbeat(ctx: dict[str, Any]) -> str:
    """Example cron job. Proves the worker is alive and scheduling works."""
    now = datetime.now(UTC).isoformat()
    logger.info("worker heartbeat %s", now)
    return now


async def deliver_notification(ctx: dict[str, Any], notification_id: str) -> dict:
    async with SessionLocal() as session:
        return await notification_service.deliver(session, UUID(notification_id))


def _job(fn):
    """Adapt a job to ARQ's `(ctx)` signature, keeping its name."""

    async def run(ctx: dict[str, Any]) -> int:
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
