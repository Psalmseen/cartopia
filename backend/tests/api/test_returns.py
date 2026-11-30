"""Returns: the state machine, the money and the timers (plan §5.4, §5.11)."""

import asyncio
from uuid import UUID

from httpx import AsyncClient

from app.db.session import SessionLocal
from app.models import Payment, Payout, Product, Refund, Return, SellerOrder
from app.services import jobs
from scripts.fake_paystack import FakeGateway
from tests.api.test_commerce import (
    API,
    Shop,
    add_account,
    age,
    gateway,
    ledger,
    order,
    pay,
    place,
    rows,
    set_commission,
    shop,
    stock,
)
from tests.api.test_deals import (
    PRICE,
    instalment_quote,
    lace,
    ok,
    paid_preorder,
    part,
    pay_balance,
    refused,
    settle,
    start_order,
)
from tests.conftest import ClientFactory, register

__all__ = ["gateway", "lace", "shop"]  # fixtures borrowed from the checkout and deal tests


async def delivered(shop: Shop, gateway: FakeGateway, items=None) -> tuple[str, list[dict]]:
    """A paid order, shipped and confirmed. Returns (order id, its seller orders)."""
    order_id, reference = await place(shop, items)
    await pay(shop, gateway, reference)
    for so in (await order(shop, order_id))["seller_orders"]:
        seller = shop.seller if so["store"]["slug"] == "store-ada" else shop.seller2
        await ok(seller.post(f"{API}/seller/orders/{so['id']}/ship", json={}))
        await ok(shop.buyer.post(f"{API}/me/seller-orders/{so['id']}/confirm-received"))
    return order_id, (await order(shop, order_id))["seller_orders"]


def start(client: AsyncClient, so: dict, quantity: int = 1, item: int = 0, **extra):
    return client.post(
        f"{API}/returns",
        json={
            "seller_order_id": so["id"],
            "items": [{"order_item_id": so["items"][item]["id"], "quantity": quantity}],
            "reason": "wrong_size",
            **extra,
        },
    )


async def step(client: AsyncClient, return_id: str, action: str, body: dict | None = None) -> dict:
    side = "me" if action in ("cancel", "sent", "appeal") else "seller"
    return await ok(client.post(f"{API}/{side}/returns/{return_id}/{action}", json=body or {}))


async def to_received(shop: Shop, return_id: str) -> None:
    await step(shop.seller, return_id, "approve")
    await step(shop.buyer, return_id, "sent", {"carrier": "GIG", "tracking_number": "R-1"})
    await step(shop.seller, return_id, "receive")


async def seen(client: AsyncClient, return_id: str) -> dict:
    return await ok(client.get(f"{API}/returns/{return_id}"))


async def past_deadline() -> int:
    await age(Return, "deadline_at", 40)
    return await jobs.advance_returns()


# ---------- the whole journey ----------


async def test_no_fault_return_is_refunded_correctly(shop: Shop, gateway: FakeGateway) -> None:
    await set_commission(shop, 10)
    await add_account(shop.seller)
    order_id, [so] = await delivered(shop, gateway)  # two dresses, ₦30,000
    assert "request_return" in so["actions"] and so["return_by"]

    r = await ok(start(shop.buyer, so, comment="Too small"), 201)
    assert (r["status"], r["refund_amount"], r["actions"]) == ("requested", 1_500_000, ["cancel"])
    assert r["deadline_at"] and r["ship_to"] is None
    [queued] = await ok(shop.seller.get(f"{API}/seller/returns", params={"open": True}))
    assert queued["reference"] == r["reference"] and queued["buyer_name"] == "Ada O."

    # The money stays held while the return is open, even after the window.
    await age(SellerOrder, "delivered_at", 8)
    assert await jobs.complete_orders() == 0

    r = await step(shop.seller, r["id"], "approve", {"instructions": "Call before dispatch"})
    assert r["actions"] == []
    mine = await seen(shop.buyer, r["id"])
    assert mine["ship_to"]["instructions"] == "Call before dispatch" and mine["ship_to"]["phone"]
    assert mine["actions"] == ["sent", "cancel"]
    await step(shop.buyer, r["id"], "sent", {"carrier": "GIG"})
    await step(shop.seller, r["id"], "receive")
    assert gateway.refunds == []
    done = await step(shop.seller, r["id"], "inspect", {"passed": True})
    assert done["status"] == "refunded"
    await settle(shop, gateway)

    assert [x["amount"] for x in gateway.refunds] == [1_500_000]
    final = await seen(shop.buyer, r["id"])
    assert final["refund_status"] == "processed"
    assert [e["status"] for e in final["timeline"]] == [
        "requested",
        "approved",
        "in_transit",
        "received",
        "refunded",
    ]
    assert await ledger(so["id"]) == {
        "sale": 3_000_000,
        "commission": -300_000,
        "refund": -1_500_000,
        "commission_reversal": 150_000,
    }
    assert await jobs.complete_orders() == 1
    await settle(shop, gateway)
    [payout] = await rows(Payout)
    assert (payout.amount, payout.status.value) == (1_350_000, "success")
    assert sum((await ledger(so["id"])).values()) == 0
    assert (await part(shop, order_id))["returns"][0]["status"] == "refunded"


