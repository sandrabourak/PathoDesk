"""Provision scoped clinical and administrative audit capabilities."""

from uuid import UUID, uuid5

from alembic import op
from sqlalchemy import text

revision = "0012_audit_access"
down_revision = "0011_report_review_status"
branch_labels = None
depends_on = None
NAMESPACE = UUID("76b734b7-97d8-4357-9011-764510daa2e4")
GRANTS = {
    "audit.clinical": ("Pathologist", "Development Superadmin"),
    "audit.administrative": ("Administrator", "Development Superadmin"),
}
INDEXES = {
    "ix_audit_events_chronology": ("occurred_at", "id"),
    "ix_audit_events_report_chronology": ("report_id", "occurred_at", "id"),
    "ix_audit_events_patient_chronology": ("patient_id", "occurred_at", "id"),
}


def upgrade():
    for name, columns in INDEXES.items():
        op.create_index(name, "audit_events", list(columns))
    connection = op.get_bind()
    for code, roles in GRANTS.items():
        connection.execute(text("""
            INSERT INTO permissions (id, code) VALUES (:id, :code) ON CONFLICT (code) DO NOTHING
        """), {"id": uuid5(NAMESPACE, code), "code": code})
        connection.execute(text("""
            INSERT INTO role_permissions (role_id, permission_id)
            SELECT roles.id, permissions.id FROM roles CROSS JOIN permissions
            WHERE roles.name = ANY(:roles) AND permissions.code = :code ON CONFLICT DO NOTHING
        """), {"code": code, "roles": list(roles)})


def downgrade():
    # Older application versions ignore capabilities outside their catalogue.
    for name in INDEXES:
        op.drop_index(name, table_name="audit_events")
