"""let attachments wait for their archive

Revision ID: 3c7e5d2a9f41
Revises: 8a4d1f6b3c27
Create Date: 2026-12-24 00:30:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = '3c7e5d2a9f41'
down_revision: str | Sequence[str] | None = '8a4d1f6b3c27'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        'archive_attachments', sa.Column('uploader_id', sa.Integer(), nullable=True)
    )
    op.create_foreign_key(
        'archive_attachments_uploader_id_fkey',
        'archive_attachments',
        'users',
        ['uploader_id'],
        ['id'],
    )
    op.alter_column('archive_attachments', 'archive_id', nullable=True)


def downgrade() -> None:
    """Downgrade schema."""
    op.execute('DELETE FROM archive_attachments WHERE archive_id IS NULL')
    op.alter_column('archive_attachments', 'archive_id', nullable=False)
    op.drop_constraint(
        'archive_attachments_uploader_id_fkey', 'archive_attachments', type_='foreignkey'
    )
    op.drop_column('archive_attachments', 'uploader_id')
