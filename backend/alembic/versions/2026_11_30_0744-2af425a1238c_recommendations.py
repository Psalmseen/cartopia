"""recommendations

Revision ID: 2af425a1238c
Revises: 237b7c2169ed
Create Date: 2026-11-30 07:44:55.216347

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
import pgvector.sqlalchemy


# revision identifiers, used by Alembic.
revision: str = '2af425a1238c'
down_revision: Union[str, Sequence[str], None] = '237b7c2169ed'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema. (The `vector` extension is enabled by migration 0001.)"""
    for value in ("chat_started", "availability_asked", "offer_made"):
        op.execute(f"ALTER TYPE event_type ADD VALUE IF NOT EXISTS '{value}'")
    op.create_table('collaborative_picks',
    sa.Column('user_id', sa.Uuid(), nullable=False),
    sa.Column('product_id', sa.Uuid(), nullable=False),
    sa.Column('score', sa.Float(), nullable=False),
    sa.Column('built_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['product_id'], ['products.id'], name=op.f('fk_collaborative_picks_product_id_products'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_collaborative_picks_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('user_id', 'product_id', name=op.f('pk_collaborative_picks'))
    )
    op.create_index(op.f('ix_collaborative_picks_product_id'), 'collaborative_picks', ['product_id'], unique=False)
    op.create_table('product_embeddings',
    sa.Column('product_id', sa.Uuid(), nullable=False),
    sa.Column('embedding', pgvector.sqlalchemy.vector.VECTOR(dim=1024), nullable=False),
    sa.Column('content_hash', sa.String(length=80), nullable=False),
    sa.Column('checked_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['product_id'], ['products.id'], name=op.f('fk_product_embeddings_product_id_products'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('product_id', name=op.f('pk_product_embeddings'))
    )
    op.add_column('users', sa.Column('personalization_enabled', sa.Boolean(), server_default='true', nullable=False))


def downgrade() -> None:
    """Downgrade schema. Postgres can't remove enum values, so the new event types stay."""
    op.drop_column('users', 'personalization_enabled')
    op.drop_table('product_embeddings')
    op.drop_index(op.f('ix_collaborative_picks_product_id'), table_name='collaborative_picks')
    op.drop_table('collaborative_picks')
