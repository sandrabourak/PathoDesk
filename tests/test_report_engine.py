import unittest
from datetime import datetime, timezone
from uuid import uuid4

from pydantic import ValidationError

from pathodesk.__main__ import build_example_report
from pathodesk.models import Case, PathologyReport, Patient, PatientIdentifier, Specimen
from pathodesk.reporting import render_report


class ReportEngineTests(unittest.TestCase):
    def test_document_status_requires_seal_and_authorization(self):
        from pathodesk.report_lifecycle import document_label

        self.assertEqual(document_label(), "NON-FINAL")
        self.assertEqual(document_label(sealed=True, amendment=True), "NON-FINAL")
        self.assertEqual(document_label(authorized=True, amendment=True), "NON-FINAL")
        self.assertIsNone(document_label(sealed=True, authorized=True))
        self.assertEqual(document_label(sealed=True, authorized=True, amendment=True), "AMENDED")

    def setUp(self):
        self.report = build_example_report()
        self.data = self.report.model_dump()

    def test_hierarchy_and_independent_ids(self):
        patient = self.report.patient
        first_case, second_case = patient.cases
        first, second = first_case.specimens
        ids = {self.report.id, patient.id, first_case.id, second_case.id, first.id, second.id}
        self.assertEqual(len(ids), 6)
        self.assertEqual(self.report.case, first_case)

    def test_patient_identifier_serializes_to_fhir_fields(self):
        identifier = PatientIdentifier(system="urn:oid:1.2.3", value="00007")
        self.assertEqual(identifier.model_dump(), {"system": "urn:oid:1.2.3", "value": "00007"})

    def test_invalid_identifier_and_empty_patient_identifiers(self):
        for system, value in (("relative/path", "123"), ("urn:example:mrn", " ")):
            with self.subTest(system=system, value=value), self.assertRaises(ValidationError):
                PatientIdentifier(system=system, value=value)
        with self.assertRaises(ValidationError):
            Patient(id=uuid4(), given_names="Synthetic", family_name="Patient", identifiers=[])

    def test_explicit_name_components_round_trip_without_guessing(self):
        data = self.data["patient"]
        for given, family in [
            ("Synthetic", "Example"), ("Synthetic Anne Marie", "van der Meer"),
            ("Jean-Luc", "O'Neill"), ("Élodie", "García-Márquez"), ("明 美", "山田"),
            ("", "Synthetic"), ("Synthetic", ""),
        ]:
            with self.subTest(given=given, family=family):
                report = PathologyReport.model_validate({
                    **self.data, "patient": {**data, "given_names": given, "family_name": family},
                })
                restored = PathologyReport.model_validate_json(report.model_dump_json())
                self.assertEqual((restored.patient.given_names, restored.patient.family_name), (given, family))
                display = " ".join(filter(None, (given, family)))
                self.assertIn(f"Patient: {display}\n", render_report(restored))
        with self.assertRaises(ValidationError):
            Patient.model_validate({**data, "given_names": "", "family_name": " "})
        legacy = {key: value for key, value in data.items() if key not in {"given_names", "family_name"}}
        with self.assertRaises(ValidationError):
            Patient.model_validate({**legacy, "full_name": "Synthetic Ambiguous Name"})

    def test_report_id_is_required_distinct_and_round_trips(self):
        report_id = self.report.id
        reconstructed = PathologyReport.model_validate_json(self.report.model_dump_json())
        edited = PathologyReport.model_validate({**reconstructed.model_dump(), "comments": "Synthetic edit."})
        self.assertEqual(edited.id, report_id)
        self.assertNotIn(str(report_id), render_report(edited))
        for invalid in ("invalid UUID", self.report.patient.id, self.report.case_id, self.report.case.specimens[0].id):
            with self.subTest(invalid=invalid), self.assertRaises(ValidationError):
                PathologyReport.model_validate({**self.data, "id": invalid})
        with self.assertRaises(ValidationError):
            PathologyReport.model_validate({key: value for key, value in self.data.items() if key != "id"})

    def test_each_narrative_field_normalizes_only_blank_values(self):
        multiline = "  α positive ≥ 2+\n\n  • 10 µm, β-catenin\n\t"
        specimen_fields = ("gross_description", "microscopic_description", "immunohistochemistry",
                           "special_stains", "molecular_studies")
        for field in ("diagnosis", "clinical_information", "comments", *specimen_fields):
            for value, expected in ((None, None), ("", None), (" \n\t\u00a0\u0085\ufeff", None),
                                    ("Synthetic normal text.", "Synthetic normal text."), (multiline, multiline)):
                with self.subTest(field=field, value=value):
                    findings = {"specimen_id": self.report.case.specimens[0].id}
                    target = findings if field in specimen_fields else {}
                    target[field] = value
                    payload = {**self.data, **({field: value} if target is not findings else {}),
                               "specimen_findings": (findings,)}
                    report = PathologyReport.model_validate(payload)
                    record = report.specimen_findings[0] if field in specimen_fields else report
                    self.assertEqual(record.model_dump()[field], expected)
                    if value is None:
                        (findings if field in specimen_fields else payload).pop(field)
                        result = PathologyReport.model_validate(payload)
                        record = result.specimen_findings[0] if field in specimen_fields else result
                        self.assertIsNone(record.model_dump()[field])
                    for invalid in (7, False, [], {"text": "synthetic"}):
                        with self.assertRaises(ValidationError):
                            if field in specimen_fields:
                                PathologyReport.model_validate({**payload, "specimen_findings": ({**findings, field: invalid},)})
                            else:
                                PathologyReport.model_validate({**payload, field: invalid})

    def test_administrative_sex_values_and_display(self):
        for value in (None, "female", "male", "other", "unknown"):
            with self.subTest(value=value):
                report = PathologyReport.model_validate({
                    **self.data, "patient": {**self.data["patient"], "administrative_gender": value},
                })
                self.assertEqual(report.model_dump()["patient"]["administrative_gender"], value)
                if value is None:
                    self.assertNotIn("Administrative gender:", render_report(report))
                else:
                    self.assertIn(f"Administrative gender: {value.capitalize()}", render_report(report))
        for value in ("", "Unsupported", "Female", 3):
            with self.subTest(value=value), self.assertRaises(ValidationError):
                Patient.model_validate({**self.data["patient"], "administrative_gender": value})

    def test_invalid_specimen_date(self):
        with self.assertRaises(ValidationError):
            Specimen(
                id=uuid4(), identifier="A", specimen_type="Biopsy", anatomical_source="Stomach",
                collection_date="2026-02-30",
            )

    def test_duplicate_specimen_labels_are_rejected(self):
        first = self.report.case.specimens[0]
        second = Specimen.model_validate({**first.model_dump(), "id": uuid4()})
        with self.assertRaisesRegex(ValidationError, "specimen identifiers must be unique"):
            Case(id=uuid4(), accession_number="SYN-DUP", specimens=(first, second))

    def test_same_specimen_label_is_allowed_in_another_case(self):
        patient = self.data["patient"]
        second_case = patient["cases"][1]
        second_case["specimens"] = ({**patient["cases"][0]["specimens"][0], "id": uuid4()},)
        self.assertEqual(Patient.model_validate(patient).cases[1].specimens[0].identifier, "A")

    def test_case_must_belong_to_patient(self):
        self.data["case_id"] = uuid4()
        with self.assertRaisesRegex(ValidationError, "case must belong to the patient"):
            PathologyReport.model_validate(self.data)

    def test_findings_cannot_follow_report_to_another_case(self):
        self.data["case_id"] = self.report.patient.cases[1].id
        with self.assertRaisesRegex(ValidationError, "specimens in the report case"):
            PathologyReport.model_validate(self.data)

    def test_duplicate_findings_are_rejected(self):
        self.data["specimen_findings"] *= 2
        with self.assertRaisesRegex(ValidationError, "one findings entry"):
            PathologyReport.model_validate(self.data)

    def test_render_preserves_specimen_associations_and_sections(self):
        self.data["specimen_findings"] = self.data["specimen_findings"][::-1]
        text = render_report(PathologyReport.model_validate(self.data))
        header, sections = text.split("\nDiagnosis\n")
        diagnoses, sections = sections.split("\nClinical information\n")
        clinical, sections = sections.split("\nGross description\n")
        gross, sections = sections.split("\nMicroscopic description\n")
        microscopic, footer = sections.split("\nComments\n")
        for label in ("Patient identifier:", "Date of birth:", "Administrative gender:",
                      "Accession number:", "Type:", "Anatomical source:", "Collection date:"):
            self.assertIn(label, header)
        self.assertIn("Specimen A — Endoscopic biopsy · Gastric antrum\nMild chronic gastritis.", diagnoses)
        self.assertIn("Specimen B — Endoscopic biopsy · Duodenum\nDuodenal mucosa without significant histologic abnormality.", diagnoses)
        self.assertIn("Intermittent upper abdominal discomfort. Mild antral erythema at endoscopy.", clinical)
        self.assertIn("Specimen A\nTwo tan tissue fragments.", gross)
        self.assertIn("Specimen B\nThree pale tissue fragments.", gross)
        self.assertIn("Specimen A\nAntral mucosa with mild chronic inflammation.", microscopic)
        self.assertNotIn("SYN-2026-002", text)
        self.assertIn("Reporting pathologist: Dr. Example\nStatus: NON-FINAL", footer)

    def test_legacy_fields_preserve_content_and_specimen_diagnoses(self):
        samples = dict(clinical_information="Current information.", clinical_history="Original history.",
                       clinical_findings="Original findings.", comments="Original comment.",
                       diagnostic_summary="Original case summary.")
        data = {**self.data, **samples}
        report = PathologyReport.model_validate(data)
        self.assertEqual(report.clinical_information, "Current information.\n\nClinical history:\nOriginal history."
                         "\n\nClinical findings:\nOriginal findings.")
        self.assertEqual(report.comments, "Original comment.\n\nLegacy diagnostic summary (case-level):"
                         "\nOriginal case summary.")
        self.assertEqual(report.specimen_findings, self.report.specimen_findings)
        self.assertEqual(data["diagnostic_summary"], "Original case summary.")
        self.assertNotIn("diagnostic_summary", report.model_dump())
        self.assertEqual(PathologyReport.model_validate(report.model_dump()), report)

    def test_optional_content_is_omitted_and_render_is_deterministic(self):
        self.data.update(diagnosis=None, comments=None, specimen_findings=())
        report = PathologyReport.model_validate(self.data)
        text = render_report(report)
        self.assertEqual(text, render_report(report))
        self.assertIn("Specimen B", text)
        for label in ("Comments", "Gross description", "Diagnosis", "Recorded signature (unverified):"):
            self.assertNotIn(label, text)

    def test_complete_signature_metadata_is_displayed(self):
        self.data.update(signature="Dr. Example", finalized_at=datetime(2026, 1, 16, tzinfo=timezone.utc))
        text = render_report(PathologyReport.model_validate(self.data))
        self.assertIn("Status: NON-FINAL\nRecorded signature (unverified): Dr. Example", text)
        self.assertIn("Recorded finalization timestamp (unverified): 2026-01-16T00:00:00+00:00", text)

    def test_partial_or_timezone_naive_finalization_is_rejected(self):
        for fields in (
            {"signature": "Dr. Example"},
            {"finalized_at": "2026-01-16T00:00:00Z"},
            {"signature": "Dr. Example", "finalized_at": "2026-01-16T00:00:00"},
        ):
            with self.subTest(fields=fields), self.assertRaises(ValidationError):
                PathologyReport.model_validate({**self.data, **fields})
