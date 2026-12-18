"""Application boundary for generating synthetic, authorized R4 documents."""

from collections import defaultdict
from dataclasses import dataclass
import json
import logging
from enum import StrEnum
import os
from uuid import UUID

from sqlalchemy import and_, func, literal, or_, select, text, true

from .... import clinical_finalization as clinical, db_models as db
from ....audit import audit
from ....authentication import Principal, verified_browser_principal
from ....clinical_repository import ClinicalError, record
from ....db_runtime import DatabaseFailure, DatabaseRuntime
from ....permissions import OPERATING_LAB, assigned_permission_codes
from ....numbering import LAB_SYSTEM
from . import MappingError
from .document import MAX_ENTRIES, _build_document
from .identity import Namespaces
from .machine import MachinePrincipal
from .serialization import fhir_json
from .snapshot import document_context, require_safe_exchange
from .validation import validate_document


class Representation(StrEnum):
    BASE_R4 = "base-r4"
    MII = "mii-2026.0.2"


class ExportPurpose(StrEnum):
    SYNTHETIC_CLINICAL_REVIEW = "synthetic-clinical-review"
    SYNTHETIC_INTEROPERABILITY = "synthetic-interoperability"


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
    superseded: bool | None = None
    disclosed_systems: frozenset[str] = frozenset()


# The synthetic installation identity is fixed across deployments and workers.
_SYNTHETIC_NAMESPACES = Namespaces("https://pathodesk.example")
_MACHINE_DOCUMENT_VERSION = "r4-1"


def _access(session, principal: Principal, report_id: UUID, version_id: UUID | None) -> UUID:
    # All facts, including grants maintained directly by a database owner, are
    # evaluated in one PostgreSQL READ COMMITTED statement snapshot.
    codes = assigned_permission_codes(principal.id)
    grant = db.IssuedReportAccess
    exact_access = (select(grant.version_id).join(db.ReportVersion, db.ReportVersion.id == grant.version_id)
                    .where(grant.version_id == version_id, grant.user_id == principal.id,
                           db.ReportVersion.report_id == report_id).exists())
    allowed = or_(literal("report.read").in_(codes), and_(literal("issued.read").in_(codes), exact_access))
    state = db.BrowserAuthState
    live_session = select(state.key_hash).where(
        state.key_hash == principal.session_digest, state.kind == "session",
        state.valid_until > func.statement_timestamp(),
    ).exists()
    row = session.execute(
        select(db.User.session_generation, db.Patient.id, live_session.label("session_active"))
        .select_from(db.User).join(db.Report, db.Report.id == report_id)
        .join(db.Case, db.Case.id == db.Report.case_id).join(db.Patient, db.Patient.id == db.Case.patient_id)
        .where(db.User.id == principal.id, db.User.is_active.is_(True), db.User.synthetic_access.is_(True),
               db.User.laboratory_id == OPERATING_LAB, db.Patient.laboratory_id == OPERATING_LAB, allowed)
    ).one_or_none()
    if row is None:
        raise MappingError("export_access_denied")
    if not row.session_active or row.session_generation != principal.session_generation:
        raise MappingError("export_session_invalid")
    return row.id


_SAFETY_LIMIT = 4096


def _safety(session, report_id: UUID, version_id: UUID) -> bool:
    return safety_for_versions(session, {report_id: version_id})[report_id]


def safety_for_versions(session, versions: dict[UUID, UUID]) -> dict[UUID, bool]:
    """Evaluate one bounded clinical page using three batched metadata queries."""
    if not versions:
        return {}
    event = db.AuditEvent
    report = db.Report
    version = db.ReportVersion
    signature = db.ReportVersionAuthorization
    issued = (select(version.id, version.version_number, version.previous_version_id,
                     version.case_id, version.sealed_at, signature.authorized_at,
                     signature.issued_at, version.review_state_snapshot["revision_metadata"].label("revision_metadata"))
              .join(signature, signature.report_version_id == version.id)
              .where(version.report_id == report.id, signature.issued_at.is_not(None))
              .order_by(version.version_number).limit(_SAFETY_LIMIT + 1).lateral("issued_lineage"))
    events = (select(event.action, event.details, event.actor_id, event.occurred_at, event.id)
              .where(event.report_id == report.id, event.action.in_(clinical._FOLLOWUP_ACTIONS))
              .order_by(event.occurred_at, event.id).limit(_SAFETY_LIMIT + 1).lateral("safety_events"))
    lineage_rows = defaultdict(list)
    event_rows = defaultdict(list)
    for row in session.execute(select(report.id.label("report_id"), issued).join_from(report, issued, true())
                               .where(report.id.in_(versions)).order_by(report.id, issued.c.version_number)):
        lineage_rows[row.report_id].append(row)
    for row in session.execute(select(report.id.label("report_id"), events).join_from(report, events, true())
                               .where(report.id.in_(versions)).order_by(report.id, events.c.occurred_at, events.c.id)):
        event_rows[row.report_id].append(row)
    status_rows = session.execute(
        select(report.id, report.status, db.ReportDraft.payload["revision_metadata"])
        .outerjoin(db.ReportDraft, db.ReportDraft.report_id == report.id).where(report.id.in_(versions))
    )
    result = {}
    try:
        for report_id, status, active in status_rows:
            items, _ = clinical.project_revision_followup(
                status, active or {}, event_rows[report_id], safety_event_limit=_SAFETY_LIMIT)
            result[report_id] = _lineage_eligibility(lineage_rows[report_id], items.values(), versions[report_id])
        if set(result) != set(versions):
            raise ValueError
        return result
    except MappingError:
        raise
    except (AttributeError, ClinicalError, KeyError, TypeError, ValueError):
        raise MappingError("exchange_safety_state_unknown") from None


