"""Web Push end to end: a local fake push service receives the real encrypted request and the
test decrypts it with the subscription's private key, as a browser would."""

import base64
import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from uuid import UUID

import http_ece
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from httpx import AsyncClient
from sqlalchemy import select

from app.core.config import settings
from app.db.session import SessionLocal
from app.models import PushSubscription
from app.services import notification_service
from app.services.notification_service import endpoint_allowed
from scripts.generate_vapid_keys import generate
from tests.api.conftest import send
from tests.conftest import ClientFactory, register


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


class Browser:
    """The receiving side of a push subscription."""

    def __init__(self) -> None:
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.auth = os.urandom(16)

    def keys(self) -> dict:
        public = self.key.public_key().public_bytes(
            serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
        )
        return {"p256dh": b64(public), "auth": b64(self.auth)}

    def decrypt(self, body: bytes) -> dict:
        plain = http_ece.decrypt(
            body, private_key=self.key, auth_secret=self.auth, version="aes128gcm"
        )
        return json.loads(plain)


@pytest.fixture
def push_service(monkeypatch):
    received: list[dict] = []
    status = {"code": 201}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = self.rfile.read(int(self.headers["content-length"]))
            headers = {k.lower(): v for k, v in self.headers.items()}
            received.append({"path": self.path, "headers": headers, "body": body})
            self.send_response(status["code"])
            self.end_headers()

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    host = f"127.0.0.1:{server.server_port}"
    public, private = generate()
    monkeypatch.setattr(settings, "push_extra_allowed_hosts", host)
    monkeypatch.setattr(settings, "vapid_public_key", public)
    monkeypatch.setattr(settings, "vapid_private_key", private)
    yield {"url": f"http://{host}/push/", "received": received, "status": status}
    server.shutdown()


async def subscribe(client: AsyncClient, endpoint: str, browser: Browser):
    return await client.post(
        "/api/v1/me/push-subscriptions", json={"endpoint": endpoint, "keys": browser.keys()}
    )


async def deliver(job: tuple) -> dict:
    async with SessionLocal() as session:
        return await notification_service.deliver(session, UUID(job[1]))


async def stored() -> list[PushSubscription]:
    async with SessionLocal() as session:
        return list(await session.scalars(select(PushSubscription)))


@pytest.mark.parametrize(
    ("endpoint", "ok"),
    [
        ("https://fcm.googleapis.com/fcm/send/abc", True),
        ("https://updates.push.services.mozilla.com/wpush/v2/x", True),
        ("https://web.push.apple.com/abc", True),
        ("https://db5p.notify.windows.com/w/?token=x", True),
        ("http://fcm.googleapis.com/fcm/send/abc", False),
        ("https://fcm.googleapis.com.evil.com/x", False),
        ("https://user@fcm.googleapis.com/x", False),
        ("https://fcm.googleapis.com:8443/x", False),
        ("https://localhost/x", False),
        ("http://169.254.169.254/latest/meta-data", False),
        ("http://db:5432/", False),
    ],
)
def test_only_real_push_services_are_accepted(endpoint: str, ok: bool) -> None:
    assert endpoint_allowed(endpoint) is ok


async def test_seller_receives_encrypted_push_for_new_message(
    chat: dict,
    jobs: list,
    push_service: dict,
) -> None:
    browser = Browser()
    res = await subscribe(chat["seller"], push_service["url"] + "phone", browser)
    assert res.status_code == 204, res.text
    await send(chat["buyer"], chat["id"], "Is it still available?")
    result = await deliver(jobs[-1])
    assert result == {"skipped": False, "pushed": 1, "emailed": False}

    [request] = push_service["received"]
    assert request["headers"]["authorization"].startswith("vapid t=")
    assert request["headers"]["urgency"] == "high"  # wakes a dozing phone
    payload = browser.decrypt(request["body"])
    assert payload == {
        "title": "Ada O.",
        "body": "Is it still available?",
        "url": f"/inbox/{chat['id']}",
        "tag": f"chat:{chat['id']}",
        "badge_count": 1,
    }
    assert b"available" not in request["body"]  # only the browser can read it


async def test_no_push_when_read_or_turned_off(
    chat: dict,
    jobs: list,
    push_service: dict,
) -> None:
    await subscribe(chat["seller"], push_service["url"] + "a", Browser())
    message = await send(chat["buyer"], chat["id"], "one")
    await chat["seller"].post(
        f"/api/v1/conversations/{chat['id']}/read", json={"last_message_id": message["id"]}
    )
    assert (await deliver(jobs[-1]))["skipped"] is True

    await chat["seller"].put(
        "/api/v1/me/notification-preferences", json={"preferences": {"chat": {"push": False}}}
    )
    await send(chat["buyer"], chat["id"], "two")
    assert (await deliver(jobs[-1]))["pushed"] == 0
    assert push_service["received"] == []


async def test_gone_subscriptions_are_removed(
    chat: dict,
    jobs: list,
    push_service: dict,
) -> None:
    await subscribe(chat["seller"], push_service["url"] + "old", Browser())
    push_service["status"]["code"] = 410
    await send(chat["buyer"], chat["id"], "hi")
    assert (await deliver(jobs[-1]))["pushed"] == 0
    assert await stored() == []


async def test_device_moves_to_latest_user_and_can_be_removed(
    client: AsyncClient, make_client: ClientFactory, push_service: dict
) -> None:
    first, second = client, await make_client()
    await register(first, email="a@example.com")
    await register(second, email="b@example.com")
    endpoint = push_service["url"] + "shared-device"
    await subscribe(first, endpoint, Browser())
    await subscribe(second, endpoint, Browser())
    [row] = await stored()
    me = (await second.get("/api/v1/me")).json()
    assert str(row.user_id) == me["id"]

    url = "/api/v1/me/push-subscriptions/remove"
    await first.post(url, json={"endpoint": endpoint})  # not theirs any more
    assert len(await stored()) == 1
    await second.post(url, json={"endpoint": endpoint})
    assert await stored() == []
    bad = await subscribe(second, "https://evil.example/x", Browser())
    assert bad.status_code == 422
