"""Problem reports: evidence, the state machine, money, timers and privacy (plan §5.5)."""

import json
from uuid import uuid4

from httpx import AsyncClient

from app.core.config import settings
from app.models import Dispute, Payout, Refund, Return, SellerOrder
from app.services import jobs
from scripts.fake_paystack import FakeGateway
from tests.api.test_catalogue import png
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
)
from tests.api.test_deals import ok, part, refused, settle
from tests.api.test_returns import delivered, start, step
from tests.conftest import ClientFactory, register

__all__ = ["gateway", "shop"]  # fixtures borrowed from the checkout tests

MP4 = b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom" + b"\x00" * 64


def report(client: AsyncClient, so: dict, quantity=1, reason="damaged", files=None, **extra):
    data = {
        "seller_order_id": so["id"],
        "reason": reason,
        "description": "The seam is torn open on arrival.",
        "items": [{"order_item_id": so["items"][0]["id"], "quantity": quantity}],
        **extra,
    }
    attach = [("files", ("dent.png", png(), "image/png"))] if files is None else files
    return client.post(f"{API}/disputes", data={"data": json.dumps(data)}, files=attach or None)


def local(url: str) -> str:
    """File links are absolute; the test client only knows its own host."""
    return url.removeprefix(settings.api_public_url)


async def act(client: AsyncClient, dispute_id: str, action: str, body: dict | None = None) -> dict:
    return await ok(client.post(f"{API}/disputes/{dispute_id}/{action}", json=body or {}))


async def seen(client: AsyncClient, dispute_id: str) -> dict:
    return await ok(client.get(f"{API}/disputes/{dispute_id}"))


async def rule(shop: Shop, dispute_id: str, buyer_wins: bool, **extra) -> dict:
    return await ok(
        shop.admin.post(
            f"{API}/admin/disputes/{dispute_id}/resolve",
            json={"buyer_wins": buyer_wins, "reason": "Looked at the photos", **extra},
        )
    )


async def past_deadline() -> int:
    await age(Dispute, "deadline_at", 40)
    return await jobs.advance_disputes()


async def shipped(shop: Shop, gateway: FakeGateway) -> tuple[str, dict]:
    order_id, reference = await place(shop)
    await pay(shop, gateway, reference)
    so = (await order(shop, order_id))["seller_orders"][0]
    await ok(shop.seller.post(f"{API}/seller/orders/{so['id']}/ship", json={}))
    return order_id, await part(shop, order_id)


# ---------- the whole journey ----------


async def test_damage_claim_accepted_returned_and_refunded(
    shop: Shop, gateway: FakeGateway
) -> None:
    await set_commission(shop, 10)
    await add_account(shop.seller)
    order_id, [so] = await delivered(shop, gateway)  # two dresses, ₦30,000
    assert "open_dispute" in so["actions"]

    d = await ok(report(shop.buyer, so), 201)
    assert (d["status"], d["claim_amount"], d["actions"]) == (
        "awaiting_seller",
        1_500_000,
        ["withdraw"],
    )
    assert [e["kind"] for e in d["evidence"]] == ["image"] and d["deadline_at"]
    for_seller = await seen(shop.seller, d["id"])
    assert for_seller["actions"] == ["accept", "propose", "reject"]
    photo = await shop.seller.get(local(for_seller["evidence"][0]["url"]))
    assert photo.status_code == 200 and photo.headers["content-type"] == "image/webp"
    await age(SellerOrder, "delivered_at", 8)
    assert await jobs.complete_orders() == 0  # frozen

    accepted = await act(shop.seller, d["id"], "accept")
    assert accepted["status"] == "resolved_buyer" and accepted["resolution"] == "return_refund"
    back = accepted["linked_return"]
    assert back["status"] == "approved" and await jobs.complete_orders() == 0  # still frozen
    r = await ok(shop.buyer.get(f"{API}/returns/{back['id']}"))
    assert r["fault"] and r["reason"] == "faulty" and r["dispute_id"] == d["id"]
    await step(shop.buyer, back["id"], "sent")
    await step(shop.seller, back["id"], "receive")
    await step(shop.seller, back["id"], "inspect", {"passed": True})
    await settle(shop, gateway)
    assert [x["amount"] for x in gateway.refunds] == [1_500_000]
    assert await jobs.complete_orders() == 1
    await settle(shop, gateway)
    [payout] = await rows(Payout)
    assert payout.amount == 1_350_000 and sum((await ledger(so["id"])).values()) == 0
    assert (await part(shop, order_id))["disputes"][0]["status"] == "resolved_buyer"


# ---------- opening ----------


