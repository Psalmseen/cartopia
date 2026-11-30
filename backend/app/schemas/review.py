from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field, field_validator


class ReviewBody(BaseModel):
    rating: int = Field(ge=1, le=5)
    comment: str = Field(default="", max_length=2000)

    @field_validator("comment")
    @classmethod
    def _trim(cls, v: str) -> str:
        return v.strip()


class ReviewIn(ReviewBody):
    order_item_id: UUID


class ReviewPhoto(BaseModel):
    id: str
    url: str
    thumb_url: str


class ReviewOut(BaseModel):
    """What anyone can see: the reviewer is a first name and initial."""

    id: UUID
    rating: int
    comment: str
    photos: list[ReviewPhoto]
    reviewer: str
    variant_label: str
    verified_purchase: bool = True
    created_at: datetime
    edited_at: datetime | None
    seller_reply: str | None
    replied_at: datetime | None


class ReviewedItem(BaseModel):
    order_id: UUID
    order_item_id: UUID
    title: str
    variant_label: str
    product_slug: str
    thumb_url: str | None
    store_name: str
    delivered_at: datetime | None


class MyReview(ReviewOut):
    item: ReviewedItem
    editable: bool
    hidden_reason: str | None


class ReviewPromptOut(ReviewedItem):
    id: UUID


class MyReviews(BaseModel):
    waiting: list[ReviewedItem] = Field(description="Delivered items you haven't reviewed")
    written: list[MyReview]


class PromptAction(BaseModel):
    action: str = Field(pattern="^(later|dismiss)$")


class RatingSummary(BaseModel):
    average: float | None
    count: int
    distribution: dict[int, int] = Field(description="stars -> number of reviews")


class ProductReviews(BaseModel):
    summary: RatingSummary
    items: list[ReviewOut]
    total: int = Field(description="Reviews matching the filter")
    page: int
    pages: int


class SellerReview(ReviewOut):
    product_title: str
    product_slug: str


class ReplyIn(BaseModel):
    body: str = Field(min_length=2, max_length=1000)

    @field_validator("body")
    @classmethod
    def _trim(cls, v: str) -> str:
        v = v.strip()
        if len(v) < 2:
            raise ValueError("Write a reply")
        return v


class AdminReview(SellerReview):
    store_name: str
    hidden_at: datetime | None
    hidden_reason: str | None
    flagged: bool = Field(description="The text looks like it moves payment off the platform")


class HideIn(BaseModel):
    reason: str = Field(min_length=5, max_length=500)
