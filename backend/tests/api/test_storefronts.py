import io

import pytest
from httpx import AsyncClient
from PIL import Image

from app.core.storage import public_storage
from tests.api.test_catalogue import make_seller, png
from tests.api.test_marketplace import publish
from tests.conftest import ClientFactory, register

STORE = "store-s"
ORIGIN = "http://store-s.localhost:3000"


@pytest.fixture
async def seller(client: AsyncClient) -> AsyncClient:
    await make_seller(client)  # verified, slug "store-s"
    return client


def config(**brand) -> dict:
    return {"brand": {"primary": "#7C1D6F", "font": "playfair", "corners": "pill", **brand}}


async def upload(client: AsyncClient, kind: str, data: bytes) -> dict:
    res = await client.post(
        "/api/v1/seller/storefront/assets", data={"kind": kind}, files={"file": ("a.png", data)}
    )
    assert res.status_code == 200, res.text
    return res.json()


def media_path(url: str):
    return public_storage.path_for(url.split("/media/", 1)[1])


async def test_verified_store_is_live_with_defaults(
    seller: AsyncClient, make_client: ClientFactory
) -> None:
    visitor = await make_client()
    res = await visitor.get(f"/api/v1/storefronts/{STORE}")
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["store_name"] == "Store s"
    assert body["config"]["brand"]["primary"] == "#0d6e4f"
    assert body["product_count"] == 0 and body["updated_at"] is None
    # Private seller details are never part of the storefront.
    assert "phone" not in str(body) and "address" not in str(body)


async def test_unverified_and_unknown_stores_are_hidden(
    client: AsyncClient, make_client: ClientFactory
) -> None:
    await make_seller(client, verified=False)
    visitor = await make_client()
    assert (await visitor.get(f"/api/v1/storefronts/{STORE}")).status_code == 404
    assert (await visitor.get(f"/api/v1/storefronts/{STORE}/icon/192.png")).status_code == 404
    assert (await visitor.get("/api/v1/storefronts/nobody")).status_code == 404
    # The owner can still prepare the brand kit.
    mine = (await client.get("/api/v1/seller/storefront")).json()
    assert mine["verified"] is False


