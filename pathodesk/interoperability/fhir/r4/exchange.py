"""Authorized canonical imports, reads and bounded R4 summary searches."""

from hashlib import sha256
from uuid import UUID, uuid4

from sqlalchemy import and_, func, or_, select, true
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import load_only

from .... import db_models as db
from ....audit import audit
from ....clinical_cases import local_date
from ....clinical_patients import register_patient_in_transaction
from ....clinical_repository import ClinicalError, identifiers
from ....db_runtime import DatabaseFailure, DatabaseProblem
from ....issuing_authorities import require_configured_authorities
from ....numbering import LAB_SYSTEM
from .identity import source_uuid
from .inbound import PatientInput, RequestInput
from .machine import MachinePrincipal, integration, integration_query
from .mapping import patient_fields
from .lifecycle import Issuance, Revision, issued_statuses
from ....report_lifecycle import ReportStatus

PATIENT_READ = "fhir.patient.read"
PATIENT_SEARCH = "fhir.patient.search"
PATIENT_CREATE = "fhir.patient.create"
REQUEST_READ = "fhir.request.read"
REQUEST_SEARCH = "fhir.request.search"
REQUEST_CREATE = "fhir.request.create"
REPORT_READ = "fhir.report.read"
REPORT_SEARCH = "fhir.report.search"
DOCUMENT = "fhir.document.read"


def _identity_lock(session, system: str, value: str, resource: str) -> None:
    key = sha256(f"{resource}\x00{system}\x00{value}".encode()).digest()
    session.execute(select(func.pg_advisory_xact_lock(int.from_bytes(key[:8], "big", signed=True))))


def _grant(actor_id, column, resource_id):
    return select(db.FhirGrant.id).where(db.FhirGrant.integration_id == actor_id, column == resource_id).exists()


def _patient_filter(actor_id):
    return and_(db.Patient.laboratory_id == db.FhirIntegration.laboratory_id,
                or_(db.Patient.created_by == actor_id, _grant(actor_id, db.FhirGrant.patient_id, db.Patient.id)))


def _request_filter(actor_id):
    return or_(db.ExaminationRequest.integration_id == actor_id,
               _grant(actor_id, db.FhirGrant.request_id, db.ExaminationRequest.id))


def operation_audit(session, actor_id, operation, kind, identity=None, *, status="success", classification=None,
                    report_id=None):
    if actor_id is not None:
        session.info["integration_actor"] = actor_id
    audit(session, actor_id, "fhir.exchange", kind, identity, report=report_id, outcome=status,
          details={"operation": operation, "result": classification})
    try:
        session.flush()
    except SQLAlchemyError:
        raise DatabaseFailure(DatabaseProblem.UNAVAILABLE) from None


def _patient_wire(session, patient, systems):
    identity_rows = tuple(item for item in identifiers(session, patient.id) if item.system in systems or item.system == LAB_SYSTEM)
    return {"resourceType": "Patient", **patient_fields(patient, identity_rows)}


def _request_wire(row):
    facts = {key: row.clinical_facts[key] for key in ("status", "intent", "code", "authoredOn", "requester", "note")
             if key in row.clinical_facts}
    requester = facts.get("requester")
    if requester:
        facts["requester"] = {"display": requester["display"]}
    return {"resourceType": "ServiceRequest", "id": str(row.id),
            "identifier": [{"system": row.system, "value": row.value}],
            "subject": {"reference": f"Patient/{row.patient_id}"}, **facts}


def _patient_query(principal, permission):
    return integration_query(principal, permission).add_columns(db.Patient).join(
        db.Patient, _patient_filter(db.FhirIntegration.id))


def _request_query(principal, permission):
    return (integration_query(principal, permission).add_columns(db.ExaminationRequest)
            .join(db.ExaminationRequest, _request_filter(db.FhirIntegration.id))
            .join(db.Patient, and_(db.Patient.id == db.ExaminationRequest.patient_id,
                                  db.Patient.laboratory_id == db.FhirIntegration.laboratory_id))
            .where(db.FhirIntegration.identifier_systems.contains(func.jsonb_build_array(db.ExaminationRequest.system))))


