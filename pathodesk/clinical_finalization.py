"""Authorize and internally issue immutable clinical report versions."""

from hashlib import sha256
import json
from uuid import UUID, uuid4

from sqlalchemy import delete, func, select

from . import clinical_drafts as drafts, db_models as db
from .authorization import live_permissions
from .audit import changes_between
from .clinical_cases import specimen_chronology_exceptions
from .clinical_patients import check_validation
from .clinical_repository import ClinicalError, assignment_details, audit, record
from .drafts import DraftCase, DraftPatient, DraftSpecimen, DraftSpecimenSections, ReportDraft
from .permissions import OPERATING_LAB
from .report_lifecycle import AUTHORIZATION_STATUSES, ISSUED_STATUSES, REVISION_STATUSES, ReportStatus
from .templates import Template, generate_text
from .workflow_validation import ExaminationContext, completed_specimen_name, validate_amendment_prerequisites, validate_finalization


def _revision_permissions(session, actor):
    if not {"draft.edit", "report.authorize"} <= live_permissions(session, actor):
        raise ClinicalError(403, "permission_denied")


URGENT_WARNING = "This report is subject to an urgent correction. Contact the pathology laboratory before relying on its findings."


def canonical_revision_metadata(session, report_id, timezone):
    report = record(session, db.Report, report_id)
    if report.status != ReportStatus.AMENDMENT_IN_PROGRESS:
        raise ClinicalError(409, "amendment_workflow_required")
    stored = record(session, db.ReportDraft, report_id)
    draft = drafts._working_wire(session, report, stored)
    base, _ = issued_snapshot(session, report_id)
    case, patient, rows = drafts._canonical(session, report)
    if patient.id != draft.patient.id:
        raise ClinicalError(409, "invalid_draft_ownership")
    # Keep permanent identifiers and the historical specimen identity and order.
    # The canonical corrections themselves are separate audited transactions.
    live = {row.id: row for row in rows}
    specimens = []
    for specimen in draft.case.specimens:
        row = live.get(specimen.id)
        specimens.append(specimen.model_copy(update={
            "collection_date": row.collection_date, "fixative_preservation": row.fixative_preservation,
        }) if row is not None else specimen)
    new = draft.model_copy(update={
        "patient": patient.model_copy(update={"identifiers": draft.patient.identifiers}),
        "case": draft.case.model_copy(update={
            "requesting_physician": case.requesting_physician, "requesting_service": case.requesting_service,
            "date_received": case.date_received, "specimens": tuple(specimens),
        }),
    })
    old_meta = stored.payload.get("reviewed_metadata", {
        "letterhead": base.letterhead_snapshot, "referring_organization_name": base.case_snapshot.get("referring_organization_name"),
    })
    new_meta = {"letterhead": _letterhead(record(session, db.Laboratory, OPERATING_LAB), timezone),
                "referring_organization_name": case.referring_organization_name}
    def display(value, metadata):
        return {
            "patient": value.patient.model_dump(mode="json", exclude={"identifiers", "id"}),
            "case": value.case.model_dump(mode="json", exclude={"accession_number", "specimens", "id"}),
            "specimens": [item.model_dump(mode="json", include={"identifier", "collection_date", "fixative_preservation"})
                          for item in value.case.specimens],
            **metadata,
        }
    before, after = display(draft, old_meta), display(new, new_meta)
    changes = changes_between(before, after)
    identity_differences = set(live) != {item.id for item in draft.case.specimens} or any(
        drafts._identity_changed(item, drafts.specimen_projection(live[item.id]))
        for item in draft.case.specimens if item.id in live
    )
    token = sha256(json.dumps({"revision": stored.revision, "after": after}, sort_keys=True).encode()).hexdigest()
    return {"changes": changes, "identity_differences": identity_differences, "review_token": token}, new, new_meta


