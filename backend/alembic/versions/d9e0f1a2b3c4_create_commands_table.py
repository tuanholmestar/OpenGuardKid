"""Create commands table for device command management

Revision ID: d9e0f1a2b3c4
Revises: c6d7e8f9a0b1
Create Date: 2026-12-19 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# Import custom UTCDateTime type for migration
import sys
from pathlib import Path
PROJECT_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(PROJECT_ROOT))
from backend.app.models.types import UTCDateTime


# revision identifiers, used by Alembic.
revision: str = 'd9e0f1a2b3c4'
down_revision: Union[str, None] = 'c6d7e8f9a0b1'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'commands',
        sa.Column('id', sa.String(length=64), nullable=False),
        sa.Column('device_id', sa.String(length=64), nullable=False),
        sa.Column('command_type', sa.String(length=32), nullable=False),
        sa.Column('status', sa.String(length=20), nullable=False, server_default=sa.text("'pending'")),
        sa.Column('parameters_json', sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
        sa.Column('issued_by', sa.String(length=64), nullable=True),
        sa.Column('expires_at', UTCDateTime(timezone=True), nullable=True),
        sa.Column('acknowledged_at', UTCDateTime(timezone=True), nullable=True),
        sa.Column('created_at', UTCDateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "command_type IN ('lock', 'unlock', 'bonus_15m', 'pause_2h')",
            name='ck_commands_command_type_valid',
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'acknowledged', 'expired', 'rejected')",
            name='ck_commands_status_valid',
        ),
        sa.ForeignKeyConstraint(['device_id'], ['devices.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_commands_device_status', 'commands', ['device_id', 'status'], unique=False)
    op.create_index('ix_commands_created_at', 'commands', ['created_at'], unique=False)


def downgrade() -> None:
    op.drop_index('ix_commands_created_at', table_name='commands')
    op.drop_index('ix_commands_device_status', table_name='commands')
    op.drop_table('commands')
