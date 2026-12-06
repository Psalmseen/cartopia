"""Availability requests, offers, quotes, pre-orders and instalments (plan §5.9-5.11)."""

import asyncio
from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.db.session import SessionLocal
from app.models import (
    Offer,
    Order,
    Payment,
    PaymentPlan,
    Payout,
    PurchaseRequest,
    Quote,
    Refund,
    SellerOrder,
)
from app.services import jobs
from app.services.email_service import outbox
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
    webhook,
)
from tests.api.test_marketplace import publish
from tests.conftest import PASSWORD, ClientFactory, register

__all__ = ["gateway", "shop"]  # fixtures borrowed from the checkout tests

PRICE = 10_000_000  # ₦100,000


@pytest.fixture
async def lace(shop: Shop) -> str:
    """A negotiable pre-order item from the first store, with a hidden floor."""
    product = await publish(
        shop.seller,
        title="Swiss lace to order",
        fulfilment_type="on_request",
        lead_time_days=5,
        is_negotiable=True,
        options=[],
        variants=[{"price": PRICE, "min_offer_price": 7_000_000}],
    )
    shop.products["lace"] = product
    return product["variants"][0]["id"]


async def ok(response, status: int | None = None) -> dict:
    res = await response
    assert res.status_code == status if status else res.status_code < 300, res.text
    return res.json() if res.content else {}


async def refused(response, status: int, text: str = "") -> None:
    res = await response
    assert res.status_code == status and text in res.text, f"{res.status_code} {res.text}"


async def ask(shop: Shop, variant: str, quantity=1, **extra) -> dict:
    return await ok(
        shop.buyer.post(
            f"{API}/availability-requests",
            json={"variant_id": variant, "quantity": quantity, **extra},
        ),
        201,
    )


async def confirm(shop: Shop, request_id: str, price=PRICE, **extra) -> dict:
    return await ok(
        shop.seller.post(
            f"{API}/seller/availability-requests/{request_id}/confirm",
            json={"unit_price": price, **extra},
        )
    )


def offer(client: AsyncClient, variant: str, amount: int, **extra):
    return client.post(
        f"{API}/offers",
        json={"variant_id": variant, "quantity": 1, "amount": amount, **extra},
    )


async def quote(client: AsyncClient, quote_id: str) -> dict:
    return await ok(client.get(f"{API}/quotes/{quote_id}"))


async def pay_quote(shop: Shop, quote_id: str, first_percent: int | None = None):
    q = await quote(shop.buyer, quote_id)
    body = {"address_id": shop.address_id, "expected_total": q["total"]}
    if first_percent:
        body |= {"first_percent": first_percent, "expected_fee": q["instalments"]["fee_amount"]}
    return await shop.buyer.post(f"{API}/quotes/{quote_id}/checkout", json=body)


async def start_order(shop: Shop, quote_id: str, first_percent=None) -> tuple[str, str]:
    res = await pay_quote(shop, quote_id, first_percent)
    assert res.status_code == 201, res.text
    return res.json()["order_id"], res.json()["payment_url"].rsplit("/", 1)[1]


async def part(shop: Shop, order_id: str) -> dict:
    return (await order(shop, order_id))["seller_orders"][0]


async def pay_balance(shop: Shop, gateway: FakeGateway, order_id: str) -> str:
    res = await ok(shop.buyer.post(f"{API}/me/orders/{order_id}/pay-balance"))
    reference = res["payment_url"].rsplit("/", 1)[1]
    await pay(shop, gateway, reference)
    return reference


async def cards(client: AsyncClient, conversation_id: str, kind: str) -> list[dict]:
    page = await ok(client.get(f"{API}/conversations/{conversation_id}/messages"))
    return [m["card"] for m in page["items"] if m["type"] == kind]


async def set_fee(shop: Shop, percent: int = 5) -> None:
    await ok(shop.seller.put(f"{API}/seller/policies", json={"cancellation_fee_pct": percent}))


async def deliver(shop: Shop, order_id: str) -> None:
    so = (await part(shop, order_id))["id"]
    await ok(shop.seller.post(f"{API}/seller/orders/{so}/ship", json={}))
    await ok(shop.buyer.post(f"{API}/me/seller-orders/{so}/confirm-received"))


async def settle(shop: Shop, gateway: FakeGateway) -> None:
    """Send what's queued, then deliver the provider's confirmations."""
    await jobs.process_refunds()
    await jobs.process_payouts()
    charged = {p.id: p.reference for p in await rows(Payment)}
    for refund in await rows(Refund):
        if refund.status.value == "processing":
            data = {"id": refund.provider_id, "transaction_reference": charged[refund.payment_id]}
            await webhook(shop.buyer, gateway, "refund.processed", data)
    for payout in await rows(Payout):
        if payout.status.value == "processing":
            gateway.transfers[payout.reference]["status"] = "success"
            await webhook(shop.buyer, gateway, "transfer.success", {"reference": payout.reference})


async def payouts_for(order_id: str) -> dict[str, tuple[str, int]]:
    async with SessionLocal() as s:
        found = await s.scalars(
            select(Payout)
            .join(SellerOrder, SellerOrder.id == Payout.seller_order_id)
            .where(SellerOrder.order_id == UUID(order_id))
        )
        return {p.kind.value: (p.status.value, p.amount) for p in found}


# ---------- the whole journey ----------


