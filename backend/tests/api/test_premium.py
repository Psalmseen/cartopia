"""Premium storefronts: subscriptions, page sections, custom domains and signing in on them."""

import json
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlsplit

import pytest
from httpx import AsyncClient
from pydantic import ValidationError
from sqlalchemy import select, update

from app.core.config import Settings, settings
from app.db.session import SessionLocal
from app.models import (
    CustomDomain,
    DomainStatus,
    SellerSubscription,
    Storefront,
    SubscriptionStatus,
    UserEvent,
)
from app.services import dns_lookup, domain_service, jobs
from app.services.errors import OrderError
from tests.api.test_catalogue import leaf_category_id, make_seller
from tests.api.test_commerce import gateway, webhook  # noqa: F401 - `gateway` is a fixture
from tests.api.test_marketplace import publish
from tests.conftest import ClientFactory, register

API = "/api/v1"
STORE = "store-s"
DOMAIN = "shop.mamankechi.test"
HOST = {"x-storefront-host": DOMAIN}


@pytest.fixture
async def seller(client: AsyncClient, gateway) -> AsyncClient:  # noqa: F811
    await make_seller(client)  # verified, slug "store-s"
    return client


@pytest.fixture
def dns(monkeypatch) -> dict:
    """The internet's DNS, as the test sees it: {(name, type): [values]}."""
    records: dict[tuple[str, str], list[str]] = {}

    async def lookup(name: str, kind: str) -> list[str]:
        if records.get((name, "down")):
            raise dns_lookup.DnsUnavailable("timeout")
        return records.get((name, kind), [])

    monkeypatch.setattr(dns_lookup, "lookup", lookup)
    return records


async def checkout(seller: AsyncClient) -> str:
    res = await seller.post(f"{API}/seller/subscription")
    assert res.status_code == 200, res.text
    return res.json()["url"].rsplit("/", 1)[1]


async def subscribe(seller: AsyncClient, gateway) -> str:  # noqa: F811
    """Pay the first month. Returns the provider's subscription code."""
    reference = await checkout(seller)
    gateway.complete_payment(reference)
    res = await webhook(seller, gateway, "charge.success", {"reference": reference})
    assert res.status_code == 200, res.text
    return next(reversed(gateway.subscriptions))


async def billing(seller: AsyncClient) -> dict:
    return (await seller.get(f"{API}/seller/subscription")).json()


async def row(model, *where):
    async with SessionLocal() as s:
        return await s.scalar(select(model).where(*where))


async def shift(days: float) -> None:
    """Let time pass for subscriptions and the premium they bought."""
    delta = timedelta(days=days)
    async with SessionLocal() as s:
        await s.execute(
            update(SellerSubscription).values(
                current_period_end=SellerSubscription.current_period_end - delta
            )
        )
        await s.execute(update(Storefront).values(premium_until=Storefront.premium_until - delta))
        await s.commit()


def when(value: str) -> datetime:
    return datetime.fromisoformat(value)


def point(dns: dict, domain: dict) -> None:
    """Add the DNS records the app asks for."""
    for r in domain["records"]:
        dns[(r["name"], r["type"])] = [r["value"]]


async def connect(seller: AsyncClient, dns: dict, hostname: str = DOMAIN) -> dict:
    res = await seller.post(f"{API}/seller/storefront/domain", json={"hostname": hostname})
    assert res.status_code == 200, res.text
    point(dns, res.json()["domain"])
    res = await seller.post(f"{API}/seller/storefront/domain/verify")
    assert res.status_code == 200, res.text
    return res.json()["domain"]


def layout(*sections: dict) -> dict:
    return {"sections": [{"id": f"sec-{i}", **s} for i, s in enumerate(sections)]}


# ---------- subscriptions ----------


