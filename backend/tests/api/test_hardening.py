"""Rate limits, request protection, security headers, metrics and production settings."""

import json
import logging

import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import ValidationError

from app.core import metrics
from app.core.config import Settings, settings
from app.core.observability import JsonFormatter, _scrub
from app.core.redis import redis_client
from app.main import app, create_app
from app.services import email_service
from app.workers import settings as worker
from tests.api.test_catalogue import create, make_seller
from tests.api.test_marketplace import publish
from tests.conftest import PASSWORD, ClientFactory, register

PUBLIC = "197.210.54.10"  # a public (Nigerian mobile) address; tests default to a private one


def client_from(address: str) -> AsyncClient:
    transport = ASGITransport(app=app, client=(address, 40000))
    return AsyncClient(transport=transport, base_url="http://test")


# ---------- rate limits ----------


async def test_overall_limit_counts_public_addresses_only(monkeypatch) -> None:
    monkeypatch.setattr(settings, "api_rate_limit_per_minute", 3)
    async with client_from(PUBLIC) as c:
        codes = [(await c.get("/api/v1/categories")).status_code for _ in range(4)]
        blocked = await c.get("/api/v1/categories")
        health = await c.get("/api/v1/health")
        webhook = await c.post("/api/v1/payments/webhook", content=b"{}")
    assert codes == [200, 200, 200, 429]
    assert blocked.headers["retry-after"] == "60"
    assert blocked.headers["x-request-id"]
    assert health.status_code == 200  # monitoring is never locked out
    assert webhook.status_code == 401  # nor are payment events (this one is unsigned)
    async with client_from("172.20.0.5") as inside:  # the web server rendering pages
        for _ in range(6):
            assert (await inside.get("/api/v1/categories")).status_code == 200


async def test_sign_in_is_limited_per_address_across_accounts(
    client: AsyncClient, monkeypatch
) -> None:
    monkeypatch.setattr(settings, "login_rate_limit_per_address", 3)
    codes = [
        (
            await client.post(
                "/api/v1/auth/login", json={"email": f"a{i}@example.com", "password": "wrong-pass"}
            )
        ).status_code
        for i in range(4)
    ]
    assert codes == [401, 401, 401, 429]


async def test_guessing_one_account_from_many_addresses_is_stopped(monkeypatch) -> None:
    monkeypatch.setattr(settings, "login_failures_per_hour", 3)
    async with client_from(PUBLIC) as owner:
        await register(owner, "target@example.com")
    body = {"email": "target@example.com", "password": "wrong-pass"}
    for i in range(3):
        async with client_from(f"197.210.60.{i + 1}") as c:
            assert (await c.post("/api/v1/auth/login", json=body)).status_code == 401
    async with client_from("197.210.60.99") as c:
        res = await c.post("/api/v1/auth/login", json={**body, "password": PASSWORD})
    assert res.status_code == 429
    assert res.headers["retry-after"] == "3600"


async def test_successful_sign_ins_do_not_count_as_failures(monkeypatch) -> None:
    monkeypatch.setattr(settings, "login_failures_per_hour", 2)
    async with client_from(PUBLIC) as c:
        await register(c, "ok@example.com")
        for _ in range(4):
            res = await c.post(
                "/api/v1/auth/login", json={"email": "ok@example.com", "password": PASSWORD}
            )
            assert res.status_code == 200


async def test_reset_emails_cannot_flood_an_inbox() -> None:
    async with client_from(PUBLIC) as owner:
        await register(owner, "flood@example.com")
    email_service.outbox.clear()
    codes = []
    for i in range(7):
        async with client_from(f"197.210.61.{i + 1}") as c:
            res = await c.post("/api/v1/auth/forgot-password", json={"email": "Flood@example.com"})
            codes.append(res.status_code)
    assert codes == [202] * 5 + [429] * 2
    assert len(email_service.outbox) == 5


