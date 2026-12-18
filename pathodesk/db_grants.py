"""Explicit least-privilege grants, applied by the migration owner after upgrade."""

import os

from sqlalchemy import Connection, inspect, text

from .db_config import create_database_engine


_INSERT = (
    "patients", "patient_identifiers", "accession_counters", "cases", "specimens", "reports",
    "report_drafts", "report_versions", "specimen_findings", "report_version_authorizations",
    "draft_changes", "editing_locks", "audit_events", "deletion_requests",
)
_UPDATE = ("patients", "cases", "specimens", "reports", "report_drafts", "editing_locks")
_DELETE = ("report_drafts", "editing_locks")
_READ_ONLY = ("laboratories", "issued_report_access", "organizations", "templates", "template_versions", "users", "roles", "permissions", "user_roles", "role_permissions")

AUTH_TABLE = "browser_auth_state"
WORKSPACE_TABLES = ("workspace_preferences", "recent_reports")
DEMO_TABLES = ("disabled_demo_templates", "demo_maintenance_approvals")

APPLICATION_TABLE_GRANTS = {
    "SELECT": (*_INSERT, *_READ_ONLY, AUTH_TABLE, *WORKSPACE_TABLES, "account_activations", *DEMO_TABLES, "referring_physicians",
               "fhir_integrations", "examination_requests", "fhir_grants", "fhir_rate_windows"),
    "INSERT": (*_INSERT, AUTH_TABLE, *WORKSPACE_TABLES, "users", "user_roles", "account_activations", *DEMO_TABLES,
               "organizations", "referring_physicians", "examination_requests", "fhir_rate_windows"),
    "UPDATE": (*_UPDATE, "fhir_rate_windows"),
    "DELETE": (*_DELETE, AUTH_TABLE, "recent_reports", "user_roles", "account_activations", "disabled_demo_templates"),
}
APPLICATION_COLUMN_UPDATES = {
    "laboratories": ("name", "affiliated_institution", "street_address", "address_line_2", "postal_code", "city",
                     "region", "country", "telephone", "fax", "email", "website", "director", "modified_at", "modified_by"),
    "organizations": ("name", "street_address", "address_line_2", "postal_code", "city", "region", "country",
                      "telephone", "email", "is_active", "modified_at", "modified_by"),
    "referring_physicians": ("name", "given_name", "family_name", "professional_title", "organization_id",
                            "telephone", "email", "is_active", "modified_at", "modified_by"),
    AUTH_TABLE: ("valid_until", "ciphertext"),
    "workspace_preferences": ("reading_size", "appearance", "sidebar_expanded"),
    "recent_reports": ("opened_at",),
    "users": ("email", "first_name", "last_name", "professional_title", "organization_id", "is_active",
              "modified_at", "deactivated_at", "credential_state", "session_generation"),
    "account_activations": ("digest", "expires_at"),
    "accession_counters": ("last_sequence",),
    "report_versions": ("sealed_at",),
    "report_version_authorizations": ("issued_at", "issued_by"),
    "deletion_requests": ("status", "processed_by", "processed_at", "decision_reason"),
}
APPLICATION_SEQUENCE_GRANTS = ("laboratory_patient_sequence",)
PRIVILEGED_ROLE_NAMES = (
    "pg_read_all_data", "pg_write_all_data", "pg_read_server_files",
    "pg_write_server_files", "pg_execute_server_program", "pg_maintain",
)