async def test_paying_switches_premium_on_once(seller: AsyncClient, gateway) -> None:  # noqa: F811
    start = await billing(seller)
    assert start["premium"] is False and start["price"] == 500_000 and start["charges"] == []
    reference = await checkout(seller)
    assert await checkout(seller) == reference  # a second click reuses the same payment
    assert (await billing(seller))["premium"] is False

    gateway.complete_payment(reference)
    for _ in range(2):  # the webhook may be delivered twice
        await webhook(seller, gateway, "charge.success", {"reference": reference})
    res = await seller.post(f"{API}/seller/subscription/confirm", json={"reference": reference})
    body = res.json()
    assert body["premium"] is True and body["subscription"]["status"] == "active"
    assert [c["amount"] for c in body["charges"]] == [500_000]
    # The next charge date comes from the provider.
    [provider] = gateway.subscriptions.values()
    assert when(body["subscription"]["current_period_end"]) == when(provider["next_payment_date"])
    notices = (await seller.get(f"{API}/me/notifications")).json()
    assert [n["title"] for n in notices["items"]].count("Premium is on") == 1
    again = await seller.post(f"{API}/seller/subscription")
    assert again.status_code == 409


async def test_returning_from_payment_works_without_a_webhook(
    seller: AsyncClient,
    gateway,  # noqa: F811
    make_client: ClientFactory,
) -> None:
    reference = await checkout(seller)
    res = await seller.post(f"{API}/seller/subscription/confirm", json={"reference": reference})
    assert res.json()["premium"] is False  # not paid yet
    gateway.complete_payment(reference)
    other = await make_client()
    await make_seller(other, email="emeka@example.com")
    stranger = await other.post(f"{API}/seller/subscription/confirm", json={"reference": reference})
    assert stranger.status_code == 404
    res = await seller.post(f"{API}/seller/subscription/confirm", json={"reference": reference})
    assert res.json()["premium"] is True


async def test_a_missed_first_payment_is_found_by_the_job(
    seller: AsyncClient,
    gateway,  # noqa: F811
) -> None:
    reference = await checkout(seller)
    gateway.complete_payment(reference)
    async with SessionLocal() as s:
        await s.execute(
            update(SellerSubscription).values(created_at=datetime.now(UTC) - timedelta(minutes=5))
        )
        await s.commit()
    await jobs.sync_subscriptions()
    assert (await billing(seller))["premium"] is True


async def test_wrong_amount_does_not_switch_premium_on(
    seller: AsyncClient,
    gateway,  # noqa: F811
) -> None:
    reference = await checkout(seller)
    gateway.transactions[reference]["amount"] = 100
    gateway.complete_payment(reference)
    await webhook(seller, gateway, "charge.success", {"reference": reference})
    body = await billing(seller)
    assert body["premium"] is False and body["subscription"] is None


async def test_unverified_sellers_cannot_subscribe(client: AsyncClient, gateway) -> None:  # noqa: F811
    await make_seller(client, verified=False)
    assert (await client.post(f"{API}/seller/subscription")).status_code == 403


async def test_a_new_price_applies_to_new_subscriptions_only(
    seller: AsyncClient,
    gateway,  # noqa: F811
    admin_client: AsyncClient,
    make_client: ClientFactory,
) -> None:
    await subscribe(seller, gateway)
    current = (await admin_client.get(f"{API}/admin/settings")).json()
    res = await admin_client.put(
        f"{API}/admin/settings", json={**current, "premium_price_naira": 7500}
    )
    assert res.status_code == 200, res.text
    assert (await billing(seller))["subscription"]["amount"] == 500_000
    other = await make_client()
    await make_seller(other, email="emeka@example.com")
    reference = await checkout(other)
    assert gateway.transactions[reference]["amount"] == 750_000
    assert [p["amount"] for p in gateway.plans] == [500_000, 750_000]


async def test_renewals_extend_premium(seller: AsyncClient, gateway) -> None:  # noqa: F811
    code = await subscribe(seller, gateway)
    await shift(30)
    before = when((await billing(seller))["subscription"]["current_period_end"])
    reference = gateway.renew(code)
    for _ in range(2):
        await webhook(seller, gateway, "charge.success", {"reference": reference})
    body = await billing(seller)
    assert len(body["charges"]) == 2
    assert when(body["subscription"]["current_period_end"]) > before + timedelta(days=25)