def apply_canonical_revision_metadata(session, report_id, command, actor, timezone):
    with session.begin():
        report, stored = drafts._access(session, report_id, command, actor)
        _revision_permissions(session, actor)
        review, draft, metadata = canonical_revision_metadata(session, report_id, timezone)
        if review["review_token"] != command.review_token or not review["changes"]:
            raise ClinicalError(409, "canonical_review_changed")
        # Set the approved metadata on the envelope as part of the same draft save.
        result = drafts._write(session, report, stored, draft, actor, envelope_updates={"reviewed_metadata": metadata})
        audit(session, actor, "draft.save", "report", report_id, report=report_id,
              details={"operation": "reviewed_revision_metadata", "changes": review["changes"], "revision": stored.revision})
        return result


_FOLLOWUP_ACTIONS = ("report.revision_start", "report.amend", "report.addendum",
                     "report.notification_attempt", "report.urgent_concern_resolved")


def _revision_events(session, report_id, limit=None):
    return list(session.scalars(select(db.AuditEvent).where(
        db.AuditEvent.report_id == report_id, db.AuditEvent.action.in_(_FOLLOWUP_ACTIONS),
    ).order_by(db.AuditEvent.occurred_at, db.AuditEvent.id).limit(limit)))


def _check_exchange_event(action, context, items):
    """Reject ambiguous transitions before applying the shared follow-up projection."""
    if not isinstance(context, dict) or not isinstance(context.get("revision_id"), str):
        raise ClinicalError(409, "exchange_safety_state_unknown")
    identity = context["revision_id"]
    item = items.get(identity)
    if action == "report.revision_start":
        concern = items.get(context.get("concern_id"))
        valid = (item is None and isinstance(context.get("base_version_id"), str)
                 and isinstance(context.get("reason"), str) and bool(context["reason"].strip())
                 and context.get("impact") in ("none", "potential", "urgent")
                 and context.get("revision_type") in ("amendment", "addendum")
                 and (not context.get("concern_id") or concern and concern["urgent_pending"]))
    elif item is None:
        valid = False
    elif action == "report.urgent_concern_resolved":
        valid = item["urgent_pending"] and isinstance(context.get("reason"), str) and bool(context["reason"].strip())
    elif action in ("report.amend", "report.addendum"):
        valid = (item["issued_version_id"] is None and isinstance(context.get("version_id"), str)
                 and context.get("base_version_id") == item["base_version_id"]
                 and context.get("concern_id") == item.get("concern_id")
                 and item["revision_type"] == ("amendment" if action == "report.amend" else "addendum"))
    else:
        kind = context.get("notification_kind")
        # A legacy warning could target the resumed revision, even if its audit
        # row appeared after the related resolution. It cannot resolve a concern.
        valid = (context.get("outcome") in ("successful", "failed_contact", "acknowledgment_pending", "acknowledged")
                 and (kind == "issued_revision" and item["issued_version_id"] is not None
                      or kind == "error_warning" and (item["impact"] == "urgent" or item.get("concern_id"))))
    if not valid:
        raise ClinicalError(409, "exchange_safety_state_unknown")


