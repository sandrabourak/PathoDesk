"""Canonical synthetic patient records and the prototype session repository."""

from datetime import date, datetime, timezone
from threading import RLock
from uuid import UUID, uuid4

from pydantic import AwareDatetime, Field, StrictStr, field_validator

from .drafts import CalendarDate, DraftCase, DraftPatient, DraftPatientIdentifier, DraftSpecimen, ReportDraft
from .models import AdministrativeSex, Label, PatientIdentifier, PatientName, RecordModel
from .numbering import LAB_SYSTEM
from .patient_matching import MatchReason, demographic_match, matching_name


class PatientDetails(RecordModel):
    first_name: PatientName
    middle_names: PatientName | None = None
    last_name: PatientName
    birth_date: CalendarDate
    administrative_gender: AdministrativeSex | None = None
    external_identifiers: tuple[PatientIdentifier, ...] = ()
    street_address: Label | None = None
    address_line_2: Label | None = None
    postal_code: Label | None = None
    city: Label | None = None
    region: Label | None = None
    country: Label | None = None
    telephone: Label | None = None
    email: Label | None = None
    comments: StrictStr | None = None

    @field_validator("first_name", "last_name")
    @classmethod
    def required_name(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("enter a name")
        return value

    @field_validator("birth_date")
    @classmethod
    def past_or_today(cls, value: date) -> date:
        if value > date.today():
            raise ValueError("date of birth cannot be in the future")
        return value

    @field_validator("external_identifiers")
    @classmethod
    def external_only(cls, values: tuple[PatientIdentifier, ...]) -> tuple[PatientIdentifier, ...]:
        pairs = {(item.system, item.value) for item in values}
        if len(pairs) != len(values) or any(item.system == LAB_SYSTEM for item in values):
            raise ValueError("enter distinct external identifiers outside the laboratory namespace")
        return values


class RegisteredPatient(PatientDetails):
    id: UUID
    laboratory_identifier: str
    created_at: AwareDatetime
    modified_at: AwareDatetime
    revision: int

    def snapshot(self) -> DraftPatient:
        return DraftPatient(
            id=self.id,
            identifiers=(DraftPatientIdentifier(system=LAB_SYSTEM, value=self.laboratory_identifier),
                         *(DraftPatientIdentifier(**item.model_dump()) for item in self.external_identifiers)),
            given_names=" ".join(part for part in (self.first_name, self.middle_names) if part and part.strip()),
            family_name=self.last_name, birth_date=self.birth_date,
            administrative_gender=self.administrative_gender,
        )


class RegisterPatient(PatientDetails):
    request_id: UUID
    confirmed_matches: tuple[UUID, ...] = ()


class UpdatePatient(PatientDetails):
    revision: int = Field(strict=True, ge=1)
    confirmed_matches: tuple[UUID, ...] = ()


class CreateReport(RecordModel):
    request_id: UUID
    patient_id: UUID
    accession_number: Label
    specimen_identifier: Label


class StoredReport(RecordModel):
    draft: ReportDraft
    revision: int
    created_at: AwareDatetime
    modified_at: AwareDatetime


class SaveReport(RecordModel):
    draft: ReportDraft
    revision: int = Field(strict=True, ge=1)


class ReportSummary(RecordModel):
    id: UUID
    accession_number: str
    report_date: date | None
    created_at: AwareDatetime
    specimen_names: tuple[str, ...]
    reporting_pathologist: str


class PatientSummary(RecordModel):
    id: UUID
    display_name: str
    laboratory_identifier: str
    birth_date: date
    administrative_gender: AdministrativeSex | None
    report_count: int
    external_identifiers: tuple[PatientIdentifier, ...] = ()


class DuplicatePatientSummary(PatientSummary):
    match_reason: MatchReason


class SessionConflict(ValueError):
    pass


class SessionMissing(KeyError):
    pass


class SessionIdentifierConflict(SessionConflict):
    def __init__(self, patient_id: UUID):
        self.patient_id = patient_id


class PatientMatches(SessionConflict):
    def __init__(self, matches: list[DuplicatePatientSummary]):
        self.matches = matches


def identity(details: PatientDetails) -> tuple[str, str, date]:
    return matching_name(details.first_name), matching_name(details.last_name), details.birth_date


class PatientSession:
    """One local process. Protect check-and-write operations with a short lock."""

    def __init__(self):
        self._lock = RLock()
        self._patients: dict[UUID, RegisteredPatient] = {}
        self._reports: dict[UUID, StoredReport] = {}
        self._specimen_owners: dict[UUID, UUID] = {}
        self._registrations: dict[UUID, tuple[RegisterPatient, UUID]] = {}
        self._creations: dict[UUID, tuple[CreateReport, UUID]] = {}
        # A visible process token keeps temporary numbers distinct across sessions
        # and distinguishable from the six- and twelve-digit durable forms.
        self._number_prefix = uuid4().hex[:12].upper()
        self._next_number = 1

    def _laboratory_identifier(self) -> str:
        identifier = f"LAB-{self._number_prefix}-{self._next_number:06d}"
        self._next_number += 1
        return identifier

    def patient(self, patient_id: UUID) -> RegisteredPatient:
        with self._lock:
            if patient_id not in self._patients:
                raise SessionMissing("Patient was not found in this session.")
            return self._patients[patient_id]

    def _summary(self, patient: RegisteredPatient) -> PatientSummary:
        snapshot = patient.snapshot()
        return PatientSummary(id=patient.id, display_name=f"{snapshot.given_names} {snapshot.family_name}",
                              laboratory_identifier=patient.laboratory_identifier, birth_date=patient.birth_date,
                              administrative_gender=patient.administrative_gender,
                              report_count=sum(report.draft.patient.id == patient.id for report in self._reports.values()),
                              external_identifiers=patient.external_identifiers)

    def _check_external_identifiers(self, identifiers, patient_id=None):
        pairs = {(item.system, item.value) for item in identifiers}
        for patient in self._patients.values():
            if patient.id != patient_id and any((item.system, item.value) in pairs for item in patient.external_identifiers):
                raise SessionIdentifierConflict(patient.id)

    def search(self, query: str) -> list[PatientSummary]:
        with self._lock:
            needle = matching_name(query)
            def matches(patient: RegisteredPatient) -> bool:
                summary = self._summary(patient)
                values = (summary.display_name, f"{patient.first_name} {patient.last_name}",
                          patient.birth_date.isoformat(), *(item.value for item in patient.external_identifiers),
                          *(f"{item.system}|{item.value}" for item in patient.external_identifiers))
                return needle == matching_name(patient.laboratory_identifier) or any(
                    needle in matching_name(value) for value in values)
            return [self._summary(patient) for patient in self._patients.values() if matches(patient)]

    def _check_matches(self, details: PatientDetails, confirmed: tuple[UUID, ...], exclude: UUID | None = None):
        submitted = identity(details)
        matches = [
            DuplicatePatientSummary(**self._summary(patient).model_dump(), match_reason=reason)
            for patient in self._patients.values()
            if patient.id != exclude and (reason := demographic_match(submitted, identity(patient)))
        ]
        if matches and not {item.id for item in matches}.issubset(confirmed):
            raise PatientMatches(matches)

    def register(self, request: RegisterPatient) -> RegisteredPatient:
        with self._lock:
            if replay := self._registrations.get(request.request_id):
                if replay[0] != request:
                    raise SessionConflict("Registration request was already used.")
                return self.patient(replay[1])
            self._check_matches(request, request.confirmed_matches)
            self._check_external_identifiers(request.external_identifiers)
            now = datetime.now(timezone.utc)
            patient = RegisteredPatient(**request.model_dump(exclude={"request_id", "confirmed_matches"}),
                                        id=uuid4(), laboratory_identifier=self._laboratory_identifier(),
                                        created_at=now, modified_at=now, revision=1)
            self._patients[patient.id] = patient
            self._registrations[request.request_id] = (request, patient.id)
            return patient

    def update_patient(self, patient_id: UUID, request: UpdatePatient) -> RegisteredPatient:
        with self._lock:
            patient = self.patient(patient_id)
            if patient.revision != request.revision:
                raise SessionConflict("Patient details changed. Reopen the patient before saving.")
            if identity(patient) != identity(request):
                self._check_matches(request, request.confirmed_matches, patient_id)
            changes = request.model_dump(include=set(PatientDetails.model_fields), exclude_unset=True)
            if "external_identifiers" in changes:
                # The session update endpoint receives the full list. Existing
                # associations remain permanent, just as in persistent mode.
                additions = tuple(item for item in request.external_identifiers if item not in patient.external_identifiers)
                self._check_external_identifiers(additions, patient_id)
                changes["external_identifiers"] = tuple(
                    item.model_dump() for item in (*patient.external_identifiers, *additions)
                )
            previous = patient.model_dump()
            if all(previous[key] == value for key, value in changes.items()):
                return patient
            updated = RegisteredPatient.model_validate(
                {**previous, **changes, "modified_at": datetime.now(timezone.utc), "revision": patient.revision + 1}
            )
            self._patients[patient_id] = updated
            return updated

    def _check_case(self, draft: ReportDraft):
        own_ids = {draft.id, draft.case.id, *(item.id for item in draft.case.specimens)}
        if own_ids.intersection(self._patients):
            raise SessionConflict("Report, case and specimen identities must be independent of patient identities.")
        if any(self._specimen_owners.get(item, draft.id) != draft.id for item in own_ids):
            raise SessionConflict("A specimen identity already belongs to another report.")
        for report in self._reports.values():
            other = report.draft
            if other.id == draft.id:
                continue
            if own_ids.intersection({other.id, other.case.id, *(item.id for item in other.case.specimens)}):
                raise SessionConflict("A case or specimen identity already belongs to another report.")
            if other.patient.id == draft.patient.id and other.case.accession_number.strip() == draft.case.accession_number.strip():
                raise SessionConflict("This accession already belongs to another case for this patient.")

    def _insert_report(self, draft: ReportDraft) -> StoredReport:
        self._check_case(draft)
        now = datetime.now(timezone.utc)
        record = StoredReport(draft=draft, revision=1, created_at=now, modified_at=now)
        self._reports[draft.id] = record
        self._remember_specimen_owners(draft)
        return record

    def _remember_specimen_owners(self, draft: ReportDraft):
        for specimen in draft.case.specimens:
            self._specimen_owners[specimen.id] = draft.id

    def create_report(self, request: CreateReport) -> StoredReport:
        with self._lock:
            if replay := self._creations.get(request.request_id):
                if replay[0] != request:
                    raise SessionConflict("Report creation request was already used.")
                return self.report(replay[1])
            patient = self.patient(request.patient_id)
            draft = ReportDraft(id=uuid4(), patient=patient.snapshot(),
                                case=DraftCase(id=uuid4(), accession_number=request.accession_number,
                                               specimens=(DraftSpecimen(id=uuid4(), identifier=request.specimen_identifier),)))
            record = self._insert_report(draft)
            self._creations[request.request_id] = (request, draft.id)
            return record

    def report(self, report_id: UUID) -> StoredReport:
        with self._lock:
            if report_id not in self._reports:
                raise SessionMissing("Report was not found in this session.")
            record = self._reports[report_id]
            return record.model_copy(update={"draft": record.draft.model_copy(
                update={"patient": self.patient(record.draft.patient.id).snapshot()}
            )}, deep=True)

    def reports(self, patient_id: UUID) -> list[ReportSummary]:
        with self._lock:
            self.patient(patient_id)
            return [ReportSummary(id=draft.id, accession_number=draft.case.accession_number,
                                  report_date=draft.report_date, created_at=record.created_at,
                                  specimen_names=tuple(item.specimen_name or item.identifier for item in draft.case.specimens),
                                  reporting_pathologist=draft.reporting_pathologist)
                    for record in self._reports.values() if (draft := record.draft).patient.id == patient_id]

    def save_report(self, report_id: UUID, request: SaveReport) -> StoredReport:
        with self._lock:
            record = self.report(report_id)
            draft = request.draft
            if (draft.id, draft.patient.id, draft.case.id) != (report_id, record.draft.patient.id, record.draft.case.id):
                raise SessionConflict("A report cannot be reassigned to another patient or case.")
            if record.revision != request.revision:
                raise SessionConflict("The report changed. Reopen it before saving.")
            self._check_case(draft)
            draft = draft.model_copy(update={"patient": record.draft.patient, "is_example": record.draft.is_example}, deep=True)
            self._reports[report_id] = record.model_copy(
                update={"draft": draft, "revision": record.revision + 1,
                        "modified_at": datetime.now(timezone.utc)}
            )
            self._remember_specimen_owners(draft)
            return self.report(report_id)

    def example(self, draft: ReportDraft) -> StoredReport:
        with self._lock:
            source = draft.patient
            now = datetime.now(timezone.utc)
            patient = RegisteredPatient(
                id=source.id, laboratory_identifier=self._laboratory_identifier(),
                first_name=source.given_names, last_name=source.family_name, birth_date=source.birth_date,
                external_identifiers=tuple(PatientIdentifier(**item.model_dump()) for item in source.identifiers),
                administrative_gender=source.administrative_gender,
                created_at=now, modified_at=now, revision=1,
            )
            self._patients[patient.id] = patient
            return self._insert_report(draft.model_copy(update={"patient": patient.snapshot()}))
