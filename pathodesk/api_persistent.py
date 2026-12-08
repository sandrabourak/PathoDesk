"""Local synthetic-only transport for PostgreSQL clinical operations."""

import os
from ipaddress import ip_address
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from fastapi.routing import APIRoute
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import clinical_cases as cases, clinical_drafts as drafts, clinical_patients as patients, db_models as db
from .api_database import get_database_runtime, get_database_session
from .clinical_commands import (
    CorrectCase, CorrectPatient, CorrectSpecimen, DirectRegisterSpecimen, DraftAccess, PromoteSpecimen,
    RegisterCase, RegisterPersistentPatient, SavePersistentDraft, SpecimenOrder,
)
from .clinical_repository import ClinicalError, case_specimens, fields, record, report_for_case
from .db_integrity import current_issued_version
from .drafts import CalendarDate
from .issuing_authorities import require_configured_authorities
from .models import RecordModel


DEV_ACTOR = "pathodesk-step11-development"


class PersistentRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def route(request):
            try:
                return await handler(request)
            except ClinicalError as error:
                return JSONResponse(status_code=error.status, content=jsonable_encoder({"detail": error.detail}))
            except (RequestValidationError, ValidationError) as error:
                issues = [{"code": item["type"], "path": item["loc"]} for item in error.errors()]
                return JSONResponse(status_code=422, content={"detail": {"code": "invalid_request", "issues": issues}})

        return route


def development_actor(request: Request, session: Annotated[Session, Depends(get_database_session)]) -> UUID:
    try:
        local = request.client is not None and ip_address(request.client.host).is_loopback
    except ValueError:
        local = False
    configured = os.environ.get("PATHODESK_PERSISTENT_DEV_ACTOR_ID")
    if not local or not configured:
        raise ClinicalError(403, "persistent_development_access_disabled")
    try:
        actor_id = UUID(configured)
    except ValueError:
        raise ClinicalError(503, "persistent_development_actor_unavailable") from None
    get_database_runtime(request).verify_ready()
    with session.begin():
        actor = session.get(db.User, actor_id)
        if actor is None or not actor.is_active or actor.username != DEV_ACTOR:
            raise ClinicalError(503, "persistent_development_actor_unavailable")
    return actor_id


router = APIRouter(prefix="/api/persistent", route_class=PersistentRoute, dependencies=[Depends(development_actor)])
Database = Annotated[Session, Depends(get_database_session)]
Actor = Annotated[UUID, Depends(development_actor)]


def laboratory(request):
    return get_database_runtime(request).settings.lab_timezone


class LeaseToken(RecordModel):
    lease_id: UUID


@router.get("/organizations")
def organizations(session: Database, limit: int = Query(25, ge=1, le=100), offset: int = Query(0, ge=0)):
    return [fields(row) for row in session.scalars(
        select(db.Organization).where(db.Organization.is_active)
        .order_by(db.Organization.name, db.Organization.id).limit(limit).offset(offset)
    )]


@router.post("/patients", status_code=201)
def register_patient(command: RegisterPersistentPatient, session: Database, actor: Actor, request: Request):
    require_configured_authorities(command.external_identifiers)
    with session.begin():
        today = cases.local_date(session, laboratory(request))
    return patients.register_patient(session, command, actor, today)


@router.get("/patients")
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


@router.get("/patients/by-identifier")
def patient_by_identifier(system: str, value: str, session: Database):
    return patients.find_identifier(session, system, value)


@router.get("/patients/{patient_id}")
def patient_details(patient_id: UUID, session: Database):
    return patients.patient_details(session, record(session, db.Patient, patient_id))


@router.patch("/patients/{patient_id}")
def correct_patient(patient_id: UUID, command: CorrectPatient, session: Database, actor: Actor, request: Request):
    require_configured_authorities(command.add_identifiers)
    with session.begin():
        today = cases.local_date(session, laboratory(request))
    return patients.correct_patient(session, patient_id, command, actor, today)


