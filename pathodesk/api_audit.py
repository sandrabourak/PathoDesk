"""Read-only, laboratory-scoped audit retrieval."""

from copy import deepcopy
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from pydantic import AwareDatetime
from sqlalchemy import and_, or_, select, tuple_

from . import db_models as db
from .api_persistent import Database, PersistentRoute, laboratory
from .audit import ADMINISTRATIVE_ACTIONS, CLINICAL_ACTIONS, CONTEXT_FIELDS, fhir_clinical_associations
from .authentication import Principal, authenticated
from .authorization import guard
from .clinical_repository import ClinicalError, fields
from .permissions import OPERATING_LAB

router = APIRouter(prefix="/api/audit", route_class=PersistentRoute)
ADMINISTRATIVE_DETAILS = frozenset("""
development_only operation reason previous_roles roles counts enabled template_key fields result seed patients cases templates
integration_label grant_id grant_kind changed
""".split())
DIRECTORY_FIELDS = frozenset("""
name affiliated_institution street_address address_line_2 postal_code city region country telephone fax email
website director is_active given_name family_name professional_title organization_id
""".split())
HISTORY_ACTIONS = {
    "clinical": frozenset("patient.correct case.correct case.assign specimen.register specimen.correct specimen.reorder draft.create draft.save draft.discard draft.reset_specimen draft.acknowledge_diagnosis_review draft.restore".split()),
    "authorization": frozenset("report.status_change report.revision_start report.finalize report.sign report.amend report.addendum report.authorize report.issue".split()),
    "access": frozenset("patient.access case.access report.access report.preview report.export fhir.exchange fhir.integration_manage fhir.security fhir.search_empty auth.login auth.login_failed auth.logout auth.access_denied".split()),
    "communication": frozenset({"report.notification_attempt", "report.urgent_concern_resolved"}),
}


class EventFilters:
    def __init__(
        self, patient_id: UUID | None = None, report_id: UUID | None = None,
        resource_id: UUID | None = None, actor_id: UUID | None = None,
        resource_type: str | None = Query(None, max_length=80),
        action: str | None = Query(None, max_length=100), outcome: str | None = Query(None, max_length=30),
        since: AwareDatetime | None = None, until: AwareDatetime | None = None,
        limit: int = Query(25, ge=1, le=100), offset: int = Query(0, ge=0, le=10000),
        pagination: Literal["cursor"] | None = None,
        cursor: str | None = Query(None, max_length=100),
        category: Literal["clinical", "authorization", "access", "communication"] | None = None,
    ):
        self.values = {"patient_id": patient_id, "report_id": report_id, "resource_id": resource_id,
                       "actor_id": actor_id, "resource_type": resource_type, "action": action, "outcome": outcome}
        self.since, self.until = since, until
        self.limit, self.offset = limit, offset
        self.paged = pagination == "cursor" or cursor is not None
        self.category = category
        self.boundary = None
        if cursor:
            try:
                instant, identity = cursor.split("|")
                stamp = datetime.fromisoformat(instant)
                if stamp.utcoffset() is None:
                    raise ValueError
                self.boundary = (stamp, UUID(identity))
            except ValueError:
                raise ClinicalError(422, "invalid_audit_cursor") from None


def query_events(session, query, filters):
    event = db.AuditEvent
    for key, value in filters.values.items():
        if value is not None:
            query = query.where(getattr(event, key) == value)
    if filters.since is not None:
        query = query.where(event.occurred_at >= filters.since)
    if filters.until is not None:
        query = query.where(event.occurred_at <= filters.until)
    if filters.category:
        query = query.where(event.action.in_(HISTORY_ACTIONS[filters.category]))
    if filters.boundary:
        query = query.where(tuple_(event.occurred_at, event.id) < filters.boundary)
    query = query.order_by(event.occurred_at.desc(), event.id.desc())
    query = query.limit(filters.limit + 1) if filters.paged else query.limit(filters.limit).offset(filters.offset)
    results = [fields(row) for row in session.scalars(query)]
    for row in results:
        if isinstance(row["details"], dict) and "verified_grant_target" in row["details"]:
            row["details"] = {key: value for key, value in row["details"].items()
                              if key != "verified_grant_target"}
    return results


