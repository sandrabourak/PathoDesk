"""Store administrative session generations and hashed activation challenges."""

from alembic import op
import sqlalchemy as sa
from uuid import UUID, uuid5

revision = "0007_account_administration"
down_revision = "0006_workspace_preferences"
branch_labels = None
depends_on = None

LAB = UUID("76b734b7-97d8-4357-9011-764510daa2e4")


def upgrade():
    op.add_column("users", sa.Column("session_generation", sa.Integer(), nullable=False, server_default="0"))
    op.create_table(
        "account_activations",
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="RESTRICT"), primary_key=True),
        sa.Column("digest", sa.LargeBinary(32), nullable=False, unique=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.execute("""CREATE TRIGGER pathodesk_protected_fields BEFORE UPDATE ON account_activations
                  FOR EACH ROW EXECUTE FUNCTION pathodesk_protect_fields('user_id')""")
    connection = op.get_bind()
    for code in ("account.manage", "account.manage_administrators"):
        connection.execute(sa.text("INSERT INTO permissions (id, code) VALUES (:id, :code)"),
                           {"id": uuid5(LAB, code), "code": code})
    connection.execute(sa.text("""
        INSERT INTO role_permissions (role_id, permission_id)
        SELECT r.id, p.id FROM roles r CROSS JOIN permissions p
        WHERE (r.name = 'Development Superadmin' AND p.code IN ('account.manage', 'account.manage_administrators'))
           OR (r.name = 'Administrator' AND p.code = 'account.manage')
    """))


def downgrade():
    op.execute("""DELETE FROM role_permissions WHERE permission_id IN (
                  SELECT id FROM permissions WHERE code IN ('account.manage', 'account.manage_administrators'))""")
    op.execute("DELETE FROM permissions WHERE code IN ('account.manage', 'account.manage_administrators')")
    op.drop_table("account_activations")
    op.drop_column("users", "session_generation")