def read_resource(runtime, principal, kind, identity):
    with runtime.transaction() as session:
        if kind == "Patient":
            query = _patient_query(principal, PATIENT_READ).where(db.Patient.id == identity)
            wire = lambda actor, row: _patient_wire(session, row, actor.identifier_systems)
        else:
            query = _request_query(principal, REQUEST_READ).where(db.ExaminationRequest.id == identity)
            wire = lambda actor, row: _request_wire(row)
        row = session.execute(query).one_or_none()
        if row is None:
            raise ClinicalError(404, "not_found")
        actor, clinical = row
        expected_systems = tuple(actor.identifier_systems)
        result = wire(actor, clinical)
        final = session.execute(query.execution_options(populate_existing=True)).one_or_none()
        if final is None or tuple(final[0].identifier_systems) != expected_systems:
            raise ClinicalError(404, "not_found")
        operation_audit(session, actor.id, "read", kind, identity)
    return result


def search_identifier(runtime, principal, kind, token):
    system, value = token
    with runtime.transaction() as session:
        permission = PATIENT_SEARCH if kind == "Patient" else REQUEST_SEARCH
        actor = integration(session, principal, permission)
        if system not in actor.identifier_systems and not (kind == "Patient" and system == LAB_SYSTEM):
            raise ClinicalError(422, "identifier_system_unapproved")
        if kind == "Patient":
            query = (_patient_query(principal, permission).join(db.PatientIdentifier)
                     .where(db.PatientIdentifier.system == system, db.PatientIdentifier.value == value))
        else:
            query = _request_query(principal, permission).where(db.ExaminationRequest.system == system,
                                                                db.ExaminationRequest.value == value)
        rows = session.execute(query.limit(2)).all()
        resources = [(_patient_wire(session, row, integration_row.identifier_systems) if kind == "Patient" else
                      _request_wire(row)) for integration_row, row in rows]
        current = integration(session, principal, permission, identity=actor.id)
        if system not in current.identifier_systems and not (kind == "Patient" and system == LAB_SYSTEM):
            raise ClinicalError(403, "exchange_forbidden")
        final = session.execute(query.limit(2).execution_options(populate_existing=True)).all()
        if [row.id for _, row in rows] != [row.id for _, row in final]:
            raise ClinicalError(409, "exchange_scope_changed")
        operation_audit(session, actor.id, "search", kind)
    return resources


def _identifier_match(session, pairs):
    table = db.PatientIdentifier
    owners = set(session.scalars(select(table.patient_id).where(or_(
        *(and_(table.system == system, table.value == value) for system, value in pairs))).limit(len(pairs) + 1)))
    if len(owners) > 1:
        raise ClinicalError(412, "multiple_identifier_owners")
    return next(iter(owners), None)


def import_patient(runtime, principal: MachinePrincipal, body: PatientInput, condition):
    command = body.command()
    pairs = sorted((item.system, item.value) for item in command.external_identifiers)
    if condition is not None and condition not in pairs:
        raise ClinicalError(412, "conditional_identifier_mismatch")
    require_configured_authorities(command.external_identifiers)
    with runtime.transaction() as session:
        actor = integration(session, principal, PATIENT_CREATE)
        if any(system not in actor.identifier_systems for system, _ in pairs):
            raise ClinicalError(422, "identifier_system_unapproved")
        for system, value in pairs:
            _identity_lock(session, system, value, "Patient")
        patient_id = _identifier_match(session, pairs)
        created = patient_id is None
        session.info["integration_actor"] = actor.id
        if created:
            output = register_patient_in_transaction(
                session, command, actor.id, local_date(session, runtime.settings.lab_timezone))
            patient_id = output["id"]
        else:
            if condition is None or _identifier_match(session, (condition,)) != patient_id:
                raise ClinicalError(409, "identifier_conflict")
            match = session.execute(_patient_query(principal, PATIENT_CREATE).where(db.Patient.id == patient_id)).one_or_none()
            if match is None:
                raise ClinicalError(409, "identifier_conflict")
            _, patient = match
            supplied = command.model_dump(include={"first_name", "middle_names", "last_name", "birth_date",
                                                    "administrative_gender"}, exclude_none=True)
            existing_pairs = {(item.system, item.value) for item in identifiers(session, patient_id)}
            if not set(pairs) <= existing_pairs or any(getattr(patient, key) != value for key, value in supplied.items()):
                raise ClinicalError(409, "identifier_conflict")
        final = session.execute(_patient_query(principal, PATIENT_CREATE).where(db.Patient.id == patient_id)
                                .execution_options(populate_existing=True)).one_or_none()
        if final is None or any(system not in final[0].identifier_systems for system, _ in pairs):
            raise ClinicalError(403, "exchange_forbidden")
        result = _patient_wire(session, final[1], final[0].identifier_systems)
        operation_audit(session, actor.id, "create" if created else "conditional-match", "Patient", patient_id)
    return result, created


