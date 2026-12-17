"""Synthetic terminology, catalogue and R4 datatype regression tests."""

from dataclasses import FrozenInstanceError, replace
from decimal import Decimal
import json
import subprocess
import sys
from unittest import TestCase
from unittest.mock import patch

from pathodesk.interoperability.fhir.r4.terminology import coding_fields, concept_fields, quantity_fields, quantity_json
from pathodesk.interoperability.fhir.r4 import MII_PATHOLOGY_VERSION
from pathodesk.terminology.catalogue import Catalogue, Outcome, Strength, ValueSet
from pathodesk.terminology.pathology import Context, ReportCategory, pathology_catalogue, report_category
from pathodesk.terminology.values import DIAGNOSTIC_SECTION, LOINC, SNOMED_CT, UCUM, CodeableConcept, Coding, Quantity, TerminologyError


LOCAL = "https://synthetic.example/CodeSystem/pathology"


class TerminologyValuesTests(TestCase):
    def test_records_values_and_omits_absent_fields(self):
        coding = Coding(LOCAL, "00Example", "1.0", "Recorded display", True)
        concept = CodeableConcept((coding,), "  Synthetic finding\nSecond line.  ")
        self.assertEqual(concept_fields(concept), {
            "coding": [{"system": LOCAL, "code": "00Example", "version": "1.0",
                        "display": "Recorded display", "userSelected": True}],
            "text": "  Synthetic finding\nSecond line.  ",
        })
        self.assertEqual(concept_fields(CodeableConcept(text="Uncoded finding")), {"text": "Uncoded finding"})
        self.assertEqual(coding_fields(Coding(LOCAL, "000")), {"system": LOCAL, "code": "000"})
        self.assertIs(coding_fields(replace(coding, user_selected=False))["userSelected"], False)
        with self.assertRaises(FrozenInstanceError):
            coding.code = "Changed"
        with self.assertRaises(TerminologyError):
            CodeableConcept((coding, replace(coding, version="2.0")))
        for treatment in ("", " ", "X" * 65537):
            with self.assertRaises(TerminologyError):
                CodeableConcept(text=treatment)
        with self.assertRaises(TerminologyError):
            CodeableConcept()

    def test_sanitized_errors_and_canonical_systems(self):
        self.assertEqual((LOINC, SNOMED_CT, UCUM, DIAGNOSTIC_SECTION), (
            "http://loinc.org", "http://snomed.info/sct", "http://unitsofmeasure.org",
            "http://terminology.hl7.org/CodeSystem/v2-0074",
        ))
        for system in ("", "relative/path", "https://user:secret@example.test", "https://synthetic.test/ValueSet/example",
                       "urn:fixture:valueset:secret", "http://", "https://example.test/%XX"):
            with self.assertRaises(TerminologyError) as error:
                Coding(system, "Synthetic")
            self.assertNotIn("secret", str(error.exception))
        for code in ("leading ", "", "X" * 257, 3, "a\tB"):
            with self.assertRaises(TerminologyError):
                Coding(LOCAL, code)
        with self.assertRaises(TerminologyError):
            Coding(LOCAL, "test", user_selected=1)

    def test_decimal_values_are_json_numbers_without_float_conversion(self):
        value = Quantity.from_text("-0.00123000", unit="recorded unit", coding=Coding(UCUM, "mm"), comparator="<=")
        self.assertEqual(quantity_fields(value)["value"].as_tuple(), Decimal("-0.00123000").as_tuple())
        payload = quantity_json(value)
        self.assertIn('"value":-0.00123000', payload)
        self.assertEqual(json.loads(payload, parse_float=Decimal), {
            "value": Decimal("-0.00123000"), "unit": "recorded unit", "system": UCUM, "code": "mm", "comparator": "<=",
        })
        self.assertEqual(quantity_json(Quantity.from_text("0.00")), '{"value":0.00}')
        self.assertEqual(quantity_fields(Quantity.from_text("4.10", unit="uncoded unit")), {
            "value": Decimal("4.10"), "unit": "uncoded unit",
        })
        for invalid in (Decimal("NaN"), Decimal("Infinity"), Decimal("1e9999"), 0.1):
            with self.assertRaises(TerminologyError):
                Quantity(invalid)
        with self.assertRaises(TerminologyError):
            Quantity.from_text("1.0", comparator="=")


