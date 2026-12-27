"""Relax events.subject to allow encrypted-only rows and add blind index usage.

Event subjects are now stored encrypted in ``subject_encrypted`` with a
deterministic HMAC blind index in ``subject_blind_index``. The plaintext
``subject`` column becomes nullable (NULL for new encrypted-only rows) and its
non-empty check constraint is relaxed to allow NULL. Legacy plaintext rows keep
their plaintext ``subject`` until the backfill/removal step runs.

Plaintext is NOT encrypted or removed by this migration; see the backfill
script and the audit report for the operational sequence.

Revision: k2l3m4n5o6p7
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "k2l3m4n5o6p7_relax_event_subject_nullable"
down_revision: Union[str, None] = "k1l2m3n4o5p6_add_event_subject_encryption_foundation"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("events", schema=None) as batch_op:
        batch_op.alter_column("subject", existing_type=sa.String(length=255), nullable=True)
        batch_op.drop_constraint("ck_events_subject_nonempty", type_="check")
        batch_op.create_check_constraint(
            "ck_events_subject_nonempty",
            "(subject IS NULL OR length(trim(subject)) > 0)",
        )


def downgrade() -> None:
    with op.batch_alter_table("events", schema=None) as batch_op:
        batch_op.drop_constraint("ck_events_subject_nonempty", type_="check")
        batch_op.create_check_constraint(
            "ck_events_subject_nonempty",
            "length(trim(subject)) > 0",
        )
        batch_op.alter_column("subject", existing_type=sa.String(length=255), nullable=False)