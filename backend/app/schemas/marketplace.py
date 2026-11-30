from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.models import FulfilmentType, ProductCondition

SortOption = Literal[
    "recommended", "relevance", "newest", "price_asc", "price_desc", "popular", "rating"
]


class ProductCard(BaseModel):
    id: UUID
    slug: str
    title: str
    thumb_url: str | None
    price_min: int
    price_max: int
    compare_at_price: int | None  # highest "was" price, for a discount badge
    condition: ProductCondition
    fulfilment_type: FulfilmentType
    lead_time_days: int | None
    is_negotiable: bool
    allow_instalments: bool
    in_stock: bool
    rating_avg: float | None
    rating_count: int
    price_updated_at: datetime | None
    store_name: str
    store_slug: str
    store_state: str


class FacetValue(BaseModel):
    value: str
    label: str
    count: int


class Facets(BaseModel):
    categories: list[FacetValue]
    conditions: list[FacetValue]
    fulfilment: list[FacetValue]
    states: list[FacetValue]
    negotiable: int
    instalments: int
    top_rated: int = Field(description="Rated 4 stars or more")
    price_min: int | None
    price_max: int | None


class ProductSearchResult(BaseModel):
    items: list[ProductCard]
    total: int
    page: int
    pages: int
    sort: SortOption
    facets: Facets
    personalized: bool = Field(
        description="True when results were ranked using the visitor's activity"
    )


class Suggestion(BaseModel):
    kind: Literal["product", "category", "store"]
    label: str
    slug: str
    thumb_url: str | None = None
    hint: str | None = None


# What a browser may report. Purchases, reviews and the like are recorded by the server itself.
ClientEventType = Literal[
    "view_product",
    "view_category",
    "view_store",
    "search",
    "click_suggestion",
    "share_product",
    "add_to_cart",
]


class EventIn(BaseModel):
    type: ClientEventType
    product_id: UUID | None = None
    category_id: UUID | None = None
    query: str | None = Field(default=None, max_length=200)
    properties: dict = Field(default_factory=dict)


class EventBatch(BaseModel):
    session_id: UUID
    events: list[EventIn] = Field(min_length=1, max_length=50)
