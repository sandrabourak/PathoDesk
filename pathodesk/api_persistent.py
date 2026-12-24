"""Local synthetic-only transport for PostgreSQL clinical operations."""

from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Query, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from fastapi.routing import APIRoute
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from . import case_registry
from . import clinical_assignment as assignment
from . import clinical_cases as cases, clinical_drafts as drafts, clinical_finalization as finalization, clinical_patients as patients, db_models as db
from .authentication import Principal, authenticated
from .audit import audit, security_event
from .authorization import can_edit, guard
from .permissions import OPERATING_LAB
from .report_lifecycle import AUTHORIZATION_STATUSES, ISSUED_STATUSES, PREPARATION_STATUSES, REVISION_STATUSES, ReportStatus, document_label
from .api_database import get_database_runtime, get_database_session
from .clinical_commands import (
    ApplyRevisionMetadata, CaseAssignment, ChangeReportStatus, FinalizeReport, ForcedLeaseRelease, CorrectCase, CorrectPatient, CorrectSpecimen, DirectRegisterSpecimen, DraftAccess, PromoteSpecimen,
    RegisterCase, RegisterPersistentPatient, ResolveUrgentConcern, RevisionNotification, SavePersistentDraft, SpecimenOrder, StartRevision,
)
from .clinical_repository import ClinicalError, assignment_details, case_specimens, fields, record, report_for_case
from .db_integrity import current_issued_version
from .drafts import CalendarDate
from .issuing_authorities import require_configured_authorities
from .models import RecordModel
from .referrals import find_entries


class PersistentRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def route(request):
            try:
                return await handler(request)
            except ClinicalError as error:
                background = request.method == "HEAD" or (request.method == "PUT" and self.path.endswith("/lease"))
                if not background and (error.status == 403 or getattr(request.state, "audit_scope_denied", False)):
                    await run_in_threadpool(security_event, request, getattr(request.state, "audit_actor", None),
                                            "auth.access_denied", outcome="denied",
                                            operation=f"{request.method} {self.path}")
                return JSONResponse(status_code=error.status, content=jsonable_encoder({"detail": error.detail}))
            except (RequestValidationError, ValidationError) as error:
                issues = [{"code": item["type"], "path": item["loc"]} for item in error.errors()]
                return JSONResponse(status_code=422, content={"detail": {"code": "invalid_request", "issues": issues}})

        return route


def actor_id(principal: Annotated[Principal, Depends(authenticated)]) -> UUID:
    return principal.id


router = APIRouter(prefix="/api/persistent", route_class=PersistentRoute, dependencies=[Depends(authenticated)])
def clinical_session(principal: Annotated[Principal, Depends(authenticated)],
                     session: Annotated[Session, Depends(get_database_session)]):
    session.info["principal"] = principal
    session.info["audit_correlation"] = uuid4()
    return session


Database = Annotated[Session, Depends(clinical_session)]
Actor = Annotated[UUID, Depends(actor_id)]


def laboratory(request):
    return get_database_runtime(request).settings.lab_timezone


class LeaseToken(RecordModel):
    lease_id: UUID


@router.get("/organizations", dependencies=[guard(("case.read", "referral.read"))])
def organizations(session: Database, principal: Annotated[Principal, Depends(authenticated)],
                  limit: int = Query(25, ge=1, le=100), offset: int = Query(0, ge=0),
                  q: str = Query("", max_length=240), directory: bool = False):
    permission = "referral.read" if directory else "case.read"
    if permission not in principal.permissions:
        raise ClinicalError(403, "permission_denied")
    if directory:
        return [{"id": row.id, "name": row.name, "city": row.city}
                for row in find_entries(session, db.Organization, q, limit, offset)]
    return [fields(row) for row in session.scalars(
        select(db.Organization).where(db.Organization.is_active)
        .order_by(db.Organization.name, db.Organization.id).limit(limit).offset(offset)
    )]


