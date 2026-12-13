"""Operating laboratory administration and referral directory corrections."""

from datetime import timedelta
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import APIRouter, Query, Request
from pydantic import AwareDatetime, Field, StrictStr, field_validator
from sqlalchemy import func

from . import db_models as db
from .audit import changes_between
from .api_accounts import require_fresh_authentication
from .api_persistent import Actor, Database, PersistentRoute, laboratory
from .authorization import guard, live_permissions, require_declared_policy
from .clinical_repository import ClinicalError, audit, fields, record
from .permissions import OPERATING_LAB
from .referrals import AddressContact, OrganizationEdit, PhysicianEdit, find_entries


router = APIRouter(prefix="/api/administration", route_class=PersistentRoute)


class LaboratoryEdit(AddressContact):
    name: StrictStr = Field(min_length=1, max_length=240)
    affiliated_institution: StrictStr | None = Field(default=None, max_length=240)
    fax: StrictStr | None = Field(default=None, max_length=80)
    website: StrictStr | None = Field(default=None, max_length=500)
    director: StrictStr | None = Field(default=None, max_length=240)
    expected_modified_at: AwareDatetime

    @field_validator("website")
    @classmethod
    def validate_website(cls, value):
        if value:
            parts = urlsplit(value)
            if (parts.scheme not in {"http", "https"} or not parts.hostname or parts.username is not None
                    or any(character.isspace() for character in value)):
                raise ValueError("Enter an HTTP or HTTPS website")
        return value


def update_entry(session, row, command, actor, resource, action):
    if row.modified_at != command.expected_modified_at:
        raise ClinicalError(409, "stale_directory_metadata", modified_at=row.modified_at)
    changes = {key: value for key, value in command.model_dump(exclude={"expected_modified_at"}).items()
               if getattr(row, key) != value}
    if changes:
        recorded = changes_between({key: getattr(row, key) for key in changes}, changes)
        for key, value in changes.items():
            setattr(row, key, value)
        row.modified_by = actor
        row.modified_at = func.greatest(func.clock_timestamp(), row.modified_at + timedelta(microseconds=1))
        if "is_active" in changes:
            audit(session, actor, "referral.reactivate" if row.is_active else "referral.deactivate", resource, row.id,
                  details={"changes": [change for change in recorded if change["field"] == "is_active"]})
        updated_fields = sorted(set(changes) - {"is_active"})
        if updated_fields:
            audit(session, actor, action, resource, row.id, details={
                "fields": updated_fields, "changes": [change for change in recorded if change["field"] in updated_fields],
            })
        session.flush()
        session.refresh(row)
    return fields(row)


def require_live(session, actor, permission):
    if permission not in live_permissions(session, actor):
        raise ClinicalError(403, "permission_denied")


@router.get("/laboratory", dependencies=[guard("laboratory.read")])
def profile(session: Database):
    return fields(record(session, db.Laboratory, OPERATING_LAB))


@router.put("/laboratory", dependencies=[guard("laboratory.manage")])
def edit_profile(command: LaboratoryEdit, request: Request, session: Database, actor: Actor):
    require_fresh_authentication(request)
    with session.begin():
        require_live(session, actor, "laboratory.manage")
        result = update_entry(session, record(session, db.Laboratory, OPERATING_LAB, lock=True),
                              command, actor, "laboratory", "laboratory.profile_update")
    return result


@router.get("/laboratory/preferences", dependencies=[guard("laboratory.read")])
def preferences(request: Request):
    return {"language": "English", "time_zone": str(laboratory(request)), "date_format": "DD.MM.YYYY",
            "time_format": "24-hour", "timestamp_storage": "UTC", "encoding": "UTF-8"}


@router.get("/referrals/organizations", dependencies=[guard("referral.manage")])
def directory_organizations(session: Database, q: str = Query("", max_length=240),
                            limit: int = Query(25, ge=1, le=100), offset: int = Query(0, ge=0)):
    return [fields(row) for row in find_entries(session, db.Organization, q, limit, offset, manage=True)]


@router.get("/referrals/physicians", dependencies=[guard("referral.manage")])
def directory_physicians(session: Database, q: str = Query("", max_length=240),
                         limit: int = Query(25, ge=1, le=100), offset: int = Query(0, ge=0)):
    return [{**fields(row), "organization_name": session.get(db.Organization, row.organization_id).name
             if row.organization_id else None}
            for row in find_entries(session, db.ReferringPhysician, q, limit, offset, manage=True)]


@router.put("/referrals/organizations/{identity}", dependencies=[guard("referral.manage")])
def edit_organization(identity: UUID, command: OrganizationEdit, session: Database, actor: Actor):
    with session.begin():
        require_live(session, actor, "referral.manage")
        row = record(session, db.Organization, identity, lock=True)
        if not row.referral_eligible:
            raise ClinicalError(404, "record_not_found")
        result = update_entry(session, row, command, actor, "organizations", "referral.correct")
    return result


@router.put("/referrals/physicians/{identity}", dependencies=[guard("referral.manage")])
def edit_physician(identity: UUID, command: PhysicianEdit, session: Database, actor: Actor):
    with session.begin():
        require_live(session, actor, "referral.manage")
        row = record(session, db.ReferringPhysician, identity, lock=True)
        if command.organization_id and command.organization_id != row.organization_id:
            affiliation = record(session, db.Organization, command.organization_id)
            if not affiliation.is_active or not affiliation.referral_eligible:
                raise ClinicalError(422, "referral_unavailable")
        result = update_entry(session, row, command, actor, "referring_physicians", "referral.correct")
    return result


require_declared_policy(router)
