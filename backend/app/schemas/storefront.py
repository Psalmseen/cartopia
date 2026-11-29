"""Storefront configuration (plan §5.14).

Everything a seller can set is typed and validated: colours are strict hex, fonts come from a
fixed list, and social links are handles (never free-form URLs), so nothing a seller enters can
inject CSS, markup or a script URL into the storefront.
"""

import re
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints, field_validator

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


class StorefrontConfigIn(BaseModel):
    """What the seller edits. Logo and banner are managed by the upload endpoints."""

    brand: BrandConfig = Field(default_factory=BrandConfig)
    content: ContentConfig = Field(default_factory=ContentConfig)
    social: SocialConfig = Field(default_factory=SocialConfig)


class StorefrontConfigOut(StorefrontConfigIn):
    logo_url: str | None = None
    banner_url: str | None = None


class StoreCategory(BaseModel):
    slug: str
    name: str
    count: int


class PublicStorefront(BaseModel):
    slug: str
    store_name: str
    city: str
    state: str
    config: StorefrontConfigOut
    categories: list[StoreCategory]
    product_count: int
    updated_at: datetime | None


class SellerStorefront(BaseModel):
    slug: str
    store_name: str
    verified: bool
    draft: StorefrontConfigOut
    published: StorefrontConfigOut | None
    published_at: datetime | None
    has_unpublished_changes: bool
