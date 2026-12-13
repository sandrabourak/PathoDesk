"""Administrative identity operations and controlled one-time account activation."""

from datetime import datetime, timedelta, timezone
from hashlib import sha256
import logging
from secrets import token_urlsafe
from time import time
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, ConfigDict, Field, SecretStr, StringConstraints
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert

from . import db_models as db
from .api_database import get_database_runtime
from .api_persistent import Database, PersistentRoute
from .authentication import Principal, authenticated, configured
from .authorization import guard, live_permissions
from .clinical_repository import ClinicalError, audit
from .db_runtime import DatabaseFailure
from .keycloak_administration import KeycloakAdministration
from .permissions import OPERATING_LAB, ROLE_DEFAULTS

log = logging.getLogger("uvicorn.error").getChild("pathodesk.account_administration")


class AccountRoute(PersistentRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def route(request):
            response = await handler(request)
            actor = getattr(request.state, "verified_administrator", None)
            if response.status_code == 502 and actor is not None:
                try:
                    from starlette.concurrency import run_in_threadpool

                    await run_in_threadpool(record_provider_failure, request, actor, self.name)
                except DatabaseFailure:
                    log.warning("Account operation failed and its audit record could not be written")
            return response

        return route


def record_provider_failure(request, actor, action):
    with get_database_runtime(request).transaction() as session:
        audit(session, actor, "account.provider_failure", "user", actor,
              details={"operation": action}, outcome="failure")


router = APIRouter(prefix="/api/administration", route_class=AccountRoute)
ADMIN_ROLE = "Administrator"
SUPERADMIN_ROLE = "Development Superadmin"
ACCOUNT_LOCK = 1847653192
MANAGE = "account.manage"
MANAGE_PRIVILEGED = "account.manage_administrators"
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class AccountDetails(BaseModel):
    model_config = ConfigDict(extra="forbid")
    first_name: Name
    last_name: Name
    email: Annotated[str, StringConstraints(strip_whitespace=True, max_length=254,
                                           pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$")]
    professional_title: Name | None = None
    organization_id: UUID | None = None
    roles: list[Name] = Field(min_length=1, max_length=4)


class Invitation(AccountDetails):
    invitation_id: UUID


class AccountEdit(AccountDetails):
    expected_modified_at: datetime


class VerifiedAction(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
    identity_verified: bool


class Recovery(VerifiedAction):
    reset_mfa: bool = False


class Activation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: Annotated[SecretStr, Field(min_length=43, max_length=43)]
    password: Annotated[SecretStr, Field(min_length=12, max_length=256)]


def lock_accounts(session):
    session.execute(select(func.pg_advisory_xact_lock(ACCOUNT_LOCK)))


def require_fresh_authentication(request):
    auth_time = getattr(request.state, "auth_time", None)
    if type(auth_time) not in (int, float) or not 0 <= time() - auth_time <= 300:
        raise ClinicalError(403, "fresh_authentication_required")


def administrative_context(request, session, principal, *, fresh=True):
    lock_accounts(session)
    permissions = live_permissions(session, principal.id)
    actor = session.get(db.User, principal.id)
    generation = actor.session_generation
    if MANAGE not in permissions or generation != principal.session_generation:
        raise ClinicalError(403, "permission_denied")
    if fresh:
        require_fresh_authentication(request)
    request.state.verified_administrator = principal.id
    return permissions


def account_roles(session, user_id):
    return set(session.scalars(select(db.Role.name).join(db.UserRole).where(db.UserRole.user_id == user_id)))


def target_account(session, principal, permissions, user_id):
    user = session.get(db.User, user_id)
    if not user or not user.synthetic_access or user.laboratory_id != OPERATING_LAB or not user.oidc_subject:
        raise ClinicalError(404, "record_not_found")
    roles = account_roles(session, user_id)
    if (user_id == principal.id or SUPERADMIN_ROLE in roles
            or ADMIN_ROLE in roles and MANAGE_PRIVILEGED not in permissions):
        raise ClinicalError(403, "permission_denied")
    return user, roles


def validate_details(session, command, permissions, user_id):
    roles = set(command.roles)
    if (not roles <= ROLE_DEFAULTS.keys() or SUPERADMIN_ROLE in roles
            or ADMIN_ROLE in roles and MANAGE_PRIVILEGED not in permissions):
        raise ClinicalError(403, "role_assignment_denied")
    role_ids = list(session.scalars(select(db.Role.id).where(db.Role.name.in_(roles), db.Role.is_active.is_(True))))
    if len(role_ids) != len(roles):
        raise ClinicalError(409, "role_unavailable")
    if command.organization_id and session.get(db.Organization, command.organization_id) is None:
        raise ClinicalError(422, "organization_unavailable")
    duplicate = session.scalar(select(db.User.id).where(
        db.User.laboratory_id == OPERATING_LAB, func.lower(db.User.email) == command.email.lower(),
        db.User.id != user_id,
    ).limit(1))
    if duplicate is not None:
        raise ClinicalError(409, "account_email_in_use")
    return role_ids


def preserve_administrator(session, user, roles):
    if user.is_active and ADMIN_ROLE in roles and not session.scalar(select(db.User.id)
        .join(db.UserRole).join(db.Role)
        .where(db.User.id != user.id, db.User.is_active.is_(True), db.User.synthetic_access.is_(True),
               db.User.laboratory_id == OPERATING_LAB, db.User.oidc_subject.is_not(None),
               db.Role.name == ADMIN_ROLE, db.Role.is_active.is_(True)).limit(1)):
        raise ClinicalError(409, "last_administrator")


def apply_roles(session, user_id, role_ids, actor_id):
    session.execute(delete(db.UserRole).where(db.UserRole.user_id == user_id, db.UserRole.role_id.not_in(role_ids)))
    for role_id in role_ids:
        session.execute(insert(db.UserRole).values(
            user_id=user_id, role_id=role_id, assigned_by=actor_id,
        ).on_conflict_do_nothing())


def provider_for(request, user=None):
    provider = KeycloakAdministration(configured(request).settings)
    if user is not None:
        if user.oidc_issuer != provider.issuer:
            raise ClinicalError(409, "unsupported_provider_identity")
        provider.require_managed(user.oidc_subject, user.id)
    return provider


def profile(command):
    return {"firstName": command.first_name, "lastName": command.last_name, "email": command.email}


def challenge(session, user, request):
    token = token_urlsafe(32)
    digest = sha256(token.encode()).digest()
    expires = datetime.now(timezone.utc) + timedelta(minutes=30)
    session.execute(insert(db.AccountActivation).values(
        user_id=user.id, digest=digest, expires_at=expires,
    ).on_conflict_do_update(index_elements=["user_id"], set_={"digest": digest, "expires_at": expires}))
    return JSONResponse({"activation_code": token, "expires_at": expires.isoformat(), "username": user.username,
                         "recipient": f"{user.first_name} {user.last_name}", "roles": sorted(account_roles(session, user.id)),
                         "activation_url": configured(request).settings.origin + "/activate",
                         "suspended": user.deactivated_at is not None},
                        headers={"Cache-Control": "no-store"})


@router.post("/invitations", dependencies=[guard(MANAGE)])
def invite(command: Invitation, request: Request, session: Database, principal: Principal = Depends(authenticated)):
    with session.begin():
        permissions = administrative_context(request, session, principal)
        role_ids = validate_details(session, command, permissions, command.invitation_id)
        existing = session.get(db.User, command.invitation_id)
        if existing:
            user, roles = target_account(session, principal, permissions, command.invitation_id)
            if (user.credential_state != "invitation" or user.deactivated_at is not None or user.email != command.email
                    or roles != set(command.roles) or user.username != f"pathodesk-{command.invitation_id.hex}"):
                raise ClinicalError(409, "invitation_conflict")
        else:
            provider = provider_for(request)
            username = f"pathodesk-{command.invitation_id.hex}"
            subject = provider.provision(username, command.invitation_id, profile(command))
            user = db.User(id=command.invitation_id, username=username, oidc_issuer=provider.issuer, oidc_subject=subject,
                           laboratory_id=OPERATING_LAB, synthetic_access=True, is_active=False, credential_state="invitation",
                           **command.model_dump(exclude={"invitation_id", "roles"}))
            session.add(user)
            session.flush()
            apply_roles(session, user.id, role_ids, principal.id)
        response = challenge(session, user, request)
        audit(session, principal.id, "account.invited", "user", user.id)
    return response


@router.put("/users/{user_id}", status_code=204, dependencies=[guard(MANAGE)])
def edit(user_id: UUID, command: AccountEdit, request: Request, session: Database,
         principal: Principal = Depends(authenticated)):
    with session.begin():
        permissions = administrative_context(request, session, principal, fresh=False)
        user, previous_roles = target_account(session, principal, permissions, user_id)
        if user.modified_at != command.expected_modified_at:
            raise ClinicalError(409, "account_changed")
        role_ids = validate_details(session, command, permissions, user_id)
        values = command.model_dump(exclude={"expected_modified_at", "roles"})
        changed_fields = sorted(field for field, value in values.items() if getattr(user, field) != value)
        if not changed_fields and previous_roles == set(command.roles):
            return
        if previous_roles != set(command.roles) or user.email != command.email:
            require_fresh_authentication(request)
        if ADMIN_ROLE not in command.roles:
            preserve_administrator(session, user, previous_roles)
        provider_for(request, user).update(user.oidc_subject, **profile(command))
        for field, value in values.items():
            setattr(user, field, value)
        apply_roles(session, user_id, role_ids, principal.id)
        user.modified_at = func.clock_timestamp()
        audit(session, principal.id, "account.edited", "user", user.id,
              details={"fields": changed_fields, "previous_roles": sorted(previous_roles), "roles": sorted(set(command.roles))})


@router.post("/users/{user_id}/status/{active}", status_code=204, dependencies=[guard(MANAGE)])
def status(user_id: UUID, active: bool, command: VerifiedAction, request: Request, session: Database,
           principal: Principal = Depends(authenticated)):
    with session.begin():
        permissions = administrative_context(request, session, principal)
        user, roles = target_account(session, principal, permissions, user_id)
        if not command.identity_verified:
            raise ClinicalError(422, "identity_verification_required")
        suspended = user.deactivated_at is not None
        if suspended == (not active):
            if active and not user.is_active:
                raise ClinicalError(409, "activation_required")
            return
        if not active:
            preserve_administrator(session, user, roles)
        provider = provider_for(request, user)
        enabled = active and user.credential_state is None
        provider.update(user.oidc_subject, enabled=enabled)
        if not active:
            provider.revoke(user.oidc_subject)
        user.is_active = enabled
        user.session_generation += 1
        user.modified_at = func.clock_timestamp()
        user.deactivated_at = None if active else func.clock_timestamp()
        audit(session, principal.id, "account.reactivated" if active else "account.deactivated", "user", user.id,
              details={"reason": command.reason})


@router.post("/users/{user_id}/recovery", dependencies=[guard(MANAGE)])
def recover(user_id: UUID, command: Recovery, request: Request, session: Database,
            principal: Principal = Depends(authenticated)):
    with session.begin():
        permissions = administrative_context(request, session, principal)
        user, roles = target_account(session, principal, permissions, user_id)
        if not command.identity_verified:
            raise ClinicalError(422, "identity_verification_required")
        if command.reset_mfa and user.credential_state == "invitation":
            raise ClinicalError(409, "activation_required")
        preserve_administrator(session, user, roles)
        provider = provider_for(request, user)
        provider.update(user.oidc_subject, enabled=False)
        provider.revoke(user.oidc_subject)
        if command.reset_mfa:
            provider.remove_otp(user.oidc_subject)
        user.is_active = False
        user.session_generation += 1
        user.modified_at = func.clock_timestamp()
        if user.credential_state != "invitation":
            user.credential_state = "recovery"
        response = challenge(session, user, request)
        audit(session, principal.id, "account.mfa_reset" if command.reset_mfa else "account.recovery_started",
              "user", user.id, details={"reason": command.reason})
    return response


@router.post("/activate", status_code=204)
def activate(command: Activation, request: Request):
    auth = configured(request)
    if request.headers.get("origin") != auth.settings.origin:
        raise ClinicalError(403, "permission_denied")
    digest = sha256(command.token.get_secret_value().encode()).digest()
    with get_database_runtime(request).transaction() as session:
        lock_accounts(session)
        activation = session.scalar(select(db.AccountActivation).where(
            db.AccountActivation.digest == digest, db.AccountActivation.expires_at > func.clock_timestamp(),
        ))
        if activation is None:
            raise ClinicalError(404, "activation_unavailable")
        user = session.get(db.User, activation.user_id)
        if user.is_active or user.credential_state is None or not user.synthetic_access or user.laboratory_id != OPERATING_LAB:
            raise ClinicalError(404, "activation_unavailable")
        provider = provider_for(request, user)
        provider.password(user.oidc_subject, command.password.get_secret_value())
        enabled = user.deactivated_at is None
        provider.update(user.oidc_subject, enabled=enabled)
        session.delete(activation)
        user.is_active = enabled
        user.credential_state = None
        user.session_generation += 1
        user.modified_at = func.clock_timestamp()
        audit(session, user.id, "account.activated", "user", user.id)
    return JSONResponse({"can_sign_in": enabled}, headers={"Cache-Control": "no-store"}) if not enabled else Response(status_code=204)
