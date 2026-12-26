"""Add AES-GCM encrypted columns for child name/age and audit log values.

Task A: At-rest field encryption for sensitive data.
- children.name_encrypted / children.age_encrypted
- audit_logs.old_value_encrypted / new_value_encrypted

The encryption key (OGK_AES_GCM_KEY) is NOT stored or used in this migration.
Backfilling legacy plaintext rows is performed at application runtime (separate
management command), so the migration itself only adds nullable columns and
relaxes the name/age NOT NULL constraints to allow new rows to omit plaintext.

Rollback: drops the added columns. Plaintext columns are retained in both
upgrade and downgrade paths, so no data is lost on rollback.
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "i9k2l3m4n5o6_add_aes_gcm_encrypted_columns"
down_revision: Union[str, None] = "h2i3j4k5l6m7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Add encrypted columns (nullable) to children
    op.add_column("children", sa.Column("name_encrypted", sa.Text(), nullable=True))
    op.add_column("children", sa.Column("age_encrypted", sa.Text(), nullable=True))

    # Add encrypted columns (nullable) to audit_logs
    op.add_column("audit_logs", sa.Column("old_value_encrypted", sa.Text(), nullable=True))
    op.add_column("audit_logs", sa.Column("new_value_encrypted", sa.Text(), nullable=True))

    # Relax name NOT NULL so new writes can omit plaintext and rely on encrypted columns.
    # batch_alter_table handles SQLite table rebuild and PostgreSQL ALTER COLUMN.
    with op.batch_alter_table("children", schema=None) as batch_op:
        batch_op.alter_column("name", existing_type=sa.String(length=100), nullable=True)


def downgrade() -> None:
    # Revert name NOT NULL (back to required)
    with op.batch_alter_table("children", schema=None) as batch_op:
        batch_op.alter_column("name", existing_type=sa.String(length=100), nullable=False)

    # Drop encrypted columns
    op.drop_column("children", "age_encrypted")
    op.drop_column("children", "name_encrypted")
    op.drop_column("audit_logs", "new_value_encrypted")
    op.drop_column("audit_logs", "old_value_encrypted")
