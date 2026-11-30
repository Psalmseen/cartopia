"""Storefront configuration (plan §5.14).

Everything a seller can set is typed and validated: colours are strict hex, fonts come from a
fixed list, and social links are handles (never free-form URLs), so nothing a seller enters can
inject CSS, markup or a script URL into the storefront.
"""

import re
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, Field, StringConstraints, field_validator

from app.schemas.marketplace import ProductCard
from app.utils.phone import normalize_ng_phone

HexColor = Annotated[str, StringConstraints(pattern=r"^#[0-9a-fA-F]{6}$", to_lower=True)]
FontChoice = Literal["geist", "inter", "poppins", "lora", "playfair", "space-grotesk", "nunito"]
Corners = Literal["sharp", "rounded", "pill"]
ColorMode = Literal["auto", "light", "dark"]
AssetKind = Literal["logo", "banner"]

_HANDLE = re.compile(r"^[A-Za-z0-9._-]{1,50}$")


class BrandConfig(BaseModel):
    primary: HexColor = "#0d6e4f"
    accent: HexColor = "#f59e0b"
    font: FontChoice = "geist"
    corners: Corners = "rounded"
    mode: ColorMode = "auto"


class ContentConfig(BaseModel):
    tagline: str = Field(default="", max_length=120)
    announcement: str = Field(default="", max_length=140)
    about: str = Field(default="", max_length=2000)

    @field_validator("tagline", "announcement")
    @classmethod
    def _one_line(cls, v: str) -> str:
        return " ".join(v.split())


class SocialConfig(BaseModel):
    whatsapp: str | None = None
    instagram: str | None = None
    tiktok: str | None = None
    facebook: str | None = None

    @field_validator("whatsapp")
    @classmethod
    def _whatsapp(cls, v: str | None) -> str | None:
        return normalize_ng_phone(v) if v and v.strip() else None

    @field_validator("instagram", "tiktok", "facebook")
    @classmethod
    def _handle(cls, v: str | None) -> str | None:
        v = (v or "").strip().removeprefix("@")
        if not v:
            return None
        if not _HANDLE.match(v):
            raise ValueError("Enter just your username, e.g. mamankechi (not a link)")
        return v


# ---------- page sections (premium) ----------

MAX_SECTIONS = 20
SectionId = Annotated[str, StringConstraints(pattern=r"^[a-z0-9-]{4,36}$")]
Heading = Annotated[str, StringConstraints(strip_whitespace=True, max_length=60)]


class _Section(BaseModel):
    id: SectionId
    hidden: bool = False


class HeroSection(_Section):
    type: Literal["hero"]
    title: str = Field(default="", max_length=80)  # empty: the store's name
    subtitle: str = Field(default="", max_length=160)  # empty: the tagline
    button_label: str = Field(default="", max_length=30)  # empty: "Shop now"


class AnnouncementSection(_Section):
    type: Literal["announcement"]
    text: str = Field(default="", max_length=160)


class FeaturedSection(_Section):
    type: Literal["featured"]
    title: Heading = "Featured"
    product_ids: list[UUID] = Field(default_factory=list, max_length=12)


class CollectionSection(_Section):
    """Everything in one category, or everything with one tag."""

    type: Literal["collection"]
    title: Heading = "Collection"
    category: Annotated[str, StringConstraints(pattern=r"^[a-z0-9-]{1,80}$")] | None = None
    tag: Annotated[str, StringConstraints(max_length=30)] | None = None
    limit: int = Field(default=8, ge=4, le=12)


class ProductsSection(_Section):
    type: Literal["products"]
    title: Heading = "Our products"
    limit: int = Field(default=12, ge=4, le=24)


class AboutSection(_Section):
    type: Literal["about"]
    title: Heading = ""  # empty: "About {store}"
    body: str = Field(default="", max_length=2000)  # empty: the store's description


class ReviewsSection(_Section):
    type: Literal["reviews"]
    title: Heading = "What buyers say"
    limit: int = Field(default=3, ge=2, le=6)


class ContactSection(_Section):
    type: Literal["contact"]
    title: Heading = "Get in touch"


class FaqItem(BaseModel):
    question: str = Field(max_length=120)
    answer: str = Field(max_length=600)


class FaqSection(_Section):
    type: Literal["faq"]
    title: Heading = "Questions"
    items: list[FaqItem] = Field(default_factory=list, max_length=12)


