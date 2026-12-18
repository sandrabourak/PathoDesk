"""Extend authenticated workspace preferences with appearance and sidebar expansion."""

from alembic import op
import sqlalchemy as sa

revision = "0016_workspace_appearance"
down_revision = "0015_fhir_interoperability"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("workspace_preferences", sa.Column(
        "appearance", sa.String(), nullable=False, server_default="hematoxylin-light"))
    op.add_column("workspace_preferences", sa.Column(
        "sidebar_expanded", sa.Boolean(), nullable=False, server_default=sa.true()))
    op.create_check_constraint(
        "appearance", "workspace_preferences",
        "appearance IN ('hematoxylin-light', 'hematoxylin-dark', 'hematoxylin-system', "
        "'eosin-light', 'eosin-dark', 'eosin-system')",
    )


def downgrade():
    op.drop_constraint(op.f("ck_workspace_preferences_appearance"), "workspace_preferences", type_="check")
    op.drop_column("workspace_preferences", "sidebar_expanded")
    op.drop_column("workspace_preferences", "appearance")