async def test_rate_limit_keys_hold_no_personal_data(client: AsyncClient) -> None:
    await client.post("/api/v1/auth/forgot-password", json={"email": "private@example.com"})
    keys = await redis_client.keys("rl:*")
    assert keys and not any("private" in k or "@" in k for k in keys)
    assert min([await redis_client.ttl(k) for k in keys]) > 0


async def test_search_is_limited_per_visitor(client: AsyncClient, monkeypatch) -> None:
    monkeypatch.setattr(settings, "search_rate_limit_per_minute", 2)
    async with client_from(PUBLIC) as c:
        codes = [
            (await c.get("/api/v1/search/suggest", params={"q": "ph"})).status_code
            for _ in range(3)
        ]
        assert codes == [200, 200, 429]
        codes = [
            (await c.get("/api/v1/products", params={"q": "phone"})).status_code for _ in range(3)
        ]
        assert codes == [200, 200, 429]
        assert (await c.get("/api/v1/products")).status_code == 200  # browsing isn't search
    # The web server renders search pages for everyone from one private address.
    for _ in range(4):
        res = await client.get("/api/v1/products", params={"q": "phone"})
        assert res.status_code == 200


# ---------- request protection and headers ----------


async def test_oversized_requests_are_refused(client: AsyncClient) -> None:
    res = await client.post(
        "/api/v1/auth/login",
        content=b"x" * (1024 * 1024 + 1),
        headers={"content-type": "application/json"},
    )
    assert res.status_code == 413

    async def chunks():  # no Content-Length to check up front
        for _ in range(3):
            yield b"x" * (512 * 1024)

    res = await client.post(
        "/api/v1/auth/login", content=chunks(), headers={"content-type": "application/json"}
    )
    assert res.status_code == 413, res.text


async def test_oversized_uploads_are_refused(client: AsyncClient, monkeypatch) -> None:
    monkeypatch.setattr(settings, "max_upload_mb", 1)
    monkeypatch.setattr(settings, "max_video_mb", 1)
    await register(client)

    async def chunks():
        yield b'--x\r\nContent-Disposition: form-data; name="file"; filename="a.jpg"\r\n\r\n'
        for _ in range(5):
            yield b"x" * (512 * 1024)
        yield b"\r\n--x--\r\n"

    res = await client.post(
        "/api/v1/sellers/me/documents",
        content=chunks(),
        headers={"content-type": "multipart/form-data; boundary=x"},
    )
    assert res.status_code == 413, res.text


async def test_security_headers(client: AsyncClient) -> None:
    res = await client.get("/api/v1/categories")
    assert res.headers["x-content-type-options"] == "nosniff"
    assert res.headers["x-frame-options"] == "DENY"
    assert "default-src 'none'" in res.headers["content-security-policy"]
    assert "cache-control" not in res.headers or "no-store" not in res.headers["cache-control"]
    await register(client)
    assert (await client.get("/api/v1/me")).headers["cache-control"] == "no-store"
    docs = await client.get("/api/v1/docs")
    assert docs.status_code == 200 and "content-security-policy" not in docs.headers


async def test_request_ids(client: AsyncClient) -> None:
    given = await client.get("/api/v1/health", headers={"X-Request-ID": "trace-12345678"})
    assert given.headers["x-request-id"] == "trace-12345678"
    forged = await client.get("/api/v1/health", headers={"X-Request-ID": 'bad" id\\'})
    assert forged.headers["x-request-id"] != 'bad" id\\'


# ---------- observability ----------


async def test_metrics_are_internal_and_use_route_patterns(client: AsyncClient) -> None:
    await client.get("/api/v1/products/some-secret-looking-slug")
    await metrics.record_outcome("jobs", "process_payouts", "ok")
    await metrics.record_heartbeat()
    res = await client.get("/api/v1/internal/metrics")
    assert res.status_code == 200
    text = res.text
    assert 'route="/api/v1/products/{slug}"' in text
    assert "some-secret-looking-slug" not in text
    assert 'cartopia_jobs_total{name="process_payouts",outcome="ok"} 1' in text
    assert "cartopia_worker_heartbeat_age_seconds" in text
    proxied = await client.get(
        "/api/v1/internal/metrics", headers={"X-Forwarded-For": "197.210.54.10"}
    )
    assert proxied.status_code == 404
    tls = await client.get(
        "/api/v1/internal/tls/ask",
        params={"domain": "x.test"},
        headers={"X-Forwarded-For": "197.210.54.10"},
    )
    assert tls.status_code == 404