def project_revision_followup(status, active, events, *, safety_event_limit=None):
    """Project ordered follow-up events using the same rules in both delivery paths."""
    items = {}
    actor_ids = set()
    if safety_event_limit is not None and len(events) > safety_event_limit:
        raise ClinicalError(409, "exchange_safety_history_limit")
    for event in events:
        context = event.details or {}
        if safety_event_limit is not None:
            _check_exchange_event(event.action, context, items)
        identity = context.get("revision_id")
        if not identity:
            continue
        if event.action == "report.revision_start":
            items[identity] = {**context, "actor_id": event.actor_id, "occurred_at": event.occurred_at,
                               "urgent_pending": context["impact"] == "urgent" and not context.get("concern_id"),
                               "warning_outstanding": context["impact"] != "none", "issued_version_id": None,
                               "notification_outstanding": False, "attempts": []}
        elif identity in items:
            item = items[identity]
            if event.action == "report.urgent_concern_resolved":
                item["urgent_pending"] = False
                item["resolution_reason"] = context.get("reason")
                item["resolved_at"] = event.occurred_at
            elif event.action in {"report.amend", "report.addendum"}:
                item.update(issued_version_id=context["version_id"], notification_outstanding=True)
                concern = items.get(context.get("concern_id") or item.get("concern_id") or identity)
                if event.action == "report.amend" and concern and concern["urgent_pending"]:
                    concern.update(urgent_pending=False, correction_version_id=context["version_id"])
            else:
                # Older clients could record the warning against a resumed draft.
                # Project those attempts onto the original concern without rewriting audit events.
                if context["notification_kind"] == "error_warning" and item.get("concern_id"):
                    item = items.get(item["concern_id"], item)
                item["attempts"].append({**context, "actor_id": event.actor_id, "recorded_at": event.occurred_at})
                actor_ids.add(event.actor_id)
                if context["notification_kind"] == "issued_revision" and context["outcome"] in {"successful", "acknowledged"}:
                    item["notification_outstanding"] = False
                if context["notification_kind"] == "error_warning" and context["outcome"] in {"successful", "acknowledged"}:
                    item["warning_outstanding"] = False
    for item in items.values():
        if item.get("concern_id") in items:
            original = items[item["concern_id"]]
            item["warning_outstanding"] = original["warning_outstanding"]
            if safety_event_limit is not None and original.get("resolved_at"):
                item["resolved_at"] = original["resolved_at"]
    if safety_event_limit is not None:
        if status in REVISION_STATUSES:
            current = items.get(active.get("revision_id"))
            if not current or current["issued_version_id"] or any(
                active.get(key) != current.get(key) for key in ("base_version_id", "revision_type", "impact", "concern_id")
            ):
                raise ClinicalError(409, "exchange_safety_state_unknown")
        for identity, item in items.items():
            item["active_revision"] = active.get("revision_id") == identity
    return items, actor_ids


def revision_followup(session, report_id, *, safety_event_limit=None):
    report = record(session, db.Report, report_id)
    active = {}
    if report.status in REVISION_STATUSES:
        if safety_event_limit is not None:
            active = session.scalar(select(db.ReportDraft.payload["revision_metadata"]).where(
                db.ReportDraft.report_id == report_id,
            )) or {}
        else:
            working = session.get(db.ReportDraft, report_id)
            active = working.payload.get("revision_metadata", {}) if working else {}
    events = _revision_events(session, report_id, None if safety_event_limit is None else safety_event_limit + 1)
    items, actor_ids = project_revision_followup(report.status, active, events, safety_event_limit=safety_event_limit)
    if safety_event_limit is not None:
        return list(items.values())
    versions = {str(row.id): row for row in session.scalars(select(db.ReportVersion).where(db.ReportVersion.report_id == report_id))}
    staff = {row.id: f"{row.first_name} {row.last_name}".strip() for row in session.scalars(
        select(db.User).where(db.User.id.in_(actor_ids)))}
    for identity, item in items.items():
        item["correction_in_progress"] = item["urgent_pending"] and active.get("revision_type") == "amendment" and (
            active.get("concern_id") or active.get("revision_id")) == identity
        selected = versions.get(item["issued_version_id"] or item["base_version_id"])
        if selected:
            snapshot = selected.case_snapshot
            item.update(version_number=selected.version_number if item["issued_version_id"] else None,
                        physician=snapshot.get("requesting_physician"), service=snapshot.get("requesting_service"),
                        organization=snapshot.get("referring_organization_name"), timezone=selected.letterhead_snapshot.get("timezone"),
                        supplementary_text=next((entry["text"] for entry in reversed(selected.review_state_snapshot.get("addenda", []))
                                                 if item["issued_version_id"]), None)
                        if item["revision_type"] == "addendum" else None)
        for attempt in item["attempts"]:
            attempt["recorded_by"] = staff.get(attempt["actor_id"])
    return list(items.values())


def urgent_warning(session, report_id, version_id, *, followup=None):
    items = revision_followup(session, report_id) if followup is None else followup
    if any(item["urgent_pending"] and item["base_version_id"] == str(version_id)
           for item in items):
        return URGENT_WARNING
    return None


def correction_issued(session, report_id, version_id, *, followup=None):
    items = revision_followup(session, report_id) if followup is None else followup
    return any(item.get("correction_version_id") and item["base_version_id"] == str(version_id)
               for item in items)


