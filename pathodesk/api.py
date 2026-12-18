"""Stateless HTTP access to PathoDesk's existing report and template logic."""

import re
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from pydantic import Field, StrictStr

from .interoperability.fhir.r4.api import mount_fhir
from .__main__ import build_example_report
from .api_database import database_error, database_lifespan, database_readiness
from .authorization import can_edit, guard, require_declared_policy
from .audit import audit
from .authentication import Principal, authenticated, router as authentication_router
from .api_persistent import Database, router as persistent_router
from .api_workspace import router as workspace_router
from .api_administration import router as administration_router
from .api_accounts import router as accounts_router
from .api_audit import router as audit_router
from .api_laboratory import router as laboratory_router
from .api_demo import disabled_templates, router as demo_router
from . import clinical_drafts, db_models as db
from .clinical_repository import ClinicalError, record
from .db_runtime import DatabaseFailure
from .drafts import RecordedLabel, ReportDraft
from .issuing_authorities import IssuingAuthority, issuing_authorities, require_configured_authorities
from .models import Label, PathologyReport, RecordModel
from .patients import (
    CreateReport, PatientMatches, PatientSession, PatientSummary, RegisterPatient, RegisteredPatient,
    ReportSummary, SaveReport, SessionConflict, SessionIdentifierConflict, SessionMissing, StoredReport, UpdatePatient,
)
from .reporting import render_report
from .templates import OutputMode, SpecimenName, Template, TemplateSection, generate_text, load_templates

DECIMAL_INPUT = re.compile(r"[+-]?(?:[0-9]{1,32}(?:\.[0-9]{0,32})?|\.[0-9]{1,32})")


app = FastAPI(title="PathoDesk local API", lifespan=database_lifespan, docs_url=None, redoc_url=None, openapi_url=None)
clinical = APIRouter(dependencies=[Depends(authenticated)])
app.add_exception_handler(DatabaseFailure, database_error)
app.add_api_route("/api/health/ready", database_readiness, methods=["GET"])
library = load_templates()


@app.middleware("http")
async def protect_api_responses(request: Request, call_next):
    response = await call_next(request)
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
    return response


def temporary_repository(request: Request, principal=Depends(authenticated)) -> PatientSession:
    workspace = getattr(request.app.state, "temporary", None)
    if workspace is None:
        raise HTTPException(503, "Start the dedicated temporary workspace to use temporary records.")
    return workspace.repository(principal.id)


Temporary = Annotated[PatientSession, Depends(temporary_repository)]


@app.get("/api/health/live")
def liveness() -> dict[str, str]:
    return {"status": "available"}


@app.exception_handler(SessionMissing)
def missing_record(_: Request, error: SessionMissing) -> JSONResponse:
    return JSONResponse(status_code=404, content={"detail": error.args[0]})


@app.exception_handler(SessionConflict)
def record_conflict(_: Request, error: SessionConflict) -> JSONResponse:
    detail = str(error)
    if isinstance(error, PatientMatches):
        detail = {"code": "potential_duplicates", "matches": [item.model_dump(mode="json") for item in error.matches]}
    elif isinstance(error, SessionIdentifierConflict):
        detail = {"code": "identifier_already_registered", "patient_id": str(error.patient_id)}
    return JSONResponse(status_code=409, content={"detail": detail})


@app.exception_handler(ClinicalError)
def clinical_error(_: Request, error: ClinicalError) -> JSONResponse:
    return JSONResponse(status_code=error.status, content=jsonable_encoder({"detail": error.detail}))


clinical.add_api_route("/api/issuing-authorities", issuing_authorities, methods=["GET"],
                  response_model=tuple[IssuingAuthority, ...], dependencies=[guard("patient.read")])


def specimen_catalog(templates: dict[str, Template]) -> list[SpecimenName]:
    names: dict[str, SpecimenName] = {}
    for template in templates.values():
        for entry in template.applicability.specimen_names:
            key = entry.name.casefold()
            if names.setdefault(key, entry) != entry:
                raise ValueError(f"inconsistent specimen catalog entry: {entry.name}")
    return [names[key] for key in sorted(names)]


@clinical.get("/api/specimen-names", dependencies=[guard(('template.use', 'case.prepare'))])
def list_specimen_names(request: Request) -> list[SpecimenName]:
    excluded = disabled_templates(request)
    return specimen_catalog({key: template for key, template in library.items() if key not in excluded})


