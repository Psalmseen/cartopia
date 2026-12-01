"""Record when someone agreed to the terms.

Revision ID: f1a6b3d8c205
Revises: e5f8a2c4d910
"""

import sqlalchemy as sa
from alembic import op

revision = "f1a6b3d8c205"
down_revision = "e5f8a2c4d910"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("terms_accepted_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "terms_accepted_at")
