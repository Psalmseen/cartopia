"""The seller's minimum first payment on quotes and offers.

Revision ID: d6a1f3b9c242
Revises: c5f9e2a8b131
"""

import sqlalchemy as sa
from alembic import op

revision = "d6a1f3b9c242"
down_revision = "c5f9e2a8b131"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("quotes", sa.Column("min_first_percent", sa.Integer(), nullable=True))
    op.add_column("offers", sa.Column("min_first_percent", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("offers", "min_first_percent")
    op.drop_column("quotes", "min_first_percent")
