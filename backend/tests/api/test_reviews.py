"""Review prompts, reviews, replies and moderation (plan §5.3)."""

import asyncio
from uuid import UUID

from httpx import AsyncClient

from app.models import Product, Review, ReviewPrompt, SellerOrder
from app.services import jobs
from app.services.email_service import outbox
from scripts.fake_paystack import FakeGateway
from tests.api.test_catalogue import png
from tests.api.test_commerce import (
    API,
    Shop,
    age,
    delivered_order,
    gateway,
    order,
    pay,
    place,
    rows,
    shop,
)
from tests.conftest import ClientFactory, register

__all__ = ["gateway", "shop"]  # fixtures borrowed from the checkout tests


async def ok(response, status: int | None = None):
    res = await response
    assert res.status_code == status if status else res.status_code < 300, res.text
    return res.json() if res.content else None


async def prompts(client: AsyncClient) -> list[dict]:
    return await ok(client.get(f"{API}/me/review-prompts"))


def write(client: AsyncClient, item_id: str, rating=5, comment="Lovely fabric"):
    return client.post(
        f"{API}/reviews", json={"order_item_id": item_id, "rating": rating, "comment": comment}
    )


async def public(client: AsyncClient, slug: str, **params) -> dict:
    return await ok(client.get(f"{API}/products/{slug}/reviews", params=params))


async def bought(shop: Shop, gateway: FakeGateway) -> str:
    """A delivered dress order. Returns the order item id."""
    order_id, _ = await delivered_order(shop, gateway)
    return (await order(shop, order_id))["seller_orders"][0]["items"][0]["id"]


async def test_delivery_prompts_for_a_review(shop: Shop, gateway: FakeGateway) -> None:
    order_id, reference = await place(shop)
    await pay(shop, gateway, reference)
    so = (await order(shop, order_id))["seller_orders"][0]
    item = so["items"][0]["id"]
    await ok(shop.seller.post(f"{API}/seller/orders/{so['id']}/ship", json={}))
    assert await prompts(shop.buyer) == []
    await ok(write(shop.buyer, item), 404)  # not delivered yet
    outbox.clear()

    await ok(shop.buyer.post(f"{API}/me/seller-orders/{so['id']}/confirm-received"))
    [prompt] = await prompts(shop.buyer)
    assert prompt["order_item_id"] == item and prompt["title"] == "Ankara wrap dress"
    assert prompt["store_name"] and prompt["order_id"] == order_id
    notes = (await ok(shop.buyer.get(f"{API}/me/notifications")))["items"]
    assert [n["title"] for n in notes if n["type"] == "review_prompt"] == ["How was it?"]
    assert [i["order_item_id"] for i in (await ok(shop.buyer.get(f"{API}/me/reviews")))["waiting"]]


async def test_remind_later_and_dont_ask_again(
    shop: Shop, gateway: FakeGateway, make_client: ClientFactory
) -> None:
    item = await bought(shop, gateway)
    [prompt] = await prompts(shop.buyer)
    url = f"{API}/me/review-prompts/{prompt['id']}"
    stranger = await make_client()
    await register(stranger, email="x@example.com")
    await ok(stranger.patch(url, json={"action": "dismiss"}), 404)
    assert await prompts(stranger) == []

    await ok(shop.buyer.patch(url, json={"action": "later"}), 204)
    assert await prompts(shop.buyer) == []
    await age(ReviewPrompt, "remind_after", 4)
    assert len(await prompts(shop.buyer)) == 1
    await ok(shop.buyer.patch(url, json={"action": "dismiss"}), 204)
    await age(ReviewPrompt, "remind_after", 40)
    assert await prompts(shop.buyer) == []
    # Still reviewable from the order page.
    await ok(write(shop.buyer, item), 201)


async def test_review_updates_the_product_and_reaches_the_seller(
    shop: Shop, gateway: FakeGateway, make_client: ClientFactory
) -> None:
    slug = shop.products["dress"]["slug"]
    item = await bought(shop, gateway)
    stranger = await make_client()
    await register(stranger, email="x@example.com")
    await ok(write(stranger, item), 404)  # not their purchase
    await ok(write(shop.buyer, item, rating=6), 422)

    mine = await ok(write(shop.buyer, item, rating=4, comment="  Fits well  "), 201)
    assert mine["comment"] == "Fits well" and mine["editable"] and mine["verified_purchase"]
    assert await prompts(shop.buyer) == []
    await ok(write(shop.buyer, item), 409)

    page = await public(stranger, slug)
    assert page["summary"] == {
        "average": 4.0,
        "count": 1,
        "distribution": {"5": 0, "4": 1, "3": 0, "2": 0, "1": 0},
    }
    [shown] = page["items"]
    assert shown["reviewer"] == "Ada O." and "item" not in shown
    product = await ok(stranger.get(f"{API}/products/{slug}"))
    assert (product["rating_avg"], product["rating_count"]) == (4.0, 1)

    [for_seller] = await ok(shop.seller.get(f"{API}/seller/reviews"))
    assert for_seller["product_slug"] == slug
    assert await ok(shop.seller2.get(f"{API}/seller/reviews")) == []
    url = f"{API}/seller/reviews/{mine['id']}/reply"
    await ok(shop.seller2.post(url, json={"body": "Not mine"}), 404)
    replied = await ok(shop.seller.post(url, json={"body": "Thank you!"}))
    assert replied["seller_reply"] == "Thank you!"
    await ok(shop.seller.post(url, json={"body": "Again"}), 409)
    assert (await public(stranger, slug))["items"][0]["seller_reply"] == "Thank you!"
    assert await ok(shop.seller.get(f"{API}/seller/reviews", params={"unanswered": True})) == []