async def test_negotiated_preorder_in_two_instalments_is_delivered_and_paid_out(
    shop: Shop, gateway: FakeGateway, lace: str
) -> None:
    await set_commission(shop, 5)
    await set_fee(shop, 8)
    await add_account(shop.seller)

    # Offer → counter → accept (with instalments granted by the seller).
    first = await ok(offer(shop.buyer, lace, 8_000_000, instalments=True), 201)
    countered = await ok(
        shop.seller.post(
            f"{API}/offers/{first['id']}/counter",
            json={"amount": 9_000_000, "instalments": True, "balance_due_days": 10},
        ),
        201,
    )
    accepted = await ok(shop.buyer.post(f"{API}/offers/{countered['id']}/accept", json={}))
    history = await cards(shop.seller, first["conversation_id"], "offer")
    assert [(c["status"], c["unit_price"], c["round"]) for c in history] == [
        ("countered", 8_000_000, 1),
        ("accepted", 9_000_000, 2),
    ]
    q = await quote(shop.buyer, accepted["quote_id"])
    assert q["total"] == 9_000_000 and q["preorder"] and q["lead_time_days"] == 5
    assert q["instalments"] == {
        "min_percent": 60,
        "max_percent": 90,
        "balance_due_days": 10,
        "fee_percent": 8,
        "fee_amount": 720_000,
        "grace_hours": 48,
    }

    # The listed price moves; the quote doesn't.
    await ok(shop.seller.patch(f"{API}/seller/variants/{lace}/price", json={"price": 12_000_000}))
    order_id, reference = await start_order(shop, accepted["quote_id"], first_percent=60)
    assert gateway.transactions[reference]["amount"] == 5_400_000
    await pay(shop, gateway, reference)
    so = await part(shop, order_id)
    assert so["status"] == "sourcing" and so["is_preorder"] and so["source_by"]
    assert so["plan"]["status"] == "partially_paid" and so["plan"]["balance_amount"] == 3_600_000
    assert so["actions"] == ["pay_balance", "give_up"]
    assert (await cards(shop.buyer, first["conversation_id"], "quote"))[0]["status"] == "used"
    # 5% commission on what has arrived.
    assert await ledger(so["id"]) == {"sale": 5_400_000, "commission": -270_000}

    # Bought from the vendor: half of what's held (after commission) goes to the seller.
    detail = await ok(shop.seller.post(f"{API}/seller/orders/{so['id']}/sourced"))
    assert detail["actions"] == ["process", "cancel"]  # no shipping before the balance
    await refused(shop.seller.post(f"{API}/seller/orders/{so['id']}/ship", json={}), 409, "balance")
    await settle(shop, gateway)
    assert await payouts_for(order_id) == {"early": ("success", 2_565_000)}

    await pay_balance(shop, gateway, order_id)
    so = await part(shop, order_id)
    assert so["plan"]["status"] == "paid" and so["actions"] == []
    await deliver(shop, order_id)
    await age(SellerOrder, "delivered_at", 8)
    await jobs.complete_orders()
    await settle(shop, gateway)

    total_net = 9_000_000 - 450_000
    assert await payouts_for(order_id) == {
        "early": ("success", 2_565_000),
        "final": ("success", total_net - 2_565_000),
    }
    assert await ledger(so["id"]) == {
        "sale": 9_000_000,
        "commission": -450_000,
        "payout": -total_net,
    }
    summary = await ok(shop.seller.get(f"{API}/seller/payouts"))
    assert (summary["paid"], summary["held"], summary["owed"]) == (total_net, 0, 0)
    assert summary["rows"][0]["early"] == 2_565_000
    assert sum(t["amount"] for t in gateway.transfers.values()) == total_net


# ---------- availability requests ----------


async def test_availability_confirm_sets_todays_price(
    shop: Shop, lace: str, make_client: ClientFactory
) -> None:
    asked = await ask(shop, lace, 2, note="Wine colour please")
    cid = asked["conversation_id"]
    [waiting] = await ok(shop.seller.get(f"{API}/seller/requests"))
    assert waiting["kind"] == "request" and waiting["card"]["quantity"] == 2
    assert waiting["buyer_name"] == "Ada O." and waiting["card"]["note"] == "Wine colour please"
    await refused(
        shop.buyer.post(f"{API}/availability-requests", json={"variant_id": lace, "quantity": 1}),
        409,
        "already asked",
    )
    # Only that seller may answer.
    stranger = await make_client()
    await register(stranger, email="x@example.com")
    for client in (stranger, shop.seller2):
        res = await client.post(
            f"{API}/seller/availability-requests/{asked['id']}/confirm",
            json={"unit_price": 1},
        )
        assert res.status_code in (403, 404), res.text

    done = await confirm(shop, asked["id"], 11_000_000, lead_time_days=9)
    q = await quote(shop.buyer, done["quote_id"])
    assert (q["total"], q["lead_time_days"], q["instalments"]) == (22_000_000, 9, None)
    assert (await stranger.get(f"{API}/quotes/{q['id']}")).status_code == 404
    [card] = await cards(shop.buyer, cid, "request")
    assert card["status"] == "confirmed"
    assert await ok(shop.seller.get(f"{API}/seller/requests")) == []
    res = await pay_quote(shop, q["id"], first_percent=None)
    assert res.status_code == 201
    await refused(
        shop.seller.post(
            f"{API}/seller/availability-requests/{asked['id']}/confirm", json={"unit_price": 1}
        ),
        409,
        "already confirmed",
    )


async def test_decline_remind_expire_and_block(shop: Shop, lace: str) -> None:
    asked = await ask(shop, lace)
    other = shop.products["dress"]["slug"]
    await ok(
        shop.seller.post(
            f"{API}/seller/availability-requests/{asked['id']}/decline",
            json={"reason": "Sold out at the market", "alternative_slug": other},
        )
    )
    [card] = await cards(shop.buyer, asked["conversation_id"], "request")
    assert card["status"] == "declined" and card["alternative"]["slug"] == other

    second = await ask(shop, lace)
    assert await jobs.remind_requests() == 0  # too early
    async with SessionLocal() as s:  # now past halfway, with an hour left
        row = await s.get(PurchaseRequest, UUID(second["id"]))
        row.created_at = datetime.now(UTC) - timedelta(hours=23)
        row.respond_by = datetime.now(UTC) + timedelta(hours=1)
        await s.commit()
    assert await jobs.remind_requests() == 1 and await jobs.remind_requests() == 0
    await age(PurchaseRequest, "respond_by", 3)
    assert await jobs.expire_requests() == 1
    assert (await cards(shop.buyer, asked["conversation_id"], "request"))[-1]["status"] == (
        "expired"
    )

    await ok(shop.seller.post(f"{API}/conversations/{asked['conversation_id']}/block"))
    await refused(
        shop.buyer.post(f"{API}/availability-requests", json={"variant_id": lace, "quantity": 1}),
        403,
    )


