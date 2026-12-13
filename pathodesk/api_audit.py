"""Scoped event retrieval for the future history interface."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import AwareDatetime
from sqlalchemy import and_, or_, select

from . import db_models as db
from .api_persistent import Database, PersistentRoute
from .audit import ADMINISTRATIVE_ACTIONS, CLINICAL_ACTIONS
from .authentication import Principal, authenticated
from .authorization import guard
from .clinical_repository import ClinicalError, fields
from .permissions import OPERATING_LAB

router = APIRouter(prefix="/api/audit", route_class=PersistentRoute)
ADMINISTRATIVE_DETAILS = frozenset("""
development_only operation reason previous_roles roles counts enabled template_key fields result seed patients cases templates
""".split())
DIRECTORY_FIELDS = frozenset("""
name affiliated_institution street_address address_line_2 postal_code city region country telephone fax email
website director is_active given_name family_name professional_title organization_id
""".split())


class EventFilters:
    def __init__(
        self, patient_id: UUID | None = None, report_id: UUID | None = None,
        resource_id: UUID | None = None, actor_id: UUID | None = None,
        resource_type: str | None = Query(None, max_length=80),
        action: str | None = Query(None, max_length=100), outcome: str | None = Query(None, max_length=30),
        since: AwareDatetime | None = None, until: AwareDatetime | None = None,
        limit: int = Query(25, ge=1, le=100), offset: int = Query(0, ge=0, le=10000),
    ):
        self.values = {"patient_id": patient_id, "report_id": report_id, "resource_id": resource_id,
                       "actor_id": actor_id, "resource_type": resource_type, "action": action, "outcome": outcome}
        self.since, self.until = since, until
        self.limit, self.offset = limit, offset


def query_events(session, query, filters):
    event = db.AuditEvent
    for key, value in filters.values.items():
        if value is not None:
            query = query.where(getattr(event, key) == value)
    if filters.since is not None:
        query = query.where(event.occurred_at >= filters.since)
    if filters.until is not None:
        query = query.where(event.occurred_at <= filters.until)
    return [fields(row) for row in session.scalars(
        query.order_by(event.occurred_at.desc(), event.id.desc()).limit(filters.limit).offset(filters.offset)
    )]


@router.get("/clinical", dependencies=[guard("audit.clinical")])
def clinical_events(session: Database, filters: Annotated[EventFilters, Depends()],
                    principal: Annotated[Principal, Depends(authenticated)]):
    if not {"patient.read", "report.read"} <= principal.permissions:
        raise ClinicalError(403, "permission_denied")
    event = db.AuditEvent
    patients = select(db.Patient.id).where(db.Patient.laboratory_id == OPERATING_LAB)
    reports = select(db.Report.id).join(db.Case).where(db.Case.patient_id.in_(patients))
    query = select(event).where(event.action.in_(CLINICAL_ACTIONS), or_(
        and_(event.report_id.in_(reports), or_(event.patient_id.is_(None), event.patient_id.in_(patients))),
        and_(event.report_id.is_(None), event.patient_id.in_(patients)),
    ))
    return query_events(session, query, filters)


@router.get("/administrative", dependencies=[guard("audit.administrative")])
def administrative_events(session: Database, filters: Annotated[EventFilters, Depends()]):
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
    return results
