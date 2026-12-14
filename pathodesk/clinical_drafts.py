"""Lease-controlled working copies and exact template provenance."""

from datetime import timedelta
from uuid import uuid4

from pydantic import ValidationError
from sqlalchemy import delete, func, select, tuple_

from . import db_models as db
from .audit import changes_between, draft_changes
from .authorization import can_edit, live_permissions, report_editor
from .clinical_cases import apply_case_correction, case_details, insert_specimen, specimen_values
from .clinical_repository import (
    ClinicalError, audit, case_projection, case_specimens, fields, identifiers, patient_projection,
    record, report_for_case, specimen_projection,
)
from .drafts import DraftReportSections, DraftSpecimenSections, ReportDraft
from .report_lifecycle import PREPARATION_STATUSES, REVIEW_TRANSITIONS, REVISION_STATUSES, WORKING_STATUSES, ReportStatus
from .templates import Template

FORMAT_VERSION = 1
LEASE_DURATION = timedelta(minutes=5)


def _lock_report(session, report_id, actor=None):
    report = record(session, db.Report, report_id, lock=True)
    if report.status not in WORKING_STATUSES:
        raise ClinicalError(409, "report_not_editable")
    if actor is not None:
        report_editor(session, report, actor)
    return report


def _now(session):
    return session.scalar(select(func.clock_timestamp()))


def _lease(session, report_id, actor, lease_id):
    lease = session.get(db.EditingLock, report_id)
    if lease is None or lease.user_id != actor or lease.lease_id != lease_id or lease.expires_at <= _now(session):
        raise ClinicalError(409, "invalid_or_expired_lease")
    return lease


def acquire_lease(session, report_id, actor):
    with session.begin():
        _lock_report(session, report_id, actor)
        result = _acquire_lease(session, report_id, actor)
    return result


def _acquire_lease(session, report_id, actor):
    now = _now(session)
    lease = session.get(db.EditingLock, report_id)
    if lease is not None and lease.expires_at > now:
        raise ClinicalError(409, "editing_lease_held")
    if lease is None:
        lease = db.EditingLock(report_id=report_id)
        session.add(lease)
    lease.user_id, lease.lease_id = actor, uuid4()
    lease.acquired_at = lease.renewed_at = now
    lease.expires_at = now + LEASE_DURATION
    audit(session, actor, "lease.acquire", "report", report_id, report=report_id)
    return fields(lease)


def renew_lease(session, report_id, actor, lease_id):
    with session.begin():
        _lock_report(session, report_id, actor)
        lease = _lease(session, report_id, actor, lease_id)
        lease.renewed_at = _now(session)
        lease.expires_at = lease.renewed_at + LEASE_DURATION
        result = fields(lease)
    return result


def release_lease(session, report_id, actor, lease_id):
    with session.begin():
        report_editor(session, record(session, db.Report, report_id, lock=True), actor)
        session.delete(_lease(session, report_id, actor, lease_id))
        audit(session, actor, "lease.release", "report", report_id, report=report_id)


def _canonical(session, report):
    case = record(session, db.Case, report.case_id)
    patient = record(session, db.Patient, case.patient_id)
    return case, patient_projection(patient, identifiers(session, patient.id)), case_specimens(session, case.id)


def _wire(stored):
    if stored.format_version != FORMAT_VERSION:
        raise ClinicalError(409, "unsupported_draft_format")
    # Keep persistence-only fields out of the strict wire object.
    return ReportDraft.model_validate(stored.payload.get("draft", stored.payload))


def _carried_source(version):
    review = version.review_state_snapshot
    return sorted([*review.get("carried_findings", []), *review.get("addenda", [])], key=lambda item: item["number"])


def _working_wire(session, report, stored):
    draft = _wire(stored)
    if report.status == ReportStatus.AMENDMENT_IN_PROGRESS and stored.base_version_id and not draft.carried_findings:
        base = record(session, db.ReportVersion, stored.base_version_id)
        return ReportDraft.model_validate(draft.model_dump() | {"carried_findings": [
            {"number": item["number"], "text": item["text"]} for item in _carried_source(base)
        ]})
    return draft


