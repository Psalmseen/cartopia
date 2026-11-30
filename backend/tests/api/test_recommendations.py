"""Recommendations from a shopper's activity (plan §5.2)."""

from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select, update

from app.db.session import SessionLocal
from app.models import (
    CollaborativePick,
    Product,
    ProductEmbedding,
    SellerProfile,
    UserEvent,
    VerificationStatus,
)
from app.services import jobs
from scripts.fake_paystack import FakeGateway
from tests.api.test_catalogue import leaf_category_id, make_seller, product_body
from tests.api.test_commerce import ADDRESS, API, Shop, gateway, pay, place, shop
from tests.api.test_deals import lace, ok
from tests.api.test_marketplace import publish
from tests.conftest import ClientFactory, register

__all__ = ["gateway", "lace", "shop"]  # fixtures borrowed from the checkout and deal tests

FASHION = {
    "dress": ("Ankara wrap dress", "womens-clothing"),
    "gown": ("Lace evening gown", "womens-clothing"),
    "blouse": ("Silk office blouse", "womens-clothing"),
    "kaftan": ("Senator kaftan set", "mens-clothing"),
    "bag": ("Leather tote bag", "bags"),
}
GADGETS = {
    "iphone": ("Apple iPhone 13", "smartphones"),
    "galaxy": ("Samsung Galaxy phone", "smartphones"),
    "pixel": ("Google Pixel phone", "smartphones"),
    "powerbank": ("Power bank charger", "phone-accessories"),
    "laptop": ("HP EliteBook laptop", "laptops"),
}


async def add_product(client: AsyncClient, title: str, category: str, **extra) -> dict:
    body = {
        "title": title,
        "category_id": await leaf_category_id(category),
        "description": f"{title} from a trusted Lagos store.",
        "brand": None,
        "options": [],
        "variants": [{"price": 2_000_000, "stock_quantity": 5}],
        **extra,
    }
    return await publish(client, **body)


@pytest.fixture
async def market(client: AsyncClient, make_client: ClientFactory) -> dict[str, dict]:
    """A fashion store and a gadget store, described and ready for suggestions."""
    await make_seller(client, email="ada@example.com")
    gadgets = await make_client()
    await make_seller(gadgets, email="emeka@example.com")
    products = {}
    for key, (title, category) in FASHION.items():
        products[key] = await add_product(client, title, category)
    for key, (title, category) in GADGETS.items():
        products[key] = await add_product(gadgets, title, category)
    assert await jobs.refresh_embeddings() == len(products)
    return products


class Shopper:
    def __init__(self, client: AsyncClient):
        self.client = client
        self.sid = str(uuid4())

    @property
    def headers(self) -> dict:
        return {"X-Session-Id": self.sid}

    async def did(self, *events: dict) -> None:
        res = await self.client.post(
            f"{API}/events", json={"session_id": self.sid, "events": list(events)}
        )
        assert res.status_code == 204, res.text

    async def viewed(self, market: dict, *keys: str) -> None:
        await self.did(*[{"type": "view_product", "product_id": market[k]["id"]} for k in keys])

    async def rails(self, context: str = "home", **params) -> dict[str, dict]:
        res = await self.client.get(
            f"{API}/recommendations",
            params={"context": context, **params},
            headers=self.headers,
        )
        assert res.status_code == 200, res.text
        return {r["key"]: r for r in res.json()["rails"]}

    async def recent(self) -> list[str]:
        res = await self.client.get(f"{API}/recently-viewed", params={"session_id": self.sid})
        return [c["title"] for c in res.json()]


async def shopper(make_client: ClientFactory, email: str | None = None) -> Shopper:
    client = await make_client()
    if email:
        await register(client, email=email)
    return Shopper(client)


def keys(market: dict, rail: dict) -> list[str]:
    by_id = {p["id"]: k for k, p in market.items()}
    return [by_id[i["id"]] for i in rail["items"]]


async def events_of(session_id: str | None = None) -> int:
    query = select(func.count()).select_from(UserEvent)
    if session_id:
        query = query.where(UserEvent.session_id == UUID(session_id))
    async with SessionLocal() as s:
        return await s.scalar(query)


