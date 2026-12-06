from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field

from app.models import NotificationCategory


class NotificationOut(BaseModel):
    id: UUID
    category: NotificationCategory
    type: str
    title: str
    body: str
    url: str
    count: int
    read: bool
    updated_at: datetime


class NotificationPage(BaseModel):
    items: list[NotificationOut]
    unread: int


class MarkReadIn(BaseModel):
    ids: list[UUID] | None = Field(default=None, description="Omit to mark everything read")
    store: str | None = Field(
        default=None,
        max_length=60,
        description="With no ids: mark only the notifications about this store",
    )


class PushKeys(BaseModel):
    p256dh: str = Field(min_length=40, max_length=200, pattern=r"^[A-Za-z0-9_\-=+/]+$")
    auth: str = Field(min_length=10, max_length=100, pattern=r"^[A-Za-z0-9_\-=+/]+$")


class PushSubscriptionIn(BaseModel):
    endpoint: str = Field(max_length=1000)
    keys: PushKeys


class PushUnsubscribeIn(BaseModel):
    endpoint: str = Field(max_length=1000)


class PushPublicKey(BaseModel):
    public_key: str | None


class Preferences(BaseModel):
    preferences: dict[str, dict[str, bool]]
