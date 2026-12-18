"""Migration-owner provisioning for explicitly synthetic FHIR actors and grants."""

import argparse
import os
import re
from urllib.parse import urlsplit
from pathlib import Path
import sys
from uuid import UUID, uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import CheckConstraint, ForeignKeyConstraint, UniqueConstraint
from sqlalchemy import create_engine, delete, func, insert, inspect, select, text, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.pool import NullPool
from sqlalchemy.orm import Session

from pathodesk import db_models as db
from pathodesk.db_config import DatabaseConfigurationError, _database_url, database_schema
from pathodesk.db_runtime import DatabaseFailure, _privileges_match, _triggers_match
from pathodesk.clinical_repository import ClinicalError
from pathodesk.interoperability.fhir.r4 import exchange
from pathodesk.interoperability.fhir.r4.inbound import exact_identifier
from pathodesk.audit import audit
from pathodesk.issuing_authorities import issuing_authorities
from pathodesk.permissions import OPERATING_LAB

_PERMISSIONS = sorted(value for value in vars(exchange).values() if isinstance(value, str) and value.startswith("fhir."))


def administrative_connection():
    """Accept only the migration owner and a named local development target."""
    url = _database_url(os.getenv("PATHODESK_DATABASE_URL"))
    schema = database_schema(os.getenv("PATHODESK_DATABASE_SCHEMA", "pathodesk"))
    ordinary = (url.database, url.username, schema) == ("pathodesk", "pathodesk_migrator", "pathodesk")
    disposable = ((url.database, url.username) == ("pathodesk_test", "pathodesk_test_runner")
                  and re.fullmatch(r"pathodesk_test_[0-9a-f]{32}", schema))
    password = url.password or os.getenv("PGPASSWORD")
    if (os.getenv("PATHODESK_ENVIRONMENT") != "development" or not (ordinary or disposable)
        or url.host not in ("127.0.0.1", "::1", "localhost") or url.query or not password
        or url.port is None or not 1 <= url.port <= 65535):
        raise DatabaseConfigurationError("Use an explicit loopback migration-owner connection and approved schema")
    return create_engine(
        url.set(password=password), poolclass=NullPool, hide_parameters=True, connect_args={
            "hostaddr": "127.0.0.1" if url.host == "localhost" else url.host,
            "port": url.port, "connect_timeout": 5, "sslmode": "disable",
            "options": f"-csearch_path={schema},pg_catalog,pg_temp -cstatement_timeout=15000 -clock_timeout=5000",
        },
    ), url, schema


def verify_owner(session, url, schema):
    valid = session.scalar(text("""
        SELECT current_database() = :database AND current_user = :owner AND session_user = :owner
               AND current_schema() = :schema AND n.nspowner = (SELECT oid FROM pg_roles WHERE rolname = current_user)
               AND current_schemas(true) = ARRAY[:schema, 'pg_catalog']::name[]
               AND inet_server_addr() IN ('127.0.0.1'::inet, '::1'::inet)
               AND current_setting('session_replication_role') = 'origin'
               AND NOT (SELECT rolsuper FROM pg_roles WHERE rolname = current_user)
        FROM pg_namespace n WHERE n.nspname = :schema
    """), {"database": url.database, "owner": url.username, "schema": schema})
    root = Path(__file__).resolve().parents[1]
    head = ScriptDirectory.from_config(Config(str(root / "alembic.ini"))).get_current_head()
    if not valid or session.scalars(text("SELECT version_num FROM alembic_version")).all() != [head]:
        raise DatabaseConfigurationError("The target is not an owned, migrated PathoDesk schema")
    runtime = "pathodesk_app" if url.database == "pathodesk" else "pathodesk_test_app"
    if not (_privileges_match(session, schema, runtime) and _triggers_match(session, schema)):
        raise DatabaseConfigurationError("Verify restricted runtime grants and integrity triggers")
    verify_exchange_objects(session, schema)


def verify_exchange_objects(session, schema):
    tables = [model.__table__ for model in (
        db.FhirIntegration, db.FhirGrant, db.ExaminationRequest, db.FhirRateWindow)]
    owned = session.scalar(text("""
        SELECT NOT EXISTS (
            SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE n.nspname = :schema AND c.relowner <> n.nspowner
        ) AND NOT EXISTS (
            SELECT 1 FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
            WHERE n.nspname = :schema AND p.proowner <> n.nspowner
        ) AND NOT EXISTS (
            SELECT 1 FROM pg_constraint c JOIN pg_namespace n ON n.oid = c.connamespace
            WHERE n.nspname = :schema AND NOT c.convalidated
        )
    """), {"schema": schema})
    if not owned:
        raise DatabaseConfigurationError("Verify object ownership and constraint validation")
    catalog = inspect(session.connection())
    for table in tables:
        pk = catalog.get_pk_constraint(table.name, schema=schema)["constrained_columns"]
        unique = {tuple(c["column_names"]) for c in catalog.get_unique_constraints(table.name, schema=schema)}
        foreign = {
            (tuple(c["constrained_columns"]), c["referred_schema"] or schema, c["referred_table"],
             tuple(c["referred_columns"]), c["options"].get("ondelete"))
            for c in catalog.get_foreign_keys(table.name, schema=schema)
        }
        checks = {re.sub(r"\s", "", c["sqltext"]) for c in catalog.get_check_constraints(table.name, schema=schema)}
        if pk != list(table.primary_key.columns.keys()):
            raise DatabaseConfigurationError("Verify the interoperability primary keys")
        for constraint in table.constraints:
            columns = tuple(constraint.columns.keys())
            valid = True
            if isinstance(constraint, UniqueConstraint):
                valid = columns in unique
            elif isinstance(constraint, ForeignKeyConstraint):
                target = tuple(element.column.name for element in constraint.elements)
                valid = (columns, schema, constraint.referred_table.name, target, constraint.ondelete) in foreign
            elif isinstance(constraint, CheckConstraint):
                expression = re.sub(r"\s", "", str(constraint.sqltext))
                valid = expression in checks or f"({expression})" in checks
            if not valid:
                raise DatabaseConfigurationError("Verify the interoperability constraints")


