from __future__ import annotations

import secrets
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import ARRAY, CITEXT, JSONB, TSVECTOR
from sqlalchemy.orm import Mapped, deferred, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin, pg_enum
from app.models.category import Category
from app.models.seller_profile import SellerProfile


class FulfilmentType(StrEnum):
    IN_STOCK = "in_stock"  # seller holds stock: buyers add to cart directly
    ON_REQUEST = "on_request"  # pre-order: buyer must confirm availability first (plan §5.9)


class ProductStatus(StrEnum):
    DRAFT = "draft"
    ACTIVE = "active"  # listed (visible only while the seller is verified)
    ARCHIVED = "archived"


class ProductCondition(StrEnum):
    NEW = "new"
    USED = "used"  # "Tokunbo" / foreign used
    REFURBISHED = "refurbished"


# No look-alike letters or digits (0/o, 1/l/i): short links get read out and typed.
SHORT_CODE_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"


def new_short_code() -> str:
    return "".join(secrets.choice(SHORT_CODE_ALPHABET) for _ in range(6))


class Product(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "products"
    __table_args__ = (
        CheckConstraint(
            "fulfilment_type <> 'on_request' OR lead_time_days IS NOT NULL",
            name="lead_time_for_on_request",
        ),
        # Search and listing indexes. Declared here so autogenerate never drops them.
        Index("ix_products_search_vector", "search_vector", postgresql_using="gin"),
        Index(
            "ix_products_title_trgm",
            "title",
            postgresql_using="gin",
            postgresql_ops={"title": "gin_trgm_ops"},
        ),
        Index("ix_products_status_category", "status", "category_id"),
        Index("ix_products_status_price_min", "status", "price_min"),
        Index("ix_products_status_rating", "status", "rating_avg", "rating_count"),
    )

    seller_id: Mapped[UUID] = mapped_column(
        ForeignKey("seller_profiles.id", ondelete="CASCADE"), index=True
    )
    category_id: Mapped[UUID] = mapped_column(
        ForeignKey("categories.id", ondelete="RESTRICT"), index=True
    )
    title: Mapped[str] = mapped_column(String(140))
    slug: Mapped[str] = mapped_column(CITEXT, unique=True)
    # The short link to share: cartopia.ng/p/<short_code>
    short_code: Mapped[str] = mapped_column(String(8), unique=True, default=new_short_code)
    description: Mapped[str] = mapped_column(Text, default="", server_default="")
    brand: Mapped[str | None] = mapped_column(String(60))
    condition: Mapped[ProductCondition] = mapped_column(
        pg_enum(ProductCondition, "product_condition"), default=ProductCondition.NEW
    )
    tags: Mapped[list[str]] = mapped_column(ARRAY(String(30)), default=list, server_default="{}")

    fulfilment_type: Mapped[FulfilmentType] = mapped_column(
        pg_enum(FulfilmentType, "fulfilment_type"), default=FulfilmentType.IN_STOCK
    )
    lead_time_days: Mapped[int | None] = mapped_column(Integer)
    is_negotiable: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    allow_instalments: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    is_returnable: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")

    # Variant option definitions, e.g. [{"name": "Size", "values": ["S", "M"]}]. Max 3.
    options: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list, server_default="[]")
    status: Mapped[ProductStatus] = mapped_column(
        pg_enum(ProductStatus, "product_status"), default=ProductStatus.DRAFT, index=True
    )
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    # ---- Listing/search fields, maintained by DB triggers (migration "marketplace search") ----
    search_vector: Mapped[str | None] = deferred(mapped_column(TSVECTOR))
    price_min: Mapped[int | None] = mapped_column(BigInteger)  # cheapest active variant
    price_max: Mapped[int | None] = mapped_column(BigInteger)
    in_stock: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    view_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    # Pre-computed from visible reviews (plan §5.3), updated whenever one changes.
    rating_avg: Mapped[Decimal | None] = mapped_column(Numeric(3, 2))
    rating_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")

    seller: Mapped[SellerProfile] = relationship()
    category: Mapped[Category] = relationship()
    variants: Mapped[list[ProductVariant]] = relationship(
        back_populates="product", cascade="all, delete-orphan", order_by="ProductVariant.position"
    )
    images: Mapped[list[ProductImage]] = relationship(
        back_populates="product", cascade="all, delete-orphan", order_by="ProductImage.position"
    )


class ProductVariant(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A purchasable SKU. Simple products have exactly one variant with empty `option_values`.
    Prices are integer kobo (plan §4)."""

    __tablename__ = "product_variants"
    __table_args__ = (
        CheckConstraint("price > 0", name="price_positive"),
        CheckConstraint(
            "compare_at_price IS NULL OR compare_at_price > price", name="compare_above_price"
        ),
        CheckConstraint(
            "min_offer_price IS NULL OR (min_offer_price > 0 AND min_offer_price <= price)",
            name="min_offer_valid",
        ),
        CheckConstraint("stock_quantity IS NULL OR stock_quantity >= 0", name="stock_nonneg"),
    )

    product_id: Mapped[UUID] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE"), index=True
    )
    option_values: Mapped[dict[str, str]] = mapped_column(JSONB, default=dict, server_default="{}")
    sku: Mapped[str | None] = mapped_column(String(64))
    price: Mapped[int] = mapped_column(BigInteger)
    compare_at_price: Mapped[int | None] = mapped_column(BigInteger)
    min_offer_price: Mapped[int | None] = mapped_column(BigInteger)  # hidden floor (plan §5.10)
    stock_quantity: Mapped[int | None] = mapped_column(Integer)  # None for on_request products
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    position: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    price_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    product: Mapped[Product] = relationship(back_populates="variants")


class ProductImage(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "product_images"

    product_id: Mapped[UUID] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE"), index=True
    )
    key_full: Mapped[str] = mapped_column(String(255))  # ≤1600px webp
    key_thumb: Mapped[str] = mapped_column(String(255))  # 480px webp
    width: Mapped[int] = mapped_column(Integer)
    height: Mapped[int] = mapped_column(Integer)
    alt: Mapped[str | None] = mapped_column(String(140))
    position: Mapped[int] = mapped_column(Integer, default=0, server_default="0")

    product: Mapped[Product] = relationship(back_populates="images")


class PriceHistory(UUIDPrimaryKeyMixin, Base):
    """Every price change on a variant (plan §5.10). Orders/quotes snapshot prices separately."""

    __tablename__ = "price_history"
    __table_args__ = (UniqueConstraint("variant_id", "changed_at"),)

    variant_id: Mapped[UUID] = mapped_column(
        ForeignKey("product_variants.id", ondelete="CASCADE"), index=True
    )
    old_price: Mapped[int] = mapped_column(BigInteger)
    new_price: Mapped[int] = mapped_column(BigInteger)
    changed_by_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