async def test_reports_need_evidence_and_are_private(
    shop: Shop, gateway: FakeGateway, make_client: ClientFactory
) -> None:
    _, [so] = await delivered(shop, gateway)
    await refused(report(shop.buyer, so, files=[]), 422, "photo or video")
    bad = [("files", ("a.png", b"not a picture", "image/png"))]
    await refused(report(shop.buyer, so, files=bad), 422)
    await refused(report(shop.buyer, so, quantity=3), 409, "Only 2")
    await refused(report(shop.buyer, so, description="bad"), 422, "at least 10")
    stranger = await make_client()
    await register(stranger, email="x@example.com")
    await refused(report(stranger, so), 404)

    video = [("files", ("clip.mp4", MP4, "application/octet-stream"))]
    d = await ok(report(shop.buyer, so, files=video), 201)
    assert d["evidence"][0]["kind"] == "video"
    clip = await shop.buyer.get(local(d["evidence"][0]["url"]))
    assert clip.headers["content-type"] == "video/mp4" and clip.content == MP4
    await refused(report(shop.buyer, so), 409, "already open")
    await refused(start(shop.buyer, so), 409, "problem report is open")
    for client in (stranger, shop.seller2):
        await refused(client.get(f"{API}/disputes/{d['id']}"), 404)
        await refused(client.get(local(d["evidence"][0]["url"])), 404)
        await refused(
            client.post(f"{API}/disputes/{d['id']}/messages", json={"body": "hello"}), 404
        )
    await refused(shop.buyer.post(f"{API}/disputes/{d['id']}/reject", json={"note": "no no"}), 403)
    await refused(
        shop.seller.post(
            f"{API}/admin/disputes/{d['id']}/resolve",
            json={"buyer_wins": False, "reason": "I say so"},
        ),
        403,
    )


async def test_thread_and_more_evidence(shop: Shop, gateway: FakeGateway) -> None:
    _, [so] = await delivered(shop, gateway)
    d = await ok(report(shop.buyer, so), 201)
    url = f"{API}/disputes/{d['id']}"
    await ok(shop.seller.post(f"{url}/messages", json={"body": "Can you show the label?"}), 201)
    photo = ("files", ("label.png", png(), "image/png"))
    both = await ok(shop.buyer.post(f"{url}/evidence", files=[photo, photo]), 201)
    assert len(both["evidence"]) == 3 and both["messages"][0]["party"] == "seller"
    assert not both["messages"][0]["mine"]
    await ok(shop.seller.post(f"{url}/evidence", files=[photo]), 201)
    await refused(shop.buyer.post(f"{url}/evidence", files=[photo] * 7), 422, "up to 6")
    await ok(shop.buyer.post(f"{url}/evidence", files=[photo] * 6), 201)
    await refused(shop.buyer.post(f"{url}/evidence", files=[photo]), 409, "10 files")
    await act(shop.buyer, d["id"], "withdraw")
    await refused(shop.buyer.post(f"{url}/messages", json={"body": "again"}), 409, "closed")


# ---------- answers ----------


async def test_partial_refund_offer(shop: Shop, gateway: FakeGateway) -> None:
    await set_commission(shop, 10)
    await add_account(shop.seller)
    order_id, [so] = await delivered(shop, gateway)
    d = await ok(report(shop.buyer, so), 201)
    url = f"{API}/disputes/{d['id']}/propose"
    for amount in (None, 1_500_000):
        await refused(
            shop.seller.post(
                url, json={"remedy": "partial_refund", "amount": amount, "note": "Sorry about it"}
            ),
            422,
        )
    offered = await act(
        shop.seller,
        d["id"],
        "propose",
        {"remedy": "partial_refund", "amount": 500_000, "note": "Keep it with ₦5,000 back"},
    )
    assert offered["status"] == "awaiting_buyer"
    done = await act(shop.buyer, d["id"], "accept")
    assert (done["status"], done["resolved_amount"]) == ("resolved_buyer", 500_000)
    await settle(shop, gateway)
    assert [x["amount"] for x in gateway.refunds] == [500_000]
    # ₦5,000 of ₦30,000 refunded: a sixth of the commission comes back.
    assert await ledger(so["id"]) == {
        "sale": 3_000_000,
        "commission": -300_000,
        "refund": -500_000,
        "commission_reversal": 50_000,
    }
    # The item paid for can't be returned or reported again; the other one still can.
    left = await ok(shop.buyer.get(f"{API}/me/seller-orders/{so['id']}/return-options"))
    assert left["items"][0]["quantity"] == 1
    r = await ok(start(shop.buyer, await part(shop, order_id)), 201)
    await step(shop.seller, r["id"], "approve")
    await step(shop.buyer, r["id"], "sent")
    await step(shop.seller, r["id"], "receive")
    await step(shop.seller, r["id"], "inspect", {"passed": True})
    await settle(shop, gateway)
    await age(SellerOrder, "delivered_at", 8)
    await jobs.complete_orders()
    await settle(shop, gateway)
    assert sum((await ledger(so["id"])).values()) == 0
    assert (await rows(Payout))[0].amount == 3_000_000 - 2_000_000 - 100_000


