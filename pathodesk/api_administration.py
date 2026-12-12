"""Read-only account directory for authorized laboratory administrators."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel
from sqlalchemy import or_, select, func
from sqlalchemy.orm import aliased

from . import db_models as db
from .api_persistent import Database, PersistentRoute
from .authentication import Principal, authenticated
from .authorization import guard
from .clinical_repository import ClinicalError
from .permissions import OPERATING_LAB, ROLE_DEFAULTS

router = APIRouter(prefix="/api/administration", route_class=PersistentRoute)
PRIVILEGED = ("Administrator", "Development Superadmin")


class AccountSummary(BaseModel):
    id: UUID
    first_name: str
    last_name: str
    email: str | None
    professional_title: str | None
    organization_id: UUID | None
    modified_at: datetime
    active: bool
    suspended: bool
    credential_state: Literal["invitation", "recovery"] | None
    roles: list[str]


class DevelopmentOverview(BaseModel):
    patients: int
    cases: int
    specimens: int
    reports: int
    maintenance: bool = False


@router.get("/development", response_model=DevelopmentOverview, dependencies=[guard("account.directory")])
def development_overview(request: Request, session: Database, principal: Principal = Depends(authenticated)):
    from .api_demo import demo_configuration

    if "Development Superadmin" not in principal.roles:
        raise ClinicalError(403, "permission_denied")
    patients = select(func.count(db.Patient.id)).where(db.Patient.laboratory_id == OPERATING_LAB)
    cases = select(func.count(db.Case.id)).join(db.Patient).where(db.Patient.laboratory_id == OPERATING_LAB)
    specimens = (select(func.count(db.Specimen.id)).join(db.Case).join(db.Patient)
                 .where(db.Patient.laboratory_id == OPERATING_LAB))
    reports = (select(func.count(db.Report.id)).join(db.Case).join(db.Patient)
               .where(db.Patient.laboratory_id == OPERATING_LAB))
    counts = session.execute(select(*(statement.scalar_subquery() for statement in (
        patients, cases, specimens, reports,
    )))).one()
    return DevelopmentOverview(patients=counts[0], cases=counts[1], specimens=counts[2], reports=counts[3],
                               maintenance=demo_configuration(request) and "demo.manage" in principal.permissions)


@router.get("/users", response_model=list[AccountSummary], dependencies=[guard("account.directory")])
def users(session: Database, principal: Principal = Depends(authenticated),
          name: str = Query("", max_length=200), role: str | None = Query(None, max_length=100),
          status: Literal["active", "inactive", "suspended", "invitation", "recovery"] | None = None,
          offset: int = Query(0, ge=0), limit: int = Query(30, ge=1, le=100)):
    membership = aliased(db.UserRole)
    assigned_role = aliased(db.Role)
    assigned = (select(assigned_role.name).join(membership, membership.role_id == assigned_role.id)
                .where(membership.user_id == db.User.id))
    statement = select(db.User).where(
        db.User.laboratory_id == OPERATING_LAB, db.User.synthetic_access.is_(True),
        db.User.oidc_subject.is_not(None),
    )
    if "Development Superadmin" not in principal.roles:
        statement = statement.where(~assigned.where(assigned_role.name.in_(PRIVILEGED)).exists())
    if status in {"active", "inactive"}:
        statement = statement.where(db.User.is_active.is_(status == "active"))
    elif status == "suspended":
        statement = statement.where(db.User.deactivated_at.is_not(None))
    elif status is not None:
        statement = statement.where(db.User.credential_state == status)
    if role is not None:
        statement = statement.where(assigned.where(
            assigned_role.name == role, assigned_role.name.in_(tuple(ROLE_DEFAULTS)),
        ).exists())
    for term in name.lower().split():
        statement = statement.where(or_(
            func.lower(db.User.first_name).contains(term, autoescape=True),
            func.lower(db.User.last_name).contains(term, autoescape=True),
        ))
    accounts = session.scalars(statement.order_by(db.User.last_name, db.User.first_name, db.User.id)
                               .offset(offset).limit(limit)).all()
    memberships = dict.fromkeys((account.id for account in accounts))
    for user_id, role_name in session.execute(
        select(db.UserRole.user_id, db.Role.name).join(db.Role)
        .where(db.UserRole.user_id.in_(memberships), db.Role.is_active.is_(True)).order_by(db.Role.name)
    ):
        memberships[user_id] = [*(memberships[user_id] or []), role_name]
    return [
        AccountSummary(id=user.id, first_name=user.first_name, last_name=user.last_name, email=user.email,
                       professional_title=user.professional_title, organization_id=user.organization_id,
                       modified_at=user.modified_at, active=user.is_active, roles=memberships[user.id] or [],
                       suspended=user.deactivated_at is not None, credential_state=user.credential_state)
        for user in accounts
    ]
