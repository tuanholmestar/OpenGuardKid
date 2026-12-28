"""Add app_groups, app_group_items, reward_tasks tables and parents TOTP 2FA columns.

Revision ID: m4n5o6p7q8r9
Revises: l3m4n5o6p7q8
Create Date: 2026-12-27 16:00:00.000000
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


revision: str = "m4n5o6p7q8r9"
down_revision: Union[str, None] = "l3m4n5o6p7q8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "app_groups",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column(
            "child_id",
            sa.String(length=64),
            sa.ForeignKey("children.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("description", sa.String(length=255), nullable=True),
        sa.Column("daily_limit_min", sa.Integer(), nullable=True),
        sa.Column("is_archived", sa.Boolean(), nullable=False, server_default=sa.text("0")),
        sa.Column("created_at", UTCDateTime(timezone=True), nullable=False),
        sa.Column("updated_at", UTCDateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "daily_limit_min IS NULL OR (daily_limit_min >= 5 AND daily_limit_min <= 720)",
            name="ck_app_groups_daily_limit_range",
        ),
        sa.UniqueConstraint("child_id", "name", name="uq_app_groups_child_name"),
    )
    op.create_index("ix_app_groups_child_id", "app_groups", ["child_id"])

    op.create_table(
        "app_group_items",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column(
            "group_id",
            sa.String(length=64),
            sa.ForeignKey("app_groups.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "child_id",
            sa.String(length=64),
            sa.ForeignKey("children.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("app_identifier", sa.String(length=128), nullable=False),
        sa.Column("display_name", sa.String(length=100), nullable=True),
        sa.UniqueConstraint("child_id", "app_identifier", name="uq_app_group_items_child_app"),
    )
    op.create_index("ix_app_group_items_group_id", "app_group_items", ["group_id"])
    op.create_index("ix_app_group_items_child_id", "app_group_items", ["child_id"])

    op.create_table(
        "reward_tasks",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column(
            "child_id",
            sa.String(length=64),
            sa.ForeignKey("children.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "parent_id",
            sa.String(length=64),
            sa.ForeignKey("parents.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("title", sa.String(length=120), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("reward_minutes", sa.Integer(), nullable=False),
        sa.Column("due_at", UTCDateTime(timezone=True), nullable=True),
        sa.Column(
            "status",
            sa.String(length=20),
            nullable=False,
            server_default=sa.text("'assigned'"),
        ),
        sa.Column("child_note", sa.String(length=500), nullable=True),
        sa.Column("parent_note", sa.String(length=500), nullable=True),
        sa.Column("submitted_at", UTCDateTime(timezone=True), nullable=True),
        sa.Column("resolved_at", UTCDateTime(timezone=True), nullable=True),
        sa.Column("credited_at", UTCDateTime(timezone=True), nullable=True),
        sa.Column("created_at", UTCDateTime(timezone=True), nullable=False),
        sa.Column("updated_at", UTCDateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "reward_minutes >= 5 AND reward_minutes <= 120",
            name="ck_reward_tasks_minutes_range",
        ),
        sa.CheckConstraint(
            "status IN ('assigned', 'submitted', 'approved', 'rejected')",
            name="ck_reward_tasks_status_valid",
        ),
    )
    op.create_index("ix_reward_tasks_child_id", "reward_tasks", ["child_id"])
    op.create_index("ix_reward_tasks_parent_id", "reward_tasks", ["parent_id"])

    with op.batch_alter_table("parents", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column("totp_enabled", sa.Boolean(), nullable=False, server_default=sa.text("0"))
        )
        batch_op.add_column(
            sa.Column("totp_recovery_codes_hash_json", sa.Text(), nullable=True)
        )
        batch_op.add_column(
            sa.Column("totp_last_used_step", sa.Integer(), nullable=True)
        )


def downgrade() -> None:
    with op.batch_alter_table("parents", schema=None) as batch_op:
        batch_op.drop_column("totp_last_used_step")
        batch_op.drop_column("totp_recovery_codes_hash_json")
        batch_op.drop_column("totp_enabled")

    op.drop_index("ix_reward_tasks_parent_id", table_name="reward_tasks")
    op.drop_index("ix_reward_tasks_child_id", table_name="reward_tasks")
    op.drop_table("reward_tasks")

    op.drop_index("ix_app_group_items_child_id", table_name="app_group_items")
    op.drop_index("ix_app_group_items_group_id", table_name="app_group_items")
    op.drop_table("app_group_items")

    op.drop_index("ix_app_groups_child_id", table_name="app_groups")
    op.drop_table("app_groups")
