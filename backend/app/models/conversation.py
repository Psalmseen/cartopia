from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin, pg_enum
from app.models.seller_profile import SellerProfile
from app.models.user import User


class MessageType(StrEnum):
    TEXT = "text"
    IMAGE = "image"
    PRODUCT = "product"  # "asking about" card
    SYSTEM = "system"
    REQUEST = "request"  # availability / instalment request card (plan §5.9)
    OFFER = "offer"
    QUOTE = "quote"


class ReportStatus(StrEnum):
    OPEN = "open"
    RESOLVED = "resolved"


class Conversation(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One thread per buyer and store (plan §5.12)."""

    __tablename__ = "conversations"
    __table_args__ = (
        UniqueConstraint("buyer_id", "seller_id", name="uq_conversations_buyer_seller"),
        Index("ix_conversations_seller_last", "seller_id", "last_message_at"),
        Index("ix_conversations_buyer_last", "buyer_id", "last_message_at"),
    )

    buyer_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    seller_id: Mapped[UUID] = mapped_column(ForeignKey("seller_profiles.id", ondelete="CASCADE"))
    last_message_id: Mapped[int | None] = mapped_column(BigInteger)
    last_message_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Read receipts: the newest message each side has seen.
    buyer_last_read_id: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    seller_last_read_id: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    buyer_blocked: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    seller_blocked: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")

    buyer: Mapped[User] = relationship(foreign_keys=[buyer_id])
    seller: Mapped[SellerProfile] = relationship()


class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (
        Index("ix_messages_conversation_id_id", "conversation_id", "id"),
        # Retrying a send with the same client_id never creates a duplicate.
        UniqueConstraint("sender_id", "client_id", name="uq_messages_sender_client"),
    )

    # Sequential, so it orders a thread and serves as the pagination/read cursor.
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    conversation_id: Mapped[UUID] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE")
    )
    sender_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    type: Mapped[MessageType] = mapped_column(pg_enum(MessageType, "message_type"))
    body: Mapped[str] = mapped_column(Text, default="", server_default="")
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default="{}")
    # Looks like it moves payment off the platform: show a safety warning.
    flagged: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    client_id: Mapped[UUID | None]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ConversationReport(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "conversation_reports"
    __table_args__ = (Index("ix_conversation_reports_status", "status", "created_at"),)

    conversation_id: Mapped[UUID] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), index=True
    )
    reporter_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    reason: Mapped[str] = mapped_column(String(500))
    status: Mapped[ReportStatus] = mapped_column(
        pg_enum(ReportStatus, "report_status"),
        default=ReportStatus.OPEN,
        server_default=ReportStatus.OPEN.value,
    )
    resolution_note: Mapped[str | None] = mapped_column(String(500))
    resolved_by_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
