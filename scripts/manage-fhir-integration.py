"""Migration-owner provisioning for explicitly synthetic FHIR actors and grants."""

import argparse
import os
from pathlib import Path
import sys
from uuid import UUID, uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.orm import Session

from pathodesk import db_models as db
from pathodesk.db_config import DEMO_DATABASE, DEMO_SCHEMA, RuntimeDatabaseSettings, create_database_engine
from pathodesk.interoperability.fhir.r4 import exchange
from pathodesk.interoperability.fhir.r4.exchange import operation_audit
from pathodesk.issuing_authorities import issuing_authorities
from pathodesk.permissions import OPERATING_LAB

_PERMISSIONS = sorted(value for value in vars(exchange).values() if isinstance(value, str) and value.startswith("fhir."))


def change_grant(session, args):
    grant = db.FhirGrant
    columns = {"patient": grant.patient_id, "request": grant.request_id, "version": grant.version_id}
    column = columns[args.kind]
    predicate = (grant.integration_id == args.integration, column == args.resource)
    if args.command == "revoke":
        session.execute(delete(grant).where(*predicate))
        return
    if args.kind == "patient":
        patient = session.get(db.Patient, args.resource)
    elif args.kind == "request":
        request = session.get(db.ExaminationRequest, args.resource)
        patient = session.get(db.Patient, request.patient_id) if request else None
    else:
        version = session.get(db.ReportVersion, args.resource)
        signature = session.get(db.ReportVersionAuthorization, args.resource)
        if not version or not version.sealed_at or not signature or not signature.issued_at:
            raise ValueError("An issued version is required")
        case = session.get(db.Case, version.case_id)
        patient = session.get(db.Patient, case.patient_id)
    if patient is None or patient.laboratory_id != OPERATING_LAB:
        raise ValueError("The resource is outside the synthetic operating laboratory")
    if not session.scalar(select(grant.id).where(*predicate)):
        session.execute(insert(grant).values(id=uuid4(), integration_id=args.integration, **{column.key: args.resource}))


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
    settings = RuntimeDatabaseSettings.from_environment()
    if (os.getenv("PATHODESK_ENVIRONMENT") != "development" or settings.url.database == DEMO_DATABASE
        or settings.schema == DEMO_SCHEMA or settings.url.host not in ("127.0.0.1", "::1", "localhost")):
        parser.error("Use an explicitly designated loopback synthetic development database")
    engine = create_database_engine(settings)
    try:
        with Session(engine) as session, session.begin():
            if args.command == "create":
                issuer = os.environ.get("PATHODESK_FHIR_ISSUER")
                if not issuer or args.client in {"pathodesk-web", os.getenv("PATHODESK_FHIR_INTROSPECTION_CLIENT")}:
                    parser.error("Configure a dedicated machine client and trusted issuer")
                approved = {entry.system for entry in issuing_authorities()}
                if set(args.identifier_system) - approved:
                    parser.error("Configure each external issuing authority first")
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
                if session.get(db.FhirIntegration, identity) is None:
                    parser.error("Unknown integration")
                if args.command in ("enable", "disable"):
                    session.execute(update(db.FhirIntegration).where(db.FhirIntegration.id == identity)
                                    .values(active=args.command == "enable", modified_at=func.clock_timestamp()))
                else:
                    change_grant(session, args)
            operation_audit(session, None, "integration-" + args.command, "FHIRIntegration", identity)
        print(identity)
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
