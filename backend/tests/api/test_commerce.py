"""Cart to payout, against the local fake payment gateway over real HTTP."""

import asyncio
import json
import threading
from datetime import timedelta
from uuid import UUID

import pytest
from httpx import AsyncClient
from pydantic import ValidationError
from sqlalchemy import func, select, update

from app.core.config import FAKE_PAYSTACK_KEY, Settings, settings
from app.db.session import SessionLocal
from app.models import (
    AuditLog,
    LedgerEntry,
    Order,
    Payout,
    ProductVariant,
    Refund,
    SellerOrder,
)
from app.services import jobs
from app.services.email_service import outbox
from scripts.fake_paystack import FakeGateway
from tests.api.test_catalogue import leaf_category_id, make_seller
from tests.api.test_marketplace import publish
from tests.conftest import PASSWORD, ClientFactory, register

ADDRESS = {
    "full_name": "Bisi Adeyemi",
    "phone": "08031234567",
    "state": "Lagos",
    "city": "Yaba",
    "street": "14 Herbert Macaulay Way",
}
API = "/api/v1"


@pytest.fixture
def gateway(monkeypatch):
    fake = FakeGateway(secret=FAKE_PAYSTACK_KEY, public_url="http://pay.test")
    server = fake.server("127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(settings, "paystack_secret_key", FAKE_PAYSTACK_KEY)
    monkeypatch.setattr(settings, "paystack_base_url", f"http://127.0.0.1:{server.server_port}")
    yield fake
    server.shutdown()


class Shop:
    """Two stores, one buyer with an address."""

    def __init__(self, client, other, buyer, admin):
        self.seller, self.seller2, self.buyer, self.admin = client, other, buyer, admin
        self.products: dict[str, dict] = {}
        self.address_id = ""

    def variant(self, name: str, i: int = 0) -> str:
        return self.products[name]["variants"][i]["id"]


@pytest.fixture
async def shop(
    client: AsyncClient, make_client: ClientFactory, admin_client: AsyncClient, gateway
) -> Shop:
    await make_seller(client, email="ada@example.com")
    other = await make_client()
    await make_seller(other, email="emeka@example.com")
    buyer = await make_client()
    await register(buyer, email="bisi@example.com")
    s = Shop(client, other, buyer, admin_client)
    s.products["dress"] = await publish(client)  # S/M/L, N15,000, 3 each
    s.products["phone"] = await publish(
        other,
        title="Used phone",
        category_id=await leaf_category_id("smartphones"),
        description="Clean used phone with a healthy battery.",
        options=[],
        variants=[{"price": 10_000_000, "stock_quantity": 2}],
    )
    res = await buyer.post(f"{API}/me/addresses", json=ADDRESS)
    assert res.status_code == 201, res.text
    s.address_id = res.json()["id"]
    return s


async def add(client: AsyncClient, variant_id: str, quantity: int = 1, **extra):
    return await client.put(
        f"{API}/cart/items", json={"variant_id": variant_id, "quantity": quantity, **extra}
    )


async def cart(client: AsyncClient, **params) -> dict:
    return (await client.get(f"{API}/cart", params=params)).json()


async def checkout(shop: Shop, store: str | None = None):
    view = await cart(shop.buyer, **({"store": store} if store else {}))
    return await shop.buyer.post(
        f"{API}/checkout",
        json={"address_id": shop.address_id, "expected_total": view["total"], "store_slug": store},
    )


async def place(shop: Shop, items: dict[str, int] | None = None) -> tuple[str, str]:
    """Add items and check out. Returns (order id, payment reference)."""
    for variant_id, qty in (items or {shop.variant("dress"): 2}).items():
        assert (await add(shop.buyer, variant_id, qty)).status_code == 200
    res = await checkout(shop)
    assert res.status_code == 201, res.text
    return res.json()["order_id"], res.json()["payment_url"].rsplit("/", 1)[1]


async def webhook(client: AsyncClient, gateway: FakeGateway, event: str, data: dict, sig=None):
    body = json.dumps({"event": event, "data": data}).encode()
    return await client.post(
        f"{API}/payments/webhook",
        content=body,
        headers={"x-paystack-signature": sig or gateway.sign(body)},
    )


async def pay(shop: Shop, gateway: FakeGateway, reference: str) -> None:
    gateway.complete_payment(reference)
    res = await webhook(shop.buyer, gateway, "charge.success", {"reference": reference})
    assert res.status_code == 200, res.text


async def order(shop: Shop, order_id: str) -> dict:
    return (await shop.buyer.get(f"{API}/me/orders/{order_id}")).json()


async def stock(variant_id: str) -> int:
    async with SessionLocal() as s:
        return await s.scalar(
            select(ProductVariant.stock_quantity).where(ProductVariant.id == UUID(variant_id))
        )


async def ledger(seller_order_id: str) -> dict[str, int]:
    async with SessionLocal() as s:
        rows = await s.execute(
            select(LedgerEntry.type, func.sum(LedgerEntry.amount))
            .where(LedgerEntry.seller_order_id == UUID(seller_order_id))
            .group_by(LedgerEntry.type)
        )
        return {t.value: int(v) for t, v in rows}


async def rows(model) -> list:
    async with SessionLocal() as s:
        return list(await s.scalars(select(model)))


async def age(model, column: str, days: int) -> None:
    col = getattr(model, column)
    async with SessionLocal() as s:
        await s.execute(
            update(model).where(col.is_not(None)).values({column: col - timedelta(days=days)})
        )
        await s.commit()


async def set_commission(shop: Shop, percent, scope="global", target_id=None, flat=0):
    res = await shop.admin.post(
        f"{API}/admin/commission-rules",
        json={"scope": scope, "target_id": target_id, "percent": percent, "flat_fee": flat},
    )
    assert res.status_code == 201, res.text
    return res.json()


async def add_account(client: AsyncClient, number: str = "0123456789"):
    return await client.put(
        f"{API}/seller/payout-account",
        json={"bank_code": "058", "account_number": number, "password": PASSWORD},
    )


async def delivered_order(shop: Shop, gateway: FakeGateway) -> tuple[str, str]:
    """A paid, shipped, buyer-confirmed order from the first store."""
    order_id, reference = await place(shop)
    await pay(shop, gateway, reference)
    so = (await order(shop, order_id))["seller_orders"][0]["id"]
    assert (await shop.seller.post(f"{API}/seller/orders/{so}/ship", json={})).status_code == 200
    res = await shop.buyer.post(f"{API}/me/seller-orders/{so}/confirm-received")
    assert res.status_code == 200, res.text
    return order_id, so


# ---------- cart ----------


async def test_cart_groups_by_store_and_scopes_to_one(shop: Shop) -> None:
    await add(shop.buyer, shop.variant("dress"), 2)
    await add(shop.buyer, shop.variant("phone"))
    view = await cart(shop.buyer)
    assert [g["seller"]["slug"] for g in view["groups"]] == ["store-ada", "store-emeka"]
    assert view["total"] == 2 * 1_500_000 + 10_000_000 and view["can_checkout"]
    one = await cart(shop.buyer, store="store-emeka")
    assert one["total"] == 10_000_000 and len(one["groups"]) == 1
    res = await shop.buyer.delete(f"{API}/cart/items/{shop.variant('phone')}")
    assert res.json()["total"] == 3_000_000


async def test_price_change_must_be_confirmed(shop: Shop) -> None:
    vid = shop.variant("dress")
    await add(shop.buyer, vid)
    await shop.seller.patch(f"{API}/seller/variants/{vid}/price", json={"price": 1_800_000})
    await add(shop.buyer, vid, 2)  # changing the quantity doesn't accept the new price
    view = await cart(shop.buyer)
    line = view["groups"][0]["lines"][0]
    assert (line["previous_price"], line["unit_price"]) == (1_500_000, 1_800_000)
    assert view["needs_price_confirmation"] and not view["can_checkout"]
    res = await checkout(shop)
    assert res.status_code == 409 and "prices changed" in res.json()["detail"]
    view = (await shop.buyer.post(f"{API}/cart/acknowledge")).json()
    assert view["can_checkout"] and view["total"] == 3_600_000


async def test_cart_rejects_unbuyable_items(shop: Shop, make_client: ClientFactory) -> None:
    pre = await publish(
        shop.seller,
        title="Lace to order",
        fulfilment_type="on_request",
        lead_time_days=4,
        options=[],
        variants=[{"price": 500_000}],
    )
    for client, vid, qty, message in [
        (shop.buyer, pre["variants"][0]["id"], 1, "Pre-order"),
        (shop.buyer, shop.variant("dress"), 4, "Only 3 left"),
        (shop.seller, shop.variant("dress"), 1, "your own"),
    ]:
        res = await add(client, vid, qty)
        assert res.status_code == 409 and message in res.json()["detail"], res.text
    # A visitor's browser cart is priced the same way, then merged at sign-in.
    visitor = await make_client()
    items = [
        {"variant_id": shop.variant("dress"), "quantity": 2, "price_seen": 1_400_000},
        {"variant_id": pre["variants"][0]["id"], "quantity": 1},
    ]
    view = (await visitor.post(f"{API}/cart/preview", json={"items": items})).json()
    assert view["needs_price_confirmation"] and view["total"] == 3_000_000
    merged = (await shop.buyer.post(f"{API}/cart/merge", json={"items": items})).json()
    assert merged["cart"]["item_count"] == 2 and "Pre-order" in merged["skipped"][0]
    again = (await shop.buyer.post(f"{API}/cart/merge", json={"items": items})).json()
    assert again["cart"]["item_count"] == 2  # merging twice doesn't double it


async def test_addresses_are_private_with_one_default(
    shop: Shop, make_client: ClientFactory
) -> None:
    second = (
        await shop.buyer.post(f"{API}/me/addresses", json={**ADDRESS, "is_default": True})
    ).json()
    listed = (await shop.buyer.get(f"{API}/me/addresses")).json()
    assert [a["is_default"] for a in listed] == [True, False] and listed[0]["id"] == second["id"]
    assert listed[0]["phone"] == "+2348031234567"
    other = await make_client()
    await register(other, email="x@example.com")
    assert (await other.delete(f"{API}/me/addresses/{second['id']}")).status_code == 404
    await add(other, shop.variant("dress"))
    res = await other.post(
        f"{API}/checkout", json={"address_id": second["id"], "expected_total": 1_500_000}
    )
    assert res.status_code == 422


# ---------- checkout and payment ----------


async def test_checkout_reserves_stock_and_snapshots_commission(shop: Shop) -> None:
    await set_commission(shop, 5)
    phones = await leaf_category_id("smartphones")
    await set_commission(shop, 8, "category", phones)
    order_id, _ = await place(shop, {shop.variant("dress"): 2, shop.variant("phone"): 1})
    assert await stock(shop.variant("dress")) == 1 and await stock(shop.variant("phone")) == 1
    body = await order(shop, order_id)
    assert body["status"] == "pending_payment" and len(body["seller_orders"]) == 2
    async with SessionLocal() as s:
        fees = dict(
            (await s.execute(select(SellerOrder.subtotal, SellerOrder.commission_total))).all()
        )
    assert fees == {3_000_000: 150_000, 10_000_000: 800_000}
    # A later rate change doesn't touch this order; a seller rule beats the category rule.
    await set_commission(shop, 20)
    me = (await shop.seller2.get(f"{API}/me")).json()
    await set_commission(shop, 1, "seller", me["seller"]["id"], flat=10_000)
    preview = await shop.seller2.get(
        f"{API}/seller/fee-preview", params={"price": 10_000_000, "category_id": phones}
    )
    assert preview.json()["commission"] == 110_000
    assert preview.json()["you_receive"] == 9_890_000
    async with SessionLocal() as s:
        assert await s.scalar(select(func.sum(SellerOrder.commission_total))) == 950_000
    # Unpaid orders are invisible to sellers.
    assert (await shop.seller.get(f"{API}/seller/orders")).json() == []


async def test_checkout_guards(shop: Shop, gateway: FakeGateway) -> None:
    res = await shop.buyer.post(
        f"{API}/checkout", json={"address_id": shop.address_id, "expected_total": 100}
    )
    assert res.status_code == 409 and "empty" in res.json()["detail"]
    await add(shop.buyer, shop.variant("dress"), 3)
    res = await shop.buyer.post(
        f"{API}/checkout", json={"address_id": shop.address_id, "expected_total": 1}
    )
    assert res.status_code == 409 and "Review the total" in res.json()["detail"]
    gateway.fail_next["/transaction/initialize"] = 500
    res = await checkout(shop)
    assert res.status_code == 502
    assert await stock(shop.variant("dress")) == 3  # released immediately
    first = await checkout(shop)
    second = await checkout(shop)  # replaces the first unpaid order instead of failing
    assert first.status_code == second.status_code == 201, second.text
    assert await stock(shop.variant("dress")) == 0
    assert (await order(shop, first.json()["order_id"]))["status"] == "cancelled"


async def test_someone_else_cannot_take_reserved_stock(
    shop: Shop, make_client: ClientFactory
) -> None:
    await place(shop, {shop.variant("dress"): 3})
    rival = await make_client()
    await register(rival, email="r@example.com")
    res = await add(rival, shop.variant("dress"))
    assert res.status_code == 409 and "Out of stock" in res.json()["detail"]


async def test_webhook_confirms_payment_once(shop: Shop, gateway: FakeGateway) -> None:
    await set_commission(shop, 5)
    order_id, reference = await place(shop)
    # Unsigned or forged events are refused.
    bad = await webhook(
        shop.buyer, gateway, "charge.success", {"reference": reference}, sig="0" * 128
    )
    assert bad.status_code == 401
    # A signed event for a payment the provider hasn't collected changes nothing.
    await webhook(shop.buyer, gateway, "charge.success", {"reference": reference})
    assert (await order(shop, order_id))["status"] == "pending_payment"

    await pay(shop, gateway, reference)
    await pay(shop, gateway, reference)  # redelivered
    body = await order(shop, order_id)
    assert body["status"] == "paid" and body["seller_orders"][0]["status"] == "paid"
    so = body["seller_orders"][0]["id"]
    assert await ledger(so) == {"sale": 3_000_000, "commission": -150_000}
    assert (await cart(shop.buyer))["item_count"] == 0
    assert len(await rows(Refund)) == 0
    [sale] = (await shop.seller.get(f"{API}/seller/orders")).json()
    assert sale["you_receive"] == 2_850_000 and sale["actions"] == ["process", "ship", "cancel"]
    assert sale["shipping_address"]["street"] == ADDRESS["street"]
    notes = (await shop.seller.get(f"{API}/me/notifications")).json()["items"]
    assert [n["title"] for n in notes] == [f"New order {sale['number']}"]
    status = (await shop.buyer.get(f"{API}/payments/{reference}")).json()
    assert (status["status"], status["order_status"]) == ("success", "paid")
    assert (await shop.seller.get(f"{API}/payments/{reference}")).status_code == 404


async def test_return_from_payment_page_confirms_without_webhook(
    shop: Shop, gateway: FakeGateway
) -> None:
    order_id, reference = await place(shop)
    gateway.complete_payment(reference, "failed")
    status = (await shop.buyer.get(f"{API}/payments/{reference}")).json()
    assert (status["status"], status["order_status"]) == ("failed", "pending_payment")
    again = await shop.buyer.post(f"{API}/me/orders/{order_id}/pay")
    second = again.json()["payment_url"].rsplit("/", 1)[1]
    assert second != reference
    gateway.complete_payment(second)
    status = (await shop.buyer.get(f"{API}/payments/{second}")).json()
    assert status["order_status"] == "paid"


async def test_amount_mismatch_is_not_fulfilled(shop: Shop, gateway: FakeGateway) -> None:
    order_id, reference = await place(shop)
    gateway.transactions[reference]["amount"] = 100
    await pay(shop, gateway, reference)
    assert (await order(shop, order_id))["status"] == "pending_payment"
    [item] = (await shop.admin.get(f"{API}/admin/attention")).json()
    assert item["kind"] == "payment"


async def test_second_payment_for_a_paid_order_is_refunded(
    shop: Shop, gateway: FakeGateway
) -> None:
    order_id, first = await place(shop)
    second = (
        (await shop.buyer.post(f"{API}/me/orders/{order_id}/pay"))
        .json()["payment_url"]
        .rsplit("/", 1)[1]
    )
    await pay(shop, gateway, first)
    await pay(shop, gateway, second)
    await jobs.process_refunds()
    [refund] = await rows(Refund)
    assert (refund.amount, refund.seller_order_id) == (3_000_000, None)
    assert [r["reference"] for r in gateway.refunds] == [second]


async def test_expiry_releases_stock_but_honours_missed_payments(
    shop: Shop, gateway: FakeGateway
) -> None:
    unpaid, _ = await place(shop, {shop.variant("dress"): 2})
    await shop.buyer.delete(f"{API}/cart/items/{shop.variant('dress')}")  # a separate purchase
    paid, reference = await place(shop, {shop.variant("phone"): 1})
    gateway.complete_payment(reference)  # the webhook never arrives
    await age(Order, "expires_at", 1)
    assert await jobs.expire_unpaid_orders() == 1
    assert (await order(shop, unpaid))["status"] == "cancelled"
    assert (await order(shop, paid))["status"] == "paid"
    assert await stock(shop.variant("dress")) == 3 and await stock(shop.variant("phone")) == 1


@pytest.mark.parametrize("still_in_stock", [True, False])
async def test_late_payment_is_honoured_or_refunded(
    shop: Shop, gateway: FakeGateway, still_in_stock: bool
) -> None:
    order_id, reference = await place(shop, {shop.variant("dress"): 2})
    await age(Order, "expires_at", 1)
    await jobs.expire_unpaid_orders()
    if not still_in_stock:
        await shop.seller.patch(
            f"{API}/seller/variants/{shop.variant('dress')}/stock", json={"stock_quantity": 1}
        )
    await pay(shop, gateway, reference)
    body = await order(shop, order_id)
    if still_in_stock:
        assert body["status"] == "paid" and await stock(shop.variant("dress")) == 1
    else:
        assert body["status"] == "cancelled" and await stock(shop.variant("dress")) == 1
        await jobs.process_refunds()
        assert [r["amount"] for r in gateway.refunds] == [3_000_000]


# ---------- fulfilment and payouts ----------


async def test_purchase_to_payout(shop: Shop, gateway: FakeGateway) -> None:
    await set_commission(shop, 10)
    order_id, so = await delivered_order(shop, gateway)
    assert await jobs.complete_orders() == 0  # the return window is still open
    await age(SellerOrder, "delivered_at", 8)
    outbox.clear()
    assert await jobs.complete_orders() == 1
    summary = (await shop.seller.get(f"{API}/seller/payouts")).json()
    assert summary["rows"][0]["status"] == "awaiting_account" and summary["account"] is None

    res = await shop.seller.put(
        f"{API}/seller/payout-account",
        json={"bank_code": "058", "account_number": "0123456789", "password": "wrong-pass1"},
    )
    assert res.status_code == 403
    bad = await add_account(shop.seller, "0000000000")
    assert bad.status_code == 422
    res = await add_account(shop.seller)
    assert res.json()["account_last4"] == "6789" and "0123456789" not in res.text
    assert "payout account changed" in outbox[-1]["Subject"]

    await jobs.process_payouts()
    [payout] = await rows(Payout)
    assert (payout.status.value, payout.amount) == ("processing", 2_700_000)
    sent = gateway.transfers[payout.reference]
    assert sent["amount"] == 2_700_000 and 16 <= len(payout.reference) <= 50
    for _ in range(2):  # redelivery is harmless
        await webhook(shop.buyer, gateway, "transfer.success", {"reference": payout.reference})
    assert await ledger(so) == {"sale": 3_000_000, "commission": -300_000, "payout": -2_700_000}
    summary = (await shop.seller.get(f"{API}/seller/payouts")).json()
    assert (summary["held"], summary["paid"]) == (0, 2_700_000)
    assert (await order(shop, order_id))["seller_orders"][0]["status"] == "completed"
    async with SessionLocal() as s:
        trail = list(
            await s.scalars(
                select(AuditLog.to_status)
                .where(AuditLog.entity_id == UUID(so))
                .order_by(AuditLog.id)
            )
        )
    assert trail == ["paid", "shipped", "delivered", "completed"]


async def test_payment_returns_to_the_store_it_started_from(
    shop: Shop, gateway: FakeGateway
) -> None:
    async def callback(origin: str | None) -> str:
        assert (await add(shop.buyer, shop.variant("dress"), 1)).status_code == 200
        view = await cart(shop.buyer)
        res = await shop.buyer.post(
            f"{API}/checkout",
            json={"address_id": shop.address_id, "expected_total": view["total"]},
            headers={"Origin": origin} if origin else {},
        )
        assert res.status_code == 201, res.text
        reference = res.json()["payment_url"].rsplit("/", 1)[1]
        await shop.buyer.post(f"{API}/me/orders/{res.json()['order_id']}/cancel")
        return gateway.transactions[reference]["callback_url"]

    marketplace = f"{settings.frontend_url}/checkout/success"
    assert await callback(None) == marketplace
    # From one of our store subdomains: back to that store, not to the marketplace.
    assert await callback("http://store-s.localhost:3000") == (
        "http://store-s.localhost:3000/checkout/success"
    )
    # Any other address is never used as a return address.
    for other in ["http://evil.example", "http://store-s.localhost:3000.evil.example"]:
        res = await shop.buyer.post(f"{API}/checkout", json={}, headers={"Origin": other})
        assert res.status_code == 403, other


async def test_lost_transfer_response_never_pays_twice(shop: Shop, gateway: FakeGateway) -> None:
    await delivered_order(shop, gateway)
    await add_account(shop.seller)
    await age(SellerOrder, "delivered_at", 8)
    await jobs.complete_orders()
    gateway.lose_next.add("/transfer")  # Paystack gets it; we never hear back
    gateway.calls.clear()
    await jobs.process_payouts()
    [payout] = await rows(Payout)
    assert payout.status.value == "processing"
    await jobs.process_payouts()
    gateway.transfers[payout.reference]["status"] = "success"
    await age(Payout, "updated_at", 1)
    await jobs.process_payouts()  # reconcile finds it
    [payout] = await rows(Payout)
    assert payout.status.value == "success"
    assert [c for c in gateway.calls if c == ("POST", "/transfer")] == [("POST", "/transfer")]


async def test_transfer_that_never_arrived_is_resent_with_same_reference(
    shop: Shop, gateway: FakeGateway
) -> None:
    await delivered_order(shop, gateway)
    await add_account(shop.seller)
    await age(SellerOrder, "delivered_at", 8)
    await jobs.complete_orders()
    gateway.fail_next["/transfer"] = 500
    await jobs.process_payouts()
    [before] = await rows(Payout)
    assert before.status.value == "processing" and not gateway.transfers
    await age(Payout, "updated_at", 1)
    await jobs.process_payouts()
    assert list(gateway.transfers) == [before.reference]


async def test_failed_payout_can_be_retried_by_admin(shop: Shop, gateway: FakeGateway) -> None:
    await delivered_order(shop, gateway)
    await add_account(shop.seller, "0123459999")
    await age(SellerOrder, "delivered_at", 8)
    await jobs.complete_orders()
    await jobs.process_payouts()
    [payout] = await rows(Payout)
    gateway.transfers[payout.reference]["status"] = "failed"
    await webhook(shop.buyer, gateway, "transfer.failed", {"reference": payout.reference})
    [item] = (await shop.admin.get(f"{API}/admin/attention")).json()
    assert item["kind"] == "payout"
    assert (await shop.seller.post(f"{API}/admin/payouts/{payout.id}/retry")).status_code == 403
    await add_account(shop.seller, "0123456789")
    assert (await shop.admin.post(f"{API}/admin/payouts/{payout.id}/retry")).status_code == 204
    await jobs.process_payouts()
    [again] = await rows(Payout)
    assert again.reference != payout.reference and again.status.value == "processing"
    await webhook(shop.buyer, gateway, "transfer.success", {"reference": again.reference})
    assert (await rows(Payout))[0].status.value == "success"


async def _pay_by_hand(shop: Shop) -> None:
    res = await shop.admin.put(f"{API}/admin/pilot", json={"manual_payouts": True})
    assert res.status_code == 200 and res.json()["manual_payouts"] is True


async def test_manual_payouts_tell_the_admin_who_to_pay_then_close_when_marked_paid(
    shop: Shop, gateway: FakeGateway
) -> None:
    await set_commission(shop, 10)
    await _pay_by_hand(shop)
    _, so = await delivered_order(shop, gateway)
    res = await add_account(shop.seller)
    assert res.status_code == 200 and "0123456789" not in res.text
    await age(SellerOrder, "delivered_at", 8)
    outbox.clear()
    gateway.calls.clear()
    await jobs.complete_orders()
    await jobs.process_payouts()

    [payout] = await rows(Payout)
    assert (payout.status.value, payout.amount) == ("awaiting_manual", 2_700_000)
    assert not gateway.transfers and ("POST", "/transfer") not in gateway.calls
    [mail] = [m for m in outbox if "Pay " in m["Subject"]]
    body = mail.get_content()
    assert mail["To"] == "admin@cartopia.ng" and "₦27,000" in mail["Subject"]
    assert "0123456789" in body and "Account name:" in body and "Bank:" in body

    assert (await shop.seller.get(f"{API}/admin/manual-payouts")).status_code == 403
    [row] = (await shop.admin.get(f"{API}/admin/manual-payouts")).json()
    assert (row["amount"], row["account_number"]) == (2_700_000, "0123456789")
    summary = (await shop.seller.get(f"{API}/seller/payouts")).json()
    assert summary["rows"][0]["status"] == "awaiting_manual" and summary["on_the_way"] == 2_700_000

    pay_url = f"{API}/admin/payouts/{payout.id}/mark-paid"
    assert (await shop.seller.post(pay_url, json={})).status_code == 403
    assert (await shop.admin.post(pay_url, json={"reference": "GTB-998877"})).status_code == 204
    assert (await shop.admin.post(pay_url, json={})).status_code == 204  # pressed twice
    assert (await rows(Payout))[0].status.value == "success"
    assert await ledger(so) == {"sale": 3_000_000, "commission": -300_000, "payout": -2_700_000}
    summary = (await shop.seller.get(f"{API}/seller/payouts")).json()
    assert (summary["held"], summary["paid"]) == (0, 2_700_000)
    assert (await shop.admin.get(f"{API}/admin/manual-payouts")).json() == []  # nothing left to pay
    history = (await shop.admin.get(f"{API}/admin/payouts/history")).json()
    assert (history["count"], history["total_paid"]) == (1, 2_700_000)
    [entry] = history["items"]
    assert (entry["method"], entry["kind"], entry["amount"]) == ("hand", "final", 2_700_000)
    assert entry["reference"] == "GTB-998877" and entry["has_receipt"] is False
    assert (await shop.seller.get(f"{API}/admin/payouts/history")).status_code == 403
    async with SessionLocal() as s:
        notes = list(
            await s.scalars(
                select(AuditLog.note).where(
                    AuditLog.entity_id == payout.id, AuditLog.to_status == "paid_by_hand"
                )
            )
        )
    assert notes == ["GTB-998877"]


PNG = b"\x89PNG\r\n\x1a\n" + b"receipt" * 20


async def test_a_receipt_can_be_attached_to_a_payout_made_by_hand(
    shop: Shop, gateway: FakeGateway, monkeypatch
) -> None:
    await _pay_by_hand(shop)
    await delivered_order(shop, gateway)
    await add_account(shop.seller)
    await age(SellerOrder, "delivered_at", 8)
    await jobs.complete_orders()
    await jobs.process_payouts()
    [payout] = await rows(Payout)
    url = f"{API}/admin/payouts/{payout.id}/receipt"

    def send(data: bytes, name: str, client=None):
        return (client or shop.admin).post(url, files={"file": (name, data)})

    assert (await send(PNG, "r.png", shop.seller)).status_code == 403
    assert (await send(b"just text", "r.txt")).status_code == 422
    assert (await shop.admin.get(url)).status_code == 404  # none yet
    [row] = (await shop.admin.get(f"{API}/admin/manual-payouts")).json()
    assert row["has_receipt"] is False
    assert (await send(PNG, "transfer.png")).status_code == 204
    res = await shop.admin.get(url)
    assert res.status_code == 200 and res.content == PNG
    assert res.headers["content-type"] == "image/png"
    assert (await shop.seller.get(url)).status_code == 403
    monkeypatch.setattr(settings, "max_upload_mb", 0)
    assert (await send(PNG, "big.png")).status_code == 422
    monkeypatch.undo()

    pay_url = f"{API}/admin/payouts/{payout.id}/mark-paid"
    assert (await shop.admin.post(pay_url, json={})).status_code == 204
    pdf = b"%PDF-1.4 receipt"
    assert (await send(pdf, "bank.pdf")).status_code == 204  # can still be added or replaced
    [entry] = (await shop.admin.get(f"{API}/admin/payouts/history")).json()["items"]
    assert entry["has_receipt"] is True
    res = await shop.admin.get(url)
    assert res.content == pdf and res.headers["content-type"] == "application/pdf"


async def test_receipts_are_only_for_payouts_made_by_hand(shop: Shop, gateway: FakeGateway) -> None:
    await delivered_order(shop, gateway)
    await add_account(shop.seller)
    await age(SellerOrder, "delivered_at", 8)
    await jobs.complete_orders()
    await jobs.process_payouts()
    [payout] = await rows(Payout)  # sent through Paystack: not by hand
    res = await shop.admin.post(
        f"{API}/admin/payouts/{payout.id}/receipt", files={"file": ("r.png", PNG)}
    )
    assert res.status_code == 409


async def test_the_admin_sees_a_payout_stuck_on_the_sellers_missing_bank_account(
    shop: Shop, gateway: FakeGateway
) -> None:
    await _pay_by_hand(shop)
    await delivered_order(shop, gateway)  # the seller never added a bank account
    note = [
        n["body"]
        for n in (await shop.seller.get(f"{API}/me/notifications")).json()["items"]
        if "was delivered" in n["title"]
    ]
    assert note and "tomorrow" in note[0] and "7 days" not in note[0]
    await age(SellerOrder, "delivered_at", 2)
    await jobs.complete_orders()
    await jobs.process_payouts()
    assert (await rows(Payout))[0].status.value == "awaiting_account"
    [row] = (await shop.admin.get(f"{API}/admin/manual-payouts")).json()
    assert row["state"] == "needs_account" and row["account_number"] is None
    assert row["seller_email"] and row["amount"] > 0
    titles = [n["title"] for n in (await shop.admin.get(f"{API}/me/notifications")).json()["items"]]
    assert "A seller has no bank account for a payout" in titles
    # Once they add it, the admin is told who to pay.
    await add_account(shop.seller)
    await jobs.process_payouts()
    [row] = (await shop.admin.get(f"{API}/admin/manual-payouts")).json()
    assert row["state"] == "waiting" and row["account_number"] == "0123456789"


async def test_an_account_saved_before_manual_payouts_must_be_entered_again(
    shop: Shop, gateway: FakeGateway
) -> None:
    await delivered_order(shop, gateway)
    await add_account(shop.seller)  # saved while Paystack was sending the money
    await age(SellerOrder, "delivered_at", 8)
    await jobs.complete_orders()
    await _pay_by_hand(shop)
    await jobs.process_payouts()
    assert (await rows(Payout))[0].status.value == "awaiting_account"
    await add_account(shop.seller)
    await jobs.process_payouts()
    assert (await rows(Payout))[0].status.value == "awaiting_manual"


async def test_a_refund_cancels_a_payout_waiting_to_be_paid_by_hand(
    shop: Shop, gateway: FakeGateway
) -> None:
    await _pay_by_hand(shop)
    await delivered_order(shop, gateway)
    await add_account(shop.seller)
    await age(SellerOrder, "delivered_at", 8)
    await jobs.complete_orders()
    await jobs.process_payouts()
    [payout] = await rows(Payout)
    async with SessionLocal() as s:
        so = await s.get(SellerOrder, payout.seller_order_id)
        from app.services import payout_service

        await payout_service.void_unsent(s, so, None)
        await s.commit()
    assert (await rows(Payout))[0].status.value == "cancelled"
    assert (await shop.admin.get(f"{API}/admin/manual-payouts")).json() == []


async def test_auto_confirm_and_not_received(shop: Shop, gateway: FakeGateway) -> None:
    order_id, reference = await place(shop)
    await pay(shop, gateway, reference)
    so = (await order(shop, order_id))["seller_orders"][0]["id"]
    await shop.seller.post(f"{API}/seller/orders/{so}/process")
    shipped = await shop.seller.post(
        f"{API}/seller/orders/{so}/ship", json={"carrier": "GIG", "tracking_number": "G123"}
    )
    assert shipped.json()["actions"] == []
    assert await jobs.auto_confirm_deliveries() == 0
    await age(SellerOrder, "shipped_at", 8)
    assert await jobs.auto_confirm_deliveries() == 1
    mine = (await order(shop, order_id))["seller_orders"][0]
    assert mine["delivery_confirmed_by"] == "auto"
    assert mine["actions"] == [
        "confirm_received",
        "report_not_received",
        "request_return",
        "open_dispute",
    ]

    res = await shop.buyer.post(
        f"{API}/me/seller-orders/{so}/not-received", json={"reason": "Nothing arrived"}
    )
    assert res.status_code == 200, res.text
    await age(SellerOrder, "delivered_at", 30)
    assert await jobs.complete_orders() == 0  # paused: no payout while reported
    # The report is a dispute now: the seller answers first.
    [report] = res.json()["seller_orders"][0]["disputes"]
    detail = (await shop.seller.get(f"{API}/disputes/{report['id']}")).json()
    assert (detail["reason"], detail["description"]) == ("not_delivered", "Nothing arrived")
    res = await shop.seller.post(f"{API}/disputes/{report['id']}/accept")
    assert res.status_code == 200, res.text
    await jobs.process_refunds()
    assert await ledger(so) == {"sale": 3_000_000, "refund": -3_000_000}
    assert await stock(shop.variant("dress")) == 1  # lost goods aren't restocked
    assert await jobs.complete_orders() == 0


async def test_cancellations_refund_the_original_payment(shop: Shop, gateway: FakeGateway) -> None:
    await set_commission(shop, 10)
    order_id, reference = await place(shop, {shop.variant("dress"): 2, shop.variant("phone"): 1})
    await pay(shop, gateway, reference)
    dress, phone = (await order(shop, order_id))["seller_orders"]
    res = await shop.buyer.post(f"{API}/me/seller-orders/{dress['id']}/cancel")
    assert res.status_code == 200, res.text
    await shop.seller2.post(f"{API}/seller/orders/{phone['id']}/process")
    late = await shop.buyer.post(f"{API}/me/seller-orders/{phone['id']}/cancel")
    assert late.status_code == 409  # being prepared: only the seller can cancel now
    res = await shop.seller2.post(
        f"{API}/seller/orders/{phone['id']}/cancel", json={"reason": "Item got damaged"}
    )
    assert res.status_code == 200, res.text
    assert await stock(shop.variant("dress")) == 3 and await stock(shop.variant("phone")) == 2
    await jobs.process_refunds()
    assert sorted(r["amount"] for r in gateway.refunds) == [3_000_000, 10_000_000]
    assert {r["reference"] for r in gateway.refunds} == {reference}
    for refund in gateway.refunds:
        await webhook(
            shop.buyer,
            gateway,
            "refund.processed",
            {"transaction_reference": reference, "amount": str(refund["amount"])},
        )
    assert {r.status.value for r in await rows(Refund)} == {"processed"}
    assert sum((await ledger(dress["id"])).values()) == 0  # nothing held, no fee kept


async def test_lost_refund_response_never_refunds_twice(shop: Shop, gateway: FakeGateway) -> None:
    order_id, reference = await place(shop)
    await pay(shop, gateway, reference)
    so = (await order(shop, order_id))["seller_orders"][0]["id"]
    await shop.buyer.post(f"{API}/me/seller-orders/{so}/cancel")
    gateway.lose_next.add("/refund")
    await jobs.process_refunds()
    assert (await rows(Refund))[0].status.value == "queued"
    await jobs.process_refunds()
    [refund] = await rows(Refund)
    assert refund.status.value == "processing" and len(gateway.refunds) == 1


async def test_only_the_right_people_can_act(
    shop: Shop, gateway: FakeGateway, make_client: ClientFactory
) -> None:
    order_id, reference = await place(shop)
    await pay(shop, gateway, reference)
    so = (await order(shop, order_id))["seller_orders"][0]["id"]
    stranger = await make_client()
    await register(stranger, email="x@example.com")
    assert (await stranger.get(f"{API}/me/orders/{order_id}")).status_code == 404
    assert (await stranger.post(f"{API}/me/seller-orders/{so}/cancel")).status_code == 404
    assert (await shop.seller2.get(f"{API}/seller/orders/{so}")).status_code == 404
    ship = await shop.seller2.post(f"{API}/seller/orders/{so}/ship", json={})
    assert ship.status_code == 404
    early = await shop.buyer.post(f"{API}/me/seller-orders/{so}/confirm-received")
    assert early.status_code == 409  # not shipped yet
    for path in ["/admin/commission-rules", "/admin/settings", "/admin/attention"]:
        assert (await shop.buyer.get(f"{API}{path}")).status_code == 403


async def test_admin_settings_have_limits(shop: Shop) -> None:
    current = (await shop.admin.get(f"{API}/admin/settings")).json()
    assert current["return_window_days"] == 7
    low = await shop.admin.put(f"{API}/admin/settings", json={**current, "return_window_days": 1})
    assert low.status_code == 422  # the platform minimum is 7 days
    ok = await shop.admin.put(f"{API}/admin/settings", json={**current, "auto_confirm_days": 10})
    assert ok.json()["auto_confirm_days"] == 10
    await set_commission(shop, 5)
    await set_commission(shop, 6)
    history = (await shop.admin.get(f"{API}/admin/commission-rules")).json()
    assert [(r["percent"], r["ended_at"] is None) for r in history] == [
        ("6.00", True),
        ("5.00", False),
    ]


@pytest.mark.parametrize(
    ("env", "key", "url"),
    [
        ("development", "sk_live_abc", ""),
        ("test", "sk_live_abc", ""),
        ("production", FAKE_PAYSTACK_KEY, ""),
        ("production", "sk_live_abc", "http://fakepay:8027"),
        ("staging", FAKE_PAYSTACK_KEY, ""),
    ],
)
def test_unsafe_payment_configuration_is_refused(env: str, key: str, url: str) -> None:
    with pytest.raises(ValidationError):
        Settings(
            environment=env,
            secret_key="x" * 48,
            paystack_secret_key=key,
            paystack_base_url=url,
            push_extra_allowed_hosts="",
        )


async def test_checkout_needs_payments_configured(shop: Shop, monkeypatch) -> None:
    await add(shop.buyer, shop.variant("dress"))
    monkeypatch.setattr(settings, "paystack_secret_key", "")
    res = await checkout(shop)
    assert res.status_code == 503 and await stock(shop.variant("dress")) == 3


# ---------- races ----------


async def test_two_buyers_cannot_both_take_the_last_item(
    shop: Shop, make_client: ClientFactory
) -> None:
    vid = shop.variant("phone")
    await shop.seller2.patch(f"{API}/seller/variants/{vid}/stock", json={"stock_quantity": 1})
    buyers = []
    for n in range(4):
        buyer = await make_client()
        await register(buyer, email=f"racer{n}@example.com")
        address = (await buyer.post(f"{API}/me/addresses", json=ADDRESS)).json()["id"]
        assert (await add(buyer, vid)).status_code == 200
        buyers.append((buyer, address))
    results = await asyncio.gather(
        *(
            buyer.post(
                f"{API}/checkout", json={"address_id": address, "expected_total": 10_000_000}
            )
            for buyer, address in buyers
        )
    )
    codes = sorted(r.status_code for r in results)
    assert codes[0] == 201 and all(c in (409, 422) for c in codes[1:]), codes
    assert await stock(vid) == 0 and len(await rows(Order)) == 1


async def test_webhook_and_redirect_arriving_together_settle_once(
    shop: Shop, gateway: FakeGateway
) -> None:
    order_id, reference = await place(shop)
    gateway.complete_payment(reference)
    results = await asyncio.gather(
        webhook(shop.buyer, gateway, "charge.success", {"reference": reference}),
        webhook(shop.buyer, gateway, "charge.success", {"reference": reference}),
        shop.buyer.get(f"{API}/payments/{reference}"),
        shop.buyer.get(f"{API}/payments/{reference}"),
    )
    assert [r.status_code for r in results] == [200] * 4
    so = (await order(shop, order_id))["seller_orders"][0]["id"]
    assert await ledger(so) == {"sale": 3_000_000}
    assert await rows(Refund) == []
    notes = (await shop.seller.get(f"{API}/me/notifications")).json()["items"]
    assert len(notes) == 1 and notes[0]["count"] == 1