async def test_a_missed_renewal_notice_is_caught_up(seller: AsyncClient, gateway) -> None:  # noqa: F811
    code = await subscribe(seller, gateway)
    await shift(32)  # past the due date, still inside the 3 days' grace
    gateway.subscriptions[code]["next_payment_date"] = (
        datetime.now(UTC) + timedelta(days=28)
    ).isoformat()
    await jobs.sync_subscriptions()
    body = await billing(seller)
    assert body["premium"] is True
    assert when(body["subscription"]["current_period_end"]) > datetime.now(UTC)


async def test_failed_renewal_has_grace_then_lapses(
    seller: AsyncClient,
    gateway,  # noqa: F811
) -> None:
    code = await subscribe(seller, gateway)
    await shift(31)
    gateway.fail_renewal(code)
    await webhook(
        seller, gateway, "invoice.payment_failed", {"subscription": {"subscription_code": code}}
    )
    body = await billing(seller)
    assert body["subscription"]["status"] == "past_due" and body["premium"] is True
    card = await seller.get(f"{API}/seller/subscription/card")
    assert card.json()["url"].endswith(f"/manage/{code}")

    await shift(4)
    assert (await billing(seller))["premium"] is False  # on time, before any job runs
    await jobs.lapse_premium()
    await jobs.lapse_premium()
    notices = (await seller.get(f"{API}/me/notifications")).json()["items"]
    assert [n["title"] for n in notices].count("Premium has ended") == 1


async def test_cancel_keeps_premium_to_the_end_and_can_be_undone(
    seller: AsyncClient,
    gateway,  # noqa: F811
) -> None:
    code = await subscribe(seller, gateway)
    res = await seller.post(f"{API}/seller/subscription/cancel")
    body = res.json()
    assert body["subscription"]["status"] == "non_renewing" and body["premium"] is True
    assert body["premium_until"] == body["subscription"]["current_period_end"]  # no grace
    assert gateway.subscriptions[code]["status"] == "non-renewing"
    assert (await seller.post(f"{API}/seller/subscription/cancel")).status_code == 409
    assert (await seller.post(f"{API}/seller/subscription")).status_code == 409

    res = await seller.post(f"{API}/seller/subscription/resume")
    assert res.json()["subscription"]["status"] == "active"
    await seller.post(f"{API}/seller/subscription/cancel")
    await shift(40)
    await jobs.sync_subscriptions()
    body = await billing(seller)
    assert body["premium"] is False and body["subscription"] is None
    sub = await row(SellerSubscription)
    assert sub.status == SubscriptionStatus.ENDED
    assert await checkout(seller)  # free to start again


async def test_charges_we_know_nothing_about_are_ignored(seller: AsyncClient, gateway) -> None:  # noqa: F811
    await subscribe(seller, gateway)
    res = await webhook(seller, gateway, "charge.success", {"reference": "nobody-knows"})
    assert res.status_code == 200 and len((await billing(seller))["charges"]) == 1


async def test_forged_subscription_events_change_nothing(
    seller: AsyncClient,
    gateway,  # noqa: F811
) -> None:
    code = await subscribe(seller, gateway)
    event = {"subscription_code": code, "status": "cancelled"}
    forged = await webhook(seller, gateway, "subscription.disable", event, sig="0" * 128)
    assert forged.status_code == 401
    # Even a signed event is only a prompt to look the subscription up.
    await webhook(seller, gateway, "subscription.disable", event)
    assert (await billing(seller))["subscription"]["status"] == "active"


# ---------- page sections ----------