class TemplateRequest(RecordModel):
    template_version: RecordedLabel
    template_specimen_name: Label | None = None
    section: TemplateSection
    specimen_type: Label | None = None
    anatomical_source: Label | None = None
    mode: OutputMode | None = None
    selections: dict[str, object] = Field(default_factory=dict)


def _template(template_id: str, request: Request) -> Template:
    if template_id not in library or template_id in disabled_templates(request):
        raise HTTPException(404, "Template was not found.")
    return library[template_id]


def _decimal(value: object) -> object:
    if isinstance(value, str):
        if not DECIMAL_INPUT.fullmatch(value):
            raise ValueError("enter a plain decimal number with up to 32 digits on each side")
        return Decimal(value)
    return value


def _render_template(template: Template, request: TemplateRequest) -> str:
    if request.template_version != template.version:
        raise HTTPException(409, "The requested template version is unavailable. Reopen the template to check its version.")
    if request.section != template.section:
        raise HTTPException(422, "This template does not apply to the requested report section.")
    if (request.specimen_type is None) != (request.anatomical_source is None):
        raise HTTPException(422, "Provide both specimen type and anatomical source for legacy applicability.")
    if request.template_specimen_name is not None:
        entry = next((entry for entry in template.applicability.specimen_names
                      if entry.name == request.template_specimen_name), None)
        applies = entry is not None
        if entry is not None and request.specimen_type is not None and (
            (entry.specimen_type, entry.anatomical_source) != (request.specimen_type, request.anatomical_source)
        ):
            raise HTTPException(422, "Legacy specimen metadata does not match the confirmed specimen name.")
    else:
        applies = request.specimen_type and request.anatomical_source and template.applies_to(
            request.specimen_type, request.anatomical_source
        )
    if not applies:
        raise HTTPException(422, "This template does not apply to the selected specimen.")
    values = dict(request.selections)
    for element in template.elements:
        if element.id not in values:
            continue
        value = values[element.id]
        try:
            if element.kind == "decimal":
                values[element.id] = _decimal(value)
            elif element.kind == "range" and isinstance(value, list):
                values[element.id] = [_decimal(part) for part in value]
        except ValueError as exc:
            raise HTTPException(422, f"{element.label}: {exc}") from exc
    try:
        return generate_text(template, values, mode=request.mode)
    except ValueError as exc:
        message = str(exc)
        field, separator, detail = message.partition(": ")
        label = next((element.label for element in template.elements if element.id == field), None)
        raise HTTPException(422, f"{label}: {detail}" if label and separator else message) from exc


@clinical.get("/api/templates", dependencies=[guard('template.use')])
def list_templates(
    request: Request,
    section: str | None = None,
    template_specimen_name: str | None = Query(default=None, min_length=1),
    specimen_type: str | None = Query(default=None, min_length=1),
    anatomical_source: str | None = Query(default=None, min_length=1),
) -> list[dict]:
    if (specimen_type is None) != (anatomical_source is None):
        raise HTTPException(422, "Provide both specimen type and anatomical source to filter templates.")
    excluded = disabled_templates(request)
    return [
        template.model_dump(mode="json", exclude={"elements", "narrative"})
        for template in library.values()
        if template.id not in excluded and (section is None or template.section == section)
        and (template.applies_to_name(template_specimen_name) if template_specimen_name is not None else
             specimen_type is None or template.applies_to(specimen_type, anatomical_source))
    ]


@clinical.get("/api/templates/{template_id}", dependencies=[guard('template.use')])
def template_definition(template_id: str, request: Request) -> Template:
    return _template(template_id, request)


@clinical.post("/api/templates/{template_id}/validate", dependencies=[guard('template.use')])
def validate_template(template_id: str, request: TemplateRequest, http: Request) -> dict[str, bool]:
    _render_template(_template(template_id, http), request)
    return {"valid": True}


@clinical.post("/api/templates/{template_id}/generate", dependencies=[guard('template.use')])
def generate_template(template_id: str, request: TemplateRequest, http: Request) -> dict[str, str]:
    return {"text": _render_template(_template(template_id, http), request)}


@clinical.post("/api/reports/drafts", status_code=201, dependencies=[guard('temporary.use')])
def create_draft(request: CreateReport, session: Temporary) -> StoredReport:
    return session.create_report(request)


@clinical.post("/api/patients", status_code=201, dependencies=[guard('temporary.use')])
def register_patient(request: RegisterPatient, session: Temporary) -> RegisteredPatient:
    require_configured_authorities(request.external_identifiers)
    return session.register(request)


