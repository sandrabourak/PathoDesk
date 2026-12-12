from datetime import date
from unittest import TestCase

from pathodesk.patient_matching import demographic_match, matching_name


class PatientMatchingTests(TestCase):
    def test_exact_fuzzy_and_single_edit_matches(self):
        birthday = date(2001, 1, 1)

        def person(first, last="A", dob=birthday):
            return matching_name(first), matching_name(last), dob

        for left, right, reason in (
            (person("Ahmed"), person("Ahmad"), "first_name_one_edit"),
            (person("AHMED"), person("ahmed"), "exact_names"),
            (person("Ahmed"), person("Amed"), "first_name_one_edit"),
            (person("Ahmed"), person("Ahmeed"), "first_name_one_edit"),
            (person("Ahmed"), person("Ahmde"), "first_name_one_edit"),
            (person("Élodie"), person("E\u0301lodie"), "exact_names"),
            (person("Élodie"), person("Elodie"), "first_name_one_edit"),
            (person("Ahmed", "Smith"), person("Ahmed", "Smtih"), "last_name_one_edit"),
            (person("Ahmed", "Westmore"), person("Ahmeed", "Westmor"), "similar_names"),
            (person("A"), person("B"), None),
            (person("Ali"), person("Abi"), None),
            (person("Ahmed"), person("Rohan"), None),
            (person("Ahmed"), person("Ahmad", dob=date(2001, 1, 2)), None),
        ):
            with self.subTest(left=left, right=right):
                self.assertEqual(demographic_match(left, right), reason)
                self.assertEqual(demographic_match(right, left), reason)
