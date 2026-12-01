"""short links for sharing products

Revision ID: c7d2f4a9b610
Revises: b3a91c5e7d24
Create Date: 2026-12-01 18:00:00.000000

"""

import secrets
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "c7d2f4a9b610"
down_revision: str | Sequence[str] | None = "b3a91c5e7d24"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"


def upgrade() -> None:
    op.add_column("products", sa.Column("short_code", sa.String(length=8), nullable=True))
    bind = op.get_bind()
    taken: set[str] = set()
    for (product_id,) in bind.execute(sa.text("SELECT id FROM products")).all():
        code = "".join(secrets.choice(ALPHABET) for _ in range(6))
        while code in taken:
            code = "".join(secrets.choice(ALPHABET) for _ in range(6))
        taken.add(code)
        bind.execute(
            sa.text("UPDATE products SET short_code = :code WHERE id = :id"),
            {"code": code, "id": product_id},
        )
    op.alter_column("products", "short_code", nullable=False)
    op.create_unique_constraint(op.f("uq_products_short_code"), "products", ["short_code"])


def downgrade() -> None:
    op.drop_constraint(op.f("uq_products_short_code"), "products", type_="unique")
    op.drop_column("products", "short_code")