# ---------- what can be returned ----------


async def test_return_rules(shop: Shop, gateway: FakeGateway, make_client: ClientFactory) -> None:
    order_id, reference = await place(shop)
    await pay(shop, gateway, reference)
    so = (await order(shop, order_id))["seller_orders"][0]
    await refused(start(shop.buyer, so), 409, "after they're delivered")
    await ok(shop.seller.post(f"{API}/seller/orders/{so['id']}/ship", json={}))
    await ok(shop.buyer.post(f"{API}/me/seller-orders/{so['id']}/confirm-received"))
    stranger = await make_client()
    await register(stranger, email="x@example.com")
    await refused(start(stranger, so), 404)
    await refused(stranger.get(f"{API}/me/seller-orders/{so['id']}/return-options"), 404)
    await refused(start(shop.buyer, so, quantity=3), 409, "Only 2")

    options = await ok(shop.buyer.get(f"{API}/me/seller-orders/{so['id']}/return-options"))
    assert options["problem"] is None and options["items"][0]["quantity"] == 2
    r = await ok(start(shop.buyer, so), 201)
    await refused(start(shop.buyer, so), 409, "already open")
    for client in (stranger, shop.seller2):
        await refused(client.get(f"{API}/returns/{r['id']}"), 404)
    await refused(shop.seller2.post(f"{API}/seller/returns/{r['id']}/approve", json={}), 404)
    await refused(shop.seller.post(f"{API}/seller/returns/{r['id']}/receive"), 409)
    await refused(shop.buyer.post(f"{API}/me/returns/{r['id']}/sent", json={}), 409)
    await refused(
        shop.buyer.post(
            f"{API}/admin/returns/{r['id']}/resolve", json={"refund": True, "reason": "please"}
        ),
        403,
    )
    # Withdrawn by the buyer: the item can be returned again.
    await step(shop.buyer, r["id"], "cancel")
    again = await ok(start(shop.buyer, so, quantity=2), 201)
    await step(shop.seller, again["id"], "reject", {"note": "Worn and washed"})
    await refused(start(shop.buyer, so), 409, "Nothing")
    assert (await seen(shop.buyer, again["id"]))["seller_note"] == "Worn and washed"


async def test_window_closes_and_seller_can_refuse_returns(
    shop: Shop, gateway: FakeGateway
) -> None:
    product = shop.products["dress"]
    full = await ok(shop.seller.get(f"{API}/seller/products/{product['id']}"))
    assert full["is_returnable"]
    _, [so] = await delivered(shop, gateway)
    await age(SellerOrder, "delivered_at", 8)
    await refused(start(shop.buyer, so), 409, "window has closed")
    assert "request_return" not in (await part(shop, so["order_id"]))["actions"]


