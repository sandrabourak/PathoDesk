"""Phase 9.2 permission catalogue for the synthetic operating laboratory."""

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
                               *LAB_ADMINISTRATION, "referral.create"),
    "Administrator": ("case.read", "case.assign", "lease.force", "account.directory", "account.manage", *LAB_ADMINISTRATION),
    "Accessioning Staff": (*PATIENTS, *ACCESSION, *REFERRAL_ENTRY),
    "Pathologist": (*PATIENTS, "case.read", "case.register", "case.prepare", *PATHOLOGY, *REFERRAL_ENTRY),
    "External Clinician": ("issued.read",),
}
PERMISSIONS = frozenset(code for grants in ROLE_DEFAULTS.values() for code in grants)

def effective_permissions(session, user_id):
    from sqlalchemy import select
    from . import db_models as db

    return frozenset(session.scalars(
        select(db.Permission.code).join(db.RolePermission).join(db.Role).join(db.UserRole)
        .where(db.UserRole.user_id == user_id, db.Role.is_active.is_(True),
               db.Role.name.in_(tuple(ROLE_DEFAULTS)), db.Permission.code.in_(PERMISSIONS))
    ))
