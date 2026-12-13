"""SQL access and canonical-to-draft projections. Repositories never commit."""

from sqlalchemy import select

from . import db_models as db
from .drafts import DraftCase, DraftPatient, DraftPatientIdentifier, DraftSpecimen
from .patients import LAB_SYSTEM


class ClinicalError(ValueError):
    def __init__(self, status, code, **details):
        super().__init__(code)
        self.status = status
        self.detail = {"code": code, **details}


def record(session, model, identity, *, lock=False):
    result = session.get(model, identity, with_for_update=lock, populate_existing=lock)
    if result is None:
        raise ClinicalError(404, "record_not_found")
    return result


def fields(row):
    return {column.name: getattr(row, column.name) for column in row.__table__.columns}


def assignment_details(session, report):
    identity = report.assigned_pathologist_id
    user = session.get(db.User, identity) if identity else None
    return {"assigned_pathologist_id": identity,
            "assigned_pathologist_name": f"{user.first_name} {user.last_name}" if user else None}


def identifiers(session, patient_id):
    return list(session.scalars(
        select(db.PatientIdentifier).where(db.PatientIdentifier.patient_id == patient_id)
        .order_by((db.PatientIdentifier.system == LAB_SYSTEM).desc(), db.PatientIdentifier.system, db.PatientIdentifier.value)
    ))


def identifier_owner(session, system, value):
    return session.scalar(select(db.PatientIdentifier.patient_id).where(
        db.PatientIdentifier.system == system, db.PatientIdentifier.value == value,
    ))


def patient_projection(patient, identity_rows):
    return DraftPatient(
        id=patient.id,
        given_names=" ".join(part for part in (patient.first_name, patient.middle_names) if part),
        family_name=patient.last_name or "", birth_date=patient.birth_date,
        administrative_gender=patient.administrative_gender,
        identifiers=tuple(DraftPatientIdentifier(system=row.system, value=row.value) for row in identity_rows),
    )


def specimen_projection(row):
    return DraftSpecimen(
        id=row.id, identifier=row.identifier, specimen_name=row.specimen_name or "",
        collection_date=row.collection_date, fixative_preservation=row.fixative_preservation,
        specimen_type=row.specimen_type, anatomical_source=row.anatomical_source,
        template_specimen_name=row.template_specimen_name,
    )


def case_specimens(session, case_id):
    return list(session.scalars(select(db.Specimen).where(
        db.Specimen.case_id == case_id, db.Specimen.removed_at.is_(None),
    ).order_by(db.Specimen.position, db.Specimen.id)))


def case_projection(case, specimens):
    return DraftCase(
        id=case.id, accession_number=case.accession_number, date_received=case.date_received,
        requesting_physician=case.requesting_physician, requesting_service=case.requesting_service,
        specimens=tuple(specimens),
    )


def report_for_case(session, case_id):
    result = session.scalar(select(db.Report).where(db.Report.case_id == case_id))
    if result is None:
        raise ClinicalError(404, "record_not_found")
    return result


def audit(session, actor, action, resource_type, resource_id, *, patient=None, report=None, details=None, outcome="success"):
    session.add(db.AuditEvent(
        actor_type="user" if actor is not None else "system", actor_id=actor,
        action=action, resource_type=resource_type, resource_id=resource_id, patient_id=patient,
        report_id=report, outcome=outcome, details={"development_only": True, **(details or {})},
    ))
