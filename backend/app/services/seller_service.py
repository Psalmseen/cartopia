import re
import unicodedata
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import BusinessType, DocumentType, SellerProfile, VerificationStatus

# Slugs become subdomains ({slug}.cartopia.ng, plan §5.14), so block names that clash with
# app routes, infrastructure hostnames, or that could look official.
RESERVED_SLUGS = {
    "admin", "api", "app", "cartopia", "seller", "sellers", "sell", "shop", "store", "stores",
    "support", "help", "account", "accounts", "login", "register", "inbox", "checkout", "cart",
    "products", "search", "www", "mail", "email", "smtp", "ftp", "cdn", "static", "assets",
    "media", "img", "images", "status", "blog", "docs", "dev", "staging", "test", "beta", "m",
    "mobile", "auth", "id", "pay", "payments", "billing", "secure", "official", "team",
}  # fmt: skip

EDITABLE_STATUSES = {VerificationStatus.DRAFT, VerificationStatus.REJECTED}


class SellerStateError(Exception):
    pass


def slugify(text: str) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    text = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return text[:40].strip("-") or "store"


async def slug_available(session: AsyncSession, slug: str, exclude: SellerProfile | None) -> bool:
    if slug in RESERVED_SLUGS:
        return False
    existing = await session.scalar(select(SellerProfile).where(SellerProfile.slug == slug))
    return existing is None or (exclude is not None and existing.id == exclude.id)


async def unique_slug(session: AsyncSession, base: str, exclude: SellerProfile | None) -> str:
    base = slugify(base)
    if len(base) < 3:
        base = f"{base}-store"
    candidate, n = base, 2
    while not await slug_available(session, candidate, exclude):
        candidate = f"{base[:36]}-{n}"
        n += 1
    return candidate


def required_documents(profile: SellerProfile) -> list[DocumentType]:
    docs = [DocumentType.GOVERNMENT_ID, DocumentType.SELFIE]
    if profile.business_type == BusinessType.REGISTERED_BUSINESS:
        docs.append(DocumentType.CAC_CERTIFICATE)
    return docs


def missing_documents(profile: SellerProfile) -> list[DocumentType]:
    have = {d.doc_type for d in profile.documents}
    return [d for d in required_documents(profile) if d not in have]


def ensure_editable(profile: SellerProfile) -> None:
    if profile.verification_status not in EDITABLE_STATUSES:
        raise SellerStateError(
            "Your application is under review or already approved and can't be edited."
        )


def submit(profile: SellerProfile) -> None:
    ensure_editable(profile)
    if missing := missing_documents(profile):
        names = ", ".join(d.value.replace("_", " ") for d in missing)
        raise SellerStateError(f"Upload the required documents first: {names}")
    profile.verification_status = VerificationStatus.PENDING
    profile.submitted_at = datetime.now(UTC)
    profile.rejection_reason = None


def review(profile: SellerProfile, reviewer_id, approve: bool, reason: str | None = None) -> None:
    if profile.verification_status != VerificationStatus.PENDING:
        raise SellerStateError("Only pending applications can be reviewed.")
    profile.verification_status = (
        VerificationStatus.VERIFIED if approve else VerificationStatus.REJECTED
    )
    profile.rejection_reason = None if approve else reason
    profile.reviewed_at = datetime.now(UTC)
    profile.reviewed_by_id = reviewer_id
