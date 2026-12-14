"""Progressive workflow validation independent of the session API and database."""

from dataclasses import dataclass, field
from datetime import date, datetime
from enum import StrEnum
from typing import Literal, Mapping
from uuid import UUID

from pydantic import ValidationError

from .drafts import DraftCase, DraftPatient, DraftSpecimen, ReportDraft
from .numbering import valid_accession
from .report_lifecycle import ReportStatus


class Severity(StrEnum):
    ERROR = "error"
    WARNING = "warning"
    INFORMATION = "information"


@dataclass(frozen=True)
class Issue:
    severity: Severity
    code: str
    path: tuple[str | int, ...]
    message: str


@dataclass(frozen=True)
class ValidationResult:
    issues: tuple[Issue, ...] = ()

    @property
    def valid(self) -> bool:
        return all(issue.severity != Severity.ERROR for issue in self.issues)


class InformationState(StrEnum):
    UNRECORDED = "unrecorded"
    UNKNOWN = "unknown"
    NOT_APPLICABLE = "not_applicable"
    NOT_PERFORMED = "not_performed"
    PENDING = "pending"
    RECORDED = "recorded"


def _present(value: str | None) -> bool:
    return bool(value and any(not (char.isspace() or char == "\ufeff") for char in value))


@dataclass(frozen=True)
class ClinicalInformation:
    state: InformationState
    text: str | None = None
    reason: str | None = None

    def __post_init__(self):
        if self.state is InformationState.RECORDED:
            if not _present(self.text) or self.reason is not None:
                raise ValueError("Recorded information requires findings text and no absence reason")
        elif self.text is not None or (
            self.state is not InformationState.UNRECORDED and not _present(self.reason)
        ):
            raise ValueError("Use an explicit reason for unavailable information and no findings text")


_DEMOGRAPHICS = {"first_name": "given_names", "last_name": "family_name", "birth_date": "birth_date"}


@dataclass(frozen=True)
class ExaminationContext:
    """Applicability and coverage explicitly confirmed by a clinician."""

    reportable_specimens: frozenset[UUID]
    diagnosis_covers: frozenset[UUID] = frozenset()
    required_findings: Mapping[UUID, frozenset[str]] = field(default_factory=dict)
    finding_information: Mapping[tuple[UUID, str], ClinicalInformation] = field(default_factory=dict)
    reviewed_diagnosis: bool = False


def _error(code, path, message):
    return Issue(Severity.ERROR, code, tuple(path), message)


def validate_working_draft(payload: object) -> ValidationResult:
    try:
        ReportDraft.model_validate(payload)
    except ValidationError as error:
        return ValidationResult(tuple(
            _error(item["type"], item["loc"], item["msg"]) for item in error.errors(include_input=False)
        ))
    return ValidationResult()


def validate_patient_registration(
    patient: DraftPatient, *, today: date, exceptions: Mapping[str, str] | None = None,
    duplicate_identifier: bool = False, potential_duplicate: bool = False, unusual_age: bool = False,
) -> ValidationResult:
    issues = []
    exceptions = exceptions or {}
    for column, attribute in _DEMOGRAPHICS.items():
        value = getattr(patient, attribute)
        recorded = _present(value) if isinstance(value, str) else value is not None
        if not recorded and not _present(exceptions.get(column)):
            issues.append(_error("demographic_required", ("patient", attribute), "Record the value or an explicit exception reason"))
        elif recorded and column in exceptions:
            issues.append(_error("exception_with_value", ("patient", attribute), "Remove the exception for a recorded value"))
    for column in exceptions.keys() - _DEMOGRAPHICS.keys():
        issues.append(_error("unknown_demographic_exception", ("exceptions", column), "Unsupported demographic field"))
    if patient.birth_date and patient.birth_date > today:
        issues.append(_error("future_birth", ("patient", "birth_date"), "Birth date is in the future"))
    if not patient.identifiers:
        issues.append(_error("identifier_required", ("patient", "identifiers"), "An actual patient identifier is required"))
    if any(not _label(item.value) for item in patient.identifiers):
        issues.append(_error("invalid_identifier", ("patient", "identifiers"), "Record a valid identifier value"))
    pairs = {(item.system, item.value) for item in patient.identifiers}
    if duplicate_identifier or len(pairs) != len(patient.identifiers):
        issues.append(_error("duplicate_identifier", ("patient", "identifiers"), "Verify identity against the existing identifier"))
    if potential_duplicate:
        issues.append(Issue(Severity.WARNING, "potential_duplicate", ("patient",), "Review possible demographic match"))
    if unusual_age:
        issues.append(Issue(Severity.WARNING, "unusual_age", ("patient", "birth_date"), "Review the recorded age"))
    return ValidationResult(tuple(issues))


def _label(value: str | None) -> bool:
    return _present(value) and "\n" not in value and "\r" not in value


