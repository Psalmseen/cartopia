import os
import tempfile

# Point the app at the test database / Redis DB *before* importing it.
os.environ["DATABASE_URL"] = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+asyncpg://cartopia:cartopia@localhost:5432/cartopia_test"
)
os.environ["REDIS_URL"] = os.environ.get("TEST_REDIS_URL", "redis://localhost:6379/1")
os.environ["ENVIRONMENT"] = "test"
os.environ["EMAIL_BACKEND"] = "console"
os.environ["MEDIA_ROOT"] = tempfile.mkdtemp(prefix="cartopia-media-")

from collections.abc import AsyncIterator, Awaitable, Callable

import pytest
from alembic.config import Config
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from alembic import command
from app.core.redis import redis_client
from app.core.security import hash_password
from app.db.base import Base
from app.db.session import SessionLocal
from app.main import app
from app.models import User, UserRole

PASSWORD = "secret123"
# Seeded by migrations; tests must not wipe them.
REFERENCE_TABLES = {"categories"}


@pytest.fixture(scope="session", autouse=True)
def migrated_db() -> None:
    """Run the real migrations once, so tests also cover them."""
    cfg = Config(os.path.join(os.path.dirname(__file__), "..", "alembic.ini"))
    command.upgrade(cfg, "head")
    # Earlier versions of clean_state truncated reference data; re-run the seed if it's missing.
    import asyncio

    from sqlalchemy.ext.asyncio import create_async_engine
    from sqlalchemy.pool import NullPool

    async def categories_missing() -> bool:
        # Own engine: the app's pool must not hold connections bound to this throwaway loop.
        engine = create_async_engine(os.environ["DATABASE_URL"], poolclass=NullPool)
        async with engine.connect() as conn:
            exists = await conn.scalar(text("SELECT EXISTS (SELECT 1 FROM categories)"))
        await engine.dispose()
        return not exists

    if asyncio.run(categories_missing()):
        command.downgrade(cfg, "dfd4774493c1")
        command.upgrade(cfg, "head")


@pytest.fixture(autouse=True)
def sellers_may_apply_freely(monkeypatch) -> None:
    """A new site starts invitation-only; most tests aren't about that."""
    from app.services import pilot

    monkeypatch.setitem(pilot.DEFAULTS, "seller_invite_only", False)


@pytest.fixture(autouse=True)
async def clean_state() -> AsyncIterator[None]:
    yield
    tables = ", ".join(
        t.name for t in Base.metadata.sorted_tables if t.name not in REFERENCE_TABLES
    )
    async with SessionLocal() as session:
        await session.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
        await session.commit()
    await redis_client.flushdb()


@pytest.fixture
async def client() -> AsyncIterator[AsyncClient]:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c


ClientFactory = Callable[[], Awaitable[AsyncClient]]


@pytest.fixture
async def make_client() -> AsyncIterator[ClientFactory]:
    """Extra independent clients (separate cookie jars) for multi-user tests."""
    clients: list[AsyncClient] = []

    async def factory() -> AsyncClient:
        c = AsyncClient(transport=ASGITransport(app=app), base_url="http://test")
        clients.append(c)
        return c

    yield factory
    for c in clients:
        await c.aclose()


async def register(client: AsyncClient, email: str = "ada@example.com", **extra) -> dict:
    res = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": PASSWORD, "full_name": "Ada Obi", **extra},
    )
    assert res.status_code == 201, res.text
    return res.json()


@pytest.fixture
async def admin_client(make_client: ClientFactory) -> AsyncClient:
    async with SessionLocal() as session:
        session.add(
            User(
                email="admin@cartopia.ng",
                full_name="Admin",
                password_hash=hash_password(PASSWORD),
                roles=[UserRole.BUYER.value, UserRole.ADMIN.value],
            )
        )
        await session.commit()
    c = await make_client()
    res = await c.post(
        "/api/v1/auth/login", json={"email": "admin@cartopia.ng", "password": PASSWORD}
    )
    assert res.status_code == 200, res.text
    return c
