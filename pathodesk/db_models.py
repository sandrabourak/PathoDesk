"""PostgreSQL persistence mappings. Clinical and API models live separately."""

from datetime import date, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    Boolean, CheckConstraint, Date, DateTime, ForeignKey, ForeignKeyConstraint,
    Index, Integer, LargeBinary, MetaData, String, Text, UniqueConstraint, func, text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID as PG_UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from .permissions import OPERATING_LAB
from .report_lifecycle import ReportStatus


_DEMOGRAPHIC_FIELDS = ("first_name", "last_name", "birth_date")
_DEMOGRAPHIC_CHECK = " AND ".join(
    f"""(({field} IS NOT NULL AND NOT (demographic_exceptions ? '{field}'))
    OR ({field} IS NULL AND COALESCE(jsonb_typeof(demographic_exceptions->'{field}') = 'string'
        AND demographic_exceptions->>'{field}' ~ '[^[:space:]]', false)))"""
    for field in _DEMOGRAPHIC_FIELDS
)


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention={
        "ix": "ix_%(table_name)s_%(column_0_N_name)s",
        "uq": "uq_%(table_name)s_%(column_0_N_name)s",
        "ck": "ck_%(table_name)s_%(constraint_name)s",
        "fk": "fk_%(table_name)s_%(column_0_N_name)s_%(referred_table_name)s",
        "pk": "pk_%(table_name)s",
    })
    type_annotation_map = {UUID: PG_UUID(as_uuid=True)}


class Patient(Base):
    __tablename__ = "patients"
    __table_args__ = (
        CheckConstraint("administrative_gender IN ('female', 'male', 'other', 'unknown')", name="administrative_gender"),
        CheckConstraint(
            "(first_name IS NULL OR first_name ~ '[^[:space:]]') AND "
            "(last_name IS NULL OR last_name ~ '[^[:space:]]')",
            name="patient_name",
        ),
        CheckConstraint(
            "jsonb_typeof(demographic_exceptions) = 'object' AND "
            "(demographic_exceptions - ARRAY['first_name', 'last_name', 'birth_date']) = '{}'::jsonb AND "
            + _DEMOGRAPHIC_CHECK,
            name="demographic_exceptions",
        ),
        CheckConstraint("revision >= 1", name="revision_positive"),
    )

    laboratory_id: Mapped[UUID] = mapped_column(ForeignKey("laboratories.id", ondelete="RESTRICT"),
                                                server_default=text(f"'{OPERATING_LAB}'::uuid"), index=True)
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    first_name: Mapped[str | None] = mapped_column(String)
    middle_names: Mapped[str | None] = mapped_column(String)
    last_name: Mapped[str | None] = mapped_column(String)
    birth_date: Mapped[date | None] = mapped_column(Date)
    demographic_exceptions: Mapped[dict[str, str]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    administrative_gender: Mapped[str | None] = mapped_column(String)
    street_address: Mapped[str | None] = mapped_column(String)
    address_line_2: Mapped[str | None] = mapped_column(String)
    postal_code: Mapped[str | None] = mapped_column(String)
    city: Mapped[str | None] = mapped_column(String)
    region: Mapped[str | None] = mapped_column(String)
    country: Mapped[str | None] = mapped_column(String)
    telephone: Mapped[str | None] = mapped_column(String)
    email: Mapped[str | None] = mapped_column(String)
    comments: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    created_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    modified_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    modified_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    revision: Mapped[int] = mapped_column(Integer)


class PatientIdentifier(Base):
    __tablename__ = "patient_identifiers"
    __table_args__ = (
        UniqueConstraint("system", "value"),
        CheckConstraint("system ~ '^[A-Za-z][A-Za-z0-9+.-]*:[^[:space:]]+$' AND btrim(value) <> ''", name="identifier_valid"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    patient_id: Mapped[UUID] = mapped_column(ForeignKey("patients.id", ondelete="RESTRICT"), index=True)
    system: Mapped[str] = mapped_column(String)
    value: Mapped[str] = mapped_column(String)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    created_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))


class Organization(Base):
    __tablename__ = "organizations"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(String)
    street_address: Mapped[str | None] = mapped_column(String)
    address_line_2: Mapped[str | None] = mapped_column(String)
    postal_code: Mapped[str | None] = mapped_column(String)
    city: Mapped[str | None] = mapped_column(String)
    region: Mapped[str | None] = mapped_column(String)
    country: Mapped[str | None] = mapped_column(String)
    telephone: Mapped[str | None] = mapped_column(String)
    email: Mapped[str | None] = mapped_column(String)
    is_active: Mapped[bool] = mapped_column(Boolean)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    modified_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    referral_eligible: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    created_by: Mapped[UUID | None] = mapped_column(ForeignKey(
        "users.id", ondelete="RESTRICT", use_alter=True, deferrable=True, initially="DEFERRED"))
    modified_by: Mapped[UUID | None] = mapped_column(ForeignKey(
        "users.id", ondelete="RESTRICT", use_alter=True, deferrable=True, initially="DEFERRED"))


class ReferringPhysician(Base):
    __tablename__ = "referring_physicians"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(String(240))
    given_name: Mapped[str | None] = mapped_column(String(240))
    family_name: Mapped[str | None] = mapped_column(String(240))
    professional_title: Mapped[str | None] = mapped_column(String(120))
    organization_id: Mapped[UUID | None] = mapped_column(ForeignKey("organizations.id", ondelete="RESTRICT"), index=True)
    telephone: Mapped[str | None] = mapped_column(String(80))
    email: Mapped[str | None] = mapped_column(String(254))
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    modified_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    modified_by: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))