async def test_editing_is_limited_to_thirty_days(shop: Shop, gateway: FakeGateway) -> None:
    item = await bought(shop, gateway)
    mine = await ok(write(shop.buyer, item, rating=5), 201)
    url = f"{API}/reviews/{mine['id']}"
    changed = await ok(shop.buyer.patch(url, json={"rating": 2, "comment": "Colour faded"}))
    assert changed["edited_at"] and changed["rating"] == 2
    slug = shop.products["dress"]["slug"]
    assert (await public(shop.buyer, slug))["summary"]["average"] == 2.0
    await ok(shop.seller.patch(url, json={"rating": 5, "comment": ""}), 404)
    await age(Review, "created_at", 31)
    await ok(shop.buyer.patch(url, json={"rating": 5, "comment": ""}), 409)
    assert not (await ok(shop.buyer.get(f"{API}/me/reviews")))["written"][0]["editable"]


async def test_review_photos(shop: Shop, gateway: FakeGateway) -> None:
    mine = await ok(write(shop.buyer, await bought(shop, gateway)), 201)
    url = f"{API}/reviews/{mine['id']}/photos"

    def upload(client: AsyncClient, data: bytes):
        return client.post(url, files={"file": ("photo.png", data, "image/png")})

    await ok(upload(shop.buyer, b"not an image"), 422)
    await ok(upload(shop.seller, png()), 404)
    for _ in range(4):
        mine = await ok(upload(shop.buyer, png()), 201)
    await ok(upload(shop.buyer, png()), 409)
    assert len(mine["photos"]) == 4
    removed = await ok(shop.buyer.delete(f"{url}/{mine['photos'][0]['id']}"))
    assert len(removed["photos"]) == 3
    assert (
        len((await public(shop.buyer, shop.products["dress"]["slug"]))["items"][0]["photos"]) == 3
    )


async def test_admin_hides_a_review(shop: Shop, gateway: FakeGateway) -> None:
    slug = shop.products["dress"]["slug"]
    comment = "Call me on 08031234567 and pay me directly"
    mine = await ok(write(shop.buyer, await bought(shop, gateway), 1, comment), 201)
    [item] = await ok(shop.admin.get(f"{API}/admin/reviews"))
    assert item["flagged"]
    url = f"{API}/admin/reviews/{item['id']}"
    await ok(shop.seller.post(f"{url}/hide", json={"reason": "I don't like it"}), 403)
    await ok(shop.admin.post(f"{url}/hide", json={"reason": "Asks for off-platform payment"}), 204)
    page = await public(shop.buyer, slug)
    assert page["summary"]["count"] == 0 and page["summary"]["average"] is None
    assert page["items"] == [] and await ok(shop.seller.get(f"{API}/seller/reviews")) == []
    own = (await ok(shop.buyer.get(f"{API}/me/reviews")))["written"][0]
    assert own["hidden_reason"] and not own["editable"]
    await ok(shop.buyer.patch(f"{API}/reviews/{mine['id']}", json={"rating": 5}), 409)
    await ok(shop.admin.post(f"{url}/restore"), 204)
    assert (await public(shop.buyer, slug))["summary"]["count"] == 1


async def test_undelivered_reports_stop_the_prompt(shop: Shop, gateway: FakeGateway) -> None:
    order_id, reference = await place(shop)
    await pay(shop, gateway, reference)
    so = (await order(shop, order_id))["seller_orders"][0]
    await ok(shop.seller.post(f"{API}/seller/orders/{so['id']}/ship", json={}))
    await age(SellerOrder, "shipped_at", 8)
    await jobs.auto_confirm_deliveries()
    assert len(await prompts(shop.buyer)) == 1
    await ok(
        shop.buyer.post(
            f"{API}/me/seller-orders/{so['id']}/not-received", json={"reason": "Never came"}
        )
    )
    assert await prompts(shop.buyer) == []
    await ok(write(shop.buyer, so["items"][0]["id"]), 404)
    # Confirming after all brings it back, without asking twice.
    await ok(shop.buyer.post(f"{API}/me/seller-orders/{so['id']}/confirm-received"))
    assert len(await prompts(shop.buyer)) == 1 and len(await rows(ReviewPrompt)) == 1


async def test_two_reviews_at_once_are_both_counted_and_sorted_by_rating(
    shop: Shop, gateway: FakeGateway, make_client: ClientFactory
) -> None:
    first = await bought(shop, gateway)
    order_id, reference = await place(shop, {shop.variant("dress", 1): 1})
    await pay(shop, gateway, reference)
    so = (await order(shop, order_id))["seller_orders"][0]
    await ok(shop.seller.post(f"{API}/seller/orders/{so['id']}/ship", json={}))
    await ok(shop.buyer.post(f"{API}/me/seller-orders/{so['id']}/confirm-received"))
    second = so["items"][0]["id"]
    results = await asyncio.gather(
        write(shop.buyer, first, rating=5), write(shop.buyer, second, rating=4)
    )
    assert [r.status_code for r in results] == [201, 201], [r.text for r in results]
    [dress] = [p for p in await rows(Product) if p.id == UUID(shop.products["dress"]["id"])]
    assert (float(dress.rating_avg), dress.rating_count) == (4.5, 2)

    listing = await ok(shop.buyer.get(f"{API}/products", params={"sort": "rating"}))
    assert [p["title"] for p in listing["items"]] == ["Ankara wrap dress", "Used phone"]
    assert listing["items"][0]["rating_count"] == 2 and listing["facets"]["top_rated"] == 1
    top = await ok(shop.buyer.get(f"{API}/products", params={"top_rated": True}))
    assert top["total"] == 1
    only_four = await public(shop.buyer, shop.products["dress"]["slug"], rating=4)
    assert only_four["total"] == 1 and only_four["summary"]["count"] == 2