def validate_sender(issuer, client, label, subject):
    parsed = urlsplit(issuer)
    if (parsed.scheme not in ("http", "https") or parsed.hostname not in ("127.0.0.1", "::1", "localhost")
        or not parsed.port or parsed.username or parsed.password or parsed.query or parsed.fragment
        or not re.fullmatch(r"/realms/[A-Za-z0-9_.-]+", parsed.path)
        or not re.fullmatch(r"[A-Za-z0-9_.-]{1,160}", client)
        or client in ("pathodesk-web", os.getenv("PATHODESK_FHIR_INTROSPECTION_CLIENT"))
        or not 1 <= len(label.strip()) <= 160 or len(label) > 160 or any(ord(char) < 32 for char in label)
        or not subject.int):
        raise DatabaseConfigurationError("Invalid synthetic integration identity")



def change_grant(session, args):
    grant = db.FhirGrant
    columns = {"patient": grant.patient_id, "request": grant.request_id, "version": grant.version_id}
    column = columns[args.kind]
    predicate = (grant.integration_id == args.integration, column == args.resource)
    existing = session.execute(select(grant.id, column).where(*predicate)).one_or_none()
    if args.command == "revoke":
        if existing:
            session.execute(delete(grant).where(grant.id == existing[0]))
        return (existing[1] if existing else None,
                {"grant_id": existing[0] if existing else None, "grant_kind": args.kind,
                 "changed": existing is not None})
    if args.kind == "patient":
        patient = session.get(db.Patient, args.resource)
        target = patient.id if patient else None
    elif args.kind == "request":
        request = session.get(db.ExaminationRequest, args.resource)
        patient = session.get(db.Patient, request.patient_id) if request else None
        target = request.id if request else None
    else:
        version = session.get(db.ReportVersion, args.resource)
        signature = session.get(db.ReportVersionAuthorization, args.resource)
        if not version or not version.sealed_at or not signature or not signature.issued_at:
            raise ValueError("An issued version is required")
        case = session.get(db.Case, version.case_id)
        patient = session.get(db.Patient, case.patient_id)
        target = version.id
    if patient is None or patient.laboratory_id != OPERATING_LAB:
        raise ValueError("The resource is outside the synthetic operating laboratory")
    identity = existing[0] if existing else uuid4()
    if existing is None:
        session.execute(insert(grant).values(id=identity, integration_id=args.integration, **{column.key: target}))
    return target, {"grant_id": identity, "grant_kind": args.kind, "changed": existing is None}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("create")
    create.add_argument("--label", required=True)
    create.add_argument("--client", required=True)
    create.add_argument("--subject", required=True, type=UUID)
    create.add_argument("--permission", choices=_PERMISSIONS, required=True, action="append")
    create.add_argument("--identifier-system", required=True, action="append")
    for action in ("enable", "disable", "grant", "revoke"):
        sub = commands.add_parser(action)
        sub.add_argument("integration", type=UUID)
        if action in ("grant", "revoke"):
            sub.add_argument("kind", choices=("patient", "request", "version"))
            sub.add_argument("resource", type=UUID)
    args = parser.parse_args()
    engine = None
    try:
        engine, url, schema = administrative_connection()
        return execute(engine, url, schema, args)
    except DatabaseConfigurationError as error:
        print(f"FHIR integration management rejected. {error}", file=sys.stderr)
        return 1
    except (DatabaseFailure, ClinicalError, SQLAlchemyError, ValueError):
        print("FHIR integration management rejected. Check the target, privileges and requested operation.", file=sys.stderr)
        return 1
    finally:
        if engine is not None:
            engine.dispose()


def execute(engine, url, schema, args):
    with Session(engine) as session, session.begin():
        verify_owner(session, url, schema)
        target, trace = None, {}
        if args.command == "create":
            issuer = os.environ.get("PATHODESK_FHIR_ISSUER", "")
            validate_sender(issuer, args.client, args.label, args.subject)
            approved = {entry.system for entry in issuing_authorities()}
            if set(args.identifier_system) - approved:
                raise DatabaseConfigurationError("Configure each external issuing authority first")
            for system in args.identifier_system:
                exact_identifier(system, "namespace-check")
            identity = uuid4()
            session.add(db.User(id=identity, username=f"integration-{identity}", first_name="FHIR",
                                last_name=args.label, is_active=False))
            session.flush()
            session.add(db.FhirIntegration(
                id=identity, label=args.label, issuer=issuer, client_id=args.client, subject=str(args.subject),
                laboratory_id=OPERATING_LAB, active=False, synthetic_access=True,
                permissions=sorted(set(args.permission)), identifier_systems=sorted(set(args.identifier_system)),
            ))
        else:
            identity = args.integration
            if session.get(db.FhirIntegration, identity, with_for_update=True) is None:
                raise DatabaseConfigurationError("Unknown integration")
            if args.command in ("enable", "disable"):
                session.execute(update(db.FhirIntegration).where(db.FhirIntegration.id == identity)
                                .values(active=args.command == "enable", modified_at=func.clock_timestamp()))
            else:
                target, trace = change_grant(session, args)
        audit(session, None, "fhir.integration_manage", "FHIRIntegration", identity,
              details={"operation": args.command, **trace}, verified_grant_target=target)
    print(identity)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