def _specimen_metadata(specimen):
    return specimen.model_dump(exclude={"sections", "expanded_findings", "findings_review_required"})


def _merge_registered(specimen, row):
    return specimen.model_copy(update=_specimen_metadata(specimen_projection(row)))


def _reconstruct(session, report, draft):
    if report.status in REVISION_STATUSES:
        return draft
    case, patient, rows = _canonical(session, report)
    canonical = {row.id: row for row in rows}
    old = {item.id: item for item in draft.case.specimens}
    ids = set(old)
    # A removed registered specimen cannot reappear as unregistered content.
    known = set(session.scalars(select(db.Specimen.id).where(db.Specimen.id.in_(ids)))) if ids else set()
    registered = iter(_merge_registered(old.get(row.id, specimen_projection(row)), row) for row in rows)
    result = []
    for item in draft.case.specimens:
        if item.id in canonical:
            result.append(next(registered))
        elif item.id not in known:
            result.append(item)
    result.extend(registered)
    live = {item.id for item in result}
    contributions = tuple(
        item for item in draft.template_contributions
        if item.owner.scope == "report" or item.owner.specimen_id in live
    )
    return draft.model_copy(update={
        "patient": patient,
        "case": case_projection(case, result),
        "template_contributions": contributions,
        "diagnosis_review_required": draft.diagnosis_review_required or (
            bool(draft.sections.diagnosis.strip()) and bool(known - live)
        ),
    })


def _validate_save(session, report, submitted, current):
    if (submitted.id, submitted.patient.id, submitted.case.id) != (report.id, current.patient.id, report.case_id):
        raise ClinicalError(409, "invalid_draft_ownership")
    if submitted.patient != current.patient:
        raise ClinicalError(409, "canonical_patient_changed")
    if submitted.case.model_dump(exclude={"specimens"}) != current.case.model_dump(exclude={"specimens"}):
        raise ClinicalError(409, "canonical_case_changed")
    if (submitted.signature, submitted.finalized_at, submitted.is_example) != (
        current.signature, current.finalized_at, current.is_example,
    ):
        raise ClinicalError(409, "protected_report_metadata")
    if report.status in REVISION_STATUSES:
        canonical = {item.id: item for item in current.case.specimens}
        if tuple(item.id for item in submitted.case.specimens) != tuple(canonical):
            raise ClinicalError(409, "registered_specimens_changed")
    else:
        _, _, rows = _canonical(session, report)
        canonical = {row.id: specimen_projection(row) for row in rows}
    if report.status == ReportStatus.ADDENDUM_IN_PROGRESS and submitted.model_dump(
        exclude={"supplementary_findings"}
    ) != current.model_dump(exclude={"supplementary_findings"}):
        raise ClinicalError(409, "addendum_original_protected")
    if report.status != ReportStatus.ADDENDUM_IN_PROGRESS and submitted.supplementary_findings:
        raise ClinicalError(409, "supplementary_findings_require_addendum")
    if tuple(item.number for item in submitted.carried_findings) != tuple(item.number for item in current.carried_findings):
        raise ClinicalError(409, "carried_findings_provenance_protected")
    if any((item.removal_reason is None and not item.text.strip()) or
           (item.removal_reason is not None and not item.removal_reason.strip()) for item in submitted.carried_findings):
        raise ClinicalError(422, "carried_findings_text_or_removal_reason_required")
    submitted_registered = tuple(item.id for item in submitted.case.specimens if item.id in canonical)
    if submitted_registered != tuple(canonical):
        raise ClinicalError(409, "registered_specimens_changed")
    existing_contexts = {item.id: item.context for item in current.template_contributions}
    existing_identity = {
        item.id: (item.owner, item.template_id, item.template_version, item.section)
        for item in current.template_contributions
    }
    if any(item.id in existing_contexts and (
        item.context != existing_contexts[item.id]
        or (item.owner, item.template_id, item.template_version, item.section) != existing_identity[item.id]
    ) for item in submitted.template_contributions):
        raise ClinicalError(409, "protected_template_provenance")
    provisional = {item.id for item in submitted.case.specimens if item.id not in canonical}
    preserved_contexts = {item.context.specimen_id for item in submitted.template_contributions
                          if existing_contexts.get(item.id) == item.context}
    references = (provisional | {item.context.specimen_id for item in submitted.template_contributions}) - set(canonical)
    if references & {submitted.id, current.patient.id, report.case_id}:
        raise ClinicalError(409, "invalid_specimen_ownership")
    if references:
        if any(session.scalar(select(model.id).where(model.id.in_(references)).limit(1)) is not None
               for model in (db.Patient, db.Case, db.Report)):
            raise ClinicalError(409, "invalid_specimen_ownership")
        live_references = session.execute(select(db.Specimen.id, db.Specimen.case_id).where(db.Specimen.id.in_(references)))
        if any(case_id != report.case_id or identity in provisional
               for identity, case_id in live_references):
            raise ClinicalError(409, "invalid_specimen_ownership")
        for identity in sorted(provisional):
            session.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(str(identity), 0))))
            # Format 1 envelopes keep the exact nested draft and its provisional UUIDs.
            if session.scalar(select(db.ReportDraft.report_id).where(
                db.ReportDraft.report_id != report.id,
                db.ReportDraft.payload["draft"]["case"]["specimens"].contains([{"id": str(identity)}]),
            ).limit(1)) is not None:
                raise ClinicalError(409, "invalid_specimen_ownership")
    for item in submitted.case.specimens:
        if item.id in canonical and _specimen_metadata(item) != _specimen_metadata(canonical[item.id]):
            raise ClinicalError(409, "canonical_specimen_changed")
    # New provenance needs a current specimen or a retained context already
    # known to this report. Historical report-owned provenance can outlive it.
    allowed = set(canonical) | provisional | preserved_contexts | {item.id for item in current.case.specimens}
    if any(item.context.specimen_id not in allowed for item in submitted.template_contributions):
        raise ClinicalError(409, "invalid_template_context")