def record_followup(session, report_id, command, actor, *, resolve=False):
    with session.begin():
        record(session, db.Report, report_id, lock=True)
        _revision_permissions(session, actor)
        items = {item["revision_id"]: item for item in revision_followup(session, report_id)}
        item = items.get(str(command.revision_id))
        if item is None:
            raise ClinicalError(404, "record_not_found")
        details = command.model_dump(mode="json")
        if resolve or details.get("notification_kind") == "error_warning":
            item = items.get(item.get("concern_id"), item)
            details["revision_id"] = item["revision_id"]
        if resolve:
            if not item["urgent_pending"] or not command.reason.strip():
                raise ClinicalError(422, "urgent_resolution_unavailable")
            action = "report.urgent_concern_resolved"
        else:
            if not all(getattr(command, key).strip() for key in ("recipient", "organization", "method", "information")):
                raise ClinicalError(422, "notification_details_required")
            if command.communicated_at > drafts._now(session):
                raise ClinicalError(422, "notification_date_in_future")
            if command.notification_kind == "issued_revision" and item["issued_version_id"] is None:
                raise ClinicalError(409, "revision_not_issued")
            if command.notification_kind == "error_warning" and not item["urgent_pending"]:
                raise ClinicalError(409, "preissuance_notification_unavailable")
            action = "report.notification_attempt"
        version_id = item["issued_version_id"] if details.get("notification_kind") == "issued_revision" else item["base_version_id"]
        audit(session, actor, action, "report_version", UUID(version_id), report=report_id,
              details={**details, "version_id": version_id})


def start_revision(session, report_id, command, actor):
    with session.begin():
        session.info.setdefault("audit_correlation", uuid4())
        report = record(session, db.Report, report_id, lock=True)
        _revision_permissions(session, actor)
        if report.status not in ISSUED_STATUSES:
            raise ClinicalError(409, "revision_already_started_or_unavailable")
        base, authorization = issued_snapshot(session, report_id)
        if base.id != command.base_version_id:
            raise ClinicalError(409, "stale_base_version")
        reason = command.reason.strip()
        if (command.kind == "amendment") != (command.category is not None):
            raise ClinicalError(422, "invalid_revision_category")
        check_validation(validate_amendment_prerequisites(
            status=report.status, issued_at=authorization.issued_at, proposed_at=drafts._now(session),
            reason=reason, actor_id=actor, matching_report=True,
        ))
        snapshot = base.template_contributions_snapshot
        contributions = snapshot.get("contributions", [])
        draft = version_document(session, base, authorization)["draft"]
        draft = ReportDraft.model_validate(draft.model_dump(mode="json") | {"template_contributions": [
            {key: value for key, value in item.items() if key != "archive_id"} for item in contributions
        ], "carried_findings": [{"number": item["number"], "text": item["text"]}
                               for item in drafts._carried_source(base)] if command.kind == "amendment" else []})
        envelope = drafts._envelope(session, draft)
        envelope["template_versions"] = {item["id"]: item["archive_id"] for item in contributions}
        metadata = {"revision_id": str(uuid4()), "base_version_id": str(base.id), "revision_type": command.kind,
                    "reason": reason, "category": command.category, "impact": command.impact}
        if command.concern_id is not None or (command.kind == "amendment" and command.impact == "urgent"):
            pending = [item for item in revision_followup(session, report_id) if item["urgent_pending"]]
            concern = next((item for item in pending if item["revision_id"] == str(command.concern_id)), None) if command.concern_id else next(
                (item for item in pending if item["base_version_id"] == str(base.id)), None)
            if command.concern_id and (concern is None or command.kind != "amendment" or command.impact != "urgent"):
                raise ClinicalError(409, "urgent_correction_unavailable")
            if concern:
                metadata["concern_id"] = concern["revision_id"]
        envelope["revision_metadata"] = metadata
        previous = session.scalar(select(func.max(db.DraftChange.revision_after)).where(db.DraftChange.report_id == report.id))
        stored = session.get(db.ReportDraft, report.id)
        prior_payload = stored.payload if stored else None
        previous = max(previous or 0, stored.revision if stored else 0)
        if stored is not None:
            session.delete(stored)
            session.flush()
        stored = db.ReportDraft(report_id=report.id, format_version=drafts.FORMAT_VERSION)
        session.add(stored)
        stored.base_version_id = base.id
        stored.revision = previous + 1
        stored.payload = envelope
        stored.created_by = stored.modified_by = actor
        stored.created_at = stored.modified_at = drafts._now(session)
        drafts._change(session, report.id, actor, "create", previous or None, prior_payload, stored.revision, envelope)
        status = ReportStatus.AMENDMENT_IN_PROGRESS if command.kind == "amendment" else ReportStatus.ADDENDUM_IN_PROGRESS
        drafts._set_status(session, report, status, actor, "revision_started", version_id=base.id)
        audit(session, actor, "report.revision_start", "report_version", base.id, report=report.id, details=metadata)
        lease = drafts._acquire_lease(session, report.id, actor)
        session.flush()
        return {"lease": lease, **drafts.draft_details(session, report, stored)}


