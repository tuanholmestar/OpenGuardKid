"""Add wipe_cache command type and devices.data_wipe_completed_at column.

Revision ID: l3m4n5o6p7q8
Revises: k2l3m4n5o6p7_relax_event_subject_nullable
Create Date: 2026-12-27 00:00:00.000000
"""

from pathlib import Path
import sys
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
from backend.app.models.types import UTCDateTime


revision: str = "l3m4n5o6p7q8"
down_revision: Union[str, None] = "k2l3m4n5o6p7_relax_event_subject_nullable"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("commands", schema=None) as batch_op:
        batch_op.drop_constraint("ck_commands_command_type_valid", type_="check")
        batch_op.create_check_constraint(
            "ck_commands_command_type_valid",
            "command_type IN ('lock', 'unlock', 'bonus_15m', 'pause_2h', 'wipe_cache')",
        )

    with op.batch_alter_table("devices", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column("data_wipe_completed_at", UTCDateTime(timezone=True), nullable=True)
        )


def downgrade() -> None:
    with op.batch_alter_table("devices", schema=None) as batch_op:
        batch_op.drop_column("data_wipe_completed_at")

    with op.batch_alter_table("commands", schema=None) as batch_op:
        batch_op.drop_constraint("ck_commands_command_type_valid", type_="check")
        batch_op.create_check_constraint(
            "ck_commands_command_type_valid",
            "command_type IN ('lock', 'unlock', 'bonus_15m', 'pause_2h')",
        )