async def test_non_returnable_items(shop: Shop, gateway: FakeGateway) -> None:
    async with SessionLocal() as session:
        product = await session.get(Product, UUID(shop.products["dress"]["id"]))
        product.is_returnable = False
        await session.commit()
    _, [so] = await delivered(shop, gateway)
    assert "request_return" not in so["actions"]
    await refused(start(shop.buyer, so), 409, "Nothing")


async def test_simultaneous_requests_open_one_return(shop: Shop, gateway: FakeGateway) -> None:
    _, [so] = await delivered(shop, gateway)
    results = await asyncio.gather(*(start(shop.buyer, so) for _ in range(4)))
    assert sorted(r.status_code for r in results) == [201, 409, 409, 409]
    assert len(await rows(Return)) == 1


async def test_rejection_releases_the_money(shop: Shop, gateway: FakeGateway) -> None:
    await add_account(shop.seller)
    _, [so] = await delivered(shop, gateway)
    r = await ok(start(shop.buyer, so), 201)
    await step(shop.seller, r["id"], "reject", {"note": "Outside our policy"})
    await age(SellerOrder, "delivered_at", 8)
    assert await jobs.complete_orders() == 1
    assert await rows(Refund) == []


# ---------- timers and the admin ----------


async def test_silent_seller_approves_and_unsent_return_lapses(
    shop: Shop, gateway: FakeGateway
) -> None:
    _, [so] = await delivered(shop, gateway)
    r = await ok(start(shop.buyer, so), 201)
    assert await jobs.advance_returns() == 0
    assert await past_deadline() == 1
    seen_now = await seen(shop.buyer, r["id"])
    assert seen_now["status"] == "approved" and seen_now["ship_to"]["address"]
    assert "automatically" in seen_now["timeline"][-1]["note"]
    assert await past_deadline() == 1
    assert (await seen(shop.buyer, r["id"]))["status"] == "cancelled"
    assert await past_deadline() == 0


async def test_stuck_return_goes_to_an_admin(shop: Shop, gateway: FakeGateway) -> None:
    await set_commission(shop, 10)
    _, [so] = await delivered(shop, gateway)
    r = await ok(start(shop.buyer, so), 201)
    await step(shop.seller, r["id"], "approve")
    await step(shop.buyer, r["id"], "sent")
    assert await past_deadline() == 1  # never marked received
    await age(SellerOrder, "delivered_at", 60)
    assert await jobs.complete_orders() == 0
    [item] = await ok(shop.admin.get(f"{API}/admin/attention"))
    assert item["kind"] == "return" and "receiving" in item["detail"]
    await ok(
        shop.admin.post(
            f"{API}/admin/returns/{r['id']}/resolve",
            json={"refund": True, "reason": "Courier shows it was delivered"},
        )
    )
    await settle(shop, gateway)
    assert [x["amount"] for x in gateway.refunds] == [1_500_000]
    assert await ok(shop.admin.get(f"{API}/admin/attention")) == []


async def test_failed_inspection_appeal_and_lapse(shop: Shop, gateway: FakeGateway) -> None:
    _, [so] = await delivered(shop, gateway)
    first = await ok(start(shop.buyer, so), 201)
    await to_received(shop, first["id"])
    url = f"{API}/seller/returns/{first['id']}/inspect"
    await refused(shop.seller.post(url, json={"passed": False}), 422, "what's wrong")
    await step(shop.seller, first["id"], "inspect", {"passed": False, "note": "Stained collar"})
    assert (await seen(shop.buyer, first["id"]))["actions"] == ["appeal"]
    appealed = await step(shop.buyer, first["id"], "appeal", {"note": "It arrived that way"})
    assert appealed["status"] == "escalated"
    [item] = await ok(shop.admin.get(f"{API}/admin/attention"))
    assert "arrived that way" in item["detail"]
    await ok(
        shop.admin.post(
            f"{API}/admin/returns/{first['id']}/resolve",
            json={"refund": False, "reason": "Photos show wear"},
        )
    )
    assert (await seen(shop.buyer, first["id"]))["status"] == "closed"

    second = await ok(start(shop.buyer, so), 201)  # the other unit
    await to_received(shop, second["id"])
    await step(shop.seller, second["id"], "inspect", {"passed": False, "note": "Torn seam"})
    assert await past_deadline() == 1
    assert (await seen(shop.buyer, second["id"]))["status"] == "closed"
    assert gateway.refunds == []
    await refused(start(shop.buyer, so), 409, "Nothing")