async def test_sections_need_premium_and_survive_a_lapse(
    seller: AsyncClient,
    gateway,  # noqa: F811
    make_client: ClientFactory,
) -> None:
    visitor = await make_client()
    body = layout({"type": "faq", "items": [{"question": "Delivery?", "answer": "Lagos."}]})
    refused = await seller.put(f"{API}/seller/storefront/draft", json=body)
    assert refused.status_code == 403
    await subscribe(seller, gateway)
    assert (await seller.put(f"{API}/seller/storefront/draft", json=body)).status_code == 200
    live = await visitor.get(f"{API}/storefronts/{STORE}/layout")
    assert live.json()["sections"] is None  # not published yet
    await seller.post(f"{API}/seller/storefront/publish")
    live = (await visitor.get(f"{API}/storefronts/{STORE}/layout")).json()
    assert [s["section"]["type"] for s in live["sections"]] == ["faq"]
    store = (await visitor.get(f"{API}/storefronts/{STORE}")).json()
    assert store["premium"] is True and "sections" not in store["config"]

    await shift(40)
    live = (await visitor.get(f"{API}/storefronts/{STORE}/layout")).json()
    assert live["sections"] is None  # the standard layout
    # Saving the brand kit while on the free plan doesn't lose the sections.
    brand = {"brand": {"primary": "#7c1d6f"}}
    res = await seller.put(f"{API}/seller/storefront/draft", json=brand)
    assert res.status_code == 200 and len(res.json()["draft"]["sections"]) == 1
    same = {**brand, "sections": res.json()["draft"]["sections"]}
    assert (await seller.put(f"{API}/seller/storefront/draft", json=same)).status_code == 200
    wipe = {**brand, "sections": []}
    assert (await seller.put(f"{API}/seller/storefront/draft", json=wipe)).status_code == 403


async def test_sections_show_only_the_stores_own_listings(
    seller: AsyncClient,
    gateway,  # noqa: F811
    make_client: ClientFactory,
) -> None:
    dress = await publish(seller, tags=["owambe"])
    phone = await publish(
        seller,
        title="Used phone",
        category_id=await leaf_category_id("smartphones"),
        description="Clean used phone with a healthy battery.",
        options=[],
        variants=[{"price": 10_000_000, "stock_quantity": 2}],
    )
    other = await make_client()
    await make_seller(other, email="emeka@example.com")
    theirs = await publish(other, title="Someone else's dress", tags=["owambe"])
    await subscribe(seller, gateway)
    sections = layout(
        {"type": "featured", "product_ids": [phone["id"], theirs["id"], dress["id"]]},
        {"type": "collection", "title": "Owambe", "tag": "owambe"},
        {"type": "collection", "title": "Phones", "category": "smartphones"},
        {"type": "products", "hidden": True},
        {"type": "reviews"},
    )
    preview = await seller.post(f"{API}/seller/storefront/preview", json=sections)
    assert preview.status_code == 200, preview.text
    assert (await seller.get(f"{API}/seller/storefront")).json()["draft"]["sections"] == []

    await seller.put(f"{API}/seller/storefront/draft", json=sections)
    await seller.post(f"{API}/seller/storefront/publish")
    visitor = await make_client()
    live = (await visitor.get(f"{API}/storefronts/{STORE}/layout")).json()["sections"]
    assert live == preview.json()["sections"]
    shown = {s["section"]["id"]: [p["title"] for p in s["products"]] for s in live}
    assert shown == {
        "sec-0": ["Used phone", "Ankara wrap dress"],  # the seller's order
        "sec-1": ["Ankara wrap dress"],
        "sec-2": ["Used phone"],
        "sec-4": [],
    }
    page = await visitor.get(f"{API}/storefronts/{STORE}/collections/sec-1")
    assert page.json()["title"] == "Owambe" and len(page.json()["products"]) == 1
    assert (await visitor.get(f"{API}/storefronts/{STORE}/collections/sec-0")).status_code == 404

    options = (await seller.get(f"{API}/seller/storefront/options")).json()
    assert options["tags"] == ["owambe"] and len(options["products"]) == 2


@pytest.mark.parametrize(
    "sections",
    [
        [{"id": "aaaa", "type": "html", "text": "<script>"}],
        [{"id": "aaaa", "type": "about"}, {"id": "aaaa", "type": "contact"}],
        [{"id": "A!", "type": "about"}],
        [{"id": "aaaa", "type": "collection", "category": "../admin"}],
        [{"id": f"id-{i:03}", "type": "about"} for i in range(21)],
    ],
)
async def test_sections_are_validated(seller: AsyncClient, sections: list) -> None:
    res = await seller.put(f"{API}/seller/storefront/draft", json={"sections": sections})
    assert res.status_code == 422, res.text


