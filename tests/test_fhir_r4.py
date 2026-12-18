"""Synthetic verification of the FHIR R4 foundation."""

from dataclasses import replace
from datetime import date, datetime, timezone
from unittest import TestCase
from uuid import UUID

from fastapi.testclient import TestClient

from auth_fixture import authenticated_fixture
from pathodesk.api import app
from pathodesk.db_models import Case, Patient, PatientIdentifier, Report, ReportVersion, ReportVersionAuthorization, Specimen, SpecimenFindings, User
from pathodesk.interoperability.fhir.r4 import MappingError
from pathodesk.interoperability.fhir.r4.identity import (
    Finding, Namespaces, Resource, bundle_id, composition_id, document_entry_id, document_reference,
    logical_id, observation_id, relative_reference,
)
from pathodesk.interoperability.fhir.r4.lifecycle import Issuance, Revision, issued_statuses
from pathodesk.interoperability.fhir.r4.mapping import case_fields, pathologist_fields, patient_fields, specimen_fields
from pathodesk.interoperability.fhir.r4.snapshot import document_context, require_safe_exchange
from pathodesk.numbering import LAB_SYSTEM
from pathodesk.report_lifecycle import ReportStatus


AT = datetime(2026, 1, 1, tzinfo=timezone.utc)


def uid(number):
    return UUID(int=number)


class FhirIdentityTests(TestCase):
    def test_logical_and_derived_identity(self):
        self.assertEqual(logical_id(uid(1)), str(uid(1)))
        self.assertEqual(logical_id("a" * 64), "a" * 64)
        derived = observation_id(uid(1), uid(2), Finding.GROSS)
        self.assertEqual(str(derived), "b0138e48-c8b9-554d-aab3-e9e4e67ff3ea")
        self.assertEqual(derived, observation_id(uid(1), uid(2), Finding.GROSS))
        self.assertEqual(len({derived, observation_id(uid(2), uid(2), Finding.GROSS),
                              observation_id(uid(1), uid(3), Finding.GROSS),
                              observation_id(uid(1), uid(2), Finding.MICROSCOPIC),
                              composition_id(uid(1)), bundle_id(uid(1))}), 6)
        self.assertEqual(document_reference(derived), f"urn:uuid:{derived}")
        self.assertNotEqual(document_entry_id(uid(1), Resource.PATIENT, uid(2)),
                            document_entry_id(uid(3), Resource.PATIENT, uid(2)))
        self.assertNotEqual(document_entry_id(uid(1), Resource.PATIENT, uid(2)),
                            document_entry_id(uid(1), Resource.SPECIMEN, uid(2)))
        self.assertEqual(relative_reference(Resource.REPORT, uid(1), version="v1"), f"DiagnosticReport/{uid(1)}/_history/v1")
        for value in ("a" * 65, "Patient/1", "x_y", "https://example.test/a", ""):
            with self.subTest(value=value), self.assertRaises(MappingError):
                logical_id(value)
        with self.assertRaises(MappingError):
            observation_id(uid(0), uid(2), Finding.GROSS)

    def test_namespaces_and_preserved_identifiers(self):
        for value in (LAB_SYSTEM, "https://localhost/a", "https://127.0.0.1/a", "http://example.test/a",
                      "https://example.test/a?query", "https://user@example.test/a", "https://example.test/"):
            with self.subTest(value=value), self.assertRaises(MappingError):
                Namespaces(value)
        namespaces = Namespaces("https://synthetic.example/identifiers")
        with self.assertRaises(MappingError):
            namespaces.require_external()
        self.assertNotEqual(namespaces.specimen_identifier("A/B", "C"), namespaces.specimen_identifier("A", "B/C"))
        row = Patient(id=uid(1), first_name="Synthetic Marie", middle_names="De Test", comments="Private",
                      demographic_exceptions={"birth_date": "Synthetic exception"}, telephone="000", administrative_gender="unknown")
        ids = [PatientIdentifier(patient_id=row.id, system=LAB_SYSTEM, value="000007"),
               PatientIdentifier(patient_id=row.id, system="urn:oid:1.2.3", value="000008")]
        fields = patient_fields(row, ids)
        self.assertEqual(fields["identifier"], [{"system": item.system, "value": item.value} for item in ids])
        self.assertEqual(fields["name"], [{"given": ["Synthetic Marie", "De Test"]}])
        self.assertEqual(fields["gender"], "unknown")
        self.assertEqual(set(fields), {"id", "identifier", "name", "gender"})
        self.assertIn("telecom", patient_fields(row, ids, include_contact=True))
        with self.assertRaises(MappingError):
            patient_fields(row, [ids[0], ids[0]])
        ids[0].patient_id = uid(2)
        with self.assertRaises(MappingError):
            patient_fields(row, ids)

    def test_case_specimen_and_practitioner_minimization(self):
        namespaces = Namespaces("https://synthetic.example/identifiers")
        case = Case(id=uid(1), patient_id=uid(2), accession_number="000-ABC", date_received=date(2026, 1, 1))
        specimen = Specimen(id=uid(3), case_id=case.id, identifier="A", specimen_type="Synthetic tissue",
                            anatomical_source=None, collection_date=date(2025, 12, 31), fixative_preservation="Synthetic fixative")
        self.assertEqual(set(case_fields(case, namespaces)), {"id", "identifier", "subject"})
        result = specimen_fields(specimen, case, namespaces)
        self.assertEqual(result["collection"], {"collectedDateTime": "2025-12-31"})
        self.assertNotIn("processing", result)
        account = User(id=uid(4), first_name="Synthetic", last_name="Pathologist", username="private-name",
                       oidc_subject="private-subject")
        with self.assertRaises(MappingError):
            pathologist_fields(account, clinically_attributed=False)
        self.assertEqual(set(pathologist_fields(account, clinically_attributed=True)), {"id", "name"})
        self.assertFalse(any(path.casefold().startswith("/fhir") for path in app.openapi()["paths"]))
        with TestClient(app) as client:
            self.assertEqual(client.get("/fhir/R4/Patient").status_code, 404)
        with authenticated_fixture(), TestClient(app) as client:
            self.assertEqual(client.get("/fhir/R4/DiagnosticReport").status_code, 404)


