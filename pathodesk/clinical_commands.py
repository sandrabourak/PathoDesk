"""Strict request contracts for the persistent clinical API."""

from uuid import UUID
from typing import Literal

from pydantic import AwareDatetime, Field, StrictStr, field_validator

from .drafts import CalendarDate, DraftPatientIdentifier, ReportDraft
from .models import AdministrativeSex, PatientName, RecordModel
from .referrals import NewReferral
from .report_lifecycle import ReportStatus


class PatientDemographics(RecordModel):
    first_name: PatientName | None = None
    middle_names: PatientName | None = None
    last_name: PatientName | None = None
    birth_date: CalendarDate | None = None
    administrative_gender: AdministrativeSex | None = None
    street_address: StrictStr | None = None
    address_line_2: StrictStr | None = None
    postal_code: StrictStr | None = None
    city: StrictStr | None = None
    region: StrictStr | None = None
    country: StrictStr | None = None
    telephone: StrictStr | None = None
    email: StrictStr | None = None
    comments: StrictStr | None = None
    demographic_exceptions: dict[str, StrictStr] = Field(default_factory=dict)

    @field_validator("first_name", "last_name")
    @classmethod
    def reject_blank_names(cls, value):
        if value is not None and not value.strip():
            raise ValueError("Provide a name or an explicit null with an exception reason")
        return value


class RegisterPersistentPatient(PatientDemographics):
    external_identifiers: tuple[DraftPatientIdentifier, ...] = ()
    confirmed_matches: tuple[UUID, ...] = ()


class CorrectPatient(PatientDemographics):
    revision: int = Field(strict=True, ge=1)
    add_identifiers: tuple[DraftPatientIdentifier, ...] = ()
    confirmed_matches: tuple[UUID, ...] = ()


class CaseMetadata(RecordModel):
    date_received: CalendarDate
    requesting_physician: StrictStr | None = None
    requesting_service: StrictStr | None = None
    organization_id: UUID | None = None
    requesting_physician_id: UUID | None = None
    new_referring_organization: NewReferral | None = None
    new_requesting_physician: NewReferral | None = None


class RegisterCase(CaseMetadata):
    examination_request_id: UUID | None = None
    external_accession: StrictStr | None = None
    clinical_information: StrictStr | None = Field(default=None, max_length=12000)


class EditingContext(RecordModel):
    lease_id: UUID | None = None
    draft_revision: int | None = Field(default=None, strict=True, ge=1)


class CorrectCase(CaseMetadata, EditingContext):
    expected_modified_at: AwareDatetime
    referring_organization_name: StrictStr | None = Field(default=None, max_length=240)

    @field_validator("referring_organization_name")
    @classmethod
    def recorded_organization_name(cls, value):
        if value is not None and not value.strip():
            raise ValueError("Provide the recorded organization name")
        return value.strip() if value is not None else None


class SpecimenMetadata(RecordModel):
    specimen_name: StrictStr
    collection_date: CalendarDate | None = None
    fixative_preservation: StrictStr | None = None
    specimen_type: StrictStr | None = None
    anatomical_source: StrictStr | None = None
    template_specimen_name: StrictStr | None = None
    prenatal_reason: StrictStr | None = None


class RegisterSpecimen(SpecimenMetadata):
    external_identifier: StrictStr | None = None


class DirectRegisterSpecimen(RegisterSpecimen, EditingContext):
    pass


class DraftAccess(RecordModel):
    lease_id: UUID
    revision: int = Field(strict=True, ge=1)


class ChangeReportStatus(DraftAccess):
    status: ReportStatus


class FinalizeReport(DraftAccess):
    confirmed: Literal[True]
    prior_addenda_reviewed: bool = False


class StartRevision(RecordModel):
    base_version_id: UUID
    kind: Literal["amendment", "addendum"]
    category: Literal["diagnostic", "prognostic_predictive", "identification", "documentation", "other"] | None = None
    reason: StrictStr = Field(min_length=1, max_length=4000)
    impact: Literal["none", "potential", "urgent"]
    concern_id: UUID | None = None


class RevisionNotification(RecordModel):
    revision_id: UUID
    recipient: StrictStr = Field(min_length=1, max_length=400)
    organization: StrictStr = Field(min_length=1, max_length=400)
    method: StrictStr = Field(min_length=1, max_length=200)
    communicated_at: AwareDatetime
    information: StrictStr = Field(min_length=1, max_length=4000)
    outcome: Literal["successful", "failed_contact", "acknowledgment_pending", "acknowledged"]
    notification_kind: Literal["error_warning", "issued_revision"]


class ResolveUrgentConcern(RecordModel):
    revision_id: UUID
    reason: StrictStr = Field(min_length=1, max_length=4000)


class ApplyRevisionMetadata(DraftAccess):
    review_token: StrictStr


class SavePersistentDraft(DraftAccess):
    draft: ReportDraft
    save_id: UUID | None = None
    confirm_provisional_identity_changes: tuple[UUID, ...] = ()


class PromoteSpecimen(DraftAccess, RegisterSpecimen):
    provisional_id: UUID


class CorrectSpecimen(DraftAccess, SpecimenMetadata):
    confirm_identity_change: bool = False


class SpecimenOrder(DraftAccess):
    specimen_ids: tuple[UUID, ...]


class CaseAssignment(RecordModel):
    expected_pathologist_id: UUID | None
    pathologist_id: UUID | None
    reason: StrictStr = Field(default="", max_length=500)


class ForcedLeaseRelease(RecordModel):
    lease_id: UUID
    reason: StrictStr = Field(min_length=1, max_length=500)
