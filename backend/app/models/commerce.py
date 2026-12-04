"""Cart, orders, payments, escrow, payouts and platform settings (plan §4, §5.6-5.11).

All money is integer kobo. Orders snapshot titles, prices and commission, so later catalogue or
rate changes never rewrite history.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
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
    Numeric,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin, pg_enum
from app.models.seller_profile import SellerProfile
from app.models.user import User


def _ts() -> Mapped[datetime | None]:
    return mapped_column(DateTime(timezone=True))


class Address(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "addresses"

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    full_name: Mapped[str] = mapped_column(String(120))
    phone: Mapped[str] = mapped_column(String(20))
    state: Mapped[str] = mapped_column(String(40))
    city: Mapped[str] = mapped_column(String(60))
    street: Mapped[str] = mapped_column(String(255))
    note: Mapped[str | None] = mapped_column(String(255))
    is_default: Mapped[bool] = mapped_column(default=False, server_default="false")


class CartItem(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "cart_items"
    __table_args__ = (
        UniqueConstraint("user_id", "variant_id", name="uq_cart_items_user_variant"),
        CheckConstraint("quantity > 0", name="quantity_positive"),
    )

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    variant_id: Mapped[UUID] = mapped_column(
        ForeignKey("product_variants.id", ondelete="CASCADE"), index=True
    )
    quantity: Mapped[int] = mapped_column(Integer)
    # The price the buyer last saw; if it differs they must confirm before paying.
    price_seen: Mapped[int] = mapped_column(BigInteger)


class OrderStatus(StrEnum):
    PENDING_PAYMENT = "pending_payment"
    PAID = "paid"
    CANCELLED = "cancelled"


class FulfilmentStatus(StrEnum):
    PENDING_PAYMENT = "pending_payment"
    PAID = "paid"
    SOURCING = "sourcing"  # pre-order paid: the seller is getting it from their vendor
    SOURCED = "sourced"
    PROCESSING = "processing"
    SHIPPED = "shipped"
    DELIVERED = "delivered"
    COMPLETED = "completed"  # return window closed: the seller is paid
    CANCELLED = "cancelled"


class Order(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One checkout. Split into a SellerOrder per store."""

    __tablename__ = "orders"
    __table_args__ = (
        CheckConstraint("total > 0", name="total_positive"),
        Index("ix_orders_status_expires", "status", "expires_at"),
    )

    reference: Mapped[str] = mapped_column(String(20), unique=True)
    buyer_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), index=True)
    status: Mapped[OrderStatus] = mapped_column(
        pg_enum(OrderStatus, "order_status"), default=OrderStatus.PENDING_PAYMENT
    )
    total: Mapped[int] = mapped_column(BigInteger)
    shipping_address: Mapped[dict[str, Any]] = mapped_column(JSONB)
    store_slug: Mapped[str | None] = mapped_column(String(40))  # checked out on a storefront
    quote_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("quotes.id", ondelete="SET NULL"), index=True
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    paid_at: Mapped[datetime | None] = _ts()

    buyer: Mapped[User] = relationship()
    seller_orders: Mapped[list[SellerOrder]] = relationship(
        back_populates="order", cascade="all, delete-orphan", order_by="SellerOrder.number"
    )
    payments: Mapped[list[Payment]] = relationship(
        back_populates="order", order_by="Payment.created_at"
    )


