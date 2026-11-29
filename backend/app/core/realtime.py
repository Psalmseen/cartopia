"""Real-time fan-out over Redis pub/sub, so any API instance can reach any connected user."""

import json
import logging
from collections.abc import Iterable
from uuid import UUID

from app.core.redis import redis_client

logger = logging.getLogger("cartopia.realtime")

PRESENCE_TTL = 70  # seconds; clients ping every 25s
LAST_SEEN_TTL = 30 * 86400


def user_channel(user_id: UUID) -> str:
    return f"rt:user:{user_id}"


async def publish(user_ids: Iterable[UUID], event: dict) -> None:
    """Best effort: a missed live event is recovered when the client refetches."""
    data = json.dumps(event, default=str)
    try:
        for user_id in set(user_ids):
            await redis_client.publish(user_channel(user_id), data)
    except Exception:
        logger.exception("Could not publish realtime event %s", event.get("type"))


async def presence_connect(user_id: UUID) -> None:
    await redis_client.incr(f"conn:{user_id}")
    await presence_ping(user_id)


async def presence_ping(user_id: UUID) -> None:
    await redis_client.set(f"presence:{user_id}", "1", ex=PRESENCE_TTL)
    await redis_client.expire(f"conn:{user_id}", PRESENCE_TTL)


async def presence_disconnect(user_id: UUID, now_iso: str) -> None:
    if await redis_client.decr(f"conn:{user_id}") <= 0:
        await redis_client.delete(f"conn:{user_id}", f"presence:{user_id}")
        await redis_client.set(f"lastseen:{user_id}", now_iso, ex=LAST_SEEN_TTL)


async def presence_of(user_id: UUID) -> tuple[bool, str | None]:
    if await redis_client.exists(f"presence:{user_id}"):
        return True, None
    return False, await redis_client.get(f"lastseen:{user_id}")
