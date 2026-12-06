import asyncio
from uuid import uuid4

from httpx import AsyncClient

from app.services.email_service import outbox
from tests.api.conftest import STORE, send
from tests.api.test_catalogue import make_seller, png
from tests.conftest import ClientFactory, register


async def inbox(client: AsyncClient, side: str, **params) -> list[dict]:
    res = await client.get("/api/v1/conversations", params={"side": side, **params})
    assert res.status_code == 200, res.text
    return res.json()


async def messages(client: AsyncClient, cid: str, **params) -> dict:
    res = await client.get(f"/api/v1/conversations/{cid}/messages", params=params)
    assert res.status_code == 200, res.text
    return res.json()


async def test_thread_appears_after_first_message_with_product_card(chat: dict) -> None:
    buyer, seller, cid = chat["buyer"], chat["seller"], chat["id"]
    assert await inbox(buyer, "buying") == [] and await inbox(seller, "selling") == []
    again = await buyer.post("/api/v1/conversations", json={"seller_slug": STORE})
    assert again.json()["id"] == cid  # one thread per buyer and store

    slug = chat["product"]["slug"]
    await send(buyer, cid, "Is this available in M?", product_slug=slug)
    await send(buyer, cid, "I need it by Friday", product_slug=slug)  # same subject: no new card

    page = await messages(seller, cid)
    assert [m["type"] for m in page["items"]] == ["product", "text", "text"]
    card = page["items"][0]["product"]
    assert card["title"] == "Ankara wrap dress" and card["price"] == 1_500_000
    assert all(m["from_seller"] is False and m["mine"] is False for m in page["items"])

    [row] = await inbox(seller, "selling")
    assert row["counterpart"] == {"name": "Ada O.", "slug": None, "logo_url": None}
    assert row["unread_count"] == 3 and row["last_message_preview"] == "I need it by Friday"
    [mine] = await inbox(buyer, "buying")
    assert mine["counterpart"]["name"] == "Store s" and mine["unread_count"] == 0
    assert await inbox(seller, "buying") == []


async def test_replies_unread_totals_and_read_receipts(chat: dict) -> None:
    buyer, seller, cid = chat["buyer"], chat["seller"], chat["id"]
    first = await send(buyer, cid, "Hello")
    assert (await seller.get("/api/v1/me/unread")).json() == {
        "buying": 0,
        "selling": 1,
        "notifications": 1,
    }
    res = await seller.post(
        f"/api/v1/conversations/{cid}/read", json={"last_message_id": first["id"] + 999}
    )
    assert res.status_code == 204
    assert (await seller.get("/api/v1/me/unread")).json() == {
        "buying": 0,
        "selling": 0,
        "notifications": 0,
    }
    seen = (await buyer.get(f"/api/v1/conversations/{cid}")).json()
    assert seen["their_last_read_id"] == first["id"]  # clamped to what exists

    reply = await send(seller, cid, "Yes, available")
    assert reply["from_seller"] is True and reply["mine"] is True
    assert (await buyer.get("/api/v1/me/unread")).json()["buying"] == 1


async def test_pagination_catch_up_and_idempotent_send(chat: dict) -> None:
    buyer, cid = chat["buyer"], chat["id"]
    ids = [(await send(buyer, cid, f"m{i}"))["id"] for i in range(5)]
    latest = await messages(buyer, cid, limit=2)
    assert [m["body"] for m in latest["items"]] == ["m3", "m4"] and latest["has_more"]
    older = await messages(buyer, cid, before=ids[3], limit=10)
    assert [m["body"] for m in older["items"]] == ["m0", "m1", "m2"] and not older["has_more"]
    missed = await messages(buyer, cid, after=ids[2])
    assert [m["body"] for m in missed["items"]] == ["m3", "m4"]

    payload = {"body": "once", "client_id": str(uuid4())}
    one = await buyer.post(f"/api/v1/conversations/{cid}/messages", json=payload)
    two = await buyer.post(f"/api/v1/conversations/{cid}/messages", json=payload)
    assert one.json()["id"] == two.json()["id"]
    assert [m["body"] for m in (await messages(buyer, cid))["items"]].count("once") == 1
    blank = await buyer.post(
        f"/api/v1/conversations/{cid}/messages", json={"body": "   ", "client_id": str(uuid4())}
    )
    assert blank.status_code == 422


async def test_simultaneous_starts_share_one_thread(chat: dict, make_client: ClientFactory) -> None:
    buyer = await make_client()
    await register(buyer, email="double@example.com")
    results = await asyncio.gather(
        *(buyer.post("/api/v1/conversations", json={"seller_slug": STORE}) for _ in range(5))
    )
    assert [r.status_code for r in results] == [200] * 5, [r.text for r in results]
    assert len({r.json()["id"] for r in results}) == 1


