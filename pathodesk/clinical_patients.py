"""Canonical registration, identity verification and demographic corrections."""

from uuid import uuid4

from sqlalchemy import Sequence, exists, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import DBAPIError

from . import db_models as db
from .audit import changes_between
from .clinical_commands import PatientDemographics
from .clinical_repository import ClinicalError, audit, fields, identifier_owner, identifiers, patient_projection, record
from .drafts import DraftPatientIdentifier
from .permissions import OPERATING_LAB
from .patients import identity
from .patient_matching import demographic_match
from .numbering import LAB_SYSTEM, format_lab_identifier, laboratory_search_candidates
from .workflow_validation import validate_patient_registration


def check_validation(result):
    if not result.valid:
        raise ClinicalError(422, "invalid_clinical_data", issues=[
            {"code": issue.code, "path": issue.path, "severity": issue.severity}
            for issue in result.issues
        ])


def patient_details(session, patient):
    return {
        **fields(patient),
        "identifiers": [{"system": row.system, "value": row.value} for row in identifiers(session, patient.id)],
    }


def find_identifier(session, system, value):
    identity = identifier_owner(session, system, value)
    if identity is None or session.get(db.Patient, identity).laboratory_id != OPERATING_LAB:
        raise ClinicalError(404, "record_not_found")
    return patient_details(session, record(session, db.Patient, identity))


def search_patients(session, *, given, family, birth_date, laboratory_identifier, identifier, namespace, exact, limit, offset):
    patient, identity = db.Patient, db.PatientIdentifier
    statement = select(patient).where(patient.laboratory_id == OPERATING_LAB)
    for column, value in ((func.concat_ws(" ", patient.first_name, patient.middle_names), given),
                          (patient.last_name, family)):
        if value is not None:
            statement = statement.where(func.lower(column).contains(value.lower(), autoescape=True))
    if birth_date is not None:
        statement = statement.where(patient.birth_date == birth_date)
    # Older callers may explicitly select the reserved namespace using the
    # original identifier filter. It follows the same strict matching rules.
    if namespace == LAB_SYSTEM and identifier is not None:
        if laboratory_identifier is not None:
            return []
        laboratory_identifier, identifier, namespace = identifier, None, None
    if laboratory_identifier is not None:
        candidates = laboratory_search_candidates(laboratory_identifier)
        if not candidates:
            return []
        statement = statement.where(exists(select(identity.id).where(
            identity.patient_id == patient.id, identity.system == LAB_SYSTEM, identity.value.in_(candidates),
        )))
    if identifier is not None or namespace is not None:
        matching = select(identity.id).where(identity.patient_id == patient.id)
        if namespace is not None:
            matching = matching.where(identity.system == namespace)
        else:
            matching = matching.where(identity.system != LAB_SYSTEM)
        if identifier is not None:
            matching = matching.where(identity.value == identifier if exact else identity.value.contains(identifier, autoescape=True))
        statement = statement.where(exists(matching))
    statement = statement.order_by(func.lower(patient.last_name), func.lower(patient.first_name), patient.id)
    return [patient_details(session, row) for row in session.scalars(statement.limit(limit).offset(offset))]


def _check_demographic_matches(session, patient, confirmed):
    if not (patient.birth_date and patient.first_name and patient.last_name):
        return
    # Serialize same-date decisions so concurrent registration cannot miss a
    # newly committed demographic candidate. Identifier uniqueness is separate.
    session.execute(select(func.pg_advisory_xact_lock(1346650113, patient.birth_date.toordinal())))
    submitted = identity(patient)
    candidates = session.scalars(select(db.Patient).where(
        db.Patient.laboratory_id == OPERATING_LAB, db.Patient.birth_date == patient.birth_date, db.Patient.id != patient.id,
        db.Patient.first_name.is_not(None), db.Patient.last_name.is_not(None),
    ).order_by(db.Patient.id))
    matches = [
        (row, reason)
        for row in candidates
        if (reason := demographic_match(submitted, identity(row)))
    ]
    if any(row.id not in confirmed for row, _ in matches):
        reviews = []
        for row, reason in matches:
            details = patient_details(session, row)
            numbers = details["identifiers"]
            reviews.append({
                **{key: details[key] for key in ("id", "first_name", "middle_names", "last_name",
                                                  "birth_date", "administrative_gender")},
                "laboratory_identifier": next((item["value"] for item in numbers if item["system"] == LAB_SYSTEM), ""),
                "external_identifiers": [item for item in numbers if item["system"] != LAB_SYSTEM],
                "match_reason": reason,
            })
        raise ClinicalError(409, "potential_duplicates", matches=reviews)


