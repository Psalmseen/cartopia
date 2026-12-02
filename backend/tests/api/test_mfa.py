import time

import pytest
from httpx import AsyncClient

from app.core.config import settings
from app.services import mfa
from tests.conftest import PASSWORD, ClientFactory

LOGIN = {"email": "admin@cartopia.ng", "password": PASSWORD}


async def enrol(client: AsyncClient) -> tuple[str, list[str]]:
    res = await client.post("/api/v1/auth/mfa/setup")
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["uri"].startswith("otpauth://totp/") and "<svg" in body["qr_svg"]
    secret = body["secret"]
    code = mfa.code_at(secret, int(time.time() // 30))
    res = await client.post("/api/v1/auth/mfa/enable", json={"code": code})
    assert res.status_code == 200, res.text
    return secret, res.json()["recovery_codes"]


async def test_code_matches_the_rfc_6238_example() -> None:
    # RFC 6238 appendix B, SHA-1, T=59s: 94287082 (we keep six digits).
    import base64

    secret = base64.b32encode(b"12345678901234567890").decode()
    assert mfa.code_at(secret, 59 // 30) == "287082"


async def test_enrolling_then_signing_in_needs_a_code(
    admin_client: AsyncClient, make_client: ClientFactory
) -> None:
    secret, recovery = await enrol(admin_client)
    assert len(recovery) == 8
    assert (await admin_client.get("/api/v1/admin/pilot")).status_code == 200
    status = (await admin_client.get("/api/v1/auth/mfa")).json()
    assert status == {"enabled": True, "required": True, "verified": True}

    other = await make_client()
    res = await other.post("/api/v1/auth/login", json=LOGIN)
    assert res.status_code == 428
    res = await other.post("/api/v1/auth/login", json={**LOGIN, "code": "000000"})
    assert res.status_code == 401
    code = mfa.code_at(secret, int(time.time() // 30) + 1)  # next step, so not the one just used
    res = await other.post("/api/v1/auth/login", json={**LOGIN, "code": code})
    assert res.status_code == 200, res.text
    assert (await other.get("/api/v1/admin/pilot")).status_code == 200
    # A code works once.
    third = await make_client()
    assert (await third.post("/api/v1/auth/login", json={**LOGIN, "code": code})).status_code == 401


async def test_recovery_code_works_once(
    admin_client: AsyncClient, make_client: ClientFactory
) -> None:
    _, recovery = await enrol(admin_client)
    other = await make_client()
    res = await other.post("/api/v1/auth/login", json={**LOGIN, "code": recovery[0]})
    assert res.status_code == 200, res.text
    again = await make_client()
    assert (
        await again.post("/api/v1/auth/login", json={**LOGIN, "code": recovery[0]})
    ).status_code == 401


async def test_old_sessions_lose_admin_access_once_enrolled(
    admin_client: AsyncClient, make_client: ClientFactory
) -> None:
    stale = await make_client()
    await stale.post("/api/v1/auth/login", json=LOGIN)
    assert (await stale.get("/api/v1/admin/pilot")).status_code == 200
    await enrol(admin_client)
    res = await stale.get("/api/v1/admin/pilot")
    assert res.status_code == 403 and res.json()["detail"] == mfa.REQUIRED_MESSAGE


async def test_session_stays_verified_after_refresh(admin_client: AsyncClient) -> None:
    await enrol(admin_client)
    assert (await admin_client.post("/api/v1/auth/refresh")).status_code == 200
    assert (await admin_client.get("/api/v1/admin/pilot")).status_code == 200
    assert (await admin_client.get("/api/v1/auth/mfa")).json()["verified"] is True


async def test_required_in_production_before_enrolling(
    admin_client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "admin_2fa_required", True)
    res = await admin_client.get("/api/v1/admin/pilot")
    assert res.status_code == 403 and res.json()["detail"] == mfa.REQUIRED_MESSAGE
    # Setting it up is still possible, and gets them in.
    await enrol(admin_client)
    assert (await admin_client.get("/api/v1/admin/pilot")).status_code == 200
    res = await admin_client.post(
        "/api/v1/auth/mfa/disable", json={"password": PASSWORD, "code": "123456"}
    )
    assert res.status_code == 409


async def test_only_admins_can_use_it(client: AsyncClient) -> None:
    from tests.conftest import register

    await register(client)
    assert (await client.get("/api/v1/auth/mfa")).status_code == 403
    assert (await client.post("/api/v1/auth/mfa/setup")).status_code == 403


async def test_disabling_needs_password_and_code(admin_client: AsyncClient) -> None:
    secret, _ = await enrol(admin_client)
    bad = await admin_client.post(
        "/api/v1/auth/mfa/disable", json={"password": "wrong-password1", "code": "000000"}
    )
    assert bad.status_code == 401
    code = mfa.code_at(secret, int(time.time() // 30) + 1)
    ok = await admin_client.post(
        "/api/v1/auth/mfa/disable", json={"password": PASSWORD, "code": code}
    )
    assert ok.status_code == 204, ok.text
    assert (await admin_client.get("/api/v1/auth/mfa")).json()["enabled"] is False