async def test_rejection_then_escalation_and_ruling(shop: Shop, gateway: FakeGateway) -> None:
    _, [so] = await delivered(shop, gateway)
    d = await ok(report(shop.buyer, so, quantity=2), 201)
    await act(shop.seller, d["id"], "reject", {"note": "It was whole when it left"})
    assert (await seen(shop.buyer, d["id"]))["actions"] == ["accept", "escalate", "withdraw"]
    await act(shop.buyer, d["id"], "escalate", {"note": "The parcel was sealed"})
    [item] = await ok(shop.admin.get(f"{API}/admin/attention"))
    assert item["kind"] == "dispute"
    [queued] = await ok(shop.admin.get(f"{API}/admin/disputes"))
    assert queued["id"] == d["id"]
    url = f"{API}/admin/disputes/{d['id']}/resolve"
    await refused(
        shop.admin.post(url, json={"buyer_wins": True, "reason": "Torn clearly"}), 422, "Choose"
    )
    ruled = await rule(shop, d["id"], True, remedy="refund")
    assert (ruled["status"], ruled["resolved_amount"]) == ("resolved_buyer", 3_000_000)
    await settle(shop, gateway)
    assert [x["amount"] for x in gateway.refunds] == [3_000_000]
    assert sum((await ledger(so["id"])).values()) == 0
    assert (await rows(Return)) == []


async def test_ruling_for_the_seller_releases_the_money(shop: Shop, gateway: FakeGateway) -> None:
    await add_account(shop.seller)
    _, [so] = await delivered(shop, gateway)
    d = await ok(report(shop.buyer, so), 201)
    await refused(
        shop.admin.post(
            f"{API}/admin/disputes/{d['id']}/resolve",
            json={"buyer_wins": False, "reason": "Too early"},
        ),
        409,
    )
    await act(shop.seller, d["id"], "reject", {"note": "No damage visible"})
    await act(shop.buyer, d["id"], "escalate", {"note": "Please look again"})
    assert (await rule(shop, d["id"], False))["status"] == "resolved_seller"
    await age(SellerOrder, "delivered_at", 8)
    assert await jobs.complete_orders() == 1
    assert await rows(Refund) == []


async def test_replacement(shop: Shop, gateway: FakeGateway) -> None:
    await add_account(shop.seller)
    _, [so] = await delivered(shop, gateway)
    d = await ok(report(shop.buyer, so, reason="wrong_item"), 201)
    await act(shop.seller, d["id"], "propose", {"remedy": "replacement", "note": "I'll resend"})
    agreed = await act(shop.buyer, d["id"], "accept")
    assert agreed["status"] == "replacing" and agreed["actions"] == ["escalate"]
    sent = await act(shop.seller, d["id"], "replacement-sent", {"carrier": "GIG"})
    assert sent["replacement_sent_at"]
    await age(SellerOrder, "delivered_at", 8)
    assert await jobs.complete_orders() == 0
    done = await act(shop.buyer, d["id"], "replacement-received")
    assert (done["status"], done["resolution"]) == ("resolved_buyer", "replacement")
    assert await jobs.complete_orders() == 1 and await rows(Refund) == []


# ---------- never arrived ----------


async def test_not_delivered_accepted_is_refunded_in_full(shop: Shop, gateway: FakeGateway) -> None:
    order_id, so = await shipped(shop, gateway)
    res = await ok(
        shop.buyer.post(
            f"{API}/me/seller-orders/{so['id']}/not-received", json={"reason": "Nothing came yet"}
        )
    )
    [mine] = res["seller_orders"][0]["disputes"]
    assert "report_not_received" not in res["seller_orders"][0]["actions"]
    await age(SellerOrder, "shipped_at", 30)
    assert await jobs.auto_confirm_deliveries() == 0
    d = await seen(shop.seller, mine["id"])
    assert d["reason"] == "not_delivered" and d["claim_amount"] == 3_000_000
    await refused(
        shop.seller.post(
            f"{API}/disputes/{d['id']}/propose",
            json={"remedy": "partial_refund", "amount": 1000, "note": "Some of it"},
        ),
        422,
    )
    await act(shop.seller, d["id"], "accept")
    await settle(shop, gateway)
    assert [x["amount"] for x in gateway.refunds] == [3_000_000]
    assert (await part(shop, order_id))["status"] == "cancelled"


