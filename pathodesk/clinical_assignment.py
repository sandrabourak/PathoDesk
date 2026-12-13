"""Case assignment and administrative release under the clinical report lock."""

from sqlalchemy import func, or_, select

from . import db_models as db
from .authorization import live_permissions, owned_patient
from .clinical_repository import ClinicalError, assignment_details, audit, record, report_for_case
from .permissions import OPERATING_LAB, development_override_id, effective_permissions, has_development_override
from .report_lifecycle import PREPARATION_STATUSES


def eligible_pathologists(session):
    users = session.execute(select(db.User, db.Role.name).join(db.UserRole, db.UserRole.user_id == db.User.id)
        .join(db.Role, db.Role.id == db.UserRole.role_id).where(
            db.User.laboratory_id == OPERATING_LAB, db.User.is_active, db.User.synthetic_access,
            db.User.oidc_subject.is_not(None), db.Role.is_active,
            or_(db.Role.name == "Pathologist", db.User.id == development_override_id()),
        ).order_by(db.User.last_name, db.User.first_name, db.User.id))
    return list({user.id: {"id": user.id, "name": f"{user.first_name} {user.last_name}"}
                 for user, role in users if (role == "Pathologist" or has_development_override(user.id, (role,)))
                 and "draft.edit" in effective_permissions(session, user.id)}.values())


def _reason(command):
    reason = command.reason.strip()
    if not reason:
        raise ClinicalError(422, "reason_required")
    return reason


def assign(session, case_id, command, actor):
    with session.begin():
        report = record(session, db.Report, report_for_case(session, case_id).id, lock=True)
        if owned_patient(session, db.Report, report.id) is None:
            raise ClinicalError(404, "record_not_found")
        if report.status not in PREPARATION_STATUSES:
            raise ClinicalError(409, "report_not_editable")
        current, target = report.assigned_pathologist_id, command.pathologist_id
        codes = live_permissions(session, actor)
        may_assign = "case.assign" in codes and (current is None or "lease.force" in codes)
        may_transfer = "case.handover" in codes and (current == actor or (current is None and target == actor))
        if not (may_assign or may_transfer):
            raise ClinicalError(403, "assignment_not_allowed")
        if current != command.expected_pathologist_id:
            raise ClinicalError(409, "assignment_changed")
        if target != current:
            if current is None and target is not None:
                operation = "claim" if target == actor else "initial_assignment"
                reason = command.reason.strip() or ("Pathologist claimed the case" if target == actor else "Initial case assignment")
            else:
                operation = "unassign" if target is None else "handover"
                reason = _reason(command)
            if target is not None and not any(item["id"] == target for item in eligible_pathologists(session)):
                raise ClinicalError(422, "pathologist_not_eligible")
            report.assigned_pathologist_id = target
            report.modified_by = actor
            report.modified_at = func.clock_timestamp()
            lease = session.get(db.EditingLock, report.id)
            releases_outgoing = lease is not None and current is not None and lease.user_id == current
            if releases_outgoing:
                session.delete(lease)
            audit(session, actor, "case.assign", "case", case_id, report=report.id, details={
                "from": str(current) if current else None, "to": str(target) if target else None,
                "reason": reason, "operation": operation, "lease_released": releases_outgoing,
            })
        result = assignment_details(session, report)
    return result


def force_release(session, report_id, command, actor):
    reason = _reason(command)
    with session.begin():
        report = record(session, db.Report, report_id, lock=True)
        if owned_patient(session, db.Report, report.id) is None:
            raise ClinicalError(404, "record_not_found")
        if "lease.force" not in live_permissions(session, actor):
            raise ClinicalError(403, "permission_denied")
        lease = session.get(db.EditingLock, report.id)
        if lease is None or lease.lease_id != command.lease_id:
            raise ClinicalError(409, "invalid_or_expired_lease")
        audit(session, actor, "lease.force_release", "report", report_id, report=report_id,
              details={"previous_holder": str(lease.user_id), "reason": reason})
        session.delete(lease)