async def test_requests_must_make_sense(shop: Shop, lace: str) -> None:
    dress = shop.variant("dress")
    for body, status, text in [
        ({"variant_id": dress, "quantity": 1}, 422, "add it to your cart"),
        ({"variant_id": dress, "quantity": 9, "instalments": True}, 409, "Only 3 left"),
    ]:
        await refused(shop.buyer.post(f"{API}/availability-requests", json=body), status, text)
    await refused(
        shop.seller.post(f"{API}/availability-requests", json={"variant_id": lace, "quantity": 1}),
        409,
        "your own",
    )


# ---------- offers ----------


async def test_offer_rules_and_hidden_floor(shop: Shop, lace: str) -> None:
    await refused(offer(shop.buyer, shop.variant("dress"), 1_000_000), 409, "negotiable")
    await refused(offer(shop.buyer, lace, PRICE + 1), 422, "above")
    await refused(offer(shop.buyer, lace, PRICE), 422, "listed price")

    low = await ok(offer(shop.buyer, lace, 5_000_000), 201)
    assert low["status"] == "auto_declined"
    assert await ok(shop.seller.get(f"{API}/seller/requests")) == []
    page = await ok(shop.buyer.get(f"{API}/conversations/{low['conversation_id']}/messages"))
    assert "7000000" not in str(page) and "min_offer" not in str(page)

    waiting = await ok(offer(shop.buyer, lace, 7_500_000), 201)
    await refused(offer(shop.buyer, lace, 8_000_000), 409, "waiting for an answer")
    await refused(
        shop.buyer.post(f"{API}/offers/{waiting['id']}/accept", json={}), 409, "your offer"
    )
    await refused(shop.seller.post(f"{API}/offers/{waiting['id']}/withdraw"), 409, "who made")
    assert (await shop.seller2.post(f"{API}/offers/{waiting['id']}/decline")).status_code == 404
    await ok(shop.buyer.post(f"{API}/offers/{waiting['id']}/withdraw"))
    await refused(
        shop.seller.post(f"{API}/offers/{waiting['id']}/accept", json={}), 409, "answered"
    )
    # Probing for the floor is cut off.
    for amount in (5_100_000, 5_200_000):
        await ok(offer(shop.buyer, lace, amount), 201)
    await refused(offer(shop.buyer, lace, 5_300_000), 429, "tomorrow")


async def test_offer_rounds_are_capped_and_offers_expire(shop: Shop, lace: str) -> None:
    current = await ok(offer(shop.buyer, lace, 7_100_000), 201)
    for turn in range(4):
        client = shop.seller if turn % 2 == 0 else shop.buyer
        amount = 9_500_000 - turn * 100_000 if turn % 2 == 0 else 7_200_000 + turn * 100_000
        current = await ok(
            client.post(f"{API}/offers/{current['id']}/counter", json={"amount": amount}), 201
        )
    await refused(
        shop.seller.post(f"{API}/offers/{current['id']}/counter", json={"amount": 9_000_000}),
        409,
        "last round",
    )
    await age(Offer, "expires_at", 2)
    await refused(shop.seller.post(f"{API}/offers/{current['id']}/accept", json={}), 409, "expired")
    assert await jobs.expire_offers() == 1
    assert (await ok(offer(shop.buyer, lace, 8_000_000), 201))["status"] == "open"


async def test_simultaneous_accepts_make_one_quote(shop: Shop, lace: str) -> None:
    first = await ok(offer(shop.buyer, lace, 8_000_000), 201)
    results = await asyncio.gather(
        *(shop.seller.post(f"{API}/offers/{first['id']}/accept", json={}) for _ in range(4))
    )
    assert sorted(r.status_code for r in results) == [200, 409, 409, 409]
    assert len(await rows(Quote)) == 1


# ---------- quotes and stock ----------


async def instalment_quote(shop: Shop, quantity: int = 2) -> str:
    """The seller agrees to instalments on an in-stock dress."""
    asked = await ask(shop, shop.variant("dress"), quantity, instalments=True)
    done = await confirm(shop, asked["id"], 1_500_000, instalments=True)
    return done["quote_id"]


async def test_quote_holds_stock_until_it_ends(shop: Shop) -> None:
    dress = shop.variant("dress")
    quote_id = await instalment_quote(shop, 2)
    assert await stock(dress) == 1
    res = await shop.buyer.post(f"{API}/quotes/{quote_id}/cancel")
    assert res.json()["status"] == "cancelled" and await stock(dress) == 3

    quote_id = await instalment_quote(shop, 3)
    await age(Quote, "expires_at", 2)
    assert (await quote(shop.buyer, quote_id))["status"] == "expired"
    res = await pay_quote(shop, quote_id)
    assert res.status_code == 409
    assert await jobs.expire_quotes() == 1 and await jobs.expire_quotes() == 0
    assert await stock(dress) == 3