def _lineage_eligibility(rows, followup, version_id: UUID) -> bool:
    positions = {str(row.id): index for index, row in enumerate(rows)}
    if not rows or len(rows) > _SAFETY_LIMIT or str(version_id) not in positions:
        raise ValueError
    issued_items = {}
    references = {item["revision_id"]: item for item in followup}
    for item in followup:
        base = positions[item["base_version_id"]]
        if item.get("concern_id") and positions[references[item["concern_id"]]["base_version_id"]] > base:
            raise ValueError
        issued = item["issued_version_id"]
        if issued:
            if issued in issued_items or positions[issued] != base + 1:
                raise ValueError
            issued_items[issued] = item
    for index, row in enumerate(rows):
        predecessor = rows[index - 1] if index else None
        if (row.version_number != index + 1 or row.sealed_at is None
            or not row.sealed_at <= row.authorized_at <= row.issued_at
            or row.previous_version_id != (predecessor.id if predecessor else None)
            or predecessor and (predecessor.case_id != row.case_id or predecessor.issued_at > row.authorized_at)):
            raise ValueError
        metadata = row[-1]
        if predecessor:
            item = issued_items[str(row.id)]
            if (metadata["revision_id"] != item["revision_id"]
                or metadata["revision_type"] != item["revision_type"]
                or metadata["base_version_id"] != str(predecessor.id)):
                raise ValueError
        elif metadata is not None:
            raise ValueError
    selected = positions[str(version_id)]
    require_safe_exchange(
        urgent_warning=any(item["urgent_pending"] for item in followup),
        correction_issued=any(item.get("correction_version_id")
                              and selected < positions[item["correction_version_id"]] for item in followup),
        notification_outstanding=any(item["notification_outstanding"] for item in followup),
    )
    if any(item["active_revision"] and item["warning_outstanding"] and not item.get("resolved_at")
           for item in followup):
        raise MappingError("exchange_safety_state_unrepresented")
    return selected != len(rows) - 1

def _make_payload(session, report, version, signature, patient_id, namespaces, representation, document_version=None):
    _safety(session, report.id, version.id)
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
    document = (_build_document(context, namespaces, document_version) if document_version
                else _build_document(context, namespaces))
    validate_document(document, context, namespaces, document_version)
    systems = {item.system for item in context.patient.identifiers if item.system != LAB_SYSTEM}
    if context.examination_request_json:
        systems.update(item["system"] for item in json.loads(context.examination_request_json)["identifier"])
    return ExportResult(ExportOutcome.VALID_BASE_R4, "base_r4_structure_verified", fhir_json(document),
                        disclosed_systems=frozenset(systems))


def _mapping_failure(error: MappingError) -> ExportResult:
    code = str(error)
    if code.startswith("exchange_safety_"):
        outcome = ExportOutcome.UNSAFE
    elif code in {"export_access_denied", "export_session_invalid", "export_identifier_scope_denied"}:
        outcome = ExportOutcome.UNAUTHORIZED
    elif code in {"historical_specimens_unavailable", "report_version_not_issued",
                  "unsupported_report_lifecycle", "unsupported_revision_kind"}:
        outcome = ExportOutcome.UNSUPPORTED_CLINICAL_DATA
    else:
        outcome = ExportOutcome.INVALID_DOCUMENT
    return ExportResult(outcome, code)


