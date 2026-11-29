import io

import pytest
from httpx import AsyncClient
from PIL import Image
from sqlalchemy import select, update

from app.db.session import SessionLocal
from app.models import Category, SellerProfile, VerificationStatus
from tests.api.test_sellers import start_seller
from tests.conftest import ClientFactory, register


def png(size=(800, 600), color=(200, 30, 60)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, "PNG")
    return buf.getvalue()


async def leaf_category_id(slug="womens-clothing") -> str:
    async with SessionLocal() as s:
        return str(await s.scalar(select(Category.id).where(Category.slug == slug)))


async def make_seller(client: AsyncClient, email="s@example.com", verified=True) -> None:
    await register(client, email=email)
    await start_seller(client, store_name=f"Store {email.split('@')[0]}")
    if verified:
        async with SessionLocal() as s:
            await s.execute(
                update(SellerProfile).values(verification_status=VerificationStatus.VERIFIED)
            )
            await s.commit()


async def product_body(**overrides) -> dict:
    body = {
        "title": "Ankara wrap dress",
        "category_id": await leaf_category_id(),
        "description": "Hand-sewn Ankara wrap dress in 100% cotton wax print.",
        "brand": "Nkechi Couture",
        "options": [{"name": "Size", "values": ["S", "M", "L"]}],
        "variants": [
            {"option_values": {"Size": s}, "price": 1_500_000, "stock_quantity": 3} for s in "SML"
        ],
    }
    return {**body, **overrides}


async def create(client: AsyncClient, **overrides) -> dict:
    res = await client.post("/api/v1/seller/products", json=await product_body(**overrides))
    assert res.status_code == 201, res.text
    return res.json()


@pytest.fixture
async def seller(client: AsyncClient) -> AsyncClient:
    await make_seller(client)
    return client


async def test_category_tree_is_seeded(client: AsyncClient) -> None:
    tree = (await client.get("/api/v1/categories")).json()
    assert len(tree) == 10
    fashion = next(d for d in tree if d["slug"] == "fashion")
    assert {"Fabrics & Ankara", "Women's Clothing"} <= {c["name"] for c in fashion["children"]}


async def test_create_product_with_variants(seller: AsyncClient) -> None:
    p = await create(seller)
    assert p["status"] == "draft"
    assert p["slug"].startswith("ankara-wrap-dress-")
    assert [v["label"] for v in p["variants"]] == ["S", "M", "L"]
    assert p["publish_blockers"] == ["Add at least one photo"]


async def test_must_pick_leaf_category(seller: AsyncClient) -> None:
    res = await seller.post(
        "/api/v1/seller/products",
        json=await product_body(category_id=await leaf_category_id("fashion")),
    )
    assert res.status_code == 422
    assert "specific category" in res.json()["detail"]


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"options": [], "variants": [{"price": 100}, {"price": 200}]}, "exactly one variant"),
        ({"variants": [{"option_values": {"Size": "XXL"}, "price": 100}]}, "isn't a value"),
        (
            {"variants": [{"option_values": {"Size": "S"}, "price": 100}] * 2},
            "Duplicate variant",
        ),
        ({"fulfilment_type": "on_request"}, "lead time"),
        (
            {"options": [], "variants": [{"price": 500, "compare_at_price": 400}]},
            "'was' price",
        ),
    ],
)
async def test_product_validation(seller: AsyncClient, overrides: dict, message: str) -> None:
    res = await seller.post("/api/v1/seller/products", json=await product_body(**overrides))
    assert res.status_code == 422
    assert message in str(res.json()["detail"])


async def test_pre_order_product_ignores_stock(seller: AsyncClient) -> None:
    p = await create(seller, fulfilment_type="on_request", lead_time_days=7)
    assert p["lead_time_days"] == 7
    assert all(v["stock_quantity"] is None for v in p["variants"])
    vid = p["variants"][0]["id"]
    res = await seller.patch(f"/api/v1/seller/variants/{vid}/stock", json={"stock_quantity": 5})
    assert res.status_code == 409


async def test_min_offer_only_kept_for_negotiable(seller: AsyncClient) -> None:
    variants = [{"price": 1_000_000, "min_offer_price": 800_000, "stock_quantity": 1}]
    p = await create(seller, options=[], variants=variants)
    assert p["variants"][0]["min_offer_price"] is None
    p = await create(seller, options=[], variants=variants, is_negotiable=True)
    assert p["variants"][0]["min_offer_price"] == 800_000


async def test_images_upload_reorder_delete(seller: AsyncClient) -> None:
    p = await create(seller)
    pid = p["id"]
    for color in [(255, 0, 0), (0, 255, 0)]:
        res = await seller.post(
            f"/api/v1/seller/products/{pid}/images", files={"file": ("p.png", png(color=color))}
        )
        assert res.status_code == 200, res.text
    images = res.json()["images"]
    assert [i["position"] for i in images] == [0, 1]
    assert images[0]["url"].endswith(".webp") and "_thumb" in images[0]["thumb_url"]

    media = await seller.get(images[0]["url"].replace("http://localhost:8000", ""))
    assert media.status_code == 200 and media.headers["content-type"] == "image/webp"

    reordered = await seller.put(
        f"/api/v1/seller/products/{pid}/images/order",
        json={"image_ids": [images[1]["id"], images[0]["id"]]},
    )
    assert [i["id"] for i in reordered.json()["images"]] == [images[1]["id"], images[0]["id"]]

    tiny = await seller.post(
        f"/api/v1/seller/products/{pid}/images", files={"file": ("t.png", png(size=(50, 50)))}
    )
    assert tiny.status_code == 422
    pdf = await seller.post(
        f"/api/v1/seller/products/{pid}/images", files={"file": ("x.pdf", b"%PDF-1.4 hello")}
    )
    assert pdf.status_code == 422

    res = await seller.delete(f"/api/v1/seller/products/{pid}/images/{images[0]['id']}")
    assert len(res.json()["images"]) == 1


