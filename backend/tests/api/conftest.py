"""Fixtures shared by the chat, push and WebSocket tests."""

from uuid import uuid4

import pytest
from httpx import AsyncClient

from app.core import queue
from tests.api.test_catalogue import make_seller
from tests.api.test_marketplace import publish
from tests.conftest import ClientFactory, register

STORE = "store-s"


@pytest.fixture(autouse=True)
def jobs(monkeypatch) -> list[tuple]:
    """Record background jobs instead of sending them to a worker."""
    recorded: list[tuple] = []

    async def fake_enqueue(job, *args, **kwargs):
        recorded.append((job, *args))

    monkeypatch.setattr(queue, "enqueue", fake_enqueue)
    return recorded


@pytest.fixture
async def chat(client: AsyncClient, make_client: ClientFactory) -> dict:
    """A verified seller with a product, a buyer, and their (empty) conversation."""
    await make_seller(client)
    product = await publish(client)
    buyer = await make_client()
    await register(buyer, email="buyer@example.com")
    res = await buyer.post("/api/v1/conversations", json={"seller_slug": STORE})
    assert res.status_code == 200, res.text
    return {"seller": client, "buyer": buyer, "id": res.json()["id"], "product": product}


async def send(client: AsyncClient, cid: str, body: str, **extra) -> dict:
    res = await client.post(
        f"/api/v1/conversations/{cid}/messages",
        json={"body": body, "client_id": str(uuid4()), **extra},
    )
    assert res.status_code == 201, res.text
    return res.json()
