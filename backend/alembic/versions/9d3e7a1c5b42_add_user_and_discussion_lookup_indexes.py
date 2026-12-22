"""add user and discussion lookup indexes

Revision ID: 9d3e7a1c5b42
Revises: 4f8a2c6e1b93
Create Date: 2026-12-23 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '9d3e7a1c5b42'
down_revision: Union[str, Sequence[str], None] = '4f8a2c6e1b93'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # OAuth sign-in looks users up by provider and subject; one account per pair.
    # Rows without an OAuth login (local accounts) have NULLs and never conflict.
    op.create_index('ix_users_oauth_provider_oauth_sub', 'users', ['oauth_provider', 'oauth_sub'], unique=True)
    # Sign-in matches accounts by email ignoring case
    op.create_index('ix_users_email_lower', 'users', [sa.text('lower(email)')], unique=False)
    # Discussion history pages through an archive's messages by id
    op.create_index('ix_archive_discussion_messages_archive_id_id', 'archive_discussion_messages', ['archive_id', 'id'], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index('ix_archive_discussion_messages_archive_id_id', table_name='archive_discussion_messages')
    op.drop_index('ix_users_email_lower', table_name='users')
    op.drop_index('ix_users_oauth_provider_oauth_sub', table_name='users')