# ---------- for you ----------


async def test_for_you_differs_between_shoppers(market, make_client: ClientFactory) -> None:
    ngozi = await shopper(make_client, "ngozi@example.com")
    tunde = await shopper(make_client, "tunde@example.com")
    await ngozi.viewed(market, "dress", "gown")
    await tunde.viewed(market, "iphone", "galaxy")

    hers = await ngozi.rails()
    his = await tunde.rails()
    for_her, for_him = keys(market, hers["for_you"]), keys(market, his["for_you"])
    assert set(for_her) <= set(FASHION) and set(for_him) <= set(GADGETS)
    assert not set(for_her) & set(for_him)
    assert for_her[0] == "blouse"  # the closest thing they haven't opened yet
    assert for_him[0] == "pixel"

    assert hers["because_viewed"]["title"].startswith("Because you viewed ")
    assert set(keys(market, hers["because_viewed"])) <= set(FASHION)
    assert hers["trending"]["title"] == "Trending in Women's Clothing"


async def test_searches_shape_suggestions(market, make_client: ClientFactory) -> None:
    visitor = await shopper(make_client)
    assert await visitor.rails() == {}  # nothing to go on yet
    await visitor.did({"type": "search", "query": "samsung phone"})
    found = keys(market, (await visitor.rails())["for_you"])
    assert found[0] == "galaxy" and set(found) <= set(GADGETS)


async def test_recommended_sort_follows_taste(market, make_client: ClientFactory) -> None:
    visitor = await shopper(make_client)
    await visitor.viewed(market, "iphone")
    res = await visitor.client.get(f"{API}/products", headers=visitor.headers)
    body = res.json()
    assert body["personalized"] is True
    order = keys(market, {"items": body["items"]})
    assert order[0] == "iphone" and set(order[:3]) == {"iphone", "galaxy", "pixel"}
    assert order.index("powerbank") < order.index("dress")


async def test_only_what_can_be_bought_is_suggested(
    market, client: AsyncClient, make_client: ClientFactory
) -> None:
    visitor = await shopper(make_client)
    await visitor.viewed(market, "dress")
    assert "gown" in keys(market, (await visitor.rails())["for_you"])

    # Sells out after the suggestions were cached: gone at once.
    variant = market["gown"]["variants"][0]["id"]
    await ok(client.patch(f"{API}/seller/variants/{variant}/stock", json={"stock_quantity": 0}))
    assert "gown" not in keys(market, (await visitor.rails())["for_you"])

    # A suspended store disappears too.
    async with SessionLocal() as s:
        seller = await s.scalar(select(SellerProfile).where(SellerProfile.slug == "store-emeka"))
        seller.verification_status = VerificationStatus.REJECTED
        await s.commit()
    await visitor.viewed(market, "iphone")
    shown = {k for rail in (await visitor.rails()).values() for k in keys(market, rail)}
    assert shown and not shown & set(GADGETS)


async def test_sellers_are_not_shown_their_own_products(market, client: AsyncClient) -> None:
    owner = Shopper(client)  # signed in as the fashion store
    await owner.viewed(market, "dress", "iphone")
    shown = {k for rail in (await owner.rails()).values() for k in keys(market, rail)}
    assert shown and shown <= set(GADGETS)


# ---------- product and cart pages ----------


async def test_similar_items_and_store_scoping(market, make_client: ClientFactory) -> None:
    visitor = await shopper(make_client)
    rails = await visitor.rails("product", product=market["iphone"]["id"])
    found = keys(market, rails["similar"])
    assert found[:2] in (["galaxy", "pixel"], ["pixel", "galaxy"])
    assert "iphone" not in found and not set(found) & set(FASHION)
    assert "bought_together" not in rails

    inside = await visitor.rails("product", product=market["dress"]["id"], store="store-ada")
    assert inside["similar"]["title"] == "More from this store"
    assert set(keys(market, inside["similar"])) == set(FASHION) - {"dress"}
    assert await visitor.rails("product", product=str(uuid4())) == {}


