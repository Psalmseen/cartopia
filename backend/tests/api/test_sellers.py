from httpx import AsyncClient

from app.core.security import ACCESS_COOKIE, decode_access_token
from tests.conftest import register

JPEG = b"\xff\xd8\xff\xe0" + b"0" * 100
PDF = b"%PDF-1.7\n" + b"0" * 100

PROFILE = {
    "store_name": "Mama Nkechi Fabrics",
    "phone": "08031234567",
    "business_type": "individual",
    "state": "Lagos",
    "city": "Ikeja",
    "address": "12 Allen Avenue",
}


async def start_seller(client: AsyncClient, **overrides) -> dict:
    res = await client.post("/api/v1/sellers/me", json={**PROFILE, **overrides})
    assert res.status_code == 201, res.text
    return res.json()


async def upload(client: AsyncClient, doc_type: str, data: bytes = JPEG, name: str = "id.jpg"):
    return await client.post(
        "/api/v1/sellers/me/documents",
        data={"doc_type": doc_type},
        files={"file": (name, data, "application/octet-stream")},
    )


async def test_become_seller_adds_role_and_reissues_token(client: AsyncClient) -> None:
    await register(client)
    assert (await client.get("/api/v1/sellers/me")).json() is None  # not started yet
    profile = await start_seller(client)
    assert profile["slug"] == "mama-nkechi-fabrics"
    assert profile["verification_status"] == "draft"
    assert profile["required_documents"] == ["government_id", "selfie"]

    claims = decode_access_token(client.cookies.get(ACCESS_COOKIE))
    assert claims and "seller" in claims["roles"]
    me = (await client.get("/api/v1/me")).json()
    assert me["roles"] == ["buyer", "seller"]
    assert me["seller"]["store_name"] == "Mama Nkechi Fabrics"


async def test_slug_is_made_unique_and_reserved_words_blocked(
    client: AsyncClient, make_client
) -> None:
    await register(client)
    await start_seller(client)
    other = await make_client()
    await register(other, email="b@example.com")
    profile = await start_seller(other)
    assert profile["slug"] == "mama-nkechi-fabrics-2"

    taken = await other.get("/api/v1/sellers/slug-availability", params={"slug": "admin"})
    assert taken.json()["available"] is False


async def test_registered_business_needs_cac(client: AsyncClient) -> None:
    await register(client)
    res = await client.post(
        "/api/v1/sellers/me", json={**PROFILE, "business_type": "registered_business"}
    )
    assert res.status_code == 422
    profile = await start_seller(client, business_type="registered_business", cac_number="RC123456")
    assert "cac_certificate" in profile["required_documents"]


async def test_upload_rejects_bad_files(client: AsyncClient) -> None:
    await register(client)
    await start_seller(client)
    res = await upload(client, "government_id", b"MZ\x90\x00 not an image", "virus.exe")
    assert res.status_code == 422
    assert "Unsupported file type" in res.json()["detail"]


async def test_full_kyc_flow_with_admin_approval(
    client: AsyncClient, admin_client: AsyncClient
) -> None:
    await register(client)
    profile = await start_seller(client)

    # Can't submit before uploading the required documents.
    res = await client.post("/api/v1/sellers/me/submit")
    assert res.status_code == 409
    assert "government id" in res.json()["detail"]

    assert (await upload(client, "government_id", PDF, "nin.pdf")).status_code == 200
    # Re-uploading the same type replaces it rather than adding a second one.
    res = await upload(client, "selfie")
    res = await upload(client, "selfie")
    docs = res.json()["documents"]
    assert sorted(d["doc_type"] for d in docs) == ["government_id", "selfie"]
    assert {d["content_type"] for d in docs} == {"application/pdf", "image/jpeg"}

    res = await client.post("/api/v1/sellers/me/submit")
    assert res.status_code == 200
    assert res.json()["verification_status"] == "pending"
    # Locked while under review.
    assert (await client.patch("/api/v1/sellers/me", json=PROFILE)).status_code == 409

    # Non-admins can't use the admin API.
    assert (await client.get("/api/v1/admin/sellers")).status_code == 403

    queue = (await admin_client.get("/api/v1/admin/sellers")).json()
    assert [s["store_name"] for s in queue] == ["Mama Nkechi Fabrics"]
    detail = (await admin_client.get(f"/api/v1/admin/sellers/{profile['id']}")).json()
    doc_id = detail["documents"][0]["id"]
    file_res = await admin_client.get(
        f"/api/v1/admin/sellers/{profile['id']}/documents/{doc_id}/file"
    )
    assert file_res.status_code == 200
    assert file_res.headers["cache-control"] == "private, no-store"

    res = await admin_client.post(f"/api/v1/admin/sellers/{profile['id']}/verify")
    assert res.json()["verification_status"] == "verified"
    me = (await client.get("/api/v1/me")).json()
    assert me["seller"]["verification_status"] == "verified"


async def test_rejection_allows_fix_and_resubmit(
    client: AsyncClient, admin_client: AsyncClient
) -> None:
    await register(client)
    profile = await start_seller(client)
    await upload(client, "government_id")
    await upload(client, "selfie")
    await client.post("/api/v1/sellers/me/submit")

    short = await admin_client.post(
        f"/api/v1/admin/sellers/{profile['id']}/reject", json={"reason": "blurry"}
    )
    assert short.status_code == 422  # reason must be descriptive
    res = await admin_client.post(
        f"/api/v1/admin/sellers/{profile['id']}/reject",
        json={"reason": "Your ID photo is blurry. Please upload a clearer one."},
    )
    assert res.json()["verification_status"] == "rejected"

    mine = (await client.get("/api/v1/sellers/me")).json()
    assert mine["rejection_reason"].startswith("Your ID photo is blurry")
    assert (await upload(client, "government_id")).status_code == 200
    res = await client.post("/api/v1/sellers/me/submit")
    assert res.json()["verification_status"] == "pending"
    assert res.json()["rejection_reason"] is None


async def test_sellers_cannot_read_each_others_documents(client: AsyncClient, make_client) -> None:
    await register(client)
    await start_seller(client)
    doc_id = (await upload(client, "selfie")).json()["documents"][0]["id"]

    other = await make_client()
    await register(other, email="b@example.com")
    await start_seller(other, store_name="Other Store")
    res = await other.get(f"/api/v1/sellers/me/documents/{doc_id}/file")
    assert res.status_code == 404