def _archived(session, draft):
    pairs = {(item.template_id, item.template_version) for item in draft.template_contributions}
    if not pairs:
        return {}
    return {
        (key, version.version): version
        for key, version in session.execute(
            select(db.Template.template_key, db.TemplateVersion).join(db.TemplateVersion)
            .where(tuple_(db.Template.template_key, db.TemplateVersion.version).in_(pairs))
        )
    }


def _envelope(session, draft, previous=None):
    saved_wire = _wire(previous) if previous is not None else None
    saved = previous.payload.get("template_versions", {}) if previous is not None else {}
    previous_pairs = {item.id: (item.template_id, item.template_version) for item in saved_wire.template_contributions} if saved_wire else {}
    archived = _archived(session, draft)
    references = {}
    for item in draft.template_contributions:
        key = (item.template_id, item.template_version)
        expected = archived.get(key)
        original = saved.get(str(item.id)) if previous_pairs.get(item.id) == key else None
        if original is not None:
            references[str(item.id)] = original
        elif expected is not None and expected.section == item.section:
            references[str(item.id)] = str(expected.id)
    envelope = {"draft": draft.model_dump(mode="json"), "template_versions": references}
    if previous is not None and "revision_metadata" in previous.payload:
        envelope["revision_metadata"] = previous.payload["revision_metadata"]
        if "reviewed_metadata" in previous.payload:
            envelope["reviewed_metadata"] = previous.payload["reviewed_metadata"]
    return envelope


