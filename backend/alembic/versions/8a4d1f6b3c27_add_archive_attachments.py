"""add archive attachments

Revision ID: 8a4d1f6b3c27
Revises: 6e2d9a4c7b18
Create Date: 2026-12-23 22:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = '8a4d1f6b3c27'
down_revision: str | Sequence[str] | None = '6e2d9a4c7b18'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'archive_attachments',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('archive_id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(), nullable=False),
        sa.Column('size', sa.Integer(), nullable=False),
        sa.Column('object_name', sa.String(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['archive_id'], ['archives.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(
        'ix_archive_attachments_archive_id', 'archive_attachments', ['archive_id']
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index('ix_archive_attachments_archive_id', table_name='archive_attachments')
    op.drop_table('archive_attachments')