@router.get("/patients/{patient_id}/cases")
def patient_cases(patient_id: UUID, session: Database, limit: int = Query(25, ge=1, le=100), offset: int = Query(0, ge=0)):
    record(session, db.Patient, patient_id)
    return [cases.case_details(session, case) for case in session.scalars(
        select(db.Case).where(db.Case.patient_id == patient_id)
        .order_by(db.Case.created_at.desc(), db.Case.id).limit(limit).offset(offset)
    )]


@router.post("/patients/{patient_id}/cases", status_code=201)
def register_case(patient_id: UUID, command: RegisterCase, session: Database, actor: Actor, request: Request):
    return cases.register_case(session, patient_id, command, actor, laboratory(request))


@router.get("/cases")
def search_cases(accession: str, session: Database, exact: bool = False, limit: int = Query(25, ge=1, le=100)):
    criterion = db.Case.accession_number == accession if exact else db.Case.accession_number.contains(accession, autoescape=True)
    return [cases.case_details(session, case) for case in session.scalars(
        select(db.Case).where(criterion).order_by(db.Case.accession_number).limit(limit)
    )]


@router.get("/cases/{case_id}")
def case_details(case_id: UUID, session: Database):
    return cases.case_details(session, record(session, db.Case, case_id))


@router.put("/cases/{case_id}")
def correct_case(case_id: UUID, command: CorrectCase, session: Database, actor: Actor, request: Request):
    return drafts.correct_case(session, case_id, command, actor, laboratory(request))


@router.get("/cases/{case_id}/specimens")
def specimens(case_id: UUID, session: Database):
    record(session, db.Case, case_id)
    return [fields(row) for row in case_specimens(session, case_id)]


@router.post("/cases/{case_id}/specimens", status_code=201)
def register_specimen(case_id: UUID, command: DirectRegisterSpecimen, session: Database, actor: Actor, request: Request):
    return drafts.register_specimen(session, case_id, command, actor, laboratory(request))


@router.get("/specimens/{specimen_id}")
def specimen(specimen_id: UUID, session: Database):
    return fields(record(session, db.Specimen, specimen_id))


@router.get("/specimens/{specimen_id}/chronology-exceptions")
def specimen_chronology_exceptions(specimen_id: UUID, session: Database,
                                  limit: int = Query(25, ge=1, le=100), offset: int = Query(0, ge=0)):
    return cases.specimen_chronology_exceptions(session, specimen_id, limit, offset)


@router.put("/cases/{case_id}/specimens/{specimen_id}")
def correct_specimen(case_id: UUID, specimen_id: UUID, command: CorrectSpecimen,
                     session: Database, actor: Actor, request: Request):
    return drafts.correct_specimen(session, case_id, specimen_id, command, actor, laboratory(request))


@router.put("/cases/{case_id}/specimen-order")
def reorder_specimens(case_id: UUID, command: SpecimenOrder, session: Database, actor: Actor):
    return drafts.reorder_specimens(session, case_id, command, actor)


def _report_metadata(session, report):
    working = session.get(db.ReportDraft, report.id)
    latest = session.scalar(select(db.ReportVersion.id).where(db.ReportVersion.report_id == report.id)
                            .order_by(db.ReportVersion.version_number.desc()).limit(1))
    return {**fields(report), "working_revision": working.revision if working else None,
            "latest_completed_version_id": latest, "current_issued_version_id": session.scalar(current_issued_version(report.id))}


@router.get("/patients/{patient_id}/reports")
def patient_reports(patient_id: UUID, session: Database, limit: int = Query(25, ge=1, le=100), offset: int = Query(0, ge=0)):
    record(session, db.Patient, patient_id)
    return [_report_metadata(session, row) for row in session.scalars(
        select(db.Report).join(db.Case).where(db.Case.patient_id == patient_id)
        .order_by(db.Report.created_at.desc(), db.Report.id).limit(limit).offset(offset)
    )]