class SellerOrder(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """What one seller fulfils; escrow and payouts work at this level."""

    __tablename__ = "seller_orders"
    __table_args__ = (
        Index("ix_seller_orders_seller_status", "seller_id", "status"),
        Index("ix_seller_orders_status_shipped", "status", "shipped_at"),
        Index("ix_seller_orders_status_delivered", "status", "delivered_at"),
    )

    order_id: Mapped[UUID] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), index=True)
    seller_id: Mapped[UUID] = mapped_column(ForeignKey("seller_profiles.id", ondelete="RESTRICT"))
    number: Mapped[str] = mapped_column(String(24), unique=True)
    status: Mapped[FulfilmentStatus] = mapped_column(
        pg_enum(FulfilmentStatus, "fulfilment_status"), default=FulfilmentStatus.PENDING_PAYMENT
    )
    subtotal: Mapped[int] = mapped_column(BigInteger)
    commission_total: Mapped[int] = mapped_column(BigInteger)
    is_preorder: Mapped[bool] = mapped_column(default=False, server_default="false")
    source_by: Mapped[datetime | None] = _ts()  # after this the buyer may cancel for free
    sourced_at: Mapped[datetime | None] = _ts()

    carrier: Mapped[str | None] = mapped_column(String(80))
    tracking_number: Mapped[str | None] = mapped_column(String(80))
    shipped_at: Mapped[datetime | None] = _ts()
    delivered_at: Mapped[datetime | None] = _ts()
    delivery_confirmed_by: Mapped[str | None] = mapped_column(String(10))  # buyer | auto | admin
    not_received_at: Mapped[datetime | None] = _ts()  # pauses auto-confirmation and payout
    not_received_note: Mapped[str | None] = mapped_column(String(500))
    completed_at: Mapped[datetime | None] = _ts()
    cancelled_at: Mapped[datetime | None] = _ts()
    cancel_reason: Mapped[str | None] = mapped_column(String(500))

    order: Mapped[Order] = relationship(back_populates="seller_orders")
    seller: Mapped[SellerProfile] = relationship()
    items: Mapped[list[OrderItem]] = relationship(
        back_populates="seller_order", cascade="all, delete-orphan", order_by="OrderItem.title"
    )
    payouts: Mapped[list[Payout]] = relationship(
        back_populates="seller_order", order_by="Payout.created_at"
    )
    refunds: Mapped[list[Refund]] = relationship(back_populates="seller_order")
    returns: Mapped[list[Return]] = relationship(  # noqa: F821
        back_populates="seller_order", order_by="Return.created_at"
    )
    disputes: Mapped[list[Dispute]] = relationship(  # noqa: F821
        back_populates="seller_order", order_by="Dispute.created_at"
    )
    plan: Mapped[PaymentPlan | None] = relationship(  # noqa: F821
        back_populates="seller_order", cascade="all, delete-orphan"
    )


class OrderItem(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "order_items"
    __table_args__ = (CheckConstraint("quantity > 0", name="quantity_positive"),)

    seller_order_id: Mapped[UUID] = mapped_column(
        ForeignKey("seller_orders.id", ondelete="CASCADE"), index=True
    )
    product_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("products.id", ondelete="SET NULL"), index=True
    )
    variant_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("product_variants.id", ondelete="SET NULL"), index=True
    )
    title: Mapped[str] = mapped_column(String(140))
    variant_label: Mapped[str] = mapped_column(String(100))
    product_slug: Mapped[str] = mapped_column(String(200))
    thumb_key: Mapped[str | None] = mapped_column(String(255))
    unit_price: Mapped[int] = mapped_column(BigInteger)
    quantity: Mapped[int] = mapped_column(Integer)
    commission_percent: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    commission_flat: Mapped[int] = mapped_column(BigInteger)
    commission_amount: Mapped[int] = mapped_column(BigInteger)
    returnable: Mapped[bool] = mapped_column(default=True, server_default="true")

    seller_order: Mapped[SellerOrder] = relationship(back_populates="items")


class PaymentStatus(StrEnum):
    PENDING = "pending"
    SUCCESS = "success"
    FAILED = "failed"
    MISMATCH = "mismatch"  # amount or currency didn't match: needs a person


class PaymentPurpose(StrEnum):
    FULL = "full"
    FIRST = "first"  # first instalment
    BALANCE = "balance"


class Payment(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "payments"

    order_id: Mapped[UUID] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), index=True)
    reference: Mapped[str] = mapped_column(String(60), unique=True)
    amount: Mapped[int] = mapped_column(BigInteger)
    purpose: Mapped[PaymentPurpose] = mapped_column(
        pg_enum(PaymentPurpose, "payment_purpose"),
        default=PaymentPurpose.FULL,
        server_default=PaymentPurpose.FULL.value,
    )
    status: Mapped[PaymentStatus] = mapped_column(
        pg_enum(PaymentStatus, "payment_status"), default=PaymentStatus.PENDING, index=True
    )
    authorization_url: Mapped[str | None] = mapped_column(String(500))
    channel: Mapped[str | None] = mapped_column(String(30))
    provider_id: Mapped[str | None] = mapped_column(String(40))  # provider's transaction id
    paid_at: Mapped[datetime | None] = _ts()

    order: Mapped[Order] = relationship(back_populates="payments")


