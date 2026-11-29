from uuid import uuid4

import pytest
from httpx import AsyncClient

from tests.api.test_catalogue import create, leaf_category_id, make_seller, png
from tests.conftest import ClientFactory, register


async def publish(client: AsyncClient, **overrides) -> dict:
    p = await create(client, **overrides)
    await client.post(f"/api/v1/seller/products/{p['id']}/images", files={"file": ("p.png", png())})
    res = await client.post(f"/api/v1/seller/products/{p['id']}/publish")
    assert res.status_code == 200, res.text
    return res.json()


@pytest.fixture
async def catalogue(client: AsyncClient, make_client: ClientFactory) -> dict:
    """Two verified stores with a spread of products, plus an unverified store's draft."""
    await make_seller(client, email="lagos@example.com")
    dress = await publish(client)  # Ankara wrap dress, ₦15,000, in stock
    phone = await publish(
        client,
        title="iPhone 13 Pro UK used",
        category_id=await leaf_category_id("smartphones"),
        description="Clean UK used iPhone with 85 percent battery health.",
        condition="used",
        is_negotiable=True,
        options=[],
        variants=[{"price": 58_500_000, "stock_quantity": 2}],
    )
    lace = await publish(
        client,
        title="Swiss voile lace",
        category_id=await leaf_category_id("fabrics-ankara"),
        description="Original Swiss voile lace sourced to order from our vendor.",
        fulfilment_type="on_request",
        lead_time_days=5,
        options=[],
        variants=[{"price": 6_500_000}],
    )
    other = await make_client()
    await make_seller(other, email="pending@example.com", verified=False)
    await create(other, title="Hidden Ankara gown")  # unverified store's draft: never listed
    return {"dress": dress, "phone": phone, "lace": lace}


async def titles(client: AsyncClient, **params) -> list[str]:
    res = await client.get("/api/v1/products", params=params)
    assert res.status_code == 200, res.text
    return [i["title"] for i in res.json()["items"]]


async def test_only_live_products_from_verified_stores(client: AsyncClient, catalogue) -> None:
    listed = await titles(client)
    assert sorted(listed) == ["Ankara wrap dress", "Swiss voile lace", "iPhone 13 Pro UK used"]


async def test_search_matches_words_and_typos(client: AsyncClient, catalogue) -> None:
    assert await titles(client, q="ankara") == ["Ankara wrap dress"]
    assert await titles(client, q="iphne") == ["iPhone 13 Pro UK used"]  # typo
    assert await titles(client, q="battery") == ["iPhone 13 Pro UK used"]  # description
    assert await titles(client, q="laptop") == []


async def test_department_includes_its_categories(client: AsyncClient, catalogue) -> None:
    assert sorted(await titles(client, category="fashion")) == [
        "Ankara wrap dress",
        "Swiss voile lace",
    ]
    assert await titles(client, category="fabrics-ankara") == ["Swiss voile lace"]
    assert (await client.get("/api/v1/products", params={"category": "nope"})).status_code == 404


async def test_filters_and_sorting(client: AsyncClient, catalogue) -> None:
    assert await titles(client, sort="price_asc") == [
        "Ankara wrap dress", "Swiss voile lace", "iPhone 13 Pro UK used"
    ]  # fmt: skip
    assert await titles(client, max_price=7_000_000, sort="price_desc") == [
        "Swiss voile lace", "Ankara wrap dress"
    ]  # fmt: skip
    assert await titles(client, fulfilment="on_request") == ["Swiss voile lace"]
    assert await titles(client, negotiable=True) == ["iPhone 13 Pro UK used"]
    assert await titles(client, condition=["used"]) == ["iPhone 13 Pro UK used"]
    assert await titles(client, state=["Lagos"], q="lace") == ["Swiss voile lace"]


async def test_facets_ignore_their_own_filter(client: AsyncClient, catalogue) -> None:
    res = (await client.get("/api/v1/products", params={"fulfilment": "on_request"})).json()
    assert res["total"] == 1
    # Fulfilment facet still offers "In stock" so the buyer can switch.
    fulfilment = {f["value"]: f["count"] for f in res["facets"]["fulfilment"]}
    assert fulfilment == {"in_stock": 2, "on_request": 1}
    assert {f["label"] for f in res["facets"]["categories"]} == {"Fabrics & Ankara"}
    assert res["facets"]["price_min"] == res["facets"]["price_max"] == 6_500_000


async def test_card_fields(client: AsyncClient, catalogue) -> None:
    card = (await client.get("/api/v1/products", params={"q": "lace"})).json()["items"][0]
    assert card["fulfilment_type"] == "on_request" and card["lead_time_days"] == 5
    assert card["in_stock"] is True  # pre-order items are always orderable
    assert card["store_state"] == "Lagos" and card["thumb_url"].endswith("_thumb.webp")