async def test_outsiders_and_invalid_starts(chat: dict, make_client: ClientFactory) -> None:
    cid = chat["id"]
    await send(chat["buyer"], cid, "private")
    stranger = await make_client()
    await register(stranger, email="x@example.com")
    for path in [f"/api/v1/conversations/{cid}", f"/api/v1/conversations/{cid}/messages"]:
        assert (await stranger.get(path)).status_code == 404
    res = await stranger.post(
        f"/api/v1/conversations/{cid}/messages", json={"body": "hi", "client_id": str(uuid4())}
    )
    assert res.status_code == 404
    own = await chat["seller"].post("/api/v1/conversations", json={"seller_slug": STORE})
    assert own.status_code == 409
    other = await make_client()
    await make_seller(other, email="pending@example.com", verified=False)
    # make_seller in this helper doesn't verify; the store can't be messaged.
    res = await chat["buyer"].post("/api/v1/conversations", json={"seller_slug": "nobody"})
    assert res.status_code == 404
    anonymous = await make_client()
    assert (await anonymous.get("/api/v1/conversations")).status_code == 401


async def test_inbox_search(chat: dict) -> None:
    await send(chat["buyer"], chat["id"], "Do you have the emerald lace?")
    assert len(await inbox(chat["buyer"], "buying", q="emerald")) == 1
    assert len(await inbox(chat["buyer"], "buying", q="store s")) == 1
    assert len(await inbox(chat["seller"], "selling", q="ada")) == 1
    assert await inbox(chat["buyer"], "buying", q="laptop") == []


async def test_blocking(chat: dict) -> None:
    buyer, seller, cid = chat["buyer"], chat["seller"], chat["id"]
    await send(buyer, cid, "hello")
    res = await seller.post(f"/api/v1/conversations/{cid}/block")
    assert res.json()["blocked_by_me"] is True
    for who in (buyer, seller):
        res = await who.post(
            f"/api/v1/conversations/{cid}/messages",
            json={"body": "?", "client_id": str(uuid4())},
        )
        assert res.status_code == 403
    # The blocked side can't lift the other's block.
    still = await buyer.delete(f"/api/v1/conversations/{cid}/block")
    assert still.json()["blocked"] is True
    open_ = await seller.delete(f"/api/v1/conversations/{cid}/block")
    assert open_.json()["blocked"] is False
    await send(buyer, cid, "thanks")


async def test_off_platform_messages_are_flagged(chat: dict) -> None:
    ok = await send(chat["buyer"], chat["id"], "Can you do ₦14,000?")
    risky = await send(chat["seller"], chat["id"], "Send the money to my account 0123456789")
    assert (ok["flagged"], risky["flagged"]) == (False, True)


async def test_images_are_private_until_reported(
    chat: dict, make_client: ClientFactory, admin_client: AsyncClient
) -> None:
    buyer, seller, cid = chat["buyer"], chat["seller"], chat["id"]
    res = await buyer.post(
        f"/api/v1/conversations/{cid}/images",
        data={"client_id": str(uuid4())},
        files={"file": ("p.png", png())},
    )
    assert res.status_code == 201, res.text
    path = res.json()["image_url"].replace("http://localhost:8000", "")
    got = await seller.get(path)
    assert got.status_code == 200 and got.headers["content-type"] == "image/webp"
    stranger = await make_client()
    assert (await stranger.get(path)).status_code == 401
    await register(stranger, email="x@example.com")
    assert (await stranger.get(path)).status_code == 404
    assert (await admin_client.get(path)).status_code == 404  # nobody reported it
    bad = await buyer.post(
        f"/api/v1/conversations/{cid}/images",
        data={"client_id": str(uuid4())},
        files={"file": ("x.pdf", b"%PDF-1.7 hi")},
    )
    assert bad.status_code == 422
    assert (await inbox(seller, "selling"))[0]["last_message_preview"] == "📷 Photo"

    report = await seller.post(
        f"/api/v1/conversations/{cid}/report", json={"reason": "This photo is abusive."}
    )
    assert report.status_code == 201
    assert (await admin_client.get(path)).status_code == 200


async def test_report_review_flow(chat: dict, admin_client: AsyncClient) -> None:
    buyer, cid = chat["buyer"], chat["id"]
    await send(chat["seller"], cid, "pay me directly")
    await buyer.post(f"/api/v1/conversations/{cid}/report", json={"reason": "Asked me to pay out"})
    assert (await buyer.get("/api/v1/admin/reports")).status_code == 403
    [row] = (await admin_client.get("/api/v1/admin/reports")).json()
    assert row["store_name"] == "Store s" and row["reporter_is_seller"] is False
    detail = (await admin_client.get(f"/api/v1/admin/reports/{row['id']}")).json()
    assert detail["messages"][0]["flagged"] and detail["messages"][0]["from_seller"]
    url = f"/api/v1/admin/reports/{row['id']}/resolve"
    done = await admin_client.post(url, json={"note": "Warned the seller"})
    assert done.json()["status"] == "resolved"
    assert (await admin_client.post(url, json={"note": "again"})).status_code == 409
    assert (await admin_client.get("/api/v1/admin/reports")).json() == []