class RefundStatus(StrEnum):
    QUEUED = "queued"  # not yet accepted by the provider
    PROCESSING = "processing"
    PROCESSED = "processed"
    FAILED = "failed"


class Refund(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Money going back to the buyer's original payment method (plan §11)."""

    __tablename__ = "refunds"
    __table_args__ = (
        # At most one cancellation refund per seller order and payment (instalment orders
        # have two payments), one per return or dispute and payment, one whole-payment.
        Index(
            "uq_refunds_order_payment",
            "seller_order_id",
            "payment_id",
            unique=True,
            postgresql_where=text(
                "seller_order_id IS NOT NULL AND return_id IS NULL AND dispute_id IS NULL"
            ),
        ),
        Index(
            "uq_refunds_dispute_payment",
            "dispute_id",
            "payment_id",
            unique=True,
            postgresql_where=text("dispute_id IS NOT NULL"),
        ),
        Index(
            "uq_refunds_return_payment",
            "return_id",
            "payment_id",
            unique=True,
            postgresql_where=text("return_id IS NOT NULL"),
        ),
        Index(
            "uq_refunds_whole_payment",
            "payment_id",
            unique=True,
            postgresql_where=text("seller_order_id IS NULL"),
        ),
        CheckConstraint("amount > 0", name="amount_positive"),
    )

    payment_id: Mapped[UUID] = mapped_column(ForeignKey("payments.id", ondelete="CASCADE"))
    seller_order_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("seller_orders.id", ondelete="CASCADE")
    )
    return_id: Mapped[UUID | None] = mapped_column(ForeignKey("returns.id", ondelete="CASCADE"))
    dispute_id: Mapped[UUID | None] = mapped_column(ForeignKey("disputes.id", ondelete="CASCADE"))
    amount: Mapped[int] = mapped_column(BigInteger)
    reason: Mapped[str] = mapped_column(String(500))
    status: Mapped[RefundStatus] = mapped_column(
        pg_enum(RefundStatus, "refund_status"), default=RefundStatus.QUEUED, index=True
    )
    provider_id: Mapped[str | None] = mapped_column(String(60))
    attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    last_error: Mapped[str | None] = mapped_column(String(300))

    payment: Mapped[Payment] = relationship()
    seller_order: Mapped[SellerOrder | None] = relationship(back_populates="refunds")


class PayoutAccount(TimestampMixin, Base):
    """Where a seller is paid. Only the last 4 digits are kept; the provider holds the rest."""

    __tablename__ = "payout_accounts"

    seller_id: Mapped[UUID] = mapped_column(
        ForeignKey("seller_profiles.id", ondelete="CASCADE"), primary_key=True
    )
    bank_code: Mapped[str] = mapped_column(String(10))
    bank_name: Mapped[str] = mapped_column(String(80))
    account_name: Mapped[str] = mapped_column(String(120))
    account_last4: Mapped[str] = mapped_column(String(4))
    # None when payouts are made by hand: no Paystack recipient exists.
    recipient_code: Mapped[str | None] = mapped_column(String(60))
    # Only kept while payouts are made by hand, encrypted (app.core.box).
    account_number_enc: Mapped[str | None] = mapped_column(String(255))


class PayoutStatus(StrEnum):
    AWAITING_ACCOUNT = "awaiting_account"
    AWAITING_MANUAL = "awaiting_manual"  # the admin pays this one from their own bank
    PENDING = "pending"
    PROCESSING = "processing"
    SUCCESS = "success"
    FAILED = "failed"
    CANCELLED = "cancelled"  # the order was refunded before this was sent


class PayoutKind(StrEnum):
    FINAL = "final"
    EARLY = "early"  # part-release to a pre-order seller who has bought the item
    FEE = "fee"  # cancellation fee after a missed instalment


