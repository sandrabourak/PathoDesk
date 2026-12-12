"""Run an approved reset in a marked disposable database as its migration owner."""

import argparse
import os
from pathlib import Path
from uuid import UUID, uuid4

from alembic import command
from alembic.config import Config
from alembic.util import CommandError
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError

from .api_demo import DEMO_PERMISSION, impact, verify_marker
from .db_config import (
    DEMO_DATABASE, DEMO_LOCK, DEMO_OWNER, DEMO_ROLE, DEMO_SCHEMA,
    RuntimeDatabaseSettings, create_database_engine, laboratory_timezone,
)
from .db_grants import APPLICATION_COLUMN_UPDATES, grant_database_access
from .db_runtime import DatabaseFailure, DatabaseRuntime
from .synthetic_dataset import populate, provision_organizations
from .synthetic_plan import build_plan

REFERENCE_TABLES = (
    "laboratories", "organizations", "users", "referring_physicians", "roles", "permissions", "user_roles", "role_permissions",
    "templates", "template_versions", "workspace_preferences", "account_activations",
    "disabled_demo_templates", "accession_counters",
)


def matching_url(raw, role):
    url = make_url(raw)
    if (url.drivername != "postgresql+psycopg" or url.database != DEMO_DATABASE or url.username != role
            or url.host not in {"127.0.0.1", "::1", "localhost"} or url.query):
        raise ValueError("Use the designated loopback demo database and separate approved logins.")
    return url


def search_path(connection, schema):
    connection.exec_driver_sql(f"SET LOCAL search_path TO {schema}, pg_catalog, pg_temp")


def approval_details(connection, approval_id):
    return connection.execute(text("""
        SELECT j.actor_id, j.operation, j.fingerprint
        FROM demo_maintenance_approvals j JOIN users u ON u.id = j.actor_id
        WHERE j.id = :id AND j.expires_at > clock_timestamp()
          AND u.is_active AND u.synthetic_access AND u.oidc_subject IS NOT NULL
          AND EXISTS (
              SELECT 1 FROM user_roles m JOIN roles r ON r.id = m.role_id
              JOIN role_permissions g ON g.role_id = r.id JOIN permissions p ON p.id = g.permission_id
              WHERE m.user_id = u.id AND r.is_active AND r.name = 'Development Superadmin'
                AND p.code = :permission
          )
    """), {"id": approval_id, "permission": DEMO_PERMISSION}).one_or_none()


def audit_outcome(connection, actor, approval, outcome, details):
    connection.execute(text("""
        INSERT INTO audit_events (id, actor_type, actor_id, action, resource_type, resource_id, outcome, details)
        VALUES (:id, 'user', :actor, 'demo.maintenance', 'demo', :approval, :outcome,
                jsonb_build_object('result', CAST(:details AS text)))
    """), {"id": uuid4(), "actor": actor, "approval": approval, "outcome": outcome, "details": details})


def copy_reference_data(connection, stage):
    for table in REFERENCE_TABLES:
        # Seeded catalogue rows retain the migration's ids. Conflicting ids or
        # names fail the clone rather than remapping identity or permissions.
        duplicate = " ON CONFLICT DO NOTHING" if table in {"laboratories", "roles", "permissions", "role_permissions"} else ""
        if table in {"roles", "permissions"}:
            business_key = "name" if table == "roles" else "code"
            mismatch = connection.scalar(text(f"""
                SELECT EXISTS (SELECT 1 FROM {stage}.{table} fresh JOIN {DEMO_SCHEMA}.{table} saved
                ON fresh.{business_key} = saved.{business_key} WHERE fresh.id <> saved.id)
            """))
            if mismatch:
                raise ValueError("The demo role catalogue differs from its migrated identity mapping.")
        connection.exec_driver_sql(f"INSERT INTO {stage}.{table} SELECT * FROM {DEMO_SCHEMA}.{table}{duplicate}")
    # Reapply exact role metadata and grants, including removed default grants.
    connection.exec_driver_sql(f"DELETE FROM {stage}.role_permissions")
    connection.exec_driver_sql(f"INSERT INTO {stage}.role_permissions SELECT * FROM {DEMO_SCHEMA}.role_permissions")
    for table in ("roles", "permissions", "laboratories"):
        columns = {"roles": ("description", "is_active", "modified_at"), "permissions": ("description",),
                   "laboratories": APPLICATION_COLUMN_UPDATES["laboratories"]}[table]
        edits = ", ".join(f"{field}=saved.{field}" for field in columns)
        connection.exec_driver_sql(f"UPDATE {stage}.{table} fresh SET {edits} FROM {DEMO_SCHEMA}.{table} saved "
                                   "WHERE fresh.id = saved.id")
    connection.exec_driver_sql(f"""
        SELECT setval('{stage}.laboratory_patient_sequence', last_value, is_called)
        FROM {DEMO_SCHEMA}.laboratory_patient_sequence
    """)


