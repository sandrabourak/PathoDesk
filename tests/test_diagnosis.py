import json
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from httpx import ASGITransport, AsyncClient
from pydantic import ValidationError

from pathodesk.__main__ import build_example_report
from auth_fixture import authenticated_fixture
from pathodesk.api import app
from pathodesk.drafts import ReportDraft
from pathodesk.models import PathologyReport
from pathodesk.patients import PatientSession
from pathodesk.reporting import render_report


class DiagnosisMigrationTests(unittest.TestCase):
    def test_clinical_mixed_payload_preserves_legacy_text_in_specimen_order(self):
        report = build_example_report().model_dump(mode="json")
        report["diagnosis"] = "Integrated synthetic conclusion.\n\nSecond paragraph."
        a, b = report["specimen_findings"]
        a["diagnosis"] = "  Synthetic first finding.\nSecond line.\n"
        b["diagnosis"] = "Synthetic second finding."
        report["specimen_findings"].reverse()
        validated = PathologyReport.model_validate(report)
        text = validated.diagnosis
        self.assertTrue(text.startswith(report["diagnosis"] + "\n\n"))
        self.assertIn("Specimen A — Endoscopic biopsy · Gastric antrum\n" + a["diagnosis"], text)
        self.assertLess(text.index("Specimen A"), text.index("Specimen B"))
        self.assertNotIn("diagnosis", validated.specimen_findings[0].model_dump())
        output = render_report(validated)
        self.assertEqual(output.count("\nDiagnosis\n"), 1)
        self.assertIn(text, output)
        self.assertLess(output.index("\nDiagnosis\n"), output.index("\nClinical information\n"))

    def test_draft_remaps_only_exact_utf16_ranges_and_preserves_saved_forms(self):
        fixture = json.loads((Path(__file__).parent / "fixtures" / "report_draft.json").read_text(encoding="utf-8"))
        raw = deepcopy(fixture)
        raw["sections"]["diagnosis"] = "Existing 🧬 conclusion."
        first, second = raw["case"]["specimens"][:2]
        first["sections"]["diagnosis"] = "🧪 first finding."
        second["sections"]["diagnosis"] = "Second finding."
        forms = []
        for specimen, base in zip((first, second), raw["template_contributions"][:2]):
            specimen_id = specimen["id"]
            forms.append({**base, "section": "diagnosis", "owner": {"scope": "specimen", "specimen_id": specimen_id},
                          "context": {**base["context"], "specimen_id": specimen_id},
                          "inserted_text": "first" if specimen is first else "not at the recorded range",
                          "location": {"kind": "intact", "start": 3, "end": 8}})
        raw["template_contributions"] = forms
        migrated = ReportDraft.model_validate(raw)
        self.assertEqual(raw["sections"]["diagnosis"], "Existing 🧬 conclusion.")
        self.assertTrue(migrated.sections.diagnosis.startswith("Existing 🧬 conclusion.\n\nSpecimen A"))
        self.assertIn("🧪 first finding.\n\nSpecimen B-02", migrated.sections.diagnosis)
        first_form, second_form = migrated.template_contributions
        self.assertEqual(first_form.context.specimen_id, migrated.case.specimens[0].id)
        for actual, old in zip(migrated.template_contributions, forms):
            self.assertEqual(actual.model_dump(mode="json", exclude={"owner", "location"}),
                             {key: value for key, value in old.items() if key not in {"owner", "location"}})
            self.assertEqual(actual.owner.scope, "report")
        encoded = migrated.sections.diagnosis.encode("utf-16-le")
        self.assertEqual(encoded[first_form.location.start * 2:first_form.location.end * 2].decode("utf-16-le"), "first")
        self.assertEqual(second_form.location.kind, "changed")
        serialized = migrated.model_dump(mode="json")
        self.assertEqual(ReportDraft.model_validate(serialized), migrated)
        serialized["template_contributions"][1].update(location=serialized["template_contributions"][0]["location"],
                                                         inserted_text="first")
        with self.assertRaisesRegex(ValidationError, "overlap"):
            ReportDraft.model_validate(serialized)


class DiagnosisDraftApiTests(unittest.IsolatedAsyncioTestCase):
    async def test_saved_legacy_draft_reopens_with_one_authoritative_diagnosis(self):
        with authenticated_fixture():
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                record = (await client.post("/api/reports/example")).json()
                draft = record["draft"]
                draft["sections"]["diagnosis"] = ""
                draft["diagnosis_review_required"] = True
                specimen = draft["case"]["specimens"][0]
                specimen["sections"]["diagnosis"] = "  Single synthetic diagnosis.\nSecond line."
                original = specimen["sections"]["diagnosis"]
                path = f"/api/reports/drafts/{draft['id']}"
                response = await client.put(path, json={"draft": draft, "revision": record["revision"]})
                self.assertEqual(response.status_code, 200, response.text)
                reopened = (await client.get(path)).json()["draft"]
                self.assertEqual(reopened, response.json()["draft"])
                self.assertTrue(reopened["diagnosis_review_required"])
                self.assertEqual(reopened["sections"]["diagnosis"], "Specimen A — Gastric antrum biopsy\n" + original)
                self.assertNotIn("diagnosis", reopened["case"]["specimens"][0]["sections"])
