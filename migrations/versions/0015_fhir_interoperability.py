"""Install protected synthetic FHIR identity, order and rate-limit storage."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "0015_fhir_interoperability"
down_revision = "0014_report_revisions"
branch_labels = None
depends_on = None


def _reference(name, table, **kwargs):
    return sa.Column(name, sa.Uuid(), sa.ForeignKey(f"{table}.id", ondelete="RESTRICT"), **kwargs)


def _timestamp(name):
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)


def upgrade():
    op.create_table(
        "fhir_integrations", _reference("id", "users", primary_key=True),
        sa.Column("label", sa.String(160), nullable=False), sa.Column("issuer", sa.String(512), nullable=False),
        sa.Column("client_id", sa.String(160), nullable=False), sa.Column("subject", sa.String(160), nullable=False),
        _reference("laboratory_id", "laboratories", nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("synthetic_access", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("permissions", JSONB(), nullable=False), sa.Column("identifier_systems", JSONB(), nullable=False),
        _timestamp("created_at"), _timestamp("modified_at"), sa.UniqueConstraint("issuer", "client_id", "subject"),
    )
    op.create_table(
        "examination_requests", sa.Column("id", sa.Uuid(), primary_key=True),
        _reference("patient_id", "patients", nullable=False), _reference("integration_id", "fhir_integrations", nullable=False),
        sa.Column("system", sa.String(512), nullable=False), sa.Column("value", sa.String(256), nullable=False),
        sa.Column("clinical_facts", JSONB(), nullable=False), _timestamp("created_at"),
        sa.UniqueConstraint("system", "value"), sa.UniqueConstraint("id", "patient_id"),
    )
    op.create_table(
        "fhir_grants", sa.Column("id", sa.Uuid(), primary_key=True),
        _reference("integration_id", "fhir_integrations", nullable=False), _reference("patient_id", "patients"),
        _reference("request_id", "examination_requests"), _reference("version_id", "report_versions"),
        sa.CheckConstraint("num_nonnulls(patient_id, request_id, version_id) = 1", name="single_resource"),
        sa.UniqueConstraint("integration_id", "patient_id"), sa.UniqueConstraint("integration_id", "request_id"),
        sa.UniqueConstraint("integration_id", "version_id"),
    )
    op.create_table("fhir_rate_windows", sa.Column("bucket", sa.String(80), primary_key=True),
                    sa.Column("minute", sa.Integer(), nullable=False), sa.Column("attempts", sa.Integer(), nullable=False))
    op.add_column("cases", sa.Column("examination_request_id", sa.Uuid()))
    op.create_unique_constraint(None, "cases", ["examination_request_id"])
    op.create_foreign_key(None, "cases", "examination_requests", ["examination_request_id", "patient_id"],
                          ["id", "patient_id"], ondelete="RESTRICT")
    op.drop_constraint(op.f("ck_audit_events_audit_actor"), "audit_events", type_="check")
    op.create_check_constraint("audit_actor", "audit_events",
                               "(actor_type IN ('user', 'integration') AND actor_id IS NOT NULL) OR "
                               "(actor_type = 'system' AND actor_id IS NULL)")
    for table, fields in {
        "fhir_integrations": "'id', 'created_at', 'issuer', 'client_id', 'subject', 'laboratory_id'",
        "examination_requests": "'id', 'patient_id', 'integration_id', 'system', 'value', 'clinical_facts', 'created_at'",
        "fhir_grants": "'id'",
        "fhir_rate_windows": "'bucket'",
    }.items():
        op.execute(f"""CREATE TRIGGER pathodesk_protected_fields BEFORE UPDATE ON {table}
                       FOR EACH ROW EXECUTE FUNCTION pathodesk_protect_fields({fields})""")
    for event, level, suffix in (("DELETE", "ROW", "rows"), ("TRUNCATE", "STATEMENT", "table")):
        op.execute(f"""CREATE TRIGGER pathodesk_retain_{suffix} BEFORE {event} ON examination_requests
                       FOR EACH {level} EXECUTE FUNCTION pathodesk_protect_fields()""")
    op.execute("""CREATE TRIGGER pathodesk_fhir_case_link BEFORE UPDATE ON cases
                  FOR EACH ROW EXECUTE FUNCTION pathodesk_protect_fields('examination_request_id')""")
    op.execute("""CREATE FUNCTION pathodesk_fhir_actor_guard() RETURNS trigger
                  LANGUAGE plpgsql SET search_path FROM CURRENT AS $$
                  BEGIN
                    IF TG_TABLE_NAME = 'fhir_integrations' THEN
                      PERFORM 1 FROM users WHERE id = NEW.id AND NOT is_active
                        AND oidc_issuer IS NULL AND oidc_subject IS NULL FOR UPDATE;
                      IF NOT FOUND OR EXISTS (SELECT 1 FROM user_roles WHERE user_id = NEW.id) THEN
                        RAISE EXCEPTION 'FHIR actor must be a non-human attribution account' USING ERRCODE = '23514';
                      END IF;
                    ELSIF TG_TABLE_NAME = 'users' THEN
                      IF (NEW.is_active OR NEW.oidc_issuer IS NOT NULL OR NEW.oidc_subject IS NOT NULL)
                         AND EXISTS (SELECT 1 FROM fhir_integrations i WHERE i.id = NEW.id) THEN
                        RAISE EXCEPTION 'FHIR actor cannot sign in' USING ERRCODE = '23514';
                      END IF;
                    ELSE
                      PERFORM 1 FROM users WHERE id = NEW.user_id FOR UPDATE;
                      IF EXISTS (SELECT 1 FROM fhir_integrations i WHERE i.id = NEW.user_id) THEN
                        RAISE EXCEPTION 'FHIR actor cannot receive human roles' USING ERRCODE = '23514';
                      END IF;
                    END IF;
                    RETURN NEW;
                  END $$""")
    op.execute("CREATE TRIGGER pathodesk_fhir_actor BEFORE INSERT ON fhir_integrations FOR EACH ROW EXECUTE FUNCTION pathodesk_fhir_actor_guard()")
    op.execute("CREATE TRIGGER pathodesk_fhir_actor BEFORE UPDATE ON users FOR EACH ROW EXECUTE FUNCTION pathodesk_fhir_actor_guard()")
    op.execute("CREATE TRIGGER pathodesk_fhir_actor BEFORE INSERT OR UPDATE ON user_roles FOR EACH ROW EXECUTE FUNCTION pathodesk_fhir_actor_guard()")


def downgrade():
    connection = op.get_bind()
    if connection.scalar(sa.text("SELECT EXISTS (SELECT 1 FROM fhir_integrations)")):
        raise RuntimeError("Restore a pre-interoperability backup to downgrade an installation with FHIR attribution")
    for table in ("user_roles", "users", "fhir_integrations"):
        op.execute(f"DROP TRIGGER pathodesk_fhir_actor ON {table}")
    op.execute("DROP FUNCTION pathodesk_fhir_actor_guard()")
    op.drop_constraint(op.f("ck_audit_events_audit_actor"), "audit_events", type_="check")
    op.create_check_constraint("audit_actor", "audit_events", "(actor_type = 'user' AND actor_id IS NOT NULL) OR "
                               "(actor_type = 'system' AND actor_id IS NULL)")
    op.execute("DROP TRIGGER pathodesk_fhir_case_link ON cases")
    op.drop_column("cases", "examination_request_id")
    for table in ("fhir_rate_windows", "fhir_grants", "examination_requests", "fhir_integrations"):
        op.drop_table(table)