async def test_unpaid_quote_order_hands_the_stock_back_to_the_quote(
    shop: Shop, gateway: FakeGateway
) -> None:
    dress = shop.variant("dress")
    quote_id = await instalment_quote(shop, 2)
    order_id, _ = await start_order(shop, quote_id)
    assert await stock(dress) == 1  # still just the quote's hold
    assert (await pay_quote(shop, quote_id)).status_code == 409
    # A normal cart checkout doesn't disturb it, and can't take the held units.
    await refused(
        shop.buyer.put(f"{API}/cart/items", json={"variant_id": dress, "quantity": 2}),
        409,
        "Only 1 left",
    )
    cart_order, _ = await place(shop, {dress: 1})
    assert (await order(shop, order_id))["status"] == "pending_payment"
    assert await stock(dress) == 0
    await ok(shop.buyer.post(f"{API}/me/orders/{cart_order}/cancel"))

    await ok(shop.buyer.post(f"{API}/me/orders/{order_id}/cancel"))
    assert (await quote(shop.buyer, quote_id))["status"] == "active" and await stock(dress) == 1
    paid_id, reference = await start_order(shop, quote_id)
    await pay(shop, gateway, reference)
    assert (await quote(shop.buyer, quote_id))["status"] == "used" and await stock(dress) == 1
    assert (await part(shop, paid_id))["status"] == "paid"


async def test_payment_after_the_quote_order_expired(shop: Shop, gateway: FakeGateway) -> None:
    dress = shop.variant("dress")
    quote_id = await instalment_quote(shop, 2)
    order_id, reference = await start_order(shop, quote_id)
    await age(Order, "expires_at", 1)
    await jobs.expire_unpaid_orders()
    assert (await quote(shop.buyer, quote_id))["status"] == "active"
    await pay(shop, gateway, reference)  # the money turns up anyway
    assert (await order(shop, order_id))["status"] == "paid"
    assert (await quote(shop.buyer, quote_id))["status"] == "used" and await stock(dress) == 1


async def test_two_checkouts_of_one_quote(shop: Shop) -> None:
    quote_id = await instalment_quote(shop, 1)
    results = await asyncio.gather(pay_quote(shop, quote_id), pay_quote(shop, quote_id))
    assert sorted(r.status_code for r in results) == [201, 409]
    assert len(await rows(Order)) == 1


async def test_checkout_terms_are_checked(shop: Shop, lace: str) -> None:
    await set_fee(shop, 10)
    asked = await ask(shop, lace)
    quote_id = (await confirm(shop, asked["id"]))["quote_id"]
    base = {"address_id": shop.address_id, "expected_total": PRICE}
    url = f"{API}/quotes/{quote_id}/checkout"
    await refused(
        shop.buyer.post(url, json=base | {"first_percent": 60, "expected_fee": 0}),
        409,
        "approved instalments",
    )
    await refused(shop.buyer.post(url, json=base | {"expected_total": 1}), 409, "total changed")
    await refused(shop.buyer.post(url, json=base | {"first_percent": 50}), 422)
    assert (await shop.seller.post(url, json=base)).status_code in (404, 422)

    quote_id = await instalment_quote(shop, 1)
    url = f"{API}/quotes/{quote_id}/checkout"
    await refused(
        shop.buyer.post(
            url, json=base | {"expected_total": 1_500_000, "first_percent": 60, "expected_fee": 1}
        ),
        409,
        "fee changed",
    )


async def test_cancellation_fee_is_capped(shop: Shop) -> None:
    await refused(
        shop.seller.put(f"{API}/seller/policies", json={"cancellation_fee_pct": 15}), 422, "10%"
    )
    await set_fee(shop, 10)
    settings = await ok(shop.admin.get(f"{API}/admin/settings"))
    await ok(
        shop.admin.put(f"{API}/admin/settings", json=settings | {"max_cancellation_fee_pct": 4})
    )
    policies = await ok(shop.seller.get(f"{API}/seller/policies"))
    assert policies["cancellation_fee_pct"] == 10 and policies["applied_fee_pct"] == 4


# ---------- instalments ----------


async def part_paid(shop: Shop, gateway: FakeGateway, quantity: int = 2) -> str:
    """₦30,000 of dresses, 60% paid, 5% commission, 10% cancellation fee."""
    await set_commission(shop, 5)
    await set_fee(shop, 10)
    await add_account(shop.seller)
    order_id, reference = await start_order(shop, await instalment_quote(shop, quantity), 60)
    await pay(shop, gateway, reference)
    return order_id


async def test_missed_balance_refunds_less_the_fee(shop: Shop, gateway: FakeGateway) -> None:
    dress = shop.variant("dress")
    order_id = await part_paid(shop, gateway)
    so = await part(shop, order_id)
    assert so["plan"]["fee_amount"] == 300_000 and await stock(dress) == 1
    outbox.clear()

    await age(PaymentPlan, "due_at", 11)  # due in 3 days
    assert await jobs.instalment_reminders() == 1 and await jobs.instalment_reminders() == 0
    await age(PaymentPlan, "due_at", 3)  # due now
    assert await jobs.instalment_reminders() == 1
    assert await jobs.default_instalments() == 0  # still within the grace period
    await age(PaymentPlan, "due_at", 3)
    # A balance page opened before the deadline, paid after the order was cancelled.
    late = await ok(shop.buyer.post(f"{API}/me/orders/{order_id}/pay-balance"))
    assert await jobs.default_instalments() == 1 and await jobs.default_instalments() == 0

    so = await part(shop, order_id)
    assert so["status"] == "cancelled" and so["plan"]["status"] == "defaulted"
    assert await stock(dress) == 3
    await settle(shop, gateway)
    assert [(r.amount, r.status.value) for r in await rows(Refund)] == [(1_500_000, "processed")]
    # The seller keeps the ₦3,000 fee, less 5% commission on the fee only.
    assert await payouts_for(order_id) == {"fee": ("success", 285_000)}
    assert await ledger(so["id"]) == {
        "sale": 1_800_000,
        "commission": -90_000,
        "refund": -1_500_000,
        "commission_reversal": 75_000,
        "payout": -285_000,
    }
    summary = await ok(shop.seller.get(f"{API}/seller/payouts"))
    assert summary["rows"][0]["net"] == 285_000 and summary["held"] == 0

    await pay(shop, gateway, late["payment_url"].rsplit("/", 1)[1])
    await settle(shop, gateway)
    assert sorted(r.amount for r in await rows(Refund)) == [1_200_000, 1_500_000]


