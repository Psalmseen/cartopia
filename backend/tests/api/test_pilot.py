"""A pilot launch: sellers by invitation only, a pause on checkout, and the payments mode."""

from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.core.config import settings
from app.db.session import SessionLocal
from app.models import AuditLog, SellerInvite, SellerProfile
from tests.api.test_sellers import PROFILE
from tests.conftest import ClientFactory, register

API = "/api/v1"


@pytest.fixture
async def locked(admin_client: AsyncClient) -> AsyncClient:
    """The admin, with seller sign-up by invitation (the way a new site starts)."""
    res = await admin_client.put(f"{API}/admin/pilot", json={"seller_invite_only": True})
    assert res.status_code == 200 and res.json()["seller_invite_only"] is True
    return admin_client


async def invite(admin: AsyncClient, note: str = "Ada, staff", days: int = 14) -> dict:
    res = await admin.post(f"{API}/admin/seller-invites", json={"note": note, "days": days})
    assert res.status_code == 201, res.text
    return res.json()


async def apply(client: AsyncClient, code: str | None = None):
    body = {**PROFILE, **({"invite_code": code} if code is not None else {})}
    return await client.post(f"{API}/sellers/me", json=body)


async def new_customer(make_client: ClientFactory, email: str) -> AsyncClient:
    client = await make_client()
    await register(client, email=email)
    return client


async def test_nobody_can_apply_without_an_invite(
    locked: AsyncClient, make_client: ClientFactory
) -> None:
    customer = await new_customer(make_client, "buyer@example.com")
    assert (await customer.get(f"{API}/sellers/signup-status")).json() == {"invite_only": True}
    for code in (None, "", "made-up-code"):
        res = await apply(customer, code)
        assert res.status_code == 403 and "invitation" in res.text
    assert (await customer.get(f"{API}/sellers/me")).json() is None


async def test_an_invite_lets_one_person_apply_once(
    locked: AsyncClient, make_client: ClientFactory
) -> None:
    made = await invite(locked)
    assert (await locked.get(f"{API}/sellers/invite/{made['code']}")).json() == {"valid": True}
    first = await new_customer(make_client, "first@example.com")
    assert (await apply(first, made["code"])).status_code == 201
    assert (await first.get(f"{API}/sellers/me")).json()["store_name"] == PROFILE["store_name"]

    second = await new_customer(make_client, "second@example.com")
    res = await apply(second, made["code"])
    assert res.status_code == 403 and "already been used" in res.text
    assert (await second.get(f"{API}/sellers/invite/{made['code']}")).json() == {"valid": False}

    listed = (await locked.get(f"{API}/admin/seller-invites")).json()
    assert [(i["note"], i["state"], i["used_by"]) for i in listed] == [
        ("Ada, staff", "used", "first@example.com")
    ]


async def test_expired_and_revoked_invites_do_not_work(
    locked: AsyncClient, make_client: ClientFactory
) -> None:
    stale, pulled = await invite(locked, "old"), await invite(locked, "pulled")
    async with SessionLocal() as session:
        row = await session.scalar(select(SellerInvite).where(SellerInvite.code == stale["code"]))
        row.expires_at = datetime.now(UTC) - timedelta(minutes=1)
        await session.commit()
    res = await locked.post(f"{API}/admin/seller-invites/{pulled['id']}/revoke")
    assert res.json()["state"] == "revoked"

    customer = await new_customer(make_client, "late@example.com")
    assert "expired" in (await apply(customer, stale["code"])).text
    assert "no longer valid" in (await apply(customer, pulled["code"])).text
    states = {
        i["note"]: i["state"] for i in (await locked.get(f"{API}/admin/seller-invites")).json()
    }
    assert states == {"old": "expired", "pulled": "revoked"}


async def test_a_failed_application_leaves_the_invite_unused(
    locked: AsyncClient, make_client: ClientFactory
) -> None:
    made = await invite(locked)
    customer = await new_customer(make_client, "typo@example.com")
    bad = await customer.post(
        f"{API}/sellers/me", json={**PROFILE, "phone": "123", "invite_code": made["code"]}
    )
    assert bad.status_code == 422
    async with SessionLocal() as session:
        row = await session.scalar(select(SellerInvite))
        assert row.used_at is None
    assert (await apply(customer, made["code"])).status_code == 201