async def test_not_delivered_ruled_for_the_seller_marks_it_delivered(
    shop: Shop, gateway: FakeGateway
) -> None:
    order_id, so = await shipped(shop, gateway)
    d = await ok(report(shop.buyer, so, reason="not_delivered", files=[]), 201)
    await refused(
        shop.admin.post(f"{API}/admin/seller-orders/{so['id']}/refund", json={"reason": "Oh no"}),
        409,
        "problem report",
    )
    await act(shop.seller, d["id"], "reject", {"note": "Rider has a signed slip"})
    await act(shop.buyer, d["id"], "escalate", {"note": "That isn't my signature"})
    await rule(shop, d["id"], False)
    after = await part(shop, order_id)
    assert after["status"] == "delivered" and after["delivery_confirmed_by"] == "admin"
    assert after["not_received_at"] is None


async def test_confirming_receipt_closes_a_missing_report(shop: Shop, gateway: FakeGateway) -> None:
    order_id, so = await shipped(shop, gateway)
    d = await ok(report(shop.buyer, so, reason="not_delivered", files=[]), 201)
    await ok(shop.buyer.post(f"{API}/me/seller-orders/{so['id']}/confirm-received"))
    assert (await seen(shop.buyer, d["id"]))["status"] == "closed"
    assert (await part(shop, order_id))["status"] == "delivered"


# ---------- timers ----------


async def test_silence_escalates_or_closes(shop: Shop, gateway: FakeGateway) -> None:
    _, [so] = await delivered(shop, gateway)
    d = await ok(report(shop.buyer, so), 201)
    assert await jobs.advance_disputes() == 0
    assert await past_deadline() == 1  # the seller said nothing
    assert (await seen(shop.buyer, d["id"]))["status"] == "escalated"
    assert await past_deadline() == 0  # admins have no timer
    await rule(shop, d["id"], True, remedy="return_refund")

    r = (await seen(shop.buyer, d["id"]))["linked_return"]
    await step(shop.buyer, r["id"], "cancel")
    second = await ok(report(shop.buyer, so), 201)
    await act(shop.seller, second["id"], "reject", {"note": "Not damaged"})
    assert await past_deadline() == 1  # the buyer didn't contest the "no"
    assert (await seen(shop.buyer, second["id"]))["status"] == "closed"

    third = await ok(report(shop.buyer, so), 201)
    await act(shop.seller, third["id"], "propose", {"remedy": "replacement", "note": "New one"})
    assert await past_deadline() == 1  # unanswered offer
    assert (await seen(shop.buyer, third["id"]))["status"] == "escalated"


async def test_replacement_timers(shop: Shop, gateway: FakeGateway) -> None:
    _, [so] = await delivered(shop, gateway)
    d = await ok(report(shop.buyer, so), 201)
    await act(shop.seller, d["id"], "propose", {"remedy": "replacement", "note": "New one"})
    await act(shop.buyer, d["id"], "accept")
    await act(shop.seller, d["id"], "replacement-sent")
    assert await past_deadline() == 1
    assert (await seen(shop.buyer, d["id"]))["resolution"] == "replacement"
    assert (await seen(shop.buyer, d["id"]))["status"] == "resolved_buyer"


# ---------- the admin's view of the chat ----------


async def test_admin_reads_the_related_chat(shop: Shop, gateway: FakeGateway) -> None:
    _, [so] = await delivered(shop, gateway)
    chat = await ok(shop.buyer.post(f"{API}/conversations", json={"seller_slug": "store-ada"}))
    await ok(
        shop.buyer.post(
            f"{API}/conversations/{chat['id']}/messages",
            json={"body": "It has a tear", "client_id": str(uuid4())},
        ),
        201,
    )
    sent = await ok(
        shop.buyer.post(
            f"{API}/conversations/{chat['id']}/images",
            data={"client_id": str(uuid4())},
            files={"file": ("t.png", png(), "image/png")},
        ),
        201,
    )
    assert (
        await shop.admin.get(local(sent["image_url"]))
    ).status_code == 404  # nothing to review yet
    d = await ok(report(shop.buyer, so), 201)
    messages = await ok(shop.admin.get(f"{API}/admin/disputes/{d['id']}/chat"))
    assert [m["type"] for m in messages] == ["text", "image"]
    assert not any(m["mine"] for m in messages)
    assert (await shop.admin.get(local(sent["image_url"]))).status_code == 200
    await refused(shop.seller.get(f"{API}/admin/disputes/{d['id']}/chat"), 403)
