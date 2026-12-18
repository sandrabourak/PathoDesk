"""PostgreSQL integrity definitions for installation by Step 9 or isolated tests."""

from dataclasses import dataclass

from sqlalchemy import Connection, func, select

from .db_models import Base, ReportVersion, ReportVersionAuthorization


_FUNCTIONS = """
CREATE FUNCTION pathodesk_protect_fields() RETURNS trigger
LANGUAGE plpgsql SET search_path FROM CURRENT AS $$
DECLARE field_name text;
BEGIN
    IF TG_OP <> 'UPDATE' THEN
        RAISE EXCEPTION '% records are retained', TG_TABLE_NAME USING ERRCODE = '23514';
    END IF;
    FOREACH field_name IN ARRAY TG_ARGV LOOP
        IF (to_jsonb(OLD)->field_name) IS DISTINCT FROM (to_jsonb(NEW)->field_name) THEN
            RAISE EXCEPTION 'Cannot change %.%', TG_TABLE_NAME, field_name USING ERRCODE = '23514';
        END IF;
    END LOOP;
    RETURN NEW;
END;
$$;

CREATE FUNCTION pathodesk_protect_counter() RETURNS trigger
LANGUAGE plpgsql SET search_path FROM CURRENT AS $$
BEGIN
    IF (to_jsonb(NEW)->>TG_ARGV[0])::integer < (to_jsonb(OLD)->>TG_ARGV[0])::integer THEN
        RAISE EXCEPTION 'Issued identifier counter cannot decrease' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$;

CREATE FUNCTION pathodesk_guard_version() RETURNS trigger
LANGUAGE plpgsql SET search_path FROM CURRENT AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.sealed_at IS NOT NULL THEN
            RAISE EXCEPTION 'Insert findings before sealing a version' USING ERRCODE = '23514';
        END IF;
    ELSIF OLD.sealed_at IS NOT NULL OR NEW.sealed_at IS NULL
        OR NEW.sealed_at < NEW.completed_at
        OR (to_jsonb(OLD) - 'sealed_at') IS DISTINCT FROM (to_jsonb(NEW) - 'sealed_at')
        OR NOT EXISTS (SELECT 1 FROM specimen_findings WHERE report_version_id = OLD.id) THEN
        RAISE EXCEPTION 'Only the initial seal of a complete version is allowed' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$;

CREATE FUNCTION pathodesk_require_seal() RETURNS trigger
LANGUAGE plpgsql SET search_path FROM CURRENT AS $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM report_versions WHERE id = NEW.id AND sealed_at IS NOT NULL) THEN
        RAISE EXCEPTION 'Clinical version must be sealed before commit' USING ERRCODE = '23514';
    END IF;
    RETURN NULL;
END;
$$;

CREATE FUNCTION pathodesk_guard_findings() RETURNS trigger
LANGUAGE plpgsql SET search_path FROM CURRENT AS $$
DECLARE sealed timestamptz;
BEGIN
    SELECT sealed_at INTO sealed FROM report_versions WHERE id = NEW.report_version_id FOR UPDATE;
    IF NOT FOUND OR sealed IS NOT NULL THEN
        RAISE EXCEPTION 'Findings require an unsealed version' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$;

CREATE FUNCTION pathodesk_guard_authorization() RETURNS trigger
LANGUAGE plpgsql SET search_path FROM CURRENT AS $$
DECLARE sealed timestamptz;
BEGIN
    IF TG_OP = 'UPDATE' AND (
        OLD.issued_at IS NOT NULL OR NEW.issued_at IS NULL
        OR (to_jsonb(OLD) - ARRAY['issued_at','issued_by'])
           IS DISTINCT FROM (to_jsonb(NEW) - ARRAY['issued_at','issued_by'])
    ) THEN
        RAISE EXCEPTION 'Only the first issuance may update an authorization' USING ERRCODE = '23514';
    END IF;
    SELECT sealed_at INTO sealed FROM report_versions WHERE id = NEW.report_version_id FOR UPDATE;
    IF sealed IS NULL OR NEW.authorized_at < sealed THEN
        RAISE EXCEPTION 'Authorization requires a sealed clinical version' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$;
"""

_REGISTERED = {
    "patients", "patient_identifiers", "cases", "specimens", "reports", "accession_counters",
    "report_versions", "specimen_findings", "report_version_authorizations",
    "templates", "template_versions", "audit_events", "organizations", "referring_physicians", "examination_requests",
}
_PERMANENT_FIELDS = {
    "referring_physicians": ("created_by",),
    "fhir_integrations": ("issuer", "client_id", "subject", "laboratory_id"),
    "patients": ("laboratory_id",),
    "users": ("laboratory_id",),
    "patient_identifiers": ("patient_id", "system", "value"),
    "cases": ("patient_id", "accession_number"),
    "specimens": ("case_id", "identifier"),
    "reports": ("case_id",),
    "templates": ("template_key",),
}
_HISTORY = {"template_versions", "specimen_findings", "audit_events", "examination_requests"}


