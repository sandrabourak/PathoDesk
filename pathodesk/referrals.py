"""Referral directory contracts and case-transaction resolution."""

import re
from uuid import UUID

from pydantic import AwareDatetime, Field, StrictBool, StrictStr, field_validator
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from . import db_models as db
from .authorization import live_permissions
from .clinical_repository import ClinicalError, audit
from .models import RecordModel


class Contact(RecordModel):
    telephone: StrictStr | None = Field(default=None, max_length=80)
    email: StrictStr | None = Field(default=None, max_length=254)

    @field_validator("*", mode="before")
    @classmethod
    def trim(cls, value):
        return value.strip() or None if isinstance(value, str) else value

    @field_validator("email")
    @classmethod
    def validate_email(cls, value):
        if value and not re.fullmatch(r"[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+", value):
            raise ValueError("Enter a valid contact email address")
        return value


class AddressContact(Contact):
    street_address: StrictStr | None = Field(default=None, max_length=240)
    address_line_2: StrictStr | None = Field(default=None, max_length=240)
    postal_code: StrictStr | None = Field(default=None, max_length=40)
    city: StrictStr | None = Field(default=None, max_length=120)
    region: StrictStr | None = Field(default=None, max_length=120)
    country: StrictStr | None = Field(default=None, max_length=120)


class OrganizationEdit(AddressContact):
    name: StrictStr = Field(min_length=1, max_length=240)
    expected_modified_at: AwareDatetime
    is_active: StrictBool


class PhysicianEdit(Contact):
    name: StrictStr = Field(min_length=1, max_length=240)
    given_name: StrictStr | None = Field(default=None, max_length=240)
    family_name: StrictStr | None = Field(default=None, max_length=240)
    professional_title: StrictStr | None = Field(default=None, max_length=120)
    organization_id: UUID | None = None
    expected_modified_at: AwareDatetime
    is_active: StrictBool


class NewReferral(RecordModel):
    id: UUID
    name: StrictStr = Field(min_length=1, max_length=240)
    distinct: StrictBool = False

    @field_validator("name", mode="before")
    @classmethod
    def trim_name(cls, value):
        return value.strip() if isinstance(value, str) else value


def normalized_name(value):
    return func.lower(func.btrim(func.regexp_replace(func.normalize(value), "[[:space:]]+", " ", "g")))


def find_entries(session, model, name, limit, offset, *, manage=False):
    query = select(model)
    if model is db.Organization:
        query = query.where(model.referral_eligible)
    if not manage:
        query = query.where(model.is_active)
    if name and name.strip():
        query = query.where(func.strpos(normalized_name(model.name), normalized_name(name)) > 0)
    return session.scalars(query.order_by(normalized_name(model.name), model.id).limit(limit).offset(offset))


def resolve_entry(session, model, selected, new, actor, *, current=None, affiliation=None):
    if new is None:
        if selected is None or selected == current:
            return None
        if session.info.get("principal") is not None and "referral.read" not in live_permissions(session, actor):
            raise ClinicalError(403, "permission_denied")
        row = session.get(model, selected, with_for_update={"read": True})
        if not row or not row.is_active:
            raise ClinicalError(422, "referral_unavailable")
        return row
    if selected is not None:
        raise ClinicalError(422, "choose_existing_or_new_referral")
    if session.info.get("principal") is not None and "referral.create" not in live_permissions(session, actor):
        raise ClinicalError(403, "permission_denied")

    # Serialize name resolution per entity kind and affiliation, including retries.
    name = session.scalar(select(normalized_name(new.name)))
    lock_key = f"referral:{model.__tablename__}:{affiliation}:{name}"
    session.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(lock_key, 0))))
    existing = session.get(model, new.id)
    if existing is not None:
        same_name = session.scalar(select(normalized_name(existing.name))) == name
        same_scope = (existing.referral_eligible if model is db.Organization
                      else existing.organization_id == affiliation)
        if not same_name or not same_scope or not existing.is_active:
            raise ClinicalError(409, "referral_creation_conflict")
        return existing
    matches = select(model.id).where(normalized_name(model.name) == name)
    values = {}
    if model is db.Organization:
        matches = matches.where(model.referral_eligible)
        values["referral_eligible"] = True
    else:
        matches = matches.where(model.organization_id == affiliation)
        values["organization_id"] = affiliation
    if not new.distinct and session.scalar(matches.limit(1)):
        raise ClinicalError(409, "matching_referral_exists")
    result = session.scalar(insert(model).values(
        id=new.id, name=new.name, created_by=actor, modified_by=actor, is_active=True, **values,
    ).on_conflict_do_nothing(index_elements=[model.id]).returning(model.id))
    if result is None:
        raise ClinicalError(409, "referral_creation_conflict")
    audit(session, actor, "referral.create", model.__tablename__, result)
    return session.get(model, result)


def case_referrals(session, command, actor, current=None):
    current_org = current.organization_id if current else None
    supplied = command.model_fields_set
    org_id = command.organization_id
    if current and "organization_id" not in supplied and command.new_referring_organization is None:
        org_id = current_org
    org = resolve_entry(session, db.Organization, org_id, command.new_referring_organization, actor, current=current_org)
    org_name = current.referring_organization_name if current and org_id else None
    if org is not None:
        org_name = org.name
    if current and command.referring_organization_name is not None:
        if org is not None or not org_id or org_id != current_org:
            raise ClinicalError(422, "recorded_organization_requires_same_referral")
        org_name = command.referring_organization_name

    current_physician = current.requesting_physician_id if current else None
    physician_id = command.requesting_physician_id
    if current and "requesting_physician_id" not in supplied and command.new_requesting_physician is None:
        physician_id = current_physician
    physician = resolve_entry(session, db.ReferringPhysician, physician_id,
                              command.new_requesting_physician, actor, current=current_physician,
                              affiliation=org.id if org else org_id)
    physician_name = command.requesting_physician
    if physician is not None:
        physician_name = physician.name
    elif current and physician_name is None:
        if physician_id is not None or not supplied.intersection({"requesting_physician_id", "requesting_physician"}):
            physician_name = current.requesting_physician
    if physician_id is not None and physician_name is not None and not physician_name.strip():
        raise ClinicalError(422, "recorded_physician_name_required")
    return {
        "organization_id": org.id if org else org_id,
        "referring_organization_name": org_name,
        "requesting_physician_id": physician.id if physician else physician_id,
        "requesting_physician": physician_name,
    }