def grant_database_access(
    connection: Connection, *, schema: str, application_role: str, maintenance_role: str | None = None,
) -> None:
    """Grant declared privileges to separately provisioned roles in a migrated schema."""
    roles = [application_role, maintenance_role] if maintenance_role else [application_role]
    if len(set(roles)) != len(roles):
        raise ValueError("Application and maintenance roles must be distinct")
    for role in roles:
        safe_role = connection.scalar(text("""
            SELECT NOT (rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls)
                   AND NOT pg_has_role(r.oid, current_user, 'MEMBER')
                   AND NOT EXISTS (
                       SELECT 1 FROM pg_roles privileged
                       WHERE (privileged.rolsuper OR privileged.rolcreatedb OR privileged.rolcreaterole
                              OR privileged.rolreplication OR privileged.rolbypassrls
                              OR privileged.rolname = ANY(:privileged_roles))
                         AND pg_has_role(r.oid, privileged.oid, 'MEMBER')
                   )
            FROM pg_roles r WHERE rolname = :role
        """), {"role": role, "privileged_roles": list(PRIVILEGED_ROLE_NAMES)})
        if not safe_role:
            raise ValueError("Database roles must exist and lack migration-owner or administrative privileges")

    tables = set(inspect(connection).get_table_names(schema=schema))
    expected = {*APPLICATION_TABLE_GRANTS["SELECT"], "alembic_version"}
    if not expected <= tables:
        raise ValueError("Upgrade the PathoDesk schema before applying grants")
    if not set(APPLICATION_SEQUENCE_GRANTS) <= set(inspect(connection).get_sequence_names(schema=schema)):
        raise ValueError("Upgrade the PathoDesk identifier sequence before applying grants")
    quote = connection.dialect.identifier_preparer.quote_identifier
    target = quote(schema)

    def qualified(names):
        return ", ".join(f"{target}.{quote(name)}" for name in names)

    # Remove direct grants from previous provisioning and remove any ambient
    # PUBLIC access in this dedicated schema before applying the allowlist.
    principals = ", ".join(("PUBLIC", *(quote(role) for role in roles)))
    connection.exec_driver_sql(f"REVOKE ALL ON SCHEMA {target} FROM {principals}")
    connection.exec_driver_sql(f"REVOKE ALL ON ALL TABLES IN SCHEMA {target} FROM {principals}")
    connection.exec_driver_sql(f"REVOKE ALL ON ALL SEQUENCES IN SCHEMA {target} FROM {principals}")
    connection.exec_driver_sql(f"REVOKE ALL ON ALL FUNCTIONS IN SCHEMA {target} FROM {principals}")
    app = quote(application_role)
    connection.exec_driver_sql(f"GRANT USAGE ON SCHEMA {target} TO {app}")
    for privilege, names in APPLICATION_TABLE_GRANTS.items():
        connection.exec_driver_sql(f"GRANT {privilege} ON {qualified(names)} TO {app}")
    for table, columns in APPLICATION_COLUMN_UPDATES.items():
        column_list = ", ".join(quote(column) for column in columns)
        connection.exec_driver_sql(f"GRANT UPDATE ({column_list}) ON {qualified((table,))} TO {app}")
    connection.exec_driver_sql(f"GRANT USAGE ON SEQUENCE {qualified(APPLICATION_SEQUENCE_GRANTS)} TO {app}")
    if maintenance_role:
        maintenance = quote(maintenance_role)
        connection.exec_driver_sql(f"GRANT USAGE ON SCHEMA {target} TO {maintenance}")
        readable = qualified(name for name in APPLICATION_TABLE_GRANTS["SELECT"]
                             if name not in (AUTH_TABLE, *WORKSPACE_TABLES, "account_activations", *DEMO_TABLES))
        connection.exec_driver_sql(f"GRANT SELECT ON {readable} TO {maintenance}")


def main() -> None:
    application_role = os.environ.get("PATHODESK_DATABASE_APP_ROLE")
    if not application_role:
        raise ValueError("Set PATHODESK_DATABASE_APP_ROLE to the provisioned non-owner role")
    engine = create_database_engine()
    try:
        with engine.begin() as connection:
            grant_database_access(
                connection, schema=os.environ.get("PATHODESK_DATABASE_SCHEMA", "pathodesk"),
                application_role=application_role,
                maintenance_role=os.environ.get("PATHODESK_DATABASE_MAINTENANCE_ROLE"),
            )
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