async def test_balance_paid_in_time_is_not_defaulted(shop: Shop, gateway: FakeGateway) -> None:
    order_id = await part_paid(shop, gateway)
    res = await ok(shop.buyer.post(f"{API}/me/orders/{order_id}/pay-balance"))
    gateway.complete_payment(res["payment_url"].rsplit("/", 1)[1])  # webhook never arrives
    await age(PaymentPlan, "due_at", 30)
    assert await jobs.default_instalments() == 0
    assert (await part(shop, order_id))["plan"]["status"] == "paid"
    await refused(shop.buyer.post(f"{API}/me/orders/{order_id}/pay-balance"), 409, "no balance")


async def test_buyer_giving_up_pays_the_fee_seller_cancel_does_not(
    shop: Shop, gateway: FakeGateway
) -> None:
    order_id = await part_paid(shop, gateway)
    so = (await part(shop, order_id))["id"]
    await ok(shop.buyer.post(f"{API}/me/seller-orders/{so}/give-up"))
    await settle(shop, gateway)
    assert [r.amount for r in await rows(Refund)] == [1_500_000]


async def test_seller_cancel_returns_both_instalments(shop: Shop, gateway: FakeGateway) -> None:
    order_id = await part_paid(shop, gateway)
    await pay_balance(shop, gateway, order_id)
    so = (await part(shop, order_id))["id"]
    await ok(shop.seller.post(f"{API}/seller/orders/{so}/cancel", json={"reason": "Damaged"}))
    await settle(shop, gateway)
    assert sorted((r.amount, r.status.value) for r in await rows(Refund)) == [
        (1_200_000, "processed"),
        (1_800_000, "processed"),
    ]
    book = await ledger(so)
    assert sum(book.values()) == 0
    charged = {p.id: p.amount for p in await rows(Payment)}
    assert all(r.amount <= charged[r.payment_id] for r in await rows(Refund))
    assert (await part(shop, order_id))["refund_status"] == "processed"


# ---------- pre-orders and early release ----------


async def paid_preorder(shop: Shop, gateway: FakeGateway, variant: str) -> str:
    asked = await ask(shop, variant)
    quote_id = (await confirm(shop, asked["id"]))["quote_id"]
    order_id, reference = await start_order(shop, quote_id)
    await pay(shop, gateway, reference)
    return order_id


async def test_overdue_preorder_can_be_cancelled_for_free(
    shop: Shop, gateway: FakeGateway, lace: str
) -> None:
    order_id = await paid_preorder(shop, gateway, lace)
    so = await part(shop, order_id)
    assert so["actions"] == []  # paid pre-orders can't just be cancelled
    await refused(shop.buyer.post(f"{API}/me/seller-orders/{so['id']}/cancel"), 409)
    await refused(shop.buyer.post(f"{API}/me/seller-orders/{so['id']}/cancel-late"), 409)
    await age(SellerOrder, "source_by", 9)
    assert (await part(shop, order_id))["actions"] == ["cancel_late"]
    await ok(shop.buyer.post(f"{API}/me/seller-orders/{so['id']}/cancel-late"))
    await settle(shop, gateway)
    assert [r.amount for r in await rows(Refund)] == [PRICE]


async def test_no_default_fee_while_the_seller_is_late_too(
    shop: Shop, gateway: FakeGateway, lace: str
) -> None:
    await set_fee(shop, 10)
    asked = await ask(shop, lace, instalments=True)
    quote_id = (await confirm(shop, asked["id"], instalments=True))["quote_id"]
    order_id, reference = await start_order(shop, quote_id, 70)
    await pay(shop, gateway, reference)
    await age(PaymentPlan, "due_at", 30)
    await age(SellerOrder, "source_by", 30)
    assert await jobs.default_instalments() == 0
    so = await part(shop, order_id)
    assert so["actions"] == ["pay_balance", "cancel_late"]
    await ok(shop.buyer.post(f"{API}/me/seller-orders/{so['id']}/cancel-late"))
    await settle(shop, gateway)
    assert [r.amount for r in await rows(Refund)] == [7_000_000]