async def test_publish_requires_verified_seller_and_photo(
    client: AsyncClient, make_client: ClientFactory
) -> None:
    await make_seller(client, verified=False)
    p = await create(client)
    await client.post(f"/api/v1/seller/products/{p['id']}/images", files={"file": ("p.png", png())})
    res = await client.post(f"/api/v1/seller/products/{p['id']}/publish")
    assert res.status_code == 409
    assert "verified" in res.json()["detail"]
    # Drafts aren't publicly visible.
    assert (await client.get(f"/api/v1/products/{p['slug']}")).status_code == 404


async def test_publish_and_public_view_hides_private_fields(
    seller: AsyncClient, make_client: ClientFactory
) -> None:
    p = await create(seller, is_negotiable=True, variants=[
        {"option_values": {"Size": s}, "price": 1_500_000, "min_offer_price": 1_200_000,
         "stock_quantity": n, "sku": f"AWD-{s}"}
        for s, n in zip("SML", [0, 2, 5], strict=True)
    ])  # fmt: skip
    pid = p["id"]
    assert (await seller.post(f"/api/v1/seller/products/{pid}/publish")).status_code == 409
    await seller.post(f"/api/v1/seller/products/{pid}/images", files={"file": ("p.png", png())})
    res = await seller.post(f"/api/v1/seller/products/{pid}/publish")
    assert res.status_code == 200 and res.json()["status"] == "active"

    buyer = await make_client()
    pub = (await buyer.get(f"/api/v1/products/{p['slug']}")).json()
    assert pub["seller"]["store_name"] == "Store s"
    assert [v["in_stock"] for v in pub["variants"]] == [False, True, True]
    flat = str(pub)
    assert "min_offer_price" not in flat and "AWD-" not in flat and "stock_quantity" not in flat


async def test_price_change_records_history(seller: AsyncClient) -> None:
    p = await create(seller)
    vid = p["variants"][0]["id"]
    res = await seller.patch(
        f"/api/v1/seller/variants/{vid}/price",
        json={"price": 1_750_000, "compare_at_price": 2_000_000},
    )
    assert res.json()["price"] == 1_750_000
    assert res.json()["price_updated_at"] is not None
    # Price change through the full edit form is recorded too.
    body = await product_body()
    body["variants"] = [
        {**v, "id": pv["id"]} for v, pv in zip(body["variants"], p["variants"], strict=True)
    ]
    body["variants"][0]["price"] = 1_600_000
    await seller.put(f"/api/v1/seller/products/{p['id']}", json=body)

    history = (await seller.get(f"/api/v1/seller/variants/{vid}/price-history")).json()
    assert [(h["old_price"], h["new_price"]) for h in history] == [
        (1_750_000, 1_600_000),
        (1_500_000, 1_750_000),
    ]


async def test_bulk_price_percent_with_rounding(seller: AsyncClient) -> None:
    p = await create(seller, variants=[
        {"option_values": {"Size": "S"}, "price": 1_234_500, "stock_quantity": 1},
        {"option_values": {"Size": "M"}, "price": 999_900, "stock_quantity": 1},
        {"option_values": {"Size": "L"}, "price": 500_000, "stock_quantity": 1},
    ])  # fmt: skip
    ids = [v["id"] for v in p["variants"]]
    res = await seller.post(
        "/api/v1/seller/variants/bulk-price",
        json={"variant_ids": ids, "mode": "percent", "value": 10, "round_to_naira": 100},
    )
    assert res.status_code == 200
    # ₦12,345 +10% = ₦13,579.50 → ₦13,600; ₦9,999 → ₦10,998.90 → ₦11,000; ₦5,000 → ₦5,500
    assert [v["price"] for v in res.json()["variants"]] == [1_360_000, 1_100_000, 550_000]


async def test_sellers_cannot_touch_each_others_products(
    seller: AsyncClient, make_client: ClientFactory
) -> None:
    p = await create(seller)
    other = await make_client()
    await make_seller(other, email="o@example.com")
    vid = p["variants"][0]["id"]
    assert (await other.get(f"/api/v1/seller/products/{p['id']}")).status_code == 404
    assert (
        await other.patch(f"/api/v1/seller/variants/{vid}/price", json={"price": 100})
    ).status_code == 404
    bulk = await other.post(
        "/api/v1/seller/variants/bulk-price",
        json={"variant_ids": [vid], "mode": "set", "value": 100},
    )
    assert bulk.status_code == 404
    listing = (await other.get("/api/v1/seller/products")).json()
    assert listing["total"] == 0


async def test_buyers_cannot_use_seller_catalogue(client: AsyncClient) -> None:
    await register(client)
    assert (await client.get("/api/v1/seller/products")).status_code == 403


async def test_list_counts_and_search(seller: AsyncClient) -> None:
    await create(seller)
    await create(seller, title="Lace blouse", options=[], variants=[{"price": 900_000}])
    page = (await seller.get("/api/v1/seller/products", params={"q": "lace"})).json()
    assert [i["title"] for i in page["items"]] == ["Lace blouse"]
    assert page["counts"] == {"draft": 2, "active": 0, "archived": 0}
    item = page["items"][0]
    assert item["price_min"] == item["price_max"] == 900_000 and item["total_stock"] == 0
