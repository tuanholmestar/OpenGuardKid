"""Add device-scoped unique index on event idempotency keys

Revision ID: e5f6a7b8c9d0
Revises: d9e0f1a2b3c4
Create Date: 2026-12-19 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = 'e5f6a7b8c9d0'
down_revision: Union[str, None] = 'd9e0f1a2b3c4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

UNIQUE_INDEX_NAME = 'uq_events_device_idempotency_key'
OLD_INDEX_NAME = 'ix_events_idempotency_key'


def _find_duplicate_idempotency_keys(connection) -> list[tuple[str, str]]:
    """Return (device_id, idempotency_key) pairs that already have duplicates."""
    result = connection.execute(
        sa.text(
            """
            SELECT device_id, idempotency_key
            FROM events
            WHERE idempotency_key IS NOT NULL
            GROUP BY device_id, idempotency_key
            HAVING COUNT(*) > 1
            """
        )
    )
    return result.fetchall()


def upgrade() -> None:
    connection = op.get_bind()

    # Safety: refuse to create the uniqueness constraint when duplicate
    # (device_id, idempotency_key) rows already exist. Arbitrarily deleting
    # historical records would silently destroy data. The operator must
    # remediate duplicates before applying this migration.
    duplicates = _find_duplicate_idempotency_keys(connection)
    if duplicates:
        detail = "; ".join(
            f"device_id={device_id}, idempotency_key={key}" for device_id, key in duplicates
        )
        raise RuntimeError(
            "Cannot create unique idempotency index: duplicate "
            f"(device_id, idempotency_key) rows already exist: {detail}"
        )

    # Replace the non-unique, key-only index with a device-scoped partial
    # unique index. The partial WHERE clause preserves support for events
    # ingested without an idempotency key (multiple NULL keys are allowed).
    op.drop_index(OLD_INDEX_NAME, table_name='events')
    op.create_index(
        UNIQUE_INDEX_NAME,
        'events',
        ['device_id', 'idempotency_key'],
        unique=True,
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
        sqlite_where=sa.text("idempotency_key IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index(UNIQUE_INDEX_NAME, table_name='events')
    op.create_index(OLD_INDEX_NAME, 'events', ['idempotency_key'], unique=False)