def _requester(session, reference):
    kind, _, identity = reference.partition("/")
    models = {"Organization": db.Organization, "Practitioner": db.ReferringPhysician}
    model = models.get(kind)
    if model is None:
        raise ClinicalError(422, "invalid_reference")
    row = session.get(model, source_uuid(identity))
    if row is None or not row.is_active or kind == "Organization" and not row.referral_eligible:
        raise ClinicalError(422, "invalid_reference")
    return {"reference": f"{kind}/{row.id}", "display": row.name}


def import_request(runtime, principal: MachinePrincipal, body: RequestInput, condition):
    patient_id = body.patient_id()
    token = body.identifier[0]
    require_configured_authorities((token,))
    pair = token.system, token.value
    if condition is not None and pair != condition:
        raise ClinicalError(412, "conditional_identifier_mismatch")
    facts = body.fields()
    with runtime.transaction() as session:
        query = _patient_query(principal, REQUEST_CREATE).where(db.Patient.id == patient_id)
        scope = session.execute(query).one_or_none()
        if scope is None:
            raise ClinicalError(404, "not_found")
        actor, _ = scope
        if token.system == LAB_SYSTEM or token.system not in actor.identifier_systems:
            raise ClinicalError(422, "identifier_system_unapproved")
        _identity_lock(session, *pair, "ServiceRequest")
        row = session.scalar(select(db.ExaminationRequest).where(db.ExaminationRequest.system == token.system,
                                                                 db.ExaminationRequest.value == token.value))
        created = row is None
        if body.requester:
            if row is not None and row.clinical_facts.get("requester", {}).get("reference") == body.requester.reference:
                facts["requester"] = row.clinical_facts["requester"]
            else:
                facts["requester"] = _requester(session, body.requester.reference)
        if created:
            row = db.ExaminationRequest(id=uuid4(), patient_id=patient_id, integration_id=actor.id,
                                        system=token.system, value=token.value, clinical_facts=facts)
            session.add(row)
            session.flush()
        elif (condition is None or row.patient_id != patient_id or row.clinical_facts != facts
              or session.execute(_request_query(principal, REQUEST_CREATE)
                                 .where(db.ExaminationRequest.id == row.id)).one_or_none() is None):
            raise ClinicalError(409, "identifier_conflict")
        final = session.execute(
            _request_query(principal, REQUEST_CREATE)
            .where(db.ExaminationRequest.id == row.id, _patient_filter(db.FhirIntegration.id))
            .execution_options(populate_existing=True)
        ).one_or_none()
        if final is None or token.system not in final[0].identifier_systems:
            raise ClinicalError(403, "exchange_forbidden")
        operation_audit(session, actor.id, "create" if created else "conditional-match", "ServiceRequest", row.id)
        output = _request_wire(row)
    return output, created


