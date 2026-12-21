"""Add blocked_domains_json and allowed_domains_json to policies table

Revision ID: f7g8h9i0j1k2
Revises: e5f6a7b8c9d0
Create Date: 2026-12-21 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = 'f7g8h9i0j1k2'
down_revision: Union[str, None] = 'e5f6a7b8c9d0'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        'policies',
        sa.Column('blocked_domains_json', sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
    )
    op.add_column(
        'policies',
        sa.Column('allowed_domains_json', sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
    )


def downgrade() -> None:
    op.drop_column('policies', 'allowed_domains_json')
    op.drop_column('policies', 'blocked_domains_json')
