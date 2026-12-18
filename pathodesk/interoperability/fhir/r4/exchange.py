"""Authorized canonical imports, reads and bounded R4 summary searches."""

from contextlib import contextmanager
from hashlib import sha256
from uuid import uuid4
from uuid import UUID

from sqlalchemy import and_, func, or_, select, text, true
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import load_only

from .... import db_models as db
from ....audit import audit, fhir_clinical_associations
from ....clinical_cases import local_date
from ....clinical_patients import register_patient_in_transaction
from ....clinical_repository import ClinicalError, identifiers
from ....db_runtime import DatabaseFailure, DatabaseProblem
from ....issuing_authorities import require_configured_authorities
from ....numbering import LAB_SYSTEM
from ....permissions import OPERATING_LAB
from .identity import source_uuid
from .inbound import PatientInput, RequestInput
from .machine import MachinePrincipal, integration, integration_query
from .mapping import patient_fields
from .serialization import fhir_json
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


@contextmanager
def _exchange_transaction(runtime):
    with runtime.transaction() as session:
        # A final authorization SELECT must see commits made during preparation,
        # even if a database administrator has changed the role's default.
        session.execute(text("SET TRANSACTION ISOLATION LEVEL READ COMMITTED"))
        yield session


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
                    report_id=None, patient_id=None, version_id=None, action="fhir.exchange", flush=True):
    if actor_id is not None:
        session.info["integration_actor"] = actor_id
        if "integration_label" not in session.info:
            session.info["integration_label"] = session.scalar(select(db.FhirIntegration.label).where(
                db.FhirIntegration.id == actor_id, db.FhirIntegration.laboratory_id == OPERATING_LAB))
        if action == "fhir.exchange" and (not session.info["integration_label"] or patient_id is None):
            raise ClinicalError(409, "exchange_scope_changed")
    event = audit(session, actor_id, action, kind, identity, report=report_id, patient=patient_id, outcome=status,
                  details={"operation": operation, "result": classification, "version_id": version_id})
    if flush:
        _flush_audits(session, [event] if action == "fhir.exchange" else [])
    return event


def _flush_audits(session, clinical):
    try:
        session.flush()
        if clinical:
            event = db.AuditEvent
            valid = session.scalar(select(func.count()).select_from(event).where(
                event.id.in_([item.id for item in clinical]), fhir_clinical_associations(event)))
            if valid != len(clinical):
                raise ClinicalError(409, "exchange_scope_changed")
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
    with _exchange_transaction(runtime) as session:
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
        result = fhir_json(wire(actor, clinical))
        final = session.execute(query.execution_options(populate_existing=True)).one_or_none()
        if final is None or tuple(final[0].identifier_systems) != expected_systems:
            raise ClinicalError(404, "not_found")
        operation_audit(session, actor.id, "read", kind, identity,
                        patient_id=identity if kind == "Patient" else clinical.patient_id)
    return result


def _final_search(session, principal, permission, actor_id, candidate, expected, *, systems=None):
    """Check page membership and local authorization from one statement snapshot."""
    page = candidate.subquery()
    aggregate = select(func.jsonb_agg(page.c.scope)).select_from(page).scalar_subquery()
    query = integration_query(principal, permission).where(db.FhirIntegration.id == actor_id).add_columns(aggregate)
    row = session.execute(query.execution_options(populate_existing=True)).one_or_none()
    if row is None or sorted(row[1] or []) != sorted(expected) or (
        systems is not None and tuple(row[0].identifier_systems) != systems
    ):
        raise ClinicalError(409, "exchange_scope_changed")


def _audit_search(session, actor_id, kind, resources):
    session.info["audit_correlation"] = uuid4()
    if not resources:
        operation_audit(session, actor_id, "empty-search", kind, action="fhir.search_empty")
        return
    events = [
        operation_audit(session, actor_id, "search", kind, identity, patient_id=patient,
                        report_id=report, version_id=version, flush=False)
        for identity, patient, report, version in resources
    ]
    _flush_audits(session, events)


