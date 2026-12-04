"""Pay sellers by hand: a waiting status and the account number kept encrypted.

Revision ID: b4e8d1f7a920
Revises: a9c2e7b4d013
"""

import sqlalchemy as sa
from alembic import op

revision = "b4e8d1f7a920"
down_revision = "a9c2e7b4d013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TYPE payout_status ADD VALUE IF NOT EXISTS 'awaiting_manual'")
    op.add_column("payout_accounts", sa.Column("account_number_enc", sa.String(255), nullable=True))
    op.add_column("seller_profiles", sa.Column("initial_payout_pct", sa.Integer(), nullable=True))
    op.alter_column("payout_accounts", "recipient_code", existing_type=sa.String(60), nullable=True)


def downgrade() -> None:
    # Accounts saved for manual payouts have no recipient; they cannot go back to NOT NULL.
    op.drop_column("seller_profiles", "initial_payout_pct")
    op.drop_column("payout_accounts", "account_number_enc")
