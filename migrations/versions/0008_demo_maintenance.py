"""Store demo catalog switches and short-lived maintenance approvals."""

from alembic import op
import sqlalchemy as sa
from uuid import UUID, uuid5

revision = "0008_demo_maintenance"
down_revision = "0007_account_administration"
branch_labels = None
depends_on = None

LAB = UUID("76b734b7-97d8-4357-9011-764510daa2e4")


def upgrade():
    op.create_table(
        "disabled_demo_templates",
        sa.Column("template_key", sa.String(), primary_key=True),
        sa.Column("disabled_by", sa.Uuid(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
    )
    op.create_table(
        "demo_maintenance_approvals",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("actor_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("operation", sa.String(), nullable=False),
        sa.Column("fingerprint", sa.String(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("operation IN ('remove', 'load', 'reset')", name=op.f("ck_demo_maintenance_approvals_operation")),
    )
    for table, field in (("disabled_demo_templates", "template_key"), ("demo_maintenance_approvals", "id")):
        op.execute(f"CREATE TRIGGER pathodesk_protected_fields BEFORE UPDATE ON {table} "
                   f"FOR EACH ROW EXECUTE FUNCTION pathodesk_protect_fields('{field}')")
    op.execute("""CREATE TRIGGER pathodesk_monotonic_counter BEFORE UPDATE ON users
                  FOR EACH ROW EXECUTE FUNCTION pathodesk_protect_counter('session_generation')""")
    connection = op.get_bind()
    permission_id = uuid5(LAB, "demo.manage")
    connection.execute(sa.text("INSERT INTO permissions (id, code) VALUES (:id, 'demo.manage')"), {"id": permission_id})
    connection.execute(sa.text("INSERT INTO role_permissions (role_id, permission_id) "
                               "SELECT id, :permission FROM roles WHERE name = 'Development Superadmin'"),
                       {"permission": permission_id})


def downgrade():
    op.execute("DELETE FROM role_permissions WHERE permission_id IN (SELECT id FROM permissions WHERE code = 'demo.manage')")
    op.execute("DELETE FROM permissions WHERE code = 'demo.manage'")
    op.execute("DROP TRIGGER pathodesk_monotonic_counter ON users")
    op.drop_table("demo_maintenance_approvals")
    op.drop_table("disabled_demo_templates")
