from httpx import AsyncClient

from app.core.security import ACCESS_COOKIE, REFRESH_COOKIE
from app.services.email_service import outbox
from tests.conftest import PASSWORD, ClientFactory, register


async def test_register_sets_cookies_and_returns_buyer(client: AsyncClient) -> None:
    me = await register(client, phone="0803 123 4567")
    assert me["roles"] == ["buyer"]
    assert me["phone"] == "+2348031234567"
    assert me["seller"] is None
    assert client.cookies.get(ACCESS_COOKIE) and client.cookies.get(REFRESH_COOKIE)

    res = await client.get("/api/v1/me")
    assert res.status_code == 200
    assert res.json()["email"] == "ada@example.com"


async def test_register_rejects_duplicate_email_case_insensitively(client: AsyncClient) -> None:
    await register(client)
    res = await client.post(
        "/api/v1/auth/register",
        json={"email": "ADA@example.com", "password": PASSWORD, "full_name": "Ada Two"},
    )
    assert res.status_code == 409


async def test_register_validates_password_and_phone(client: AsyncClient) -> None:
    res = await client.post(
        "/api/v1/auth/register",
        json={"email": "a@b.co", "password": "allletters", "full_name": "Al", "phone": "12345"},
    )
    assert res.status_code == 422
    fields = {e["loc"][-1] for e in res.json()["detail"]}
    assert {"password", "phone"} <= fields


async def test_login_and_wrong_password(client: AsyncClient, make_client: ClientFactory) -> None:
    await register(client)
    other = await make_client()
    bad = await other.post(
        "/api/v1/auth/login", json={"email": "ada@example.com", "password": "nope12345"}
    )
    assert bad.status_code == 401
    ok = await other.post(
        "/api/v1/auth/login", json={"email": "ada@example.com", "password": PASSWORD}
    )
    assert ok.status_code == 200
    assert (await other.get("/api/v1/me")).status_code == 200


async def test_me_requires_auth(client: AsyncClient) -> None:
    assert (await client.get("/api/v1/me")).status_code == 401


async def test_refresh_rotates_and_detects_reuse(client: AsyncClient) -> None:
    await register(client)
    old_refresh = client.cookies.get(REFRESH_COOKIE)

    res = await client.post("/api/v1/auth/refresh")
    assert res.status_code == 200
    new_refresh = client.cookies.get(REFRESH_COOKIE)
    assert new_refresh and new_refresh != old_refresh

    # Replaying the old (rotated) token revokes the whole family...
    client.cookies.set(REFRESH_COOKIE, old_refresh)
    assert (await client.post("/api/v1/auth/refresh")).status_code == 401
    # ...so the newest token stops working too.
    client.cookies.set(REFRESH_COOKIE, new_refresh)
    assert (await client.post("/api/v1/auth/refresh")).status_code == 401


async def test_logout_revokes_refresh_token(client: AsyncClient) -> None:
    await register(client)
    refresh = client.cookies.get(REFRESH_COOKIE)
    assert (await client.post("/api/v1/auth/logout")).status_code == 204
    client.cookies.set(REFRESH_COOKIE, refresh)
    assert (await client.post("/api/v1/auth/refresh")).status_code == 401


async def test_password_reset_flow(client: AsyncClient, make_client: ClientFactory) -> None:
    await register(client)
    outbox.clear()
    res = await client.post("/api/v1/auth/forgot-password", json={"email": "ada@example.com"})
    assert res.status_code == 202
    # Unknown emails get the same response and no email.
    res2 = await client.post("/api/v1/auth/forgot-password", json={"email": "who@example.com"})
    assert res2.json() == res.json()
    assert len(outbox) == 1

    body = outbox[0].get_content()
    token = body.split("token=")[1].split()[0]
    new_password = "brandnew456"
    assert (
        await client.post(
            "/api/v1/auth/reset-password", json={"token": token, "password": new_password}
        )
    ).status_code == 204
    # Token is single-use.
    assert (
        await client.post(
            "/api/v1/auth/reset-password", json={"token": token, "password": new_password}
        )
    ).status_code == 400
    # Existing sessions were revoked; the new password works.
    assert (await client.post("/api/v1/auth/refresh")).status_code == 401
    fresh = await make_client()
    ok = await fresh.post(
        "/api/v1/auth/login", json={"email": "ada@example.com", "password": new_password}
    )
    assert ok.status_code == 200


async def test_login_is_rate_limited(client: AsyncClient) -> None:
    payload = {"email": "ada@example.com", "password": "wrong-pass-1"}
    codes = [(await client.post("/api/v1/auth/login", json=payload)).status_code for _ in range(11)]
    assert codes[:10] == [401] * 10
    assert codes[10] == 429


async def test_cross_site_post_is_blocked(client: AsyncClient) -> None:
    res = await client.post("/api/v1/auth/logout", headers={"Origin": "https://evil.example"})
    assert res.status_code == 403
    ok = await client.post("/api/v1/auth/logout", headers={"Origin": "http://localhost:3000"})
    assert ok.status_code == 204


async def test_update_me(client: AsyncClient) -> None:
    await register(client)
    res = await client.patch("/api/v1/me", json={"full_name": "Ada  Obi-Nwosu", "phone": None})
    assert res.status_code == 200
    assert res.json()["full_name"] == "Ada  Obi-Nwosu"
    assert res.json()["phone"] is None
