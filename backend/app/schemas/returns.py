from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from app.models import RefundStatus, ReturnReason, ReturnStatus


class ReturnLine(BaseModel):
    order_item_id: UUID
    quantity: int = Field(ge=1, le=100)


class ReturnIn(BaseModel):
    seller_order_id: UUID
    items: list[ReturnLine] = Field(min_length=1, max_length=100)
    reason: ReturnReason
    comment: str | None = Field(default=None, max_length=1000)

    @field_validator("reason")
    @classmethod
    def _no_fault(cls, v: ReturnReason) -> ReturnReason:
        if v == ReturnReason.FAULTY:
            raise ValueError("Report a problem for damaged or wrong items")
        return v

    @field_validator("items")
    @classmethod
    def _once(cls, v: list[ReturnLine]) -> list[ReturnLine]:
        if len({line.order_item_id for line in v}) != len(v):
            raise ValueError("List each item once")
        return v


class ReturnableItem(BaseModel):
    order_item_id: UUID
    title: str
    variant_label: str
    thumb_url: str | None
    unit_price: int
    quantity: int = Field(description="How many can still be returned")
    returnable: bool = Field(description="False when the seller doesn't accept returns of it")


class ReturnOptions(BaseModel):
    """What the return form offers for one seller order."""

    seller_order_id: UUID
    order_id: UUID
    number: str
    store_name: str
    return_by: datetime | None
    problem: str | None = Field(description="Why a return can't be started, if it can't")
    items: list[ReturnableItem]


class ReturnItemOut(BaseModel):
    title: str
    variant_label: str
    product_slug: str
    thumb_url: str | None
    unit_price: int
    quantity: int


class ShipTo(BaseModel):
    name: str
    phone: str
    address: str
    city: str
    state: str
    instructions: str | None = None


class ReturnEvent(BaseModel):
    status: ReturnStatus
    at: datetime
    note: str | None


class ReturnSummary(BaseModel):
    id: UUID
    reference: str
    status: ReturnStatus
    seller_order_id: UUID
    order_id: UUID
    order_number: str
    store_name: str
    buyer_name: str
    refund_amount: int
    created_at: datetime
    deadline_at: datetime | None
    items: list[ReturnItemOut]


class ReturnOut(ReturnSummary):
    reason: ReturnReason
    comment: str | None
    fault: bool = Field(description="The seller's fault: they pay the delivery")
    dispute_id: UUID | None
    ship_to: ShipTo | None
    carrier: str | None
    tracking_number: str | None
    seller_note: str | None
    appeal_note: str | None
    admin_note: str | None
    refund_status: RefundStatus | None
    timeline: list[ReturnEvent]
    actions: list[str] = Field(description="What the person asking can do now")


class ApproveIn(BaseModel):
    instructions: str | None = Field(default=None, max_length=500)


class NoteIn(BaseModel):
    note: str = Field(min_length=5, max_length=500)


class SentIn(BaseModel):
    carrier: str | None = Field(default=None, max_length=80)
    tracking_number: str | None = Field(default=None, max_length=80)


class InspectIn(BaseModel):
    passed: bool
    note: str | None = Field(default=None, max_length=500)


class ResolveReturnIn(BaseModel):
    refund: bool
    reason: str = Field(min_length=5, max_length=500)