def _template_states(session, draft, stored):
    archived = _archived(session, draft)
    references = stored.payload.get("template_versions", {})
    specimens = {item.id: item for item in draft.case.specimens}
    states = {}
    for item in draft.template_contributions:
        version = archived.get((item.template_id, item.template_version))
        reference = references.get(str(item.id))
        state = "available"
        if version is None or version.section != item.section or (reference and str(version.id) != reference):
            state = "unavailable"
        else:
            try:
                definition = Template.model_validate(version.definition)
            except ValidationError:
                definition = None
            context = item.context
            if definition is None or (definition.id, definition.version, definition.section) != (
                item.template_id, item.template_version, item.section,
            ):
                state = "unavailable"
            else:
                legacy = not definition.applicability.specimen_names and bool(
                    context.specimen_type and context.anatomical_source
                    and definition.applies_to(context.specimen_type, context.anatomical_source)
                )
                if not legacy and not definition.applies_to_name(context.catalog_name):
                    state = "incompatible"
                elif item.owner.scope == "specimen":
                    specimen = specimens[item.owner.specimen_id]
                    expected_name = None if legacy else context.catalog_name
                    if (specimen.template_specimen_name, specimen.specimen_type, specimen.anatomical_source) != (
                        expected_name, context.specimen_type, context.anatomical_source,
                    ):
                        state = "incompatible"
        states[str(item.id)] = {"state": state, "archive_id": version.id if state == "available" else None}
    return states


def draft_details(session, report, stored):
    draft = _reconstruct(session, report, _working_wire(session, report, stored))
    last_save_id = session.scalar(select(db.DraftChange.change_group_id).where(
        db.DraftChange.report_id == report.id, db.DraftChange.revision_after == stored.revision,
        db.DraftChange.operation == "save",
    ))
    return {
        "draft": draft, "revision": stored.revision, "format_version": stored.format_version,
        "created_at": stored.created_at, "modified_at": stored.modified_at,
        "base_version_id": stored.base_version_id, "templates": _template_states(session, draft, stored),
        "revision_metadata": stored.payload.get("revision_metadata"),
        "last_save_id": last_save_id,
        "report_status": report.status,
    }


def archived_definition(session, report_id, contribution_id):
    details = draft_details(session, record(session, db.Report, report_id), record(session, db.ReportDraft, report_id))
    state = details["templates"].get(str(contribution_id))
    if state is None:
        raise ClinicalError(404, "record_not_found")
    if state["state"] != "available":
        raise ClinicalError(409, "template_" + state["state"])
    return record(session, db.TemplateVersion, state["archive_id"]).definition


def _change(session, report_id, actor, operation, before, previous, after, replacement, *, save_id=None):
    session.add(db.DraftChange(
        report_id=report_id, actor_id=actor, revision_before=before, revision_after=after,
        format_version=FORMAT_VERSION, resource_type="report_draft", resource_id=report_id,
        operation=operation, previous_value=previous, new_value=replacement, change_group_id=save_id or uuid4(),
    ))
    if operation in {"create", "discard"}:
        audit(session, actor, "draft." + operation, "report", report_id, report=report_id,
              details={"revision": after})


def initialize_draft(session, report, actor, clinical_information=""):
    if session.get(db.ReportDraft, report.id):
        raise ClinicalError(409, "draft_already_exists")
    case, patient, rows = _canonical(session, report)
    draft = ReportDraft(id=report.id, patient=patient, case=case_projection(case, map(specimen_projection, rows)),
                        sections=DraftReportSections(clinical_information=clinical_information))
    previous_revision = session.scalar(select(func.max(db.DraftChange.revision_after)).where(db.DraftChange.report_id == report.id))
    revision = (previous_revision or 0) + 1
    payload = _envelope(session, draft)
    stored = db.ReportDraft(report_id=report.id, payload=payload, revision=revision, format_version=FORMAT_VERSION,
                            created_by=actor, modified_by=actor)
    session.add(stored)
    _change(session, report.id, actor, "create", previous_revision, None, revision, payload)
    session.flush()
    return stored


