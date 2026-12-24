"""add file hashes to archives

Revision ID: 5b1d8f4e6c93
Revises: 3c7e5d2a9f41
Create Date: 2026-12-24 01:20:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = '5b1d8f4e6c93'
down_revision: str | Sequence[str] | None = '3c7e5d2a9f41'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    for name in ('original_sha256', 'file_sha256'):
        op.add_column('archives', sa.Column(name, sa.String(length=64), nullable=True))
        op.create_index(f'ix_archives_{name}', 'archives', [name])


def downgrade() -> None:
    """Downgrade schema."""
    for name in ('file_sha256', 'original_sha256'):
        op.drop_index(f'ix_archives_{name}', table_name='archives')
        op.drop_column('archives', name)
