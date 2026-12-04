import re
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models import BusinessType, DocumentType, VerificationStatus
from app.utils.phone import normalize_ng_phone

SLUG_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{1,38}[a-z0-9])$")


class SellerProfileIn(BaseModel):
    store_name: str = Field(min_length=2, max_length=80)
    slug: str | None = Field(default=None, description="Generated from store_name if omitted")
    description: str | None = Field(default=None, max_length=1000)
    phone: str
    business_type: BusinessType
    cac_number: str | None = Field(default=None, max_length=20)
    state: str = Field(min_length=2, max_length=40)
    city: str = Field(min_length=2, max_length=60)
    address: str = Field(min_length=5, max_length=255)
    # Needed to start an application while selling is by invitation; ignored afterwards.
    invite_code: str | None = Field(default=None, max_length=40)

    @field_validator("store_name", "city", "address")
    @classmethod
    def _squash(cls, v: str) -> str:
        return " ".join(v.split())

    @field_validator("slug")
    @classmethod
    def _slug(cls, v: str | None) -> str | None:
        if v is None:
            return None
        v = v.strip().lower()
        if not SLUG_RE.match(v):
            raise ValueError("Use 3-40 lowercase letters, numbers or hyphens")
        return v

    @field_validator("phone")
    @classmethod
    def _phone(cls, v: str) -> str:
        return normalize_ng_phone(v)

    @model_validator(mode="after")
    def _cac_required(self) -> "SellerProfileIn":
        if self.business_type == BusinessType.REGISTERED_BUSINESS and not self.cac_number:
            raise ValueError("CAC registration number is required for registered businesses")
        if self.business_type == BusinessType.INDIVIDUAL:
            self.cac_number = None
        return self


class SellerDocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    doc_type: DocumentType
    original_name: str
    content_type: str
    size_bytes: int
    created_at: datetime


class SellerProfileOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    store_name: str
    slug: str
    description: str | None
    phone: str
    business_type: BusinessType
    cac_number: str | None
    state: str
    city: str
    address: str
    verification_status: VerificationStatus
    rejection_reason: str | None
    submitted_at: datetime | None
    reviewed_at: datetime | None
    documents: list[SellerDocumentOut]
    required_documents: list[DocumentType]


class SlugAvailability(BaseModel):
    slug: str
    available: bool


class SellerSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    store_name: str
    slug: str
    verification_status: VerificationStatus


class AdminSellerListItem(BaseModel):
    id: UUID
    store_name: str
    slug: str
    owner_name: str
    owner_email: str
    business_type: BusinessType
    state: str
    verification_status: VerificationStatus
    submitted_at: datetime | None


class AdminSellerDetail(SellerProfileOut):
    initial_payout_pct: int | None = None
    owner_name: str
    owner_email: str
    owner_phone: str | None


class InitialPayoutIn(BaseModel):
    percent: int | None = Field(
        default=None, ge=0, le=100, description="None goes back to the platform default"
    )


class RejectIn(BaseModel):
    reason: str = Field(min_length=10, max_length=1000)


class SignupStatus(BaseModel):
    invite_only: bool


class InviteCheck(BaseModel):
    valid: bool