async def test_cart_suggestions(market, make_client: ClientFactory) -> None:
    visitor = await shopper(make_client)
    rails = await visitor.rails("cart", product=[market["iphone"]["id"], market["galaxy"]["id"]])
    found = keys(market, rails["you_might_like"])
    assert found[0] == "pixel" and not {"iphone", "galaxy"} & set(found)
    assert await visitor.rails("cart") == {}


async def test_bought_together_needs_two_buyers(
    shop: Shop, gateway: FakeGateway, make_client: ClientFactory
) -> None:
    dress, phone = shop.products["dress"]["id"], shop.products["phone"]["id"]
    viewer = await shopper(make_client)

    await ok(
        shop.seller2.patch(
            f"{API}/seller/variants/{shop.variant('phone')}/stock", json={"stock_quantity": 9}
        )
    )
    _, reference = await place(shop, {shop.variant("dress"): 1, shop.variant("phone"): 1})
    await pay(shop, gateway, reference)
    # One buyer's basket stays private.
    assert "bought_together" not in await viewer.rails("product", product=dress)

    second = await make_client()
    await register(second, email="chioma@example.com")
    address = await ok(second.post(f"{API}/me/addresses", json=ADDRESS))
    other = Shop(shop.seller, shop.seller2, second, shop.admin)
    other.products, other.address_id = shop.products, address["id"]
    _, reference = await place(other, {shop.variant("dress"): 1, shop.variant("phone"): 1})
    await pay(other, gateway, reference)

    rails = await (await shopper(make_client)).rails("product", product=dress)
    assert [i["id"] for i in rails["bought_together"]["items"]] == [phone]

    # Someone who has already bought it isn't sold it again.
    mine = Shopper(shop.buyer)
    assert "bought_together" not in await mine.rails("product", product=dress)
    shown = [i["id"] for r in (await mine.rails()).values() for i in r["items"]]
    assert phone not in shown and dress not in shown


# ---------- shoppers like you ----------


async def test_collaborative_picks(market, make_client: ClientFactory) -> None:
    # Three people connect gowns with bags; nothing about the listings does.
    people = [await shopper(make_client, f"p{i}@example.com") for i in range(4)]
    for person in people[:3]:
        await person.viewed(market, "gown", "dress", "bag")
    await people[3].viewed(market, "gown", "dress")
    loner = await shopper(make_client, "loner@example.com")
    await loner.viewed(market, "laptop", "powerbank")

    assert await jobs.build_recommendations() > 0
    rails = await people[3].rails()
    assert "bag" in keys(market, rails["for_you"])[:3]
    async with SessionLocal() as s:
        picked = set(await s.scalars(select(CollaborativePick.product_id)))
    # Only products two or more people share, and only to people connected to them.
    assert picked == {UUID(market["bag"]["id"])}
    assert "shoppers_like_you" not in await loner.rails()


async def test_too_little_data_means_no_picks(market, make_client: ClientFactory) -> None:
    for i in range(2):
        person = await shopper(make_client, f"p{i}@example.com")
        await person.viewed(market, "gown", "dress", "bag")
    assert await jobs.build_recommendations() == 0


async def test_vectors_follow_edits(market, client: AsyncClient) -> None:
    async def hashes() -> dict:
        async with SessionLocal() as s:
            return dict(
                (
                    await s.execute(
                        select(ProductEmbedding.product_id, ProductEmbedding.content_hash)
                    )
                ).all()
            )

    before = await hashes()
    assert await jobs.refresh_embeddings() == 0  # nothing changed
    visitor = Shopper(client)
    await visitor.viewed(market, "iphone")  # a view isn't an edit
    assert await jobs.refresh_embeddings() == 0
    gown = market["gown"]["id"]
    title, category = FASHION["gown"]
    body = await product_body(
        title="Velvet dinner gown",
        category_id=await leaf_category_id(category),
        description=f"{title} from a trusted Lagos store.",
        brand=None,
        options=[],
        variants=[
            {"id": market["gown"]["variants"][0]["id"], "price": 2_000_000, "stock_quantity": 5}
        ],
    )
    await ok(client.put(f"{API}/seller/products/{gown}", json=body))
    assert await jobs.refresh_embeddings() == 1
    after = await hashes()
    assert after[UUID(gown)] != before[UUID(gown)]
    assert {k for k in after if after[k] != before[k]} == {UUID(gown)}