async def test_listing_fields_follow_variant_changes(client: AsyncClient, catalogue) -> None:
    dress = catalogue["dress"]
    for v in dress["variants"]:
        await client.patch(f"/api/v1/seller/variants/{v['id']}/stock", json={"stock_quantity": 0})
    assert await titles(client, in_stock=True, q="dress") == []
    await client.patch(
        f"/api/v1/seller/variants/{dress['variants'][1]['id']}/price", json={"price": 900_000}
    )
    card = (await client.get("/api/v1/products", params={"q": "dress"})).json()["items"][0]
    assert (card["price_min"], card["price_max"], card["in_stock"]) == (900_000, 1_500_000, False)


async def test_recommended_sort_uses_browsing_history(
    client: AsyncClient, catalogue, make_client: ClientFactory
) -> None:
    visitor = await make_client()
    sid = str(uuid4())
    headers = {"X-Session-Id": sid}
    cold = (await visitor.get("/api/v1/products", headers=headers)).json()
    assert cold["sort"] == "recommended" and cold["personalized"] is False

    phone = catalogue["phone"]
    await visitor.post(
        "/api/v1/events",
        json={
            "session_id": sid,
            "events": [{"type": "view_product", "product_id": phone["id"]}] * 3,
        },
    )
    warm = (await visitor.get("/api/v1/products", headers=headers)).json()
    assert warm["personalized"] is True
    assert warm["items"][0]["title"] == "iPhone 13 Pro UK used"


async def test_views_are_counted_once_per_visitor(
    client: AsyncClient, catalogue, make_client: ClientFactory
) -> None:
    lace = catalogue["lace"]
    view = {"type": "view_product", "product_id": lace["id"]}
    for sid in [uuid4(), uuid4()]:
        for _ in range(3):
            await client.post("/api/v1/events", json={"session_id": str(sid), "events": [view]})
    popular = (await client.get("/api/v1/products", params={"sort": "popular"})).json()["items"]
    assert popular[0]["title"] == "Swiss voile lace"
    from sqlalchemy import select

    from app.db.session import SessionLocal
    from app.models import Product

    async with SessionLocal() as s:
        assert await s.scalar(select(Product.view_count).where(Product.id == lace["id"])) == 2


async def test_anonymous_history_follows_the_user_after_sign_in(
    client: AsyncClient, catalogue, make_client: ClientFactory
) -> None:
    buyer = await make_client()
    sid = str(uuid4())
    await buyer.post(
        "/api/v1/events",
        json={
            "session_id": sid,
            "events": [{"type": "view_product", "product_id": catalogue["dress"]["id"]}],
        },
    )
    await register(buyer, email="buyer@example.com")
    # Next batch while signed in merges the anonymous history into the account.
    await buyer.post(
        "/api/v1/events",
        json={
            "session_id": sid,
            "events": [{"type": "view_product", "product_id": catalogue["lace"]["id"]}],
        },
    )
    recent = (await buyer.get("/api/v1/recently-viewed")).json()  # no session id: by account only
    assert [c["title"] for c in recent] == ["Swiss voile lace", "Ankara wrap dress"]


async def test_events_validation_and_unknown_products(client: AsyncClient, catalogue) -> None:
    sid = str(uuid4())
    bad = await client.post(
        "/api/v1/events", json={"session_id": sid, "events": [{"type": "hack"}]}
    )
    assert bad.status_code == 422
    ok = await client.post(
        "/api/v1/events",
        json={"session_id": sid, "events": [
            {"type": "view_product", "product_id": str(uuid4())},
            {"type": "search", "query": "ankara", "properties": {"results": 1}},
        ]},
    )  # fmt: skip
    assert ok.status_code == 204
    assert (await client.get("/api/v1/recently-viewed", params={"session_id": sid})).json() == []


async def test_suggestions(client: AsyncClient, catalogue) -> None:
    res = (await client.get("/api/v1/search/suggest", params={"q": "ankra"})).json()
    kinds = [(s["kind"], s["label"]) for s in res]
    assert ("product", "Ankara wrap dress") in kinds
    stores = (await client.get("/api/v1/search/suggest", params={"q": "store lag"})).json()
    assert ("store", "Store lagos") in [(s["kind"], s["label"]) for s in stores]
    assert (await client.get("/api/v1/search/suggest", params={"q": "a"})).json() == []


async def test_category_detail(client: AsyncClient) -> None:
    dept = (await client.get("/api/v1/categories/fashion")).json()
    assert dept["parent"] is None and "Shoes" in [c["name"] for c in dept["children"]]
    leaf = (await client.get("/api/v1/categories/shoes")).json()
    assert leaf["parent"]["slug"] == "fashion"
    assert "Bags" in [c["name"] for c in leaf["children"]]  # siblings for navigation