class Payout(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "payouts"
    __table_args__ = (
        CheckConstraint("amount >= 0", name="amount_nonneg"),
        UniqueConstraint("seller_order_id", "kind", name="uq_payouts_order_kind"),
    )

    seller_order_id: Mapped[UUID] = mapped_column(
        ForeignKey("seller_orders.id", ondelete="RESTRICT")
    )
    kind: Mapped[PayoutKind] = mapped_column(
        pg_enum(PayoutKind, "payout_kind"),
        default=PayoutKind.FINAL,
        server_default=PayoutKind.FINAL.value,
    )
    seller_id: Mapped[UUID] = mapped_column(
        ForeignKey("seller_profiles.id", ondelete="RESTRICT"), index=True
    )
    amount: Mapped[int] = mapped_column(BigInteger)
    status: Mapped[PayoutStatus] = mapped_column(
        pg_enum(PayoutStatus, "payout_status"), default=PayoutStatus.PENDING, index=True
    )
    # Fixed for the payout's lifetime, so a retry can never pay twice.
    reference: Mapped[str] = mapped_column(String(60), unique=True)
    recipient_code: Mapped[str | None] = mapped_column(String(60))
    attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    failure_reason: Mapped[str | None] = mapped_column(String(300))
    paid_at: Mapped[datetime | None] = _ts()
    # A payout made by hand: the admin's proof (a photo or PDF), kept privately.
    receipt_key: Mapped[str | None] = mapped_column(String(255))
    receipt_type: Mapped[str | None] = mapped_column(String(60))
    receipt_name: Mapped[str | None] = mapped_column(String(255))

    seller_order: Mapped[SellerOrder] = relationship(back_populates="payouts")
    seller: Mapped[SellerProfile] = relationship()


class LedgerType(StrEnum):
    SALE = "sale"  # buyer money held for a seller (+)
    COMMISSION = "commission"  # platform fee (-)
    PAYOUT = "payout"  # sent to the seller (-)
    PAYOUT_REVERSAL = "payout_reversal"  # the bank returned a payout (+)
    REFUND = "refund"  # returned to the buyer (-)
    COMMISSION_REVERSAL = "commission_reversal"  # fee given back on refund (+)
    DEBT_RECOVERY = "debt_recovery"  # moved between a seller's orders to repay a shortfall


class LedgerEntry(Base):
    """Append-only record of every money movement per seller order. Their sum is what the
    platform still holds for that seller."""

    __tablename__ = "ledger_entries"
    __table_args__ = (
        # `ref` identifies the event, so recording it twice is impossible.
        UniqueConstraint("seller_order_id", "type", "ref", name="uq_ledger_entry"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    seller_order_id: Mapped[UUID] = mapped_column(
        ForeignKey("seller_orders.id", ondelete="RESTRICT"), index=True
    )
    seller_id: Mapped[UUID] = mapped_column(
        ForeignKey("seller_profiles.id", ondelete="RESTRICT"), index=True
    )
    type: Mapped[LedgerType] = mapped_column(pg_enum(LedgerType, "ledger_type"))
    amount: Mapped[int] = mapped_column(BigInteger)  # signed kobo
    ref: Mapped[str] = mapped_column(String(60))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class CommissionScope(StrEnum):
    GLOBAL = "global"
    CATEGORY = "category"
    SELLER = "seller"


class CommissionRule(UUIDPrimaryKeyMixin, Base):
    """Rules are never edited: a change ends the current rule and starts a new one (history)."""

    __tablename__ = "commission_rules"
    __table_args__ = (
        CheckConstraint("percent >= 0 AND percent <= 50", name="percent_range"),
        CheckConstraint("flat_fee >= 0", name="flat_nonneg"),
        # One active rule per target.
        Index(
            "uq_commission_active_target",
            "scope",
            text("coalesce(target_id, '00000000-0000-0000-0000-000000000000'::uuid)"),
            unique=True,
            postgresql_where=text("ended_at IS NULL"),
        ),
    )

    scope: Mapped[CommissionScope] = mapped_column(pg_enum(CommissionScope, "commission_scope"))
    target_id: Mapped[UUID | None]  # category or seller profile id
    percent: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    flat_fee: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    created_by_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    ended_at: Mapped[datetime | None] = _ts()


class PlatformSetting(Base):
    __tablename__ = "platform_settings"

    key: Mapped[str] = mapped_column(String(50), primary_key=True)
    value: Mapped[int] = mapped_column(Integer)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_by_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class AuditLog(Base):
    """Every order, payment and payout status change, and who caused it."""

    __tablename__ = "audit_logs"
    __table_args__ = (Index("ix_audit_logs_entity", "entity_id", "id"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    entity: Mapped[str] = mapped_column(String(20))
    entity_id: Mapped[UUID]
    from_status: Mapped[str | None] = mapped_column(String(30))
    to_status: Mapped[str] = mapped_column(String(30))
    actor_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    note: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
