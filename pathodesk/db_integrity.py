"""PostgreSQL integrity definitions for installation by Step 9 or isolated tests."""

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
    "templates", "template_versions", "audit_events",
}
_PERMANENT_FIELDS = {
    "patient_identifiers": ("patient_id", "system", "value"),
    "cases": ("patient_id", "accession_number"),
    "specimens": ("case_id", "identifier"),
    "reports": ("case_id",),
    "templates": ("template_key",),
}
_HISTORY = {"template_versions", "specimen_findings", "audit_events"}


def install_integrity_protections(connection: Connection) -> None:
    """Install in the current schema. Run once as its migration owner in a transaction."""
    if not connection.in_transaction():
        raise ValueError("Install integrity protections inside a PostgreSQL transaction")
    schema, previous = connection.execute(select(func.current_schema(), func.current_setting("search_path"))).one()
    quoted = connection.dialect.identifier_preparer.quote_identifier(schema)
    connection.execute(select(func.set_config("search_path", f"{quoted}, pg_catalog, pg_temp", True)))
    connection.exec_driver_sql(_FUNCTIONS, execution_options={"no_parameters": True})

    def trigger(table: str, name: str, event: str, function: str, args=(), level="ROW"):
        arguments = ", ".join(f"'{arg}'" for arg in args)
        connection.exec_driver_sql(
            f"CREATE TRIGGER {name} BEFORE {event} ON {quoted}.{table} "
            f"FOR EACH {level} EXECUTE FUNCTION {quoted}.{function}({arguments})"
        )

    for table in Base.metadata.sorted_tables:
        name = table.name
        fields = (*table.primary_key.columns.keys(), *(
            field for field in ("created_at", "assigned_at", "granted_at") if field in table.c
        ), *_PERMANENT_FIELDS.get(name, ()))
        # Audit, findings and exact archive definitions have no ordinary mutable fields.
        if name in _HISTORY:
            fields = tuple(table.c.keys())
        trigger(name, "pathodesk_protected_fields", "UPDATE", "pathodesk_protect_fields", fields)
        if name in _REGISTERED:
            trigger(name, "pathodesk_retain_rows", "DELETE", "pathodesk_protect_fields")
            trigger(name, "pathodesk_retain_table", "TRUNCATE", "pathodesk_protect_fields", level="STATEMENT")

    trigger("accession_counters", "pathodesk_monotonic_counter", "UPDATE", "pathodesk_protect_counter", ("last_sequence",))
    trigger("cases", "pathodesk_monotonic_counter", "UPDATE", "pathodesk_protect_counter", ("last_specimen_sequence",))
    trigger("report_versions", "pathodesk_seal_version", "INSERT OR UPDATE", "pathodesk_guard_version")
    trigger("specimen_findings", "pathodesk_add_findings", "INSERT", "pathodesk_guard_findings")
    trigger("report_version_authorizations", "pathodesk_authorize_version", "INSERT OR UPDATE", "pathodesk_guard_authorization")
    connection.exec_driver_sql(
        f"CREATE CONSTRAINT TRIGGER pathodesk_version_requires_seal AFTER INSERT ON {quoted}.report_versions "
        f"DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION {quoted}.pathodesk_require_seal()"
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