class AccessionCounter(Base):
    __tablename__ = "accession_counters"
    __table_args__ = (
        CheckConstraint("registration_year BETWEEN 1 AND 9999", name="registration_year_range"),
        CheckConstraint("last_sequence BETWEEN 0 AND 999999", name="sequence_range"),
    )

    registration_year: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    last_sequence: Mapped[int] = mapped_column(Integer)


class Case(Base):
    __tablename__ = "cases"
    __table_args__ = (
        UniqueConstraint("examination_request_id"),
        ForeignKeyConstraint(("examination_request_id", "patient_id"),
                             ("examination_requests.id", "examination_requests.patient_id"), ondelete="RESTRICT"),
        CheckConstraint("btrim(accession_number) <> ''", name="accession_present"),
        CheckConstraint("last_specimen_sequence >= 0", name="specimen_sequence_nonnegative"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    patient_id: Mapped[UUID] = mapped_column(ForeignKey("patients.id", ondelete="RESTRICT"), index=True)
    examination_request_id: Mapped[UUID | None] = mapped_column()
    organization_id: Mapped[UUID | None] = mapped_column(ForeignKey("organizations.id", ondelete="RESTRICT"))
    accession_number: Mapped[str] = mapped_column(String, unique=True)
    last_specimen_sequence: Mapped[int] = mapped_column(Integer, server_default="0")
    requesting_physician: Mapped[str | None] = mapped_column(String)
    requesting_physician_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("referring_physicians.id", ondelete="RESTRICT"), index=True,
    )
    referring_organization_name: Mapped[str | None] = mapped_column(String)
    requesting_service: Mapped[str | None] = mapped_column(String)
    date_received: Mapped[date | None] = mapped_column(Date)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    created_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    modified_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    modified_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))


class Specimen(Base):
    __tablename__ = "specimens"
    __table_args__ = (
        UniqueConstraint("case_id", "identifier"),
        UniqueConstraint("case_id", "id"),
        CheckConstraint("position >= 0 AND btrim(identifier) <> ''", name="specimen_position_identifier"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    case_id: Mapped[UUID] = mapped_column(ForeignKey("cases.id", ondelete="RESTRICT"))
    identifier: Mapped[str] = mapped_column(String)
    position: Mapped[int] = mapped_column(Integer)
    specimen_name: Mapped[str | None] = mapped_column(String)
    template_specimen_name: Mapped[str | None] = mapped_column(String)
    specimen_type: Mapped[str | None] = mapped_column(String)
    anatomical_source: Mapped[str | None] = mapped_column(String)
    collection_date: Mapped[date | None] = mapped_column(Date)
    fixative_preservation: Mapped[str | None] = mapped_column(String)
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    removed_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    created_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    modified_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    modified_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))


class Report(Base):
    __tablename__ = "reports"
    __table_args__ = (
        UniqueConstraint("case_id", "id"),
        CheckConstraint(
            "status IN (" + ", ".join(f"'{status.value}'" for status in ReportStatus) + ")",
            name="status_vocabulary",
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    case_id: Mapped[UUID] = mapped_column(ForeignKey("cases.id", ondelete="RESTRICT"), unique=True)
    assigned_pathologist_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    status: Mapped[str] = mapped_column(String)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    created_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    modified_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    modified_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))