@dataclass(frozen=True)
class IntegrityTrigger:
    table: str
    name: str
    events: str
    function: str
    args: tuple[str, ...] = ()
    row: bool = True
    deferred: bool = False

    @property
    def catalog_type(self) -> int:
        # PostgreSQL pg_trigger.tgtype combines level, timing and event bits.
        event_bits = {"INSERT": 4, "DELETE": 8, "UPDATE": 16, "TRUNCATE": 32}
        return int(self.row) + (0 if self.deferred else 2) + sum(
            event_bits[event] for event in self.events.split(" OR ")
        )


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

FHIR_ACTOR_GUARD = """
CREATE FUNCTION pathodesk_fhir_actor_guard() RETURNS trigger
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
                  END $$
"""

REVISION_TRIGGER = IntegrityTrigger("report_versions", "pathodesk_revision_version", "INSERT OR UPDATE",
                                    "pathodesk_guard_report_revision")


def integrity_triggers():
    """Expected protection definitions, shared by installation and readiness."""
    for table in Base.metadata.sorted_tables:
        name = table.name
        fields = (*table.primary_key.columns.keys(), *(
            field for field in ("created_at", "assigned_at", "granted_at") if field in table.c
        ), *_PERMANENT_FIELDS.get(name, ()))
        # Audit, findings and exact archive definitions have no ordinary mutable fields.
        if name in _HISTORY:
            fields = tuple(table.c.keys())
        yield IntegrityTrigger(name, "pathodesk_protected_fields", "UPDATE", "pathodesk_protect_fields", fields)
        if name in _REGISTERED:
            yield IntegrityTrigger(name, "pathodesk_retain_rows", "DELETE", "pathodesk_protect_fields")
            yield IntegrityTrigger(name, "pathodesk_retain_table", "TRUNCATE", "pathodesk_protect_fields", row=False)

    yield IntegrityTrigger("accession_counters", "pathodesk_monotonic_counter", "UPDATE", "pathodesk_protect_counter", ("last_sequence",))
    yield IntegrityTrigger("cases", "pathodesk_monotonic_counter", "UPDATE", "pathodesk_protect_counter", ("last_specimen_sequence",))
    yield IntegrityTrigger("users", "pathodesk_monotonic_counter", "UPDATE", "pathodesk_protect_counter", ("session_generation",))
    yield IntegrityTrigger("report_versions", "pathodesk_seal_version", "INSERT OR UPDATE", "pathodesk_guard_version")
    yield IntegrityTrigger("specimen_findings", "pathodesk_add_findings", "INSERT", "pathodesk_guard_findings")
    yield IntegrityTrigger("report_version_authorizations", "pathodesk_authorize_version", "INSERT OR UPDATE", "pathodesk_guard_authorization")
    yield IntegrityTrigger("report_versions", "pathodesk_version_requires_seal", "INSERT", "pathodesk_require_seal", deferred=True)
    yield REVISION_TRIGGER
    yield IntegrityTrigger("cases", "pathodesk_fhir_case_link", "UPDATE", "pathodesk_protect_fields", ("examination_request_id",))
    for table, event in (("fhir_integrations", "INSERT"), ("users", "UPDATE"), ("user_roles", "INSERT OR UPDATE")):
        yield IntegrityTrigger(table, "pathodesk_fhir_actor", event, "pathodesk_fhir_actor_guard")


def install_integrity_protections(connection: Connection) -> None:
    """Install in the current schema. Run once as its migration owner in a transaction."""
    if not connection.in_transaction():
        raise ValueError("Install integrity protections inside a PostgreSQL transaction")
    schema, previous = connection.execute(select(func.current_schema(), func.current_setting("search_path"))).one()
    quoted = connection.dialect.identifier_preparer.quote_identifier(schema)
    connection.execute(select(func.set_config("search_path", f"{quoted}, pg_catalog, pg_temp", True)))
    connection.exec_driver_sql(_FUNCTIONS, execution_options={"no_parameters": True})
    connection.exec_driver_sql(REVISION_GUARD, execution_options={"no_parameters": True})
    connection.exec_driver_sql(FHIR_ACTOR_GUARD, execution_options={"no_parameters": True})
    for spec in integrity_triggers():
        header = "CONSTRAINT TRIGGER" if spec.deferred else "TRIGGER"
        timing = "AFTER" if spec.deferred else "BEFORE"
        deferral = "DEFERRABLE INITIALLY DEFERRED " if spec.deferred else ""
        level = "ROW" if spec.row else "STATEMENT"
        arguments = ", ".join(f"'{arg}'" for arg in spec.args)
        connection.exec_driver_sql(
            f"CREATE {header} {spec.name} {timing} {spec.events} ON {quoted}.{spec.table} "
            f"{deferral}FOR EACH {level} EXECUTE FUNCTION {quoted}.{spec.function}({arguments})"
        )
    connection.execute(select(func.set_config("search_path", previous, True)))


def current_issued_version(report_id):
    """Select the most recently issued version independently of clinical completion."""
    return (
        select(ReportVersion.id)
        .join(ReportVersionAuthorization, ReportVersionAuthorization.report_version_id == ReportVersion.id)
        .where(ReportVersion.report_id == report_id, ReportVersionAuthorization.issued_at.is_not(None))
        .order_by(ReportVersionAuthorization.issued_at.desc(), ReportVersion.version_number.desc())
        .limit(1)
    )