def discard_revision(session, report_id, command, actor):
    with session.begin():
        session.info.setdefault("audit_correlation", uuid4())
        report, stored = drafts._access(session, report_id, command, actor)
        _revision_permissions(session, actor)
        if report.status not in REVISION_STATUSES or stored.base_version_id is None:
            raise ClinicalError(409, "revision_unavailable")
        base, _ = issued_snapshot(session, report.id)
        if base.id != stored.base_version_id:
            raise ClinicalError(409, "stale_base_version")
        kind = base.review_state_snapshot.get("revision_metadata", {}).get("revision_type")
        status = {"amendment": ReportStatus.AMENDED, "addendum": ReportStatus.APPENDED}.get(kind, ReportStatus.FINALIZED)
        drafts._change(session, report.id, actor, "discard", stored.revision, stored.payload, stored.revision + 1, None)
        drafts._set_status(session, report, status, actor, "revision_discarded", version_id=base.id)
        session.delete(stored)
        session.execute(delete(db.EditingLock).where(db.EditingLock.report_id == report.id))


def _saved_templates(session, draft, stored):
    states = drafts._template_states(session, draft, stored)
    definitions = {}
    contributions = []
    for item in draft.template_contributions:
        state = states[str(item.id)]
        if state["state"] != "available":
            raise ClinicalError(422, "finalization_template_unavailable", contribution_id=item.id)
        version = record(session, db.TemplateVersion, state["archive_id"])
        snapshot = item.model_dump(mode="json")
        try:
            generate_text(Template.model_validate(version.definition), snapshot["inputs"], mode=item.mode)
        except ValueError:
            raise ClinicalError(422, "finalization_template_incomplete", contribution_id=item.id) from None
        snapshot["archive_id"] = str(version.id)
        definitions[str(version.id)] = version.definition
        contributions.append(snapshot)
    return {"definitions": definitions, "contributions": contributions}


def _letterhead(lab, timezone):
    locality = " ".join(filter(None, (lab.postal_code, lab.city)))
    return {"codec": 1, "timezone": str(timezone), "name": lab.name,
            "institute": lab.affiliated_institution,
            "address": list(filter(None, (lab.street_address, lab.address_line_2, locality, lab.region, lab.country))),
            "telephone": lab.telephone, "fax": lab.fax, "email": lab.email}


