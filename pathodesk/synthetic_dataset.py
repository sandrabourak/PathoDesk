"""Explicit local seed command using the persistent clinical services."""

import argparse
from collections import Counter
from dataclasses import asdict
from datetime import timedelta
from decimal import Decimal
import json
import os
from pathlib import Path
from time import sleep
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

from sqlalchemy import func, select, text
from sqlalchemy.engine import make_url

from . import clinical_cases, clinical_drafts, clinical_patients, db_models as db
from .clinical_commands import CorrectSpecimen, DirectRegisterSpecimen, RegisterCase, SavePersistentDraft
from .clinical_repository import ClinicalError, audit
from .db_config import DEMO_DATABASE, DEMO_ROLE, RuntimeDatabaseSettings, create_database_engine
from .db_runtime import DatabaseFailure, DatabaseRuntime
from .diagnosis import append_specimen_diagnosis
from .drafts import DraftReportSections, DraftSpecimenSections, DraftTemplateContribution, ReportDraft
from .synthetic_plan import build_plan
from .synthetic_scenarios import ORGANIZATIONS, PATHOLOGISTS, PHYSICIANS, SCENARIOS
from .templates import Template, generate_text, load_templates


GROSS_TEMPLATE = "g085_general_mucosal_biopsy_gross"
DATASET_ACTOR_USERNAME = "pathodesk-step11-development"
LOCK = 147915223


def check_target(settings, target):
    pair = (settings.url.database, settings.url.username)
    if target == "development" and pair == ("pathodesk", "pathodesk_app") and settings.schema == "pathodesk":
        return
    if target == "test" and pair == ("pathodesk_test", "pathodesk_test_app"):
        suffix = settings.schema.removeprefix("pathodesk_test_")
        if settings.schema.startswith("pathodesk_test_") and len(suffix) == 32 and all(c in "0123456789abcdef" for c in suffix):
            return
    if target == "demo" and pair == (DEMO_DATABASE, DEMO_ROLE):
        prefix = "pathodesk_demo_stage_"
        suffix = settings.schema.removeprefix(prefix)
        if settings.schema.startswith(prefix) and len(suffix) == 32 and all(c in "0123456789abcdef" for c in suffix):
            return
    raise ValueError("Select the approved development database or a UUID-named disposable test schema using its restricted login.")


def provision_organizations(connection):
    connection.execute(select(text(f"pg_advisory_xact_lock({LOCK})")))
    for i, name in enumerate(ORGANIZATIONS):
        matches = connection.execute(select(db.Organization.id, db.Organization.is_active)
                                     .where(db.Organization.name == name)).all()
        if len(matches) > 1 or (matches and not matches[0].is_active):
            raise ValueError(f"Resolve the existing organization named {name} before seeding.")
        if not matches:
            connection.execute(db.Organization.__table__.insert().values(
                name=name, is_active=True, referral_eligible=True, email=f"referrals-{i + 1}@example.invalid",
            ))


def _archive(session):
    local = load_templates().get(GROSS_TEMPLATE)
    if local is None:
        return None
    definition = session.scalar(select(db.TemplateVersion.definition).join(db.Template)
                                .where(db.Template.template_key == GROSS_TEMPLATE,
                                       db.TemplateVersion.version == local.version))
    archived = Template.model_validate(definition) if definition else None
    return archived if archived == local else None


