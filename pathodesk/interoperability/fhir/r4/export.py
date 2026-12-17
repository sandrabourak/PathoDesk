"""Application boundary for generating synthetic, authorized R4 documents."""

from dataclasses import dataclass
from enum import StrEnum
import os
from uuid import UUID

from sqlalchemy import select

from .... import clinical_finalization as clinical, db_models as db
from ....audit import audit
from ....authentication import Principal
from ....clinical_repository import ClinicalError, record
from ....db_runtime import DatabaseFailure, DatabaseRuntime
from ....permissions import OPERATING_LAB, effective_permissions
from . import MappingError
from .document import MAX_ENTRIES, _build_document
from .identity import Namespaces
from .serialization import fhir_json
from .snapshot import document_context, require_safe_exchange
from .validation import validate_document


class Representation(StrEnum):
    BASE_R4 = "base-r4"
    MII = "mii-2026.0.2"


class ExportPurpose(StrEnum):
    SYNTHETIC_CLINICAL_REVIEW = "synthetic-clinical-review"


class VersionSelection(StrEnum):
    LATEST_ISSUED = "latest-issued"


class ExportOutcome(StrEnum):
    VALID_BASE_R4 = "valid-base-r4"
    PROFILE_UNRESOLVED = "profile-unresolved"
    UNSUPPORTED_CLINICAL_DATA = "unsupported-clinical-data"
    INVALID_DOCUMENT = "invalid-document"
    UNAUTHORIZED = "unauthorized"
    UNSAFE = "unsafe"
    UNAVAILABLE = "unavailable"


@dataclass(frozen=True)
class ExportResult:
    outcome: ExportOutcome
    code: str
    payload: bytes | None = None
    unresolved_requirements: tuple[str, ...] = ()


def _access(session, principal: Principal, report_id: UUID, version_id: UUID | None, *, lock_user=False) -> UUID:
    # Only authoritative assigned grants apply, including for development administrators.
    user = session.get(db.User, principal.id, populate_existing=True, with_for_update={"read": True} if lock_user else None)
    if not user or not user.is_active or not user.synthetic_access or user.laboratory_id != OPERATING_LAB:
        raise MappingError("export_access_denied")
    permissions = effective_permissions(session, user.id, allow_development_override=False)
    if "report.read" not in permissions:
        grant = db.IssuedReportAccess
        if "issued.read" not in permissions or version_id is None or session.scalar(
            select(grant.version_id).join(db.ReportVersion, db.ReportVersion.id == grant.version_id)
            .where(grant.version_id == version_id, grant.user_id == user.id, db.ReportVersion.report_id == report_id)
        ) is None:
            raise MappingError("export_access_denied")
    patient_id = session.scalar(select(db.Patient.id).join(db.Case, db.Case.patient_id == db.Patient.id)
                                .join(db.Report, db.Report.case_id == db.Case.id)
                                .where(db.Report.id == report_id, db.Patient.laboratory_id == OPERATING_LAB))
    if patient_id is None:
        raise MappingError("export_access_denied")
    return patient_id


def _safety(session, report_id: UUID, version_id: UUID) -> None:
    try:
        followup = clinical.revision_followup(session, report_id, safety_event_limit=4096)
        require_safe_exchange(
            urgent_warning=bool(clinical.urgent_warning(session, report_id, version_id, followup=followup)),
            correction_issued=clinical.correction_issued(session, report_id, version_id, followup=followup),
            notification_outstanding=any(item["notification_outstanding"] for item in followup),
        )
        if any(item["active_revision"] and item["warning_outstanding"] and not item.get("resolved_at")
               for item in followup):
            raise MappingError("exchange_safety_state_unrepresented")
    except (AttributeError, ClinicalError, KeyError, TypeError):
        raise MappingError("exchange_safety_state_unknown") from None


def _lineage(session, report, version, signature) -> None:
    if version.previous_version_id is None:
        return
    predecessor, prior = clinical.issued_snapshot(session, report.id, version_id=version.previous_version_id)
    if (predecessor.case_id != version.case_id or predecessor.version_number + 1 != version.version_number
        or prior.issued_at > signature.authorized_at):
        raise MappingError("inconsistent_revision_lineage")


