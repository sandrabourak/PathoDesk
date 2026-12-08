from datetime import datetime, timezone
from unittest import TestCase
from zoneinfo import ZoneInfo

from pathodesk.numbering import (
    damm_check_digit, format_accession, format_lab_identifier, format_specimen_identifier,
    laboratory_search_candidates, registration_year, specimen_suffix, valid_accession, valid_lab_identifier,
)


class NumberingTests(TestCase):
    def test_exact_laboratory_search_formats(self):
        expected = ("LAB-000105-5", "LAB-000000000105-5")
        for value in ("LAB-000000000105-5", "LAB-000105-5", "lab-000105-5", "105-5", "000105-5"):
            self.assertEqual(laboratory_search_candidates(value), expected, value)
        for value in ("105", "000105", "LAB-000105", "LAB-000105-"):
            candidates = laboratory_search_candidates(value)
            self.assertEqual(len(candidates), 20)
            self.assertTrue(set(expected).issubset(candidates), value)
        for value in ("10", "105-9", "1059", "105--5", "LAB-000000-0"):
            self.assertTrue(set(laboratory_search_candidates(value)).isdisjoint(expected), value)
        historical = "1000001"
        check = damm_check_digit(historical.zfill(12))
        self.assertEqual(laboratory_search_candidates(f"{historical}-{check}"),
                         (f"LAB-{historical.zfill(12)}-{check}",))
    def test_laboratory_number_width_checksum_and_capacity(self):
        self.assertEqual(format_lab_identifier(572), "LAB-000572-4")
        for value in (format_lab_identifier(1), format_lab_identifier(999999), "LAB-000000000572-4"):
            self.assertTrue(valid_lab_identifier(value))
        for value in ("LAB-000572-5", "LAB-000000-0", "LAB-1000000-1"):
            self.assertFalse(valid_lab_identifier(value))
        with self.assertRaises(OverflowError):
            format_lab_identifier(1_000_000)

    def test_published_vector_and_leading_zeroes(self):
        # Published example, also reproduced in python-stdnum's Damm doctest.
        self.assertEqual(damm_check_digit("572"), "4")
        self.assertEqual(damm_check_digit("000572"), "4")
        self.assertEqual(damm_check_digit("5724"), "0")
        with self.assertRaises(ValueError):
            damm_check_digit("５７２")

    def test_annual_boundaries_and_exhaustion(self):
        for year in (2025, 2026):
            first = format_accession(year, 1)
            last = format_accession(year, 999999)
            self.assertTrue(first.startswith(f"{year}-000001-"))
            self.assertTrue(last.startswith(f"{year}-999999-"))
            self.assertTrue(valid_accession(first))
            self.assertTrue(valid_accession(last))
        with self.assertRaises(ValueError):
            format_accession(2026, 0)
        with self.assertRaises(OverflowError):
            format_accession(2026, 1000000)
        for value in ("2026-000001", "2026-000000-0", "0000-000001-1", " 2026-000001-0"):
            self.assertFalse(valid_accession(value))

    def test_registration_year_uses_laboratory_timezone(self):
        instant = datetime(2025, 12, 31, 23, 30, tzinfo=timezone.utc)
        self.assertEqual(registration_year(instant, ZoneInfo("UTC")), 2025)
        self.assertEqual(registration_year(instant, ZoneInfo("Europe/Berlin")), 2026)
        with self.assertRaises(ValueError):
            registration_year(instant.replace(tzinfo=None), ZoneInfo("UTC"))

    def test_digit_errors_and_adjacent_transpositions(self):
        for accession in (format_accession(2026, 1), format_accession(2031, 983721)):
            digits = accession.replace("-", "")

            def separated(value):
                return f"{value[:4]}-{value[4:10]}-{value[10:]}"

            for index, original in enumerate(digits):
                for replacement in "0123456789":
                    if replacement != original:
                        self.assertFalse(valid_accession(separated(
                            digits[:index] + replacement + digits[index + 1:]
                        )))
            for index, (left, right) in enumerate(zip(digits, digits[1:])):
                if left != right:
                    self.assertFalse(valid_accession(separated(
                        digits[:index] + right + left + digits[index + 2:]
                    )))

    def test_alphabetical_specimen_boundaries(self):
        for number, suffix in {1: "A", 26: "Z", 27: "AA", 29: "AC", 702: "ZZ", 703: "AAA"}.items():
            self.assertEqual(specimen_suffix(number), suffix)
        self.assertEqual(format_specimen_identifier("2026-000001-" + damm_check_digit("2026000001"), 27)[-3:], "-AA")
        with self.assertRaises(ValueError):
            specimen_suffix(0)
        with self.assertRaises(ValueError):
            format_specimen_identifier("2026-000001", 27)
