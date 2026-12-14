"""Extend report workflow statuses without changing historical versions."""

from alembic import op
from sqlalchemy import text

revision = "0014_report_revisions"
down_revision = "0013_report_authorization"
branch_labels = None
depends_on = None

PREVIOUS = ("draft", "in_progress", "ready_for_review", "completed", "finalized",
            "amendment_in_progress", "amended", "cancelled")
ADDED = ("addendum_in_progress", "appended")
REVISION_GUARD = """
CREATE FUNCTION pathodesk_guard_report_revision() RETURNS trigger
LANGUAGE plpgsql SET search_path FROM CURRENT AS $$
DECLARE
    predecessor report_versions%ROWTYPE;
    revision_kind text;
BEGIN
    IF NEW.letterhead_snapshot ->> 'codec' IS DISTINCT FROM '1'
        OR NEW.previous_version_id IS NULL THEN
        RETURN NEW;
    END IF;
    revision_kind := NEW.review_state_snapshot #>> '{revision_metadata,revision_type}';
    IF TG_OP = 'INSERT' THEN
        PERFORM 1 FROM reports WHERE id = NEW.report_id FOR UPDATE;
        SELECT v.* INTO predecessor
        FROM report_versions v JOIN report_version_authorizations a ON a.report_version_id = v.id
        WHERE v.report_id = NEW.report_id AND v.sealed_at IS NOT NULL AND a.issued_at IS NOT NULL
        ORDER BY v.version_number DESC LIMIT 1;
        IF NOT FOUND OR predecessor.id <> NEW.previous_version_id
            OR NEW.version_number <> predecessor.version_number + 1
            OR revision_kind IS NULL OR revision_kind NOT IN ('amendment', 'addendum')
            OR nullif(btrim(NEW.amendment_reason), '') IS NULL THEN
            RAISE EXCEPTION 'A clinical revision requires the latest issued base, the next version number, a type and reason'
                USING ERRCODE = '23514';
        END IF;
        IF revision_kind = 'addendum' AND ROW(
            NEW.diagnosis, NEW.clinical_information, NEW.comments, NEW.report_date,
            NEW.patient_snapshot, NEW.case_snapshot, NEW.letterhead_snapshot, NEW.template_contributions_snapshot,
            NEW.reporting_pathologist_id, NEW.reporting_pathologist_name, NEW.pathologist_title
        ) IS DISTINCT FROM ROW(
            predecessor.diagnosis, predecessor.clinical_information, predecessor.comments, predecessor.report_date,
            predecessor.patient_snapshot, predecessor.case_snapshot, predecessor.letterhead_snapshot,
            predecessor.template_contributions_snapshot, predecessor.reporting_pathologist_id,
            predecessor.reporting_pathologist_name, predecessor.pathologist_title
        ) THEN
            RAISE EXCEPTION 'An addendum must preserve the previously authorized clinical content'
                USING ERRCODE = '23514';
        END IF;
    ELSIF revision_kind = 'addendum' AND EXISTS (
        (SELECT to_jsonb(f) - 'report_version_id' - 'id' FROM specimen_findings f WHERE f.report_version_id = NEW.id
         EXCEPT
         SELECT to_jsonb(f) - 'report_version_id' - 'id' FROM specimen_findings f WHERE f.report_version_id = NEW.previous_version_id)
        UNION ALL
        (SELECT to_jsonb(f) - 'report_version_id' - 'id' FROM specimen_findings f WHERE f.report_version_id = NEW.previous_version_id
         EXCEPT
         SELECT to_jsonb(f) - 'report_version_id' - 'id' FROM specimen_findings f WHERE f.report_version_id = NEW.id)
    ) THEN
        RAISE EXCEPTION 'An addendum must preserve the previously authorized specimen findings'
            USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$;
"""


def _replace(statuses):
    name = op.f("ck_reports_status_vocabulary")
    op.drop_constraint(name, "reports", type_="check")
    allowed = ", ".join(f"'{status}'" for status in statuses)
    op.create_check_constraint(name, "reports", f"status IN ({allowed})")


def upgrade():
    _replace(PREVIOUS + ADDED)
    op.get_bind().exec_driver_sql(REVISION_GUARD, execution_options={"no_parameters": True})
    op.execute("""CREATE TRIGGER pathodesk_revision_version BEFORE INSERT OR UPDATE ON report_versions
                  FOR EACH ROW EXECUTE FUNCTION pathodesk_guard_report_revision()""")


def downgrade():
    if op.get_bind().scalar(text("SELECT EXISTS (SELECT 1 FROM reports WHERE status IN ('addendum_in_progress', 'appended'))")):
        raise RuntimeError("The previous schema cannot represent addendum statuses.")
    op.execute("DROP TRIGGER pathodesk_revision_version ON report_versions")
    op.execute("DROP FUNCTION pathodesk_guard_report_revision()")
    _replace(PREVIOUS)