def completed_specimen_name(specimen: DraftSpecimen) -> str | None:
    if _label(specimen.specimen_name):
        return specimen.specimen_name
    if _label(specimen.specimen_type) and _label(specimen.anatomical_source):
        return f"{specimen.specimen_type} · {specimen.anatomical_source}"
    return None


def validate_specimen_registration(
    specimen: DraftSpecimen, *, today: date, birth_date: date | None, received: date | None,
    allocate_identifier: bool = False, prenatal_reason: str | None = None, allow_legacy_name: bool = False,
) -> ValidationResult:
    issues = []
    if not _label(specimen.identifier) and not (allocate_identifier and not _present(specimen.identifier)):
        issues.append(_error("specimen_identifier_required", ("identifier",), "Use an allocated or valid external identifier"))
    if not (_label(specimen.specimen_name) or (allow_legacy_name and completed_specimen_name(specimen))):
        issues.append(_error("specimen_name_required", ("specimen_name",), "Record a valid specimen name"))
    if specimen.collection_date:
        if specimen.collection_date > today:
            issues.append(_error("future_collection", ("collection_date",), "Collection date is in the future"))
        if birth_date and specimen.collection_date < birth_date and not _present(prenatal_reason):
            issues.append(_error("collection_before_birth", ("collection_date",), "Collection before birth requires an explicit exception"))
        if received and received < specimen.collection_date:
            issues.append(_error("receipt_before_collection", ("collection_date",), "Correct receipt before collection"))
    confirmed = specimen.template_specimen_name
    if confirmed and confirmed.casefold().split() != specimen.specimen_name.casefold().split():
        issues.append(Issue(Severity.WARNING, "template_incompatible", ("template_specimen_name",), "Review template applicability"))
    return ValidationResult(tuple(issues))


def validate_case_registration(
    patient: DraftPatient, case: DraftCase, *, today: date,
    accession_source: Literal["allocate", "generated", "external"],
    exceptions: Mapping[str, str] | None = None, allocate_specimen_identifiers: bool = False,
    prenatal_reasons: Mapping[UUID, str] | None = None, allow_legacy_names: bool = False,
) -> ValidationResult:
    issues = list(validate_patient_registration(patient, today=today, exceptions=exceptions).issues)
    if accession_source == "generated" and not valid_accession(case.accession_number):
        issues.append(_error("invalid_accession", ("case", "accession_number"), "Invalid generated accession or checksum"))
    elif accession_source == "external" and not _label(case.accession_number):
        issues.append(_error("accession_required", ("case", "accession_number"), "A valid external accession is required"))
    elif accession_source == "allocate" and _present(case.accession_number):
        issues.append(_error("unexpected_accession", ("case", "accession_number"), "Classify the existing accession before registration"))
    elif accession_source not in ("generated", "external", "allocate"):
        issues.append(_error("accession_source", ("case", "accession_number"), "Specify the accession source"))
    if case.date_received is None:
        issues.append(_error("receipt_required", ("case", "date_received"), "Receipt date is required"))
    elif case.date_received > today:
        issues.append(_error("future_receipt", ("case", "date_received"), "Receipt date is in the future"))
    identifiers = [specimen.identifier for specimen in case.specimens if _present(specimen.identifier)]
    if len(identifiers) != len(set(identifiers)) or len(case.specimens) != len({item.id for item in case.specimens}):
        issues.append(_error("duplicate_specimen", ("case", "specimens"), "Use distinct specimen identities and identifiers"))
    for index, specimen in enumerate(case.specimens):
        result = validate_specimen_registration(
            specimen, today=today, birth_date=patient.birth_date, received=case.date_received,
            allocate_identifier=allocate_specimen_identifiers,
            prenatal_reason=(prenatal_reasons or {}).get(specimen.id), allow_legacy_name=allow_legacy_names,
        )
        issues.extend(Issue(i.severity, i.code, ("case", "specimens", index, *i.path), i.message) for i in result.issues)
    if not _present(case.requesting_physician):
        issues.append(Issue(Severity.INFORMATION, "optional_physician", ("case", "requesting_physician"), "No requesting physician recorded"))
    return ValidationResult(tuple(issues))


def validate_clinical_completion(
    draft: ReportDraft, *, today: date, accession_source: Literal["generated", "external"],
    exceptions: Mapping[str, str] | None = None, prenatal_reasons: Mapping[UUID, str] | None = None,
) -> ValidationResult:
    issues = list(validate_case_registration(
        draft.patient, draft.case, today=today, accession_source=accession_source, exceptions=exceptions,
        prenatal_reasons=prenatal_reasons, allow_legacy_names=True,
    ).issues)
    if not draft.case.specimens:
        issues.append(_error("specimen_required", ("case", "specimens"), "Completion requires at least one specimen findings record"))
    if not _label(draft.reporting_pathologist):
        issues.append(_error("pathologist_required", ("reporting_pathologist",), "Record the reporting pathologist"))
    return ValidationResult(tuple(issues))


