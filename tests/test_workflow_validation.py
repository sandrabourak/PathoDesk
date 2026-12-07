from datetime import date, datetime, timezone
from unittest import TestCase
from uuid import uuid4

from pathodesk.drafts import DraftCase, DraftPatient, DraftSpecimen, ReportDraft
from pathodesk.report_lifecycle import ReportStatus
from pathodesk.workflow_validation import (
    ClinicalInformation, ExaminationContext, InformationState, Severity, completed_specimen_name,
    validate_amendment_prerequisites, validate_authorization_prerequisites, validate_case_registration,
    validate_clinical_completion, validate_finalization, validate_patient_registration,
    validate_specimen_registration, validate_working_draft,
)


class WorkflowValidationTests(TestCase):
    today = date(2026, 12, 5)

    def setUp(self):
        self.draft = ReportDraft.model_validate({
            "id": uuid4(),
            "patient": {
                "id": uuid4(), "given_names": "Synthetic", "family_name": "Patient",
                "birth_date": "2000-01-01", "identifiers": [{"system": "urn:lab", "value": "00012"}],
            },
            "case": {
                "id": uuid4(), "accession_number": "000-EX", "date_received": "2026-12-01",
                "specimens": [{
                    "id": uuid4(), "identifier": "A", "specimen_name": "Biopsy",
                    "collection_date": "2026-11-30", "sections": {"microscopic_description": "No atypia."},
                }],
            },
            "reporting_pathologist": "Synthetic Pathologist",
            "sections": {"diagnosis": "  A — No atypia.\nOther free-text comment.  "},
        })

    def test_incomplete_draft_remains_saveable(self):
        draft = ReportDraft(id=uuid4(), patient=DraftPatient(id=uuid4()), case=DraftCase(id=uuid4()))
        self.assertTrue(validate_working_draft(draft.model_dump()).valid)
        self.assertFalse(validate_working_draft({"id": "bad"}).valid)
        result = validate_clinical_completion(draft, today=self.today, accession_source="external")
        self.assertFalse(result.valid)
        self.assertIn("receipt_required", {issue.code for issue in result.issues})

    def test_patient_exception_and_duplicate_severity(self):
        patient = self.draft.patient.model_copy(update={"given_names": "", "family_name": "", "birth_date": None})
        exceptions = dict.fromkeys(("first_name", "last_name", "birth_date"), "Unidentified patient")
        result = validate_patient_registration(patient, today=self.today, exceptions=exceptions, potential_duplicate=True)
        self.assertTrue(result.valid)
        self.assertEqual(result.issues[0].severity, Severity.WARNING)
        self.assertFalse(validate_patient_registration(patient, today=self.today).valid)
        self.assertFalse(validate_patient_registration(
            patient.model_copy(update={"identifiers": ()}), today=self.today, exceptions=exceptions,
        ).valid)
        self.assertFalse(validate_patient_registration(self.draft.patient, today=self.today, duplicate_identifier=True).valid)
        self.assertFalse(validate_patient_registration(
            self.draft.patient.model_copy(update={"birth_date": date(2027, 1, 1)}), today=self.today,
        ).valid)

    def test_registration_chronology_and_template_warning(self):
        case = self.draft.case.model_copy(update={"date_received": date(2026, 11, 29)})
        result = validate_case_registration(self.draft.patient, case, today=self.today, accession_source="generated")
        self.assertTrue({"invalid_accession", "receipt_before_collection"} <= {issue.code for issue in result.issues})
        case = case.model_copy(update={"date_received": date(2027, 1, 1)})
        result = validate_case_registration(self.draft.patient, case, today=self.today, accession_source="external")
        self.assertIn("future_receipt", {issue.code for issue in result.issues})
        specimen = self.draft.case.specimens[0].model_copy(update={
            "collection_date": date(1999, 12, 31), "template_specimen_name": "Resection",
        })
        options = dict(today=self.today, birth_date=date(2000, 1, 1), received=None)
        self.assertFalse(validate_specimen_registration(specimen, **options).valid)
        result = validate_specimen_registration(specimen, **options, prenatal_reason="Documented prenatal specimen")
        self.assertTrue(result.valid)
        self.assertEqual(result.issues[0].severity, Severity.WARNING)
        self.assertFalse(validate_specimen_registration(
            specimen.model_copy(update={"collection_date": date(2027, 1, 1)}), **options,
        ).valid)

    def test_legacy_name_used_only_at_completion(self):
        specimen = DraftSpecimen(id=uuid4(), identifier="B", specimen_type="Biopsy", anatomical_source="Skin")
        self.assertEqual(completed_specimen_name(specimen), "Biopsy · Skin")
        self.assertFalse(validate_specimen_registration(
            specimen, today=self.today, received=None, birth_date=None,
        ).valid)
        draft = self.draft.model_copy(update={"case": self.draft.case.model_copy(update={"specimens": (specimen,)})})
        self.assertTrue(validate_clinical_completion(draft, today=self.today, accession_source="external").valid)

    def test_missing_information_never_becomes_a_negative_finding(self):
        self.assertIsNone(ClinicalInformation(InformationState.UNRECORDED).text)
        for state in (InformationState.UNKNOWN, InformationState.NOT_APPLICABLE,
                      InformationState.NOT_PERFORMED, InformationState.PENDING):
            with self.assertRaises(ValueError):
                ClinicalInformation(state)
            self.assertIsNone(ClinicalInformation(state, reason="Explicitly recorded reason").text)
        self.assertEqual(ClinicalInformation(InformationState.RECORDED, text="No atypia.").text, "No atypia.")

    def test_finalization_requires_explicit_coverage_applicability_and_authorization(self):
        specimen = self.draft.case.specimens[0].id
        covered = frozenset({specimen})
        context = ExaminationContext(covered, covered, {specimen: frozenset({"microscopic_description"})},
                                     reviewed_diagnosis=True)
        options = dict(today=self.today, finalized_on=self.today, accession_source="external", sealed_version=True)
        self.assertTrue(validate_authorization_prerequisites(self.draft, examination=context, **options).valid)
        self.assertFalse(validate_finalization(self.draft, examination=context, authorization_confirmed=False, **options).valid)
        self.assertTrue(validate_finalization(self.draft, examination=context, authorization_confirmed=True, **options).valid)
        self.assertTrue(self.draft.sections.diagnosis.startswith("  A"))
        incomplete = ExaminationContext(covered, required_findings={specimen: frozenset({"special_stains"})})
        result = validate_finalization(self.draft, examination=incomplete, authorization_confirmed=True, **options)
        self.assertTrue({"diagnosis_coverage", "applicable_finding_required"} <= {item.code for item in result.issues})
        result = validate_finalization(self.draft, examination=context, authorization_confirmed=True,
                                       **(options | {"finalized_on": date(2026, 11, 30)}))
        self.assertIn("finalization_before_receipt", {item.code for item in result.issues})

    def test_amendment_requires_issued_base_and_attribution(self):
        issued = datetime(2026, 12, 1, tzinfo=timezone.utc)
        options = dict(status=ReportStatus.AMENDED, issued_at=issued, proposed_at=issued,
                       reason="Synthetic correction", actor_id=uuid4(), matching_report=True)
        self.assertTrue(validate_amendment_prerequisites(**options).valid)
        result = validate_amendment_prerequisites(**(options | {
            "status": ReportStatus.COMPLETED, "matching_report": False, "reason": "",
        }))
        self.assertEqual({issue.code for issue in result.issues}, {
            "amendment_status", "amendment_base", "amendment_attribution",
        })
        result = validate_amendment_prerequisites(**(options | {"proposed_at": datetime(2026, 11, 1, tzinfo=timezone.utc)}))
        self.assertIn("amendment_chronology", {issue.code for issue in result.issues})
