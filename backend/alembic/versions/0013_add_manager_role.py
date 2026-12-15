"""add manager role to memberships check constraint

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-15 11:30:00.000000
"""

from typing import Sequence, Union

from alembic import op

revision: str = "0013"
down_revision: Union[str, Sequence[str], None] = "0012"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_constraint(
        op.f("ck_memberships_role_valid"), "memberships", type_="check"
    )
    op.create_check_constraint(
        op.f("ck_memberships_role_valid"),
        "memberships",
        "role IN ('owner', 'manager', 'reception', 'kitchen', 'housekeeping', 'maintenance')",
    )


def downgrade() -> None:
    op.drop_constraint(
        op.f("ck_memberships_role_valid"), "memberships", type_="check"
    )
    op.create_check_constraint(
        op.f("ck_memberships_role_valid"),
        "memberships",
        "role IN ('owner', 'reception', 'kitchen', 'housekeeping', 'maintenance')",
    )