async def test_worker_counts_job_outcomes() -> None:
    async def fine() -> int:
        return 3

    async def broken() -> int:
        raise RuntimeError("boom")

    assert await worker._job(fine)({}) == 3
    with pytest.raises(RuntimeError):
        await worker._job(broken)({})
    counts = await redis_client.hgetall(metrics.STATS_KEY)
    assert counts == {"jobs|fine|ok": "1", "jobs|broken|failed": "1"}


def test_json_logs_and_error_reports_leave_out_secrets() -> None:
    record = logging.makeLogRecord({"msg": "request", "name": "cartopia.request", "status": 200})
    entry = json.loads(JsonFormatter().format(record))
    assert entry["message"] == "request" and entry["status"] == 200
    event = _scrub(
        {
            "request": {
                "url": "https://api.cartopia.ng/x?token=abc",
                "query_string": "token=abc",
                "cookies": {"cartopia_at": "t"},
                "headers": {"authorization": "Bearer t"},
                "data": {"password": "p"},
                "method": "POST",
            }
        },
        {},
    )
    assert event["request"] == {"url": "https://api.cartopia.ng/x", "method": "POST"}


# ---------- production settings ----------

LIVE = {
    "environment": "production",
    "secret_key": "k" * 48,
    "debug": False,
    "cookie_secure": True,
    "frontend_url": "https://cartopia.ng",
    "api_public_url": "https://api.cartopia.ng",
    "cors_origins": "https://cartopia.ng",
    "storefront_root_domain": "cartopia.ng",
    "email_backend": "smtp",
    "smtp_security": "starttls",
    "paystack_secret_key": "sk_test_abc",
    "paystack_base_url": "",
    "dns_fake_file": "",
    "push_extra_allowed_hosts": "",
}


@pytest.mark.parametrize(
    "unsafe",
    [
        {"debug": True},
        {"cookie_secure": False},
        {"frontend_url": "http://cartopia.ng"},
        {"cors_origins": "https://cartopia.ng,http://localhost:3000"},
        {"storefront_root_domain": "localhost:3000"},
        {"email_backend": "console"},
        {"smtp_security": "none"},
        {"email_backend": "brevo"},  # without BREVO_API_KEY
        {"paystack_secret_key": ""},
    ],
)
def test_production_refuses_unsafe_settings(unsafe: dict) -> None:
    Settings(_env_file=None, **LIVE)
    with pytest.raises(ValidationError, match="Unsafe production settings"):
        Settings(_env_file=None, **{**LIVE, **unsafe})


def test_production_accepts_brevo_with_a_key() -> None:
    Settings(_env_file=None, **{**LIVE, "email_backend": "brevo", "brevo_api_key": "xkeysib-test"})


def test_production_hides_the_api_reference(monkeypatch) -> None:
    monkeypatch.setattr(settings, "environment", "production")
    live = create_app()
    assert live.docs_url is None and live.openapi_url is None


# ---------- search engines ----------


async def test_sitemap_lists_only_what_the_public_can_see(
    client: AsyncClient, make_client: ClientFactory
) -> None:
    await make_seller(client, email="open@example.com")
    shown = await publish(client)
    await create(client, title="Still a draft")
    other = await make_client()
    await make_seller(other, email="waiting@example.com", verified=False)
    await create(other, title="From an unverified store")
    body = (await client.get("/api/v1/seo/sitemap")).json()
    assert [p["slug"] for p in body["products"]] == [shown["slug"]]
    assert "womens-clothing" in body["categories"]
