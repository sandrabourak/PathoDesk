"""Registered case and specimen operations with server-side numbering."""

from datetime import timedelta
from uuid import uuid4

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from . import db_models as db
from .audit import changes_between
from .clinical_patients import check_validation
from .clinical_repository import (
    ClinicalError, assignment_details, audit, case_specimens, fields, identifiers, patient_projection, record, report_for_case,
)
from .db_numbering import insert_numbered_case, insert_numbered_specimen
from .drafts import DraftCase, DraftSpecimen
from .referrals import case_referrals
from .workflow_validation import validate_case_registration, validate_specimen_registration


def local_date(session, timezone):
    return session.scalar(select(func.clock_timestamp())).astimezone(timezone).date()


def case_details(session, case):
    report = report_for_case(session, case.id)
    return {
        **fields(case),
        "report_id": report.id,
        "report_status": report.status,
        **assignment_details(session, report),
        "specimens": [fields(row) for row in case_specimens(session, case.id)],
    }


def specimen_chronology_exceptions(session, specimen_id, limit, offset):
    record(session, db.Specimen, specimen_id)
    event = db.AuditEvent
    exceptions = session.scalars(select(event).where(
        event.resource_type == "specimen", event.resource_id == specimen_id,
        event.details.has_key("chronology_exception"),
    ).order_by(event.occurred_at.desc(), event.id).limit(limit).offset(offset))
    return [{
        "operation": item.action, "actor_id": item.actor_id, "occurred_at": item.occurred_at,
        **item.details["chronology_exception"],
    } for item in exceptions]


def register_case(session, patient_id, command, actor, timezone):
    with session.begin():
        patient = record(session, db.Patient, patient_id)
        now = session.scalar(select(func.clock_timestamp()))
        case_id = uuid4()
        projected = DraftCase(id=case_id, accession_number=command.external_accession or "", date_received=command.date_received)
        check_validation(validate_case_registration(
            patient_projection(patient, identifiers(session, patient_id)), projected,
            today=now.astimezone(timezone).date(), exceptions=patient.demographic_exceptions,
            accession_source="allocate" if command.external_accession is None else "external",
        ))
        values = case_values(session, command, actor)
        if command.examination_request_id:
            # Serialize attempts to accession one immutable request. The
            # composite FK also prevents linking it to another patient.
            request_id = command.examination_request_id
            session.execute(select(func.pg_advisory_xact_lock(int.from_bytes(request_id.bytes[:8], "big", signed=True))))
            request = session.get(db.ExaminationRequest, request_id)
            if request is None or request.patient_id != patient_id:
                raise ClinicalError(404, "examination_request_not_found")
            if session.scalar(select(db.Case.id).where(db.Case.examination_request_id == request_id)):
                raise ClinicalError(409, "examination_request_already_linked")
            values["examination_request_id"] = request_id
        values.update(id=case_id, patient_id=patient_id, created_by=actor, modified_by=actor)
        if command.external_accession is None:
            try:
                insert_numbered_case(session.connection(), now, timezone, **values)
            except OverflowError:
                raise ClinicalError(409, "annual_accession_sequence_exhausted") from None
        else:
            table = db.Case.__table__
            created = session.scalar(insert(table).values(
                **values, accession_number=command.external_accession,
            ).on_conflict_do_nothing(index_elements=[table.c.accession_number]).returning(table.c.id))
            if created is None:
                raise ClinicalError(409, "accession_already_registered")
        principal = session.info.get("principal")
        assigned = actor if principal and principal.has_role("Pathologist") and "draft.edit" in principal.permissions else None
        report = db.Report(id=uuid4(), case_id=case_id, status="draft", created_by=actor, modified_by=actor,
                           assigned_pathologist_id=assigned)
        session.add(report)
        session.flush()
        audit(session, actor, "case.register", "case", case_id, patient=patient_id, report=report.id)
        audit(session, actor, "report.create", "report", report.id, patient=patient_id, report=report.id)
        if command.clinical_information:
            from .clinical_drafts import initialize_draft

            initialize_draft(session, report, actor, command.clinical_information)
        result = case_details(session, record(session, db.Case, case_id))
    return result


def case_values(session, command, actor, current=None):
    values = command.model_dump(include={"date_received", "requesting_service"})
    return {**values, **case_referrals(session, command, actor, current)}


def apply_case_correction(session, case, report, command, actor, timezone):
    """Apply a correction to the case row locked by the calling service."""
    if case.modified_at != command.expected_modified_at:
        raise ClinicalError(409, "stale_case_metadata", modified_at=case.modified_at)
    if command.date_received > local_date(session, timezone):
        raise ClinicalError(422, "future_receipt")
    if any(row.collection_date and row.collection_date > command.date_received
           for row in case_specimens(session, case.id)):
        raise ClinicalError(422, "receipt_before_collection")
    values = case_values(session, command, actor, case)
    changes = changes_between({name: getattr(case, name) for name in values}, values)
    for name, value in values.items():
        setattr(case, name, value)
    case.modified_at = func.greatest(func.clock_timestamp(), case.modified_at + timedelta(microseconds=1))
    case.modified_by = actor
    if changes:
        audit(session, actor, "case.correct", "case", case.id, patient=case.patient_id, report=report.id,
              details={"fields": [change["field"] for change in changes], "changes": changes})
    session.flush()
    session.refresh(case)


def specimen_values(session, case, command, timezone, *, identity, identifier, allocate):
    values = command.model_dump(include={
        "specimen_name", "collection_date", "fixative_preservation", "specimen_type",
        "anatomical_source", "template_specimen_name",
    })
    specimen = DraftSpecimen(id=identity, identifier=identifier or "", **values)
    patient = record(session, db.Patient, case.patient_id)
    validation = validate_specimen_registration(
        specimen, today=local_date(session, timezone), birth_date=patient.birth_date, received=case.date_received,
        allocate_identifier=allocate, prenatal_reason=command.prenatal_reason,
    )
    check_validation(validation)
    if any(issue.code == "template_incompatible" for issue in validation.issues):
        raise ClinicalError(422, "incompatible_template_association")
    exception = (
        {"kind": "prenatal_collection", "reason": command.prenatal_reason}
        if patient.birth_date and specimen.collection_date and specimen.collection_date < patient.birth_date
        else None
    )
    return values, exception


def insert_specimen(session, case, report, command, actor, timezone, *, identity, position):
    external = command.external_identifier
    values, exception = specimen_values(
        session, case, command, timezone, identity=identity, identifier=external, allocate=external is None,
    )
    values.update(id=identity, position=position, created_by=actor, modified_by=actor)
    if external is None:
        try:
            insert_numbered_specimen(session.connection(), case.id, **values)
        except OverflowError:
            raise ClinicalError(409, "specimen_sequence_exhausted") from None
    else:
        table = db.Specimen.__table__
        created = session.scalar(insert(table).values(
            **values, identifier=external, case_id=case.id,
        ).on_conflict_do_nothing(index_elements=[table.c.case_id, table.c.identifier]).returning(table.c.id))
        if created is None:
            raise ClinicalError(409, "specimen_identifier_already_registered")
    audit(session, actor, "specimen.register", "specimen", identity, patient=case.patient_id, report=report.id,
          details={"chronology_exception": exception} if exception else None)
    return record(session, db.Specimen, identity)
