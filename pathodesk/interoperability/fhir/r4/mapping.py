"""Allowlisted mapping primitives for already selected clinical records."""

from collections.abc import Iterable
from datetime import date
from typing import TYPE_CHECKING
from uuid import UUID

from . import MappingError
from .identity import Identifier, IdentifierKind, Namespaces, Resource, affiliation_id, identifier, relative_reference, source_uuid

if TYPE_CHECKING:
    from ....db_models import Case, Laboratory, Organization, Patient, PatientIdentifier, ReferringPhysician, Specimen, User


_GENDER = {"female": "female", "male": "male", "other": "other", "unknown": "unknown"}


def _present(**values: object) -> dict[str, object]:
    return {key: value for key, value in values.items() if value is not None and value != ""}


def _name(given: Iterable[str | None], family: str | None, *, display: str | None = None,
          title: str | None = None) -> dict[str, object]:
    return _present(given=[name for name in given if name] or None, family=family,
                    text=display, prefix=[title] if title else None)


def _demographics(identity: UUID, names: dict[str, object], gender: str | None,
                  birth: date | None, identifiers: Iterable[Identifier]) -> dict[str, object]:
    pairs = tuple(identifiers)
    if len({(pair["system"], pair["value"]) for pair in pairs}) != len(pairs):
        raise MappingError("ambiguous_patient_identifier")
    if gender is not None and gender not in _GENDER:
        raise MappingError("invalid_administrative_gender")
    return _present(id=str(source_uuid(identity)), name=[names] if names else None, identifier=list(pairs) or None,
                    gender=_GENDER.get(gender) if gender else None, birthDate=birth.isoformat() if birth else None)


def _contact(row: "Patient | Organization | Laboratory") -> dict[str, object]:
    address = _present(line=[line for line in (row.street_address, row.address_line_2) if line] or None,
                       city=row.city, state=row.region, postalCode=row.postal_code, country=row.country)
    telecom = [{"system": system, "value": value}
               for system, value in (("phone", row.telephone), ("email", row.email)) if value]
    return _present(address=[address] if address else None, telecom=telecom or None)


def patient_fields(patient: "Patient", identifiers: "Iterable[PatientIdentifier]", *,
                   include_contact: bool = False) -> dict[str, object]:
    """Map canonical data. The caller authorizes any optional contact fields."""
    pairs = []
    for row in identifiers:
        if row.patient_id != patient.id:
            raise MappingError("patient_identifier_ownership_mismatch")
        pairs.append(identifier(row.system, row.value))
    result = _demographics(patient.id, _name((patient.first_name, patient.middle_names), patient.last_name),
                           patient.administrative_gender, patient.birth_date, pairs)
    return result | (_contact(patient) if include_contact else {})


def organization_fields(row: "Organization | Laboratory", *, include_contact: bool = False) -> dict[str, object]:
    """Project the directory name and explicitly authorized contact fields."""
    result = _present(id=str(source_uuid(row.id)), name=row.name)
    return result | (_contact(row) if include_contact else {})


def referring_practitioner_fields(row: "ReferringPhysician") -> dict[str, object]:
    name = _name((row.given_name,), row.family_name, display=row.name, title=row.professional_title)
    return _present(id=str(source_uuid(row.id)), name=[name] if name else None)


def pathologist_fields(user: "User", *, clinically_attributed: bool) -> dict[str, object]:
    """Require independent clinical attribution from the calling service."""
    if clinically_attributed is not True:
        raise MappingError("clinical_practitioner_attribution_required")
    name = _name((user.first_name,), user.last_name, title=user.professional_title)
    return _present(id=str(source_uuid(user.id)), name=[name] if name else None)


def referring_affiliation_fields(row: "ReferringPhysician") -> dict[str, object] | None:
    """Map only an explicit directory affiliation."""
    if row.organization_id is None:
        return None
    practitioner, organization = source_uuid(row.id), source_uuid(row.organization_id)
    return {"id": str(affiliation_id(practitioner, organization)),
            "practitioner": {"reference": relative_reference(Resource.PRACTITIONER, practitioner)},
            "organization": {"reference": relative_reference(Resource.ORGANIZATION, organization)}}


def case_fields(case: "Case", namespaces: Namespaces) -> dict[str, object]:
    """Map request identity and links without supplying inferred status or intent."""
    requester = _present(
        reference=relative_reference(Resource.PRACTITIONER, source_uuid(case.requesting_physician_id))
        if case.requesting_physician_id else None,
        display=case.requesting_physician,
    )
    return _present(id=str(source_uuid(case.id)), identifier=[namespaces.business_identifier(
        IdentifierKind.ACCESSION, case.accession_number)], subject={
        "reference": relative_reference(Resource.PATIENT, source_uuid(case.patient_id))
    }, requester=requester or None)


def specimen_fields(specimen: "Specimen", case: "Case", namespaces: Namespaces) -> dict[str, object]:
    """Map the current specimen's known fields, with date-only precision."""
    if specimen.case_id != case.id:
        raise MappingError("specimen_case_ownership_mismatch")
    collection = _present(collectedDateTime=specimen.collection_date.isoformat() if specimen.collection_date else None,
                          bodySite={"text": specimen.anatomical_source} if specimen.anatomical_source else None)
    return _present(id=str(source_uuid(specimen.id)),
                    accessionIdentifier=namespaces.specimen_identifier(case.accession_number, specimen.identifier),
                    subject={"reference": relative_reference(Resource.PATIENT, source_uuid(case.patient_id))},
                    request=[{"reference": relative_reference(Resource.REQUEST, source_uuid(case.id))}],
                    type={"text": specimen.specimen_type} if specimen.specimen_type else None,
                    collection=collection or None)
