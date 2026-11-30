"""Product reviews from verified purchases, and the prompts that ask for them (plan §5.3)."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, SmallInteger, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin, pg_enum
from app.models.commerce import OrderItem
from app.models.user import User


class PromptStatus(StrEnum):
    PENDING = "pending"
    SUBMITTED = "submitted"
    DISMISSED = "dismissed"  # "don't ask again"; the item can still be reviewed from the order


class ReviewPrompt(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "review_prompts"
    __table_args__ = (Index("ix_review_prompts_user_status", "user_id", "status"),)

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    order_item_id: Mapped[UUID] = mapped_column(
        ForeignKey("order_items.id", ondelete="CASCADE"), unique=True
    )
    status: Mapped[PromptStatus] = mapped_column(
        pg_enum(PromptStatus, "review_prompt_status"), default=PromptStatus.PENDING
    )
    remind_after: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    item: Mapped[OrderItem] = relationship()


class Review(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One per bought item."""

    __tablename__ = "reviews"
    __table_args__ = (
        CheckConstraint("rating BETWEEN 1 AND 5", name="rating_range"),
        Index("ix_reviews_product_visible", "product_id", "hidden_at", "created_at"),
        Index("ix_reviews_seller_created", "seller_id", "created_at"),
    )

    order_item_id: Mapped[UUID] = mapped_column(
        ForeignKey("order_items.id", ondelete="CASCADE"), unique=True
    )
    product_id: Mapped[UUID | None] = mapped_column(ForeignKey("products.id", ondelete="SET NULL"))
    seller_id: Mapped[UUID] = mapped_column(ForeignKey("seller_profiles.id", ondelete="CASCADE"))
    buyer_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    rating: Mapped[int] = mapped_column(SmallInteger)
    comment: Mapped[str] = mapped_column(Text, default="", server_default="")
    # [{"id", "key_full", "key_thumb"}]
    photos: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list, server_default="[]")
    edited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    seller_reply: Mapped[str | None] = mapped_column(String(1000))
    replied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Removed by an admin: not shown and not counted.
    hidden_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    hidden_reason: Mapped[str | None] = mapped_column(String(500))

    buyer: Mapped[User] = relationship()
    item: Mapped[OrderItem] = relationship()