class FhirLifecycleTests(TestCase):
    def test_statuses_follow_selected_issuance(self):
        original = Issuance(AT, AT, uid(1), AT, uid(1), Revision.ORIGINAL)
        for workflow in (ReportStatus.DRAFT, ReportStatus.IN_PROGRESS, ReportStatus.READY_FOR_REVIEW, ReportStatus.COMPLETED):
            self.assertIsNone(issued_statuses(workflow, None))
        self.assertIsNone(issued_statuses(ReportStatus.COMPLETED, replace(original, issued_at=None, issued_by=None)))
        self.assertIsNone(issued_statuses(ReportStatus.COMPLETED, replace(
            original, authorized_at=None, authorized_by=None, issued_at=None, issued_by=None)))
        for workflow in (ReportStatus.FINALIZED, ReportStatus.AMENDMENT_IN_PROGRESS, ReportStatus.ADDENDUM_IN_PROGRESS, ReportStatus.AMENDED):
            self.assertEqual(issued_statuses(workflow, original).diagnostic_report, "final")
        amendment = replace(original, revision=Revision.AMENDMENT, predecessor_id=uid(2))
        self.assertEqual(issued_statuses(ReportStatus.AMENDED, amendment).diagnostic_report, "amended")
        addendum = issued_statuses(ReportStatus.APPENDED, replace(amendment, revision=Revision.ADDENDUM))
        self.assertEqual((addendum.diagnostic_report, addendum.observation, addendum.composition), ("appended", "final", "amended"))
        for facts in (replace(original, authorized_by=None), replace(original, sealed_at=None),
                      replace(original, issued_at=AT.replace(tzinfo=None)), replace(amendment, predecessor_id=None)):
            with self.assertRaises(MappingError):
                issued_statuses(ReportStatus.FINALIZED, facts)
        with self.assertRaises(MappingError):
            issued_statuses(ReportStatus.CANCELLED, original)

    def test_dynamic_safety_is_explicit(self):
        require_safe_exchange(urgent_warning=False, correction_issued=False, notification_outstanding=False)
        for warning in (None, True):
            with self.assertRaises(MappingError):
                require_safe_exchange(urgent_warning=warning, correction_issued=False, notification_outstanding=False)

    def test_historical_addendum_and_specimen_context(self):
        original = {"actor_id": str(uid(8)), "name": "Original synthetic clinician", "authorized_at": AT.isoformat()}
        supplement = {"actor_id": str(uid(9)), "name": "Supplementary synthetic clinician", "authorized_at": AT.isoformat(),
                      "issued_at": AT.isoformat(), "number": 2, "text": "Supplementary finding"}
        report = Report(id=uid(1), case_id=uid(2), status=ReportStatus.AMENDMENT_IN_PROGRESS)
        version = ReportVersion(
            id=uid(3), case_id=report.case_id, report_id=report.id, version_number=3, previous_version_id=uid(7),
            sealed_at=AT, completed_at=AT, reporting_pathologist_id=uid(8),
            patient_snapshot={"id": str(uid(4)), "given_names": "Historical Synthetic"},
            case_snapshot={"id": str(report.case_id), "accession_number": "SYN-01", "date_received": None,
                           "requesting_physician": "Historical referrer", "requesting_service": None},
            letterhead_snapshot={"codec": 1, "name": "Historical laboratory", "address": ["Synthetic address"], "extra": "Internal"},
            review_state_snapshot={"revision_metadata": {"revision_type": "addendum", "base_version_id": str(uid(7))},
                                   "clinical_authorization": original, "original_authorization": original, "addenda": [supplement],
                                   "carried_findings": [{**supplement, "number": 1, "text": "Carried finding"}]},
        )
        authorization = ReportVersionAuthorization(report_version_id=version.id, authorized_at=AT, issued_at=AT,
                                                    authorized_by=uid(9), issued_by=uid(9))
        rows = [SpecimenFindings(report_version_id=version.id, case_id=report.case_id, specimen_id=uid(n),
                                position=n, specimen_identifier=str(n), specimen_name="Historical specimen",
                                gross_description="Synthetic finding\nSecond line") for n in (6, 5)]
        context = document_context(report, version, authorization, rows, case_patient_id=uid(4))
        live_patient = Patient(id=context.patient.id, first_name="Changed synthetic name")
        live_specimen = Specimen(id=uid(5), specimen_name="Changed synthetic tissue")
        self.assertNotEqual(context.patient.given_names, live_patient.first_name)
        self.assertNotEqual(context.specimens[0].name, live_specimen.specimen_name)
        self.assertEqual([item.id for item in context.specimens], [uid(5), uid(6)])
        self.assertEqual(dict(context.specimens[0].findings)[Finding.GROSS], "Synthetic finding\nSecond line")
        self.assertIsNone(dict(context.specimens[0].findings)[Finding.MOLECULAR])
        self.assertEqual(context.observation_id(uid(5), Finding.GROSS), observation_id(version.id, uid(5), Finding.GROSS))
        self.assertEqual(context.patient_fields()["name"], [{"given": ["Historical Synthetic"]}])
        self.assertEqual(context.letterhead["name"], "Historical laboratory")
        self.assertNotIn("extra", context.letterhead)
        self.assertEqual(context.clinical_author.name, original["name"])
        self.assertEqual(context.revision_author.name, supplement["name"])
        self.assertEqual(context.issuance.predecessor_id, uid(7))
        self.assertEqual(context.carried_findings[0].text, "Carried finding")
        self.assertEqual(context.addenda[0].text, "Supplementary finding")
        self.assertIsNone(context.patient.birth_date)
        with self.assertRaises(MappingError):
            document_context(report, version, authorization, [rows[0], rows[0]], case_patient_id=uid(4))
        with self.assertRaises(MappingError):
            document_context(report, version, authorization, rows, case_patient_id=uid(10))
        with self.assertRaises(MappingError):
            context.observation_id(uid(5), Finding.MOLECULAR)