Section = Annotated[
    HeroSection
    | AnnouncementSection
    | FeaturedSection
    | CollectionSection
    | ProductsSection
    | AboutSection
    | ReviewsSection
    | ContactSection
    | FaqSection,
    Field(discriminator="type"),
]


class StorefrontConfigBase(BaseModel):
    brand: BrandConfig = Field(default_factory=BrandConfig)
    content: ContentConfig = Field(default_factory=ContentConfig)
    social: SocialConfig = Field(default_factory=SocialConfig)


class StorefrontConfigIn(StorefrontConfigBase):
    """What the seller edits. Logo and banner are managed by the upload endpoints."""

    # Omitted: keep what's saved. An empty list goes back to the standard layout.
    sections: list[Section] | None = Field(default=None, max_length=MAX_SECTIONS)

    @field_validator("sections")
    @classmethod
    def _unique_ids(cls, v):
        if v is not None and len({s.id for s in v}) != len(v):
            raise ValueError("Two sections share the same id")
        return v


class StorefrontConfigOut(StorefrontConfigBase):
    logo_url: str | None = None
    banner_url: str | None = None


class SellerStorefrontConfig(StorefrontConfigOut):
    sections: list[Section] = Field(default_factory=list)


class StoreReview(BaseModel):
    rating: int
    comment: str
    reviewer: str
    product_title: str
    product_slug: str


class ResolvedSection(BaseModel):
    """A section with what it shows filled in."""

    section: Section
    products: list[ProductCard] = Field(default_factory=list)
    reviews: list[StoreReview] = Field(default_factory=list)
    rating_average: float | None = None
    rating_count: int = 0


class StoreLayoutOut(BaseModel):
    sections: list[ResolvedSection] | None  # null: use the standard layout


class ResolvedDomain(BaseModel):
    slug: str
    redirect: bool  # premium lapsed: send visitors to the store's Cartopia address


class StoreCollection(BaseModel):
    title: str
    products: list[ProductCard]


class StoreCategory(BaseModel):
    slug: str
    name: str
    count: int


class SectionOptionProduct(BaseModel):
    id: UUID
    title: str
    thumb_url: str | None


class SectionOptions(BaseModel):
    """What a seller can point a section at."""

    categories: list[StoreCategory]
    tags: list[str]
    products: list[SectionOptionProduct]


class PublicStorefront(BaseModel):
    slug: str
    store_name: str
    city: str
    state: str
    config: StorefrontConfigOut
    categories: list[StoreCategory]
    product_count: int
    updated_at: datetime | None
    premium: bool
    domain: str | None  # the store's own domain, while it works


class SellerStorefront(BaseModel):
    slug: str
    store_name: str
    verified: bool
    draft: SellerStorefrontConfig
    published: SellerStorefrontConfig | None
    published_at: datetime | None
    has_unpublished_changes: bool
    premium: bool
    domain: str | None


# ---------- premium: billing and custom domains ----------

SubscriptionState = Literal["pending", "active", "non_renewing", "past_due", "ended"]


class PremiumPriceOut(BaseModel):
    price: int  # kobo per month


class SubscriptionOut(BaseModel):
    status: SubscriptionState
    amount: int
    current_period_end: datetime | None


class ChargeOut(BaseModel):
    reference: str
    amount: int
    paid_at: datetime


class BillingOut(BaseModel):
    premium: bool
    premium_until: datetime | None
    price: int
    verified: bool
    subscription: SubscriptionOut | None  # the one that's running, if any
    charges: list[ChargeOut]


class CheckoutUrl(BaseModel):
    url: str


class PaymentConfirmIn(BaseModel):
    reference: str = Field(min_length=1, max_length=60)


class DnsRecord(BaseModel):
    type: Literal["CNAME", "TXT"]
    name: str
    value: str


class DomainOut(BaseModel):
    hostname: str
    status: Literal["pending_dns", "active", "failed"]
    problem: str | None
    records: list[DnsRecord]
    last_checked_at: datetime | None
    url: str


class SellerDomain(BaseModel):
    premium: bool
    domain: DomainOut | None
    addresses: list[str]  # for domains that need an A record instead of a CNAME


class DomainIn(BaseModel):
    hostname: str = Field(min_length=1, max_length=300)


class HandoffInfo(BaseModel):
    domain: str
    store_name: str


class HandoffIn(BaseModel):
    domain: str = Field(max_length=253)
    state: str = Field(pattern=r"^[0-9a-f]{64}$")
    return_path: str = Field(default="/", max_length=500)


class StorefrontShopper(BaseModel):
    name: str | None  # first name of whoever is signed in on this domain