# ---------- custom domains ----------


@pytest.mark.parametrize(
    "value",
    ["localhost", "shop", "127.0.0.1", "a.localhost", "cartopia.ng", "x.cartopia.ng", "a b.com"],
)
def test_unusable_domains_are_refused(value: str) -> None:
    with pytest.raises(OrderError):
        domain_service.clean_hostname(value)


def test_domains_are_tidied_and_test_names_stay_out_of_production(monkeypatch) -> None:
    assert domain_service.clean_hostname(" https://Shop.MamaNkechi.com/ ") == "shop.mamankechi.com"
    monkeypatch.setattr(settings, "environment", "production")
    with pytest.raises(OrderError):
        domain_service.clean_hostname(DOMAIN)


def test_fake_dns_is_refused_in_production() -> None:
    with pytest.raises(ValidationError):
        Settings(
            environment="production",
            secret_key="x" * 48,
            dns_fake_file="/tmp/dns.json",
            push_extra_allowed_hosts="",
        )


async def test_a_domain_goes_live_once_dns_proves_it(
    seller: AsyncClient,
    gateway,  # noqa: F811
    dns: dict,
    make_client: ClientFactory,
) -> None:
    body = {"hostname": DOMAIN}
    assert (await seller.post(f"{API}/seller/storefront/domain", json=body)).status_code == 403
    await subscribe(seller, gateway)
    domain = (await seller.post(f"{API}/seller/storefront/domain", json=body)).json()["domain"]
    assert domain["status"] == "pending_dns"
    visitor = await make_client()
    resolve = f"{API}/storefronts/resolve?host={DOMAIN}"
    ask = f"{API}/internal/tls/ask?domain={DOMAIN}"
    assert (await visitor.get(resolve)).status_code == 404
    assert (await visitor.get(ask)).status_code == 404

    # Pointing the name here isn't enough: the TXT record proves who owns it.
    dns[(DOMAIN, "CNAME")] = ["stores.localhost"]
    res = await seller.post(f"{API}/seller/storefront/domain/verify")
    assert res.json()["domain"]["status"] == "pending_dns"
    assert "TXT" in res.json()["domain"]["problem"]

    point(dns, domain)
    res = await seller.post(f"{API}/seller/storefront/domain/verify")
    assert res.json()["domain"]["status"] == "active"
    assert (await visitor.get(resolve)).json() == {"slug": STORE, "redirect": False}
    assert (await visitor.get(ask)).status_code == 200
    store = (await visitor.get(f"{API}/storefronts/{STORE}")).json()
    assert store["domain"] == DOMAIN


async def test_certificates_are_only_approved_for_our_names(
    seller: AsyncClient,
) -> None:
    for name, expected in [
        ("localhost", 200),
        ("api.localhost", 200),
        (f"{STORE}.localhost", 200),
        ("nobody.localhost", 404),
        ("evil.example.com", 404),
    ]:
        res = await seller.get(f"{API}/internal/tls/ask", params={"domain": name})
        assert res.status_code == expected, name


async def test_lapsed_domain_redirects_for_30_days(
    seller: AsyncClient,
    gateway,  # noqa: F811
    dns: dict,
) -> None:
    await subscribe(seller, gateway)
    await connect(seller, dns)
    resolve = f"{API}/storefronts/resolve?host={DOMAIN}"
    await shift(40)  # about 7 days after premium ran out
    assert (await seller.get(resolve)).json() == {"slug": STORE, "redirect": True}
    assert (await seller.get(f"{API}/internal/tls/ask?domain={DOMAIN}")).status_code == 200
    assert (await seller.get(f"{API}/storefronts/{STORE}")).json()["domain"] is None
    await shift(31)
    assert (await seller.get(resolve)).status_code == 404
    assert (await seller.get(f"{API}/internal/tls/ask?domain={DOMAIN}")).status_code == 404
    assert (await row(CustomDomain)).hostname == DOMAIN  # kept for next time