def finalize(session, report_id, command, actor, timezone):
    with session.begin():
        session.info.setdefault("audit_correlation", uuid4())
        report, stored = drafts._access(session, report_id, command, actor)
        _revision_permissions(session, actor)
        if report.status not in AUTHORIZATION_STATUSES | REVISION_STATUSES:
            raise ClinicalError(409, "report_cannot_be_finalized")
        metadata = stored.payload.get("revision_metadata")
        revising = report.status in REVISION_STATUSES
        base = base_authorization = None
        if revising:
            base, base_authorization = issued_snapshot(session, report_id)
            if not metadata or stored.base_version_id != base.id:
                raise ClinicalError(409, "stale_base_version")
        else:
            if stored.base_version_id is not None or session.scalar(select(db.ReportVersion.id).where(
                db.ReportVersion.report_id == report.id).limit(1)):
                raise ClinicalError(409, "report_version_already_exists")
        addendum = report.status == ReportStatus.ADDENDUM_IN_PROGRESS
        expected_kind = "addendum" if addendum else "amendment"
        if revising and metadata["revision_type"] != expected_kind:
            raise ClinicalError(409, "report_version_already_exists")
        case = record(session, db.Case, report.case_id)
        patient = session.get(db.Patient, case.patient_id, with_for_update={"read": True})
        signer = session.get(db.User, actor, with_for_update={"read": True}, populate_existing=True)
        persisted = drafts._working_wire(session, report, stored)
        current = drafts._reconstruct(session, report, persisted)
        drafts._validate_save(session, report, persisted, current)
        if persisted != current:
            raise ClinicalError(409, "finalization_content_changed")
        if not current.case.specimens or (not revising and len(current.case.specimens) != len(drafts.case_specimens(session, case.id))):
            raise ClinicalError(422, "finalization_registered_specimens_required")
        if revising:
            original = version_document(session, base, base_authorization)["draft"]
            if addendum and not current.supplementary_findings.strip():
                raise ClinicalError(422, "addendum_findings_required")
            metadata_changes = stored.payload.get("reviewed_metadata") or {}
            metadata_changed = bool(metadata_changes) and metadata_changes != {
                "letterhead": base.letterhead_snapshot,
                "referring_organization_name": base.case_snapshot.get("referring_organization_name"),
            }
            source = drafts._carried_source(base)
            findings_changed = [(item.number, item.text, item.removal_reason) for item in current.carried_findings] != [
                (item["number"], item["text"], None) for item in source]
            if not addendum and drafts._clinical_content(current) == drafts._clinical_content(original) and (
                current.patient == original.patient and not metadata_changed and not findings_changed
            ):
                raise ClinicalError(422, "amendment_content_unchanged")
            if not addendum and source and not command.prior_addenda_reviewed:
                raise ClinicalError(422, "prior_addenda_review_required")
        pathologist = f"{signer.first_name} {signer.last_name}".strip()
        if not addendum:
            current = current.model_copy(update={"reporting_pathologist": pathologist, "pathologist_title": signer.professional_title})
        templates = base.template_contributions_snapshot if addendum else _saved_templates(session, current, stored)
        laboratory = record(session, db.Laboratory, OPERATING_LAB)
        version_id = uuid4()
        completed_at = drafts._now(session)
        previous_review = base.review_state_snapshot if base else {}
        review = {"diagnosis_review_required": current.diagnosis_review_required,
                  "assignment": {key: str(value) if value is not None else None
                                 for key, value in assignment_details(session, report).items()},
                  "draft_revision": stored.revision}
        authorization_history = previous_review.get("original_authorization")
        if base and not authorization_history:
            authorization_history = {"name": base.reporting_pathologist_name, "title": base.pathologist_title,
                                     "authorized_at": base_authorization.authorized_at.isoformat(),
                                     "actor_id": str(base_authorization.authorized_by)}
        if base:
            review.update(revision_metadata=metadata, original_authorization=authorization_history,
                          previous_version_number=base.version_number)
        if addendum:
            active_authorization = previous_review.get("clinical_authorization") or {
                "name": base.reporting_pathologist_name, "title": base.pathologist_title,
                "authorized_at": base_authorization.authorized_at.isoformat(),
                "actor_id": str(base_authorization.authorized_by),
            }
            review["clinical_authorization"] = active_authorization
        authorized_at = drafts._now(session)
        issued_at = drafts._now(session)
        if addendum:
            number = previous_review.get("last_addendum_number", 0) + 1
            review["last_addendum_number"] = number
            review["carried_findings"] = previous_review.get("carried_findings", [])
            review["addenda"] = [*previous_review.get("addenda", []), {
                "number": number, "text": current.supplementary_findings, "reason": metadata["reason"],
                "name": pathologist, "title": signer.professional_title, "actor_id": str(actor),
                "authorized_at": authorized_at.isoformat(), "issued_at": issued_at.isoformat(),
            }]
        elif revising:
            review["last_addendum_number"] = previous_review.get("last_addendum_number", 0)
            provenance = {item["number"]: item for item in drafts._carried_source(base)}
            review["carried_findings"] = [
                {**provenance[item.number], "text": item.text} for item in current.carried_findings if item.removal_reason is None
            ]
        # Bind referral identities to the same recorded referral facts as the snapshot.
        # A reviewed revision can change those facts; never borrow a current directory
        # identity for a historical referral with an unverified association.
        referral_identity = {}
        if base is None:
            if case.organization_id and case.referring_organization_name:
                referral_identity["referring_organization_id"] = str(case.organization_id)
            if case.requesting_physician_id and case.requesting_physician:
                referral_identity["requesting_physician_id"] = str(case.requesting_physician_id)
                referrer = session.get(db.ReferringPhysician, case.requesting_physician_id)
                if (referrer and case.organization_id and case.referring_organization_name
                    and referrer.organization_id == case.organization_id):
                    referral_identity["recorded_referral_affiliation"] = True
        elif not metadata_changes or addendum:
            referral_identity = previous_review.get("historical_referral_identity", {})
        review["operating_laboratory_id"] = str(laboratory.id)
        if addendum:
            if "examination_request" in previous_review:
                review["examination_request"] = previous_review["examination_request"]
        elif case.examination_request_id:
            request = record(session, db.ExaminationRequest, case.examination_request_id)
            if request.patient_id != patient.id:
                raise ClinicalError(409, "examination_request_patient_mismatch")
            review["examination_request"] = {
                "id": str(request.id), "system": request.system, "value": request.value,
                "patient_id": str(request.patient_id), "clinical_facts": request.clinical_facts,
            }

        if referral_identity:
            review["historical_referral_identity"] = referral_identity
        version = db.ReportVersion(
            id=version_id, report_id=report.id, case_id=case.id, version_number=base.version_number + 1 if base else 1,
            previous_version_id=base.id if base else None,
            amendment_reason=metadata["reason"] if revising else None,
            completed_at=completed_at, completed_by=actor, report_date=current.report_date,
            reporting_pathologist_id=base.reporting_pathologist_id if addendum else actor,
            reporting_pathologist_name=current.reporting_pathologist, pathologist_title=current.pathologist_title,
            patient_snapshot=base.patient_snapshot if addendum else current.patient.model_dump(mode="json"),
            case_snapshot=base.case_snapshot if addendum else current.case.model_dump(mode="json", exclude={"specimens"}) | {
                "registered_at": case.created_at.isoformat(),
                "referring_organization_name": stored.payload.get("reviewed_metadata", {}).get(
                    "referring_organization_name", base.case_snapshot.get("referring_organization_name") if base else case.referring_organization_name),
            },
            letterhead_snapshot=stored.payload.get("reviewed_metadata", {}).get(
                "letterhead", base.letterhead_snapshot if base else _letterhead(laboratory, timezone)),
            template_contributions_snapshot=templates, review_state_snapshot=review,
            **current.sections.model_dump(),
        )
        session.add(version)
        session.flush()
        prenatal = {}
        for position, specimen in enumerate(current.case.specimens):
            name = completed_specimen_name(specimen)
            if name is None:
                raise ClinicalError(422, "finalization_specimen_name_required", specimen_id=specimen.id)
            if specimen.collection_date and current.patient.birth_date and specimen.collection_date < current.patient.birth_date:
                exceptions = specimen_chronology_exceptions(session, specimen.id, 1, 0)
                if exceptions:
                    prenatal[specimen.id] = exceptions[0]["reason"]
            session.add(db.SpecimenFindings(
                report_version_id=version_id, case_id=case.id, specimen_id=specimen.id,
                specimen_identifier=specimen.identifier, specimen_name=name, position=position,
                **specimen.model_dump(include={"collection_date", "fixative_preservation", "specimen_type",
                                               "anatomical_source", "template_specimen_name"}),
                **specimen.sections.model_dump(),
            ))
        session.flush()
        version.sealed_at = authorized_at
        session.flush()
        today = authorized_at.astimezone(timezone).date()
        identities = frozenset(item.id for item in current.case.specimens)
        if not addendum:
            check_validation(validate_finalization(
                current, today=today, finalized_on=today, accession_source="external",
                examination=ExaminationContext(reportable_specimens=identities, diagnosis_covers=identities,
                                               reviewed_diagnosis=True),
                sealed_version=True, authorization_confirmed=True, exceptions=patient.demographic_exceptions,
                prenatal_reasons=prenatal,
            ))
        authorization = db.ReportVersionAuthorization(
            report_version_id=version_id, authorized_at=authorized_at, authorized_by=actor,
            issued_at=issued_at, issued_by=actor,
        )
        session.add(authorization)
        status = ReportStatus.APPENDED if addendum else ReportStatus.AMENDED if revising else ReportStatus.FINALIZED
        action = "report.addendum" if addendum else "report.amend" if revising else "report.finalize"
        drafts._set_status(session, report, status, actor, "clinical_authorization", version_id=version_id)
        for action in (action, "report.authorize", "report.issue"):
            audit(session, actor, action, "report_version", version_id, patient=patient.id, report=report.id,
                  details={**(metadata or {}), "version_id": version_id})
        if revising:
            session.delete(stored)
        session.execute(delete(db.EditingLock).where(db.EditingLock.report_id == report.id))
        session.flush()
        result = version_document(session, version, authorization)
    return result


