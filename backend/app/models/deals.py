"""Availability requests, offers, price-locked quotes and instalment plans (plan §5.9, §5.10)."""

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
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin, pg_enum


class RequestStatus(StrEnum):
    PENDING = "pending"
    CONFIRMED = "confirmed"
    DECLINED = "declined"
    EXPIRED = "expired"
    CANCELLED = "cancelled"


class OfferStatus(StrEnum):
    OPEN = "open"
    ACCEPTED = "accepted"
    COUNTERED = "countered"
    DECLINED = "declined"
    AUTO_DECLINED = "auto_declined"  # below the seller's hidden floor
    EXPIRED = "expired"
    WITHDRAWN = "withdrawn"


class QuoteStatus(StrEnum):
    ACTIVE = "active"
    CHECKOUT = "checkout"  # an unpaid order is using it
    USED = "used"
    EXPIRED = "expired"
    CANCELLED = "cancelled"


class QuoteSource(StrEnum):
    AVAILABILITY = "availability"
    OFFER = "offer"


class _Deal(UUIDPrimaryKeyMixin, TimestampMixin):
    """Who is dealing about what; the chat card that shows it is `message_id`."""

    conversation_id: Mapped[UUID] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), index=True
    )
    buyer_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    seller_id: Mapped[UUID] = mapped_column(
        ForeignKey("seller_profiles.id", ondelete="CASCADE"), index=True
    )
    quantity: Mapped[int] = mapped_column(Integer)
    message_id: Mapped[int | None] = mapped_column(BigInteger)


class PurchaseRequest(_Deal, Base):
    """ "Is it available?" for a pre-order item, or "may I pay in two parts?" for any item."""

    __tablename__ = "purchase_requests"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="quantity_positive"),
        Index(
            "uq_purchase_requests_pending",
            "buyer_id",
            "variant_id",
            unique=True,
            postgresql_where=text("status = 'pending'"),
        ),
        Index("ix_purchase_requests_status_respond", "status", "respond_by"),
    )

    variant_id: Mapped[UUID] = mapped_column(
        ForeignKey("product_variants.id", ondelete="CASCADE"), index=True
    )
    wants_instalments: Mapped[bool] = mapped_column(default=False, server_default="false")
    # A price the buyer proposed with the question (negotiable pre-orders), per unit.
    offered_price: Mapped[int | None] = mapped_column(BigInteger)
    note: Mapped[str | None] = mapped_column(String(500))
    status: Mapped[RequestStatus] = mapped_column(
        pg_enum(RequestStatus, "request_status"), default=RequestStatus.PENDING
    )
    respond_by: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    reminded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    quote_id: Mapped[UUID | None] = mapped_column(ForeignKey("quotes.id", ondelete="SET NULL"))


class Offer(_Deal, Base):
    __tablename__ = "offers"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="quantity_positive"),
        CheckConstraint("amount > 0", name="amount_positive"),
        # Only one offer per thread can be waiting for an answer.
        Index(
            "uq_offers_open_per_thread",
            "conversation_id",
            unique=True,
            postgresql_where=text("status = 'open'"),
        ),
        Index("ix_offers_status_expires", "status", "expires_at"),
    )

    variant_id: Mapped[UUID] = mapped_column(
        ForeignKey("product_variants.id", ondelete="CASCADE"), index=True
    )
    amount: Mapped[int] = mapped_column(BigInteger)  # per unit
    from_seller: Mapped[bool] = mapped_column(default=False, server_default="false")
    round: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    status: Mapped[OfferStatus] = mapped_column(
        pg_enum(OfferStatus, "offer_status"), default=OfferStatus.OPEN
    )
    # A buyer's offer asks for instalments; a seller's counter grants them.
    instalments: Mapped[bool] = mapped_column(default=False, server_default="false")
    balance_due_days: Mapped[int | None] = mapped_column(Integer)
    min_first_percent: Mapped[int | None] = mapped_column(Integer)
    # Set when haggling over a confirmed pre-order: the seller's price caps it, and the
    # confirmed lead time carries into the agreed quote.
    confirmed_price: Mapped[int | None] = mapped_column(BigInteger)
    lead_time_days: Mapped[int | None] = mapped_column(Integer)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Quote(_Deal, Base):
    """A locked price, valid until it expires. In-stock units are held for it."""

    __tablename__ = "quotes"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="quantity_positive"),
        CheckConstraint("unit_price > 0", name="price_positive"),
        Index(
            "uq_quotes_open_per_variant",
            "buyer_id",
            "variant_id",
            unique=True,
            postgresql_where=text("status IN ('active', 'checkout')"),
        ),
        Index("ix_quotes_status_expires", "status", "expires_at"),
    )

    variant_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("product_variants.id", ondelete="SET NULL"), index=True
    )
    unit_price: Mapped[int] = mapped_column(BigInteger)
    source: Mapped[QuoteSource] = mapped_column(pg_enum(QuoteSource, "quote_source"))
    preorder: Mapped[bool] = mapped_column(default=False, server_default="false")
    lead_time_days: Mapped[int | None] = mapped_column(Integer)
    instalments: Mapped[bool] = mapped_column(default=False, server_default="false")
    balance_due_days: Mapped[int | None] = mapped_column(Integer)
    # The smallest first payment the seller will take when paying in two parts (None: platform's).
    min_first_percent: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[QuoteStatus] = mapped_column(
        pg_enum(QuoteStatus, "quote_status"), default=QuoteStatus.ACTIVE
    )
    holds_stock: Mapped[bool] = mapped_column(default=False, server_default="false")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class PlanStatus(StrEnum):
    AWAITING_FIRST = "awaiting_first"
    PARTIALLY_PAID = "partially_paid"
    PAID = "paid"
    DEFAULTED = "defaulted"  # balance missed, or the buyer gave up: fee applied
    CANCELLED = "cancelled"  # unpaid checkout or seller at fault: no fee


class PaymentPlan(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Two payments for one seller order. The fee is fixed when the buyer agrees."""

    __tablename__ = "payment_plans"
    __table_args__ = (
        CheckConstraint("first_amount + balance_amount = total", name="amounts_add_up"),
        CheckConstraint("fee_amount <= first_amount", name="fee_within_first"),
        Index("ix_payment_plans_status_due", "status", "due_at"),
    )

    seller_order_id: Mapped[UUID] = mapped_column(
        ForeignKey("seller_orders.id", ondelete="CASCADE"), unique=True
    )
    total: Mapped[int] = mapped_column(BigInteger)
    first_amount: Mapped[int] = mapped_column(BigInteger)
    balance_amount: Mapped[int] = mapped_column(BigInteger)
    fee_percent: Mapped[int] = mapped_column(Integer)
    fee_amount: Mapped[int] = mapped_column(BigInteger)
    due_days: Mapped[int] = mapped_column(Integer)
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[PlanStatus] = mapped_column(
        pg_enum(PlanStatus, "plan_status"), default=PlanStatus.AWAITING_FIRST
    )
    reminder_stage: Mapped[int] = mapped_column(Integer, default=0, server_default="0")

    seller_order: Mapped[SellerOrder] = relationship(back_populates="plan")  # noqa: F821