@router.get("/referrals/physicians", dependencies=[guard("referral.read")])
def referral_physicians(session: Database, q: str = Query("", max_length=240),
                       limit: int = Query(25, ge=1, le=100), offset: int = Query(0, ge=0)):
    rows = list(find_entries(session, db.ReferringPhysician, q, limit, offset))
    affiliations = {row.id: row.name for row in session.scalars(
        select(db.Organization).where(db.Organization.id.in_({row.organization_id for row in rows if row.organization_id}))
    )}
    return [{"id": row.id, "name": row.name, "organization_name": affiliations.get(row.organization_id),
             "professional_title": row.professional_title} for row in rows]


@router.post("/patients", status_code=201, dependencies=[guard('patient.register')])
def register_patient(command: RegisterPersistentPatient, session: Database, actor: Actor, request: Request):
    require_configured_authorities(command.external_identifiers)
    with session.begin():
        today = cases.local_date(session, laboratory(request))
    return patients.register_patient(session, command, actor, today)


@router.get("/patients", dependencies=[guard('patient.read')])
def search_patients(
    session: Database, response: Response, given: str | None = None, family: str | None = None,
    birth_date: CalendarDate | None = None, identifier: str | None = None,
    laboratory_identifier: str | None = Query(None, max_length=80),
    namespace: str | None = None, exact: bool = False,
    limit: int = Query(25, ge=1, le=100), offset: int = Query(0, ge=0),
):
    matches = patients.search_patients(session, given=given, family=family, birth_date=birth_date,
                                      laboratory_identifier=laboratory_identifier, identifier=identifier,
                                      namespace=namespace, exact=exact, limit=limit, offset=offset)
    if laboratory_identifier is not None:
        response.headers["X-PathoDesk-Laboratory-Search"] = "applied"
    return matches


@router.get("/patients/by-identifier", dependencies=[guard('patient.read')])
def patient_by_identifier(system: str, value: str, session: Database):
    return patients.find_identifier(session, system, value)


@router.get("/patients/{patient_id}", dependencies=[guard('patient.read', 'patient_id')])
def patient_details(patient_id: UUID, session: Database, actor: Actor, intent: Literal["open"] | None = None):
    result = patients.patient_details(session, record(session, db.Patient, patient_id))
    if intent:
        audit(session, actor, "patient.access", "patient", patient_id, patient=patient_id)
        session.commit()
    return result


@router.patch("/patients/{patient_id}", dependencies=[guard('patient.correct', 'patient_id')])
def correct_patient(patient_id: UUID, command: CorrectPatient, session: Database, actor: Actor, request: Request):
    require_configured_authorities(command.add_identifiers)
    with session.begin():
        today = cases.local_date(session, laboratory(request))
    return patients.correct_patient(session, patient_id, command, actor, today)


@router.get("/patients/{patient_id}/cases", dependencies=[guard('case.read', 'patient_id')])
def patient_cases(patient_id: UUID, session: Database, limit: int = Query(25, ge=1, le=100), offset: int = Query(0, ge=0)):
    record(session, db.Patient, patient_id)
    return [cases.case_details(session, case) for case in session.scalars(
        select(db.Case).where(db.Case.patient_id == patient_id)
        .order_by(db.Case.created_at.desc(), db.Case.id).limit(limit).offset(offset)
    )]


@router.post("/patients/{patient_id}/cases", status_code=201, dependencies=[guard('case.register', 'patient_id')])
def register_case(patient_id: UUID, command: RegisterCase, session: Database, actor: Actor, request: Request):
    return cases.register_case(session, patient_id, command, actor, laboratory(request))


REGISTRY_ACCESS = [guard("case.read"), guard("patient.read"), guard(("report.read", "case.prepare"))]


def validate_registry_dates(query: case_registry.RegistryCriteria, session: Database, request: Request):
    if query.start or query.end:
        today = cases.local_date(session, laboratory(request))
        if any(bound and bound > today for bound in (query.start, query.end)):
            raise ClinicalError(422, "future_registry_received_date")


