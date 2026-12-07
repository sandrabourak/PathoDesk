"""Verify the committed seed cohort using one read-only database snapshot."""

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import sys
from uuid import UUID

from sqlalchemy import select, text

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pathodesk import db_models as db
from pathodesk.clinical_drafts import draft_details
from pathodesk.db_config import RuntimeDatabaseSettings
from pathodesk.db_runtime import DatabaseRuntime
from pathodesk.drafts import ReportDraft
from pathodesk.numbering import damm_check_digit, format_specimen_identifier, registration_year, valid_accession
from pathodesk.patients import LAB_SYSTEM


def verify(session, manifest, acceptance, timezone):
    session.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
    identity = session.execute(text("SELECT current_database(), current_schema(), session_user, current_setting('server_version')")).one()
    assert tuple(identity[:3]) == ("pathodesk", "pathodesk", "pathodesk_app")
    assert manifest["seed"] == 13 and manifest["state"] == "complete"
    patient_entries = {UUID(entry["patient_id"]): entry for entry in manifest["patients"]}
    case_entries = {case["accession"]: (patient, case) for patient, entry in patient_entries.items() for case in entry["cases"]}
    assert (len(patient_entries), len(case_entries)) == (100, 250)
    patients = {row.id: row for row in session.scalars(select(db.Patient).where(db.Patient.id.in_(patient_entries)))}
    cases = list(session.scalars(select(db.Case).where(db.Case.accession_number.in_(case_entries))))
    assert (len(patients), len(cases)) == (100, 250)
    labs = list(session.scalars(select(db.PatientIdentifier).where(db.PatientIdentifier.patient_id.in_(patients),
                                                                   db.PatientIdentifier.system == LAB_SYSTEM)))
    assert len(labs) == len({row.value for row in labs}) == len({row.patient_id for row in labs}) == 100
    for row in labs:
        match = re.fullmatch(r"LAB-([0-9]{12})-([0-9])", row.value)
        assert match and damm_check_digit(match[1]) == match[2]
    ids = {case.id for case in cases}
    specimens = list(session.scalars(select(db.Specimen).where(db.Specimen.case_id.in_(ids))))
    grouped = {}
    for specimen in specimens:
        grouped.setdefault(specimen.case_id, []).append(specimen)
    assert len(specimens) == len({row.id for row in specimens}) == 600
    reports = list(session.scalars(select(db.Report).where(db.Report.case_id.in_(ids))))
    assert len(reports) == len({row.case_id for row in reports}) == 250
    by_case = {row.case_id: row for row in reports}
    drafts = {row.report_id: row for row in session.scalars(select(db.ReportDraft).where(
        db.ReportDraft.report_id.in_(row.id for row in reports)))}
    assert len(drafts) == 250
    forms = 0
    completeness = Counter()
    for case in cases:
        patient, expected = case_entries[case.accession_number]
        assert case.patient_id == patient and case.requesting_service == expected["domain"]
        assert valid_accession(case.accession_number)
        assert int(case.accession_number[:4]) == registration_year(case.created_at, timezone)
        rows = sorted(grouped[case.id], key=lambda row: row.position)
        assert len(rows) == expected["count"]
        for position, specimen in enumerate(rows, 1):
            assert specimen.identifier == format_specimen_identifier(case.accession_number, position)
            assert specimen.collection_date and specimen.collection_date <= case.date_received
            birth = patients[patient].birth_date
            if birth and specimen.collection_date < birth:
                assert expected["prenatal"]
                events = session.scalars(select(db.AuditEvent).where(db.AuditEvent.resource_id == specimen.id))
                assert any(event.actor_id and (event.details or {}).get("chronology_exception", {}).get("reason") for event in events)
        stored = drafts[by_case[case.id].id]
        draft = ReportDraft.model_validate(stored.payload["draft"])
        assert draft.id == stored.report_id and draft.patient.id == patient and draft.case.id == case.id
        assert {item.id for item in draft.case.specimens} == {item.id for item in rows}
        assert draft.signature is None and draft.finalized_at is None
        assert len(draft.template_contributions) == expected["saved_forms"]
        forms += len(draft.template_contributions)
        completeness["full" if draft.sections.diagnosis else
                     "partial" if any(item.sections.microscopic_description for item in draft.case.specimens)
                     else "early" if draft.sections.clinical_information else "new"] += 1
    assert forms == 28
    assert completeness == Counter({"full": 100, "partial": 75, "early": 50, "new": 25})
    old_id = UUID(acceptance["report"])
    old = draft_details(session, session.get(db.Report, old_id), session.get(db.ReportDraft, old_id))["draft"]
    assert old.case.accession_number == acceptance["accession"]
    assert UUID(acceptance["contribution"]) in {row.id for row in old.template_contributions}
    counts = {}
    digest = hashlib.sha256()
    for name in sorted(db.Base.metadata.tables):
        counts[name] = session.scalar(text(f"SELECT count(*) FROM {name}"))
        if name not in ("audit_events", "editing_locks"):
            for value in session.scalars(text(f"SELECT to_jsonb(entry)::text FROM {name} AS entry ORDER BY 1")):
                digest.update(value.encode("utf-8") + b"\n")
    return {"database": list(identity), "counts": counts, "clinical_snapshot_sha256": digest.hexdigest(),
            "cohort": {"patients": 100, "cases": 250, "specimens": 600, "reports": 250,
                       "drafts": 250, "forms": forms, "completeness": completeness,
                       "domains": Counter(case.requesting_service for case in cases)},
            "prior_acceptance": "verified"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--index", type=Path, required=True)
    parser.add_argument("--prior-acceptance", type=Path, required=True)
    args = parser.parse_args()
    runtime = DatabaseRuntime(RuntimeDatabaseSettings.from_environment())
    try:
        runtime.verify_ready()
        with runtime.session() as session:
            result = verify(session, json.loads(args.index.read_text(encoding="utf-8")),
                            json.loads(args.prior_acceptance.read_text(encoding="utf-8")), runtime.settings.lab_timezone)
        print(json.dumps(result, indent=2))
    finally:
        runtime.close()


if __name__ == "__main__":
    main()
