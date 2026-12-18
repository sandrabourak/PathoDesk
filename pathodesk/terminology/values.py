"""Immutable terminology values independent of catalogues and transport."""

import re
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum
from typing import Literal
from urllib.parse import urlsplit

LOINC = "http://loinc.org"
SNOMED_CT = "http://snomed.info/sct"
UCUM = "http://unitsofmeasure.org"
DIAGNOSTIC_SECTION = "http://terminology.hl7.org/CodeSystem/v2-0074"

_URI = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*:[A-Za-z0-9:/?\[\]@!$&'()*+,;=._~%+-]+", re.ASCII)
_DECIMAL = re.compile(r"[+-]?[0-9]+(?:\.[0-9]+)?", re.ASCII)


class TerminologyError(ValueError):
    """A stable error code without the input value."""


def bounded_text(value: str, limit: int, error: str, *, multiline: bool = False) -> None:
    if (not isinstance(value, str) or not 1 <= len(value) <= limit or not value.strip()
        or any((ord(char) < 32 and (not multiline or char not in "\r\n\t"))
               or ord(char) == 127 or 0xD800 <= ord(char) <= 0xDFFF for char in value)):
        raise TerminologyError(error)


def canonical_uri(value: str) -> None:
    if not isinstance(value, str) or len(value) > 512 or not _URI.fullmatch(value) or re.search(r"%(?![0-9a-fA-F]{2})", value):
        raise TerminologyError("invalid_canonical_uri")
    try:
        parts = urlsplit(value)
        if parts.scheme in {"http", "https"} and (not parts.hostname or parts.username is not None):
            raise ValueError
    except ValueError:
        raise TerminologyError("invalid_canonical_uri") from None


@dataclass(frozen=True, slots=True)
class Coding:
    system: str
    code: str
    version: str | None = None
    display: str | None = None
    user_selected: bool | None = None

    def __post_init__(self) -> None:
        canonical_uri(self.system)
        if "valueset" in re.split(r"[:/]", self.system.casefold()):
            raise TerminologyError("value_set_is_not_a_code_system")
        bounded_text(self.code, 256, "invalid_code")
        if self.code.strip() != self.code or re.search(r"[^\S ]| {2,}", self.code):
            raise TerminologyError("invalid_code_whitespace")
        if self.version is not None:
            bounded_text(self.version, 128, "invalid_code_system_version")
            if self.version.strip() != self.version or "|" in self.version:
                raise TerminologyError("invalid_code_system_version")
        if self.display is not None:
            bounded_text(self.display, 4096, "invalid_coding_display")
        if self.user_selected is not None and type(self.user_selected) is not bool:
            raise TerminologyError("invalid_selection_indicator")

    @property
    def key(self) -> tuple[str, str, str | None]:
        return self.system, self.code, self.version


@dataclass(frozen=True, slots=True)
class CodeableConcept:
    """Equivalent codings supplied by the caller, with optional original wording."""

    codings: tuple[Coding, ...] = ()
    text: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.codings, tuple) or len(self.codings) > 32 or not all(
            isinstance(coding, Coding) for coding in self.codings
        ):
            raise TerminologyError("invalid_concept_codings")
        if self.text is not None:
            bounded_text(self.text, 65536, "invalid_concept_text", multiline=True)
        if not self.codings and self.text is None:
            raise TerminologyError("empty_concept")
        # A system/code pair repeated with different versions still duplicates the concept.
        pairs = {(coding.system, coding.code) for coding in self.codings}
        if len(pairs) != len(self.codings):
            raise TerminologyError("duplicate_concept_coding")


class ClinicalState(StrEnum):
    """Explicit structured states. Narrative is never interpreted into these values."""

    MISSING = "missing"
    ABSENT = "absent"
    UNKNOWN = "unknown"
    NOT_PERFORMED = "not_performed"
    NOT_ASSESSABLE = "not_assessable"
    NOT_APPLICABLE = "not_applicable"


Comparator = Literal["<", "<=", ">=", ">"]


@dataclass(frozen=True, slots=True)
class Quantity:
    value: Decimal
    unit: str | None = None
    coding: Coding | None = None
    comparator: Comparator | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.value, Decimal) or not self.value.is_finite():
            raise TerminologyError("invalid_decimal_quantity")
        parts = self.value.as_tuple()
        if len(parts.digits) > 128 or abs(parts.exponent) > 128:
            raise TerminologyError("quantity_precision_limit")
        if self.unit is not None:
            bounded_text(self.unit, 128, "invalid_quantity_unit")
        if self.coding is not None and not isinstance(self.coding, Coding):
            raise TerminologyError("invalid_quantity_coding")
        if self.comparator is not None and self.comparator not in ("<", "<=", ">=", ">"):
            raise TerminologyError("invalid_quantity_comparator")

    @classmethod
    def from_text(cls, value: str, *, unit: str | None = None, coding: Coding | None = None,
                  comparator: Comparator | None = None) -> "Quantity":
        if not isinstance(value, str) or len(value) > 130 or not _DECIMAL.fullmatch(value):
            raise TerminologyError("invalid_decimal_quantity")
        return cls(Decimal(value), unit, coding, comparator)