@router.post("/case-registry/search", dependencies=REGISTRY_ACCESS)
def registry_search(query: case_registry.RegistryQuery, request: Request, session: Database,
                    principal: Principal = Depends(authenticated)) -> case_registry.Batch:
    validate_registry_dates(query, session, request)
    batch = case_registry.search(session, principal, query, request.app.state.authentication.settings.session_key)
    batch.laboratory_timezone = str(laboratory(request))
    return batch


@router.post("/case-registry/count", dependencies=REGISTRY_ACCESS)
def registry_count(query: case_registry.RegistryCriteria, request: Request, session: Database,
                   principal: Principal = Depends(authenticated)) -> case_registry.Total:
    validate_registry_dates(query, session, request)
    return case_registry.count(session, principal, query)


@router.post("/case-registry/options", dependencies=REGISTRY_ACCESS)
def registry_options(query: case_registry.Choices, session: Database) -> list[case_registry.Option]:
    return case_registry.options(session, query)


@router.get("/cases", dependencies=[guard('case.read')])
def search_cases(accession: str, session: Database, exact: bool = False, limit: int = Query(25, ge=1, le=100)):
    criterion = db.Case.accession_number == accession if exact else db.Case.accession_number.contains(accession, autoescape=True)
    return [cases.case_details(session, case) for case in session.scalars(
        select(db.Case).join(db.Patient).where(criterion, db.Patient.laboratory_id == OPERATING_LAB).order_by(db.Case.accession_number).limit(limit)
    )]


@router.get("/cases/{case_id}", dependencies=[guard('case.read', 'case_id')])
def case_details(case_id: UUID, session: Database, actor: Actor, intent: Literal["open"] | None = None):
    case = record(session, db.Case, case_id)
    result = cases.case_details(session, case)
    if intent:
        audit(session, actor, "case.access", "case", case_id, patient=case.patient_id, report=result["report_id"])
        session.commit()
    return result


@router.put("/cases/{case_id}", dependencies=[guard('case.prepare', 'case_id')])
def correct_case(case_id: UUID, command: CorrectCase, session: Database, actor: Actor, request: Request):
    return drafts.correct_case(session, case_id, command, actor, laboratory(request))


@router.get("/cases/{case_id}/specimens", dependencies=[guard('case.read', 'case_id')])
def specimens(case_id: UUID, session: Database):
    record(session, db.Case, case_id)
    return [fields(row) for row in case_specimens(session, case_id)]


@router.post("/cases/{case_id}/specimens", status_code=201, dependencies=[guard('case.prepare', 'case_id')])
def register_specimen(case_id: UUID, command: DirectRegisterSpecimen, session: Database, actor: Actor, request: Request):
    return drafts.register_specimen(session, case_id, command, actor, laboratory(request))


@router.get("/specimens/{specimen_id}", dependencies=[guard('case.read', 'specimen_id')])
def specimen(specimen_id: UUID, session: Database):
    return fields(record(session, db.Specimen, specimen_id))


@router.get("/specimens/{specimen_id}/chronology-exceptions", dependencies=[guard('case.read', 'specimen_id')])
def specimen_chronology_exceptions(specimen_id: UUID, session: Database,
                                  limit: int = Query(25, ge=1, le=100), offset: int = Query(0, ge=0)):
    return cases.specimen_chronology_exceptions(session, specimen_id, limit, offset)


@router.put("/cases/{case_id}/specimens/{specimen_id}", dependencies=[guard('draft.edit', 'case_id', 'specimen_id')])
def correct_specimen(case_id: UUID, specimen_id: UUID, command: CorrectSpecimen,
                     session: Database, actor: Actor, request: Request):
    return drafts.correct_specimen(session, case_id, specimen_id, command, actor, laboratory(request))


@router.put("/cases/{case_id}/specimen-order", dependencies=[guard('draft.edit', 'case_id')])
def reorder_specimens(case_id: UUID, command: SpecimenOrder, session: Database, actor: Actor):
    return drafts.reorder_specimens(session, case_id, command, actor)


