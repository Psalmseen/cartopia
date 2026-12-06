from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field

from app.models import QuoteSource, QuoteStatus


class CardProduct(BaseModel):
    slug: str
    title: str
    thumb_url: str | None = None


class DealCard(BaseModel):
    """What a request, offer or quote card shows in a chat. `status` tracks the deal."""

    id: UUID
    status: str
    title: str
    product: CardProduct
    variant_id: UUID | None = None
    variant_label: str
    quantity: int
    list_price: int | None = Field(default=None, description="Listed unit price at the time")
    unit_price: int | None = Field(default=None, description="Offered or quoted unit price")
    offered_price: int | None = Field(
        default=None, description="Request: the unit price the buyer proposed"
    )
    can_offer: bool = Field(default=False, description="Quote: the buyer may still offer less")
    from_seller: bool = False
    preorder: bool = False
    instalments: bool = Field(
        default=False, description="Asked for (request, buyer offer) or approved"
    )
    balance_due_days: int | None = None
    min_first_percent: int | None = None
    lead_time_days: int | None = None
    expires_at: datetime | None = None
    note: str | None = None
    alternative: CardProduct | None = None
    round: int | None = None
    order_id: UUID | None = None


# ---------- availability / instalment requests ----------


class RequestIn(BaseModel):
    variant_id: UUID
    quantity: int = Field(ge=1, le=100)
    instalments: bool = False
    note: str | None = Field(default=None, max_length=500)
    offered_price: int | None = Field(
        default=None,
        gt=0,
        le=1_000_000_000_00,
        description="Negotiable pre-orders: your price per unit, in kobo",
    )


class ConfirmIn(BaseModel):
    unit_price: int = Field(gt=0, le=1_000_000_000_00)
    lead_time_days: int | None = Field(default=None, ge=1, le=90)
    instalments: bool = Field(default=False, description="Approve paying in two parts")
    balance_due_days: int | None = Field(default=None, ge=1, le=30)
    min_first_percent: int | None = Field(
        default=None, ge=60, le=90, description="The smallest first payment you will take"
    )


class DeclineIn(BaseModel):
    reason: str | None = Field(default=None, max_length=500)
    alternative_slug: str | None = Field(default=None, max_length=200)


# ---------- offers ----------


class OfferIn(BaseModel):
    variant_id: UUID
    quantity: int = Field(ge=1, le=100)
    amount: int = Field(gt=0, le=1_000_000_000_00, description="Per unit, in kobo")
    instalments: bool = False


class CounterIn(BaseModel):
    amount: int = Field(gt=0, le=1_000_000_000_00)
    instalments: bool = False
    balance_due_days: int | None = Field(default=None, ge=1, le=30)
    min_first_percent: int | None = Field(default=None, ge=60, le=90)


class AcceptIn(BaseModel):
    instalments: bool = Field(default=False, description="Seller: approve the instalment ask")
    balance_due_days: int | None = Field(default=None, ge=1, le=30)
    min_first_percent: int | None = Field(default=None, ge=60, le=90)


class DealResult(BaseModel):
    conversation_id: UUID
    id: UUID
    status: str
    quote_id: UUID | None = None


# ---------- quotes ----------


class InstalmentTerms(BaseModel):
    min_percent: int
    max_percent: int
    balance_due_days: int
    fee_percent: int
    fee_amount: int = Field(description="Kept back if the balance isn't paid")
    grace_hours: int


class QuoteOut(BaseModel):
    id: UUID
    conversation_id: UUID
    status: QuoteStatus
    source: QuoteSource
    store_slug: str
    store_name: str
    product: CardProduct
    variant_label: str
    quantity: int
    unit_price: int
    total: int
    preorder: bool
    lead_time_days: int | None
    expires_at: datetime
    instalments: InstalmentTerms | None
    order_id: UUID | None


class QuoteCheckoutIn(BaseModel):
    address_id: UUID
    expected_total: int = Field(gt=0)
    first_percent: int | None = Field(
        default=None, ge=60, le=90, description="Set to pay in two parts"
    )
    first_amount: int | None = Field(
        default=None,
        gt=0,
        description="Instead of a percentage: the exact first payment, in kobo, within the "
        "seller's range",
    )
    expected_fee: int | None = Field(
        default=None, ge=0, description="The cancellation fee the buyer agreed to"
    )


# ---------- seller ----------


class SellerRequestItem(BaseModel):
    kind: str = Field(description="request | offer")
    buyer_name: str
    conversation_id: UUID
    created_at: datetime
    card: DealCard


class PoliciesIn(BaseModel):
    cancellation_fee_pct: int = Field(ge=0, le=20)


class PoliciesOut(BaseModel):
    cancellation_fee_pct: int
    max_cancellation_fee_pct: int
    applied_fee_pct: int = Field(description="Yours, or the platform's cap if lower")
