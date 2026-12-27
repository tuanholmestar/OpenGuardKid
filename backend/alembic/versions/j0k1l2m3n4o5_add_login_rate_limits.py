"""Add login rate limits table.

Revision ID: j0k1l2m3n4o5_add_login_rate_limits
Revises: i9k2l3m4n5o6_add_aes_gcm_encrypted_columns
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "j0k1l2m3n4o5_add_login_rate_limits"
down_revision: Union[str, None] = "i9k2l3m4n5o6_add_aes_gcm_encrypted_columns"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "login_rate_limits",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("ip_hash", sa.String(length=64), nullable=False, unique=True),
        sa.Column("window_start", sa.DateTime(), nullable=False),
        sa.Column("count", sa.Integer(), nullable=False, default=0),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_login_rate_limits_ip_hash", "login_rate_limits", ["ip_hash"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_login_rate_limits_ip_hash", table_name="login_rate_limits")
    op.drop_table("login_rate_limits")