def _report_metadata(session, report):
    working = session.get(db.ReportDraft, report.id)
    latest = session.scalar(select(db.ReportVersion.id).where(db.ReportVersion.report_id == report.id)
                            .order_by(db.ReportVersion.version_number.desc()).limit(1))
    return {**fields(report), **assignment_details(session, report), "working_revision": working.revision if working else None,
            "latest_completed_version_id": latest, "current_issued_version_id": session.scalar(current_issued_version(report.id))}


@router.get("/patients/{patient_id}/reports", dependencies=[guard('report.read', 'patient_id')])
def patient_reports(patient_id: UUID, session: Database, limit: int = Query(25, ge=1, le=100), offset: int = Query(0, ge=0)):
    record(session, db.Patient, patient_id)
    return [_report_metadata(session, row) for row in session.scalars(
        select(db.Report).join(db.Case).where(db.Case.patient_id == patient_id)
        .order_by(db.Report.created_at.desc(), db.Report.id).limit(limit).offset(offset)
    )]


@router.get("/cases/{case_id}/report", dependencies=[guard('report.read', 'case_id')])
def case_report(case_id: UUID, session: Database):
    return _report_metadata(session, report_for_case(session, case_id))


@router.get("/reports/{report_id}", dependencies=[guard('report.read', 'report_id')])
def report_metadata(report_id: UUID, session: Database, principal: Annotated[Principal, Depends(authenticated)],
                    intent: Literal["open"] | None = None):
    report = record(session, db.Report, report_id)
    editable_status = report.status in PREPARATION_STATUSES
    can_authorize = "report.authorize" in principal.permissions and can_edit(report, principal.id, principal.permissions)
    snapshot = finalization.issued_snapshot(session, report_id, allow_missing=True)
    metadata = _report_metadata(session, report)
    result = {
        **metadata,
        "can_edit": report.status in drafts.WORKING_STATUSES and can_edit(report, principal.id, principal.permissions),
        "can_manage_review": editable_status and can_authorize,
        "can_finalize": report.status in AUTHORIZATION_STATUSES | REVISION_STATUSES and can_authorize,
        "can_start_revision": report.status in ISSUED_STATUSES and can_authorize and snapshot is not None,
        "working_revision_active": report.status in REVISION_STATUSES,
        "authorizer_name": principal.name if can_authorize else None,
        "has_authorized_snapshot": snapshot is not None,
        "urgent_warning": finalization.urgent_warning(session, report_id, metadata["current_issued_version_id"])
        if metadata["current_issued_version_id"] else None,
        "can_claim": (editable_status and report.assigned_pathologist_id is None
                      and {"case.handover", "draft.edit"} <= principal.permissions and principal.has_role("Pathologist")),
        "can_assign": editable_status and (
            ("case.assign" in principal.permissions and (
                report.assigned_pathologist_id is None or "lease.force" in principal.permissions
            )) or ("case.handover" in principal.permissions and report.assigned_pathologist_id == principal.id)
        ),
    }
    if intent:
        audit(session, principal.id, "report.access", "report", report_id, report=report_id)
        session.commit()
    return result


@router.get("/reports/{report_id}/versions", dependencies=[guard('report.read', 'report_id')])
def versions(report_id: UUID, session: Database, limit: int = Query(25, ge=1, le=100), offset: int = Query(0, ge=0)):
    record(session, db.Report, report_id)
    return [fields(row) for row in session.scalars(
        select(db.ReportVersion).where(db.ReportVersion.report_id == report_id)
        .order_by(db.ReportVersion.version_number.desc()).limit(limit).offset(offset)
    )]