async def recheck() -> None:
    async with SessionLocal() as s:
        await s.execute(
            update(CustomDomain).values(last_checked_at=datetime.now(UTC) - timedelta(days=2))
        )
        await s.commit()
    await jobs.check_domains()


async def test_a_domain_is_switched_off_after_repeated_failed_checks(
    seller: AsyncClient,
    gateway,  # noqa: F811
    dns: dict,
) -> None:
    await subscribe(seller, gateway)
    await connect(seller, dns)
    dns[(DOMAIN, "down")] = ["yes"]  # an outage says nothing about the records
    for _ in range(4):
        await recheck()
    assert (await row(CustomDomain)).status == DomainStatus.ACTIVE
    dns.clear()
    for _ in range(5):  # pressing "check" doesn't count towards switching it off
        await seller.post(f"{API}/seller/storefront/domain/verify")
    assert (await row(CustomDomain)).status == DomainStatus.ACTIVE
    await recheck()
    await recheck()
    assert (await row(CustomDomain)).status == DomainStatus.ACTIVE
    await recheck()
    assert (await row(CustomDomain)).status == DomainStatus.FAILED
    resolve = f"{API}/storefronts/resolve?host={DOMAIN}"
    assert (await seller.get(resolve)).status_code == 404


async def test_a_domain_belongs_to_whoever_controls_its_dns(
    seller: AsyncClient,
    gateway,  # noqa: F811
    dns: dict,
    make_client: ClientFactory,
) -> None:
    await subscribe(seller, gateway)
    await connect(seller, dns)
    other = await make_client()
    await make_seller(other, email="emeka@example.com")
    await subscribe(other, gateway)
    res = await other.post(f"{API}/seller/storefront/domain", json={"hostname": DOMAIN})
    claim = res.json()["domain"]
    res = await other.post(f"{API}/seller/storefront/domain/verify")
    assert res.json()["domain"]["status"] == "pending_dns"  # no proof, no domain

    point(dns, claim)  # the DNS now carries the other store's record
    res = await other.post(f"{API}/seller/storefront/domain/verify")
    assert res.json()["domain"]["status"] == "active"
    resolved = await other.get(f"{API}/storefronts/resolve?host={DOMAIN}")
    assert resolved.json()["slug"] == "store-emeka"


# ---------- signing in on a store's domain ----------


@pytest.fixture
async def live_domain(seller: AsyncClient, gateway, dns: dict) -> None:  # noqa: F811
    await subscribe(seller, gateway)
    await connect(seller, dns)


async def begin(on_domain: AsyncClient) -> str:
    res = await on_domain.get(
        f"{API}/storefront-session/start", params={"return": "/about"}, headers=HOST
    )
    assert res.status_code == 303, res.text
    query = parse_qs(urlsplit(res.headers["location"]).query)
    assert query["domain"] == [DOMAIN] and query["return"] == ["/about"]
    return query["state"][0]


async def approve(buyer: AsyncClient, state: str, path: str = "/about") -> str:
    res = await buyer.post(
        f"{API}/me/handoff", json={"domain": DOMAIN, "state": state, "return_path": path}
    )
    assert res.status_code == 200, res.text
    url = urlsplit(res.json()["url"])
    assert url.hostname == DOMAIN
    return parse_qs(url.query)["code"][0]


async def complete(on_domain: AsyncClient, code: str, headers=HOST):
    return await on_domain.get(
        f"{API}/storefront-session/complete", params={"code": code}, headers=headers
    )


async def test_signing_in_on_a_domain(live_domain, make_client: ClientFactory) -> None:
    buyer, on_domain = await make_client(), await make_client()
    await register(buyer, email="bisi@example.com", full_name="Bisi Adeyemi")
    anonymous = await buyer.get(f"{API}/me/handoff?domain={DOMAIN}")
    assert anonymous.json()["store_name"] == "Store s"

    code = await approve(buyer, await begin(on_domain))
    res = await complete(on_domain, code)
    assert res.status_code == 303 and res.headers["location"] == "/about"
    cookie = res.headers.get_list("set-cookie")
    token_cookie = next(c for c in cookie if c.startswith("cartopia_sf="))
    assert "HttpOnly" in token_cookie and "Domain=" not in token_cookie
    who = await on_domain.get(f"{API}/storefront-session", headers=HOST)
    assert who.json() == {"name": "Bisi"}

    # The code worked once.
    replay = await complete(on_domain, code)
    assert replay.headers["location"] == "/?signin=failed"

    # Signing out of Cartopia signs out of the domain too.
    await buyer.post(f"{API}/auth/logout")
    who = await on_domain.get(f"{API}/storefront-session", headers=HOST)
    assert who.json() == {"name": None}


