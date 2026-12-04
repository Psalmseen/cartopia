"""A receipt for payouts made by hand.

Revision ID: c5f9e2a8b131
Revises: b4e8d1f7a920
"""

import sqlalchemy as sa
from alembic import op

revision = "c5f9e2a8b131"
down_revision = "b4e8d1f7a920"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("payouts", sa.Column("receipt_key", sa.String(255), nullable=True))
    op.add_column("payouts", sa.Column("receipt_type", sa.String(60), nullable=True))
    op.add_column("payouts", sa.Column("receipt_name", sa.String(255), nullable=True))


def downgrade() -> None:
    op.drop_column("payouts", "receipt_name")
    op.drop_column("payouts", "receipt_type")
    op.drop_column("payouts", "receipt_key")
