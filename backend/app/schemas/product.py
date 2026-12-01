from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models import FulfilmentType, ProductCondition, ProductStatus

MAX_OPTIONS = 3
MAX_VARIANTS = 100
MAX_PRICE_KOBO = 1_000_000_000_00  # ₦1bn sanity cap

Kobo = Annotated[int, Field(gt=0, le=MAX_PRICE_KOBO, description="Amount in kobo (₦1 = 100)")]
Name30 = Annotated[str, Field(min_length=1, max_length=30)]


def _squash(v: str) -> str:
    return " ".join(v.split())


class OptionDef(BaseModel):
    name: Name30
    values: list[Name30] = Field(min_length=1, max_length=30)

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        return _squash(v)

    @field_validator("values")
    @classmethod
    def _values(cls, v: list[str]) -> list[str]:
        cleaned = [_squash(x) for x in v]
        if len({x.lower() for x in cleaned}) != len(cleaned):
            raise ValueError("Option values must be unique")
        return cleaned


class VariantIn(BaseModel):
    id: UUID | None = None
    option_values: dict[str, str] = Field(default_factory=dict)
    sku: str | None = Field(default=None, max_length=64)
    price: Kobo
    compare_at_price: Kobo | None = None
    min_offer_price: Kobo | None = None
    stock_quantity: int | None = Field(default=None, ge=0, le=1_000_000)
    is_active: bool = True

    @model_validator(mode="after")
    def _prices(self) -> "VariantIn":
        if self.compare_at_price is not None and self.compare_at_price <= self.price:
            raise ValueError("The 'was' price must be higher than the selling price")
        if self.min_offer_price is not None and self.min_offer_price > self.price:
            raise ValueError("The lowest offer you'll accept can't be above the price")
        return self


class ProductIn(BaseModel):
    title: str = Field(min_length=3, max_length=140)
    category_id: UUID
    description: str = Field(default="", max_length=5000)
    brand: str | None = Field(default=None, max_length=60)
    condition: ProductCondition = ProductCondition.NEW
    tags: list[Annotated[str, Field(min_length=1, max_length=30)]] = Field(
        default_factory=list, max_length=10
    )
    fulfilment_type: FulfilmentType = FulfilmentType.IN_STOCK
    lead_time_days: int | None = Field(default=None, ge=1, le=60)
    is_negotiable: bool = False
    allow_instalments: bool = True
    is_returnable: bool = True
    options: list[OptionDef] = Field(default_factory=list, max_length=MAX_OPTIONS)
    variants: list[VariantIn] = Field(min_length=1, max_length=MAX_VARIANTS)

    @field_validator("title")
    @classmethod
    def _title(cls, v: str) -> str:
        return _squash(v)

    @field_validator("tags")
    @classmethod
    def _tags(cls, v: list[str]) -> list[str]:
        seen: dict[str, str] = {}
        for t in v:
            seen.setdefault(t.strip().lower(), t.strip().lower())
        return list(seen.values())

    @model_validator(mode="after")
    def _consistency(self) -> "ProductIn":
        if self.fulfilment_type == FulfilmentType.ON_REQUEST:
            if self.lead_time_days is None:
                raise ValueError("Pre-order products need an estimated lead time")
            for v in self.variants:
                v.stock_quantity = None  # stock isn't tracked for pre-order items
        else:
            self.lead_time_days = None
            for v in self.variants:
                if v.stock_quantity is None:
                    v.stock_quantity = 0
        if not self.is_negotiable:
            for v in self.variants:
                v.min_offer_price = None

        names = [o.name.lower() for o in self.options]
        if len(set(names)) != len(names):
            raise ValueError("Option names must be unique")
        if not self.options:
            if len(self.variants) != 1 or self.variants[0].option_values:
                raise ValueError("A product without options must have exactly one variant")
            return self

        allowed = {o.name: set(o.values) for o in self.options}
        combos: set[tuple[str, ...]] = set()
        for v in self.variants:
            if set(v.option_values) != set(allowed):
                raise ValueError("Every variant must choose a value for each option")
            for name, value in v.option_values.items():
                if value not in allowed[name]:
                    raise ValueError(f"'{value}' isn't a value of option '{name}'")
            combo = tuple(v.option_values[o.name] for o in self.options)
            if combo in combos:
                raise ValueError(f"Duplicate variant: {' / '.join(combo)}")
            combos.add(combo)
        return self


