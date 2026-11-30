"""Metrics in Prometheus text format.

Requests are counted in the API process. Background jobs and push notifications run in the
worker, so their counts are kept in Redis and read back when metrics are collected.

With several API processes, set PROMETHEUS_MULTIPROC_DIR to an empty writable directory.
"""

import contextlib
import os
import time

from prometheus_client import (
    CONTENT_TYPE_LATEST,
    REGISTRY,
    CollectorRegistry,
    Counter,
    Histogram,
    generate_latest,
    multiprocess,
)
from redis.exceptions import RedisError
from starlette.types import Scope

from app.core.redis import redis_client

CONTENT_TYPE = CONTENT_TYPE_LATEST
STATS_KEY = "stats:outcomes"
HEARTBEAT_KEY = "stats:worker-heartbeat"
QUEUE_KEY = "arq:queue"
_METHODS = {"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"}

REQUESTS = Counter("cartopia_http_requests", "API requests", ["method", "route", "status"])
DURATION = Histogram("cartopia_http_request_duration_seconds", "API response time", ["route"])


def route_of(scope: Scope) -> str:
    """The route's pattern (`/api/v1/products/{slug}`), never the raw path, so labels stay few."""
    # FastAPI keeps the prefixed pattern here; `route.path` alone omits the router prefix.
    context = scope.get("fastapi", {}).get("effective_route_context")
    path = getattr(context, "path_format", None) or getattr(scope.get("route"), "path", None)
    return path or "unmatched"


def observe_request(method: str, route: str, status: int, seconds: float) -> None:
    method = method if method in _METHODS else "other"
    REQUESTS.labels(method, route, str(status)).inc()
    DURATION.labels(route).observe(seconds)


async def record_outcome(kind: str, name: str, outcome: str, count: int = 1) -> None:
    """Counts something the worker did. Never fails the job that reports it."""
    if count <= 0:
        return
    with contextlib.suppress(RedisError):
        await redis_client.hincrby(STATS_KEY, f"{kind}|{name}|{outcome}", count)


async def record_heartbeat() -> None:
    await redis_client.set(HEARTBEAT_KEY, str(time.time()))


async def _shared_metrics() -> str:
    try:
        counts = await redis_client.hgetall(STATS_KEY)
        beat = await redis_client.get(HEARTBEAT_KEY)
        waiting = await redis_client.zcard(QUEUE_KEY)
    except RedisError:
        return "# TYPE cartopia_redis_up gauge\ncartopia_redis_up 0\n"
    lines = ["# TYPE cartopia_redis_up gauge", "cartopia_redis_up 1"]
    by_kind: dict[str, list[str]] = {}
    for key, value in sorted(counts.items()):
        kind, name, outcome = key.split("|", 2)
        by_kind.setdefault(kind, []).append(
            f'cartopia_{kind}_total{{name="{name}",outcome="{outcome}"}} {int(value)}'
        )
    for kind, rows in by_kind.items():
        lines += [f"# TYPE cartopia_{kind}_total counter", *rows]
    lines += ["# TYPE cartopia_queue_waiting gauge", f"cartopia_queue_waiting {waiting}"]
    if beat:
        lines += [
            "# TYPE cartopia_worker_heartbeat_age_seconds gauge",
            f"cartopia_worker_heartbeat_age_seconds {max(0.0, time.time() - float(beat)):.0f}",
        ]
    return "\n".join(lines) + "\n"


async def render() -> bytes:
    registry = REGISTRY
    if os.environ.get("PROMETHEUS_MULTIPROC_DIR"):
        registry = CollectorRegistry()
        multiprocess.MultiProcessCollector(registry)
    return generate_latest(registry) + (await _shared_metrics()).encode()