def create_draft(session, report_id, actor, lease_id):
    with session.begin():
        report = _lock_report(session, report_id, actor)
        _lease(session, report_id, actor, lease_id)
        if report.status in REVISION_STATUSES:
            raise ClinicalError(409, "amendment_workflow_required")
        result = draft_details(session, report, initialize_draft(session, report, actor))
    return result


def _access(session, report_id, command, actor):
    report = _lock_report(session, report_id, actor)
    _lease(session, report_id, actor, command.lease_id)
    stored = record(session, db.ReportDraft, report_id)
    if command.revision != stored.revision:
        raise ClinicalError(409, "stale_draft_revision", revision=stored.revision)
    return report, stored


def _conditional_access(session, report, command, actor):
    """Check optional editor context while holding the same report lock as draft writes."""
    if report.status not in WORKING_STATUSES:
        raise ClinicalError(409, "report_not_editable")
    if report.status in REVISION_STATUSES:
        raise ClinicalError(409, "revision_identity_protected")
    stored = session.get(db.ReportDraft, report.id)
    lease = session.get(db.EditingLock, report.id)
    principal = session.info.get("principal")
    codes = live_permissions(session, actor) if principal is not None else frozenset()
    if principal is not None and "case.prepare" not in codes:
        raise ClinicalError(403, "permission_denied")
    if principal is not None and not can_edit(report, actor, codes):
        if command.lease_id is not None or command.draft_revision is not None:
            raise ClinicalError(403, "permission_denied")
        if lease is not None and lease.expires_at > _now(session):
            raise ClinicalError(409, "editing_lease_held")
        if report.status not in PREPARATION_STATUSES:
            raise ClinicalError(409, "report_not_editable")
        return stored
    if stored is not None or (lease is not None and lease.expires_at > _now(session)) or command.lease_id is not None:
        _lease(session, report.id, actor, command.lease_id)
    if stored is not None and command.draft_revision != stored.revision:
        raise ClinicalError(409, "stale_draft_revision", revision=stored.revision)
    if stored is None and command.draft_revision is not None:
        raise ClinicalError(409, "draft_revision_not_applicable")
    return stored


def _set_status(session, report, status, actor, reason, *, version_id=None):
    previous = report.status
    report.status = status
    report.modified_at = func.clock_timestamp()
    report.modified_by = actor
    audit(session, actor, "report.status_change", "report", report.id, report=report.id,
          details={"previous": previous, "status": status, "reason": reason,
                   **({"version_id": version_id} if version_id else {}),
                   "changes": changes_between({"status": previous}, {"status": status})})


def change_report_status(session, report_id, command, actor, principal):
    if "report.authorize" not in principal.permissions:
        raise ClinicalError(403, "permission_denied")
    with session.begin():
        report, stored = _access(session, report_id, command, actor)
        if session.info.get("principal") is not None and "report.authorize" not in live_permissions(session, actor):
            raise ClinicalError(403, "permission_denied")
        if REVIEW_TRANSITIONS.get(report.status) != command.status:
            raise ClinicalError(409, "invalid_report_status_transition")
        _set_status(session, report, command.status, actor, "manual")
        result = draft_details(session, report, stored)
    return result


def _clinical_content(draft):
    case = draft.case.model_dump(exclude={"specimens"})
    specimens = [specimen.model_dump(exclude={"expanded_findings", "findings_review_required", "template_specimen_name"})
                 for specimen in draft.case.specimens]
    return draft.sections, draft.report_date, case, specimens