@clinical.get("/api/temporary/status", dependencies=[guard('temporary.use')])
def temporary_status(session: Temporary) -> dict[str, bool]:
    return {"available": True}


@clinical.get("/api/patients", dependencies=[guard('temporary.use')])
def search_patients(session: Temporary, q: str = "") -> list[PatientSummary]:
    return session.search(q)


@clinical.get("/api/patients/{patient_id}", dependencies=[guard('temporary.use')])
def get_patient(patient_id: UUID, session: Temporary) -> RegisteredPatient:
    return session.patient(patient_id)


@clinical.put("/api/patients/{patient_id}", dependencies=[guard('temporary.use')])
def update_patient(patient_id: UUID, request: UpdatePatient, session: Temporary) -> RegisteredPatient:
    current = session.patient(patient_id).external_identifiers
    require_configured_authorities(tuple(item for item in request.external_identifiers if item not in current))
    return session.update_patient(patient_id, request)


@clinical.get("/api/patients/{patient_id}/reports", dependencies=[guard('temporary.use')])
def patient_reports(patient_id: UUID, session: Temporary) -> list[ReportSummary]:
    return session.reports(patient_id)


@clinical.get("/api/reports/drafts/{report_id}", dependencies=[guard('temporary.use')])
def get_draft(report_id: UUID, session: Temporary) -> StoredReport:
    return session.report(report_id)


@clinical.put("/api/reports/drafts/{report_id}", dependencies=[guard('temporary.use')])
def save_draft(report_id: UUID, request: SaveReport, session: Temporary) -> StoredReport:
    return session.save_report(report_id, request)


@clinical.post("/api/reports/drafts/validate", dependencies=[guard('temporary.use')])
def validate_draft(draft: ReportDraft) -> ReportDraft:
    return draft


@clinical.get("/api/reports/example", dependencies=[guard('temporary.use')])
def example_report() -> PathologyReport:
    data = build_example_report().model_dump()
    catalog = {(entry.specimen_type, entry.anatomical_source): entry.name
               for entry in specimen_catalog(library) if entry.specimen_type and entry.anatomical_source}
    for case in data["patient"]["cases"]:
        for specimen in case["specimens"]:
            name = catalog.get((specimen["specimen_type"], specimen["anatomical_source"]))
            if name:
                specimen.update(specimen_name=name, template_specimen_name=name)
    return PathologyReport.model_validate(data)


@clinical.post("/api/reports/example", status_code=201, dependencies=[guard('temporary.use')])
def open_example(session: Temporary) -> StoredReport:
    report = example_report()
    patient = report.patient.model_dump(exclude={"cases"})
    case = report.case.model_dump(exclude={"specimens"})
    findings = {item.specimen_id: item for item in report.specimen_findings}
    specimens = []
    for specimen in report.case.specimens:
        sections = findings[specimen.id].model_dump(exclude={"specimen_id"}) if specimen.id in findings else {}
        specimens.append({**specimen.model_dump(), "specimen_name": specimen.specimen_name or "",
                          "sections": {key: value or "" for key, value in sections.items()}})
    draft = ReportDraft.model_validate({
        "id": report.id, "patient": patient, "case": {**case, "specimens": specimens},
        "reporting_pathologist": report.reporting_pathologist, "is_example": True,
        "sections": {"diagnosis": report.diagnosis or "", "clinical_information": report.clinical_information or "",
                     "comments": report.comments or ""},
    })
    return session.example(draft)


class ValidatedReport(RecordModel):
    valid: Literal[True] = True
    report: PathologyReport


def canonical_report(report: PathologyReport, session: PatientSession) -> PathologyReport:
    try:
        draft = session.report(report.id).draft
    except SessionMissing:
        # Standalone validation and rendering of legacy synthetic snapshots.
        return report
    if (report.patient.id, report.case_id) != (draft.patient.id, draft.case.id):
        raise SessionConflict("A report cannot be reassigned to another patient or case.")
    patient = {**draft.patient.model_dump(), "cases": [report.case.model_dump()]}
    return PathologyReport.model_validate({**report.model_dump(), "patient": patient})


@clinical.post("/api/reports/validate", dependencies=[guard('temporary.use')])
def validate_report(report: PathologyReport, session: Temporary) -> ValidatedReport:
    return ValidatedReport(report=canonical_report(report, session))


@clinical.post("/api/reports/preview", dependencies=[guard('temporary.use')])
def preview_report(report: PathologyReport, session: Temporary) -> dict[str, str]:
    return {"text": render_report(canonical_report(report, session))}