class ReportDraft(Base):
    __tablename__ = "report_drafts"
    __table_args__ = (
        ForeignKeyConstraint(("report_id", "base_version_id"), ("report_versions.report_id", "report_versions.id"), ondelete="RESTRICT"),
        CheckConstraint("revision >= 1 AND format_version >= 1", name="draft_counters_positive"),
        CheckConstraint("jsonb_typeof(payload) = 'object'", name="draft_payload_object"),
    )

    report_id: Mapped[UUID] = mapped_column(ForeignKey("reports.id", ondelete="RESTRICT"), primary_key=True)
    base_version_id: Mapped[UUID | None] = mapped_column()
    payload: Mapped[Any] = mapped_column(JSONB(none_as_null=True), nullable=False)
    format_version: Mapped[int] = mapped_column(Integer)
    revision: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    created_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    modified_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    modified_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))


class ReportVersion(Base):
    __tablename__ = "report_versions"
    __table_args__ = (
        UniqueConstraint("report_id", "version_number"),
        UniqueConstraint("report_id", "id"),
        UniqueConstraint("case_id", "id"),
        ForeignKeyConstraint(("case_id", "report_id"), ("reports.case_id", "reports.id"), ondelete="RESTRICT"),
        ForeignKeyConstraint(("report_id", "previous_version_id"), ("report_versions.report_id", "report_versions.id"), ondelete="RESTRICT"),
        ForeignKeyConstraint(("report_id", "restored_from_version_id"), ("report_versions.report_id", "report_versions.id"), ondelete="RESTRICT"),
        CheckConstraint("version_number >= 1", name="version_positive"),
        CheckConstraint("previous_version_id <> id AND restored_from_version_id <> id", name="version_reference_not_self"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    report_id: Mapped[UUID] = mapped_column()
    version_number: Mapped[int] = mapped_column(Integer)
    previous_version_id: Mapped[UUID | None] = mapped_column()
    restored_from_version_id: Mapped[UUID | None] = mapped_column()
    diagnosis: Mapped[str | None] = mapped_column(Text)
    clinical_information: Mapped[str | None] = mapped_column(Text)
    comments: Mapped[str | None] = mapped_column(Text)
    report_date: Mapped[date | None] = mapped_column(Date)
    reporting_pathologist_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    reporting_pathologist_name: Mapped[str] = mapped_column(String)
    pathologist_title: Mapped[str | None] = mapped_column(String)
    patient_snapshot: Mapped[Any] = mapped_column(JSONB(none_as_null=True), nullable=False)
    case_snapshot: Mapped[Any] = mapped_column(JSONB(none_as_null=True), nullable=False)
    letterhead_snapshot: Mapped[Any] = mapped_column(JSONB(none_as_null=True), nullable=False)
    template_contributions_snapshot: Mapped[Any] = mapped_column(JSONB(none_as_null=True), nullable=False)
    review_state_snapshot: Mapped[Any] = mapped_column(JSONB(none_as_null=True), nullable=False)
    amendment_reason: Mapped[str | None] = mapped_column(Text)
    completed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    completed_by: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    sealed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Carries case identity into the composite ownership foreign keys.
    case_id: Mapped[UUID] = mapped_column()


class ReportVersionAuthorization(Base):
    __tablename__ = "report_version_authorizations"
    __table_args__ = (
        CheckConstraint("(issued_at IS NULL) = (issued_by IS NULL)", name="issuance_pair"),
        CheckConstraint("issued_at >= authorized_at", name="issuance_after_authorization"),
    )

    report_version_id: Mapped[UUID] = mapped_column(
        ForeignKey("report_versions.id", ondelete="RESTRICT"), primary_key=True,
    )
    authorized_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    authorized_by: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    issued_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    issued_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))


