"""seller invites

Revision ID: e5f8a2c4d910
Revises: c7d2f4a9b610
Create Date: 2026-12-02 09:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "e5f8a2c4d910"
down_revision: str | Sequence[str] | None = "c7d2f4a9b610"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "seller_invites",
        sa.Column("code", sa.String(length=32), nullable=False),
        sa.Column("note", sa.String(length=80), server_default="", nullable=False),
        sa.Column("created_by_id", sa.Uuid(), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_by_id", sa.Uuid(), nullable=True),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["created_by_id"], ["users.id"], name=op.f("fk_seller_invites_created_by_id_users"), ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["used_by_id"], ["users.id"], name=op.f("fk_seller_invites_used_by_id_users"), ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_seller_invites")),
        sa.UniqueConstraint("code", name=op.f("uq_seller_invites_code")),
    )


def downgrade() -> None:
    op.drop_table("seller_invites")
