from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from app.models import DisputeReason, DisputeStatus, Party, Remedy, ReturnStatus
from app.schemas.returns import ReturnItemOut, ReturnLine


class DisputeIn(BaseModel):
    """Sent as the `data` field of a multipart form, with the evidence files."""

    seller_order_id: UUID
    reason: DisputeReason
    description: str = Field(min_length=10, max_length=2000)
    items: list[ReturnLine] = Field(default_factory=list, max_length=100)

    @field_validator("description")
    @classmethod
    def _trim(cls, v: str) -> str:
        v = v.strip()
        if len(v) < 10:
            raise ValueError("Describe the problem in at least 10 characters")
        return v

    @field_validator("items")
    @classmethod
    def _once(cls, v: list[ReturnLine]) -> list[ReturnLine]:
        if len({line.order_item_id for line in v}) != len(v):
            raise ValueError("List each item once")
        return v


class DisputeableItem(BaseModel):
    order_item_id: UUID
    title: str
    variant_label: str
    thumb_url: str | None
    unit_price: int
    quantity: int = Field(description="How many can still be reported")


class DisputeOptions(BaseModel):
    seller_order_id: UUID
    order_id: UUID
    number: str
    store_name: str
    problem: str | None = Field(description="Why a problem with delivered items can't be reported")
    can_report_missing: bool
    report_by: datetime | None
    items: list[DisputeableItem]
    max_files: int
    max_photo_mb: int
    max_video_mb: int


class DisputeMessageOut(BaseModel):
    id: int
    party: Party
    mine: bool
    body: str
    created_at: datetime


class EvidenceOut(BaseModel):
    id: UUID
    party: Party
    kind: str = Field(description="image | video")
    url: str
    created_at: datetime


class DisputeSummary(BaseModel):
    id: UUID
    reference: str
    status: DisputeStatus
    reason: DisputeReason
    seller_order_id: UUID
    order_id: UUID
    order_number: str
    store_name: str
    buyer_name: str
    claim_amount: int
    created_at: datetime
    deadline_at: datetime | None
    items: list[ReturnItemOut]


class LinkedReturn(BaseModel):
    id: UUID
    reference: str
    status: ReturnStatus


class DisputeEvent(BaseModel):
    status: DisputeStatus
    at: datetime
    note: str | None


class DisputeOut(DisputeSummary):
    description: str
    proposal: Remedy | None
    proposal_amount: int | None
    seller_note: str | None
    escalation: str | None
    admin_note: str | None
    resolution: Remedy | None
    resolved_amount: int | None
    replacement_carrier: str | None
    replacement_tracking: str | None
    replacement_sent_at: datetime | None
    linked_return: LinkedReturn | None
    messages: list[DisputeMessageOut]
    evidence: list[EvidenceOut]
    timeline: list[DisputeEvent]
    can_add: bool = Field(description="Messages and files can still be added")
    actions: list[str]


class MessageBody(BaseModel):
    body: str = Field(min_length=1, max_length=2000)

    @field_validator("body")
    @classmethod
    def _trim(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Write a message")
        return v


class ProposeIn(BaseModel):
    remedy: Remedy
    amount: int | None = Field(default=None, gt=0)
    note: str = Field(min_length=5, max_length=1000)


class ReplacementIn(BaseModel):
    carrier: str | None = Field(default=None, max_length=80)
    tracking_number: str | None = Field(default=None, max_length=80)


class RulingIn(BaseModel):
    buyer_wins: bool
    remedy: Remedy | None = None
    amount: int | None = Field(default=None, gt=0)
    reason: str = Field(min_length=5, max_length=500)
