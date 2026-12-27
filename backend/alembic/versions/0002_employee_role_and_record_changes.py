"""role for general viewing, corrections without a finding

Revision ID: 0002
Revises: 0001
"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

ROLES = ("admin", "sap_consultant", "data_steward", "reviewer", "auditor")


def _set_roles(roles: tuple[str, ...]) -> None:
    op.drop_constraint(op.f("ck_users_role"), "users", type_="check")
    values = ", ".join(f"'{role}'" for role in roles)
    op.create_check_constraint(op.f("ck_users_role"), "users", f"role IN ({values})")


def upgrade() -> None:
    _set_roles((*ROLES, "employee"))
    op.alter_column("correction_proposals", "issue_id", existing_type=sa.Uuid(), nullable=True)


def downgrade() -> None:
    op.execute("DELETE FROM correction_proposals WHERE issue_id IS NULL")
    op.alter_column("correction_proposals", "issue_id", existing_type=sa.Uuid(), nullable=False)
    # The old model has no role with so few rights, so these accounts are switched off.
    op.execute("UPDATE users SET role = 'auditor', is_active = false WHERE role = 'employee'")
    _set_roles(ROLES)
