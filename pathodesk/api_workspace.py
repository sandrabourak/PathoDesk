"""User-owned workspace settings and bounded report history."""

from datetime import date, datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, StrictBool
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import aggregate_order_by, insert

from . import db_models as db
from .api_persistent import Database, PersistentRoute
from .authentication import Principal, authenticated
from .authorization import guard
from .clinical_repository import ClinicalError
from .patients import LAB_SYSTEM
from .permissions import OPERATING_LAB

router = APIRouter(prefix="/api/workspace", route_class=PersistentRoute)
READING_SIZE = Literal["compact", "comfortable", "large", "extra-large"]
APPEARANCE = Literal["hematoxylin-light", "hematoxylin-dark", "hematoxylin-system",
                     "eosin-light", "eosin-dark", "eosin-system"]
HISTORY_LIMIT = 20


class Preferences(BaseModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True)
    reading_size: READING_SIZE = "comfortable"
    appearance: APPEARANCE = "hematoxylin-light"
    sidebar_expanded: StrictBool = True


class RecentEntry(BaseModel):
    id: UUID
    openedAt: int
    accession: str
    patientId: UUID
    patient: str
    laboratory: str
    birth: date | str
    specimens: list[str]
    received: date | None
    status: str
    modified: datetime
    pathologist: str | None
    assigned_pathologist_id: UUID | None
    assigned_pathologist_name: str | None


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
    return Preferences.model_validate(row) if row else Preferences()


@router.put("/preferences", response_model=Preferences)
def save_preferences(command: Preferences, session: Database, principal: Principal = Depends(authenticated)):
    fields = command.model_dump(exclude_unset=True)
    if not fields:
        return get_preferences(session, principal)
    with session.begin():
        # A concurrent write can change other fields while this statement waits for the row.
        statement = insert(db.WorkspacePreferences).values(user_id=principal.id, **fields)
        row = session.execute(statement.on_conflict_do_update(
            index_elements=["user_id"], set_=fields,
        ).returning(db.WorkspacePreferences)).scalar_one()
        preference = Preferences.model_validate(row)
    return preference


@router.get("/recent", response_model=list[RecentEntry], dependencies=[guard("report.read")])
def recent(session: Database, principal: Principal = Depends(authenticated)):
    if not {"case.read", "patient.read"} <= principal.permissions:
        raise ClinicalError(403, "permission_denied")
    specimens = (select(func.array_agg(aggregate_order_by(
        db.Specimen.specimen_name, db.Specimen.position, db.Specimen.id,
    ))).where(db.Specimen.case_id == db.Case.id).correlate(db.Case).scalar_subquery())
    laboratory = (select(db.PatientIdentifier.value).where(
        db.PatientIdentifier.patient_id == db.Patient.id, db.PatientIdentifier.system == LAB_SYSTEM,
    ).order_by(db.PatientIdentifier.created_at, db.PatientIdentifier.id).limit(1).correlate(db.Patient).scalar_subquery())
    rows = session.execute(select(
        db.RecentReport.report_id, db.RecentReport.opened_at, db.Case.accession_number, db.Patient.id,
        db.Patient.first_name, db.Patient.middle_names, db.Patient.last_name, laboratory, db.Patient.birth_date,
        specimens, db.Case.date_received, db.Report.status, func.coalesce(db.ReportDraft.modified_at, db.Report.modified_at),
        db.ReportDraft.payload["draft"]["reporting_pathologist"].astext,
        db.Report.assigned_pathologist_id, func.concat_ws(" ", db.User.first_name, db.User.last_name),
    )
        .join(db.Report, db.Report.id == db.RecentReport.report_id)
        .join(db.Case, db.Case.id == db.Report.case_id)
        .join(db.Patient, db.Patient.id == db.Case.patient_id)
        .outerjoin(db.ReportDraft, db.ReportDraft.report_id == db.Report.id)
        .outerjoin(db.User, db.User.id == db.Report.assigned_pathologist_id)
        .where(db.RecentReport.user_id == principal.id, db.Patient.laboratory_id == OPERATING_LAB)
        .order_by(*recent_order()).limit(HISTORY_LIMIT))
    return [RecentEntry(
        id=report_id, openedAt=int(opened_at.timestamp() * 1000), accession=accession, patientId=patient_id,
        patient=" ".join(filter(None, (first, middle, last))), laboratory=lab or "", birth=birth or "",
        specimens=[name for name in (names or []) if name], received=received, status=status,
        modified=modified, pathologist=pathologist, assigned_pathologist_id=assignee,
        assigned_pathologist_name=assignee_name if assignee else None,
    ) for report_id, opened_at, accession, patient_id, first, middle, last, lab, birth, names, received, status, modified,
          pathologist, assignee, assignee_name in rows]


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