def _uuid(value):
    try:
        return UUID(str(value))
    except ValueError:
        return None


def _changes(row):
    detail = row["details"]
    changes = detail.get("changes") if isinstance(detail, dict) else None
    return [change for change in changes if isinstance(change, dict)] if isinstance(changes, list) else []


def _template_contexts(session, page):
    pairs = set()
    for row in page:
        for change in _changes(row):
            if change.get("field") != "template_contribution":
                continue
            for value in (change.get("previous"), change.get("new")):
                if isinstance(value, dict) and isinstance(value.get("template_id"), str) and isinstance(value.get("template_version"), str):
                    pairs.add((value["template_id"], value["template_version"]))
    if not pairs:
        return []
    return session.execute(select(db.Template.template_key, db.TemplateVersion.version, db.TemplateVersion.label, db.TemplateVersion.definition)
        .join(db.TemplateVersion).where(tuple_(db.Template.template_key, db.TemplateVersion.version).in_(pairs))).all()


def history_page(session, request, rows, filters, *, clinical=False):
    if not filters.paged:
        return rows
    page = rows[:filters.limit]
    actors = {row["actor_id"] for row in page if row["actor_type"] == "user" and row["actor_id"]}
    if clinical:
        for row in page:
            detail = row["details"] if isinstance(row["details"], dict) else {}
            row["details"] = {key: deepcopy(value) for key, value in detail.items() if key in CONTEXT_FIELDS}
            if row["action"] == "case.assign":
                actors.update(identity for key in ("from", "to") if (identity := _uuid(detail.get(key))))
    names = {identity: f"{first} {last}".strip() for identity, first, last in session.execute(
        select(db.User.id, db.User.first_name, db.User.last_name).where(
            db.User.id.in_(actors), db.User.laboratory_id == OPERATING_LAB))}
    report_ids = {row["report_id"] for row in page if row["report_id"]}
    accessions = dict(session.execute(select(db.Report.id, db.Case.accession_number)
        .join(db.Case, db.Case.id == db.Report.case_id).where(db.Report.id.in_(report_ids))).all()) if clinical else {}
    version_ids = {}
    specimen_ids = {}
    for row in page:
        actor_type = row["actor_type"]
        row["actor_name_source"] = None
        if actor_type == "integration":
            label = (row["details"] or {}).get("integration_label")
            row["actor_display_name"] = label if isinstance(label, str) else None
            row["actor_name_source"] = "recorded" if row["actor_display_name"] else None
        elif actor_type == "system":
            row["actor_display_name"] = "System"
        else:
            row["actor_display_name"] = names.get(row["actor_id"]) if actor_type == "user" else None
            row["actor_name_source"] = "current_profile" if row["actor_display_name"] else None
        if clinical:
            detail = row["details"] if isinstance(row["details"], dict) else {}
            version_ids[row["id"]] = _uuid(detail.get("version_id") or (
                row["resource_id"] if row["resource_type"] == "report_version" else detail.get("base_version_id")))
            specimen_ids[row["id"]] = _uuid(row["resource_id"]) if row["resource_type"] == "specimen" else None
    versions = {(report, identity): number for report, identity, number in session.execute(
        select(db.ReportVersion.report_id, db.ReportVersion.id, db.ReportVersion.version_number)
        .where(db.ReportVersion.id.in_(set(version_ids.values()) - {None}), db.ReportVersion.report_id.in_(report_ids))
    )} if version_ids else {}
    if clinical:
        changed_specimens = {_uuid(change.get("specimen_id")) for row in page for change in _changes(row)}
        referenced_specimens = (changed_specimens | set(specimen_ids.values())) - {None}
        specimens = {(report, identity): label for report, identity, label in session.execute(
            select(db.Report.id, db.Specimen.id, db.Specimen.identifier)
            .join(db.Specimen, db.Specimen.case_id == db.Report.case_id)
            .where(db.Report.id.in_(report_ids), db.Specimen.id.in_(referenced_specimens)))}
        templates = {(key, version): (label, definition) for key, version, label, definition in _template_contexts(session, page)}
        for row in page:
            report = row["report_id"]
            row["accession_number"] = accessions.get(report)
            row["version_number"] = versions.get((report, version_ids[row["id"]]))
            row["specimen_identifier"] = specimens.get((report, specimen_ids[row["id"]]))
            if row["action"] == "case.assign":
                row["assignment_names"] = {
                    key: names.get(_uuid(row["details"][key]))
                    for key in ("from", "to") if row["details"].get(key)
                }
            row["specimen_identifiers"] = {
                str(identity): label for (owner, identity), label in specimens.items()
                if owner == report and str(identity) in {
                    str(change.get("specimen_id")) for change in _changes(row)
                }
            }
            for change in _changes(row):
                if change.get("field") == "template_contribution":
                    entry = change.get("new") or change.get("previous")
                    if not isinstance(entry, dict):
                        continue
                    template = templates.get((str(entry.get("template_id")), str(entry.get("template_version"))))
                    if template:
                        label, definition = template
                        keys = {key for value in (change.get("previous"), change.get("new"))
                                if isinstance(value, dict) and isinstance(value.get("inputs"), dict)
                                for key in value["inputs"]}
                        change["template_label"] = label
                        change["template_fields"] = {
                            item["id"]: {"label": item.get("label"), "unit": item.get("unit")}
                            for item in definition.get("elements", []) if isinstance(item, dict)
                            and isinstance(item.get("id"), str) and item["id"] in keys
                        }
    next_cursor = f"{page[-1]['occurred_at'].isoformat()}|{page[-1]['id']}" if len(rows) > filters.limit else None
    return {"events": page, "next_cursor": next_cursor, "timezone": str(laboratory(request))}