def _gross_form(template, entry, draft, specimen, mode):
    if not template or not entry:
        return None
    inputs = {
        "tissue_status": {"choices": ["Tissue identified"], "other": ""},
        "count_basis": {"choices": ["Exact"], "other": ""},
        "fragment_count": "2", "fragment_size_range": ("2", "3"),
    }
    selections = {"tissue_status": "Tissue identified", "count_basis": "Exact",
                  "fragment_count": 2, "fragment_size_range": [Decimal(2), Decimal(3)]}
    try:
        generated = generate_text(template, selections, mode=mode)
    except ValueError:
        return None
    return DraftTemplateContribution(
        id=uuid4(), report_id=draft.id, template_id=template.id, template_version=template.version,
        section=template.section, owner={"scope": "specimen", "specimen_id": specimen.id},
        context={"specimen_id": specimen.id, "specimen_identifier": specimen.identifier, "catalog_name": entry.name,
                 "specimen_type": entry.specimen_type, "anatomical_source": entry.anatomical_source},
        optional=("fragment_size_range",), inputs=inputs, mode=mode, generated_text=generated, inserted_text=generated,
        location={"kind": "intact", "start": 0, "end": len(generated.encode("utf-16-le")) // 2},
    )


def _specimens(case):
    for position in range(case.count):
        if case.scenario.key == "colonic-surveillance":
            site = ("Caecum", "Ascending colon", "Transverse colon", "Descending colon", "Sigmoid colon", "Rectum")[position % 6]
            yield case.scenario, f"{site} biopsy, mapping jar {position + 1}" if case.count > 1 else "Colonic biopsy"
        elif position == 0:
            yield case.scenario, case.scenario.specimen
        elif case.scenario.key in {"breast-core", "breast-excision", "fibroadenoma"}:
            companion = SCENARIOS["Breast"][2]
            yield companion, f"Separate breast nodule biopsy, site {position + 1}"
        elif case.scenario.key in {"kidney", "bladder", "prostate"}:
            companion = case.scenario
            yield companion, f"{companion.specimen}, separately submitted sample {position + 1}"
        else:
            yield case.scenario, f"{case.scenario.specimen}, site {position + 1}"


def _register_patient(session, command, actor, today, generated_patients):
    try:
        return clinical_patients.register_patient(session, command, actor, today)
    except ClinicalError as error:
        matches = {item["id"] for item in error.detail.get("matches", ())}
        if error.detail["code"] != "potential_duplicates" or not matches or not matches <= generated_patients:
            raise
        # Both identities are deliberately distinct entries in the fictional roster.
        return clinical_patients.register_patient(
            session, command.model_copy(update={"confirmed_matches": tuple(sorted(matches))}), actor, today,
        )


def _write_case(session, actor, timezone, patient_id, case, index, organization_ids, template):
    registered = clinical_cases.register_case(session, patient_id, RegisterCase(
        date_received=case.received, organization_id=organization_ids[index % len(organization_ids)],
        requesting_physician=PHYSICIANS[index % len(PHYSICIANS)], requesting_service=case.domain,
    ), actor, timezone)
    report_id = registered["report_id"]
    specimens = list(_specimens(case))
    entry = next((item for item in template.applicability.specimen_names if item.name == case.scenario.catalog), None) if template else None
    for position, (_, name) in enumerate(specimens):
        catalog = entry if position == 0 and entry and entry.name == name else None
        clinical_drafts.register_specimen(session, registered["id"], DirectRegisterSpecimen(
            specimen_name=name, collection_date=case.received - timedelta(days=1),
            fixative_preservation="10% neutral buffered formalin", template_specimen_name=catalog.name if catalog else None,
            specimen_type=catalog.specimen_type if catalog else None, anatomical_source=catalog.anatomical_source if catalog else None,
            prenatal_reason="Placental material collected before the recorded fictional date of birth." if case.prenatal else None,
        ), actor, timezone)
    lease = clinical_drafts.acquire_lease(session, report_id, actor)["lease_id"]
    contribution_count = 0
    try:
        stored = clinical_drafts.create_draft(session, report_id, actor, lease)
        if case.completeness != "new":
            draft = stored["draft"]
            contributions = []
            updated = []
            diagnosis = ""
            for position, (specimen, (scenario, _)) in enumerate(zip(draft.case.specimens, specimens, strict=True)):
                form = _gross_form(template, entry, draft, specimen, "synoptic" if index % 2 else "narrative") if position == 0 else None
                if form:
                    contributions.append(form)
                full = case.completeness == "full"
                sections = DraftSpecimenSections(
                    gross_description=form.inserted_text if form else scenario.gross,
                    microscopic_description=scenario.microscopy if full or (case.completeness == "partial" and position == 0) else "",
                    immunohistochemistry=scenario.ihc if full else "", special_stains=scenario.stains if full else "",
                    molecular_studies=scenario.molecular if full else "",
                )
                if full:
                    diagnosis = append_specimen_diagnosis(diagnosis, specimen.model_dump(), scenario.diagnosis, specimen.identifier)
                updated.append(specimen.model_copy(update={"sections": sections, "expanded_findings": tuple(
                    key for key in ("immunohistochemistry", "special_stains", "molecular_studies") if getattr(sections, key)
                )}))
            draft = ReportDraft.model_validate({
                **draft.model_dump(), "case": {**draft.case.model_dump(), "specimens": updated},
                "reporting_pathologist": PATHOLOGISTS[index % len(PATHOLOGISTS)] if case.completeness in {"partial", "full"} else "",
                "sections": DraftReportSections(diagnosis=diagnosis, clinical_information=case.scenario.indication,
                                                comments="Sampling is limited to the tissue submitted.\nCorrelate with the endoscopic findings."
                                                if case.count >= 26 else ""),
                "template_contributions": contributions,
            })
            stored = clinical_drafts.save_draft(session, report_id, SavePersistentDraft(
                lease_id=lease, revision=stored["revision"], draft=draft,
            ), actor)
            contribution_count = len(contributions)
            if case.count >= 26 and diagnosis:
                # The deliberately reviewed mapping label preserves site and ownership.
                specimen = draft.case.specimens[0]
                clinical_drafts.correct_specimen(session, registered["id"], specimen.id, CorrectSpecimen(
                    specimen_name=f"{specimen.specimen_name} (site confirmed)", collection_date=specimen.collection_date,
                    fixative_preservation=specimen.fixative_preservation, confirm_identity_change=True,
                    lease_id=lease, revision=stored["revision"],
                ), actor, timezone)
    finally:
        clinical_drafts.release_lease(session, report_id, actor, lease)
    return registered["accession_number"], contribution_count


def summary(plan):
    cases = [case for patient in plan for case in patient.cases]
    return {
        "patients": len(plan), "cases": len(cases), "specimens": sum(case.count for case in cases),
        "domains": Counter(case.domain for case in cases),
        "completeness": Counter(case.completeness for case in cases),
        "complexity": Counter(case.complexity for case in cases),
        "specimens_per_case": Counter(case.count for case in cases),
    }


def _resume_index(session, begin, plan, index_path):
    """Resume only from a checkpoint accounting for every committed registration."""
    events = session.execute(select(db.AuditEvent.resource_type, db.AuditEvent.resource_id).where(
        db.AuditEvent.actor_id == begin.actor_id, db.AuditEvent.occurred_at >= begin.occurred_at,
        db.AuditEvent.action.in_(("patient.register", "case.register")),
    )).all()
    patient_ids = {identity for kind, identity in events if kind == "patient"}
    case_ids = {identity for kind, identity in events if kind == "case"}
    registered_cases = {case.accession_number: case for case in session.scalars(
        select(db.Case).where(db.Case.id.in_(case_ids))
    )}
    draft_cases = set(session.scalars(select(db.Report.case_id).join(db.ReportDraft).where(db.Report.case_id.in_(case_ids))))
    specimen_counts = dict(session.execute(select(db.Specimen.case_id, func.count()).where(
        db.Specimen.case_id.in_(case_ids), db.Specimen.removed_at.is_(None)
    ).group_by(db.Specimen.case_id)).all())
    for candidate in (index_path.with_suffix(".tmp"), index_path):
        if not candidate.exists():
            continue
        try:
            checkpoint = json.loads(candidate.read_text(encoding="utf-8"))
            patients = checkpoint["patients"]
            if checkpoint["dataset"] != str(begin.resource_id) or not 0 <= len(patients) <= len(plan):
                continue
            accounted_patients = set()
            accounted_cases = set()
            for position, row in enumerate(patients):
                identity = UUID(row["patient_id"])
                accounted_patients.add(identity)
                expected = plan[position]
                committed = row["cases"]
                if len(committed) > len(expected.cases) or (
                    len(committed) < len(expected.cases) and position != len(patients) - 1
                ):
                    break
                for actual, planned in zip(committed, expected.cases):
                    case = registered_cases[actual["accession"]]
                    if (case.patient_id != identity or case.date_received != planned.received
                        or actual["scenario"] != planned.scenario.key or case.requesting_service != planned.domain
                        or actual["count"] != planned.count or specimen_counts.get(case.id) != planned.count
                        or case.id not in draft_cases):
                        break
                    accounted_cases.add(case.id)
                else:
                    continue
                break
            else:
                if (accounted_patients == patient_ids and accounted_cases == case_ids
                    and len(accounted_patients) == len(patients)
                    and len(accounted_cases) == sum(len(row["cases"]) for row in patients)):
                    return checkpoint
        except (KeyError, ValueError, TypeError):
            continue
    raise ValueError("No checkpoint accounts for all committed registrations. The existing dataset was left untouched.")


def populate(runtime, target, seed, plan, index_path, *, resume=False, progress=print):
    check_target(runtime.settings, target)
    runtime.verify_ready()
    fingerprint = uuid5(NAMESPACE_URL, f"pathodesk/synthetic-dataset/v1/{seed}/{len(plan)}/{sum(len(p.cases) for p in plan)}")
    index = {"dataset": str(fingerprint), "seed": seed, "state": "running", "plan": summary(plan),
             "patients": [], "template_contributions": 0}
    index_path = Path(index_path)
    index_path.parent.mkdir(parents=True, exist_ok=True)

    def checkpoint():
        temporary = index_path.with_suffix(".tmp")
        temporary.write_text(json.dumps(index, ensure_ascii=False, indent=2), encoding="utf-8")
        for attempt in range(10):
            try:
                temporary.replace(index_path)
                return
            except PermissionError:
                if attempt == 9:
                    raise ValueError("The local index is locked. Close readers and rerun with --resume.") from None
                sleep(0.15 * (attempt + 1))

    with runtime.engine.connect() as lock:
        if not lock.scalar(select(text(f"pg_try_advisory_lock({LOCK})"))):
            raise ValueError("Another dataset or organization provisioning is running.")
        lock.commit()
        try:
            with runtime.session() as session, session.begin():
                actor = session.scalar(select(db.User.id).where(db.User.username == DATASET_ACTOR_USERNAME, db.User.is_active))
                if actor is None:
                    raise ValueError("The approved active offline synthetic dataset actor is required.")
                markers = {event.action: event for event in session.scalars(
                    select(db.AuditEvent).where(db.AuditEvent.resource_id == fingerprint)
                )}
                if "synthetic_dataset.complete" in markers:
                    progress("This dataset is already complete. No records were written.")
                    return None
                if "synthetic_dataset.begin" in markers:
                    if not resume:
                        raise ValueError("An interrupted dataset with this identity already exists. Review the local index and use --resume.")
                    index = _resume_index(session, markers["synthetic_dataset.begin"], plan, index_path)
                elif resume:
                    raise ValueError("No interrupted dataset was found for this seed and size.")
                elif index_path.exists():
                    raise ValueError("The scenario index already exists. Preserve it and select a distinct local index path.")
                organization_ids = []
                for name in ORGANIZATIONS:
                    ids = session.scalars(select(db.Organization.id).where(db.Organization.name == name, db.Organization.is_active)).all()
                    if len(ids) != 1:
                        raise ValueError(f"Provision the single active organization {name} before seeding.")
                    organization_ids.append(ids[0])
                template = _archive(session)
                today = clinical_cases.local_date(session, runtime.settings.lab_timezone)
                if any(case.received > today for patient in plan for case in patient.cases):
                    raise ValueError("The dataset cannot be registered before its fictional receipt dates.")
                if not resume:
                    audit(session, actor, "synthetic_dataset.begin", "synthetic_dataset", fingerprint,
                          details={"seed": seed, "patients": len(plan), "cases": index["plan"]["cases"]})
            checkpoint()
            generated_patients = {UUID(row["patient_id"]) for row in index["patients"]}
            case_index = 0
            with runtime.session() as session:
                for position, patient in enumerate(plan):
                    if position < len(index["patients"]):
                        patient_row = index["patients"][position]
                        patient_id = UUID(patient_row["patient_id"])
                    else:
                        person = _register_patient(session, patient.registration, actor, today, generated_patients)
                        patient_id = person["id"]
                        generated_patients.add(patient_id)
                        patient_row = {"name": " ".join(part for part in (person["first_name"], person["middle_names"],
                                                                         person["last_name"]) if part),
                                       "patient_id": str(patient_id), "cases": []}
                        index["patients"].append(patient_row)
                        checkpoint()
                    case_index += len(patient_row["cases"])
                    for case in patient.cases[len(patient_row["cases"]):]:
                        accession, forms = _write_case(session, actor, runtime.settings.lab_timezone, patient_id,
                                                       case, case_index, organization_ids, template)
                        patient_row["cases"].append({**asdict(case), "scenario": case.scenario.key,
                                                     "received": case.received.isoformat(), "accession": accession,
                                                     "saved_forms": forms})
                        index["template_contributions"] += forms
                        case_index += 1
                        checkpoint()
                    if len(generated_patients) % 10 == 0:
                        progress(f"Registered {len(generated_patients)} patients and {case_index} cases.")
                with session.begin():
                    audit(session, actor, "synthetic_dataset.complete", "synthetic_dataset", fingerprint,
                          details={"cases": case_index, "templates": index["template_contributions"]})
            index["state"] = "complete"
            checkpoint()
            return index
        finally:
            lock.execute(select(text(f"pg_advisory_unlock({LOCK})")))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", choices=("development", "test"))
    parser.add_argument("--profile", choices=("default", "small"), default="default")
    parser.add_argument("--patients", type=int)
    parser.add_argument("--cases", type=int)
    parser.add_argument("--seed", type=int, default=13)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--provision-organizations", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.provision_organizations:
            if args.dry_run or args.target != "development":
                raise ValueError("Organization provisioning explicitly requires --target development.")
            url = make_url(os.environ.get("PATHODESK_DATABASE_URL", ""))
            if (url.drivername, url.host, url.port, url.database, url.username) != (
                "postgresql+psycopg", "127.0.0.1", 5432, "pathodesk", "pathodesk_migrator",
            ) or url.query:
                raise ValueError("Use the existing local migration-owner connection for organization provisioning.")
            engine = create_database_engine()
            try:
                with engine.begin() as connection:
                    connection.execute(text("SET LOCAL search_path TO pathodesk, pg_catalog, pg_temp"))
                    provision_organizations(connection)
            finally:
                engine.dispose()
            print("The five fictional referring organizations are available.")
            return
        patients, cases = (100, 250) if args.profile == "default" else (8, 12)
        plan = build_plan(args.seed, patients if args.patients is None else args.patients, cases if args.cases is None else args.cases)
        print(json.dumps(summary(plan), indent=2))
        if args.dry_run:
            return
        if args.target is None:
            raise ValueError("Select an explicit local target before writing records.")
        if args.target == "development":
            settings = RuntimeDatabaseSettings.from_environment()
        else:
            from .db_config import laboratory_timezone
            settings = RuntimeDatabaseSettings(make_url(os.environ.get("PATHODESK_DATABASE_URL", "")),
                                               os.environ.get("PATHODESK_DATABASE_SCHEMA", ""), laboratory_timezone())
        check_target(settings, args.target)
        runtime = DatabaseRuntime(settings)
        try:
            index_path = Path("local-data") / f"synthetic-{settings.schema}-{args.seed}-{len(plan)}-{summary(plan)['cases']}.json"
            result = populate(runtime, args.target, args.seed, plan, index_path, resume=args.resume)
            if result:
                print(f"Finished with {result['template_contributions']} confirmed forms. Scenario index: {index_path}")
        finally:
            runtime.close()
    except (ValueError, DatabaseFailure) as error:
        parser.exit(1, f"Dataset stopped: {error}\n")


if __name__ == "__main__":
    main()
