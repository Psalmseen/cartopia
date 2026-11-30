"""Rate limits: fixed-window counters in Redis.

The client address is `request.client.host`. Behind a reverse proxy the server must be told to
trust it (uvicorn `--forwarded-allow-ips`), otherwise every visitor shares the proxy's address.
"""

import hashlib
import ipaddress

from fastapi import HTTPException, Request, status

from app.core.redis import redis_client


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def is_public(address: str) -> bool:
    try:
        return ipaddress.ip_address(address).is_global
    except ValueError:
        return False


def _redis_key(bucket: str, *parts: str) -> str:
    # Keys are hashed: they can contain email addresses, which don't belong in Redis key names.
    digest = hashlib.sha256("|".join(p.lower() for p in parts).encode()).hexdigest()[:32]
    return f"rl:{bucket}:{digest}"


async def _hit(key: str, window: int) -> int:
    # One transaction, so a counter can never be left without an expiry.
    async with redis_client.pipeline(transaction=True) as pipe:
        pipe.incr(key)
        pipe.expire(key, window, nx=True)
        count, _ = await pipe.execute()
    return int(count)


def too_many(window: int) -> HTTPException:
    wait = "a minute" if window <= 60 else "a while"
    return HTTPException(
        status.HTTP_429_TOO_MANY_REQUESTS,
        f"Too many attempts. Please wait {wait}.",
        headers={"Retry-After": str(window)},
    )


async def enforce_rate_limit(
    request: Request, bucket: str, key: str, limit: int, window: int = 60
) -> None:
    """Allow `limit` calls per window for this client address and `key`; then raise 429."""
    if await _hit(_redis_key(bucket, client_ip(request), key), window) > limit:
        raise too_many(window)


async def enforce_shared_limit(bucket: str, key: str, limit: int, window: int) -> None:
    """Like `enforce_rate_limit`, but counted across every address (e.g. per email account)."""
    if await _hit(_redis_key(bucket, key), window) > limit:
        raise too_many(window)


async def over_limit(bucket: str, key: str, limit: int) -> bool:
    """Whether `count_event` has already been called `limit` times in the current window."""
    return int(await redis_client.get(_redis_key(bucket, key)) or 0) >= limit


async def count_event(bucket: str, key: str, window: int) -> None:
    await _hit(_redis_key(bucket, key), window)


async def hit_address(address: str, bucket: str, window: int = 60) -> int:
    return await _hit(_redis_key(bucket, address), window)


async def limit_visitor(request: Request, bucket: str, limit: int) -> None:
    """For public pages: counts visitors by their own address. Calls from inside the private
    network (the web server rendering pages for many people) aren't counted."""
    if is_public(client_ip(request)):
        await enforce_rate_limit(request, bucket, "-", limit)
