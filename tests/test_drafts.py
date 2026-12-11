import unittest
from copy import deepcopy
from json import loads
from pathlib import Path

from httpx import ASGITransport, AsyncClient

from auth_fixture import authenticated_fixture
from pathodesk.api import app


FIXTURE = Path(__file__).parent / "fixtures" / "report_draft.json"


class ReportDraftTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.enterContext(authenticated_fixture())
        self.client = AsyncClient(transport=ASGITransport(app=app), base_url="http://test")
        self.addAsyncCleanup(self.client.aclose)
        self.complete = loads(FIXTURE.read_text(encoding="utf-8"))

    async def validate(self, draft):
        return await self.client.post("/api/reports/drafts/validate", json=draft)

    async def test_complete_draft_round_trip(self):
        response = await self.validate(self.complete)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json(), self.complete)
        location = self.complete["template_contributions"][0]["location"]
        gross = self.complete["case"]["specimens"][0]["sections"]["gross_description"]
        self.assertEqual(location["end"], len(gross.rstrip().encode("utf-16-le")) // 2)
        self.assertNotEqual(location["end"], len(gross.rstrip()))

    async def test_intact_ranges_match_text_and_are_disjoint_per_owner_and_section(self):
        draft = deepcopy(self.complete)
        contributions = draft["template_contributions"]
        original = contributions[0]
        original_specimen = draft["case"]["specimens"][0]
        text = original_specimen["sections"]["gross_description"]
        surrogate_offset = text.index("🧪")
        for updates in (
            {"inserted_text": "Incorrect text"},
            {"inserted_text": "", "location": {"kind": "intact", "start": 0, "end": 0}},
            {"location": {"kind": "intact", "start": surrogate_offset + 1, "end": surrogate_offset + 2}},
            {"location": {**original["location"], "start": original["location"]["start"] + 1}},
        ):
            contributions[0] = {**original, **updates}
            self.assertEqual((await self.validate(draft)).status_code, 422)
        contributions[0] = original
        other = {**deepcopy(original), "id": "00000000-0000-0000-0000-0000000000ce",
                 "template_id": "synthetic_other_template"}
        contributions.append(other)
        self.assertEqual((await self.validate(draft)).status_code, 422)

        shared = contributions[2]
        contributions[-1] = {
            **deepcopy(shared), "id": other["id"],
            "context": {**shared["context"], "specimen_id": original_specimen["id"]},
        }
        self.assertEqual((await self.validate(draft)).status_code, 422)

        other["section"] = "microscopic_description"
        original_specimen["sections"]["microscopic_description"] = text
        contributions[-1] = other
        self.assertEqual((await self.validate(draft)).status_code, 200)

        second_specimen = draft["case"]["specimens"][1]
        other["section"] = "gross_description"
        second_specimen["sections"]["gross_description"] = text
        other["context"]["specimen_id"] = second_specimen["id"]
        other["owner"]["specimen_id"] = second_specimen["id"]
        self.assertEqual((await self.validate(draft)).status_code, 200)

    async def test_incomplete_draft_and_duplicate_display_labels_are_accepted(self):
        created = self.complete
        draft = {
            "id": created["id"],
            "patient": {"id": created["patient"]["id"], "identifiers": [
                {**created["patient"]["identifiers"][0], "value": ""}]},
            "case": {"id": created["case"]["id"], "specimens": [
                {"id": created["case"]["specimens"][0]["id"], "expanded_findings": ["immunohistochemistry"]},
                {"id": self.complete["case"]["specimens"][1]["id"]},
            ]},
        }
        response = await self.validate(draft)
        self.assertEqual(response.status_code, 200, response.text)
        result = response.json()
        self.assertEqual(result["patient"]["given_names"], "")
        self.assertEqual(result["reporting_pathologist"], "")
        self.assertEqual(result["case"]["specimens"][0]["expanded_findings"], ["immunohistochemistry"])
        self.assertEqual(result["case"]["specimens"][0]["sections"]["immunohistochemistry"], "")
        self.assertIs(result["case"]["specimens"][0]["findings_review_required"], False)
        self.assertEqual([item["identifier"] for item in result["case"]["specimens"]], ["", ""])
        draft["case"]["specimens"] = []
        self.assertEqual((await self.validate(draft)).status_code, 200)

    async def test_draft_rejects_structurally_invalid_payloads(self):
        changes = (
            ("coerced review status", lambda d: d["case"]["specimens"][0].update(findings_review_required="true")),
            ("missing report ID", lambda d: d.pop("id")),
            ("malformed patient ID", lambda d: d["patient"].update(id="invalid")),
            ("missing case ID", lambda d: d["case"].pop("id")),
            ("missing specimen ID", lambda d: d["case"]["specimens"][0].pop("id")),
            ("duplicate specimen ID", lambda d: d["case"]["specimens"].append(d["case"]["specimens"][0])),
            ("reused record ID", lambda d: d["case"].update(id=d["patient"]["id"])),
            ("unexpected property", lambda d: d.update(dirty=True)),
            ("invalid date", lambda d: d["case"].update(date_received="2026-02-30")),
            ("numeric date", lambda d: d["patient"].update(birth_date=1234)),
            ("invalid sex", lambda d: d["patient"].update(administrative_gender="unsupported")),
            ("orphan contribution", lambda d: d["case"]["specimens"].pop(0)),
            ("missing contribution ID", lambda d: d["template_contributions"][0].pop("id")),
            ("malformed contribution ID", lambda d: d["template_contributions"][0].update(id="invalid")),
            ("duplicate contribution ID", lambda d: d["template_contributions"][1].update(id=d["template_contributions"][0]["id"])),
            ("wrong report", lambda d: d["template_contributions"][0].update(report_id=d["patient"]["id"])),
            ("unversioned contribution", lambda d: d["template_contributions"][0].pop("template_version")),
            ("blank version", lambda d: d["template_contributions"][0].update(template_version=" ")),
            ("invalid template ID", lambda d: d["template_contributions"][0].update(template_id="invalid template ID")),
            ("invalid ownership scope", lambda d: d["template_contributions"][0].update(owner={"scope": "report"})),
            ("report with owning specimen", lambda d: d["template_contributions"][2]["owner"].update(specimen_id=d["case"]["specimens"][0]["id"])),
            ("invalid context", lambda d: d["template_contributions"][0]["context"].pop("catalog_name")),
            ("invalid section", lambda d: d["template_contributions"][0].update(section="unknown")),
            ("invalid template input", lambda d: d["template_contributions"][0]["inputs"].update(fragment_count=2)),
            ("invalid choice", lambda d: d["template_contributions"][0]["inputs"].update(tissue_status={"choices": [4], "other": ""})),
            ("backward range", lambda d: d["template_contributions"][0].update(location={"kind": "intact", "start": 10, "end": 4})),
            ("range outside section", lambda d: d["template_contributions"][0]["location"].update(end=500)),
            ("stale location with offsets", lambda d: d["template_contributions"][0].update(location={"kind": "changed", "start": 0})),
        )
        for label, change in changes:
            with self.subTest(label=label):
                draft = deepcopy(self.complete)
                change(draft)
                self.assertEqual((await self.validate(draft)).status_code, 422)

    async def test_report_owned_historical_contribution_survives_without_its_context_specimen(self):
        draft = deepcopy(self.complete)
        removed = draft["case"]["specimens"].pop(1)["id"]
        draft["template_contributions"] = [
            item for item in draft["template_contributions"] if item["owner"].get("specimen_id") != removed
        ]
        contribution = next(item for item in draft["template_contributions"] if item["owner"]["scope"] == "report")
        self.assertEqual(contribution["context"]["specimen_id"], removed)
        response = await self.validate(draft)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json(), draft)

    async def test_clinical_endpoints_do_not_regenerate_nested_ids_or_allow_incomplete_names(self):
        response = await self.client.get("/api/reports/example")
        for endpoint in ("validate", "preview"):
            for record in ("patient", "case", "specimen", "name"):
                with self.subTest(endpoint=endpoint, record=record):
                    report = response.json()
                    patient = report["patient"]
                    case = patient["cases"][0]
                    if record == "name":
                        patient.update(given_names="", family_name="")
                    else:
                        {"patient": patient, "case": case, "specimen": case["specimens"][0]}[record].pop("id")
                    invalid = await self.client.post(f"/api/reports/{endpoint}", json=report)
                    self.assertEqual(invalid.status_code, 422)