class TerminologyCatalogueTests(TestCase):
    def setUp(self):
        self.catalogue = pathology_catalogue()

    def test_lookup_and_catalogue_initialization_have_no_network(self):
        with patch("socket.getaddrinfo", side_effect=AssertionError), patch("socket.create_connection", side_effect=AssertionError):
            catalogue = pathology_catalogue()
            self.assertEqual(catalogue.guide_version, MII_PATHOLOGY_VERSION)
            self.assertEqual(catalogue.entries, self.catalogue.entries)
            self.assertEqual(catalogue.lookup(Coding(UCUM, "mm", "2.3")).coding.version, "2.3")
            self.assertIsNone(catalogue.lookup(Coding(UCUM, "mm", "100")))
            self.assertEqual(catalogue.recognize(Coding(UCUM, "mm", "100")).outcome, Outcome.UNKNOWN)
            self.assertEqual(catalogue.recognize(Coding(LOINC, "unverified")).outcome, Outcome.UNKNOWN)
            self.assertEqual(catalogue.recognize(Coding("https://loinc.org", "22634-0")).outcome, Outcome.UNSUPPORTED)
            self.assertEqual(catalogue.recognize(Coding(SNOMED_CT, "726007")).outcome, Outcome.UNKNOWN)
        with self.assertRaises(TypeError):
            catalogue.entries[(LOINC, "new", None)] = None

    def test_import_has_no_network_or_transport_dependency(self):
        subprocess.run([sys.executable, "-c", """
import sys
from unittest.mock import patch
with patch('socket.getaddrinfo', side_effect=AssertionError), patch('socket.create_connection', side_effect=AssertionError):
    import pathodesk.terminology.pathology
    import pathodesk.interoperability.fhir.r4.terminology
assert 'fastapi' not in sys.modules and 'sqlalchemy' not in sys.modules
"""], check=True, timeout=15)

    def test_explicit_local_catalogue_preserves_case_and_release(self):
        example = replace(next(iter(self.catalogue.entries.values())), coding=Coding(LOCAL, "00A", "1"))
        catalogue = Catalogue(
            revision="synthetic", guide_version=MII_PATHOLOGY_VERSION, systems=[*self.catalogue.systems, LOCAL],
            entries=[*self.catalogue.entries.values(), example], bindings=self.catalogue.bindings.values(),
        )
        self.assertEqual(catalogue.recognize(Coding(LOCAL, "00A", "1")).outcome, Outcome.VERIFIED)
        self.assertEqual(catalogue.recognize(Coding(LOCAL, "00a", "1")).outcome, Outcome.UNKNOWN)
        self.assertEqual(catalogue.recognize(Coding(LOCAL, "00A", "2")).outcome, Outcome.UNKNOWN)

    def test_release_specific_membership_distinguishes_invalid_and_unknown(self):
        exemplar = next(iter(self.catalogue.entries.values()))
        entries = [replace(exemplar, coding=Coding(LOCAL, "release", version)) for version in ("1", "2")]
        entries.append(replace(exemplar, coding=Coding(LOCAL, "unversioned")))
        catalogue = Catalogue(
            revision="synthetic", guide_version=MII_PATHOLOGY_VERSION, systems=[*self.catalogue.systems, LOCAL],
            entries=[*self.catalogue.entries.values(), *entries], bindings=self.catalogue.bindings.values(),
        )
        exact = ValueSet("urn:fixture:releases", "1", frozenset({Coding(LOCAL, "release", "1")}), True)
        expected = {"1": Outcome.VERIFIED, "2": Outcome.INVALID, "3": Outcome.UNKNOWN, None: Outcome.UNKNOWN}
        for release, outcome in expected.items():
            with self.subTest(release=release):
                self.assertEqual(catalogue.contains(exact, Coding(LOCAL, "release", release)), outcome)
        self.assertEqual(catalogue.contains(replace(exact, complete=False), Coding(LOCAL, "release", "2")),
                         Outcome.UNKNOWN)
        versionless = replace(exact, members=frozenset({Coding(LOCAL, "unversioned")}))
        self.assertEqual(catalogue.contains(versionless, Coding(LOCAL, "unversioned")), Outcome.VERIFIED)
        self.assertEqual(catalogue.contains(versionless, Coding(LOCAL, "unversioned", "1")), Outcome.UNKNOWN)

    def test_catalogue_rejects_malformed_and_ambiguous_data(self):
        catalogue = self.catalogue
        args = dict(revision="1", guide_version=catalogue.guide_version, systems=catalogue.systems,
                    bindings=catalogue.bindings.values())
        entries = list(catalogue.entries.values())
        for duplicate in (entries[0], replace(entries[0], purpose="Conflicting purpose"), {}):
            with self.assertRaises(TerminologyError):
                Catalogue(**args, entries=[*entries, duplicate])
        with self.assertRaises(TerminologyError):
            Catalogue(**args, entries=[replace(entries[0], contexts=("unknown",)), *entries[1:]])
        with self.assertRaises(TerminologyError):
            replace(entries[0], license="")
        with self.assertRaises(TerminologyError):
            replace(entries[0], source="missing")
        with self.assertRaises(TerminologyError):
            Catalogue(**args, entries=[replace(entries[0], coding=replace(entries[0].coding, version=catalogue.guide_version)), *entries[1:]])

    def test_report_contexts_do_not_code_individual_findings(self):
        catalogue = self.catalogue
        for context, code in ((Context.GROSS_GROUPER, "22634-0"), (Context.MICROSCOPIC_GROUPER, "22635-7"),
                              (Context.DIAGNOSIS_GROUPER, "22637-3"), (Context.INTRAOPERATIVE_GROUPER, "83321-0"),
                              (Context.ADDITIONAL_GROUPER, "100969-5"), (Context.REPORT_CODE, "60568-3"),
                              (Context.COMPOSITION_REPORT_SECTION, "60567-5")):
            with self.subTest(context=context):
                self.assertEqual(catalogue.validate(context, CodeableConcept((Coding(LOINC, code),))).outcome, Outcome.VERIFIED)
        generic = CodeableConcept((Coding(LOINC, "77599-9"),))
        self.assertEqual(catalogue.validate(Context.ADDITIONAL_GROUPER, generic).outcome, Outcome.INVALID)
        self.assertEqual(catalogue.validate(Context.FINDING_SECTION_CATEGORY, generic).outcome, Outcome.VERIFIED)
        self.assertIsNone(report_category(None))
        for category in ReportCategory:
            coding = report_category(category)
            self.assertEqual(coding_fields(coding), {"system": DIAGNOSTIC_SECTION, "code": category.value})
            self.assertEqual(catalogue.validate(Context.REPORT_CATEGORY, CodeableConcept((coding,))).outcome, Outcome.VERIFIED)
        with self.assertRaises(TerminologyError):
            report_category("unknown")

    def test_membership_strength_and_fixed_vs_pattern(self):
        catalogue = self.catalogue
        text_only = CodeableConcept(text="Synthetic uncoded finding")
        self.assertEqual(catalogue.validate(Context.FINDING_SECTION_CATEGORY, text_only).outcome, Outcome.INVALID)
        self.assertEqual(catalogue.validate(Context.SPECIMEN_CONTAINER, CodeableConcept((Coding(SNOMED_CT, "434746001"),))).outcome, Outcome.UNKNOWN)
        self.assertEqual(catalogue.validate(Context.SPECIMEN_CONTAINER, CodeableConcept((Coding(LOINC, "77599-9"),))).outcome, Outcome.INVALID)
        binding = catalogue.bindings[Context.REQUEST_CODE]
        self.assertIs(binding.strength, Strength.EXTENSIBLE)
        self.assertIsNone(catalogue.validate(Context.REQUEST_CODE, text_only).allowed)
        self.assertEqual(catalogue.validate(Context.REQUEST_CODE, text_only, alternative_justified=True).reason,
                         "justified_alternative_requires_review")
        for context in (Context.FINDING_CODE, Context.SPECIMEN_TYPE):
            result = catalogue.validate(context, text_only)
            self.assertTrue(result.allowed)
            self.assertEqual(result.outcome, Outcome.UNKNOWN)
        concept = CodeableConcept((Coding(LOINC, "60568-3"), Coding(LOCAL, "synthetic-equivalent")))
        self.assertEqual(catalogue.validate(Context.REPORT_CODE, concept).outcome, Outcome.VERIFIED)
        xds = catalogue.bindings[Context.COMPOSITION_XDS_TYPE].fixed
        self.assertEqual(catalogue.validate(Context.COMPOSITION_XDS_TYPE,
                         CodeableConcept((Coding(xds.system, xds.code), Coding(LOCAL, "other")))).outcome, Outcome.INVALID)
        self.assertEqual(catalogue.validate("unknown_context", text_only).outcome, Outcome.UNSUPPORTED)

    def test_coded_units_match_the_supported_subset_only(self):
        for unit in ("mm", "cm", "um", "g", "mg", "mL", "%"):
            self.assertEqual(self.catalogue.validate(Context.PATHOLOGY_UNITS,
                             CodeableConcept((Coding(UCUM, unit),))).outcome, Outcome.VERIFIED)
        value_set = self.catalogue.bindings[Context.PATHOLOGY_UNITS].value_set
        self.assertIsInstance(value_set, ValueSet)
        self.assertEqual(self.catalogue.contains(value_set, Coding(UCUM, "UM")), Outcome.INVALID)
        self.assertEqual(self.catalogue.contains(value_set, Coding(UCUM, "mm", "9.0")), Outcome.UNKNOWN)