def validate_authorization_prerequisites(
    draft: ReportDraft, *, today: date, finalized_on: date, accession_source: Literal["generated", "external"],
    examination: ExaminationContext, sealed_version: bool,
    exceptions: Mapping[str, str] | None = None, prenatal_reasons: Mapping[UUID, str] | None = None,
) -> ValidationResult:
    issues = list(validate_clinical_completion(
        draft, today=today, accession_source=accession_source, exceptions=exceptions, prenatal_reasons=prenatal_reasons,
    ).issues)
    if draft.case.date_received and finalized_on < draft.case.date_received:
        issues.append(_error("finalization_before_receipt", ("finalized_on",), "Finalization cannot precede receipt"))
    if not sealed_version:
        issues.append(_error("seal_required", ("version",), "A sealed clinical version is required"))
    if draft.diagnosis_review_required or any(item.findings_review_required for item in draft.case.specimens):
        issues.append(_error("review_required", ("review",), "Resolve pending clinical review before authorization"))
    specimens = {item.id: item for item in draft.case.specimens}
    context_ids = examination.reportable_specimens | examination.diagnosis_covers | examination.required_findings.keys()
    context_ids |= {identity for identity, _ in examination.finding_information}
    if context_ids - specimens.keys():
        issues.append(_error("invalid_examination_context", ("examination",), "Examination context must refer to this report's specimens"))
    if (not examination.reviewed_diagnosis or not examination.reportable_specimens
            or not examination.reportable_specimens <= examination.diagnosis_covers
            or not _present(draft.sections.diagnosis)):
        issues.append(_error("diagnosis_coverage", ("sections", "diagnosis"), "Confirm report-wide diagnosis coverage for the reportable specimens"))
    for (identity, section), information in examination.finding_information.items():
        specimen = specimens.get(identity)
        if specimen is None:
            continue
        path = ("specimens", str(identity), "sections", section)
        if section not in type(specimen.sections).model_fields:
            issues.append(_error("invalid_finding_section", path, "Unknown specimen finding section"))
            continue
        narrative = getattr(specimen.sections, section)
        expected = information.text if information.state is InformationState.RECORDED else None
        if (_present(narrative) or expected is not None) and narrative != expected:
            issues.append(Issue(Severity.WARNING, "finding_state_conflict", path, "Review the finding text and explicitly recorded information state"))
    for identity, sections in examination.required_findings.items():
        specimen = specimens.get(identity)
        if specimen is None:
            continue
        for section in sorted(sections):
            path = ("specimens", str(identity), "sections", section)
            if section not in type(specimen.sections).model_fields:
                issues.append(_error("invalid_finding_section", path, "Unknown specimen finding section"))
            else:
                information = examination.finding_information.get((identity, section))
                if not _present(getattr(specimen.sections, section)) or (
                    information and information.state is not InformationState.RECORDED
                ):
                    issues.append(_error("applicable_finding_required", path, "Record the applicable examination result"))
    return ValidationResult(tuple(issues))


def validate_finalization(
    draft: ReportDraft, *, today: date, finalized_on: date, accession_source: Literal["generated", "external"],
    examination: ExaminationContext, sealed_version: bool, authorization_confirmed: bool,
    exceptions: Mapping[str, str] | None = None, prenatal_reasons: Mapping[UUID, str] | None = None,
) -> ValidationResult:
    result = validate_authorization_prerequisites(
        draft, today=today, finalized_on=finalized_on, accession_source=accession_source,
        examination=examination, sealed_version=sealed_version, exceptions=exceptions, prenatal_reasons=prenatal_reasons,
    )
    if authorization_confirmed:
        return result
    return ValidationResult((*result.issues, _error(
        "authorization_required", ("authorization",), "Verified authorization is required for issuance",
    )))


def validate_amendment_prerequisites(
    *, status: ReportStatus, issued_at: datetime | None, proposed_at: datetime,
    reason: str | None, actor_id: UUID | None, matching_report: bool,
) -> ValidationResult:
    issues = []
    if status not in (ReportStatus.FINALIZED, ReportStatus.AMENDED, ReportStatus.APPENDED,
                      ReportStatus.AMENDMENT_IN_PROGRESS, ReportStatus.ADDENDUM_IN_PROGRESS):
        issues.append(_error("amendment_status", ("status",), "An issued report is required for amendment"))
    if not matching_report or issued_at is None:
        issues.append(_error("amendment_base", ("base_version",), "Use an issued version belonging to this report"))
    elif issued_at.utcoffset() is None or proposed_at.utcoffset() is None or proposed_at < issued_at:
        issues.append(_error("amendment_chronology", ("proposed_at",), "Use aware timestamps and an amendment time no earlier than original issuance"))
    if not _present(reason) or actor_id is None:
        issues.append(_error("amendment_attribution", ("amendment",), "Record the amendment reason and responsible actor"))
    return ValidationResult(tuple(issues))