def revoke_demo_access(connection, schema):
    connection.exec_driver_sql(f"REVOKE ALL ON SCHEMA {schema} FROM {DEMO_ROLE}")
    for kind in ("TABLES", "SEQUENCES", "FUNCTIONS"):
        connection.exec_driver_sql(f"REVOKE ALL ON ALL {kind} IN SCHEMA {schema} FROM {DEMO_ROLE}")


def maintain(approval, runtime_url, *, owner_engine=None):
    owner = matching_url(os.environ.get("PATHODESK_DATABASE_URL", ""), DEMO_OWNER)
    runtime_url = matching_url(runtime_url, DEMO_ROLE)
    if (owner.host, owner.port or 5432) != (runtime_url.host, runtime_url.port or 5432):
        raise ValueError("Both logins must use the same demo server.")
    engine = owner_engine or create_database_engine()
    stage = "pathodesk_demo_stage_" + uuid4().hex
    retired = "pathodesk_demo_retired_" + uuid4().hex
    actor = None
    prepared = False
    try:
        with engine.connect() as connection:
            verify_marker(connection)
            if not connection.scalar(text("""
                SELECT current_user = :owner AND pg_get_userbyid(datdba) = current_user
                FROM pg_database WHERE datname = current_database()
            """), {"owner": DEMO_OWNER}):
                raise ValueError("Connect as the dedicated demo migration owner.")
            # Hold this across clone, seed and swap. Live transactions acquire
            # the matching shared lock before accessing the active demo schema.
            if not connection.scalar(text("SELECT pg_try_advisory_lock(:key)"), {"key": DEMO_LOCK}):
                raise ValueError("Demo is busy. Finish active requests and retry the approval.")
            connection.commit()
            try:
                with connection.begin():
                    search_path(connection, DEMO_SCHEMA)
                    authorized = approval_details(connection, approval)
                    if authorized is None:
                        raise ValueError("This maintenance approval is missing, expired or no longer authorized.")
                    actor, operation, fingerprint = authorized
                    counts, actual = impact(connection)
                    if actual != fingerprint or operation == "load" and counts["patients"]:
                        raise ValueError("The approved impact changed. Request a new preview and approval.")
                    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
                    config.attributes.update(connection=connection, schema=stage)
                    command.upgrade(config, "head")
                    copy_reference_data(connection, stage)
                    search_path(connection, stage)
                    if operation != "remove":
                        provision_organizations(connection)
                    grant_database_access(connection, schema=stage, application_role=DEMO_ROLE)
                prepared = True
                if operation != "remove":
                    runtime = DatabaseRuntime(RuntimeDatabaseSettings(runtime_url, stage, laboratory_timezone()))
                    try:
                        populate(runtime, "demo", 13, build_plan(13, 8, 12),
                                 Path("local-data") / f"{stage}.json")
                    finally:
                        runtime.close()
                with connection.begin():
                    search_path(connection, DEMO_SCHEMA)
                    if approval_details(connection, approval) != authorized or impact(connection)[1] != fingerprint:
                        raise ValueError("The approval expired or the impact changed during preparation.")
                    audit_outcome(connection, actor, approval, "success", f"Retained in {retired}")
                    connection.execute(text("DELETE FROM demo_maintenance_approvals WHERE id = :id"), {"id": approval})
                    revoke_demo_access(connection, DEMO_SCHEMA)
                    connection.exec_driver_sql(f"ALTER SCHEMA {DEMO_SCHEMA} RENAME TO {retired}")
                    connection.exec_driver_sql(f"ALTER SCHEMA {stage} RENAME TO {DEMO_SCHEMA}")
                    search_path(connection, DEMO_SCHEMA)
                    audit_outcome(connection, actor, approval, "success", f"{operation} completed")
            except Exception:
                if actor is not None:
                    with connection.begin():
                        search_path(connection, DEMO_SCHEMA)
                        audit_outcome(connection, actor, approval, "failure", "Demo cutover did not complete")
                        if prepared:
                            revoke_demo_access(connection, stage)
                raise
            finally:
                connection.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": DEMO_LOCK})
                connection.commit()
    finally:
        if owner_engine is None:
            engine.dispose()
    return retired


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("approval", type=UUID)
    args = parser.parse_args()
    try:
        retired = maintain(args.approval, os.environ.get("PATHODESK_DEMO_RUNTIME_URL", ""))
    except (ValueError, DatabaseFailure, SQLAlchemyError, CommandError) as error:
        parser.exit(1, f"Demo maintenance stopped ({type(error).__name__}). Review the approval and isolated setup.\n")
    print(f"Demo cutover complete. Historical records retained in {retired}.")


if __name__ == "__main__":
    main()
