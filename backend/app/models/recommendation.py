"""Data behind recommendations (plan §5.2): product vectors and collaborative picks."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pgvector.sqlalchemy import Vector
from sqlalchemy import DateTime, Float, ForeignKey, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

# Wide enough that unrelated words rarely share a position (at 256 they visibly did).
EMBEDDING_DIM = 1024


class ProductEmbedding(Base):
    """A product described as a vector (tier T2). Kept out of `products` so rebuilding it never
    touches catalogue rows. No ANN index yet: an exact search stays correct under filters and is
    fast enough for a launch-sized catalogue."""

    __tablename__ = "product_embeddings"

    product_id: Mapped[UUID] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE"), primary_key=True
    )
    embedding: Mapped[list[float]] = mapped_column(Vector(EMBEDDING_DIM))
    content_hash: Mapped[str] = mapped_column(String(80))  # what the vector was built from
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class CollaborativePick(Base):
    """Products suggested to a shopper because of what similar shoppers did (tier T3).
    Rebuilt as a whole by the nightly job."""

    __tablename__ = "collaborative_picks"

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    product_id: Mapped[UUID] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    score: Mapped[float] = mapped_column(Float)
    built_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
