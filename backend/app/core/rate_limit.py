from fastapi import HTTPException, Request, status

from app.core.redis import redis_client


async def enforce_rate_limit(request: Request, bucket: str, key: str, limit: int) -> None:
    """Fixed one-minute window counter in Redis. Raises 429 when `limit` is exceeded."""
    ip = request.client.host if request.client else "unknown"
    redis_key = f"rl:{bucket}:{ip}:{key.lower()}"
    count = await redis_client.incr(redis_key)
    if count == 1:
        await redis_client.expire(redis_key, 60)
    if count > limit:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS, "Too many attempts. Please wait a minute."
        )
