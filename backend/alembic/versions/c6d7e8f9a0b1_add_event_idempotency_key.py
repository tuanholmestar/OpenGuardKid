"""Add idempotency_key column to events table

Revision ID: c6d7e8f9a0b1
Revises: b4f1a2c3d4e5
Create Date: 2026-12-19 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c6d7e8f9a0b1'
down_revision: Union[str, None] = 'b4f1a2c3d4e5'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        'events',
        sa.Column('idempotency_key', sa.String(length=128), nullable=True),
    )
    op.create_index('ix_events_idempotency_key', 'events', ['idempotency_key'], unique=False)


def downgrade() -> None:
    op.drop_index('ix_events_idempotency_key', table_name='events')
    op.drop_column('events', 'idempotency_key')