async def test_manual_payouts_pay_the_seller_in_two_parts_by_hand(
    shop: Shop, gateway: FakeGateway, lace: str
) -> None:
    await set_commission(shop, 5)
    await ok(shop.admin.put(f"{API}/admin/pilot", json={"manual_payouts": True}))
    await shop.seller.put(
        f"{API}/seller/payout-account",
        json={"bank_code": "058", "account_number": "0123456789", "password": PASSWORD},
    )
    outbox.clear()
    order_id = await paid_preorder(shop, gateway, lace)
    await jobs.process_payouts()
    # The buyer has paid: the first part is due now, before the seller has bought anything.
    first = await payouts_for(order_id)
    assert list(first) == ["early"] and first["early"][0] == "awaiting_manual"
    first_amount = first["early"][1]
    [mail] = [m for m in outbox if "Pay the first" in m["Subject"]]
    assert mail["To"] == "admin@cartopia.ng" and "0123456789" in mail.get_content()
    [row] = await ok(shop.admin.get(f"{API}/admin/manual-payouts"))
    await ok(shop.admin.post(f"{API}/admin/payouts/{row['id']}/mark-paid", json={}))
    assert first_amount == (PRICE - PRICE * 5 // 100) * 80 // 100  # the default is 80%
    so = await part(shop, order_id)
    await ok(shop.seller.post(f"{API}/seller/orders/{so['id']}/sourced"))  # no second first-part
    assert list(await payouts_for(order_id)) == ["early"]
    assert not gateway.transfers  # nothing went through Paystack

    await deliver(shop, order_id)
    outbox.clear()
    await jobs.complete_orders()  # the buyer has had it a day: not yet
    assert list(await payouts_for(order_id)) == ["early"]
    await age(SellerOrder, "delivered_at", 2)
    await jobs.complete_orders()
    await jobs.process_payouts()
    final = await payouts_for(order_id)
    assert final["final"][0] == "awaiting_manual" and final["final"][1] > 0
    [mail] = [m for m in outbox if "Pay the remaining" in m["Subject"]]
    assert "0123456789" in mail.get_content()
    waiting = [
        r for r in await ok(shop.admin.get(f"{API}/admin/manual-payouts")) if not r["paid_at"]
    ]
    assert [r["amount"] for r in waiting] == [final["final"][1]]
    net = PRICE - PRICE * 5 // 100
    assert (first_amount, final["final"][1]) == (net * 80 // 100, net - net * 80 // 100)


async def test_the_up_front_share_can_be_set_for_one_seller(
    shop: Shop, gateway: FakeGateway, lace: str
) -> None:
    await set_commission(shop, 5)
    await ok(shop.admin.put(f"{API}/admin/pilot", json={"manual_payouts": True}))
    seller_id = (await ok(shop.seller.get(f"{API}/sellers/me")))["id"]
    url = f"{API}/admin/sellers/{seller_id}/initial-payout"
    assert (await shop.seller.put(url, json={"percent": 10})).status_code == 403
    assert (await shop.admin.put(url, json={"percent": 101})).status_code == 422
    assert (await ok(shop.admin.put(url, json={"percent": 50})))["initial_payout_pct"] == 50
    await shop.seller.put(
        f"{API}/seller/payout-account",
        json={"bank_code": "058", "account_number": "0123456789", "password": PASSWORD},
    )
    order_id = await paid_preorder(shop, gateway, lace)
    await jobs.process_payouts()
    net = PRICE - PRICE * 5 // 100
    assert (await payouts_for(order_id))["early"] == ("awaiting_manual", net // 2)
    # Back to the platform default.
    assert (await ok(shop.admin.put(url, json={"percent": None})))["initial_payout_pct"] is None


async def test_the_seller_decides_availability_price_and_two_part_payment_separately(
    shop: Shop, lace: str
) -> None:
    offered = 8_000_000  # the buyer's price; the listing is PRICE and the floor is 7,000,000

    async def request() -> dict:
        return await ask(shop, lace, instalments=True, offered_price=offered)

    async def reply_card(asked: dict) -> dict:
        page = await ok(shop.buyer.get(f"{API}/conversations/{asked['conversation_id']}/messages"))
        return next(
            m["card"] for m in page["items"] if m["card"] and m["card"]["id"] == asked["id"]
        )

    # 1. Available, but not at that price, and no paying in two parts.
    asked = await request()
    done = await confirm(shop, asked["id"], price=9_000_000, instalments=False)
    q = await quote(shop.buyer, done["quote_id"])
    assert q["unit_price"] == 9_000_000 and q["instalments"] is None
    note = (await reply_card(asked))["note"]
    assert "wasn't accepted" in note and "isn't available" in note
    await ok(shop.buyer.post(f"{API}/quotes/{done['quote_id']}/cancel"))

    # 2. Available at their price, but no paying in two parts.
    asked = await request()
    done = await confirm(shop, asked["id"], price=offered)
    assert (await quote(shop.buyer, done["quote_id"]))["instalments"] is None
    note = (await reply_card(asked))["note"]
    assert "price was accepted" in note and "isn't available" in note
    await ok(shop.buyer.post(f"{API}/quotes/{done['quote_id']}/cancel"))

    # 3. Available and paying in two parts allowed, with at least 75% first, but not at that price.
    asked = await request()
    done = await confirm(shop, asked["id"], price=9_000_000, instalments=True, min_first_percent=75)
    q = await quote(shop.buyer, done["quote_id"])
    assert q["unit_price"] == 9_000_000
    assert (q["instalments"]["min_percent"], q["instalments"]["max_percent"]) == (75, 90)
    note = (await reply_card(asked))["note"]
    assert "wasn't accepted" in note and "at least 75% first" in note
    # The buyer can't pay less than the seller's minimum first payment.
    assert (await pay_quote(shop, done["quote_id"], 70)).status_code == 422
    order_id, _ = await start_order(shop, done["quote_id"], 75)
    await ok(shop.buyer.post(f"{API}/me/orders/{order_id}/cancel"))
    await ok(shop.buyer.post(f"{API}/quotes/{done['quote_id']}/cancel"))

    # 4. Not available.
    asked = await request()
    await ok(
        shop.seller.post(
            f"{API}/seller/availability-requests/{asked['id']}/decline",
            json={"reason": "Sold out"},
        )
    )
    assert (await reply_card(asked))["status"] == "declined"


async def test_the_buyer_can_pay_any_first_amount_within_the_sellers_range(shop: Shop) -> None:
    asked = await ask(shop, shop.variant("dress"), 2, instalments=True)
    done = await confirm(shop, asked["id"], 1_500_000, instalments=True, min_first_percent=70)
    q = await quote(shop.buyer, done["quote_id"])
    total = q["total"]  # 3,000,000 kobo
    assert (q["instalments"]["min_percent"], q["instalments"]["max_percent"]) == (70, 90)

    async def pay(**first):
        return await shop.buyer.post(
            f"{API}/quotes/{done['quote_id']}/checkout",
            json={
                "address_id": shop.address_id,
                "expected_total": total,
                "expected_fee": q["instalments"]["fee_amount"],
                **first,
            },
        )

    # Below the 70% minimum, above the 90% maximum, and a mix of both ways of saying it.
    for amount in (total * 70 // 100 - 1, total * 90 // 100 + 1):
        res = await pay(first_amount=amount)
        assert res.status_code == 422 and "Pay between" in res.text, amount
    assert (await pay(first_percent=75, first_amount=2_300_000)).status_code == 422
    # An amount that isn't a round percentage is fine.
    res = await pay(first_amount=2_345_678)
    assert res.status_code == 201, res.text
    order = await ok(shop.buyer.get(f"{API}/me/orders/{res.json()['order_id']}"))
    plan = order["seller_orders"][0]["plan"]
    assert (plan["first_amount"], plan["balance_amount"]) == (2_345_678, total - 2_345_678)


async def test_a_seller_can_counter_an_offer_with_their_own_first_payment(
    shop: Shop, lace: str
) -> None:
    await set_commission(shop, 5)
    await set_fee(shop, 8)
    sent = await ok(offer(shop.buyer, lace, 8_000_000, instalments=True), 201)
    countered = await ok(
        shop.seller.post(
            f"{API}/offers/{sent['id']}/counter",
            json={"amount": 9_000_000, "instalments": True, "min_first_percent": 80},
        ),
        201,
    )
    card = (await cards(shop.buyer, sent["conversation_id"], "offer"))[-1]
    assert card["min_first_percent"] == 80
    accepted = await ok(shop.buyer.post(f"{API}/offers/{countered['id']}/accept", json={}))
    q = await quote(shop.buyer, accepted["quote_id"])
    assert (q["instalments"]["min_percent"], q["instalments"]["max_percent"]) == (80, 90)
    assert (await pay_quote(shop, accepted["quote_id"], 60)).status_code == 422
    assert (await pay_quote(shop, accepted["quote_id"], 80)).status_code == 201


async def test_default_after_early_release_leaves_the_seller_owing(
    shop: Shop, gateway: FakeGateway, lace: str
) -> None:
    await set_commission(shop, 5)
    await set_fee(shop, 8)
    await add_account(shop.seller)
    asked = await ask(shop, lace, instalments=True)
    done = await confirm(shop, asked["id"], 6_000_000, instalments=True)
    order_id, reference = await start_order(shop, done["quote_id"], 60)
    await pay(shop, gateway, reference)
    so = (await part(shop, order_id))["id"]
    await ok(shop.seller.post(f"{API}/seller/orders/{so}/sourced"))
    await settle(shop, gateway)
    await age(PaymentPlan, "due_at", 30)
    assert await jobs.default_instalments() == 1
    await settle(shop, gateway)
    # ₦17,100 went out early; the seller's ₦4,800 fee (less commission) only offsets part of it.
    summary = await ok(shop.seller.get(f"{API}/seller/payouts"))
    assert (summary["paid"], summary["owed"]) == (1_710_000, 1_254_000)
    assert await payouts_for(order_id) == {"early": ("success", 1_710_000)}


async def test_refund_after_early_release_is_recovered_from_the_next_payout(
    shop: Shop, gateway: FakeGateway, lace: str
) -> None:
    await set_commission(shop, 10)
    await add_account(shop.seller)
    order_id = await paid_preorder(shop, gateway, lace)
    so = (await part(shop, order_id))["id"]
    await ok(shop.seller.post(f"{API}/seller/orders/{so}/sourced"))
    await settle(shop, gateway)
    await ok(shop.seller.post(f"{API}/seller/orders/{so}/cancel", json={"reason": "Torn fabric"}))
    await settle(shop, gateway)
    assert [r.amount for r in await rows(Refund)] == [PRICE]  # the buyer gets everything
    summary = await ok(shop.seller.get(f"{API}/seller/payouts"))
    assert summary["owed"] == 4_500_000 and summary["held"] == 0

    next_id, reference = await place(shop, {shop.variant("dress"): 3})  # ₦45,000
    await pay(shop, gateway, reference)
    await deliver(shop, next_id)
    await age(SellerOrder, "delivered_at", 8)
    await jobs.complete_orders()
    await settle(shop, gateway)
    # ₦45,000 less 10% = ₦40,500, all of it going to repay the ₦45,000 owed.
    assert await payouts_for(next_id) == {"final": ("success", 0)}
    summary = await ok(shop.seller.get(f"{API}/seller/payouts"))
    assert summary["owed"] == 450_000 and summary["paid"] == 4_500_000
    assert sum(t["amount"] for t in gateway.transfers.values()) == 4_500_000
    assert sum((await ledger(so)).values()) == -450_000


async def test_unsent_early_release_is_voided_by_a_refund(
    shop: Shop, gateway: FakeGateway, lace: str
) -> None:
    await add_account(shop.seller)
    order_id = await paid_preorder(shop, gateway, lace)
    so = (await part(shop, order_id))["id"]
    await ok(shop.seller.post(f"{API}/seller/orders/{so}/sourced"))
    await ok(shop.seller.post(f"{API}/seller/orders/{so}/cancel", json={"reason": "Wrong item"}))
    await settle(shop, gateway)
    assert await payouts_for(order_id) == {"early": ("cancelled", 5_000_000)}
    assert gateway.transfers == {} and sum((await ledger(so)).values()) == 0


async def test_early_release_can_be_switched_off(
    shop: Shop, gateway: FakeGateway, lace: str
) -> None:
    settings = await ok(shop.admin.get(f"{API}/admin/settings"))
    await ok(shop.admin.put(f"{API}/admin/settings", json=settings | {"early_release_pct": 0}))
    order_id = await paid_preorder(shop, gateway, lace)
    so = (await part(shop, order_id))["id"]
    await ok(shop.seller.post(f"{API}/seller/orders/{so}/sourced"))
    assert await payouts_for(order_id) == {}


# ---------- negotiable pre-orders: ask with a price, and haggle over the confirmed one ----------


async def test_one_request_asks_availability_and_names_a_price(shop: Shop, lace: str) -> None:
    asked = await ask(shop, lace, 2, offered_price=8_000_000)
    [waiting] = await ok(shop.seller.get(f"{API}/seller/requests"))
    assert waiting["kind"] == "request" and waiting["card"]["offered_price"] == 8_000_000

    done = await confirm(shop, asked["id"], price=8_000_000, lead_time_days=9)
    q = await quote(shop.buyer, done["quote_id"])
    assert (q["total"], q["preorder"], q["lead_time_days"]) == (16_000_000, True, 9)


async def test_a_low_price_still_asks_about_availability_but_probing_is_limited(
    shop: Shop, lace: str
) -> None:
    for attempt in range(3):
        asked = await ask(shop, lace, offered_price=5_000_000 + attempt)
        [waiting] = await ok(shop.seller.get(f"{API}/seller/requests"))
        assert waiting["kind"] == "request" and waiting["card"]["offered_price"] is None
        [*_, declined] = await cards(shop.buyer, asked["conversation_id"], "offer")
        assert declined["status"] == "auto_declined"
        await ok(shop.buyer.post(f"{API}/availability-requests/{asked['id']}/cancel"))
    body = {"variant_id": lace, "quantity": 1, "offered_price": 5_100_000}
    await refused(shop.buyer.post(f"{API}/availability-requests", json=body), 429, "tomorrow")
    page = await ok(shop.buyer.get(f"{API}/conversations/{asked['conversation_id']}/messages"))
    assert "7000000" not in str(page)  # the floor stays hidden


async def test_a_price_with_a_request_must_make_sense(shop: Shop, lace: str) -> None:
    for variant, price, extra, status, text in [
        (lace, PRICE + 1, {}, 422, "above"),
        (shop.variant("dress"), 1_000_000, {"instalments": True}, 422, "offer"),
    ]:
        body = {"variant_id": variant, "quantity": 1, "offered_price": price, **extra}
        await refused(shop.buyer.post(f"{API}/availability-requests", json=body), status, text)
    # The listed price is just a plain request.
    await ask(shop, lace, offered_price=PRICE)
    [waiting] = await ok(shop.seller.get(f"{API}/seller/requests"))
    assert waiting["card"]["offered_price"] is None


async def test_offer_on_the_confirmed_price_and_keep_the_lead_time(shop: Shop, lace: str) -> None:
    asked = await ask(shop, lace)
    # Prices moved: the seller confirms above the listing.
    done = await confirm(shop, asked["id"], price=11_000_000, lead_time_days=12)
    [card] = await cards(shop.buyer, asked["conversation_id"], "quote")
    assert card["can_offer"] and card["variant_id"] == lace

    await refused(offer(shop.buyer, lace, 11_000_000), 422, "seller's price")
    await refused(offer(shop.buyer, lace, 11_500_000), 422, "above")
    mine = await ok(offer(shop.buyer, lace, 9_000_000), 201)
    # The confirmed price stays payable while the offer waits, and caps counter-offers.
    assert (await quote(shop.buyer, done["quote_id"]))["status"] == "active"
    await refused(
        shop.seller.post(f"{API}/offers/{mine['id']}/counter", json={"amount": 11_500_000}),
        422,
        "above",
    )
    countered = await ok(
        shop.seller.post(f"{API}/offers/{mine['id']}/counter", json={"amount": 10_500_000}), 201
    )
    agreed = await ok(shop.buyer.post(f"{API}/offers/{countered['id']}/accept", json={}))
    q = await quote(shop.buyer, agreed["quote_id"])
    assert (q["total"], q["lead_time_days"], q["source"]) == (10_500_000, 12, "offer")
    assert (await quote(shop.buyer, done["quote_id"]))["status"] == "cancelled"
    # An agreed offer isn't haggled over again.
    await refused(offer(shop.buyer, lace, 8_000_000), 409, "locked price")
    assert not (await cards(shop.buyer, asked["conversation_id"], "quote"))[-1]["can_offer"]


async def test_a_refused_offer_leaves_the_confirmed_price(shop: Shop, lace: str) -> None:
    asked = await ask(shop, lace)
    done = await confirm(shop, asked["id"])
    mine = await ok(offer(shop.buyer, lace, 8_000_000), 201)
    await ok(shop.seller.post(f"{API}/offers/{mine['id']}/decline"))
    assert (await quote(shop.buyer, done["quote_id"]))["status"] == "active"


async def test_paying_withdraws_the_offer_still_waiting(shop: Shop, lace: str) -> None:
    asked = await ask(shop, lace)
    done = await confirm(shop, asked["id"])
    mine = await ok(offer(shop.buyer, lace, 8_000_000), 201)
    await start_order(shop, done["quote_id"])
    [card] = await cards(shop.buyer, asked["conversation_id"], "offer")
    assert card["status"] == "withdrawn"
    await refused(shop.seller.post(f"{API}/offers/{mine['id']}/accept", json={}), 409, "answered")
    await refused(offer(shop.buyer, lace, 8_000_000), 409, "locked price")


async def test_a_request_and_an_offer_do_not_compete(shop: Shop, lace: str) -> None:
    asked = await ask(shop, lace)
    await refused(offer(shop.buyer, lace, 8_000_000), 409, "waiting for a reply")
    await ok(shop.buyer.post(f"{API}/availability-requests/{asked['id']}/cancel"))
    await ok(offer(shop.buyer, lace, 8_000_000), 201)
    body = {"variant_id": lace, "quantity": 1}
    await refused(shop.buyer.post(f"{API}/availability-requests", json=body), 409, "Your offer")
