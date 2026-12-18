"""Select immutable clinical fields from a preloaded, authorized report graph."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime
import json
from types import MappingProxyType
from typing import TYPE_CHECKING
from uuid import UUID

from pydantic import ValidationError

from ....drafts import DraftCase, DraftPatient
from ....report_lifecycle import ReportStatus
from . import MappingError
from .identity import Finding, composition_id, identifier, observation_id, source_uuid
from .lifecycle import Issuance, ResourceStatuses, Revision, issued_statuses
from .mapping import _demographics, _name

if TYPE_CHECKING:
    from ....db_models import Report, ReportVersion, ReportVersionAuthorization, SpecimenFindings


@dataclass(frozen=True)
class Attribution:
    actor_id: UUID
    name: str
    title: str | None
    authorized_at: datetime


@dataclass(frozen=True)
class Supplement:
    number: int
    text: str
    reason: str | None
    author: Attribution
    issued_at: datetime


@dataclass(frozen=True)
class HistoricalSpecimen:
    id: UUID
    identifier: str
    position: int
    name: str
    specimen_type: str | None
    anatomical_source: str | None
    collection_date: date | None
    preservation: str | None
    findings: tuple[tuple[Finding, str | None], ...]


@dataclass(frozen=True)
class HistoricalIdentifier:
    system: str
    value: str


@dataclass(frozen=True)
class HistoricalPatient:
    id: UUID
    identifiers: tuple[HistoricalIdentifier, ...]
    given_names: str
    family_name: str
    birth_date: date | None
    administrative_gender: str | None


@dataclass(frozen=True)
class HistoricalCase:
    id: UUID
    accession_number: str
    requesting_service: str | None
    requesting_physician: str | None
    date_received: date | None


@dataclass(frozen=True)
class DocumentContext:
    report_id: UUID
    version_id: UUID
    version_number: int
    patient: HistoricalPatient
    case: HistoricalCase
    referring_organization_name: str | None
    laboratory_id: UUID | None
    referring_organization_id: UUID | None
    requesting_physician_id: UUID | None
    recorded_referral_affiliation: bool
    examination_request_json: str | None
    letterhead: Mapping[str, object]
    specimens: tuple[HistoricalSpecimen, ...]
    statuses: ResourceStatuses
    issuance: Issuance
    clinical_author: Attribution
    revision_author: Attribution
    original_author: Attribution
    diagnosis: str | None
    clinical_information: str | None
    comments: str | None
    report_date: date | None
    completed_at: datetime
    revision_reason: str | None
    addenda: tuple[Supplement, ...]
    carried_findings: tuple[Supplement, ...]

    @property
    def composition_id(self) -> UUID:
        return composition_id(self.version_id)

    def observation_id(self, specimen_id: UUID, finding: Finding) -> UUID:
        if not any(row.id == specimen_id and any(kind == finding and value and value.strip()
                                                for kind, value in row.findings) for row in self.specimens):
            raise MappingError("historical_finding_unavailable")
        return observation_id(self.version_id, specimen_id, finding)

    def patient_fields(self) -> dict[str, object]:
        patient = self.patient
        # Snapshot given_names is a recorded composite. Its components cannot be recovered.
        return _demographics(patient.id, _name((patient.given_names,), patient.family_name),
                             patient.administrative_gender, patient.birth_date,
                             (identifier(row.system, row.value) for row in patient.identifiers))


def require_safe_exchange(*, urgent_warning: bool | None, correction_issued: bool | None,
                          notification_outstanding: bool | None) -> None:
    """Fail closed until clinically significant dynamic safety state can be rendered."""
    if any(value is not False for value in (urgent_warning, correction_issued, notification_outstanding)):
        raise MappingError("exchange_safety_state_unrepresented")


def _timestamp(value: object) -> datetime:
    if not isinstance(value, str):
        raise ValueError
    stamp = datetime.fromisoformat(value)
    if stamp.utcoffset() is None:
        raise ValueError
    return stamp


def _attribution(data: Mapping[str, object]) -> Attribution:
    name, title = data["name"], data.get("title")
    if not isinstance(name, str) or not name.strip() or (title is not None and not isinstance(title, str)):
        raise ValueError
    identity = data["actor_id"]
    if not isinstance(identity, (str, UUID)):
        raise ValueError
    return Attribution(source_uuid(identity), name, title, _timestamp(data["authorized_at"]))


def _supplement(item: Mapping[str, object]) -> Supplement:
    author = _attribution(item)
    issued = _timestamp(item["issued_at"])
    number, text, reason = item["number"], item["text"], item.get("reason")
    if type(number) is not int or number < 1 or not isinstance(text, str) or not text.strip() or (
        reason is not None and not isinstance(reason, str)
    ) or issued < author.authorized_at:
        raise ValueError
    return Supplement(number, text, reason, author, issued)


def document_context(report: "Report", version: "ReportVersion", signature: "ReportVersionAuthorization",
                     findings: "Iterable[SpecimenFindings]", *, case_patient_id: UUID) -> DocumentContext:
    """Construct an issued context using canonical case ownership and frozen clinical fields."""
    if (version.report_id, version.case_id, signature.report_version_id) != (report.id, report.case_id, version.id):
        raise MappingError("report_snapshot_ownership_mismatch")
    source_uuid(report.id)
    source_uuid(version.id)
    if version.previous_version_id == version.id or type(version.version_number) is not int or (
        version.version_number < 1 or (version.version_number == 1) != (version.previous_version_id is None)
    ):
        raise MappingError("inconsistent_revision_lineage")
    try:
        if version.letterhead_snapshot["codec"] != 1:
            raise ValueError
        metadata = version.review_state_snapshot.get("revision_metadata")
        revision = Revision(metadata["revision_type"]) if metadata is not None else Revision.ORIGINAL
        if metadata is not None and source_uuid(metadata["base_version_id"]) != version.previous_version_id:
            raise ValueError
        issuance = Issuance(version.sealed_at, signature.authorized_at, signature.authorized_by,
                            signature.issued_at, signature.issued_by, revision, version.previous_version_id)
        statuses = issued_statuses(ReportStatus(report.status), issuance)
        if statuses is None:
            raise MappingError("report_version_not_issued")
        if (not isinstance(version.completed_at, datetime) or version.completed_at.utcoffset() is None
            or version.completed_at > signature.authorized_at):
            raise MappingError("inconsistent_authorization_chronology")
        patient = DraftPatient.model_validate(version.patient_snapshot)
        case = DraftCase.model_validate({key: version.case_snapshot[key] for key in DraftCase.model_fields if key != "specimens"})
        if source_uuid(patient.id) != source_uuid(case_patient_id):
            raise MappingError("patient_snapshot_ownership_mismatch")
        if case.id != version.case_id or not case.accession_number.strip():
            raise ValueError
        letterhead = {key: version.letterhead_snapshot[key] for key in (
            "name", "institute", "address", "telephone", "fax", "email", "timezone"
        ) if key in version.letterhead_snapshot}
        if "address" in letterhead:
            address = letterhead["address"]
            if not isinstance(address, list) or not all(isinstance(line, str) for line in address):
                raise ValueError
            letterhead["address"] = tuple(address)
        if any(value is not None and not isinstance(value, str) for key, value in letterhead.items() if key != "address"):
            raise ValueError
        review = version.review_state_snapshot
        laboratory = review.get("operating_laboratory_id")
        lab_id = source_uuid(laboratory) if laboratory is not None else None
        request = review.get("examination_request")
        request_json = None
        if request is not None:
            if source_uuid(request["patient_id"]) != patient.id:
                raise MappingError("request_snapshot_ownership_mismatch")
            facts = request["clinical_facts"]
            if facts["status"] != "active" or facts["intent"] != "order":
                raise ValueError
            requester = facts.get("requester")
            request_fields = {key: facts[key] for key in ("status", "intent", "code", "authoredOn", "note") if key in facts}
            if requester:
                request_fields["requester"] = {"display": requester["display"]}
            request_json = json.dumps({
                "id": str(source_uuid(request["id"])),
                "identifier": [identifier(request["system"], request["value"])],
                **request_fields,
            }, allow_nan=False)

        referral = review.get("historical_referral_identity", {})
        referral_id, referrer_id = (source_uuid(referral[key]) if key in referral else None
                                    for key in ("referring_organization_id", "requesting_physician_id"))
        referring = version.case_snapshot.get("referring_organization_name")
        if referring is not None and not isinstance(referring, str):
            raise ValueError
        affiliation = referral.get("recorded_referral_affiliation", False)
        if type(affiliation) is not bool or affiliation and not (
            referral_id and referrer_id and referring and case.requesting_physician
        ):
            raise ValueError
        addenda = tuple(_supplement(item) for item in review.get("addenda", ()))
        carried = tuple(_supplement(item) for item in review.get("carried_findings", ()))
        numbers = {item.number for item in (*addenda, *carried)}
        if len(numbers) != len(addenda) + len(carried):
            raise ValueError
        if revision is Revision.ADDENDUM:
            if not addenda or addenda[-1].number != max(numbers):
                raise ValueError
            author = addenda[-1].author
            clinical_author = _attribution(review["clinical_authorization"])
            if (addenda[-1].issued_at != signature.issued_at or clinical_author.authorized_at > author.authorized_at
                or clinical_author.actor_id != version.reporting_pathologist_id):
                raise ValueError
        else:
            if addenda or version.reporting_pathologist_id != signature.authorized_by:
                raise ValueError
            author = clinical_author = _attribution({
                "actor_id": signature.authorized_by, "name": version.reporting_pathologist_name,
                "title": version.pathologist_title, "authorized_at": signature.authorized_at.isoformat(),
            })
        if author.actor_id != signature.authorized_by or author.authorized_at != signature.authorized_at:
            raise ValueError
        original_author = clinical_author if revision is Revision.ORIGINAL else _attribution(review["original_authorization"])
        if original_author.authorized_at > clinical_author.authorized_at:
            raise ValueError
    except MappingError:
        raise
    except (AttributeError, KeyError, TypeError, ValueError, ValidationError):
        raise MappingError("invalid_historical_snapshot") from None

    specimens = []
    ids, positions = set(), set()
    for row in findings:
        identity = source_uuid(row.specimen_id)
        if ((row.report_version_id, row.case_id) != (version.id, case.id) or identity in ids
            or type(row.position) is not int or row.position < 0 or row.position in positions
            or not row.specimen_identifier.strip()):
            raise MappingError("invalid_historical_specimen_relationship")
        ids.add(identity)
        positions.add(row.position)
        specimens.append(HistoricalSpecimen(
            identity, row.specimen_identifier, row.position, row.specimen_name, row.specimen_type,
            row.anatomical_source, row.collection_date, row.fixative_preservation,
            tuple((kind, getattr(row, kind.value)) for kind in Finding),
        ))
    if not specimens:
        raise MappingError("historical_specimens_unavailable")
    return DocumentContext(report.id, version.id, version.version_number, HistoricalPatient(
                               patient.id, tuple(HistoricalIdentifier(item.system, item.value) for item in patient.identifiers),
                               patient.given_names, patient.family_name, patient.birth_date, patient.administrative_gender,
                           ), HistoricalCase(case.id, case.accession_number, case.requesting_service,
                                             case.requesting_physician, case.date_received), referring, lab_id, referral_id,
                           referrer_id, affiliation, request_json, MappingProxyType(letterhead),
                           tuple(sorted(specimens, key=lambda row: row.position)), statuses, issuance, clinical_author,
                           author, original_author, version.diagnosis, version.clinical_information, version.comments,
                           version.report_date, version.completed_at, version.amendment_reason, addenda, carried)
