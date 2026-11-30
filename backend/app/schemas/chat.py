from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from app.models import MessageType, ReportStatus
from app.schemas.deals import DealCard

Side = Literal["buying", "selling"]


class ConversationStart(BaseModel):
    seller_slug: str = Field(max_length=40)


class MessageIn(BaseModel):
    body: str = Field(min_length=1, max_length=2000)
    client_id: UUID
    product_slug: str | None = Field(
        default=None, max_length=200, description="Attach an 'asking about' card first"
    )

    @field_validator("body")
    @classmethod
    def _trim(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Write a message")
        return v


class MessageOut(BaseModel):
    id: int
    conversation_id: UUID
    type: MessageType
    mine: bool
    from_seller: bool
    body: str
    product: dict | None = None
    card: DealCard | None = Field(
        default=None, description="An availability request, offer or quote and its current state"
    )
    image_url: str | None = None
    flagged: bool
    client_id: UUID | None
    created_at: datetime


class MessagePage(BaseModel):
    items: list[MessageOut]
    has_more: bool = Field(description="Older messages exist before the first item")


class Counterpart(BaseModel):
    name: str
    slug: str | None = Field(description="Store slug when the other side is a seller")
    logo_url: str | None = None


class ConversationSummary(BaseModel):
    id: UUID
    side: Side
    counterpart: Counterpart
    last_message_preview: str
    last_message_at: datetime | None
    last_message_mine: bool
    unread_count: int


class ConversationDetail(ConversationSummary):
    online: bool
    last_seen_at: datetime | None
    their_last_read_id: int
    my_last_read_id: int
    blocked_by_me: bool
    blocked: bool = Field(description="Either side has blocked: nothing can be sent")


class ReadIn(BaseModel):
    last_message_id: int = Field(ge=0)


class ReportIn(BaseModel):
    reason: str = Field(min_length=10, max_length=500)


class UnreadOut(BaseModel):
    buying: int
    selling: int
    notifications: int


class ReportSummary(BaseModel):
    id: UUID
    status: ReportStatus
    reason: str
    created_at: datetime
    reporter_name: str
    reporter_is_seller: bool
    buyer_name: str
    store_name: str
    resolution_note: str | None


class ReportDetail(ReportSummary):
    messages: list[MessageOut]


class ResolveIn(BaseModel):
    note: str = Field(min_length=3, max_length=500)
