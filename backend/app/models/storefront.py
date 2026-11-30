from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

from sqlalchemy import BigInteger, DateTime, ForeignKey, Index, String, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin, pg_enum
from app.models.seller_profile import SellerProfile


class StorefrontPlan(StrEnum):
    FREE = "free"
    PREMIUM = "premium"  # custom domain + section builder


class SubscriptionStatus(StrEnum):
    PENDING = "pending"  # checkout started, nothing paid yet
    ACTIVE = "active"
    NON_RENEWING = "non_renewing"  # cancelled: premium until the paid period ends
    PAST_DUE = "past_due"  # a renewal charge failed: premium until the grace period ends
    ENDED = "ended"


class DomainStatus(StrEnum):
    PENDING = "pending_dns"
    ACTIVE = "active"
    FAILED = "failed"  # the DNS records are missing or stopped pointing here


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
    # Premium is on while this is in the future; it's the one thing visitors' pages check.
    # `plan` follows it, and changing from premium to free is when the seller is told.
    premium_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    seller: Mapped[SellerProfile] = relationship()


class BillingPlan(Base):
    """The provider's plan for each monthly price that has been sold. Changing the price makes a
    new plan; people already subscribed keep paying what they signed up for."""

    __tablename__ = "billing_plans"

    amount: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    code: Mapped[str] = mapped_column(String(60))
    provider_id: Mapped[str] = mapped_column(String(40))


class SellerSubscription(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "seller_subscriptions"
    __table_args__ = (
        # A seller has at most one subscription that hasn't ended or is waiting for payment.
        Index(
            "uq_seller_subscriptions_live",
            "seller_id",
            unique=True,
            postgresql_where=text("status NOT IN ('pending', 'ended')"),
        ),
    )

    seller_id: Mapped[UUID] = mapped_column(
        ForeignKey("seller_profiles.id", ondelete="CASCADE"), index=True
    )
    status: Mapped[SubscriptionStatus] = mapped_column(
        pg_enum(SubscriptionStatus, "subscription_status"),
        default=SubscriptionStatus.PENDING,
        server_default=SubscriptionStatus.PENDING.value,
    )
    amount: Mapped[int] = mapped_column(BigInteger)  # kobo per month
    plan_code: Mapped[str] = mapped_column(String(60))
    reference: Mapped[str] = mapped_column(String(60), unique=True)  # the first payment
    authorization_url: Mapped[str | None] = mapped_column(String(500))
    customer_id: Mapped[str | None] = mapped_column(String(40))
    # Known once the provider has created the subscription; both are needed to cancel it.
    code: Mapped[str | None] = mapped_column(String(60), unique=True)
    email_token: Mapped[str | None] = mapped_column(String(80))
    current_period_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    seller: Mapped[SellerProfile] = relationship()


class SubscriptionCharge(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Each monthly payment received, as confirmed by the provider."""

    __tablename__ = "subscription_charges"

    subscription_id: Mapped[UUID] = mapped_column(
        ForeignKey("seller_subscriptions.id", ondelete="CASCADE"), index=True
    )
    reference: Mapped[str] = mapped_column(String(80), unique=True)
    amount: Mapped[int] = mapped_column(BigInteger)
    paid_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class CustomDomain(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A premium seller's own address for their store (one per store)."""

    __tablename__ = "custom_domains"
    __table_args__ = (
        # Several stores may claim a name; only the one that proves it controls DNS gets it.
        Index(
            "uq_custom_domains_active",
            "hostname",
            unique=True,
            postgresql_where=text("status = 'active'"),
        ),
        Index("ix_custom_domains_hostname", "hostname"),
    )

    storefront_id: Mapped[UUID] = mapped_column(
        ForeignKey("storefronts.id", ondelete="CASCADE"), unique=True
    )
    hostname: Mapped[str] = mapped_column(String(253))
    status: Mapped[DomainStatus] = mapped_column(
        pg_enum(DomainStatus, "domain_status"),
        default=DomainStatus.PENDING,
        server_default=DomainStatus.PENDING.value,
    )
    token: Mapped[str] = mapped_column(String(64))  # goes in the TXT record
    failures: Mapped[int] = mapped_column(default=0, server_default="0")  # checks in a row
    problem: Mapped[str | None] = mapped_column(String(300))
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    storefront: Mapped[Storefront] = relationship()
