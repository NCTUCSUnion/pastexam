"""add the operation log and the system status

Revision ID: 5b8d2e7f4a16
Revises: a7d4e9c2b615
Create Date: 2026-12-24 02:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '5b8d2e7f4a16'
down_revision: str | Sequence[str] | None = "a7d4e9c2b615"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'operation_logs',
        sa.Column('id', sa.BigInteger(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=True),
        sa.Column('user_name', sa.String(), nullable=True),
        sa.Column('action', sa.String(), nullable=False),
        sa.Column('target_type', sa.String(), nullable=True),
        sa.Column('target_id', sa.Integer(), nullable=True),
        sa.Column('target_name', sa.String(), nullable=True),
        sa.Column('success', sa.Boolean(), nullable=False),
        sa.Column('file_count', sa.Integer(), nullable=False),
        sa.Column('details', postgresql.JSONB(), nullable=False),
        sa.Column('ip', sa.String(), nullable=True),
        sa.Column('device', sa.String(), nullable=True),
        sa.Column('user_agent', sa.String(), nullable=True),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(
        'ix_operation_logs_created_at_id', 'operation_logs', ['created_at', 'id']
    )
    op.create_index(
        'ix_operation_logs_user_id_created_at',
        'operation_logs',
        ['user_id', 'created_at'],
    )
    op.create_index(
        'ix_operation_logs_action_created_at',
        'operation_logs',
        ['action', 'created_at'],
    )
    op.create_index(
        'ix_operation_logs_target_type_target_id_created_at',
        'operation_logs',
        ['target_type', 'target_id', 'created_at'],
    )
    op.create_table(
        'system_checks',
        sa.Column('item', sa.String(), nullable=False),
        sa.Column('status', sa.String(), nullable=False),
        sa.Column('detail', sa.String(), nullable=False),
        sa.Column('checked_at', sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint('item'),
    )
    op.create_table(
        'system_check_days',
        sa.Column('item', sa.String(), nullable=False),
        sa.Column('day', sa.Date(), nullable=False),
        sa.PrimaryKeyConstraint('item', 'day'),
    )
    op.create_table(
        'system_incidents',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('item', sa.String(), nullable=False),
        sa.Column('status', sa.String(), nullable=False),
        sa.Column('started_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('ended_at', sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(
        'ix_system_incidents_open_item',
        'system_incidents',
        ['item'],
        unique=True,
        postgresql_where=sa.text('ended_at IS NULL'),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table('system_incidents')
    op.drop_table('system_check_days')
    op.drop_table('system_checks')
    op.drop_table('operation_logs')
