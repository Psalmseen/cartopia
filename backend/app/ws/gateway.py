"""Authenticated WebSocket: pushes a user's live events and relays typing and presence.

Browsers send cookies on cross-site WebSocket handshakes and CORS doesn't apply to them, so the
Origin header is checked here to prevent cross-site WebSocket hijacking.
"""

import asyncio
import contextlib
import json
import logging
import re
import time
from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.core import realtime
from app.core.config import settings
from app.core.redis import redis_client
from app.core.security import ACCESS_COOKIE, decode_access_token
from app.db.session import SessionLocal
from app.models import User
from app.services import chat_service

logger = logging.getLogger("cartopia.ws")
router = APIRouter()

UNAUTHORIZED = 4401  # client should refresh its session, then reconnect
FORBIDDEN_ORIGIN = 4403
TYPING_INTERVAL = 1.0  # seconds between relayed typing events per connection


@router.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket) -> None:
    origin = websocket.headers.get("origin", "")
    # The marketplace, or one of our own store subdomains (shoppers chat from a store's address).
    if origin not in settings.cors_origin_list and not re.fullmatch(
        settings.storefront_origin_pattern, origin
    ):
        await websocket.close(code=FORBIDDEN_ORIGIN)  # rejected during the handshake
        return
    await websocket.accept()
    token = websocket.cookies.get(ACCESS_COOKIE)
    claims = decode_access_token(token) if token else None
    user = None
    if claims:
        async with SessionLocal() as session:
            user = await session.get(User, UUID(claims["sub"]))
    if user is None or not user.is_active:
        await websocket.close(code=UNAUTHORIZED)
        return

    pubsub = redis_client.pubsub()
    await pubsub.subscribe(realtime.user_channel(user.id))
    await realtime.presence_connect(user.id)
    try:
        await websocket.send_json({"type": "ready"})
        tasks = [
            asyncio.create_task(_forward(websocket, pubsub)),
            asyncio.create_task(_receive(websocket, user)),
            # The socket lives no longer than the access token that opened it.
            asyncio.create_task(asyncio.sleep(max(0.0, claims["exp"] - time.time()))),
        ]
        done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in pending:
            task.cancel()
        for task in pending:
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task
        if tasks[2] in done:
            await websocket.close(code=UNAUTHORIZED)
        for task in done:
            error = task.exception()
            if error and not isinstance(error, WebSocketDisconnect):
                logger.error("WebSocket task failed", exc_info=error)
    except (WebSocketDisconnect, RuntimeError):
        pass  # the client went away mid-send
    finally:
        with contextlib.suppress(Exception):
            await pubsub.unsubscribe()
            await pubsub.aclose()
            await realtime.presence_disconnect(user.id, datetime.now(UTC).isoformat())


async def _forward(websocket: WebSocket, pubsub) -> None:
    async for item in pubsub.listen():
        if item["type"] == "message":
            await websocket.send_text(item["data"])


async def _receive(websocket: WebSocket, user: User) -> None:
    last_typing = 0.0
    while True:
        raw = await websocket.receive_text()
        if len(raw) > 500:
            continue
        try:
            data = json.loads(raw)
            kind = data.get("type")
        except (ValueError, AttributeError):
            continue
        if kind == "ping":
            await realtime.presence_ping(user.id)
            await websocket.send_json({"type": "pong"})
        elif kind == "typing" and time.monotonic() - last_typing >= TYPING_INTERVAL:
            last_typing = time.monotonic()
            await _relay_typing(user, data.get("conversation_id"))


async def _relay_typing(user: User, conversation_id: object) -> None:
    try:
        cid = UUID(str(conversation_id))
        async with SessionLocal() as session:
            user_row = await session.get(User, user.id)
            p = await chat_service.participation(session, user_row, cid)
    except (ValueError, chat_service.ChatError):
        return  # not a participant: ignore silently
    if not p.blocked:
        await realtime.publish([p.other_user_id], {"type": "typing", "conversation_id": str(cid)})