@router.get("/reports/{report_id}/issued-versions", dependencies=[guard("report.read", "report_id")])
def issued_versions(report_id: UUID, session: Database, principal: Annotated[Principal, Depends(authenticated)],
                    history: bool = False):
    version, authorization = db.ReportVersion, db.ReportVersionAuthorization
    statement = select(version.id, version.version_number).join(authorization).where(
        version.report_id == report_id, version.sealed_at.is_not(None), authorization.issued_at.is_not(None)
    ).order_by(version.version_number.desc())
    if not history:
        rows = session.execute(statement.where(version.letterhead_snapshot["codec"].as_string() == "1"))
        return [{"id": identity, "version_number": number} for identity, number in rows]
    if not {"audit.clinical", "patient.read"} <= principal.permissions:
        raise ClinicalError(403, "permission_denied")
    rows = session.execute(select(version, authorization)
        .join(db.ReportVersionAuthorization).where(db.ReportVersion.report_id == report_id,
              db.ReportVersion.sealed_at.is_not(None), db.ReportVersionAuthorization.issued_at.is_not(None))
        .order_by(db.ReportVersion.version_number.desc()))
    result = []
    for row, signature in rows:
        review = row.review_state_snapshot
        metadata = review.get("revision_metadata") or {}
        kind = metadata.get("revision_type") or ("amendment" if row.previous_version_id and row.amendment_reason else "original")
        authorizer = row.reporting_pathologist_name if signature.authorized_by == row.reporting_pathologist_id else None
        if kind == "addendum" and review.get("addenda"):
            authorizer = review["addenda"][-1].get("name")
        result.append({"id": row.id, "version_number": row.version_number, "revision_type": kind,
                       "authorized_at": signature.authorized_at, "authorizer_name": authorizer, "reason": row.amendment_reason,
                       "timezone": row.letterhead_snapshot.get("timezone"),
                       "superseded": bool(result), "document_available": row.letterhead_snapshot.get("codec") == 1})
    return result


def authorized_version(report_id, version_id, session, principal):
    row = record(session, db.ReportVersion, version_id)
    if row.report_id != report_id:
        raise ClinicalError(404, "record_not_found")
    authorization = session.get(db.ReportVersionAuthorization, version_id)
    external = "report.read" not in principal.permissions
    if external and (
        row.sealed_at is None or authorization is None or authorization.issued_at is None
        or session.get(db.IssuedReportAccess, (version_id, principal.id)) is None
    ):
        raise ClinicalError(404, "record_not_found")
    return row, authorization, external


@router.head("/reports/{report_id}/versions/{version_id}", status_code=204,
             dependencies=[guard(('report.read', 'issued.read'), 'report_id')])
def verify_version_access(report_id: UUID, version_id: UUID, session: Database,
                          principal: Annotated[Principal, Depends(authenticated)]):
    version, authorization, grant = db.ReportVersion, db.ReportVersionAuthorization, db.IssuedReportAccess
    statement = select(version.id).where(version.id == version_id, version.report_id == report_id)
    if "report.read" not in principal.permissions:
        statement = (statement.join(authorization, authorization.report_version_id == version.id)
            .join(grant, grant.version_id == version.id)
            .where(version.sealed_at.is_not(None), authorization.issued_at.is_not(None), grant.user_id == principal.id))
    if session.scalar(statement) is None:
        raise ClinicalError(404, "record_not_found")


