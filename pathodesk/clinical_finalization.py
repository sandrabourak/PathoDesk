"""Authorize and internally issue an immutable initial report version."""

from uuid import uuid4

from sqlalchemy import delete, select

from . import clinical_drafts as drafts, db_models as db
from .authorization import live_permissions
from .clinical_cases import specimen_chronology_exceptions
from .clinical_patients import check_validation
from .clinical_repository import ClinicalError, assignment_details, audit, record
from .drafts import DraftCase, DraftPatient, DraftSpecimen, DraftSpecimenSections, ReportDraft
from .permissions import OPERATING_LAB
from .report_lifecycle import AUTHORIZATION_STATUSES, ReportStatus
from .templates import Template, generate_text
from .workflow_validation import ExaminationContext, completed_specimen_name, validate_finalization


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
        if "report.authorize" not in live_permissions(session, actor):
            raise ClinicalError(403, "permission_denied")
        if report.status not in AUTHORIZATION_STATUSES or stored.base_version_id is not None:
            raise ClinicalError(409, "report_cannot_be_finalized")
        if session.scalar(select(db.ReportVersion.id).where(db.ReportVersion.report_id == report.id).limit(1)):
            raise ClinicalError(409, "report_version_already_exists")
        case = record(session, db.Case, report.case_id)
        patient = session.get(db.Patient, case.patient_id, with_for_update={"read": True})
        signer = session.get(db.User, actor, with_for_update={"read": True}, populate_existing=True)
        persisted = drafts._wire(stored)
        current = drafts._reconstruct(session, report, persisted)
        drafts._validate_save(session, report, persisted, current)
        if persisted != current:
            raise ClinicalError(409, "finalization_content_changed")
        if not current.case.specimens or len(current.case.specimens) != len(drafts.case_specimens(session, case.id)):
            raise ClinicalError(422, "finalization_registered_specimens_required")
        pathologist = f"{signer.first_name} {signer.last_name}".strip()
        current = current.model_copy(update={"reporting_pathologist": pathologist, "pathologist_title": signer.professional_title})
        templates = _saved_templates(session, current, stored)
        laboratory = record(session, db.Laboratory, OPERATING_LAB)
        version_id = uuid4()
        completed_at = drafts._now(session)
        version = db.ReportVersion(
            id=version_id, report_id=report.id, case_id=case.id, version_number=1,
            completed_at=completed_at, completed_by=actor, report_date=current.report_date,
            reporting_pathologist_id=actor, reporting_pathologist_name=pathologist, pathologist_title=signer.professional_title,
            patient_snapshot=current.patient.model_dump(mode="json"),
            case_snapshot=current.case.model_dump(mode="json", exclude={"specimens"}) | {
                "registered_at": case.created_at.isoformat(),
                "referring_organization_name": case.referring_organization_name,
            },
            letterhead_snapshot=_letterhead(laboratory, timezone), template_contributions_snapshot=templates,
            review_state_snapshot={"diagnosis_review_required": current.diagnosis_review_required,
                                   "assignment": {key: str(value) if value is not None else None
                                                  for key, value in assignment_details(session, report).items()},
                                   "draft_revision": stored.revision},
            **current.sections.model_dump(),
        )
        session.add(version)
        session.flush()
        prenatal = {}
        for position, specimen in enumerate(current.case.specimens):
            name = completed_specimen_name(specimen)
            if name is None:
                raise ClinicalError(422, "finalization_specimen_name_required", specimen_id=specimen.id)
            if specimen.collection_date and patient.birth_date and specimen.collection_date < patient.birth_date:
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
        version.sealed_at = drafts._now(session)
        session.flush()
        authorized_at = drafts._now(session)
        today = authorized_at.astimezone(timezone).date()
        identities = frozenset(item.id for item in current.case.specimens)
        check_validation(validate_finalization(
            current, today=today, finalized_on=today, accession_source="external",
            examination=ExaminationContext(reportable_specimens=identities, diagnosis_covers=identities,
                                           reviewed_diagnosis=True),
            sealed_version=True, authorization_confirmed=True, exceptions=patient.demographic_exceptions,
            prenatal_reasons=prenatal,
        ))
        authorization = db.ReportVersionAuthorization(
            report_version_id=version_id, authorized_at=authorized_at, authorized_by=actor,
            issued_at=drafts._now(session), issued_by=actor,
        )
        session.add(authorization)
        drafts._set_status(session, report, ReportStatus.FINALIZED, actor, "initial_authorization", version_id=version_id)
        for action in ("report.finalize", "report.authorize", "report.issue"):
            audit(session, actor, action, "report_version", version_id, patient=patient.id, report=report.id,
                  details={"version_id": version_id})
        session.execute(delete(db.EditingLock).where(db.EditingLock.report_id == report.id))
        session.flush()
        result = version_document(session, version, authorization)
    return result


def issued_snapshot(session, report_id, *, allow_missing=False):
    result = session.execute(
        select(db.ReportVersion, db.ReportVersionAuthorization)
        .join(db.ReportVersionAuthorization)
        .where(db.ReportVersion.report_id == report_id, db.ReportVersion.sealed_at.is_not(None),
               db.ReportVersionAuthorization.issued_at.is_not(None), db.ReportVersion.letterhead_snapshot["codec"].as_string() == "1")
        .order_by(db.ReportVersion.version_number.desc()).limit(1)
    ).one_or_none()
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
    return {"draft": draft, "version_id": version.id, "authorized_at": authorization.authorized_at,
            "issued_at": authorization.issued_at, "letterhead": version.letterhead_snapshot}
