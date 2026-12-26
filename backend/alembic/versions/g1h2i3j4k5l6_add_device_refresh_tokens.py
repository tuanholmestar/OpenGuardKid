"""Add access and refresh token lifecycle fields to devices.

Revision ID: g1h2i3j4k5l6
Revises: f7g8h9i0j1k2
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "g1h2i3j4k5l6"
down_revision: Union[str, None] = "f7g8h9i0j1k2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("devices", sa.Column("access_token_expires_at", sa.DateTime(), nullable=True))
    op.add_column("devices", sa.Column("refresh_token_hash", sa.String(length=128), nullable=True))
    op.add_column("devices", sa.Column("refresh_token_previous_hash", sa.String(length=128), nullable=True))
    op.add_column("devices", sa.Column("refresh_token_expires_at", sa.DateTime(), nullable=True))
    op.add_column("devices", sa.Column("refresh_token_used_at", sa.DateTime(), nullable=True))
    op.add_column("devices", sa.Column("refresh_token_reused_at", sa.DateTime(), nullable=True))


def downgrade() -> None:
    op.drop_column("devices", "refresh_token_reused_at")
    op.drop_column("devices", "refresh_token_used_at")
    op.drop_column("devices", "refresh_token_expires_at")
    op.drop_column("devices", "refresh_token_previous_hash")
    op.drop_column("devices", "refresh_token_hash")
    op.drop_column("devices", "access_token_expires_at")