def _make_payload(session, report, version, signature, patient_id, namespaces, representation):
    _safety(session, report.id, version.id)
    _lineage(session, report, version, signature)
    findings = list(session.scalars(select(db.SpecimenFindings)
                                   .where(db.SpecimenFindings.report_version_id == version.id)
                                   .limit(MAX_ENTRIES + 1)))
    if len(findings) > MAX_ENTRIES:
        raise MappingError("fhir_resource_limit")
    context = document_context(report, version, signature, findings, case_patient_id=patient_id)
    if context.laboratory_id is not None and context.laboratory_id != OPERATING_LAB:
        raise MappingError("export_access_denied")
    if representation is Representation.MII:
        return ExportResult(
            ExportOutcome.PROFILE_UNRESOLVED, "mii_profile_requirements_unresolved",
            unresolved_requirements=("examination_request_facts", "report_category_evidence",
                                     "profile_specific_observation_graph", "licensed_specimen_terminology",
                                     "complete_profile_validation"),
        )
    document = _build_document(context, namespaces)
    validate_document(document, context)
    return ExportResult(ExportOutcome.VALID_BASE_R4, "base_r4_structure_verified", fhir_json(document))


def _mapping_failure(error: MappingError) -> ExportResult:
    code = str(error)
    if code.startswith("exchange_safety_"):
        outcome = ExportOutcome.UNSAFE
    elif code == "export_access_denied":
        outcome = ExportOutcome.UNAUTHORIZED
    elif code in {"historical_specimens_unavailable", "report_version_not_issued",
                  "unsupported_report_lifecycle", "unsupported_revision_kind"}:
        outcome = ExportOutcome.UNSUPPORTED_CLINICAL_DATA
    else:
        outcome = ExportOutcome.INVALID_DOCUMENT
    return ExportResult(outcome, code)


def export_document(runtime: DatabaseRuntime, principal: Principal, report_id: UUID,
                    selection: UUID | VersionSelection, *, purpose: ExportPurpose, namespaces: Namespaces,
                    representation: Representation) -> ExportResult:
    """Return bytes only after a protected audit commit for a live, trusted principal.

    Synthetic clinical review is the only approved purpose here. Future HTTP callers
    must authenticate the principal using the existing request authentication boundary.
    """
    if (os.environ.get("PATHODESK_ENVIRONMENT") == "production" or not isinstance(principal, Principal)
        or purpose is not ExportPurpose.SYNTHETIC_CLINICAL_REVIEW
        or not isinstance(representation, Representation) or not isinstance(namespaces, Namespaces)
        or not isinstance(report_id, UUID) or not report_id.int
        or not (isinstance(selection, UUID) and selection.int or selection is VersionSelection.LATEST_ISSUED)):
        return ExportResult(ExportOutcome.UNAUTHORIZED, "export_scope_denied")
    selected = selection if isinstance(selection, UUID) else None
    try:
        with runtime.transaction() as session:
            recorded_version = None
            try:
                patient_id = _access(session, principal, report_id, selected)
                # Revision commands take this same report lock before changing exchange safety.
                report = record(session, db.Report, report_id, lock=True)
                version, signature = clinical.issued_snapshot(session, report.id, version_id=selected)
                recorded_version = version.id
                result = _make_payload(session, report, version, signature, patient_id, namespaces, representation)
                if result.payload is not None:
                    if _access(session, principal, report_id, selected, lock_user=True) != patient_id:
                        raise MappingError("export_access_denied")
                    _safety(session, report.id, version.id)
            except MappingError as error:
                result = _mapping_failure(error)
            except ClinicalError as error:
                result = (ExportResult(ExportOutcome.UNAUTHORIZED, "export_access_denied") if error.detail["code"] == "record_not_found"
                          else ExportResult(ExportOutcome.UNSUPPORTED_CLINICAL_DATA, "authorized_snapshot_unavailable"))
            if result.outcome is ExportOutcome.UNAUTHORIZED:
                recorded_version = None
            audit(session, principal.id if session.get(db.User, principal.id) else None,
                  "report.export", "report_version" if recorded_version else "export",
                  recorded_version, report=report_id if recorded_version else None,
                  outcome="success" if result.payload is not None else "denied",
                  details={"version_id": recorded_version, "operation": representation.value, "result": result.code})
        return result
    except DatabaseFailure:
        return ExportResult(ExportOutcome.UNAVAILABLE, "export_transaction_failed")
