"""HTTP capability checks and laboratory ownership resolution."""

from uuid import UUID

from fastapi import Depends, Request
from sqlalchemy import select

from . import db_models as db
from .api_database import get_database_runtime
from .authentication import authenticated
from .clinical_repository import ClinicalError
from .permissions import OPERATING_LAB, effective_permissions


def check_permission(principal, permission):
    allowed = (permission,) if isinstance(permission, str) else permission
    if not principal.permissions.intersection(allowed):
        raise ClinicalError(403, "permission_denied")


def owned_patient(session, model, identity):
    statement = select(db.Patient)
    if model is db.Patient:
        statement = statement.where(db.Patient.id == identity)
    else:
        statement = statement.join(db.Case, db.Case.patient_id == db.Patient.id)
        if model is db.Case:
            statement = statement.where(db.Case.id == identity)
        elif model is db.Specimen:
            statement = statement.join(db.Specimen).where(db.Specimen.id == identity)
        else:
            statement = statement.join(db.Report).where(db.Report.id == identity)
    return session.scalar(statement.where(db.Patient.laboratory_id == OPERATING_LAB))


RESOURCE = {"patient_id": db.Patient, "case_id": db.Case, "specimen_id": db.Specimen, "report_id": db.Report}


def guard(permission, *resource_ids):
    def authorize(request: Request, principal=Depends(authenticated)):
        request.state.audit_actor = principal.id
        check_permission(principal, permission)
        if resource_ids:
            with get_database_runtime(request).session() as session:
                for key in resource_ids:
                    try:
                        identity = UUID(request.path_params[key])
                    except ValueError:
                        raise ClinicalError(404, "record_not_found") from None
                    if owned_patient(session, RESOURCE[key], identity) is None:
                        request.state.audit_scope_denied = True
                        raise ClinicalError(404, "record_not_found")
    authorize.clinical_policy = True
    return Depends(authorize)


def live_permissions(session, user_id):
    user = session.get(db.User, user_id, populate_existing=True)
    if not user or not user.is_active or not user.synthetic_access or user.laboratory_id != OPERATING_LAB:
        raise ClinicalError(403, "permission_denied")
    return effective_permissions(session, user_id)


def can_edit(report, actor, codes):
    from .report_lifecycle import REVISION_STATUSES

    return "draft.edit" in codes and (report.status not in REVISION_STATUSES or "report.authorize" in codes)


def report_editor(session, report, actor):
    """Recheck editing permission and laboratory ownership under the report lock."""
    if session.info.get("principal") is None:
        return  # Offline synthetic services use an explicit non-HTTP actor.
    if owned_patient(session, db.Report, report.id) is None:
        raise ClinicalError(404, "record_not_found")
    if not can_edit(report, actor, live_permissions(session, actor)):
        raise ClinicalError(403, "permission_denied")


def require_declared_policy(router):
    for route in router.routes:
        if not any(getattr(dependency.dependency, "clinical_policy", False) for dependency in route.dependencies):
            raise RuntimeError(f"Clinical route has no permission policy: {route.path}")