async def test_chat_notifications_group_per_thread(chat: dict, jobs: list) -> None:
    buyer, seller, cid = chat["buyer"], chat["seller"], chat["id"]
    for text in ["one", "two", "three"]:
        await send(buyer, cid, text)
    page = (await seller.get("/api/v1/me/notifications")).json()
    [n] = page["items"]
    assert (n["count"], n["body"], n["title"], n["url"]) == (3, "three", "Ada O.", f"/inbox/{cid}")
    assert page["unread"] == 1
    assert [j[0] for j in jobs] == ["deliver_notification"] * 3
    assert (await seller.post("/api/v1/me/notifications/read", json={})).status_code == 204
    await send(buyer, cid, "four")  # the same entry becomes unread again, counting afresh
    [again] = (await seller.get("/api/v1/me/notifications")).json()["items"]
    assert (again["id"], again["body"], again["read"], again["count"]) == (
        n["id"],
        "four",
        False,
        1,
    )


async def test_chat_email_only_when_chosen(chat: dict, jobs: list) -> None:
    from uuid import UUID

    from app.db.session import SessionLocal
    from app.services import notification_service

    async def deliver_latest() -> dict:
        async with SessionLocal() as session:
            return await notification_service.deliver(session, UUID(jobs[-1][1]))

    outbox.clear()
    await send(chat["buyer"], chat["id"], "hello")
    assert (await deliver_latest())["emailed"] is False

    res = await chat["seller"].put(
        "/api/v1/me/notification-preferences",
        json={"preferences": {"chat": {"email": True, "bogus": True}}},
    )
    assert res.json()["preferences"]["chat"] == {"push": True, "email": True}
    await send(chat["buyer"], chat["id"], "still there?")
    assert (await deliver_latest())["emailed"] is True
    await send(chat["buyer"], chat["id"], "hello??")
    assert (await deliver_latest())["emailed"] is False  # cooldown per thread
    assert len(outbox) == 1 and f"/inbox/{chat['id']}" in outbox[0].get_content()


async def test_a_shoppers_chat_email_links_to_the_store_and_carries_its_name(
    chat: dict, jobs: list
) -> None:
    from uuid import UUID

    from app.core.config import settings
    from app.db.session import SessionLocal
    from app.services import notification_service

    slug = (await chat["seller"].get("/api/v1/sellers/me")).json()["slug"]
    store_name = (await chat["seller"].get("/api/v1/sellers/me")).json()["store_name"]
    await chat["buyer"].put(
        "/api/v1/me/notification-preferences",
        json={"preferences": {"chat": {"email": True}}},
    )
    outbox.clear()
    await send(chat["seller"], chat["id"], "Your order is ready")
    async with SessionLocal() as session:
        assert (await notification_service.deliver(session, UUID(jobs[-1][1])))["emailed"]
    [mail] = outbox
    assert f"{settings.store_url(slug)}/inbox/{chat['id']}" in mail.get_content()
    assert f"{store_name} via Cartopia" in mail["From"]
    assert "no-reply@" in mail["From"] or "@" in mail["From"]


async def test_a_store_sees_only_the_notifications_about_itself(
    chat: dict, make_client: ClientFactory
) -> None:
    buyer, seller, cid = chat["buyer"], chat["seller"], chat["id"]
    other = await make_client()
    await make_seller(other, email="other@example.com")  # the store is "store-other"
    other_chat = (
        await buyer.post("/api/v1/conversations", json={"seller_slug": "store-other"})
    ).json()["id"]
    await send(seller, cid, "From the first store")
    await send(other, other_chat, "From the other store")

    everything = (await buyer.get("/api/v1/me/notifications")).json()
    assert everything["unread"] == 2

    mine = (await buyer.get("/api/v1/me/notifications", params={"store": STORE})).json()
    assert [n["url"] for n in mine["items"]] == [f"/inbox/{cid}"] and mine["unread"] == 1
    theirs = (await buyer.get("/api/v1/me/notifications", params={"store": "store-other"})).json()
    assert [n["url"] for n in theirs["items"]] == [f"/inbox/{other_chat}"]
    assert (await buyer.get("/api/v1/me/notifications", params={"store": "nope"})).json() == {
        "items": [],
        "unread": 0,
    }
    # The seller's own side of that chat is not the shopper's notification about the store.
    assert (await seller.get("/api/v1/me/notifications", params={"store": STORE})).json() == {
        "items": [],
        "unread": 0,
    }

    # Marking read on one store leaves the other's alone.
    res = await buyer.post("/api/v1/me/notifications/read", json={"store": STORE})
    assert res.status_code == 204
    assert (await buyer.get("/api/v1/me/notifications", params={"store": STORE})).json()[
        "unread"
    ] == 0
    assert (await buyer.get("/api/v1/me/notifications")).json()["unread"] == 1


async def test_seller_gets_account_notification_on_review(
    client: AsyncClient, admin_client: AsyncClient
) -> None:
    from tests.api.test_sellers import start_seller, upload

    await register(client)
    profile = await start_seller(client)
    await upload(client, "government_id")
    await upload(client, "selfie")
    await client.post("/api/v1/sellers/me/submit")
    await admin_client.post(f"/api/v1/admin/sellers/{profile['id']}/verify")
    [n] = (await client.get("/api/v1/me/notifications")).json()["items"]
    assert (n["category"], n["type"], n["url"]) == ("account", "seller_verified", "/seller")
