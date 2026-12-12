"""User-owned workspace settings and bounded report history."""

from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert

from . import db_models as db
from .api_persistent import Database, PersistentRoute
from .authentication import Principal, authenticated
from .authorization import guard
from .permissions import OPERATING_LAB

router = APIRouter(prefix="/api/workspace", route_class=PersistentRoute)
READING_SIZE = Literal["compact", "comfortable", "large", "extra-large"]
HISTORY_LIMIT = 20


class Preferences(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reading_size: READING_SIZE = "comfortable"


class RecentEntry(BaseModel):
    id: UUID
    openedAt: int


def lock_history(session, user_id):
    # A stable per-user row serializes recording and clearing even for empty histories.
    session.execute(insert(db.WorkspacePreferences).values(user_id=user_id).on_conflict_do_nothing())
    session.scalar(select(db.WorkspacePreferences.user_id).where(
        db.WorkspacePreferences.user_id == user_id,
    ).with_for_update())


def recent_order():
    return db.RecentReport.opened_at.desc(), db.RecentReport.report_id.desc()


@router.get("/preferences", response_model=Preferences)
def get_preferences(session: Database, principal: Principal = Depends(authenticated)):
    row = session.get(db.WorkspacePreferences, principal.id)
    return Preferences(reading_size=row.reading_size) if row else Preferences()


@router.put("/preferences", response_model=Preferences)
def save_preferences(command: Preferences, session: Database, principal: Principal = Depends(authenticated)):
    with session.begin():
        session.execute(insert(db.WorkspacePreferences).values(
            user_id=principal.id, reading_size=command.reading_size,
        ).on_conflict_do_update(index_elements=["user_id"], set_={"reading_size": command.reading_size}))
    return command


@router.get("/recent", response_model=list[RecentEntry], dependencies=[guard("report.read")])
def recent(session: Database, principal: Principal = Depends(authenticated)):
    rows = session.execute(select(db.RecentReport.report_id, db.RecentReport.opened_at)
        .join(db.Report, db.Report.id == db.RecentReport.report_id)
        .join(db.Case, db.Case.id == db.Report.case_id)
        .join(db.Patient, db.Patient.id == db.Case.patient_id)
        .where(db.RecentReport.user_id == principal.id, db.Patient.laboratory_id == OPERATING_LAB)
        .order_by(*recent_order()).limit(HISTORY_LIMIT))
    return [RecentEntry(id=report_id, openedAt=int(opened_at.timestamp() * 1000)) for report_id, opened_at in rows]


@router.put("/recent/{report_id}", status_code=204, dependencies=[guard("report.read", "report_id")])
def record_recent(report_id: UUID, session: Database, principal: Principal = Depends(authenticated)):
    with session.begin():
        lock_history(session, principal.id)
        session.execute(insert(db.RecentReport).values(
            user_id=principal.id, report_id=report_id, opened_at=func.clock_timestamp(),
        ).on_conflict_do_update(index_elements=["user_id", "report_id"], set_={"opened_at": func.clock_timestamp()}))
        older = (select(db.RecentReport.report_id).where(db.RecentReport.user_id == principal.id)
                 .order_by(*recent_order()).offset(HISTORY_LIMIT))
        session.execute(delete(db.RecentReport).where(
            db.RecentReport.user_id == principal.id, db.RecentReport.report_id.in_(older),
        ))


@router.delete("/recent", status_code=204)
def clear_recent(session: Database, principal: Principal = Depends(authenticated)):
    with session.begin():
        lock_history(session, principal.id)
        session.execute(delete(db.RecentReport).where(db.RecentReport.user_id == principal.id))
