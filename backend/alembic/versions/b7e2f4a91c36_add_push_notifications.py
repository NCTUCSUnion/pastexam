"""add push notifications

Revision ID: b7e2f4a91c36
Revises: 7e2c4a9b1f58
Create Date: 2026-12-24 12:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'b7e2f4a91c36'
down_revision: str | Sequence[str] | None = '7e2c4a9b1f58'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'push_subscriptions',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('endpoint', sa.String(), nullable=False),
        sa.Column('p256dh', sa.String(), nullable=False),
        sa.Column('auth', sa.String(), nullable=False),
        sa.Column('muted_types', sa.ARRAY(sa.String()), server_default='{}', nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('endpoint'),
    )
    op.create_index('ix_push_subscriptions_user_id', 'push_subscriptions', ['user_id'])
    op.create_table(
        'course_subscriptions',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('course_id', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['course_id'], ['courses.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('user_id', 'course_id'),
    )
    op.create_index('ix_course_subscriptions_course_id', 'course_subscriptions', ['course_id'])
    op.add_column(
        'notifications', sa.Column('pushed_at', sa.DateTime(timezone=True), nullable=True)
    )
    # Announcements users could already see are not news
    op.execute(
        'UPDATE notifications SET pushed_at = now() '
        'WHERE is_active AND (starts_at IS NULL OR starts_at <= now())'
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('notifications', 'pushed_at')
    op.drop_index('ix_course_subscriptions_course_id', table_name='course_subscriptions')
    op.drop_table('course_subscriptions')
    op.drop_index('ix_push_subscriptions_user_id', table_name='push_subscriptions')
    op.drop_table('push_subscriptions')
