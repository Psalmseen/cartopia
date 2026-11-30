"""Custom domains for premium stores (plan §5.14).

A domain serves a store only while a TXT record proves the seller controls it and it points at
Cartopia. The same test decides which names get a TLS certificate.
"""

import re
import secrets
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models import CustomDomain, DomainStatus, SellerProfile, Storefront, VerificationStatus
from app.services import dns_lookup, subscription_service
from app.services.errors import OrderError
from app.services.platform import Outbox, audit

# After premium lapses the domain keeps sending visitors to the store's Cartopia address.
REDIRECT_AFTER_LAPSE = timedelta(days=30)
# Scheduled checks in a row before a working domain is switched off (they're daily).
FAILURES_ALLOWED = 3
PENDING_GIVE_UP = timedelta(days=14)
PENDING_EVERY = timedelta(minutes=10)
ACTIVE_EVERY = timedelta(hours=24)

_LABEL = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")
_NEVER = ("localhost", "local", "internal", "arpa", "onion", "invalid")
_TEST_ONLY = ("test", "example")


def _now() -> datetime:
    return datetime.now(UTC)


def root_host() -> str:
    return settings.storefront_root_domain.split(":")[0].lower()


def clean_hostname(value: str) -> str:
    """Tidy what the seller typed (a pasted link is fine), or explain why it can't be used."""
    host = value.strip().lower().removeprefix("https://").removeprefix("http://")
    host = host.rstrip("/").rstrip(".")
    try:
        host = host.encode("idna").decode()
    except UnicodeError:
        host = ""
    labels = host.split(".")
    if (
        len(host) > 253
        or len(labels) < 2
        or not all(_LABEL.match(label) for label in labels)
        or not re.match(r"^(xn--[a-z0-9-]+|[a-z]{2,63})$", labels[-1])
    ):
        raise OrderError("Enter a domain you own, like shop.yourname.com.", 422)
    root = root_host()
    reserved = _NEVER
    if settings.environment in ("staging", "production"):
        reserved += _TEST_ONLY
    if (
        labels[-1] in reserved
        or host in (root, "cartopia.ng")
        or host.endswith((f".{root}", ".cartopia.ng"))
    ):
        raise OrderError("That address can't be used. Enter a domain you own.", 422)
    return host


def txt_name(hostname: str) -> str:
    return f"_cartopia.{hostname}"


def txt_value(domain: CustomDomain) -> str:
    return f"cartopia-verify={domain.token}"


def platform_ips() -> list[str]:
    return [ip.strip() for ip in settings.custom_domain_ips.split(",") if ip.strip()]


async def for_storefront(session: AsyncSession, storefront_id: UUID) -> CustomDomain | None:
    return await session.scalar(
        select(CustomDomain).where(CustomDomain.storefront_id == storefront_id)
    )


async def active_hostname(session: AsyncSession, storefront: Storefront | None) -> str | None:
    """The store's own domain while it's working and paid for."""
    if not subscription_service.is_premium(storefront):
        return None
    return await session.scalar(
        select(CustomDomain.hostname).where(
            CustomDomain.storefront_id == storefront.id,
            CustomDomain.status == DomainStatus.ACTIVE,
        )
    )


async def resolve(session: AsyncSession, hostname: str) -> tuple[str, bool] | None:
    """What a visitor to `hostname` gets: (store slug, whether to redirect to its Cartopia
    address because premium lapsed), or None."""
    row = (
        await session.execute(
            select(SellerProfile.slug, Storefront.premium_until)
            .select_from(CustomDomain)
            .join(Storefront, Storefront.id == CustomDomain.storefront_id)
            .join(SellerProfile, SellerProfile.id == Storefront.seller_id)
            .where(
                CustomDomain.hostname == hostname.lower().rstrip("."),
                CustomDomain.status == DomainStatus.ACTIVE,
                SellerProfile.verification_status == VerificationStatus.VERIFIED,
            )
        )
    ).first()
    if row is None or row.premium_until is None:
        return None
    if row.premium_until > _now():
        return row.slug, False
    return (row.slug, True) if row.premium_until + REDIRECT_AFTER_LAPSE > _now() else None


async def add(session: AsyncSession, storefront: Storefront, value: str) -> CustomDomain:
    """Connect a domain (replacing any other), waiting for its DNS records."""
    if not subscription_service.is_premium(storefront):
        raise OrderError("Your own domain is part of Premium.", 403)
    hostname = clean_hostname(value)
    current = await for_storefront(session, storefront.id)
    if current:
        if current.hostname == hostname:
            return current
        audit(session, "custom_domain", current.id, current.status.value, "removed")
        await session.delete(current)
        await session.flush()
    domain = CustomDomain(
        storefront_id=storefront.id, hostname=hostname, token=secrets.token_hex(16)
    )
    session.add(domain)
    await session.flush()
    return domain


