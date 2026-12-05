import asyncio
import json
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import jwt
import pytest
import uvicorn
from httpx import AsyncClient
from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed, InvalidStatus

from app.core.config import settings
from app.core.security import ACCESS_COOKIE, JWT_ALGORITHM
from app.main import app
from tests.api.conftest import send
from tests.conftest import ClientFactory, register

ORIGIN = "http://localhost:3000"


@pytest.fixture
async def ws_url() -> AsyncIterator[str]:
    """A real server on this event loop (the ASGI test transport can't do WebSockets)."""
    server = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=0, log_level="warning", lifespan="off")
    )
    task = asyncio.create_task(server.serve())
    while not server.started:  # noqa: ASYNC110 (uvicorn offers no startup event)
        await asyncio.sleep(0.02)
    port = server.servers[0].sockets[0].getsockname()[1]
    yield f"ws://127.0.0.1:{port}/api/v1/ws"
    server.should_exit = True
    await task


@asynccontextmanager
async def socket(url: str, client: AsyncClient | None, origin: str = ORIGIN):
    headers = {}
    if client:
        headers["Cookie"] = f"{ACCESS_COOKIE}={client.cookies.get(ACCESS_COOKIE)}"
    async with connect(url, origin=origin, additional_headers=headers) as ws:
        yield ws


async def next_event(ws, kind: str, wait: float = 3) -> dict:
    async with asyncio.timeout(wait):
        while True:
            event = json.loads(await ws.recv())
            if event["type"] == kind:
                return event


async def test_foreign_origins_are_refused(ws_url: str, client: AsyncClient) -> None:
    await register(client)
    for origin in [
        "https://evil.example",
        "http://store-s.localhost:3000.evil.example",  # not one of our store subdomains
        "http://a.b.localhost:3000",
    ]:
        with pytest.raises(InvalidStatus):
            async with socket(ws_url, client, origin=origin):
                pass


async def test_a_store_subdomain_may_connect(ws_url: str, client: AsyncClient) -> None:
    """Shoppers chat from their store's own address, so one of our store subdomains is let in."""
    await register(client)
    async with socket(ws_url, client, origin="http://store-s.localhost:3000") as ws:
        assert (await next_event(ws, "ready"))["type"] == "ready"


async def test_requires_a_session(ws_url: str) -> None:
    async with socket(ws_url, None) as ws:
        with pytest.raises(ConnectionClosed) as closed:
            await ws.recv()
    assert closed.value.rcvd.code == 4401


async def test_socket_closes_when_the_access_token_expires(
    ws_url: str, client: AsyncClient
) -> None:
    me = await register(client)
    short_lived = jwt.encode(
        {"sub": me["id"], "roles": ["buyer"], "type": "access", "exp": int(time.time()) + 3},
        settings.secret_key,
        algorithm=JWT_ALGORITHM,
    )
    headers = {"Cookie": f"{ACCESS_COOKIE}={short_lived}"}
    async with connect(ws_url, origin=ORIGIN, additional_headers=headers) as ws:
        await next_event(ws, "ready")
        with pytest.raises(ConnectionClosed) as closed:
            async with asyncio.timeout(8):
                await ws.recv()
    assert closed.value.rcvd.code == 4401


async def test_live_messages_typing_read_and_presence(
    ws_url: str,
    chat: dict,
    make_client: ClientFactory,
) -> None:
    buyer, seller, cid = chat["buyer"], chat["seller"], chat["id"]
    stranger = await make_client()
    await register(stranger, email="x@example.com")

    async def presence() -> dict:
        return (await buyer.get(f"/api/v1/conversations/{cid}")).json()

    assert (await presence())["online"] is False
    async with socket(ws_url, seller) as s_ws, socket(ws_url, stranger) as x_ws:
        await next_event(s_ws, "ready")
        await next_event(x_ws, "ready")
        assert (await presence())["online"] is True

        async with socket(ws_url, buyer) as b_ws:
            await next_event(b_ws, "ready")
            sent = await send(buyer, cid, "Hello there")
            live = await next_event(s_ws, "message")
            assert live["message"]["body"] == "Hello there" and live["message"]["mine"] is False
            echo = await next_event(b_ws, "message")
            assert echo["message"]["mine"] is True
            note = await next_event(s_ws, "notification")
            assert note["notification"]["url"] == f"/inbox/{cid}"

            await b_ws.send(json.dumps({"type": "typing", "conversation_id": cid}))
            assert (await next_event(s_ws, "typing"))["conversation_id"] == cid

            await seller.post(
                f"/api/v1/conversations/{cid}/read", json={"last_message_id": sent["id"]}
            )
            read = await next_event(b_ws, "read")
            assert (read["side"], read["last_read_id"]) == ("selling", sent["id"])

        # A stranger can't push typing into a thread, and hears nothing from it.
        await x_ws.send(json.dumps({"type": "typing", "conversation_id": cid}))
        await x_ws.send(json.dumps({"type": "ping"}))
        assert json.loads(await asyncio.wait_for(x_ws.recv(), 3)) == {"type": "pong"}
        with pytest.raises(TimeoutError):
            await next_event(s_ws, "typing", wait=0.5)

    await asyncio.sleep(0.2)
    after = await presence()
    assert after["online"] is False and after["last_seen_at"]