def issued_scope(principal, permission, report_id=None):
    report, version, signature = db.Report, db.ReportVersion, db.ReportVersionAuthorization
    latest = (select(version.id).join(signature, signature.report_version_id == version.id)
              .where(version.report_id == report.id, version.sealed_at.is_not(None), signature.issued_at.is_not(None))
              .order_by(version.version_number.desc()).limit(1).correlate(report).scalar_subquery())
    query = (integration_query(principal, permission).add_columns(report, version, signature, db.Patient.id)
             .join_from(db.FhirIntegration, report, true()).join(db.Case, db.Case.id == report.case_id)
             .join(db.Patient, db.Patient.id == db.Case.patient_id)
             .join(version, version.report_id == report.id)
             .join(signature, signature.report_version_id == version.id)
             .where(db.Patient.laboratory_id == db.FhirIntegration.laboratory_id, version.id == latest,
                    _grant(db.FhirIntegration.id, db.FhirGrant.version_id, version.id)))
    return query.where(report.id == report_id) if report_id else query


def _report_wire(report, version, signature, patient_id):
    from .document import _concept
    from ....terminology.pathology import Context

    if (version.letterhead_snapshot.get("codec") != 1
        or version.patient_snapshot.get("id") != str(patient_id)
        or version.case_snapshot.get("id") != str(report.case_id)
        or version.case_id != report.case_id):
        raise ClinicalError(422, "unsupported_historical_report")
    review = version.review_state_snapshot.get("revision_metadata")
    issued = Issuance(version.sealed_at, signature.authorized_at, signature.authorized_by,
                      signature.issued_at, signature.issued_by,
                      Revision(review["revision_type"]) if review else Revision.ORIGINAL, version.previous_version_id)
    statuses = issued_statuses(ReportStatus(report.status), issued)
    result = {"resourceType": "DiagnosticReport", "id": str(report.id),
              "status": statuses.diagnostic_report, "code": _concept(Context.REPORT_CODE),
              "issued": signature.issued_at.isoformat(), "subject": {"reference": f"Patient/{patient_id}"}}
    if version.diagnosis:
        result["conclusion"] = version.diagnosis
    return result


def reports(runtime, principal, *, identity=None, patient=None, after=None, count=10):
    from .export import safety_for_versions

    with runtime.transaction() as session:
        permission = REPORT_READ if identity else REPORT_SEARCH
        actor = integration(session, principal, permission)
        version = db.ReportVersion
        query = issued_scope(principal, permission, identity).options(load_only(
            version.id, version.report_id, version.case_id, version.previous_version_id, version.sealed_at,
            version.review_state_snapshot, version.letterhead_snapshot, version.patient_snapshot, version.case_snapshot,
            version.diagnosis,
        ))
        if patient is not None:
            query = query.where(db.Patient.id == patient, _patient_filter(db.FhirIntegration.id))
        if after is not None:
            query = query.where(db.Report.id > after)
        query = query.order_by(db.Report.id).limit(count + 1)
        initial = session.execute(query).all()
        locked_ids = [report.id for _, report, _, _, _ in initial[:count]]
        if locked_ids:
            session.execute(select(db.Report.id).where(db.Report.id.in_(locked_ids))
                            .order_by(db.Report.id).with_for_update()).all()
        rows = session.execute(query).all()
        if [(r.id, v.id) for _, r, v, _, _ in initial] != [(r.id, v.id) for _, r, v, _, _ in rows]:
            raise ClinicalError(409, "exchange_scope_changed")
        if identity and not rows:
            raise ClinicalError(404, "not_found")
        page = rows[:count]
        if any(safety_for_versions(session, {report.id: version.id for _, report, version, _, _ in page}).values()):
            raise ClinicalError(409, "exchange_scope_changed")
        output = [_report_wire(report, version, signature, patient_id)
                  for _, report, version, signature, patient_id in page]
        final = session.execute(query).all()
        if [(r.id, v.id) for _, r, v, _, _ in rows] != [(r.id, v.id) for _, r, v, _, _ in final]:
            raise ClinicalError(409, "exchange_scope_changed")
        operation_audit(session, actor.id, "read" if identity else "search", "DiagnosticReport", identity,
                        report_id=identity)
    return output, (rows[count - 1][1].id if len(rows) > count else None)