@persistent_router.post("/reports/{report_id}/draft/contributions/{contribution_id}/template/generate",
                        dependencies=[guard("template.use", "report_id")])
def generate_archived_template(report_id: UUID, contribution_id: UUID, request: TemplateRequest, database: Database):
    template = Template.model_validate(clinical_drafts.archived_definition(database, report_id, contribution_id))
    return {"text": _render_template(template, request)}


class DraftPreviewReport(PathologyReport):
    reporting_pathologist: StrictStr = ""


class ValidatedDraftPreview(RecordModel):
    valid: Literal[True] = True
    report: DraftPreviewReport
    supplementary_findings: StrictStr = ""
    carried_findings: list[dict] = Field(default_factory=list)


@persistent_router.post("/reports/{report_id}/preview", dependencies=[guard("report.read", "report_id")])
def validate_persistent_preview(
    report_id: UUID, report: DraftPreviewReport, database: Database,
    principal: Annotated[Principal, Depends(authenticated)],
) -> ValidatedDraftPreview:
    registration = record(database, db.Report, report_id)
    from .report_lifecycle import ISSUED_STATUSES, REVISION_STATUSES

    if registration.status in ISSUED_STATUSES:
        from .clinical_finalization import issued_snapshot

        if issued_snapshot(database, report_id, allow_missing=True):
            raise ClinicalError(409, "authorized_snapshot_required")
    stored = record(database, db.ReportDraft, report_id)
    current = clinical_drafts.draft_details(database, registration, stored)["draft"]
    if (report.id, report.patient.id, report.case_id) != (report_id, current.patient.id, current.case.id):
        raise ClinicalError(409, "invalid_draft_ownership")
    if registration.status in REVISION_STATUSES:
        registered_case, registered_specimens = current.case, current.case.specimens
    else:
        registered_case, _, registered_specimens = clinical_drafts._canonical(database, registration)
    registered_ids = {item.id for item in registered_specimens}
    if tuple(item.id for item in report.case.specimens if item.id in registered_ids) != tuple(
        item.id for item in registered_specimens
    ):
        raise ClinicalError(409, "registered_specimens_changed")
    canonical = {item.id: item for item in current.case.specimens if item.id in registered_ids}
    for item in report.case.specimens:
        if item.id in canonical:
            expected = canonical[item.id].model_dump(exclude={"sections", "expanded_findings", "findings_review_required"})
            if item.model_dump() != expected:
                raise ClinicalError(409, "canonical_specimen_changed")
        elif database.get(db.Specimen, item.id) is not None:
            raise ClinicalError(409, "invalid_specimen_ownership")
    case = report.case.model_dump()
    for key in ("accession_number", "requesting_physician", "requesting_service", "date_received"):
        case[key] = getattr(registered_case, key)
    values = report.model_dump()
    lease = database.get(db.EditingLock, report_id)
    if (registration.status in REVISION_STATUSES or registration.status not in clinical_drafts.WORKING_STATUSES
            or not can_edit(registration, principal.id, principal.permissions)
            or lease is None or lease.user_id != principal.id or lease.expires_at <= clinical_drafts._now(database)):
        # Read-only users can preview the saved draft, even with a custom client.
        case["specimens"] = [item.model_dump(exclude={"sections", "expanded_findings", "findings_review_required"})
                             for item in current.case.specimens]
        values.update(current.sections.model_dump())
        values.update(report_date=current.report_date, specimen_findings=[
            {"specimen_id": item.id, **item.sections.model_dump()} for item in current.case.specimens
        ])
    patient = {**current.patient.model_dump(), "cases": [case]}
    result = ValidatedDraftPreview(supplementary_findings=current.supplementary_findings,
        carried_findings=[item.model_dump() for item in current.carried_findings if item.removal_reason is None],
        report=DraftPreviewReport.model_validate({
        **values, "patient": patient, "signature": None, "finalized_at": None,
        "reporting_pathologist": current.reporting_pathologist, "pathologist_title": current.pathologist_title,
    }))
    audit(database, principal.id, "report.preview", "report", report_id, report=report_id)
    database.commit()
    return result


require_declared_policy(clinical)
require_declared_policy(persistent_router)

app.include_router(authentication_router)
app.include_router(clinical)
app.include_router(persistent_router)
app.include_router(workspace_router)
app.include_router(administration_router)
app.include_router(accounts_router)
app.include_router(audit_router)
app.include_router(laboratory_router)
app.include_router(demo_router)

mount_fhir(app)