async def _records(domain: CustomDomain) -> tuple[bool, bool]:
    """(the TXT record proves ownership, the name points at us)."""
    owned = txt_value(domain) in await dns_lookup.lookup(txt_name(domain.hostname), "TXT")
    points = settings.custom_domain_target in await dns_lookup.lookup(domain.hostname, "CNAME")
    if not points and (ours := platform_ips()):
        points = bool(set(ours) & set(await dns_lookup.lookup(domain.hostname, "A")))
    return owned, points


def _switch(session, domain: CustomDomain, status: DomainStatus) -> None:
    if domain.status != status:
        audit(session, "custom_domain", domain.id, domain.status.value, status.value)
        domain.status = status


async def _tell(session, outbox: Outbox, domain: CustomDomain, title: str, body: str) -> None:
    owner = await session.scalar(
        select(SellerProfile.user_id)
        .join(Storefront, Storefront.seller_id == SellerProfile.id)
        .where(Storefront.id == domain.storefront_id)
    )
    await outbox.add(
        session,
        owner,
        "domain",
        title,
        body,
        "/seller/storefront/domain",
        group_key=f"domain:{domain.id}",
    )


async def check(
    session: AsyncSession, outbox: Outbox, domain: CustomDomain, *, scheduled: bool = False
) -> None:
    """Look at the DNS records and move the domain to match. Only scheduled checks count towards
    switching a working domain off, so pressing "check" repeatedly can't."""
    domain.last_checked_at = _now()
    try:
        owned, points = await _records(domain)
    except dns_lookup.DnsUnavailable:
        domain.problem = "We couldn't read the DNS records just now. We'll try again."
        return

    if owned and points:
        other = await session.scalar(
            select(CustomDomain)
            .where(
                CustomDomain.hostname == domain.hostname,
                CustomDomain.status == DomainStatus.ACTIVE,
                CustomDomain.id != domain.id,
            )
            .with_for_update()
        )
        if other:
            try:
                still_theirs, _ = await _records(other)
            except dns_lookup.DnsUnavailable:
                still_theirs = True
            if still_theirs:
                domain.problem = "This domain is already connected to another store."
                return
            _switch(session, other, DomainStatus.FAILED)  # the domain changed hands
            other.problem = "The domain was connected to another store."
            await session.flush()
        newly = domain.status != DomainStatus.ACTIVE
        _switch(session, domain, DomainStatus.ACTIVE)
        domain.failures, domain.problem = 0, None
        domain.verified_at = domain.verified_at or _now()
        if newly:
            await _tell(
                session,
                outbox,
                domain,
                "Your domain is connected",
                f"{domain.hostname} now opens your store.",
            )
        return

    missing = []
    if not owned:
        missing.append("the TXT record")
    if not points:
        missing.append("the record pointing the domain to Cartopia")
    domain.problem = f"We can't see {' or '.join(missing)} yet. DNS changes can take a few hours."
    if domain.status == DomainStatus.ACTIVE:
        if scheduled:
            domain.failures += 1
        # Losing the proof of ownership switches it off at once when someone is looking.
        if domain.failures >= FAILURES_ALLOWED:
            _switch(session, domain, DomainStatus.FAILED)
            await _tell(
                session,
                outbox,
                domain,
                "Your domain stopped working",
                f"{domain.hostname} no longer has the DNS records it needs.",
            )
    elif (
        scheduled
        and domain.status == DomainStatus.PENDING
        and domain.created_at <= _now() - PENDING_GIVE_UP
    ):
        _switch(session, domain, DomainStatus.FAILED)


async def due_for_check(session: AsyncSession) -> list[UUID]:
    now = _now()
    last = CustomDomain.last_checked_at
    return list(
        await session.scalars(
            select(CustomDomain.id).where(
                or_(
                    (CustomDomain.status == DomainStatus.PENDING)
                    & or_(last.is_(None), last <= now - PENDING_EVERY),
                    (CustomDomain.status == DomainStatus.ACTIVE)
                    # A domain that's starting to fail is looked at daily too, not sooner.
                    & or_(last.is_(None), last <= now - ACTIVE_EVERY),
                )
            )
        )
    )


async def may_have_certificate(session: AsyncSession, hostname: str) -> bool:
    """Caddy asks this before getting a certificate, so strangers can't make us request them."""
    hostname = hostname.lower().rstrip(".")
    root = root_host()
    if hostname in (root, f"www.{root}", f"api.{root}", f"stores.{root}"):
        return True
    if hostname.endswith(f".{root}"):
        slug = hostname.removesuffix(f".{root}")
        return bool(
            await session.scalar(
                select(SellerProfile.id).where(
                    SellerProfile.slug == slug,
                    SellerProfile.verification_status == VerificationStatus.VERIFIED,
                )
            )
        )
    return await resolve(session, hostname) is not None
