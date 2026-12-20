"""add google_sub to users

Revision ID: 4f8a2c6e1b93
Revises: b2f6c1d8e4a7
Create Date: 2026-12-20 12:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
import sqlmodel


# revision identifiers, used by Alembic.
revision: str = '4f8a2c6e1b93'
down_revision: Union[str, Sequence[str], None] = 'b2f6c1d8e4a7'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('users', sa.Column('google_sub', sqlmodel.sql.sqltypes.AutoString(), nullable=True))
    op.create_index(op.f('ix_users_google_sub'), 'users', ['google_sub'], unique=True)
    # Accounts created through Google sign-in already carry their Google subject
    op.execute("UPDATE users SET google_sub = oauth_sub WHERE oauth_provider = 'google'")


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(op.f('ix_users_google_sub'), table_name='users')
    op.drop_column('users', 'google_sub')