@router.get("/clinical", dependencies=[guard("audit.clinical")])
def clinical_events(session: Database, request: Request, filters: Annotated[EventFilters, Depends()],
                    principal: Annotated[Principal, Depends(authenticated)]):
    if not {"patient.read", "report.read"} <= principal.permissions:
        raise ClinicalError(403, "permission_denied")
    event = db.AuditEvent
    patients = select(db.Patient.id).where(db.Patient.laboratory_id == OPERATING_LAB)
    reports = select(db.Report.id).join(db.Case).where(db.Case.patient_id.in_(patients))
    if filters.paged and filters.values["report_id"] and session.scalar(reports.where(db.Report.id == filters.values["report_id"])) is None:
        raise ClinicalError(404, "record_not_found")
    query = select(event).where(event.action.in_(CLINICAL_ACTIONS), or_(
        and_(event.report_id.in_(reports), or_(event.patient_id.is_(None), event.patient_id.in_(patients))),
        and_(event.report_id.is_(None), event.patient_id.in_(patients)),
    ))
    query = query.where(or_(event.action != "fhir.exchange", fhir_clinical_associations(event)))
    return history_page(session, request, query_events(session, query, filters), filters, clinical=True)


@router.get("/administrative", dependencies=[guard("audit.administrative")])
def administrative_events(session: Database, request: Request, filters: Annotated[EventFilters, Depends()]):
    event = db.AuditEvent
    actors = select(db.User.id).where(db.User.laboratory_id == OPERATING_LAB)
    query = select(event).where(event.action.in_(ADMINISTRATIVE_ACTIONS),
                              event.patient_id.is_(None), event.report_id.is_(None),
                              or_(event.actor_id.is_(None), event.actor_id.in_(actors)))
    results = query_events(session, query, filters)
    for row in results:
        detail = row["details"] if isinstance(row["details"], dict) else {}
        visible = {key: value for key, value in detail.items() if key in ADMINISTRATIVE_DETAILS}
        if row["action"].startswith(("laboratory.", "referral.")) and isinstance(detail.get("changes"), list):
            visible["changes"] = [
                {key: change.get(key) for key in ("field", "previous", "new")}
                for change in detail["changes"]
                if isinstance(change, dict) and isinstance(change.get("field"), str) and change["field"] in DIRECTORY_FIELDS
            ]
        row["details"] = visible
    return history_page(session, request, results, filters)