def export_document(runtime: DatabaseRuntime, principal: Principal | MachinePrincipal, report_id: UUID,
                    selection: UUID | VersionSelection, *, purpose: ExportPurpose,
                    representation: Representation) -> ExportResult:
    """Return bytes only after a protected audit commit for a live, trusted principal.

    Synthetic clinical review is the only approved purpose here. Future HTTP callers
    must authenticate the principal using the existing request authentication boundary.
    """
    machine = isinstance(principal, MachinePrincipal)
    if (os.environ.get("PATHODESK_ENVIRONMENT") != "development"
        or not isinstance(representation, Representation) or not isinstance(report_id, UUID) or not report_id.int
        or not (isinstance(selection, UUID) and selection.int or selection is VersionSelection.LATEST_ISSUED)):
        return ExportResult(ExportOutcome.UNAUTHORIZED, "export_scope_denied")
    if machine:
        from .machine import IntegrationSettings

        try:
            IntegrationSettings.load(runtime)
        except ClinicalError:
            return ExportResult(ExportOutcome.UNAUTHORIZED, "export_scope_denied")
        if purpose is not ExportPurpose.SYNTHETIC_INTEROPERABILITY or selection is not VersionSelection.LATEST_ISSUED:
            return ExportResult(ExportOutcome.UNAUTHORIZED, "export_scope_denied")
    elif not verified_browser_principal(principal) or purpose is not ExportPurpose.SYNTHETIC_CLINICAL_REVIEW:
        return ExportResult(ExportOutcome.UNAUTHORIZED, "export_scope_denied")
    selected = selection if isinstance(selection, UUID) else None
    denied = None
    try:
        with runtime.transaction() as session:
            session.execute(text("SET TRANSACTION ISOLATION LEVEL READ COMMITTED"))
            from .exchange import DOCUMENT, issued_scope, operation_audit

            recorded_version = None
            actor_id = None if machine else principal.id
            try:
                if machine:
                    query = issued_scope(principal, DOCUMENT, report_id)
                    scope = session.execute(query).one_or_none()
                    if scope is None:
                        raise MappingError("export_access_denied")
                    actor_id, patient_id = scope[0].id, scope[4]
                else:
                    patient_id = _access(session, principal, report_id, selected)
                # Revision commands take this same report lock before changing exchange safety.
                report = record(session, db.Report, report_id, lock=True)
                version, signature = clinical.issued_snapshot(session, report.id, version_id=selected)
                if machine and (scope[2].id != version.id or
                                session.execute(query).one_or_none() is None):
                    raise MappingError("export_access_denied")
                recorded_version = version.id
                result = _make_payload(session, report, version, signature, patient_id, _SYNTHETIC_NAMESPACES,
                                       representation, _MACHINE_DOCUMENT_VERSION if machine else None)
                if result.payload is not None:
                    superseded = _safety(session, report.id, version.id)
                    # Final decision is the statement snapshot, under the report
                    # lock. Later permission commits order after that decision.
                    if machine:
                        final = session.execute(query.execution_options(populate_existing=True)).one_or_none()
                        if (superseded or final is None or final[0].id != actor_id or final[2].id != version.id
                            or final[4] != patient_id):
                            raise MappingError("export_access_denied")
                        if not result.disclosed_systems <= set(final[0].identifier_systems):
                            raise MappingError("export_identifier_scope_denied")
                    elif _access(session, principal, report_id, selected) != patient_id:
                        raise MappingError("export_access_denied")
                    result = ExportResult(result.outcome, result.code, result.payload, superseded=superseded)
            except MappingError as error:
                result = _mapping_failure(error)
            except ClinicalError as error:
                result = (ExportResult(ExportOutcome.UNAUTHORIZED, "export_access_denied") if error.detail["code"] == "record_not_found"
                          else ExportResult(ExportOutcome.UNSUPPORTED_CLINICAL_DATA, "authorized_snapshot_unavailable"))
            if result.outcome is ExportOutcome.UNAUTHORIZED:
                recorded_version = None
            if machine:
                if result.payload is not None:
                    operation_audit(session, actor_id, "document", "DiagnosticReport", report_id,
                                    classification=result.code, report_id=report_id, patient_id=patient_id,
                                    version_id=recorded_version)
                else:
                    denied = result
                    operation_audit(session, actor_id, "document", "fhir", status="denied",
                                    classification=result.code, action="fhir.security")
            else:
                audit(session, principal.id if session.get(db.User, principal.id) else None,
                      "report.export", "report_version" if recorded_version else "export",
                      recorded_version, report=report_id if recorded_version else None,
                      outcome="success" if result.payload is not None else "denied",
                      details={"version_id": recorded_version, "operation": representation.value, "result": result.code})
        return result
    except DatabaseFailure:
        if denied is not None:
            logging.getLogger(__name__).error("Could not persist a FHIR security audit event")
            return denied
        return ExportResult(ExportOutcome.UNAVAILABLE, "export_transaction_failed")
