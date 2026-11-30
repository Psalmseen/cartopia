from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

from sqlalchemy import BigInteger, DateTime, ForeignKey, Index, String, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, pg_enum


class EventType(StrEnum):
    VIEW_PRODUCT = "view_product"
    VIEW_CATEGORY = "view_category"
    VIEW_STORE = "view_store"
    SEARCH = "search"
    CLICK_SUGGESTION = "click_suggestion"
    SHARE_PRODUCT = "share_product"
    WISHLIST_ADD = "wishlist_add"
    ADD_TO_CART = "add_to_cart"
    PURCHASE = "purchase"
    REVIEW = "review"
    CHAT_STARTED = "chat_started"  # asked a seller about a product
    AVAILABILITY_ASKED = "availability_asked"
    OFFER_MADE = "offer_made"


class UserEvent(Base):
    """The buyer's digital footprint (plan §5.2 tier T0). Anonymous visitors are tracked by a
    random session id; events are attached to the account once they sign in."""

    __tablename__ = "user_events"
    __table_args__ = (
        Index("ix_user_events_user_created", "user_id", "created_at"),
        Index("ix_user_events_session_created", "session_id", "created_at"),
        Index("ix_user_events_type_created", "event_type", "created_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    session_id: Mapped[UUID]
    event_type: Mapped[EventType] = mapped_column(pg_enum(EventType, "event_type"))
    product_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("products.id", ondelete="SET NULL"), index=True
    )
    category_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("categories.id", ondelete="SET NULL")
    )
    query: Mapped[str | None] = mapped_column(String(200))
    properties: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
