"""Demographic review rules shared by persistent and temporary registration."""

from datetime import date
from difflib import SequenceMatcher
from typing import Literal
from unicodedata import normalize

MatchReason = Literal["exact_names", "first_name_one_edit", "last_name_one_edit", "similar_names"]
DemographicIdentity = tuple[str, str, date]


def matching_name(value: str) -> str:
    return " ".join(normalize("NFC", value).casefold().split())


def _one_name_edit(left: str, right: str) -> bool:
    """Test distance exactly one, including an adjacent transposition."""
    if min(sum(char.isalpha() for char in name) for name in (left, right)) < 4:
        return False
    if len(left) > len(right):
        left, right = right, left
    if len(right) - len(left) > 1:
        return False
    index = next((i for i, (a, b) in enumerate(zip(left, right)) if a != b), len(left))
    if len(right) != len(left):
        return left[index:] == right[index + 1:]
    if index == len(left):
        return False
    return (left[index + 1:] == right[index + 1:] or
            left[index:index + 2] == right[index:index + 2][::-1] and left[index + 2:] == right[index + 2:])


def demographic_match(left: DemographicIdentity, right: DemographicIdentity) -> MatchReason | None:
    first, last, birth = left
    other_first, other_last, other_birth = right
    if birth != other_birth or not all((first, last, other_first, other_last)):
        return None
    if (first, last) == (other_first, other_last):
        return "exact_names"
    if last == other_last and _one_name_edit(first, other_first):
        return "first_name_one_edit"
    if first == other_first and _one_name_edit(last, other_last):
        return "last_name_one_edit"
    if all(SequenceMatcher(None, a, b, autojunk=False).ratio() >= .85
           for a, b in ((first, other_first), (last, other_last))):
        return "similar_names"
    return None