# ---------- the money in awkward cases ----------


async def test_two_part_returns_give_back_exactly_the_commission(
    shop: Shop, gateway: FakeGateway
) -> None:
    await set_commission(shop, 0, flat=1)  # one kobo on the line: it can't be split evenly
    _, [so] = await delivered(shop, gateway)
    for _ in range(2):
        r = await ok(start(shop.buyer, so), 201)
        await to_received(shop, r["id"])
        await step(shop.seller, r["id"], "inspect", {"passed": True})
    await settle(shop, gateway)
    book = await ledger(so["id"])
    assert book["commission_reversal"] == -book["commission"] == 1
    assert sum(book.values()) == 0
    assert [x["amount"] for x in gateway.refunds] == [1_500_000, 1_500_000]
    assert await stock(shop.variant("dress")) == 1  # returned goods aren't restocked for sale


async def test_returns_from_two_stores_share_one_payment(shop: Shop, gateway: FakeGateway) -> None:
    _, parts = await delivered(shop, gateway, {shop.variant("dress"): 2, shop.variant("phone"): 1})
    for so in parts:
        seller = shop.seller if so["store"]["slug"] == "store-ada" else shop.seller2
        r = await ok(start(shop.buyer, so), 201)
        await step(seller, r["id"], "approve")
        await step(shop.buyer, r["id"], "sent")
        await step(seller, r["id"], "receive")
        await step(seller, r["id"], "inspect", {"passed": True})
    await settle(shop, gateway)
    [payment] = await rows(Payment)
    refunds = await rows(Refund)
    assert sorted(x.amount for x in refunds) == [1_500_000, 10_000_000]
    assert sum(x.amount for x in refunds) <= payment.amount
    assert {x.status.value for x in refunds} == {"processed"}


async def test_instalment_order_return_refunds_each_charge(
    shop: Shop, gateway: FakeGateway
) -> None:
    quote_id = await instalment_quote(shop, 2)  # ₦30,000
    order_id, reference = await start_order(shop, quote_id, 60)
    await pay(shop, gateway, reference)
    balance = await pay_balance(shop, gateway, order_id)
    so = (await part(shop, order_id))["id"]
    await ok(shop.seller.post(f"{API}/seller/orders/{so}/ship", json={}))
    await ok(shop.buyer.post(f"{API}/me/seller-orders/{so}/confirm-received"))
    r = await ok(start(shop.buyer, await part(shop, order_id), quantity=2), 201)
    await to_received(shop, r["id"])
    await step(shop.seller, r["id"], "inspect", {"passed": True})
    await settle(shop, gateway)
    got = {x["reference"]: x["amount"] for x in gateway.refunds}
    assert got == {balance: 1_200_000, reference: 1_800_000}
    assert sum((await ledger(so)).values()) == 0


async def test_return_after_early_release_leaves_the_seller_owing(
    shop: Shop, gateway: FakeGateway, lace: str
) -> None:
    await add_account(shop.seller)
    order_id = await paid_preorder(shop, gateway, lace)
    so = (await part(shop, order_id))["id"]
    await ok(shop.seller.post(f"{API}/seller/orders/{so}/sourced"))
    await settle(shop, gateway)
    await ok(shop.seller.post(f"{API}/seller/orders/{so}/ship", json={}))
    await ok(shop.buyer.post(f"{API}/me/seller-orders/{so}/confirm-received"))
    r = await ok(start(shop.buyer, await part(shop, order_id)), 201)
    await to_received(shop, r["id"])
    await step(shop.seller, r["id"], "inspect", {"passed": True})
    await settle(shop, gateway)
    summary = await ok(shop.seller.get(f"{API}/seller/payouts"))
    assert summary["owed"] == PRICE // 2 and [x["amount"] for x in gateway.refunds] == [PRICE]