async def test_the_domain_cookie_opens_nothing_else(
    live_domain, make_client: ClientFactory
) -> None:
    buyer, on_domain = await make_client(), await make_client()
    await register(buyer, email="bisi@example.com")
    await complete(on_domain, await approve(buyer, await begin(on_domain)))
    token = on_domain.cookies["cartopia_sf"]

    thief = await make_client()
    for headers in ({"Authorization": f"Bearer {token}"}, {"Cookie": f"cartopia_at={token}"}):
        for path in ("/me/orders", "/me/addresses", "/me/notifications", "/me/personalization"):
            res = await thief.get(f"{API}{path}", headers=headers)
            assert res.status_code == 401, (path, res.status_code)
    # And it only means anything on the domain it was made for.
    elsewhere = await on_domain.get(
        f"{API}/storefront-session", headers={"x-storefront-host": "other.test"}
    )
    assert elsewhere.json() == {"name": None}


async def test_a_code_needs_the_same_browser_and_domain(
    live_domain, make_client: ClientFactory
) -> None:
    attacker, attacker_tab, victim = [await make_client() for _ in range(3)]
    await register(attacker, email="mallory@example.com")
    code = await approve(attacker, await begin(attacker_tab))
    await begin(victim)  # the victim has their own one-off value
    res = await complete(victim, code)  # tricked into opening the attacker's link
    assert res.headers["location"] == "/?signin=failed" and "cartopia_sf" not in victim.cookies

    code = await approve(attacker, await begin(attacker_tab))
    wrong = await complete(attacker_tab, code, headers={"x-storefront-host": "other.test"})
    assert wrong.status_code == 404


async def test_return_addresses_stay_on_the_domain(live_domain, make_client: ClientFactory) -> None:
    buyer, on_domain = await make_client(), await make_client()
    await register(buyer, email="bisi@example.com")
    for path in ("//evil.example.com", "https://evil.example.com", "/\\evil.example.com"):
        code = await approve(buyer, await begin(on_domain), path)
        assert (await complete(on_domain, code)).headers["location"] == "/"


async def test_browsing_on_the_domain_counts_for_the_shopper(
    live_domain, make_client: ClientFactory
) -> None:
    buyer, on_domain = await make_client(), await make_client()
    user = await register(buyer, email="bisi@example.com")
    await complete(on_domain, await approve(buyer, await begin(on_domain)))
    origin = {"origin": settings.host_url(DOMAIN), "content-type": "application/json", **HOST}
    event = {
        "session_id": "11111111-1111-4111-8111-111111111111",
        "events": [{"type": "view_store", "properties": {"store": STORE}}],
    }
    res = await on_domain.post(f"{API}/events", content=json.dumps(event), headers=origin)
    assert res.status_code == 204, res.text
    assert str((await row(UserEvent, UserEvent.user_id.is_not(None))).user_id) == user["id"]
    # The domain's origin is trusted for nothing beyond that.
    for path in ["/auth/login", "/cart/items", "/checkout", "/me/orders/x/cancel"]:
        blocked = await on_domain.post(f"{API}{path}", json={}, headers=origin)
        assert blocked.status_code == 403, path
    stranger = await on_domain.post(
        f"{API}/events", content=json.dumps(event), headers={"origin": "http://evil.test:3000"}
    )
    assert stranger.status_code == 403
    assert (await on_domain.delete(f"{API}/storefront-session", headers=origin)).status_code == 204
    assert "cartopia_sf" not in on_domain.cookies