def _write(session, report, stored, draft, actor, *, operation="save", save_id=None, audit_content=True, envelope_updates=None):
    draft = ReportDraft.model_validate(draft.model_dump(mode="json"))
    previous = _working_wire(session, report, stored)
    if report.status == ReportStatus.ADDENDUM_IN_PROGRESS and draft.model_dump(
        exclude={"supplementary_findings"}
    ) != previous.model_dump(exclude={"supplementary_findings"}):
        raise ClinicalError(409, "addendum_original_protected")
    session.info.setdefault("audit_correlation", save_id or uuid4())
    if report.status == ReportStatus.READY_FOR_REVIEW and _clinical_content(previous) != _clinical_content(draft):
        _set_status(session, report, ReportStatus.DRAFT, actor, "clinical_content_changed")
    changes = draft_changes(previous, draft) if audit_content else []
    if previous.supplementary_findings != draft.supplementary_findings:
        changes.append({"field": "supplementary_findings", "previous": previous.supplementary_findings,
                        "new": draft.supplementary_findings})
    if previous.carried_findings != draft.carried_findings:
        changes.extend(changes_between(
            {f"carried_finding_{item.number}": item.model_dump() for item in previous.carried_findings},
            {f"carried_finding_{item.number}": item.model_dump() for item in draft.carried_findings},
        ))
    if changes:
        audit(session, actor, "draft." + operation, "report", report.id, report=report.id,
              details={"changes": changes, "revision": stored.revision + 1})
    payload = _envelope(session, draft, stored)
    if envelope_updates:
        payload.update(envelope_updates)
    _change(session, report.id, actor, operation, stored.revision, stored.payload, stored.revision + 1, payload,
            save_id=save_id)
    stored.payload = payload
    stored.revision += 1
    stored.modified_at = func.clock_timestamp()
    stored.modified_by = actor
    session.flush()
    session.refresh(stored)
    return draft_details(session, report, stored)


def correct_case(session, case_id, command, actor, timezone):
    with session.begin():
        report = record(session, db.Report, report_for_case(session, case_id).id, lock=True)
        stored = _conditional_access(session, report, command, actor)
        case = record(session, db.Case, case_id, lock=True)
        apply_case_correction(session, case, report, command, actor, timezone)
        result = case_details(session, case)
        result["draft_revision"] = None
        if stored is not None:
            result["draft_revision"] = _write(
                session, report, stored, _reconstruct(session, report, _wire(stored)), actor, audit_content=False,
            )["revision"]
    return result


def register_specimen(session, case_id, command, actor, timezone):
    with session.begin():
        report = _lock_report(session, report_for_case(session, case_id).id)
        if report.status == "amendment_in_progress":
            raise ClinicalError(409, "amendment_workflow_required")
        stored = _conditional_access(session, report, command, actor)
        case = record(session, db.Case, case_id, lock=True)
        position = max((row.position for row in case_specimens(session, case_id)), default=-1) + 1
        result = fields(insert_specimen(
            session, case, report, command, actor, timezone, identity=uuid4(), position=position,
        ))
        result["draft_revision"] = None
        if stored is not None:
            result["draft_revision"] = _write(
                session, report, stored, _reconstruct(session, report, _wire(stored)), actor, audit_content=False,
            )["revision"]
    return result


def _support_removed(current, submitted):
    before = {item.id: item for item in current.case.specimens}
    after = {item.id: item for item in submitted.case.specimens}
    if before.keys() - after.keys():
        return True
    for identity, specimen in before.items():
        before_sections = specimen.sections.model_dump()
        after_sections = after[identity].sections.model_dump()
        if any(value.strip() and not after_sections[name].strip() for name, value in before_sections.items()):
            return True
    old_forms = {item.id for item in current.template_contributions if item.owner.scope == "specimen"}
    return bool(old_forms - {item.id for item in submitted.template_contributions})


