"""Store authenticated workspace preferences and recent report references."""

from alembic import op
import sqlalchemy as sa
from uuid import UUID, uuid5

revision = "0006_workspace_preferences"
down_revision = "0005_clinical_access"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "workspace_preferences",
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="RESTRICT"), primary_key=True),
        sa.Column("reading_size", sa.String(), nullable=False, server_default="comfortable"),
        sa.CheckConstraint(
            "reading_size IN ('compact', 'comfortable', 'large', 'extra-large')",
            name=op.f("ck_workspace_preferences_reading_size"),
        ),
    )
    op.create_table(
        "recent_reports",
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="RESTRICT"), primary_key=True),
        sa.Column("report_id", sa.Uuid(), sa.ForeignKey("reports.id", ondelete="RESTRICT"), primary_key=True),
        sa.Column("opened_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.execute("""CREATE TRIGGER pathodesk_protected_fields BEFORE UPDATE ON workspace_preferences
                  FOR EACH ROW EXECUTE FUNCTION pathodesk_protect_fields('user_id')""")
    op.execute("""CREATE TRIGGER pathodesk_protected_fields BEFORE UPDATE ON recent_reports
                  FOR EACH ROW EXECUTE FUNCTION pathodesk_protect_fields('user_id', 'report_id')""")
    connection = op.get_bind()
    permission_id = uuid5(UUID("76b734b7-97d8-4357-9011-764510daa2e4"), "account.directory")
    connection.execute(sa.text("INSERT INTO permissions (id, code) VALUES (:id, 'account.directory')"),
                       {"id": permission_id})
    connection.execute(sa.text("""
        INSERT INTO role_permissions (role_id, permission_id)
        SELECT id, :permission FROM roles WHERE name IN ('Administrator', 'Development Superadmin')
    """), {"permission": permission_id})


def downgrade():
    op.execute("DELETE FROM role_permissions WHERE permission_id IN (SELECT id FROM permissions WHERE code = 'account.directory')")
    op.execute("DELETE FROM permissions WHERE code = 'account.directory'")
    op.drop_table("recent_reports")
    op.drop_table("workspace_preferences")
