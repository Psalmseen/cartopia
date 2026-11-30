"""Returns: sending delivered items back for a refund (plan §5.4)."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin, pg_enum


class ReturnStatus(StrEnum):
    REQUESTED = "requested"  # waiting for the seller
    APPROVED = "approved"  # waiting for the buyer to send it
    IN_TRANSIT = "in_transit"
    RECEIVED = "received"  # waiting for the seller to inspect
    INSPECTION_FAILED = "inspection_failed"  # the buyer may ask Cartopia to look
    ESCALATED = "escalated"  # waiting for an admin
    REFUNDED = "refunded"
    REJECTED = "rejected"
    CANCELLED = "cancelled"  # by the buyer, or never sent
    CLOSED = "closed"  # ended without a refund


# While a return is in one of these, the seller's money for the order is held.
OPEN_RETURN = (
    ReturnStatus.REQUESTED,
    ReturnStatus.APPROVED,
    ReturnStatus.IN_TRANSIT,
    ReturnStatus.RECEIVED,
    ReturnStatus.INSPECTION_FAILED,
    ReturnStatus.ESCALATED,
)


class ReturnReason(StrEnum):
    """No-fault reasons: the buyer pays to send it back. Faults go through disputes."""

    CHANGED_MIND = "changed_mind"
    WRONG_SIZE = "wrong_size"
    NOT_NEEDED = "not_needed"
    OTHER = "other"
    FAULTY = "faulty"  # only created by settling a dispute


class Return(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "returns"
    __table_args__ = (
        # One return at a time per seller order.
        Index(
            "uq_returns_open_per_order",
            "seller_order_id",
            unique=True,
            postgresql_where=text(
                "status IN ('requested', 'approved', 'in_transit', 'received', "
                "'inspection_failed', 'escalated')"
            ),
        ),
        Index("ix_returns_seller_status", "seller_id", "status"),
        Index("ix_returns_status_deadline", "status", "deadline_at"),
    )

    reference: Mapped[str] = mapped_column(String(20), unique=True)
    seller_order_id: Mapped[UUID] = mapped_column(
        ForeignKey("seller_orders.id", ondelete="CASCADE"), index=True
    )
    buyer_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    seller_id: Mapped[UUID] = mapped_column(ForeignKey("seller_profiles.id", ondelete="CASCADE"))
    status: Mapped[ReturnStatus] = mapped_column(
        pg_enum(ReturnStatus, "return_status"), default=ReturnStatus.REQUESTED
    )
    reason: Mapped[ReturnReason] = mapped_column(pg_enum(ReturnReason, "return_reason"))
    comment: Mapped[str | None] = mapped_column(String(1000))
    fault: Mapped[bool] = mapped_column(default=False, server_default="false")  # seller pays
    dispute_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("disputes.id", ondelete="SET NULL"), index=True
    )
    refund_amount: Mapped[int] = mapped_column(BigInteger)  # value of the items going back
    # Where to send it: the seller's address as it was when they approved.
    ship_to: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    carrier: Mapped[str | None] = mapped_column(String(80))
    tracking_number: Mapped[str | None] = mapped_column(String(80))
    seller_note: Mapped[str | None] = mapped_column(String(500))  # why rejected or failed
    appeal_note: Mapped[str | None] = mapped_column(String(500))
    admin_note: Mapped[str | None] = mapped_column(String(500))
    escalation: Mapped[str | None] = mapped_column(String(200))  # why an admin is needed
    deadline_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    seller_order: Mapped[SellerOrder] = relationship(back_populates="returns")  # noqa: F821
    items: Mapped[list[ReturnItem]] = relationship(cascade="all, delete-orphan")


class ReturnItem(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "return_items"
    __table_args__ = (CheckConstraint("quantity > 0", name="quantity_positive"),)

    return_id: Mapped[UUID] = mapped_column(
        ForeignKey("returns.id", ondelete="CASCADE"), index=True
    )
    order_item_id: Mapped[UUID] = mapped_column(
        ForeignKey("order_items.id", ondelete="CASCADE"), index=True
    )
    quantity: Mapped[int] = mapped_column(Integer)

    order_item: Mapped[OrderItem] = relationship()  # noqa: F821
