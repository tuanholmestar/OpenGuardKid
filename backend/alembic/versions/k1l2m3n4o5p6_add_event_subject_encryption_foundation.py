"""Add event subject encrypted columns and blind index foundation."""

from __future__ import annotations

from typing import Union

from alembic import op
import sqlalchemy as sa

revision: str = "k1l2m3n4o5p6_add_event_subject_encryption_foundation"
down_revision: Union[str, None] = "j0k1l2m3n4o5_add_login_rate_limits"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("events", sa.Column("subject_encrypted", sa.Text(), nullable=True))
    op.add_column("events", sa.Column("subject_blind_index", sa.String(length=64), nullable=True))
    op.create_index("ix_events_subject_blind_index", "events", ["subject_blind_index"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_events_subject_blind_index", table_name="events")
    op.drop_column("events", "subject_blind_index")
    op.drop_column("events", "subject_encrypted") 