def issued_snapshot(session, report_id, *, allow_missing=False, version_id=None):
    statement = (
        select(db.ReportVersion, db.ReportVersionAuthorization)
        .join(db.ReportVersionAuthorization)
        .where(db.ReportVersion.report_id == report_id, db.ReportVersion.sealed_at.is_not(None),
               db.ReportVersionAuthorization.issued_at.is_not(None))
    )
    if version_id is not None:
        statement = statement.where(db.ReportVersion.id == version_id)
    result = session.execute(statement.order_by(db.ReportVersion.version_number.desc()).limit(1)).one_or_none()
    if result is not None and result[0].letterhead_snapshot.get("codec") != 1:
        result = None
    if result is None and not allow_missing:
        raise ClinicalError(404, "authorized_snapshot_unavailable")
    return result


def version_document(session, version, authorization):
    rows = session.scalars(select(db.SpecimenFindings).where(db.SpecimenFindings.report_version_id == version.id)
                           .order_by(db.SpecimenFindings.position))
    specimens = [DraftSpecimen(
        id=row.specimen_id, identifier=row.specimen_identifier, specimen_name=row.specimen_name,
        collection_date=row.collection_date, fixative_preservation=row.fixative_preservation,
        specimen_type=row.specimen_type, anatomical_source=row.anatomical_source,
        template_specimen_name=row.template_specimen_name,
        sections=DraftSpecimenSections(**{key: getattr(row, key) or "" for key in DraftSpecimenSections.model_fields}),
    ) for row in rows]
    case = DraftCase(**{key: version.case_snapshot[key] for key in DraftCase.model_fields if key != "specimens"},
                     specimens=specimens)
    draft = ReportDraft(
        id=version.report_id, patient=DraftPatient.model_validate(version.patient_snapshot), case=case,
        reporting_pathologist=version.reporting_pathologist_name, pathologist_title=version.pathologist_title,
        report_date=version.report_date, sections={key: getattr(version, key) or "" for key in
                                                   ("diagnosis", "clinical_information", "comments")},
    )
    review = version.review_state_snapshot
    latest = session.scalar(select(db.ReportVersion.version_number).join(db.ReportVersionAuthorization).where(
        db.ReportVersion.report_id == version.report_id, db.ReportVersion.sealed_at.is_not(None),
        db.ReportVersionAuthorization.issued_at.is_not(None),
    ).order_by(db.ReportVersion.version_number.desc()).limit(1))
    return {"draft": draft, "version_id": version.id, "version_number": version.version_number,
            "referring_organization_name": version.case_snapshot.get("referring_organization_name"),
            "authorized_at": authorization.authorized_at, "issued_at": authorization.issued_at,
            "letterhead": version.letterhead_snapshot, "revision_metadata": review.get("revision_metadata"),
            "previous_version_number": review.get("previous_version_number"), "addenda": review.get("addenda", []),
            "carried_findings": review.get("carried_findings", []),
            "original_authorization": review.get("original_authorization"),
            "clinical_authorization": review.get("clinical_authorization"), "superseded": latest != version.version_number,
            "urgent_warning": urgent_warning(session, version.report_id, version.id),
            "correction_issued": correction_issued(session, version.report_id, version.id)}
