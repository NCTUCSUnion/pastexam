"""clear gemini api keys

Revision ID: 6e2d9a4c7b18
Revises: 5c9b3f7d2e14
Create Date: 2026-12-23 20:00:00.000000

"""
from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = '6e2d9a4c7b18'
down_revision: str | Sequence[str] | None = '5c9b3f7d2e14'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Delete the API keys of the removed AI mock exams."""
    # The empty column stays for now: the release before this one still reads it, both
    # while this one starts and after a rollback
    op.execute("UPDATE users SET gemini_api_key = NULL WHERE gemini_api_key IS NOT NULL")


def downgrade() -> None:
    """The keys are gone; the column never left."""