@router.get("/reports/{report_id}/versions/{version_id}", dependencies=[guard(('report.read', 'issued.read'), 'report_id')])
def historical_version(report_id: UUID, version_id: UUID, session: Database,
                       principal: Annotated[Principal, Depends(authenticated)], intent: Literal["open", "preview", "export"] | None = None,
                       rendering: Literal["document"] | None = None, expected_superseded: bool | None = None,
                       expected_urgent: bool | None = None):
    row, authorization, external = authorized_version(report_id, version_id, session, principal)
    findings = session.scalars(select(db.SpecimenFindings).where(db.SpecimenFindings.report_version_id == version_id)
                               .order_by(db.SpecimenFindings.position, db.SpecimenFindings.id))
    revision = row.review_state_snapshot.get("revision_metadata") or {}
    is_addendum = revision.get("revision_type") == "addendum"
    label = document_label(sealed=row.sealed_at is not None, authorized=authorization is not None,
                           amendment=bool(row.previous_version_id and row.amendment_reason and not is_addendum))
    if is_addendum and label is None:
        label = "REPORT WITH ADDENDUM"
    warning = finalization.urgent_warning(session, report_id, version_id)
    if external:
        report_fields = ("diagnosis", "clinical_information", "comments", "report_date",
                         "reporting_pathologist_name", "pathologist_title", "patient_snapshot", "case_snapshot")
        specimen_fields = ("specimen_identifier", "specimen_name", "specimen_type", "anatomical_source",
                           "gross_description", "microscopic_description", "immunohistochemistry",
                           "special_stains", "molecular_studies")
        result = {"report": {key: getattr(row, key) for key in report_fields},
                  "specimens": [{key: getattr(item, key) for key in specimen_fields} for item in findings],
                  "issued_at": authorization.issued_at, "document_status": label, "urgent_warning": warning,
                  "correction_issued": finalization.correction_issued(session, report_id, version_id),
                  "carried_findings": [{"number": item["number"], "text": item["text"]}
                                       for item in row.review_state_snapshot.get("carried_findings", [])],
                  "addenda": [{key: value for key, value in item.items() if key != "actor_id"}
                              for item in row.review_state_snapshot.get("addenda", [])]}
    else:
        result = {"version": fields(row), "specimen_findings": [fields(item) for item in findings],
                  "document_status": label, "authorization": fields(authorization) if authorization else None}
    if rendering == "document":
        version, signature = finalization.issued_snapshot(session, report_id, version_id=version_id)
        result = finalization.version_document(session, version, signature)
        if intent == "export" and expected_superseded != result["superseded"]:
            raise ClinicalError(409, "report_superseded_review_required", superseded=result["superseded"])
        if intent == "export" and expected_urgent is not None and expected_urgent != bool(result["urgent_warning"]):
            raise ClinicalError(409, "report_warning_review_required")
        if external:
            result["revision_metadata"] = {key: revision[key] for key in ("revision_type", "reason")} if revision else None
            result["addenda"] = [{key: value for key, value in item.items() if key != "actor_id"} for item in result["addenda"]]
            result["carried_findings"] = [{key: value for key, value in item.items() if key != "actor_id"}
                                          for item in result["carried_findings"]]
            for key in ("clinical_authorization", "original_authorization"):
                if result[key]:
                    result[key] = {field: value for field, value in result[key].items() if field != "actor_id"}
    if intent:
        action = {"export": "report.export", "preview": "report.preview", "open": "report.access"}[intent]
        audit(session, principal.id, action,
              "report_version", version_id, report=report_id, details={
                  "operation": "browser_print_requested" if rendering and intent == "export" else "historical_version",
                  "version_id": version_id})
        session.commit()
    return result


@router.post("/reports/{report_id}/lease", status_code=201, dependencies=[guard('draft.edit', 'report_id')])
def acquire_lease(report_id: UUID, session: Database, actor: Actor):
    return drafts.acquire_lease(session, report_id, actor)


@router.put("/reports/{report_id}/lease", dependencies=[guard('draft.edit', 'report_id')])
def renew_lease(report_id: UUID, token: LeaseToken, session: Database, actor: Actor):
    return drafts.renew_lease(session, report_id, actor, token.lease_id)


@router.delete("/reports/{report_id}/lease", status_code=204, dependencies=[guard('draft.edit', 'report_id')])
def release_lease(report_id: UUID, token: LeaseToken, session: Database, actor: Actor):
    drafts.release_lease(session, report_id, actor, token.lease_id)
    return Response(status_code=204)


@router.get("/reports/{report_id}/draft", dependencies=[guard('report.read', 'report_id')])
def draft_details(report_id: UUID, session: Database):
    return drafts.draft_details(session, record(session, db.Report, report_id), record(session, db.ReportDraft, report_id))


