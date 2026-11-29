from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin, pg_enum
from app.models.seller_profile import SellerProfile


class StorefrontPlan(StrEnum):
    FREE = "free"
    PREMIUM = "premium"  # custom domain + section builder (plan Phase 12)


class Storefront(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A seller's branded site (plan §5.14). Sellers edit `draft_config`; publishing copies it
    to `published_config`, which is what visitors see."""

    __tablename__ = "storefronts"

    seller_id: Mapped[UUID] = mapped_column(
        ForeignKey("seller_profiles.id", ondelete="CASCADE"), unique=True
    )
    plan: Mapped[StorefrontPlan] = mapped_column(
        pg_enum(StorefrontPlan, "storefront_plan"),
        default=StorefrontPlan.FREE,
        server_default=StorefrontPlan.FREE.value,
    )
    draft_config: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default="{}")
    published_config: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    seller: Mapped[SellerProfile] = relationship()
