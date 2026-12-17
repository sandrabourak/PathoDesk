"""Synthetic historical document and serialization regressions."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import FrozenInstanceError, replace
from datetime import datetime, timezone
from decimal import Decimal
import json
import os
from pathlib import Path
from unittest import TestCase
from uuid import UUID
from xml.etree import ElementTree

from pathodesk.db_models import Report, ReportVersion, ReportVersionAuthorization, SpecimenFindings
from pathodesk.interoperability.fhir.r4 import MappingError
from pathodesk.interoperability.fhir.r4.document import _build_document
from pathodesk.interoperability.fhir.r4.identity import Namespaces
from pathodesk.interoperability.fhir.r4.serialization import fhir_json
from pathodesk.interoperability.fhir.r4.snapshot import document_context
from pathodesk.interoperability.fhir.r4.validation import validate_document


def identity(number):
    return UUID(int=number)


def synthetic_context(revision="addendum", *, enriched=True):
    stamp = datetime(2026, 12, 1, tzinfo=timezone.utc)
    report = Report(id=identity(1), case_id=identity(2), status="appended")
    author = {"actor_id": str(identity(8)), "name": "Synthetic original", "authorized_at": stamp.isoformat()}
    supplement = {"actor_id": str(identity(9)), "name": "Synthetic supplement", "authorized_at": stamp.isoformat(),
                  "issued_at": stamp.isoformat(), "number": 2, "text": "Supplementary finding"}
    previous = identity(10) if revision else None
    review = {"revision_metadata": {"revision_type": revision, "base_version_id": str(previous)},
              "original_authorization": author, "clinical_authorization": author,
              "carried_findings": [{**supplement, "number": 1, "text": "Carried finding"}]}
    if not revision:
        review = {}
    if revision == "addendum":
        review["addenda"] = [supplement]
    if enriched:
        review["operating_laboratory_id"] = str(identity(11))
        review["historical_referral_identity"] = {
            "referring_organization_id": str(identity(12)), "requesting_physician_id": str(identity(13)),
            "recorded_referral_affiliation": True,
        }
    signer = identity(9) if revision == "addendum" else identity(8)
    version = ReportVersion(
        id=identity(3), report_id=report.id, case_id=report.case_id, version_number=2 if revision else 1,
        previous_version_id=previous, sealed_at=stamp, completed_at=stamp,
        reporting_pathologist_id=identity(8), reporting_pathologist_name="Synthetic original",
        patient_snapshot={"id": str(identity(4)), "given_names": "Synthetic",
                          "identifiers": [{"system": "urn:fixture:lab", "value": "001"}]},
        case_snapshot={"id": str(report.case_id), "accession_number": "SYN-01", "date_received": None,
                       "requesting_physician": "Historical referrer", "requesting_service": None,
                       "referring_organization_name": "Historical referring clinic"},
        letterhead_snapshot={"codec": 1, "name": "Historical laboratory", "address": ["Synthetic address"]},
        review_state_snapshot=review, diagnosis="Synthetic <script>alert(1)</script>",
        clinical_information="Synthetic history", comments="Synthetic comments",
    )
    signature = ReportVersionAuthorization(report_version_id=version.id, authorized_at=stamp, issued_at=stamp,
                                           authorized_by=signer, issued_by=signer)
    rows = [SpecimenFindings(report_version_id=version.id, case_id=report.case_id, specimen_id=identity(number),
                            position=number, specimen_identifier=str(number), specimen_name="Synthetic specimen",
                            gross_description=f"Synthetic gross {number}\nSecond line",
                            microscopic_description=f"Synthetic microscopic {number}",
                            immunohistochemistry="Synthetic stain" if number == 5 else None) for number in (6, 5)]
    return document_context(report, version, signature, rows, case_patient_id=identity(4)), version


class FhirExportTests(TestCase):
    namespaces = Namespaces("https://pathodesk.example")

    def test_revision_and_specimen_content(self):
        for revision, expected in ((None, "final"), ("amendment", "amended"), ("addendum", "appended")):
            with self.subTest(revision=revision):
                context, _ = synthetic_context(revision)
                bundle = _build_document(context, self.namespaces)
                validate_document(bundle, context, self.namespaces)
                payload = fhir_json(bundle)
                contents = [entry["resource"] for entry in bundle["entry"]]
                self.assertEqual(contents[0]["resourceType"], "Composition")
                self.assertNotIn("ServiceRequest", {item["resourceType"] for item in contents})
                report = next(item for item in contents if item["resourceType"] == "DiagnosticReport")
                self.assertEqual(report["status"], expected)
                self.assertEqual(len(report["specimen"]), 2)
                self.assertEqual(len(report["result"]), 5)
                self.assertEqual(sum(resource["resourceType"] == "PractitionerRole" for resource in contents), 1)
                self.assertEqual(report["conclusion"], context.diagnosis)
                self.assertIn(b"&lt;script&gt;", payload)
                self.assertNotIn("<script>", json.dumps(contents[0]))
                if revision:
                    self.assertIn(b"Carried finding", payload)
                if revision == "addendum":
                    self.assertIn(b"Supplementary finding", payload)
                    self.assertEqual(contents[0]["relatesTo"][0]["code"], "appends")
                    self.assertNotIn("attester", contents[0])
                    self.assertEqual([author["display"] for author in contents[0]["author"]], ["Synthetic original"])
                    self.assertEqual([item["activity"]["text"] for item in contents
                                      if item["resourceType"] == "Provenance"], ["Issuance"])
                else:
                    self.assertEqual(contents[0]["attester"][0]["party"]["display"], "Synthetic original")

    def test_collated_narrative_and_multiple_historical_author_displays(self):
        context, _ = synthetic_context(enriched=False)
        historic = replace(context.addenda[0].author, actor_id=context.clinical_author.actor_id,
                           name="Synthetische Autorin \u00c4", title="Dr. <Fach\u00e4rztin>")
        context = replace(context, addenda=(replace(context.addenda[0], author=historic),),
                          revision_author=historic)
        bundle = _build_document(context, self.namespaces)
        validate_document(bundle, context, self.namespaces)
        resources = [entry["resource"] for entry in bundle["entry"]]
        composition = resources[0]
        patient = next(resource for resource in resources if resource["resourceType"] == "Patient")
        sections = composition["section"][0]["section"]
        rendered = ["".join(ElementTree.fromstring(node["text"]["div"]).itertext())
                    for node in (patient, composition, *sections)]
        self.assertIn("Identifier (urn:fixture:lab): 001", rendered[0])
        self.assertIn("Historical laboratory", rendered[1])
        self.assertIn("Synthetic <script>alert(1)</script>", rendered[2])
        self.assertIn("Dr. <Fach\u00e4rztin> Synthetische Autorin \u00c4", rendered[-1])
        self.assertEqual(sections[-1]["author"][0]["reference"], composition["author"][0]["reference"])
        self.assertNotEqual(sections[-1]["author"][0]["display"], composition["author"][0]["display"])

    def test_rejects_lost_narrative_and_incorrect_attestation(self):
        context, _ = synthetic_context()
        bundle = _build_document(context, self.namespaces)
        composition = bundle["entry"][0]["resource"]
        section = composition["section"][0]["section"]
        section[0]["text"] = section[1]["text"]
        with self.assertRaises(MappingError):
            validate_document(bundle, context, self.namespaces)

        bundle = _build_document(context, self.namespaces)
        bundle["entry"][0]["resource"]["attester"] = [{"mode": "professional"}]
        with self.assertRaises(MappingError):
            validate_document(bundle, context, self.namespaces)

    def test_referring_laboratory_shares_one_historical_organization_identity(self):
        context, _ = synthetic_context()
        context = replace(context, referring_organization_id=context.laboratory_id,
                          referring_organization_name="Historical referral department")
        bundle = _build_document(context, self.namespaces)
        validate_document(bundle, context, self.namespaces)
        composition = bundle["entry"][0]["resource"]
        organizations = [entry for entry in bundle["entry"] if entry["resource"]["resourceType"] == "Organization"]
        self.assertEqual(len(organizations), 1)
        self.assertEqual(composition["custodian"]["reference"], organizations[0]["fullUrl"])
        self.assertIn({"reference": organizations[0]["fullUrl"], "display": "Historical referral department"},
                      composition["section"][0]["entry"])

    def test_legacy_codec1_uses_recorded_narrative_without_directory_identity(self):
        context, _ = synthetic_context(enriched=False)
        context = replace(context, diagnosis="Synthetische Schleimhaut: \u00c4 < > &",
                          clinical_information=None, comments=None)
        bundle = _build_document(context, self.namespaces)
        validate_document(bundle, context, self.namespaces)
        payload = fhir_json(bundle)
        self.assertIn(b"Historical referrer", payload)
        self.assertIn(b"&lt; &gt; &amp;", payload)
        self.assertFalse(any(entry["resource"]["resourceType"] == "Organization" for entry in bundle["entry"]))
        if os.environ.get("PATHODESK_TEST_FHIR_ARTIFACTS") == "1":
            directory = Path("local-data/fhir-validation/live")
            directory.mkdir(exist_ok=True, parents=True)
            (directory / "legacy-codec1-escaped.json").write_bytes(payload)

    def test_context_isolated_and_parallel_construction(self):
        context, source = synthetic_context()
        source.patient_snapshot["identifiers"][0]["value"] = "changed"
        source.letterhead_snapshot["address"][0] = "changed"
        with self.assertRaises(FrozenInstanceError):
            context.patient.identifiers[0].value = "changed"
        with self.assertRaises(TypeError):
            context.letterhead["address"][0] = "changed"
        self.assertEqual(context.patient.identifiers[0].value, "001")
        self.assertEqual(context.letterhead["address"], ("Synthetic address",))
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(lambda _: fhir_json(_build_document(context, self.namespaces)), range(16)))
        self.assertEqual(len(set(results)), 1)

    def test_rejects_duplicate_wrong_target_and_wrong_patient(self):
        context, _ = synthetic_context()
        for corruption in ("duplicate", "wrong_type", "wrong_patient"):
            with self.subTest(corruption=corruption):
                bundle = _build_document(context, self.namespaces)
                if corruption == "duplicate":
                    bundle["entry"].append(bundle["entry"][-1])
                else:
                    bundle["entry"][0]["resource"]["subject"]["reference"] = (
                        bundle["entry"][-1]["fullUrl"] if corruption == "wrong_type" else "urn:uuid:" + str(identity(100))
                    )
                with self.assertRaises(MappingError):
                    validate_document(bundle, context, self.namespaces)

    def test_exact_json_and_limits(self):
        self.assertEqual(fhir_json({"nested": [{"value": Decimal("0.0012300"), "confirmed": False, "empty": None}]}),
                         b'{"nested":[{"value":0.0012300,"confirmed":false,"empty":null}]}')
        self.assertEqual(json.loads(fhir_json({"text": "Gr\u00fc\u00dfe"}))["text"], "Gr\u00fc\u00dfe")
        nested = []
        for _ in range(34):
            nested = [nested]
        for value in (Decimal("NaN"), Decimal("Infinity"), 0.1, nested, "A" * (8 * 1024 * 1024 + 1)):
            with self.assertRaises(MappingError):
                fhir_json({"value": value})