@router.post("/reports/{report_id}/export", status_code=204, dependencies=[guard("report.read", "report_id")])
def record_pdf_export(report_id: UUID, session: Database, actor: Actor):
    with session.begin():
        registration = record(session, db.Report, report_id)
        if registration.status in ISSUED_STATUSES and finalization.issued_snapshot(session, report_id, allow_missing=True):
            raise ClinicalError(409, "authorized_snapshot_required")
        record(session, db.ReportDraft, report_id)
        audit(session, actor, "report.export", "report", report_id, report=report_id,
              details={"operation": "browser_print_requested"})
    return Response(status_code=204)


@router.put("/reports/{report_id}/status", dependencies=[guard('draft.edit', 'report_id')])
def change_report_status(report_id: UUID, command: ChangeReportStatus, session: Database, actor: Actor,
                         principal: Annotated[Principal, Depends(authenticated)]):
    return drafts.change_report_status(session, report_id, command, actor, principal)


@router.post("/reports/{report_id}/finalize", dependencies=[guard("report.authorize", "report_id")])
def finalize_report(report_id: UUID, command: FinalizeReport, request: Request, session: Database, actor: Actor):
    from .api_accounts import require_fresh_authentication

    require_fresh_authentication(request)
    return finalization.finalize(session, report_id, command, actor, laboratory(request))


@router.get("/reports/{report_id}/finalized", dependencies=[guard("report.read", "report_id")])
def finalized_report(report_id: UUID, session: Database, actor: Actor, intent: Literal["preview", "export"] | None = None):
    version, authorization = finalization.issued_snapshot(session, report_id)
    result = finalization.version_document(session, version, authorization)
    if intent:
        audit(session, actor, "report.preview" if intent == "preview" else "report.export",
              "report_version", version.id, report=report_id,
              details={"operation": "authorized_preview" if intent == "preview" else "browser_print_requested",
                       "version_id": version.id})
        session.commit()
    return result


@router.post("/reports/{report_id}/revisions", status_code=201, dependencies=[guard("report.authorize", "report_id")])
def start_revision(report_id: UUID, command: StartRevision, session: Database, actor: Actor):
    return finalization.start_revision(session, report_id, command, actor)


@router.delete("/reports/{report_id}/revisions", status_code=204, dependencies=[guard("report.authorize", "report_id")])
def discard_revision(report_id: UUID, command: DraftAccess, session: Database, actor: Actor):
    finalization.discard_revision(session, report_id, command, actor)
    return Response(status_code=204)


@router.get("/reports/{report_id}/revisions/canonical-review", dependencies=[guard("report.authorize", "report_id")])
def revision_canonical_review(report_id: UUID, request: Request, session: Database):
    review, _, _ = finalization.canonical_revision_metadata(session, report_id, laboratory(request))
    return review


@router.post("/reports/{report_id}/revisions/canonical-review", dependencies=[guard("report.authorize", "report_id")])
def apply_revision_canonical_review(report_id: UUID, command: ApplyRevisionMetadata, request: Request, session: Database, actor: Actor):
    return finalization.apply_canonical_revision_metadata(session, report_id, command, actor, laboratory(request))


@router.get("/reports/{report_id}/revision-followup", dependencies=[guard("report.authorize", "report_id")])
def revision_followup(report_id: UUID, session: Database):
    return finalization.revision_followup(session, report_id)


@router.post("/reports/{report_id}/revision-notifications", status_code=204, dependencies=[guard("report.authorize", "report_id")])
def record_notification(report_id: UUID, command: RevisionNotification, session: Database, actor: Actor):
    finalization.record_followup(session, report_id, command, actor)
    return Response(status_code=204)


@router.post("/reports/{report_id}/resolve-urgent-concern", status_code=204, dependencies=[guard("report.authorize", "report_id")])
def resolve_urgent_concern(report_id: UUID, command: ResolveUrgentConcern, session: Database, actor: Actor):
    finalization.record_followup(session, report_id, command, actor, resolve=True)
    return Response(status_code=204)