class SpecimenFindings(Base):
    __tablename__ = "specimen_findings"
    __table_args__ = (
        UniqueConstraint("report_version_id", "specimen_id"),
        ForeignKeyConstraint(("case_id", "report_version_id"), ("report_versions.case_id", "report_versions.id"), ondelete="RESTRICT"),
        ForeignKeyConstraint(("case_id", "specimen_id"), ("specimens.case_id", "specimens.id"), ondelete="RESTRICT"),
        CheckConstraint("position >= 0 AND btrim(specimen_name) <> ''", name="findings_position_name"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    report_version_id: Mapped[UUID] = mapped_column()
    specimen_id: Mapped[UUID] = mapped_column(index=True)
    specimen_identifier: Mapped[str] = mapped_column(String)
    specimen_name: Mapped[str] = mapped_column(String)
    position: Mapped[int] = mapped_column(Integer)
    collection_date: Mapped[date | None] = mapped_column(Date)
    fixative_preservation: Mapped[str | None] = mapped_column(String)
    specimen_type: Mapped[str | None] = mapped_column(String)
    anatomical_source: Mapped[str | None] = mapped_column(String)
    template_specimen_name: Mapped[str | None] = mapped_column(String)
    gross_description: Mapped[str | None] = mapped_column(Text)
    microscopic_description: Mapped[str | None] = mapped_column(Text)
    immunohistochemistry: Mapped[str | None] = mapped_column(Text)
    special_stains: Mapped[str | None] = mapped_column(Text)
    molecular_studies: Mapped[str | None] = mapped_column(Text)
    # Carries case identity into the composite ownership foreign keys.
    case_id: Mapped[UUID] = mapped_column()


class Template(Base):
    __tablename__ = "templates"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    template_key: Mapped[str] = mapped_column(String, unique=True)
    is_active: Mapped[bool] = mapped_column(Boolean)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    created_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    retired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    retired_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))


class TemplateVersion(Base):
    __tablename__ = "template_versions"
    __table_args__ = (
        UniqueConstraint("template_id", "version"),
        CheckConstraint("section IN ('clinical_information', 'gross_description', 'microscopic_description', "
                        "'diagnosis', 'comments', 'immunohistochemistry')", name="template_section"),
        CheckConstraint("jsonb_typeof(definition) = 'object'", name="template_definition_object"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    template_id: Mapped[UUID] = mapped_column(ForeignKey("templates.id", ondelete="RESTRICT"))
    version: Mapped[str] = mapped_column(String)
    label: Mapped[str] = mapped_column(String)
    section: Mapped[str] = mapped_column(String)
    definition: Mapped[Any] = mapped_column(JSONB(none_as_null=True), nullable=False)
    content_hash: Mapped[str] = mapped_column(String)
    source: Mapped[str] = mapped_column(Text)
    clinical_review_status: Mapped[str] = mapped_column(String)
    licensing: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    created_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))


