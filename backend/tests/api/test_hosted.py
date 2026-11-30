"""Running on hosts with wiped disks and public API addresses: bucket storage, the database
address as providers write it, and the web server's gateway secret."""

import boto3
import pytest
from httpx import ASGITransport, AsyncClient
from moto import mock_aws
from pydantic import SecretStr, ValidationError

from app.core import storage as storage_module
from app.core.config import Settings, settings
from app.core.storage import S3Storage, StoredFiles
from app.main import app
from app.services import email_service

BUCKET = "cartopia-test"


@pytest.fixture
def bucket(monkeypatch):
    with mock_aws():
        client = boto3.client("s3", region_name="us-east-1")
        client.create_bucket(Bucket=BUCKET)
        monkeypatch.setattr(settings, "s3_bucket", BUCKET)
        monkeypatch.setattr(storage_module, "s3_client", lambda: client)
        yield client


def keys(client) -> list[str]:
    return [o["Key"] for o in client.list_objects_v2(Bucket=BUCKET).get("Contents", [])]


def test_files_survive_a_wiped_disk(bucket, tmp_path) -> None:
    store = S3Storage(str(tmp_path / "private"), "private")
    key = store.save("kyc/abc", b"identity", "pdf")
    assert keys(bucket) == [f"private/{key}"]

    store.path_for(key).unlink()  # what a restart does
    assert store.path_for(key).read_bytes() == b"identity"
    assert [p.name for p in (tmp_path / "private/kyc/abc").iterdir()] == [key.split("/")[-1]]

    store.delete(key)
    assert keys(bucket) == []
    assert not store.path_for(key).exists()


def test_a_missing_file_stays_missing_and_paths_cannot_escape(bucket, tmp_path) -> None:
    store = S3Storage(str(tmp_path / "private"), "private")
    assert not store.path_for("chat/nothing.webp").exists()
    for bad in ("../public/secret.webp", "/etc/passwd"):
        with pytest.raises(ValueError):
            store.path_for(bad)


def test_a_failed_upload_leaves_nothing_behind(bucket, tmp_path, monkeypatch) -> None:
    store = S3Storage(str(tmp_path / "private"), "private")
    monkeypatch.setattr(settings, "s3_bucket", "no-such-bucket")
    with pytest.raises(Exception, match="NoSuchBucket"):
        store.save("chat/x", b"photo", "webp")
    assert not [p for p in (tmp_path / "private").rglob("*") if p.is_file()]


async def test_public_files_are_fetched_from_the_bucket(bucket, tmp_path) -> None:
    store = S3Storage(str(tmp_path / "public"), "public")
    key = store.save("products/p1", b"picture", "webp")
    store.path_for(key).unlink()
    files = StoredFiles(store)
    async with AsyncClient(transport=ASGITransport(app=files), base_url="http://files") as client:
        found = await client.get(f"/{key}")
        assert found.status_code == 200 and found.content == b"picture"
        assert found.headers["content-type"] == "image/webp"
    # Starlette turns a miss into an HTTPException for the app around it to render.
    for path in (f"/{key}.missing", "/../private/x", "/.hidden"):
        assert files.lookup_path(path.lstrip("/"))[1] is None


def test_bucket_storage_needs_its_settings() -> None:
    with pytest.raises(ValidationError, match="S3_BUCKET"):
        Settings(storage_backend="s3", _env_file=None)


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        (
            "postgresql://u:p@ep-x.eu.neon.tech/db?sslmode=require&channel_binding=require",
            "postgresql+asyncpg://u:p@ep-x.eu.neon.tech/db?ssl=require",
        ),
        ("postgres://u:p@host:5432/db", "postgresql+asyncpg://u:p@host:5432/db"),
        ("postgresql+asyncpg://u:p@db:5432/db", "postgresql+asyncpg://u:p@db:5432/db"),
    ],
)
def test_database_addresses_are_accepted_as_providers_write_them(given, expected) -> None:
    assert str(Settings(database_url=given, _env_file=None).database_url) == expected


@pytest.fixture
def gated(monkeypatch):
    monkeypatch.setattr(settings, "gateway_secret", SecretStr("only-the-web-server"))


async def test_without_the_secret_the_api_shows_nothing(client, gated) -> None:
    for path in ("/api/v1/categories", "/api/v1/products", "/media/anything.webp"):
        assert (await client.get(path)).status_code == 404
        wrong = await client.get(path, headers={"X-Gateway-Secret": "guess"})
        assert wrong.status_code == 404
    assert (await client.get("/api/v1/health")).status_code == 200


async def test_the_web_server_gets_through_and_payments_can_report(client, gated) -> None:
    headers = {"X-Gateway-Secret": "only-the-web-server"}
    assert (await client.get("/api/v1/categories", headers=headers)).status_code == 200
    # The webhook needs no secret; it still refuses an unsigned report.
    webhook = await client.post("/api/v1/payments/webhook", json={})
    assert webhook.status_code != 404


async def test_the_visitor_address_comes_from_the_web_server(gated) -> None:
    seen = []

    async def record(scope, receive, send):
        seen.append((scope["client"][0], dict(scope["headers"])))

    from app.core.hardening import GatewayMiddleware

    async def run(*headers, kind="http"):
        scope = {
            "type": kind,
            "path": "/api/v1/products",
            "client": ("10.0.0.9", 1),
            "headers": [(k.encode(), v.encode()) for k, v in headers],
        }
        sent = []

        async def send(message):
            sent.append(message)

        await GatewayMiddleware(record)(scope, None, send)
        return sent

    secret = ("x-gateway-secret", "only-the-web-server")
    await run(secret, ("x-client-ip", "102.89.1.2"))
    await run(secret, ("x-client-ip", "not an address"))
    assert [address for address, _ in seen] == ["102.89.1.2", "127.0.0.1"]
    assert not {b"x-gateway-secret", b"x-client-ip"} & seen[0][1].keys()
    # A chat connection without the secret is closed.
    assert await run(kind="websocket") == [{"type": "websocket.close", "code": 1008}]
    assert len(seen) == 2


@pytest.mark.parametrize(
    ("environment", "address", "sent"),
    [
        ("staging", "mama-nkechi@demo.cartopia.ng", False),
        ("staging", "tester@gmail.com", True),
        ("development", "mama-nkechi@demo.cartopia.ng", True),
    ],
)
async def test_demo_addresses_get_no_real_email(monkeypatch, environment, address, sent) -> None:
    delivered = []

    async def deliver(message, **_):
        delivered.append(message["To"])

    monkeypatch.setattr(email_service.aiosmtplib, "send", deliver)
    monkeypatch.setattr(settings, "environment", environment)
    monkeypatch.setattr(settings, "email_backend", "smtp")
    await email_service.send_email(address, "Hello", "Body")
    assert delivered == ([address] if sent else [])


def test_the_app_includes_the_gateway() -> None:
    assert any(m.cls.__name__ == "GatewayMiddleware" for m in app.user_middleware)
