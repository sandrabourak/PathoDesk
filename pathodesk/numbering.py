"""Format and validate identifiers independently of database allocation."""

import re
from datetime import datetime
from zoneinfo import ZoneInfo

# Published decimal Damm quasigroup and worked example (572 → 5724).
# https://en.wikipedia.org/wiki/Damm_algorithm#Example
_DAMM = (
    "0317598642",
    "7092154863",
    "4206871359",
    "1750983426",
    "6123045978",
    "3674209581",
    "5869720134",
    "8945362017",
    "9438617205",
    "2581436790",
)
_ACCESSION = re.compile(r"([0-9]{4})-([0-9]{6})-([0-9])")
_LAB_IDENTIFIER = re.compile(r"LAB-([0-9]{6}|[0-9]{12})-([0-9])")
LAB_SYSTEM = "https://pathodesk.example/laboratory-patient"
MAX_LAB_SEQUENCE = 999_999
MAX_ANNUAL_SEQUENCE = 999_999


def damm_check_digit(digits: str) -> str:
    """Return a decimal check digit for a nonempty ASCII digit string."""
    if not re.fullmatch(r"[0-9]+", digits):
        raise ValueError("Expected a nonempty ASCII digit string")
    interim = "0"
    for digit in digits:
        interim = _DAMM[int(interim)][int(digit)]
    return interim


def format_lab_identifier(sequence: int) -> str:
    if type(sequence) is not int or sequence < 1:
        raise ValueError("Laboratory patient sequence starts at 1")
    if sequence > MAX_LAB_SEQUENCE:
        raise OverflowError("Laboratory patient sequence exhausted")
    digits = f"{sequence:06d}"
    return f"LAB-{digits}-{damm_check_digit(digits)}"


def valid_lab_identifier(value: str) -> bool:
    """Validate a newly issued or historical durable laboratory number."""
    match = _LAB_IDENTIFIER.fullmatch(value)
    if match is None:
        return False
    digits, check_digit = match.groups()
    return int(digits) > 0 and damm_check_digit(digits) == check_digit


def laboratory_search_candidates(query: str) -> tuple[str, ...]:
    """Build exact lookup keys for either durable width and the requested checksum."""
    compact = re.sub(r"\s+", "", query)
    match = re.fullmatch(r"(?:LAB-?)?([0-9]{1,12})(?:-([0-9])?)?", compact, re.IGNORECASE | re.ASCII)
    if match is None:
        return ()
    digits, check = match.groups()
    sequence = int(digits)
    if sequence == 0:
        return ()
    # Exact keys preserve index use. An omitted checksum accepts any stored suffix.
    return tuple(f"LAB-{sequence:0{width}d}-{digit}"
                 for width in (6, 12) if sequence < 10**width
                 for digit in (check if check is not None else "0123456789"))


def registration_year(registered_at: datetime, timezone: ZoneInfo) -> int:
    if registered_at.utcoffset() is None:
        raise ValueError("Registration requires a timezone-aware timestamp")
    return registered_at.astimezone(timezone).year


def format_accession(year: int, sequence: int) -> str:
    if type(year) is not int or not 1 <= year <= 9999:
        raise ValueError("Expected a valid four-digit registration year")
    if type(sequence) is not int or sequence < 1:
        raise ValueError("Annual sequence starts at 1")
    if sequence > MAX_ANNUAL_SEQUENCE:
        raise OverflowError("Annual accession sequence exhausted")
    year_digits = f"{year:04d}"
    sequence_digits = f"{sequence:06d}"
    check_digit = damm_check_digit(year_digits + sequence_digits)
    return f"{year_digits}-{sequence_digits}-{check_digit}"


def valid_accession(value: str) -> bool:
    match = _ACCESSION.fullmatch(value)
    if match is None:
        return False
    year, sequence, check_digit = match.groups()
    return (
        year != "0000"
        and sequence != "000000"
        and damm_check_digit(year + sequence) == check_digit
    )


def specimen_suffix(sequence: int) -> str:
    if type(sequence) is not int or sequence < 1:
        raise ValueError("Specimen sequence starts at 1")
    letters = []
    while sequence:
        sequence, digit = divmod(sequence - 1, 26)
        letters.append(chr(ord("A") + digit))
    return "".join(reversed(letters))


def format_specimen_identifier(accession: str, sequence: int) -> str:
    if not valid_accession(accession):
        raise ValueError("Invalid case accession")
    return f"{accession}-{specimen_suffix(sequence)}"
