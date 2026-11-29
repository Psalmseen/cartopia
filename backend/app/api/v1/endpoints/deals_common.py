"""Shared plumbing for the request, offer and quote endpoints."""

from collections.abc import Awaitable

from fastapi import HTTPException

from app.services.errors import OrderError
from app.services.platform import Outbox


async def run[T](action: Awaitable[T]) -> T:
    try:
        return await action
    except OrderError as e:
        raise HTTPException(e.status, e.detail) from None


async def finish(session, outbox: Outbox) -> None:
    await session.commit()
    await outbox.send()
