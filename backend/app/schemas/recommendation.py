from pydantic import BaseModel

from app.schemas.marketplace import ProductCard


class Rail(BaseModel):
    key: str
    title: str
    subtitle: str | None = None
    items: list[ProductCard]


class Recommendations(BaseModel):
    rails: list[Rail]


class PersonalizationOut(BaseModel):
    enabled: bool
    history: int  # how many pieces of activity are stored


class PersonalizationUpdate(BaseModel):
    enabled: bool
