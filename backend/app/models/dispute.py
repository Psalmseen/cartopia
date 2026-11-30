"""Disputes: something arrived wrong, damaged or not at all (plan §5.5)."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin, pg_enum


class DisputeReason(StrEnum):
    DAMAGED = "damaged"
    WRONG_ITEM = "wrong_item"
    MISSING_PARTS = "missing_parts"
    NOT_AS_DESCRIBED = "not_as_described"
    NOT_DELIVERED = "not_delivered"


class DisputeStatus(StrEnum):
    AWAITING_SELLER = "awaiting_seller"
    AWAITING_BUYER = "awaiting_buyer"  # the seller proposed something, or said no
    REPLACING = "replacing"  # a replacement is on its way
    ESCALATED = "escalated"  # waiting for an admin
    RESOLVED_BUYER = "resolved_buyer"
    RESOLVED_SELLER = "resolved_seller"
    CLOSED = "closed"  # withdrawn, or the buyer accepted a "no"


# While a dispute is in one of these, the seller's money for the order is held.
OPEN_DISPUTE = (
    DisputeStatus.AWAITING_SELLER,
    DisputeStatus.AWAITING_BUYER,
    DisputeStatus.REPLACING,
    DisputeStatus.ESCALATED,
)


class Remedy(StrEnum):
    RETURN_REFUND = "return_refund"  # send it back, then the money is returned
    REFUND = "refund"  # the money back, nothing to send
    PARTIAL_REFUND = "partial_refund"  # keep it, get some money back
    REPLACEMENT = "replacement"


class Party(StrEnum):
    BUYER = "buyer"
    SELLER = "seller"
    ADMIN = "admin"


class Dispute(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "disputes"
    __table_args__ = (
        Index(
            "uq_disputes_open_per_order",
            "seller_order_id",
            unique=True,
            postgresql_where=text(
                "status IN ('awaiting_seller', 'awaiting_buyer', 'replacing', 'escalated')"
            ),
        ),
        Index("ix_disputes_seller_status", "seller_id", "status"),
        Index("ix_disputes_status_deadline", "status", "deadline_at"),
    )

    reference: Mapped[str] = mapped_column(String(20), unique=True)
    seller_order_id: Mapped[UUID] = mapped_column(
        ForeignKey("seller_orders.id", ondelete="CASCADE"), index=True
    )
    buyer_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    seller_id: Mapped[UUID] = mapped_column(ForeignKey("seller_profiles.id", ondelete="CASCADE"))
    status: Mapped[DisputeStatus] = mapped_column(
        pg_enum(DisputeStatus, "dispute_status"), default=DisputeStatus.AWAITING_SELLER
    )
    reason: Mapped[DisputeReason] = mapped_column(pg_enum(DisputeReason, "dispute_reason"))
    description: Mapped[str] = mapped_column(String(2000))
    claim_amount: Mapped[int] = mapped_column(BigInteger)  # value of what's complained about
    proposal: Mapped[Remedy | None] = mapped_column(pg_enum(Remedy, "dispute_remedy"))
    proposal_amount: Mapped[int | None] = mapped_column(BigInteger)
    seller_note: Mapped[str | None] = mapped_column(String(1000))
    escalation: Mapped[str | None] = mapped_column(String(500))
    admin_note: Mapped[str | None] = mapped_column(String(500))
    resolution: Mapped[Remedy | None] = mapped_column(pg_enum(Remedy, "dispute_remedy"))
    resolved_amount: Mapped[int | None] = mapped_column(BigInteger)
    replacement_carrier: Mapped[str | None] = mapped_column(String(80))
    replacement_tracking: Mapped[str | None] = mapped_column(String(80))
    replacement_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deadline_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    seller_order: Mapped[SellerOrder] = relationship(back_populates="disputes")  # noqa: F821
    items: Mapped[list[DisputeItem]] = relationship(cascade="all, delete-orphan")
    messages: Mapped[list[DisputeMessage]] = relationship(
        cascade="all, delete-orphan", order_by="DisputeMessage.id"
    )
    evidence: Mapped[list[DisputeEvidence]] = relationship(
        cascade="all, delete-orphan", order_by="DisputeEvidence.created_at"
    )


class DisputeItem(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "dispute_items"
    __table_args__ = (CheckConstraint("quantity > 0", name="quantity_positive"),)

    dispute_id: Mapped[UUID] = mapped_column(
        ForeignKey("disputes.id", ondelete="CASCADE"), index=True
    )
    order_item_id: Mapped[UUID] = mapped_column(
        ForeignKey("order_items.id", ondelete="CASCADE"), index=True
    )
    quantity: Mapped[int] = mapped_column(Integer)

    order_item: Mapped[OrderItem] = relationship()  # noqa: F821


class DisputeMessage(Base):
    __tablename__ = "dispute_messages"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    dispute_id: Mapped[UUID] = mapped_column(
        ForeignKey("disputes.id", ondelete="CASCADE"), index=True
    )
    author_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    party: Mapped[Party] = mapped_column(pg_enum(Party, "dispute_party"))
    body: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class DisputeEvidence(UUIDPrimaryKeyMixin, Base):
    """Photos and videos, private to the two parties and admins."""

    __tablename__ = "dispute_evidence"

    dispute_id: Mapped[UUID] = mapped_column(
        ForeignKey("disputes.id", ondelete="CASCADE"), index=True
    )
    uploader_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    party: Mapped[Party] = mapped_column(pg_enum(Party, "dispute_party"))
    storage_key: Mapped[str] = mapped_column(String(255))
    content_type: Mapped[str] = mapped_column(String(50))
    size_bytes: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )
