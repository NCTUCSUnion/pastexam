"""add review items

Revision ID: 7e2c4a9b1f58
Revises: 5b1d8f4e6c93
Create Date: 2026-12-24 02:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '7e2c4a9b1f58'
down_revision: str | Sequence[str] | None = '5b1d8f4e6c93'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'review_items',
        sa.Column('id', sa.Integer(), primary_key=True),
        # Text instead of an enum type, so that a new kind needs no migration
        sa.Column('type', sa.String(length=32), nullable=False),
        sa.Column('reason', sa.String(length=32), nullable=True),
        sa.Column('title', sa.String(length=200), nullable=False),
        sa.Column('description', sa.Text(), nullable=False, server_default=''),
        sa.Column('details', postgresql.JSONB(), nullable=False, server_default='{}'),
        sa.Column(
            'reporter_id',
            sa.Integer(),
            sa.ForeignKey('users.id', ondelete='SET NULL'),
            nullable=True,
        ),
        sa.Column(
            'archive_id',
            sa.Integer(),
            sa.ForeignKey('archives.id', ondelete='SET NULL'),
            nullable=True,
        ),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('handled_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            'handled_by_id',
            sa.Integer(),
            sa.ForeignKey('users.id', ondelete='SET NULL'),
            nullable=True,
        ),
        sa.Column('result', sa.Text(), nullable=True),
    )
    op.create_index(
        'ix_review_items_reporter_id_created_at',
        'review_items',
        ['reporter_id', 'created_at'],
    )
    op.create_index(
        'ix_review_items_handled_at_created_at',
        'review_items',
        ['handled_at', 'created_at'],
    )
    op.create_index('ix_review_items_archive_id', 'review_items', ['archive_id'])


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table('review_items')