@router.get("/cases/{case_id}/report")
def case_report(case_id: UUID, session: Database):
    return _report_metadata(session, report_for_case(session, case_id))


@router.get("/reports/{report_id}")
def report_metadata(report_id: UUID, session: Database):
    return _report_metadata(session, record(session, db.Report, report_id))


@router.get("/reports/{report_id}/versions")
def versions(report_id: UUID, session: Database, limit: int = Query(25, ge=1, le=100), offset: int = Query(0, ge=0)):
    record(session, db.Report, report_id)
    return [fields(row) for row in session.scalars(
        select(db.ReportVersion).where(db.ReportVersion.report_id == report_id)
        .order_by(db.ReportVersion.version_number.desc()).limit(limit).offset(offset)
    )]


@router.get("/reports/{report_id}/versions/{version_id}")
def historical_version(report_id: UUID, version_id: UUID, session: Database):
    row = record(session, db.ReportVersion, version_id)
    if row.report_id != report_id:
        raise ClinicalError(404, "record_not_found")
    authorization = session.get(db.ReportVersionAuthorization, version_id)
    findings = session.scalars(select(db.SpecimenFindings).where(db.SpecimenFindings.report_version_id == version_id)
                               .order_by(db.SpecimenFindings.position, db.SpecimenFindings.id))
    return {"version": fields(row), "specimen_findings": [fields(item) for item in findings],
            "authorization": fields(authorization) if authorization else None}


@router.post("/reports/{report_id}/lease", status_code=201)
def acquire_lease(report_id: UUID, session: Database, actor: Actor):
    return drafts.acquire_lease(session, report_id, actor)


@router.put("/reports/{report_id}/lease")
def renew_lease(report_id: UUID, token: LeaseToken, session: Database, actor: Actor):
    return drafts.renew_lease(session, report_id, actor, token.lease_id)


@router.delete("/reports/{report_id}/lease", status_code=204)
def release_lease(report_id: UUID, token: LeaseToken, session: Database, actor: Actor):
    drafts.release_lease(session, report_id, actor, token.lease_id)
    return Response(status_code=204)


@router.get("/reports/{report_id}/draft")
def draft_details(report_id: UUID, session: Database):
    return drafts.draft_details(session, record(session, db.Report, report_id), record(session, db.ReportDraft, report_id))


@router.post("/reports/{report_id}/draft", status_code=201)
def create_draft(report_id: UUID, token: LeaseToken, session: Database, actor: Actor):
    return drafts.create_draft(session, report_id, actor, token.lease_id)


@router.put("/reports/{report_id}/draft")
def save_draft(report_id: UUID, command: SavePersistentDraft, session: Database, actor: Actor):
    return drafts.save_draft(session, report_id, command, actor)


@router.delete("/reports/{report_id}/draft", status_code=204)
def discard_draft(report_id: UUID, command: DraftAccess, session: Database, actor: Actor):
    drafts.discard_draft(session, report_id, command, actor)
    return Response(status_code=204)


@router.post("/reports/{report_id}/draft/specimens")
def promote_specimen(report_id: UUID, command: PromoteSpecimen, session: Database, actor: Actor, request: Request):
    return drafts.promote_specimen(session, report_id, command, actor, laboratory(request))


@router.post("/reports/{report_id}/draft/specimens/{specimen_id}/reset")
def reset_specimen(report_id: UUID, specimen_id: UUID, command: DraftAccess, session: Database, actor: Actor):
    return drafts.reset_specimen(session, report_id, specimen_id, command, actor)


@router.post("/reports/{report_id}/draft/diagnosis-review/acknowledge")
def acknowledge_diagnosis_review(report_id: UUID, command: DraftAccess, session: Database, actor: Actor):
    return drafts.acknowledge_diagnosis_review(session, report_id, command, actor)


@router.get("/reports/{report_id}/draft/contributions/{contribution_id}/template")
def contribution_definition(report_id: UUID, contribution_id: UUID, session: Database):
    return drafts.archived_definition(session, report_id, contribution_id)