def save_draft(session, report_id, command, actor):
    with session.begin():
        report, stored = _access(session, report_id, command, actor)
        current = _reconstruct(session, report, _working_wire(session, report, stored))
        _validate_save(session, report, command.draft, current)
        if report.status == ReportStatus.ADDENDUM_IN_PROGRESS:
            return _write(session, report, stored, command.draft, actor, save_id=command.save_id)
        principal = session.info.get("principal")
        name = (principal.name if principal and principal.has_role("Pathologist")
                else current.reporting_pathologist)
        draft = command.draft.model_copy(update={"reporting_pathologist": current.reporting_pathologist,
                                               "pathologist_title": current.pathologist_title}) if principal else command.draft
        previous = {item.id: item for item in current.case.specimens}
        for item in draft.case.specimens:
            before = previous.get(item.id)
            if before is not None and _identity_changed(before, item):
                affected = _has_findings(current, before) or bool(current.sections.diagnosis.strip())
                if affected and item.id not in command.confirm_provisional_identity_changes:
                    raise ClinicalError(409, "confirm_specimen_identity_change")
                if affected:
                    draft = _replace_specimen(draft, item.model_copy(update={"findings_review_required": True}),
                                              diagnosis_review=bool(draft.sections.diagnosis.strip()))
        draft = draft.model_copy(update={"diagnosis_review_required": bool(draft.sections.diagnosis.strip()) and (
            draft.diagnosis_review_required or current.diagnosis_review_required or _support_removed(current, draft)
        )})
        if principal and (_clinical_content(current) != _clinical_content(draft) or draft_changes(current, draft)):
            draft = draft.model_copy(update={"reporting_pathologist": name})
        result = _write(session, report, stored, draft, actor, save_id=command.save_id)
    return result


def discard_draft(session, report_id, command, actor):
    with session.begin():
        session.info.setdefault("audit_correlation", uuid4())
        report, stored = _access(session, report_id, command, actor)
        if report.status in REVISION_STATUSES or stored.base_version_id is not None:
            raise ClinicalError(409, "amendment_workflow_required")
        if report.status == ReportStatus.READY_FOR_REVIEW:
            _set_status(session, report, ReportStatus.DRAFT, actor, "draft_discarded")
        _change(session, report_id, actor, "discard", stored.revision, stored.payload, stored.revision + 1, None)
        session.delete(stored)
        session.execute(delete(db.EditingLock).where(db.EditingLock.report_id == report_id))


def _replace_specimen(draft, replacement, *, diagnosis_review):
    return draft.model_copy(update={
        "case": draft.case.model_copy(update={
            "specimens": tuple(replacement if item.id == replacement.id else item for item in draft.case.specimens),
        }),
        "diagnosis_review_required": draft.diagnosis_review_required or diagnosis_review,
    })


def reset_specimen(session, report_id, specimen_id, command, actor):
    with session.begin():
        report, stored = _access(session, report_id, command, actor)
        draft = _reconstruct(session, report, _working_wire(session, report, stored))
        specimen = next((item for item in draft.case.specimens if item.id == specimen_id), None)
        if specimen is None:
            raise ClinicalError(404, "record_not_found")
        diagnosis_review = bool(draft.sections.diagnosis.strip()) and _has_findings(draft, specimen)
        replacement = specimen.model_copy(update={
            "sections": DraftSpecimenSections(), "expanded_findings": (), "findings_review_required": False,
        })
        draft = _replace_specimen(draft, replacement, diagnosis_review=diagnosis_review).model_copy(update={
            "template_contributions": tuple(
                item for item in draft.template_contributions
                if item.owner.scope == "report" or item.owner.specimen_id != specimen_id
            ),
        })
        result = _write(session, report, stored, draft, actor, operation="reset_specimen")
    return result


def acknowledge_diagnosis_review(session, report_id, command, actor):
    with session.begin():
        report, stored = _access(session, report_id, command, actor)
        draft = _reconstruct(session, report, _working_wire(session, report, stored))
        draft = draft.model_copy(update={"diagnosis_review_required": False})
        result = _write(session, report, stored, draft, actor, operation="acknowledge_diagnosis_review")
    return result