@router.post("/reports/{report_id}/draft", status_code=201, dependencies=[guard('draft.edit', 'report_id')])
def create_draft(report_id: UUID, token: LeaseToken, session: Database, actor: Actor):
    return drafts.create_draft(session, report_id, actor, token.lease_id)


@router.put("/reports/{report_id}/draft", dependencies=[guard('draft.edit', 'report_id')])
def save_draft(report_id: UUID, command: SavePersistentDraft, session: Database, actor: Actor):
    return drafts.save_draft(session, report_id, command, actor)


@router.delete("/reports/{report_id}/draft", status_code=204, dependencies=[guard('draft.edit', 'report_id')])
def discard_draft(report_id: UUID, command: DraftAccess, session: Database, actor: Actor):
    drafts.discard_draft(session, report_id, command, actor)
    return Response(status_code=204)


@router.post("/reports/{report_id}/draft/specimens", dependencies=[guard('draft.edit', 'report_id')])
def promote_specimen(report_id: UUID, command: PromoteSpecimen, session: Database, actor: Actor, request: Request):
    return drafts.promote_specimen(session, report_id, command, actor, laboratory(request))


@router.post("/reports/{report_id}/draft/specimens/{specimen_id}/reset", dependencies=[guard('draft.edit', 'report_id')])
def reset_specimen(report_id: UUID, specimen_id: UUID, command: DraftAccess, session: Database, actor: Actor):
    return drafts.reset_specimen(session, report_id, specimen_id, command, actor)


@router.post("/reports/{report_id}/draft/diagnosis-review/acknowledge", dependencies=[guard('draft.edit', 'report_id')])
def acknowledge_diagnosis_review(report_id: UUID, command: DraftAccess, session: Database, actor: Actor):
    return drafts.acknowledge_diagnosis_review(session, report_id, command, actor)


@router.get("/reports/{report_id}/draft/contributions/{contribution_id}/template", dependencies=[guard('template.use', 'report_id')])
def contribution_definition(report_id: UUID, contribution_id: UUID, session: Database):
    return drafts.archived_definition(session, report_id, contribution_id)

@router.get("/pathologists", dependencies=[guard(("case.assign", "case.handover"))])
def pathologists(session: Database):
    return assignment.eligible_pathologists(session)


@router.put("/cases/{case_id}/assignment", dependencies=[guard(("case.assign", "case.handover"), "case_id")])
def assign_case(case_id: UUID, command: CaseAssignment, session: Database, actor: Actor):
    return assignment.assign(session, case_id, command, actor)


@router.get("/reports/{report_id}/administrative-lease", dependencies=[guard("lease.force", "report_id")])
def inspect_lease(report_id: UUID, session: Database):
    lease = session.get(db.EditingLock, report_id)
    return {"lease_id": lease.lease_id, "expires_at": lease.expires_at} if lease else None


@router.post("/reports/{report_id}/administrative-lease/release", status_code=204,
             dependencies=[guard("lease.force", "report_id")])
def force_release(report_id: UUID, command: ForcedLeaseRelease, session: Database, actor: Actor):
    assignment.force_release(session, report_id, command, actor)
    return Response(status_code=204)


@router.get("/issued-reports", dependencies=[guard("issued.read")])
def issued_reports(session: Database, principal: Annotated[Principal, Depends(authenticated)], limit: int = Query(25, ge=1, le=100), offset: int = Query(0, ge=0)):
    version, authorization = db.ReportVersion, db.ReportVersionAuthorization
    rows = session.execute(select(version.id, version.report_id, version.report_date, authorization.issued_at)
        .join(db.IssuedReportAccess).join(authorization, authorization.report_version_id == version.id)
        .join(db.Case, db.Case.id == version.case_id).join(db.Patient)
        .where(db.IssuedReportAccess.user_id == principal.id, version.sealed_at.is_not(None),
               authorization.issued_at.is_not(None), db.Patient.laboratory_id == OPERATING_LAB)
        .order_by(authorization.issued_at.desc(), version.id).limit(limit).offset(offset))
    return [dict(row._mapping) for row in rows]