def _insert_identifiers(session, patient, items, actor, *, skip_existing_lab=False):
    table = db.PatientIdentifier.__table__
    for item in sorted(items, key=lambda identifier: (identifier.system, identifier.value)):
        result = session.scalar(insert(table).values(
            patient_id=patient.id, system=item.system, value=item.value, created_by=actor,
        ).on_conflict_do_nothing(index_elements=[table.c.system, table.c.value]).returning(table.c.id))
        if result is None:
            owner = identifier_owner(session, item.system, item.value)
            if owner != patient.id:
                if skip_existing_lab and item.system == LAB_SYSTEM:
                    return False
                existing = session.get(db.Patient, owner)
                if existing is None or existing.laboratory_id != OPERATING_LAB:
                    raise ClinicalError(409, "identifier_unavailable")
                raise ClinicalError(409, "identifier_already_registered", patient_id=owner)
    return True


def _allocate_lab_identifier(session):
    try:
        value = session.scalar(select(Sequence("laboratory_patient_sequence").next_value()))
    except DBAPIError as error:
        if error.orig.sqlstate == "2200H":
            raise ClinicalError(409, "laboratory_identifier_sequence_exhausted") from None
        raise
    try:
        identifier = format_lab_identifier(value)
    except OverflowError:
        raise ClinicalError(409, "laboratory_identifier_sequence_exhausted") from None
    return DraftPatientIdentifier(system=LAB_SYSTEM, value=identifier)


def register_patient(session, command, actor, today):
    with session.begin():
        return register_patient_in_transaction(session, command, actor, today)


def register_patient_in_transaction(session, command, actor, today):
    """Reuse the registration workflow in an enclosing audited import transaction."""
    if any(item.system == LAB_SYSTEM for item in command.external_identifiers):
        raise ClinicalError(422, "laboratory_identifier_reserved")
    values = command.model_dump(include=set(PatientDemographics.model_fields))
    patient = db.Patient(**values, id=uuid4(), laboratory_id=OPERATING_LAB, revision=1, created_by=actor, modified_by=actor)
    # The sequence is independent of accession numbering and does not
    # recycle failed allocations. Only a committed registration publishes it.
    lab = _allocate_lab_identifier(session)
    check_validation(validate_patient_registration(
        patient_projection(patient, (lab, *command.external_identifiers)),
        today=today, exceptions=patient.demographic_exceptions,
    ))
    session.add(patient)
    session.flush()
    _insert_identifiers(session, patient, command.external_identifiers, actor)
    _check_demographic_matches(session, patient, command.confirmed_matches)
    while not _insert_identifiers(session, patient, (lab,), actor, skip_existing_lab=True):
        lab = _allocate_lab_identifier(session)
    audit(session, actor, "patient.register", "patient", patient.id, patient=patient.id,
          details={"demographic_exceptions": patient.demographic_exceptions} if patient.demographic_exceptions else None)
    result = patient_details(session, patient)
    return result


def correct_patient(session, patient_id, command, actor, today):
    if any(item.system == LAB_SYSTEM for item in command.add_identifiers):
        raise ClinicalError(422, "permanent_identifier")
    with session.begin():
        patient = record(session, db.Patient, patient_id, lock=True)
        if patient.revision != command.revision:
            raise ClinicalError(409, "stale_patient_revision", revision=patient.revision)
        changes = command.model_dump(include=set(PatientDemographics.model_fields), exclude_unset=True)
        previous_values = {name: getattr(patient, name) for name in changes}
        original_identity = patient.first_name, patient.last_name, patient.birth_date
        previous_exceptions = patient.demographic_exceptions
        for name, value in changes.items():
            setattr(patient, name, value)
        with session.no_autoflush:
            current = identifiers(session, patient_id)
            existing = {(row.system, row.value) for row in current}
            additions = tuple(item for item in command.add_identifiers if (item.system, item.value) not in existing)
            projected = patient_projection(patient, (*current, *additions))
            check_validation(validate_patient_registration(projected, today=today, exceptions=patient.demographic_exceptions))
            if original_identity != (patient.first_name, patient.last_name, patient.birth_date):
                _check_demographic_matches(session, patient, command.confirmed_matches)
        _insert_identifiers(session, patient, additions, actor)
        patient.revision += 1
        patient.modified_at = func.clock_timestamp()
        patient.modified_by = actor
        exceptions_changed = patient.demographic_exceptions != previous_exceptions
        recorded = changes_between(previous_values, changes)
        if additions:
            recorded.append({"field": "identifiers_added", "previous": [],
                             "new": [{"system": item.system, "value": item.value} for item in additions]})
        if recorded:
            details = {"changes": recorded}
            if exceptions_changed:
                details.update(previous_demographic_exceptions=previous_exceptions,
                               demographic_exceptions=patient.demographic_exceptions)
            audit(session, actor, "patient.correct", "patient", patient_id, patient=patient_id, details=details)
        session.flush()
        session.refresh(patient)
        result = patient_details(session, patient)
    return result
