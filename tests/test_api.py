import unittest
from copy import deepcopy
from json import dumps
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import UUID, uuid4

from httpx import ASGITransport, AsyncClient

from auth_fixture import authenticated_fixture
from pathodesk.api import app, library
from pathodesk.templates import Template, load_templates


class PathoDeskApiTests(unittest.IsolatedAsyncioTestCase):
    def test_duplicate_ids_are_rejected(self):
        original = load_templates()
        template = next(iter(original.values()))
        with TemporaryDirectory() as temporary_directory:
            directory = Path(temporary_directory)
            path = directory / "extra.json"
            extra = {**template.model_dump(mode="json"), "id": "test_extra_template"}
            path.write_text(dumps(extra), encoding="utf-8")
            self.assertIn("test_extra_template", load_templates(directory))
            (directory / "duplicate.json").write_text(dumps(extra), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "duplicate template ID"):
                load_templates(directory)

    def test_components_expand_into_the_existing_template_model(self):
        template = next(iter(load_templates().values()))
        with TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            components = root / "_components"
            components.mkdir()
            payload = template.model_dump(mode="json")
            fields = {key: payload.pop(key) for key in ("elements", "narrative")}
            (components / "shared.json").write_text(dumps(fields), encoding="utf-8")
            payload["components"] = ["shared"]
            (root / "template.json").write_text(dumps(payload), encoding="utf-8")
            self.assertEqual(load_templates(root)[template.id], template)

    async def asyncSetUp(self):
        self.enterContext(authenticated_fixture())
        self.client = AsyncClient(transport=ASGITransport(app=app), base_url="http://test")
        self.addAsyncCleanup(self.client.aclose)
        self.gastric_context = {"specimen_type": "Endoscopic biopsy", "anatomical_source": "Gastric antrum"}

    async def test_create_draft_identifiers_without_inventing_missing_data(self):
        registration = await self.client.post("/api/patients", json={
            "request_id": str(uuid4()), "first_name": "Synthetic", "last_name": "Draft allocation",
            "birth_date": "1980-01-01",
        })
        self.assertEqual(registration.status_code, 201)
        patient = registration.json()
        identifiers = {
            "request_id": str(uuid4()), "patient_id": patient["id"],
            "accession_number": "SYN-CASE-01", "specimen_identifier": "A",
        }
        response = await self.client.post("/api/reports/drafts", json=identifiers)
        self.assertEqual(response.status_code, 201)
        data = response.json()["draft"]
        specimen = data["case"]["specimens"][0]
        self.assertEqual(data["patient"]["identifiers"][0]["value"], patient["laboratory_identifier"])
        self.assertEqual(specimen["identifier"], "A")
        self.assertEqual(len({UUID(value) for value in (data["id"], patient["id"], data["case"]["id"], specimen["id"])}), 4)
        other = await self.client.post("/api/reports/drafts", json={**identifiers, "request_id": str(uuid4()),
                                                                    "accession_number": "SYN-CASE-02"})
        self.assertEqual(other.status_code, 201)
        self.assertNotEqual(data["id"], other.json()["draft"]["id"])
        self.assertIsNone(specimen["specimen_type"])
        invalid = await self.client.post("/api/reports/drafts", json={
            **identifiers, "patient_id": " ", "accession_number": "CASE",
        })
        self.assertEqual(invalid.status_code, 422)

    async def test_patient_registration_requires_a_valid_calendar_date(self):
        body = {"request_id": str(uuid4()), "first_name": "Ana-María", "last_name": "O’Neill-McDonald"}
        for value in (None, "20220-05-12", "1900-02-29", "1980-02-30", "2090-05-12"):
            with self.subTest(value=value):
                rejected = await self.client.post("/api/patients", json={**body, "birth_date": value})
                self.assertEqual(rejected.status_code, 422)
                self.assertEqual(rejected.json()["detail"][0]["loc"], ["body", "birth_date"])
        created = await self.client.post("/api/patients", json={**body, "birth_date": "1980-02-29"})
        self.assertEqual(created.status_code, 201)
        retrieved = await self.client.get(f"/api/patients/{created.json()['id']}")
        self.assertEqual(retrieved.json()["birth_date"], "1980-02-29")
        self.assertEqual(retrieved.json()["last_name"], body["last_name"])

    async def test_template_catalog_definition_and_filter(self):
        summaries = (await self.client.get("/api/templates")).json()
        self.assertEqual(len(summaries), 52)
        self.assertNotIn("elements", summaries[0])
        filtered = await self.client.get("/api/templates", params={**self.gastric_context, "section": "gross_description"})
        self.assertEqual({item["id"] for item in filtered.json()},
                         {"g085_general_mucosal_biopsy_gross"})
        definition = (await self.client.get("/api/templates/g085_general_mucosal_biopsy_gross")).json()
        self.assertEqual(next(field["kind"] for field in definition["elements"]
                              if field["id"] == "fragment_size_range"), "range")
        self.assertEqual((await self.client.get("/api/templates/unknown")).status_code, 404)
        self.assertEqual((await self.client.get("/api/templates", params={"specimen_type": "Biopsy"})).status_code, 422)

    async def test_validates_values_and_renders_both_styles_with_decimal_precision(self):
        path = "/api/templates/g085_general_mucosal_biopsy_gross"
        request = {
            **self.gastric_context,
            "section": "gross_description", "template_version": library[path.rsplit("/", 1)[1]].version,
            "selections": {"tissue_status": "Tissue identified", "count_basis": "Exact",
                           "fragment_count": 2, "fragment_size_range": ["1.20", "2.50"]},
        }
        validation = await self.client.post(f"{path}/validate", json=request)
        self.assertEqual(validation.json(), {"valid": True})
        narrative = (await self.client.post(f"{path}/generate", json=request)).json()["text"]
        self.assertEqual(narrative, "Two tissue fragments measuring 1.20–2.50 mm in greatest dimension.")
        synoptic = (await self.client.post(f"{path}/generate", json={**request, "mode": "synoptic"})).json()["text"]
        self.assertIn("Exact fragment count: 2\nFragment greatest dimension range: 1.20 to 2.50 mm", synoptic)
        invalid = await self.client.post(f"{path}/generate", json={**request, "selections": {}})
        self.assertEqual(invalid.status_code, 422)
        self.assertIn("Tissue identified", invalid.json()["detail"])
        inapplicable = await self.client.post(f"{path}/generate", json={
            **request, "anatomical_source": "Gallbladder",
        })
        self.assertEqual(inapplicable.status_code, 422)

    async def test_conditions_and_absence_are_validated_by_python(self):
        missing_detail = await self.client.post("/api/templates/g085_general_mucosal_biopsy_gross/generate", json={
            "section": "gross_description", "template_version": library["g085_general_mucosal_biopsy_gross"].version,
            **self.gastric_context, "selections": {"tissue_status": "Tissue identified", "count_basis": "Exact"},
        })
        self.assertEqual(missing_detail.status_code, 422)
        path = "/api/templates/g085_gastric_biopsy_microscopic/generate"
        context = {**self.gastric_context, "section": "microscopic_description",
                   "template_version": library["g085_gastric_biopsy_microscopic"].version}
        inactive_detail = await self.client.post(path, json={
            **context, "selections": {"chronic_inflammation_status": "Absent",
                                                   "chronic_inflammation_details": "Synthetic detail."},
        })
        self.assertEqual(inactive_detail.status_code, 422)
        generated = await self.client.post(path, json={
            **context, "selections": {"chronic_inflammation_status": "Absent"},
        })
        self.assertEqual(generated.json(), {"text": "No chronic inflammation identified."})

    async def test_version_pin_rejects_definition_changed_after_loading(self):
        template_id = "g085_general_mucosal_biopsy_gross"
        path = f"/api/templates/{template_id}"
        loaded = (await self.client.get(path)).json()
        request = {
            **self.gastric_context, "template_version": loaded["version"], "section": loaded["section"],
            "selections": {"tissue_status": "No tissue identified"},
        }
        self.assertEqual((await self.client.post(f"{path}/generate", json=request)).status_code, 200)
        changed = library[template_id].model_copy(update={"version": "synthetic-new-version"})
        with patch.dict(library, {template_id: changed}):
            for operation in ("validate", "generate"):
                stale = await self.client.post(f"{path}/{operation}", json=request)
                self.assertEqual(stale.status_code, 409)
            self.assertEqual((await self.client.post(f"{path}/generate", json={
                **request, "template_version": changed.version,
            })).status_code, 200)

    async def test_report_preview_and_validation_reuse_the_report_model(self):
        report = (await self.client.get("/api/reports/example")).json()
        valid = await self.client.post("/api/reports/validate", json=report)
        self.assertEqual(valid.json(), {"valid": True, "report": report})
        response = await self.client.post("/api/reports/preview", json=report)
        self.assertEqual(response.status_code, 200)
        text = response.json()["text"]
        self.assertNotIn(report["id"], text)
        self.assertIn("Diagnosis\nSpecimen A — Endoscopic biopsy · Gastric antrum\nMild chronic gastritis.", text)
        self.assertIn("Specimen B\nThree pale tissue fragments.", text)
        report["specimen_findings"][0]["specimen_id"] = str(uuid4())
        self.assertEqual((await self.client.post("/api/reports/validate", json=report)).status_code, 422)

    async def test_template_endpoints_require_matching_section_version_and_context(self):
        template = library["g085_general_mucosal_biopsy_gross"]
        path = f"/api/templates/{template.id}"
        named = {"template_specimen_name": "Gastric antrum biopsy"}
        legacy = self.gastric_context
        base = {"section": template.section, "template_version": template.version,
                "selections": {"tissue_status": "No tissue identified"}}
        cases = [
            (named, {}, 200), (legacy, {}, 200), ({**named, **legacy}, {}, 200),
            ({**named, **legacy, "anatomical_source": "Duodenum"}, {}, 422),
            ({"specimen_type": legacy["specimen_type"]}, {}, 422),
            ({**named, "specimen_type": legacy["specimen_type"]}, {}, 422),
            ({}, {}, 422),
        ]
        for context in (named, legacy):
            cases.extend((context, changes, status) for changes, status in (
                ({"section": "microscopic_description"}, 422), ({"section": "unknown"}, 422),
                ({"section": None}, 422), ({"template_version": ""}, 422),
                ({"template_version": "  "}, 422), ({"template_version": 1}, 422),
                ({"template_version": "old"}, 409), ({"selections": []}, 422),
                ({"selections": {}}, 422),
            ))
        for operation in ("validate", "generate"):
            for context, changes, status in cases:
                with self.subTest(operation=operation, context=context, changes=changes):
                    response = await self.client.post(f"{path}/{operation}", json={**base, **context, **changes})
                    self.assertEqual(response.status_code, status, response.text)
                    if status != 200:
                        self.assertNotIn("text", response.json())
            for missing in ("section", "template_version"):
                payload = {**base, **legacy}
                del payload[missing]
                self.assertEqual((await self.client.post(f"{path}/{operation}", json=payload)).status_code, 422)
            self.assertEqual((await self.client.post(f"/api/templates/unknown/{operation}", json={**base, **named})).status_code, 404)

    async def test_canonical_report_retains_unverified_metadata_and_normalizes_wire_fields(self):
        report = (await self.client.get("/api/reports/example")).json()
        specimen = report["patient"]["cases"][0]["specimens"][0]
        specimen["specimen_name"] = "  gastric   ANTRUM biopsy  "
        report.update(comments=" \t\n", reporting_pathologist="  Dr. Synthetic  ",
                      signature="Synthetic signature", finalized_at="2026-01-16T00:00:00Z")
        canonical = await self.client.post("/api/reports/validate", json=report)
        self.assertEqual(canonical.status_code, 200, canonical.text)
        normalized = canonical.json()["report"]
        self.assertIsNone(normalized["comments"])
        self.assertEqual(normalized["reporting_pathologist"], "Dr. Synthetic")
        self.assertEqual(normalized["patient"]["cases"][0]["specimens"][0]["specimen_name"], "gastric   ANTRUM biopsy")
        rendered = (await self.client.post("/api/reports/preview", json=normalized)).json()["text"]
        self.assertIn("Status: Draft (unsigned)", rendered)
        self.assertIn("Recorded signature (unverified): Synthetic signature", rendered)
        for field in ("signature", "finalized_at"):
            for operation in ("validate", "preview"):
                response = await self.client.post(f"/api/reports/{operation}", json={**normalized, field: None})
                self.assertEqual(response.status_code, 422)

    async def test_report_endpoints_require_id_and_reject_unsupported_sex(self):
        report = (await self.client.get("/api/reports/example")).json()
        for endpoint in ("validate", "preview"):
            for value in (None, "female", "male", "other", "unknown", "unsupported"):
                with self.subTest(endpoint=endpoint, value=value):
                    report["patient"]["administrative_gender"] = value
                    result = await self.client.post(f"/api/reports/{endpoint}", json=report)
                    self.assertEqual(result.status_code, 422 if value == "unsupported" else 200)
            report["patient"]["administrative_gender"] = None
            result = await self.client.post(f"/api/reports/{endpoint}", json={**report, "id": "invalid"})
            self.assertEqual(result.status_code, 422)

    async def test_clinical_endpoints_reject_cross_entity_uuid_collisions(self):
        example = (await self.client.get("/api/reports/example")).json()
        for endpoint in ("validate", "preview"):
            for collision in ("patient-case", "patient-specimen", "case-specimen"):
                with self.subTest(endpoint=endpoint, collision=collision):
                    report = deepcopy(example)
                    patient = report["patient"]
                    case = patient["cases"][0]
                    specimen = case["specimens"][0]
                    if collision == "patient-case":
                        patient["id"] = case["id"]
                    elif collision == "patient-specimen":
                        patient["id"] = specimen["id"]
                    else:
                        specimen["id"] = case["id"]
                        report["specimen_findings"][0]["specimen_id"] = specimen["id"]
                    response = await self.client.post(f"/api/reports/{endpoint}", json=report)
                    self.assertEqual(response.status_code, 422)
                    self.assertIn("patient, case and specimen IDs must be distinct", response.text)

    async def test_requesting_service_and_optional_report_metadata(self):
        report = (await self.client.get("/api/reports/example")).json()
        case = report["patient"]["cases"][0]
        self.assertIsNone(case["requesting_service"])
        for field_present in (True, False):
            with self.subTest(field_present=field_present):
                if not field_present:
                    case.pop("requesting_service")
                valid = await self.client.post("/api/reports/validate", json=report)
                self.assertEqual(valid.status_code, 200)
                response = await self.client.post("/api/reports/preview", json=report)
                self.assertEqual(response.status_code, 200)
                self.assertNotIn("Requesting service:", response.json()["text"])
        case["requesting_service"] = "Synthetic consultation service"
        report["report_date"] = "2026-12-04"
        report["pathologist_title"] = "Synthetic consultant"
        self.assertEqual((await self.client.post("/api/reports/validate", json=report)).status_code, 200)
        preview = await self.client.post("/api/reports/preview", json=report)
        self.assertEqual(preview.status_code, 200)
        text = preview.json()["text"]
        self.assertIn("Requesting service: Synthetic consultation service", text)
        self.assertIn(f"Accession number: {case['accession_number']}", text)
        self.assertIn("Report date: 2026-12-04", text)
        self.assertIn("Professional title: Synthetic consultant", text)
        self.assertIn("Status: Draft", text)
        case["requesting_service"] = "Synthetic\ninvalid label"
        for endpoint in ("validate", "preview"):
            invalid = await self.client.post(f"/api/reports/{endpoint}", json=report)
            self.assertEqual(invalid.status_code, 422)

    async def test_immunohistochemistry_is_optional_and_specimen_specific(self):
        report = (await self.client.get("/api/reports/example")).json()
        first, second = report["specimen_findings"]
        first["immunohistochemistry"] = "Synthetic immunohistochemistry.\nSecond line."
        second["immunohistochemistry"] = " \n "
        valid = await self.client.post("/api/reports/validate", json=report)
        self.assertEqual(valid.status_code, 200)
        preview = await self.client.post("/api/reports/preview", json=report)
        text = preview.json()["text"]
        self.assertIn("Immunohistochemistry\nSpecimen A\nSynthetic immunohistochemistry.\nSecond line.", text)
        self.assertLess(text.index("Microscopic description"), text.index("Immunohistochemistry"))
        first.pop("immunohistochemistry")
        second.pop("immunohistochemistry")
        legacy = await self.client.post("/api/reports/preview", json=report)
        self.assertEqual(legacy.status_code, 200)
        self.assertNotIn("Immunohistochemistry", legacy.json()["text"])

    async def test_extended_clinical_fields_preserve_specimen_links_and_legacy_requests(self):
        report = (await self.client.get("/api/reports/example")).json()
        case = report["patient"]["cases"][0]
        first, second = report["specimen_findings"]
        first["special_stains"] = "Synthetic stains A."
        second["molecular_studies"] = "Synthetic molecular findings B."
        second["special_stains"] = "  "
        valid = await self.client.post("/api/reports/validate", json=report)
        self.assertEqual(valid.status_code, 200)
        preview = await self.client.post("/api/reports/preview", json=report)
        text = preview.json()["text"]
        self.assertIn("Requesting physician: Dr. Synthetic Referrer", text)
        self.assertIn("Date received: 2026-01-16", text)
        self.assertIn("Collection date: 2026-01-15\nFixative / preservation: 10% neutral buffered formalin", text)
        self.assertIn("Special stains\nSpecimen A\nSynthetic stains A.", text)
        self.assertIn("Molecular studies\nSpecimen B\nSynthetic molecular findings B.", text)
        self.assertLess(text.index("Special stains"), text.index("Molecular studies"))
        for field in ("requesting_physician", "date_received"):
            case.pop(field)
        for specimen in case["specimens"]:
            specimen.pop("fixative_preservation")
        for findings in report["specimen_findings"]:
            findings.pop("special_stains")
            findings.pop("molecular_studies")
        legacy = await self.client.post("/api/reports/preview", json=report)
        self.assertEqual(legacy.status_code, 200)
        for label in ("Requesting physician", "Date received", "Fixative / preservation", "Special stains", "Molecular studies"):
            self.assertNotIn(label, legacy.json()["text"])

    async def test_old_clinical_template_sections_are_both_available_under_new_name(self):
        source = library["g085_general_clinical_information"].model_dump()
        entries = {
            section: Template.model_validate({**source, "id": section, "section": section})
            for section in ("clinical_history", "clinical_findings")
        }
        name = "Gastric biopsy"
        with patch.dict(library, entries):
            templates = await self.client.get("/api/templates", params={
                "section": "clinical_information", "template_specimen_name": name,
            })
            self.assertTrue(entries.keys() <= {item["id"] for item in templates.json()})
            for key, template in entries.items():
                with self.subTest(template=key):
                    self.assertEqual(template.section, "clinical_information")
                    self.assertEqual(template.model_dump()["narrative"], source["narrative"])
                    response = await self.client.post(f"/api/templates/{key}/generate", json={
                        "section": "clinical_information", "template_specimen_name": name, "template_version": template.version,
                        "selections": {"procedure_date": "2026-01-15"},
                    })
                    self.assertEqual(response.json(), {"text": "The procedure date was 2026-01-15."})

    async def test_legacy_report_preview_preserves_history_findings_and_summary(self):
        report = (await self.client.get("/api/reports/example")).json()
        report.pop("clinical_information")
        report.update(clinical_history="Legacy history.", clinical_findings="Legacy findings.",
                      diagnostic_summary="Legacy case-wide summary.")
        response = await self.client.post("/api/reports/preview", json=report)
        self.assertEqual(response.status_code, 200)
        text = response.json()["text"]
        self.assertIn("Clinical information\nClinical history:\nLegacy history.\n\nClinical findings:\nLegacy findings.", text)
        self.assertIn("Legacy diagnostic summary (case-level):\nLegacy case-wide summary.", text)

    async def test_specimen_name_catalog_and_shared_template_associations(self):
        names = (await self.client.get("/api/specimen-names")).json()
        self.assertEqual(len(names), 81)
        self.assertEqual(len({entry["name"].casefold() for entry in names}), len(names))
        shared = {"g085_general_mucosal_biopsy_gross"}
        for name in ("Gastric biopsy", "Oesophageal biopsy", "Duodenal biopsy", "Colorectal biopsy"):
            result = await self.client.get("/api/templates", params={
                "template_specimen_name": name, "section": "gross_description",
            })
            self.assertEqual({template["id"] for template in result.json()}, shared)
        microscopy = await self.client.get("/api/templates", params={
            "template_specimen_name": "Gastric biopsy", "section": "microscopic_description",
        })
        self.assertEqual({item["id"] for item in microscopy.json()},
                         {"g085_general_mucosal_biopsy_microscopic", "g085_gastric_biopsy_microscopic"})
        unknown = await self.client.get("/api/templates", params={"template_specimen_name": "Gastrc biopsy"})
        self.assertEqual(unknown.json(), [])

    async def test_generation_checks_confirmed_association_and_section(self):
        url = "/api/templates/g085_general_mucosal_biopsy_gross/generate"
        request = {"template_specimen_name": "Gastric biopsy", "section": "gross_description",
                   "template_version": library["g085_general_mucosal_biopsy_gross"].version,
                   "selections": {"tissue_status": "No tissue identified"}}
        self.assertEqual((await self.client.post(url, json=request)).status_code, 200)
        for changes in ({"template_specimen_name": "Gastrc biopsy"},
                        {"section": "microscopic_description"}, {"template_specimen_name": "Appendicectomy"}):
            self.assertEqual((await self.client.post(url, json={**request, **changes})).status_code, 422)

    async def test_custom_name_previews_without_structured_metadata(self):
        report = (await self.client.get("/api/reports/example")).json()
        first = report["patient"]["cases"][0]["specimens"][0]
        first.update(specimen_name="Synthetic custom specimen", template_specimen_name=None,
                     specimen_type=None, anatomical_source=None)
        preview = await self.client.post("/api/reports/preview", json=report)
        self.assertEqual(preview.status_code, 200)
        self.assertIn("Specimen name: Synthetic custom specimen", preview.json()["text"])
        self.assertIn("Two tan tissue fragments.", preview.json()["text"])
        first["template_specimen_name"] = "Gastric biopsy"
        self.assertEqual((await self.client.post("/api/reports/validate", json=report)).status_code, 422)
