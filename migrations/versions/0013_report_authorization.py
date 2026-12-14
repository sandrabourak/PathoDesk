"""Provision initial authorization and use wall-clock audit timestamps."""

from uuid import UUID, uuid5

from alembic import op
from sqlalchemy import text

revision = "0013_report_authorization"
down_revision = "0012_audit_access"
branch_labels = None
depends_on = None
CODE = "report.authorize"


def upgrade():
    connection = op.get_bind()
    connection.execute(text("""
        INSERT INTO permissions (id, code) VALUES (:id, :code) ON CONFLICT (code) DO NOTHING
    """), {"code": CODE, "id": uuid5(UUID("76b734b7-97d8-4357-9011-764510daa2e4"), CODE)})
    connection.execute(text("""
        INSERT INTO role_permissions (role_id, permission_id)
        SELECT roles.id, permissions.id FROM roles CROSS JOIN permissions
        WHERE roles.name = 'Pathologist' AND permissions.code = :code ON CONFLICT DO NOTHING
    """), {"code": CODE})
    op.alter_column("audit_events", "occurred_at", server_default=text("clock_timestamp()"))


def downgrade():
    # Older application versions ignore permissions outside their catalogue.
    op.alter_column("audit_events", "occurred_at", server_default=text("now()"))