class CategoryRef(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    name: str
    slug: str


class CategoryNode(CategoryRef):
    icon: str | None
    children: list["CategoryNode"] = Field(default_factory=list)


class ImageOut(BaseModel):
    id: UUID
    url: str
    thumb_url: str
    width: int
    height: int
    alt: str | None
    position: int


class VariantOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    option_values: dict[str, str]
    label: str
    sku: str | None
    price: int
    compare_at_price: int | None
    min_offer_price: int | None
    stock_quantity: int | None
    is_active: bool
    price_updated_at: datetime | None


class ProductOut(BaseModel):
    """Seller's full view of a product (includes hidden fields like min_offer_price)."""

    id: UUID
    title: str
    slug: str
    short_code: str
    description: str
    brand: str | None
    condition: ProductCondition
    tags: list[str]
    category: CategoryRef
    fulfilment_type: FulfilmentType
    lead_time_days: int | None
    is_negotiable: bool
    allow_instalments: bool
    is_returnable: bool
    options: list[OptionDef]
    status: ProductStatus
    published_at: datetime | None
    created_at: datetime
    updated_at: datetime
    variants: list[VariantOut]
    images: list[ImageOut]
    publish_blockers: list[str]


class ProductListItem(BaseModel):
    id: UUID
    title: str
    slug: str
    short_code: str
    status: ProductStatus
    fulfilment_type: FulfilmentType
    is_negotiable: bool
    thumb_url: str | None
    price_min: int
    price_max: int
    total_stock: int | None
    updated_at: datetime
    variants: list[VariantOut]


class ProductPage(BaseModel):
    items: list[ProductListItem]
    total: int
    counts: dict[str, int]


class PriceUpdateIn(BaseModel):
    price: Kobo
    compare_at_price: Kobo | None = None


class StockUpdateIn(BaseModel):
    stock_quantity: int = Field(ge=0, le=1_000_000)


class BulkPriceIn(BaseModel):
    variant_ids: list[UUID] = Field(min_length=1, max_length=500)
    mode: Literal["percent", "amount", "set"]
    value: float = Field(description="percent: e.g. 10 or -5; amount/set: kobo")
    round_to_naira: Literal[1, 10, 50, 100, 500, 1000] = 1

    @model_validator(mode="after")
    def _value(self) -> "BulkPriceIn":
        if self.mode == "percent" and not -90 <= self.value <= 500:
            raise ValueError("Percentage change must be between -90% and +500%")
        if self.mode == "set" and self.value <= 0:
            raise ValueError("Price must be greater than zero")
        return self


class BulkPriceResult(BaseModel):
    updated: int
    variants: list[VariantOut]


class PriceHistoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    old_price: int
    new_price: int
    changed_at: datetime


class ImageOrderIn(BaseModel):
    image_ids: list[UUID] = Field(min_length=1, max_length=20)


class PublicSeller(BaseModel):
    store_name: str
    slug: str
    state: str
    city: str


class PublicVariant(BaseModel):
    id: UUID
    option_values: dict[str, str]
    label: str
    price: int
    compare_at_price: int | None
    in_stock: bool
    price_updated_at: datetime | None


class PublicProductOut(BaseModel):
    """Buyer-facing product. Never exposes min_offer_price, stock counts or SKUs."""

    id: UUID
    title: str
    slug: str
    short_code: str
    description: str
    brand: str | None
    condition: ProductCondition
    category: CategoryRef
    fulfilment_type: FulfilmentType
    lead_time_days: int | None
    is_negotiable: bool
    allow_instalments: bool
    is_returnable: bool
    options: list[OptionDef]
    variants: list[PublicVariant]
    images: list[ImageOut]
    rating_avg: float | None
    rating_count: int
    seller: PublicSeller


class ShortLinkOut(BaseModel):
    slug: str
