"""Append-only event vocabulary and allowlisted change serialization."""

from uuid import uuid4
import logging

from fastapi.encoders import jsonable_encoder
from sqlalchemy import String, and_, cast, or_, select
from sqlalchemy.exc import SQLAlchemyError

from . import db_models as db
from .db_runtime import DatabaseFailure
from .permissions import OPERATING_LAB


CLINICAL_ACTIONS = frozenset("""
patient.register patient.access patient.correct case.register case.access case.assign case.correct
specimen.register specimen.correct specimen.reorder report.create report.access report.preview report.export
report.status_change lease.acquire lease.renew lease.release lease.force_release draft.create draft.save draft.discard
draft.reset_specimen draft.acknowledge_diagnosis_review draft.restore report.finalize report.sign report.amend
report.authorize report.issue report.addendum deletion.request deletion.approve deletion.execute
report.revision_start report.notification_attempt report.urgent_concern_resolved fhir.exchange
""".split())
ADMINISTRATIVE_ACTIONS = frozenset("""
account.provider_failure account.invited account.edited account.reactivated account.deactivated account.mfa_reset
account.recovery_started account.activated auth.login auth.logout auth.login_failed auth.access_denied
demo.maintenance demo.maintenance_approved demo.template_catalog_changed laboratory.profile_update
referral.create referral.correct referral.deactivate referral.reactivate synthetic_dataset.begin synthetic_dataset.complete
fhir.integration_manage fhir.security fhir.search_empty
""".split())
CONTEXT_FIELDS = frozenset("""
changes fields previous status reason previous_demographic_exceptions demographic_exceptions previous_holder
from to operation lease_released chronology_exception previous_roles roles counts template_key enabled seed patients
cases templates result resource revision version_id base_version_id revision_type category impact
revision_id concern_id recipient organization method communicated_at information notification_kind outcome
integration_label grant_id grant_kind changed
""".split())


def audit(session, actor, action, resource_type, resource_id, *, patient=None, report=None,
          details=None, outcome="success", correlation=None, verified_grant_target=None):
    if action not in CLINICAL_ACTIONS | ADMINISTRATIVE_ACTIONS:
        raise ValueError(f"Unregistered audit action: {action}")
    if patient is None and report is not None:
        with session.no_autoflush:
            patient = session.scalar(select(db.Case.patient_id).join(db.Report).where(db.Report.id == report))
    payload = {key: value for key, value in (details or {}).items() if key in CONTEXT_FIELDS}
    if actor is not None and session.info.get("integration_actor") == actor:
        payload["integration_label"] = session.info.get("integration_label")
    if verified_grant_target is not None:
        if action != "fhir.integration_manage" or actor is not None or resource_type != "FHIRIntegration":
            raise ValueError("Protected grant targets require system provisioning attribution")
        # Storage only. This field is deliberately outside both public allowlists.
        payload["verified_grant_target"] = verified_grant_target
    event = db.AuditEvent(
        actor_type=("integration" if session.info.get("integration_actor") == actor else "user")
        if actor is not None else "system", actor_id=actor, action=action,
        resource_type=resource_type, resource_id=resource_id, patient_id=patient, report_id=report,
        outcome=outcome, details=jsonable_encoder({"development_only": True, **payload}),
        correlation_id=correlation or session.info.get("audit_correlation") or uuid4(),
    )
    session.add(event)
    return event


def fhir_clinical_associations(event):
    """Check canonical associations independently of mutable exchange grants."""
    integration = select(db.FhirIntegration.id).where(
        db.FhirIntegration.id == event.actor_id, db.FhirIntegration.laboratory_id == OPERATING_LAB).exists()
    patient = select(db.Patient.id).where(
        db.Patient.id == event.patient_id, db.Patient.laboratory_id == OPERATING_LAB).exists()
    request_owner = select(db.ExaminationRequest.id).where(
        db.ExaminationRequest.id == event.resource_id,
        db.ExaminationRequest.patient_id == event.patient_id).exists()
    version_owner = select(db.ReportVersion.id).join(db.ReportVersionAuthorization).join(
        db.Case, db.Case.id == db.ReportVersion.case_id).where(
        cast(db.ReportVersion.id, String) == event.details["version_id"].astext,
        db.ReportVersion.report_id == event.report_id, db.Case.patient_id == event.patient_id,
        db.ReportVersion.sealed_at.is_not(None), db.ReportVersionAuthorization.issued_at.is_not(None)).exists()
    return and_(
        event.actor_type == "integration", event.outcome == "success", integration, patient,
        or_(
            and_(event.resource_type == "Patient", event.resource_id == event.patient_id, event.report_id.is_(None)),
            and_(event.resource_type == "ServiceRequest", request_owner, event.report_id.is_(None)),
            and_(event.resource_type == "DiagnosticReport", event.resource_id == event.report_id, version_owner),
        ),
    )


def changes_between(before, after):
    return [{"field": key, "previous": before.get(key), "new": after.get(key)}
            for key in sorted(before.keys() | after.keys()) if before.get(key) != after.get(key)]


def security_event(request, actor, action, *, outcome="success", operation=None):
    runtime = getattr(request.app.state, "database", None)
    if runtime is None:
        return
    try:
        with runtime.transaction() as session:
            audit(session, actor, action, "user" if actor is not None else "laboratory",
                  actor if actor is not None else OPERATING_LAB, outcome=outcome,
                  details={"operation": operation} if operation else None)
    except (DatabaseFailure, SQLAlchemyError):
        logging.getLogger(__name__).error("Could not persist a security audit event")


def draft_changes(before, after):
    changes = changes_between(
        {**before.sections.model_dump(), "report_date": before.report_date,
         "reporting_pathologist": before.reporting_pathologist, "diagnosis_review_required": before.diagnosis_review_required},
        {**after.sections.model_dump(), "report_date": after.report_date,
         "reporting_pathologist": after.reporting_pathologist, "diagnosis_review_required": after.diagnosis_review_required},
    )
    excluded = {"id", "sections", "expanded_findings"}
    old = {item.id: item for item in before.case.specimens}
    new = {item.id: item for item in after.case.specimens}
    old_positions = {identity: position for position, identity in enumerate(old)}
    new_positions = {identity: position for position, identity in enumerate(new)}
    for identity in sorted(old.keys() | new.keys()):
        previous, current = old.get(identity), new.get(identity)
        previous_values = (previous.model_dump(exclude=excluded) | previous.sections.model_dump()) if previous else {}
        current_values = (current.model_dump(exclude=excluded) | current.sections.model_dump()) if current else {}
        changes.extend({**change, "specimen_id": identity, "specimen_identifier": (previous or current).identifier}
                       for change in changes_between(previous_values, current_values))
        if (previous is None) != (current is None):
            changes.append({"field": "specimen_present", "specimen_id": identity,
                            "previous": previous is not None, "new": current is not None})
        elif old.keys() == new.keys() and old_positions[identity] != new_positions[identity]:
            changes.append({"field": "position", "specimen_id": identity,
                            "previous": old_positions[identity], "new": new_positions[identity]})

    def contributions(draft):
        return {str(item.id): item.model_dump(exclude={"location"}) | {"location_state": item.location.kind}
                for item in draft.template_contributions}

    for change in changes_between(
        contributions(before), contributions(after),
    ):
        changes.append({**change, "contribution_id": change["field"], "field": "template_contribution"})
    return changes
