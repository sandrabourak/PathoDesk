"""Scope existing records to the operating laboratory and seed clinical permissions."""

from uuid import UUID, uuid5

from alembic import op
import sqlalchemy as sa

revision = "0005_clinical_access"
down_revision = "0004_shared_auth_state"
branch_labels = None
depends_on = None

LAB = UUID("76b734b7-97d8-4357-9011-764510daa2e4")
PATIENTS = ("patient.read", "patient.register", "patient.correct")
ACCESSION = ("case.read", "case.register", "case.prepare", "case.assign")
PATHOLOGY = ("report.read", "draft.edit", "template.use", "case.handover", "temporary.use")
GRANTS = {
    "Development Superadmin": (*PATIENTS, *ACCESSION, *PATHOLOGY, "draft.override", "lease.force", "issued.read"),
    "Administrator": ("case.read", "case.assign", "lease.force"),
    "Accessioning Staff": (*PATIENTS, *ACCESSION),
    "Pathologist": (*PATIENTS, "case.read", "case.register", "case.prepare", *PATHOLOGY),
    "External Clinician": ("issued.read",),
}


def protection(table, fields):
    op.execute(f"DROP TRIGGER IF EXISTS pathodesk_protected_fields ON {table}")
    arguments = ", ".join(f"'{field}'" for field in fields)
    op.execute(f"CREATE TRIGGER pathodesk_protected_fields BEFORE UPDATE ON {table} "
               f"FOR EACH ROW EXECUTE FUNCTION pathodesk_protect_fields({arguments})")


def upgrade():
    op.create_table("laboratories",
        sa.Column("id", sa.Uuid(), primary_key=True), sa.Column("name", sa.String(), nullable=False))
    op.create_table("issued_report_access",
        sa.Column("version_id", sa.Uuid(), sa.ForeignKey("report_versions.id", ondelete="RESTRICT"), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="RESTRICT"), primary_key=True))
    connection = op.get_bind()
    connection.execute(sa.text("INSERT INTO laboratories VALUES (:id, 'Operating laboratory')"), {"id": LAB})
    for table in ("patients", "users"):
        op.add_column(table, sa.Column("laboratory_id", sa.Uuid(), nullable=False, server_default=sa.text(f"'{LAB}'::uuid")))
        op.create_foreign_key(f"fk_{table}_laboratory_id_laboratories", table, "laboratories",
                              ["laboratory_id"], ["id"], ondelete="RESTRICT")
        op.create_index(f"ix_{table}_laboratory_id", table, ["laboratory_id"])
        protection(table, ("id", "created_at", "laboratory_id"))
    protection("laboratories", ("id",))
    protection("issued_report_access", ("version_id", "user_id"))
    for name, codes in GRANTS.items():
        connection.execute(sa.text("""
            INSERT INTO roles (id, name, is_active) VALUES (:id, :name, true) ON CONFLICT (name) DO NOTHING
        """), {"id": uuid5(LAB, name), "name": name})
        for code in codes:
            connection.execute(sa.text("""
                INSERT INTO permissions (id, code) VALUES (:id, :code) ON CONFLICT (code) DO NOTHING
            """), {"id": uuid5(LAB, code), "code": code})
            connection.execute(sa.text("""
                INSERT INTO role_permissions (role_id, permission_id)
                SELECT r.id, p.id FROM roles r CROSS JOIN permissions p
                WHERE r.name=:name AND p.code=:code ON CONFLICT DO NOTHING
            """), {"name": name, "code": code})


def downgrade():
    # Retain catalogue and grants because owner-assigned roles may depend on them.
    for table in ("patients", "users"):
        protection(table, ("id", "created_at"))
        op.drop_index(f"ix_{table}_laboratory_id", table_name=table)
        op.drop_constraint(f"fk_{table}_laboratory_id_laboratories", table, type_="foreignkey")
        op.drop_column(table, "laboratory_id")
    op.drop_table("issued_report_access")
    op.drop_table("laboratories")