class DraftChange(Base):
    __tablename__ = "draft_changes"
    __table_args__ = (
        CheckConstraint("revision_after >= 1 AND format_version >= 1 AND "
                        "(revision_before IS NULL OR (revision_before >= 1 AND revision_after > revision_before))",
                        name="change_revisions"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    report_id: Mapped[UUID] = mapped_column(ForeignKey("reports.id", ondelete="RESTRICT"), index=True)
    actor_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    revision_before: Mapped[int | None] = mapped_column(Integer)
    revision_after: Mapped[int] = mapped_column(Integer)
    format_version: Mapped[int] = mapped_column(Integer)
    resource_type: Mapped[str] = mapped_column(String)
    resource_id: Mapped[UUID] = mapped_column()
    field_path: Mapped[str | None] = mapped_column(String)
    operation: Mapped[str] = mapped_column(String)
    previous_value: Mapped[Any | None] = mapped_column(JSONB(none_as_null=True), nullable=True)
    new_value: Mapped[Any | None] = mapped_column(JSONB(none_as_null=True), nullable=True)
    change_group_id: Mapped[UUID] = mapped_column()
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class EditingLock(Base):
    __tablename__ = "editing_locks"
    __table_args__ = (
        CheckConstraint("acquired_at <= renewed_at AND renewed_at < expires_at", name="lease_times"),
    )

    report_id: Mapped[UUID] = mapped_column(ForeignKey("reports.id", ondelete="RESTRICT"), primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    lease_id: Mapped[UUID] = mapped_column(unique=True)
    acquired_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    renewed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class AuditEvent(Base):
    __tablename__ = "audit_events"
    __table_args__ = (
        Index("ix_audit_events_chronology", "occurred_at", "id"),
        Index("ix_audit_events_report_chronology", "report_id", "occurred_at", "id"),
        Index("ix_audit_events_patient_chronology", "patient_id", "occurred_at", "id"),
        CheckConstraint("(actor_type IN ('user', 'integration') AND actor_id IS NOT NULL) OR "
                        "(actor_type = 'system' AND actor_id IS NULL)", name="audit_actor"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    actor_type: Mapped[str] = mapped_column(String)
    actor_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    action: Mapped[str] = mapped_column(String)
    resource_type: Mapped[str] = mapped_column(String)
    resource_id: Mapped[UUID | None] = mapped_column()
    patient_id: Mapped[UUID | None] = mapped_column(ForeignKey("patients.id", ondelete="RESTRICT"))
    report_id: Mapped[UUID | None] = mapped_column(ForeignKey("reports.id", ondelete="RESTRICT"))
    outcome: Mapped[str] = mapped_column(String)
    details: Mapped[Any | None] = mapped_column(JSONB(none_as_null=True), nullable=True)
    correlation_id: Mapped[UUID | None] = mapped_column()
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.clock_timestamp())


class DeletionRequest(Base):
    __tablename__ = "deletion_requests"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    resource_type: Mapped[str] = mapped_column(String)
    resource_id: Mapped[UUID] = mapped_column()
    requested_by: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    reason: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String)
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    processed_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_reason: Mapped[str | None] = mapped_column(Text)


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        UniqueConstraint("oidc_issuer", "oidc_subject", name="uq_users_oidc_identity"),
        CheckConstraint("(oidc_issuer IS NULL) = (oidc_subject IS NULL)", name="oidc_identity_pair"),
        CheckConstraint("credential_state IN ('invitation', 'recovery')", name="credential_state"),
    )

    laboratory_id: Mapped[UUID] = mapped_column(ForeignKey("laboratories.id", ondelete="RESTRICT"),
                                                server_default=text(f"'{OPERATING_LAB}'::uuid"), index=True)
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    username: Mapped[str] = mapped_column(String, unique=True)
    email: Mapped[str | None] = mapped_column(String)
    first_name: Mapped[str] = mapped_column(String)
    last_name: Mapped[str] = mapped_column(String)
    professional_title: Mapped[str | None] = mapped_column(String)
    organization_id: Mapped[UUID | None] = mapped_column(ForeignKey("organizations.id", ondelete="RESTRICT"))
    is_active: Mapped[bool] = mapped_column(Boolean)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    modified_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    deactivated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    credential_state: Mapped[str | None] = mapped_column(String)
    oidc_issuer: Mapped[str | None] = mapped_column(String)
    oidc_subject: Mapped[str | None] = mapped_column(String)
    synthetic_access: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    session_generation: Mapped[int] = mapped_column(Integer, server_default=text("0"))


class Role(Base):
    __tablename__ = "roles"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(String, unique=True)
    description: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    modified_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Permission(Base):
    __tablename__ = "permissions"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    code: Mapped[str] = mapped_column(String, unique=True)
    description: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class UserRole(Base):
    __tablename__ = "user_roles"

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), primary_key=True)
    role_id: Mapped[UUID] = mapped_column(ForeignKey("roles.id", ondelete="RESTRICT"), primary_key=True)
    assigned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    assigned_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))


class RolePermission(Base):
    __tablename__ = "role_permissions"

    role_id: Mapped[UUID] = mapped_column(ForeignKey("roles.id", ondelete="RESTRICT"), primary_key=True)
    permission_id: Mapped[UUID] = mapped_column(ForeignKey("permissions.id", ondelete="RESTRICT"), primary_key=True)
    granted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    granted_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))


class BrowserAuthState(Base):
    """Short-lived encrypted browser sessions and pending OIDC logins."""

    __tablename__ = "browser_auth_state"
    __table_args__ = (
        CheckConstraint("kind IN ('login', 'session')", name="kind"),
        CheckConstraint("valid_until <= expires_at", name="deadlines"),
    )

    key_hash: Mapped[bytes] = mapped_column(LargeBinary, primary_key=True)
    scope: Mapped[bytes] = mapped_column(LargeBinary)
    kind: Mapped[str] = mapped_column(String)
    ciphertext: Mapped[bytes] = mapped_column(LargeBinary)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    valid_until: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class Laboratory(Base):
    __tablename__ = "laboratories"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String)
    affiliated_institution: Mapped[str | None] = mapped_column(String(240))
    street_address: Mapped[str | None] = mapped_column(String(240))
    address_line_2: Mapped[str | None] = mapped_column(String(240))
    postal_code: Mapped[str | None] = mapped_column(String(40))
    city: Mapped[str | None] = mapped_column(String(120))
    region: Mapped[str | None] = mapped_column(String(120))
    country: Mapped[str | None] = mapped_column(String(120))
    telephone: Mapped[str | None] = mapped_column(String(80))
    fax: Mapped[str | None] = mapped_column(String(80))
    email: Mapped[str | None] = mapped_column(String(254))
    website: Mapped[str | None] = mapped_column(String(500))
    director: Mapped[str | None] = mapped_column(String(240))
    modified_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    modified_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT", use_alter=True))


