"""add favorite and recently viewed archives

Revision ID: a7d4e9c2b615
Revises: b7e2f4a91c36
Create Date: 2026-12-24 02:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'a7d4e9c2b615'
down_revision: str | Sequence[str] | None = 'b7e2f4a91c36'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    for table, time_column in (
        ('archive_favorites', 'created_at'),
        ('archive_views', 'viewed_at'),
    ):
        op.create_table(
            table,
            sa.Column('user_id', sa.Integer(), nullable=False),
            sa.Column('archive_id', sa.Integer(), nullable=False),
            sa.Column(time_column, sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
            sa.ForeignKeyConstraint(['archive_id'], ['archives.id'], ondelete='CASCADE'),
            sa.PrimaryKeyConstraint('user_id', 'archive_id'),
        )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table('archive_views')
    op.drop_table('archive_favorites')
