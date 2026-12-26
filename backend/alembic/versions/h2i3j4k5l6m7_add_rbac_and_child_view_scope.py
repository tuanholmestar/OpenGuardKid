"""Add RBAC role scope for child-view accounts.

Revision ID: h2i3j4k5l6m7
Revises: g1h2i3j4k5l6
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "h2i3j4k5l6m7"
down_revision: Union[str, None] = "g1h2i3j4k5l6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("parents", sa.Column("child_view_child_id", sa.String(length=64), nullable=True))
    with op.batch_alter_table("parents") as batch_op:
        batch_op.drop_constraint("ck_parents_role_valid", type_="check")
        batch_op.create_check_constraint(
            "ck_parents_role_valid",
            "role IN ('parent', 'child-view', 'admin')",
        )


def downgrade() -> None:
    with op.batch_alter_table("parents") as batch_op:
        batch_op.drop_constraint("ck_parents_role_valid", type_="check")
        batch_op.create_check_constraint("ck_parents_role_valid", "role IN ('parent')")
    op.drop_column("parents", "child_view_child_id")
