from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from uuid import UUID

from sqlalchemy import (
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import CITEXT
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.models.user import User


class VerificationStatus(StrEnum):
    DRAFT = "draft"  # wizard in progress
    PENDING = "pending"  # submitted, awaiting admin review
    VERIFIED = "verified"
    REJECTED = "rejected"  # seller can fix and resubmit


class BusinessType(StrEnum):
    INDIVIDUAL = "individual"
    REGISTERED_BUSINESS = "registered_business"


class DocumentType(StrEnum):
    GOVERNMENT_ID = "government_id"  # NIN slip, voter's card, driver's licence, passport
    SELFIE = "selfie"
    CAC_CERTIFICATE = "cac_certificate"  # required for registered businesses
    PROOF_OF_ADDRESS = "proof_of_address"  # optional


def _enum(e: type[StrEnum], name: str) -> Enum:
    return Enum(e, name=name, values_callable=lambda x: [m.value for m in x])


class SellerProfile(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "seller_profiles"
    __table_args__ = (
        Index(
            "ix_seller_profiles_store_name_trgm",
            "store_name",
            postgresql_using="gin",
            postgresql_ops={"store_name": "gin_trgm_ops"},
        ),
    )

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True)
    store_name: Mapped[str] = mapped_column(String(80))
    slug: Mapped[str] = mapped_column(CITEXT, unique=True)
    description: Mapped[str | None] = mapped_column(Text)
    phone: Mapped[str] = mapped_column(String(20))
    business_type: Mapped[BusinessType] = mapped_column(_enum(BusinessType, "business_type"))
    cac_number: Mapped[str | None] = mapped_column(String(20))
    state: Mapped[str] = mapped_column(String(40))
    city: Mapped[str] = mapped_column(String(60))
    address: Mapped[str] = mapped_column(String(255))

    verification_status: Mapped[VerificationStatus] = mapped_column(
        _enum(VerificationStatus, "verification_status"),
        default=VerificationStatus.DRAFT,
        server_default=VerificationStatus.DRAFT.value,
        index=True,
    )
    rejection_reason: Mapped[str | None] = mapped_column(Text)
    # Kept back if a buyer misses an instalment; capped by the platform (plan §5.10).
    cancellation_fee_pct: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    # With manual payouts: the share paid up front. None means the platform default.
    initial_payout_pct: Mapped[int | None] = mapped_column(Integer)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reviewed_by_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))

    user: Mapped[User] = relationship(back_populates="seller_profile", foreign_keys=[user_id])
    documents: Mapped[list[SellerDocument]] = relationship(
        back_populates="seller", cascade="all, delete-orphan", order_by="SellerDocument.created_at"
    )


class SellerDocument(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """KYC documents, stored privately (never public URLs)."""

    __tablename__ = "seller_documents"
    __table_args__ = (UniqueConstraint("seller_id", "doc_type"),)

    seller_id: Mapped[UUID] = mapped_column(
        ForeignKey("seller_profiles.id", ondelete="CASCADE"), index=True
    )
    doc_type: Mapped[DocumentType] = mapped_column(_enum(DocumentType, "document_type"))
    storage_key: Mapped[str] = mapped_column(String(255))
    original_name: Mapped[str] = mapped_column(String(255))
    content_type: Mapped[str] = mapped_column(String(100))
    size_bytes: Mapped[int] = mapped_column(Integer)

    seller: Mapped[SellerProfile] = relationship(back_populates="documents")