async def test_opening_sign_up_again_and_admins_need_no_invite(
    locked: AsyncClient, make_client: ClientFactory
) -> None:
    assert (await apply(locked)).status_code == 201  # an admin may open a store
    await locked.put(f"{API}/admin/pilot", json={"seller_invite_only": False})
    customer = await new_customer(make_client, "free@example.com")
    assert (await customer.get(f"{API}/sellers/signup-status")).json() == {"invite_only": False}
    assert (await apply(customer)).status_code == 201


async def test_only_admins_manage_invites_and_switches(
    make_client: ClientFactory, admin_client: AsyncClient
) -> None:
    customer = await new_customer(make_client, "nosy@example.com")
    for method, path, body in [
        ("get", "/admin/pilot", None),
        ("put", "/admin/pilot", {"checkout_paused": True}),
        ("get", "/admin/seller-invites", None),
        ("post", "/admin/seller-invites", {"note": "x"}),
    ]:
        res = await getattr(customer, method)(f"{API}{path}", **({"json": body} if body else {}))
        assert res.status_code == 403, (path, res.status_code)
    anonymous = await make_client()
    assert (await anonymous.get(f"{API}/admin/seller-invites")).status_code == 401
    assert (await admin_client.get(f"{API}/admin/pilot")).json()["seller_invite_only"] is False


async def test_switches_and_invites_are_logged(locked: AsyncClient) -> None:
    await invite(locked)
    await locked.put(f"{API}/admin/pilot", json={"checkout_paused": True})
    await locked.put(f"{API}/admin/pilot", json={"checkout_paused": True})  # no change: no entry
    async with SessionLocal() as session:
        entries = list(await session.scalars(select(AuditLog).where(AuditLog.entity != "order")))
    assert sorted((e.entity, e.note, e.to_status) for e in entries) == [
        ("platform", "checkout_paused", "True"),
        ("platform", "seller_invite_only", "True"),
        ("seller_invite", "Ada, staff", "open"),
    ]


async def test_a_new_site_starts_locked(monkeypatch, make_client: ClientFactory) -> None:
    from app.services import pilot

    monkeypatch.setitem(pilot.DEFAULTS, "seller_invite_only", True)
    customer = await new_customer(make_client, "fresh@example.com")
    assert (await customer.get(f"{API}/sellers/signup-status")).json() == {"invite_only": True}
    assert (await apply(customer)).status_code == 403
    async with SessionLocal() as session:
        assert (await session.scalars(select(SellerProfile))).first() is None


async def test_pausing_checkout_stops_new_orders_and_shows_publicly(
    monkeypatch, admin_client: AsyncClient, make_client: ClientFactory
) -> None:
    monkeypatch.setattr(settings, "paystack_secret_key", "sk_test_local_fake_gateway")
    buyer = await new_customer(make_client, "shopper@example.com")
    status = lambda: buyer.get(f"{API}/platform/status")  # noqa: E731
    assert (await status()).json() == {"checkout_paused": False, "payments_mode": "test"}

    await admin_client.put(f"{API}/admin/pilot", json={"checkout_paused": True})
    assert (await status()).json()["checkout_paused"] is True
    body = {"address_id": "00000000-0000-0000-0000-000000000000", "expected_total": 100}
    paused = await buyer.post(f"{API}/checkout", json=body)
    assert paused.status_code == 503 and "paused" in paused.text
    quote = await buyer.post(
        f"{API}/quotes/00000000-0000-0000-0000-000000000000/checkout", json=body
    )
    assert quote.status_code == 503 and "paused" in quote.text

    await admin_client.put(f"{API}/admin/pilot", json={"checkout_paused": False})
    assert (await buyer.post(f"{API}/checkout", json=body)).status_code != 503
    assert (await status()).json()["checkout_paused"] is False


@pytest.mark.parametrize(
    ("key", "mode"),
    [("sk_live_abcdef1234567890", "live"), ("sk_test_abcdef1234567890", "test"), ("", "test")],
)
async def test_the_payments_mode_follows_the_paystack_key(
    monkeypatch, client: AsyncClient, key: str, mode: str
) -> None:
    monkeypatch.setattr(settings, "paystack_secret_key", key)
    assert (await client.get(f"{API}/platform/status")).json()["payments_mode"] == mode
