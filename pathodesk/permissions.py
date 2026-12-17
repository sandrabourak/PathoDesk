"""Phase 9.2 permission catalogue for the synthetic operating laboratory."""

import os
from uuid import UUID

OPERATING_LAB = UUID("76b734b7-97d8-4357-9011-764510daa2e4")
PATIENTS = ("patient.read", "patient.register", "patient.correct")
ACCESSION = ("case.read", "case.register", "case.prepare", "case.assign")
PATHOLOGY = ("report.read", "draft.edit", "template.use", "case.handover", "temporary.use")
LAB_ADMINISTRATION = ("laboratory.read", "laboratory.manage", "referral.read", "referral.manage")
REFERRAL_ENTRY = ("referral.read", "referral.create")
ROLE_DEFAULTS = {
    "Development Superadmin": (*PATIENTS, *ACCESSION, *PATHOLOGY, "draft.override", "lease.force", "issued.read",
                               "account.directory", "account.manage", "account.manage_administrators", "demo.manage",
                               *LAB_ADMINISTRATION, "referral.create", "audit.clinical", "audit.administrative"),
    "Administrator": ("case.read", "case.assign", "lease.force", "account.directory", "account.manage",
                      *LAB_ADMINISTRATION, "audit.administrative"),
    "Accessioning Staff": (*PATIENTS, *ACCESSION, *REFERRAL_ENTRY),
    "Pathologist": (*PATIENTS, "case.read", "case.register", "case.prepare", *PATHOLOGY, *REFERRAL_ENTRY,
                    "audit.clinical", "report.authorize"),
    "External Clinician": ("issued.read",),
}
PERMISSIONS = frozenset(code for grants in ROLE_DEFAULTS.values() for code in grants)
DEVELOPMENT_SUPERADMIN = "Development Superadmin"


def development_override_id():
    value = os.environ.get("PATHODESK_DEVELOPMENT_SUPERADMIN_ID")
    if not value:
        return None
    if os.environ.get("PATHODESK_ENVIRONMENT") != "development":
        raise ValueError("The Superadmin override requires PATHODESK_ENVIRONMENT=development")
    return UUID(value)


def has_development_override(user_id, roles):
    return DEVELOPMENT_SUPERADMIN in roles and user_id == development_override_id()


def active_roles(session, user_id):
    from sqlalchemy import select
    from . import db_models as db

    return tuple(session.scalars(select(db.Role.name).join(db.UserRole).where(
        db.UserRole.user_id == user_id, db.Role.is_active.is_(True),
        db.Role.name.in_(ROLE_DEFAULTS),
    ).order_by(db.Role.name)))


def effective_permissions(session, user_id, roles=None, *, allow_development_override=True):
    if allow_development_override and development_override_id() == user_id and has_development_override(
        user_id, active_roles(session, user_id) if roles is None else roles,
    ):
        return PERMISSIONS
    return frozenset(session.scalars(assigned_permission_codes(user_id)))


def assigned_permission_codes(user_id):
    """Database permission projection, reusable in a single authorization statement."""
    from sqlalchemy import select
    from . import db_models as db

    return (
        select(db.Permission.code).join(db.RolePermission).join(db.Role).join(db.UserRole)
        .where(db.UserRole.user_id == user_id, db.Role.is_active.is_(True),
               db.Role.name.in_(tuple(ROLE_DEFAULTS)), db.Permission.code.in_(PERMISSIONS))
    )