def promote_specimen(session, report_id, command, actor, timezone):
    with session.begin():
        report, stored = _access(session, report_id, command, actor)
        if report.status in REVISION_STATUSES:
            raise ClinicalError(409, "revision_identity_protected")
        draft = _reconstruct(session, report, _wire(stored))
        provisional = next((item for item in draft.case.specimens if item.id == command.provisional_id), None)
        if provisional is None or session.get(db.Specimen, command.provisional_id) is not None:
            raise ClinicalError(409, "invalid_provisional_specimen")
        case = record(session, db.Case, report.case_id, lock=True)
        rows = case_specimens(session, case.id)
        specimen = insert_specimen(session, case, report, command, actor, timezone, identity=provisional.id,
                                   position=max((row.position for row in rows), default=-1) + 1)
        replacement = _merge_registered(provisional, specimen)
        if _identity_changed(provisional, replacement) and _has_findings(draft, provisional):
            raise ClinicalError(409, "correct_provisional_identity_before_registration")
        draft = _replace_specimen(draft, replacement, diagnosis_review=(
            provisional.identifier != replacement.identifier and bool(draft.sections.diagnosis.strip())
        ))
        result = _write(session, report, stored, draft, actor)
    return result


def _identity_changed(before, after):
    def normalized(item):
        return tuple(" ".join((value or "").casefold().split()) for value in (
            item.specimen_name, item.template_specimen_name, item.specimen_type, item.anatomical_source,
        ))
    return normalized(before) != normalized(after)


def _has_findings(draft, specimen):
    return any(value.strip() for value in specimen.sections.model_dump().values()) or any(
        item.owner.scope == "specimen" and item.owner.specimen_id == specimen.id for item in draft.template_contributions
    )


def correct_specimen(session, case_id, specimen_id, command, actor, timezone):
    with session.begin():
        identity = report_for_case(session, case_id).id
        report, stored = _access(session, identity, command, actor)
        case = record(session, db.Case, case_id, lock=True)
        specimen = record(session, db.Specimen, specimen_id, lock=True)
        if specimen.case_id != case_id or specimen.removed_at is not None:
            raise ClinicalError(409, "invalid_specimen_ownership")
        draft = _reconstruct(session, report, _wire(stored))
        previous = next(item for item in draft.case.specimens if item.id == specimen_id)
        changes, exception = specimen_values(
            session, case, command, timezone, identity=specimen_id, identifier=specimen.identifier, allocate=False,
        )
        updated = previous.model_copy(update=changes)
        changed = _identity_changed(previous, updated)
        affected = changed and (_has_findings(draft, previous) or bool(draft.sections.diagnosis.strip()))
        if affected and not command.confirm_identity_change:
            raise ClinicalError(409, "confirm_specimen_identity_change")
        if affected:
            updated = updated.model_copy(update={"findings_review_required": True})
        for name, value in changes.items():
            setattr(specimen, name, value)
        specimen.modified_at = func.clock_timestamp()
        specimen.modified_by = actor
        revised = _replace_specimen(draft, updated, diagnosis_review=changed and bool(draft.sections.diagnosis.strip()))
        entries = draft_changes(draft, revised)
        if entries or exception:
            details = {"changes": entries}
            if exception:
                details["chronology_exception"] = exception
            audit(session, actor, "specimen.correct", "specimen", specimen_id, patient=case.patient_id, report=report.id,
                  details=details)
        result = _write(session, report, stored, revised, actor, audit_content=False)
    return result


def reorder_specimens(session, case_id, command, actor):
    with session.begin():
        identity = report_for_case(session, case_id).id
        report, stored = _access(session, identity, command, actor)
        draft = _reconstruct(session, report, _wire(stored))
        rows = {row.id: row for row in case_specimens(session, case_id)}
        if set(command.specimen_ids) != set(rows) or len(command.specimen_ids) != len(rows):
            raise ClinicalError(422, "invalid_specimen_order")
        changes = []
        for position, identifier in enumerate(command.specimen_ids):
            row = rows[identifier]
            if row.position != position:
                changes.append({"field": "position", "specimen_id": identifier, "previous": row.position, "new": position})
            row.position, row.modified_by, row.modified_at = position, actor, func.clock_timestamp()
        session.flush()
        if changes:
            audit(session, actor, "specimen.reorder", "case", case_id, report=report.id, details={"changes": changes})
        result = _write(session, report, stored, _reconstruct(session, report, draft), actor, audit_content=False)
    return result