def search_identifier(runtime, principal, kind, token, *, prepare):
    system, value = token
    with _exchange_transaction(runtime) as session:
        permission = PATIENT_SEARCH if kind == "Patient" else REQUEST_SEARCH
        actor = integration(session, principal, permission)
        systems = tuple(actor.identifier_systems)
        if system not in systems and not (kind == "Patient" and system == LAB_SYSTEM):
            raise ClinicalError(422, "identifier_system_unapproved")
        if kind == "Patient":
            query = (_patient_query(principal, permission).join(db.PatientIdentifier)
                     .where(db.PatientIdentifier.system == system, db.PatientIdentifier.value == value))
            model = db.Patient
        else:
            query = _request_query(principal, permission).where(db.ExaminationRequest.system == system,
                                                                db.ExaminationRequest.value == value)
            model = db.ExaminationRequest
        query = query.order_by(model.id).limit(2)
        rows = session.execute(query.execution_options(populate_existing=True)).all()
        resources = [(_patient_wire(session, row, systems) if kind == "Patient" else
                      _request_wire(row)) for _, row in rows]
        result = prepare(resources)
        candidate = query.with_only_columns(func.jsonb_build_array(model.id).label("scope")).correlate(None)
        _final_search(session, principal, permission, actor.id, candidate,
                      [[str(row.id)] for _, row in rows], systems=systems)
        _audit_search(session, actor.id, kind, [(row.id, row.id if kind == "Patient" else row.patient_id, None, None)
                                               for _, row in rows])
    return result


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
    with _exchange_transaction(runtime) as session:
        actor = integration(session, principal, PATIENT_CREATE)
        if any(system not in actor.identifier_systems for system, _ in pairs):
            raise ClinicalError(422, "identifier_system_unapproved")
        for system, value in pairs:
            _identity_lock(session, system, value, "Patient")
        patient_id = _identifier_match(session, pairs)
        created = patient_id is None
        session.info["integration_actor"] = actor.id
        session.info["integration_label"] = actor.label
        session.info["audit_correlation"] = uuid4()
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
            # Human corrections lock this same row. The importer already owns
            # sorted identifier advisory locks and does not take demographic
            # locks on this matched-record path.
            patient = session.get(db.Patient, patient_id, with_for_update=True, populate_existing=True)
            supplied = command.model_dump(include={"first_name", "middle_names", "last_name", "birth_date",
                                                    "administrative_gender"}, exclude_none=True)
            existing_pairs = {(item.system, item.value) for item in identifiers(session, patient_id)}
            if not set(pairs) <= existing_pairs or any(getattr(patient, key) != value for key, value in supplied.items()):
                raise ClinicalError(409, "identifier_conflict")
        systems = tuple(actor.identifier_systems)
        patient = session.get(db.Patient, patient_id)
        result = fhir_json(_patient_wire(session, patient, systems))
        final = session.execute(_patient_query(principal, PATIENT_CREATE).where(db.Patient.id == patient_id)
                                .execution_options(populate_existing=True)).one_or_none()
        if final is None or tuple(final[0].identifier_systems) != systems or any(system not in systems for system, _ in pairs):
            raise ClinicalError(403, "exchange_forbidden")
        operation_audit(session, actor.id, "create" if created else "conditional-match", "Patient", patient_id,
                        patient_id=patient_id)
    return result, created, patient_id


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
    with _exchange_transaction(runtime) as session:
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
        output = fhir_json(_request_wire(row))
        final = session.execute(
            _request_query(principal, REQUEST_CREATE)
            .where(db.ExaminationRequest.id == row.id, _patient_filter(db.FhirIntegration.id))
            .execution_options(populate_existing=True)
        ).one_or_none()
        if final is None or token.system not in final[0].identifier_systems:
            raise ClinicalError(403, "exchange_forbidden")
        operation_audit(session, actor.id, "create" if created else "conditional-match", "ServiceRequest", row.id,
                        patient_id=patient_id)
    return output, created, row.id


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


def reports(runtime, principal, *, identity=None, patient=None, after=None, count=10, prepare=None):
    from .export import safety_for_versions

    with _exchange_transaction(runtime) as session:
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
        initial_rows = session.execute(query).all()
        # Refresh mutates ORM instances held by both result sets.
        initial = [(report.id, selected.id) for _, report, selected, _, _ in initial_rows]
        locked_ids = [report_id for report_id, _ in initial[:count]]
        if locked_ids:
            session.execute(select(db.Report.id).where(db.Report.id.in_(locked_ids))
                            .order_by(db.Report.id).with_for_update()).all()
        rows = session.execute(query.execution_options(populate_existing=True)).all()
        if initial != [(report.id, selected.id) for _, report, selected, _, _ in rows]:
            raise ClinicalError(409, "exchange_scope_changed")
        if identity and not rows:
            raise ClinicalError(404, "not_found")
        page = rows[:count]
        if any(safety_for_versions(session, {report.id: version.id for _, report, version, _, _ in page}).values()):
            raise ClinicalError(409, "exchange_scope_changed")
        output = [_report_wire(report, version, signature, patient_id)
                  for _, report, version, signature, patient_id in page]
        following = rows[count - 1][1].id if len(rows) > count else None
        result = prepare(output, following) if prepare else fhir_json(output[0])
        candidate = query.with_only_columns(func.jsonb_build_array(
            db.Report.id, version.id, db.Patient.id, db.Report.status).label("scope"),
                                            maintain_column_froms=True).correlate(None)
        _final_search(session, principal, permission, actor.id, candidate,
                      [[str(report.id), str(selected.id), str(patient_id), report.status]
                       for _, report, selected, _, patient_id in rows])
        if identity:
            operation_audit(session, actor.id, "read", "DiagnosticReport", identity, report_id=identity,
                            patient_id=page[0][4], version_id=page[0][2].id)
        else:
            _audit_search(session, actor.id, "DiagnosticReport", [
                (report.id, patient_id, report.id, selected.id) for _, report, selected, _, patient_id in page
            ])
    return result