async def test_draft_is_private_until_published(
    seller: AsyncClient, make_client: ClientFactory
) -> None:
    res = await seller.put(
        "/api/v1/seller/storefront/draft",
        json={**config(), "content": {"tagline": "  Owambe   ready  "}},
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["draft"]["brand"]["primary"] == "#7c1d6f"
    assert body["draft"]["content"]["tagline"] == "Owambe ready"
    assert body["published"] is None and body["has_unpublished_changes"] is True

    visitor = await make_client()
    live = (await visitor.get(f"/api/v1/storefronts/{STORE}")).json()
    assert live["config"]["brand"]["primary"] == "#0d6e4f"

    res = await seller.post("/api/v1/seller/storefront/publish")
    assert res.json()["has_unpublished_changes"] is False
    live = (await visitor.get(f"/api/v1/storefronts/{STORE}")).json()
    assert live["config"]["brand"]["font"] == "playfair"
    assert live["updated_at"] is not None


@pytest.mark.parametrize(
    "body",
    [
        {"brand": {"primary": "red"}},
        {"brand": {"primary": "#fff"}},
        {"brand": {"primary": "#000000;}body{display:none"}},
        {"brand": {"font": "comic-sans"}},
        {"brand": {"mode": "neon"}},
        {"social": {"instagram": "javascript:alert(1)"}},
        {"social": {"facebook": "https://evil.example/x"}},
        {"social": {"whatsapp": "12345"}},
        {"content": {"tagline": "x" * 121}},
    ],
)
async def test_config_rejects_unsafe_or_invalid_values(seller: AsyncClient, body: dict) -> None:
    res = await seller.put("/api/v1/seller/storefront/draft", json=body)
    assert res.status_code == 422, body


async def test_social_handles_are_normalised(seller: AsyncClient) -> None:
    res = await seller.put(
        "/api/v1/seller/storefront/draft",
        json={"social": {"instagram": " @mama.nkechi ", "whatsapp": "0803 123 4567", "tiktok": ""}},
    )
    social = res.json()["draft"]["social"]
    assert social == {
        "instagram": "mama.nkechi",
        "whatsapp": "+2348031234567",
        "tiktok": None,
        "facebook": None,
    }


async def test_assets_survive_draft_saves_and_old_files_are_cleaned(seller: AsyncClient) -> None:
    first = (await upload(seller, "logo", png(size=(300, 300))))["draft"]["logo_url"]
    assert first.endswith(".png") and media_path(first).exists()
    # Saving the form can't drop or forge asset keys.
    res = await seller.put(
        "/api/v1/seller/storefront/draft", json={**config(), "logo_key": "../../etc/passwd"}
    )
    assert res.json()["draft"]["logo_url"] == first
    await seller.post("/api/v1/seller/storefront/publish")

    # Replacing the draft logo keeps the published file until the next publish.
    second = (await upload(seller, "logo", png(size=(400, 400))))["draft"]["logo_url"]
    assert media_path(first).exists() and media_path(second).exists()
    await seller.post("/api/v1/seller/storefront/publish")
    assert not media_path(first).exists() and media_path(second).exists()

    removed = await seller.delete("/api/v1/seller/storefront/assets/logo")
    assert removed.json()["draft"]["logo_url"] is None
    assert media_path(second).exists()  # still live


async def test_asset_validation(seller: AsyncClient) -> None:
    for kind, data in [("logo", png(size=(64, 64))), ("banner", png(size=(500, 500)))]:
        res = await seller.post(
            "/api/v1/seller/storefront/assets",
            data={"kind": kind},
            files={"file": ("a.png", data)},
        )
        assert res.status_code == 422
    banner = (await upload(seller, "banner", png(size=(1600, 500))))["draft"]["banner_url"]
    assert banner.endswith(".webp")


@pytest.mark.parametrize("size", [180, 192, 512])
async def test_icons_with_and_without_logo(
    seller: AsyncClient, make_client: ClientFactory, size: int
) -> None:
    visitor = await make_client()
    await seller.put("/api/v1/seller/storefront/draft", json=config(primary="#102030"))
    await seller.post("/api/v1/seller/storefront/publish")

    async def icon() -> Image.Image:
        res = await visitor.get(f"/api/v1/storefronts/{STORE}/icon/{size}.png")
        assert res.status_code == 200 and res.headers["content-type"] == "image/png"
        return Image.open(io.BytesIO(res.content)).convert("RGB")

    letter = await icon()
    assert letter.size == (size, size) and letter.getpixel((2, 2)) == (16, 32, 48)

    await upload(seller, "logo", png(size=(300, 300), color=(200, 30, 60)))
    await seller.post("/api/v1/seller/storefront/publish")
    with_logo = await icon()
    assert with_logo.getpixel((2, 2)) == (255, 255, 255)
    assert with_logo.getpixel((size // 2, size // 2)) == (200, 30, 60)
    bad = await visitor.get(f"/api/v1/storefronts/{STORE}/icon/999.png")
    assert bad.status_code == 404


async def test_categories_and_scoped_suggestions(
    seller: AsyncClient, make_client: ClientFactory
) -> None:
    await publish(seller)
    other = await make_client()
    await make_seller(other, email="o@example.com")
    await publish(other, title="Ankara tote bag")

    store = (await seller.get(f"/api/v1/storefronts/{STORE}")).json()
    assert store["product_count"] == 1
    assert [c["slug"] for c in store["categories"]] == ["womens-clothing"]

    res = await seller.get("/api/v1/search/suggest", params={"q": "ankara", "store": STORE})
    assert [(s["kind"], s["label"]) for s in res.json()] == [("product", "Ankara wrap dress")]


async def test_storefront_origin_is_trusted_only_for_events(seller: AsyncClient) -> None:
    event = {
        "session_id": "11111111-1111-4111-8111-111111111111",
        "events": [{"type": "view_store"}],
    }
    ok = await seller.post("/api/v1/events", json=event, headers={"Origin": ORIGIN})
    assert ok.status_code == 204
    for origin in [
        "http://store-s.localhost:3000.evil.example",
        "http://a.b.localhost:3000",
        "http://evil.example",
    ]:
        res = await seller.post("/api/v1/events", json=event, headers={"Origin": origin})
        assert res.status_code == 403, origin
    # A store subdomain can't perform account or seller actions.
    for path in [
        "/api/v1/auth/mfa/setup",
        "/api/v1/auth/mfa/disable",
        "/api/v1/seller/storefront/publish",
        "/api/v1/seller/payout-account/resolve",
        "/api/v1/admin/pilot",
        "/api/v1/cartoon",  # a prefix match must not reach a neighbour of /cart
    ]:
        res = await seller.post(path, headers={"Origin": ORIGIN})
        assert res.status_code == 403, path


async def test_storefront_origin_may_sign_in_and_shop(client: AsyncClient) -> None:
    store = {"Origin": ORIGIN}
    body = {"email": "buyer@example.com", "password": "Market2026", "full_name": "Bisi A"}
    made = await client.post("/api/v1/auth/register", json=body, headers=store)
    assert made.status_code == 201, made.text
    me = await client.get("/api/v1/auth/session", headers=store)
    assert me.json()["user"]["email"] == "buyer@example.com"
    # The cart and asking a seller are the shopper's own actions, so the origin passes (the
    # request may still be refused for its content).
    for path in [
        "/api/v1/cart/preview",
        "/api/v1/availability-requests",
        "/api/v1/offers",
        "/api/v1/conversations",
        "/api/v1/checkout",
        "/api/v1/me/addresses",
        "/api/v1/me/notifications/read",
    ]:
        res = await client.post(path, json={}, headers=store)
        assert res.status_code != 403, path
    assert (await client.post("/api/v1/auth/logout", headers=store)).status_code == 204
    # Someone else's site still can't.
    evil = {"Origin": "http://evil.example"}
    for path in ["/api/v1/auth/login", "/api/v1/auth/register", "/api/v1/cart/items"]:
        assert (await client.post(path, json={}, headers=evil)).status_code == 403, path


async def test_buyers_have_no_storefront_editor(client: AsyncClient) -> None:
    await register(client)
    assert (await client.get("/api/v1/seller/storefront")).status_code == 403