class IssuedReportAccess(Base):
    __tablename__ = "issued_report_access"

    version_id: Mapped[UUID] = mapped_column(ForeignKey("report_versions.id", ondelete="RESTRICT"), primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), primary_key=True)


class WorkspacePreferences(Base):
    __tablename__ = "workspace_preferences"
    __table_args__ = (
        CheckConstraint(
            "reading_size IN ('compact', 'comfortable', 'large', 'extra-large')", name="reading_size",
        ),
        CheckConstraint(
            "appearance IN ('hematoxylin-light', 'hematoxylin-dark', 'hematoxylin-system', "
            "'eosin-light', 'eosin-dark', 'eosin-system')", name="appearance",
        ),
    )

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), primary_key=True)
    reading_size: Mapped[str] = mapped_column(String, server_default="comfortable")
    appearance: Mapped[str] = mapped_column(String, server_default="hematoxylin-light")
    sidebar_expanded: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))


class RecentReport(Base):
    __tablename__ = "recent_reports"

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), primary_key=True)
    report_id: Mapped[UUID] = mapped_column(ForeignKey("reports.id", ondelete="RESTRICT"), primary_key=True)
    opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AccountActivation(Base):
    __tablename__ = "account_activations"

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), primary_key=True)
    digest: Mapped[bytes] = mapped_column(LargeBinary(32), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class DisabledDemoTemplate(Base):
    __tablename__ = "disabled_demo_templates"

    template_key: Mapped[str] = mapped_column(String, primary_key=True)
    disabled_by: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))


class DemoMaintenanceApproval(Base):
    __tablename__ = "demo_maintenance_approvals"
    __table_args__ = (
        CheckConstraint("operation IN ('remove', 'load', 'reset')", name="operation"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    operation: Mapped[str] = mapped_column(String)
    fingerprint: Mapped[str] = mapped_column(String)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class FhirIntegration(Base):
    __tablename__ = "fhir_integrations"
    __table_args__ = (UniqueConstraint("issuer", "client_id", "subject"),)

    id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), primary_key=True)
    label: Mapped[str] = mapped_column(String(160))
    issuer: Mapped[str] = mapped_column(String(512))
    client_id: Mapped[str] = mapped_column(String(160))
    subject: Mapped[str] = mapped_column(String(160))
    laboratory_id: Mapped[UUID] = mapped_column(ForeignKey("laboratories.id", ondelete="RESTRICT"))
    active: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    synthetic_access: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    permissions: Mapped[list[str]] = mapped_column(JSONB)
    identifier_systems: Mapped[list[str]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    modified_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ExaminationRequest(Base):
    __tablename__ = "examination_requests"
    __table_args__ = (UniqueConstraint("system", "value"), UniqueConstraint("id", "patient_id"))

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    patient_id: Mapped[UUID] = mapped_column(ForeignKey("patients.id", ondelete="RESTRICT"))
    integration_id: Mapped[UUID] = mapped_column(ForeignKey("fhir_integrations.id", ondelete="RESTRICT"))
    system: Mapped[str] = mapped_column(String(512))
    value: Mapped[str] = mapped_column(String(256))
    clinical_facts: Mapped[dict] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class FhirGrant(Base):
    __tablename__ = "fhir_grants"
    __table_args__ = (
        CheckConstraint("num_nonnulls(patient_id, request_id, version_id) = 1", name="single_resource"),
        UniqueConstraint("integration_id", "patient_id"),
        UniqueConstraint("integration_id", "request_id"),
        UniqueConstraint("integration_id", "version_id"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    integration_id: Mapped[UUID] = mapped_column(ForeignKey("fhir_integrations.id", ondelete="RESTRICT"))
    patient_id: Mapped[UUID | None] = mapped_column(ForeignKey("patients.id", ondelete="RESTRICT"))
    request_id: Mapped[UUID | None] = mapped_column(ForeignKey("examination_requests.id", ondelete="RESTRICT"))
    version_id: Mapped[UUID | None] = mapped_column(ForeignKey("report_versions.id", ondelete="RESTRICT"))


class FhirRateWindow(Base):
    __tablename__ = "fhir_rate_windows"

    bucket: Mapped[str] = mapped_column(String(80), primary_key=True)
    minute: Mapped[int] = mapped_column(Integer)
    attempts: Mapped[int] = mapped_column(Integer)
