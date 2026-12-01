"""offers on pre-orders

Revision ID: b3a91c5e7d24
Revises: fc59635d6008
Create Date: 2026-12-01 09:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "b3a91c5e7d24"
down_revision: str | Sequence[str] | None = "fc59635d6008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("purchase_requests", sa.Column("offered_price", sa.BigInteger(), nullable=True))
    op.add_column("offers", sa.Column("confirmed_price", sa.BigInteger(), nullable=True))
    op.add_column("offers", sa.Column("lead_time_days", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("offers", "lead_time_days")
    op.drop_column("offers", "confirmed_price")
    op.drop_column("purchase_requests", "offered_price")