# ---------- privacy ----------


async def test_turning_personalization_off(market, make_client: ClientFactory) -> None:
    me = await shopper(make_client, "me@example.com")
    await me.viewed(market, "dress", "gown")
    assert (await me.client.get(f"{API}/me/personalization")).json() == {
        "enabled": True,
        "history": 2,
    }
    assert await me.rails() != {}

    off = await ok(me.client.patch(f"{API}/me/personalization", json={"enabled": False}))
    assert off == {"enabled": False, "history": 2}  # kept until they clear it
    assert await me.rails() == {} and await me.recent() == []
    listing = (await me.client.get(f"{API}/products", headers=me.headers)).json()
    assert listing["personalized"] is False
    # Nothing new is recorded, by the browser or the server.
    await me.viewed(market, "iphone")
    variant = market["iphone"]["variants"][0]["id"]
    await ok(me.client.put(f"{API}/cart/items", json={"variant_id": variant, "quantity": 1}))
    assert await events_of() == 2

    await ok(me.client.patch(f"{API}/me/personalization", json={"enabled": True}))
    assert await me.recent() != []
    await ok(me.client.delete(f"{API}/me/personalization/history", params={"session_id": me.sid}))
    assert await events_of() == 0 and await me.rails() == {} and await me.recent() == []


async def test_history_stays_with_the_account_after_sign_out(
    market, make_client: ClientFactory
) -> None:
    me = await shopper(make_client, "me@example.com")
    await me.viewed(market, "dress")
    await ok(me.client.post(f"{API}/auth/logout"))
    # The next person on the same browser sees none of it.
    assert await me.recent() == [] and await me.rails() == {}


async def test_opted_out_shoppers_are_left_out_of_shared_signals(
    market, make_client: ClientFactory
) -> None:
    people = [await shopper(make_client, f"p{i}@example.com") for i in range(3)]
    for person in people:
        await person.viewed(market, "gown", "dress", "bag")
    await ok(people[0].client.patch(f"{API}/me/personalization", json={"enabled": False}))
    assert await jobs.build_recommendations() == 0  # two people aren't enough


async def test_browsers_cannot_report_purchases(market, make_client: ClientFactory) -> None:
    visitor = await shopper(make_client)
    for type_ in ("purchase", "review", "offer_made", "chat_started", "availability_asked"):
        res = await visitor.client.post(
            f"{API}/events",
            json={
                "session_id": visitor.sid,
                "events": [{"type": type_, "product_id": market["dress"]["id"]}],
            },
        )
        assert res.status_code == 422, type_
    await visitor.did({"type": "view_category", "category_id": str(uuid4())})  # unknown: ignored


async def test_asking_a_seller_counts_as_interest(shop: Shop, lace: str) -> None:
    await ok(
        shop.buyer.post(f"{API}/availability-requests", json={"variant_id": lace, "quantity": 1})
    )
    thread = await ok(shop.buyer.post(f"{API}/conversations", json={"seller_slug": "store-emeka"}))
    await ok(
        shop.buyer.post(
            f"{API}/conversations/{thread['id']}/messages",
            json={
                "body": "Is this available?",
                "client_id": str(uuid4()),
                "product_slug": shop.products["phone"]["slug"],
            },
        )
    )
    offer = {"variant_id": shop.variant("phone"), "quantity": 1, "amount": 9_000_000}
    async with SessionLocal() as s:
        await s.execute(update(Product).values(is_negotiable=True))
        await s.commit()
    await ok(shop.buyer.post(f"{API}/offers", json=offer))
    async with SessionLocal() as s:
        recorded = {t.value for t in await s.scalars(select(UserEvent.event_type))}
    assert {"availability_asked", "chat_started", "offer_made"} <= recorded
