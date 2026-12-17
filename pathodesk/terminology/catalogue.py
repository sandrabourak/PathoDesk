"""Bounded offline catalogue and context-specific terminology validation."""

from dataclasses import dataclass, field
from enum import StrEnum
from itertools import islice
from types import MappingProxyType
from typing import Iterable, Mapping, TypeVar

from .values import CodeableConcept, Coding, TerminologyError, bounded_text, canonical_uri


class Outcome(StrEnum):
    VERIFIED = "verified"
    INVALID = "invalid"
    UNKNOWN = "unknown"
    UNSUPPORTED = "unsupported"


class Strength(StrEnum):
    REQUIRED = "required"
    EXTENSIBLE = "extensible"
    PREFERRED = "preferred"
    EXAMPLE = "example"


@dataclass(frozen=True, slots=True)
class Validation:
    outcome: Outcome
    reason: str
    allowed: bool | None


@dataclass(frozen=True, slots=True)
class Entry:
    coding: Coding
    purpose: str
    source: str
    license: str
    contexts: tuple[str, ...]
    verification: Outcome = Outcome.VERIFIED

    def __post_init__(self) -> None:
        if not isinstance(self.coding, Coding) or self.coding.user_selected is not None:
            raise TerminologyError("invalid_catalogue_coding")
        for value in (self.purpose, self.license):
            bounded_text(value, 512, "missing_catalogue_metadata")
        canonical_uri(self.source)
        if not isinstance(self.contexts, tuple) or not 1 <= len(self.contexts) <= 32:
            raise TerminologyError("invalid_catalogue_contexts")
        for context in self.contexts:
            bounded_text(context, 128, "invalid_catalogue_context")
        if not isinstance(self.verification, Outcome) or self.verification not in (Outcome.VERIFIED, Outcome.UNKNOWN):
            raise TerminologyError("invalid_catalogue_verification")


@dataclass(frozen=True, slots=True)
class ValueSet:
    url: str
    version: str | None
    members: frozenset[Coding]
    complete: bool
    systems: frozenset[str] = frozenset()
    _pairs: frozenset[tuple[str, str]] = field(init=False, repr=False)

    def __post_init__(self) -> None:
        canonical_uri(self.url)
        if self.version is not None:
            bounded_text(self.version, 128, "invalid_value_set_version")
        if (type(self.complete) is not bool or not isinstance(self.members, frozenset) or len(self.members) > 5000
            or not all(isinstance(item, Coding) and item.display is None and item.user_selected is None for item in self.members)):
            raise TerminologyError("invalid_value_set_members")
        if len({item.key for item in self.members}) != len(self.members):
            raise TerminologyError("duplicate_value_set_member")
        if not isinstance(self.systems, frozenset) or len(self.systems) > 32:
            raise TerminologyError("invalid_value_set_systems")
        for system in self.systems:
            canonical_uri(system)
        if self.systems and any(item.system not in self.systems for item in self.members):
            raise TerminologyError("member_outside_value_set_systems")
        object.__setattr__(self, "_pairs", frozenset((item.system, item.code) for item in self.members))


@dataclass(frozen=True, slots=True)
class CodeConstraint:
    """Only fields explicitly constrained by the profile are supplied."""

    code: str | None = None
    system: str | None = None
    display: str | None = None

    def __post_init__(self) -> None:
        if self.system is not None:
            canonical_uri(self.system)
        if self.code is not None:
            bounded_text(self.code, 256, "invalid_constraint_code")
        if self.display is not None:
            bounded_text(self.display, 4096, "invalid_constraint_display")
        if self.code is None and self.system is None:
            raise TerminologyError("empty_code_constraint")

    def matches(self, coding: Coding) -> bool:
        return all(expected is None or actual == expected for expected, actual in (
            (self.system, coding.system), (self.code, coding.code), (self.display, coding.display)
        ))


@dataclass(frozen=True, slots=True)
class Binding:
    context: str
    path: str
    profile: str
    profile_version: str
    value_set: ValueSet | None = None
    strength: Strength | None = None
    fixed: CodeConstraint | None = None
    pattern: CodeConstraint | None = None

    def __post_init__(self) -> None:
        bounded_text(self.context, 128, "invalid_binding_context")
        bounded_text(self.path, 256, "invalid_binding_path")
        bounded_text(self.profile_version, 128, "invalid_profile_version")
        canonical_uri(self.profile)
        if ((self.value_set is None) != (self.strength is None)
            or (self.value_set is not None and not isinstance(self.value_set, ValueSet))
            or (self.strength is not None and not isinstance(self.strength, Strength))
            or (self.fixed is not None and not isinstance(self.fixed, CodeConstraint))
            or (self.pattern is not None and not isinstance(self.pattern, CodeConstraint))
            or (self.value_set is None and self.fixed is None and self.pattern is None)):
            raise TerminologyError("invalid_binding")


Item = TypeVar("Item")


def _bounded(items: Iterable[Item]) -> tuple[Item, ...]:
    result = tuple(islice(items, 5001))
    if len(result) > 5000:
        raise TerminologyError("catalogue_size_limit")
    return result


@dataclass(frozen=True, slots=True, init=False)
class Catalogue:
    revision: str
    guide_version: str
    systems: frozenset[str]
    entries: Mapping[tuple[str, str, str | None], Entry]
    bindings: Mapping[str, Binding]
    _defaults: Mapping[tuple[str, str], Entry]

    def __init__(self, *, revision: str, guide_version: str, systems: Iterable[str],
                 entries: Iterable[Entry], bindings: Iterable[Binding]) -> None:
        bounded_text(revision, 128, "invalid_catalogue_revision")
        bounded_text(guide_version, 128, "invalid_guide_version")
        system_list = _bounded(systems)
        for system in system_list:
            canonical_uri(system)
        if len(set(system_list)) != len(system_list):
            raise TerminologyError("duplicate_code_system")
        binding_index = {}
        value_sets = {}
        for binding in _bounded(bindings):
            if not isinstance(binding, Binding) or binding.context in binding_index:
                raise TerminologyError("invalid_or_duplicate_binding")
            value_set = binding.value_set
            if value_set:
                key = (value_set.url, value_set.version)
                if key in value_sets and value_sets[key] != value_set:
                    raise TerminologyError("conflicting_value_set")
                value_sets[key] = value_set
                if (any(coding.system not in system_list for coding in value_set.members)
                    or not value_set.systems <= set(system_list)):
                    raise TerminologyError("unknown_binding_system")
            for constraint in (binding.fixed, binding.pattern):
                if constraint and constraint.system is not None and constraint.system not in system_list:
                    raise TerminologyError("unknown_binding_system")
            binding_index[binding.context] = binding
        if any(uri in system_list for uri, _ in value_sets):
            raise TerminologyError("value_set_is_not_a_code_system")
        entry_index = {}
        for entry in _bounded(entries):
            if not isinstance(entry, Entry) or entry.coding.system not in system_list or entry.coding.key in entry_index:
                raise TerminologyError("invalid_or_duplicate_catalogue_entry")
            if entry.coding.version is not None and entry.coding.version == guide_version:
                raise TerminologyError("guide_version_as_code_system_version")
            if any(context not in binding_index for context in entry.contexts):
                raise TerminologyError("unknown_catalogue_binding")
            entry_index[entry.coding.key] = entry
        by_pair: dict[tuple[str, str], list[Entry]] = {}
        for (system, code, _), entry in entry_index.items():
            by_pair.setdefault((system, code), []).append(entry)
        defaults = {pair: choices[0] for pair, choices in by_pair.items() if len(choices) == 1}
        for value_set in value_sets.values():
            if any(coding.key not in entry_index and
                   (coding.version is not None or (coding.system, coding.code) not in defaults)
                   for coding in value_set.members):
                raise TerminologyError("unknown_value_set_member")
        object.__setattr__(self, "revision", revision)
        object.__setattr__(self, "guide_version", guide_version)
        object.__setattr__(self, "systems", frozenset(system_list))
        object.__setattr__(self, "entries", MappingProxyType(entry_index))
        object.__setattr__(self, "bindings", MappingProxyType(binding_index))
        object.__setattr__(self, "_defaults", MappingProxyType(defaults))

    def lookup(self, coding: Coding) -> Entry | None:
        """Use exact release identity. A versionless entry cannot verify a release."""
        entry = self.entries.get(coding.key)
        return self._defaults.get((coding.system, coding.code)) if entry is None and coding.version is None else entry

    def recognize(self, coding: Coding) -> Validation:
        if coding.system not in self.systems:
            return Validation(Outcome.UNSUPPORTED, "code_system_unsupported", None)
        entry = self.lookup(coding)
        if entry is None or entry.verification is Outcome.UNKNOWN:
            return Validation(Outcome.UNKNOWN, "code_or_release_unverified", None)
        return Validation(Outcome.VERIFIED, "catalogue_entry_verified", True)

    def contains(self, value_set: ValueSet, coding: Coding) -> Outcome:
        if value_set.systems and coding.system not in value_set.systems:
            return Outcome.INVALID
        member = Coding(coding.system, coding.code, coding.version)
        if member in value_set.members or Coding(coding.system, coding.code) in value_set.members:
            return self.recognize(coding).outcome
        if value_set.complete:
            if (coding.system, coding.code) not in value_set._pairs:
                return Outcome.INVALID
            if coding.version is not None and self.recognize(coding).outcome is Outcome.VERIFIED:
                return Outcome.INVALID
        return Outcome.UNKNOWN

    def validate(self, context: str, concept: CodeableConcept, *, alternative_justified: bool = False) -> Validation:
        """Assess the selected element only. The result is not resource conformance."""
        binding = self.bindings.get(context)
        if binding is None:
            return Validation(Outcome.UNSUPPORTED, "binding_context_unsupported", None)
        if binding.fixed and (len(concept.codings) != 1 or not binding.fixed.matches(concept.codings[0])):
            return Validation(Outcome.INVALID, "fixed_code_mismatch", False)
        if binding.pattern and not any(binding.pattern.matches(coding) for coding in concept.codings):
            return Validation(Outcome.INVALID, "coding_pattern_mismatch", False)
        if binding.value_set is None:
            constraint = binding.fixed or binding.pattern
            if any(constraint.matches(coding) and self.recognize(coding).outcome is Outcome.VERIFIED
                   for coding in concept.codings):
                return Validation(Outcome.VERIFIED, "profile_code_verified", True)
            return Validation(Outcome.UNKNOWN, "profile_code_unverified", None)
        members = {self.contains(binding.value_set, coding) for coding in concept.codings}
        if Outcome.VERIFIED in members:
            return Validation(Outcome.VERIFIED, "value_set_member_verified", True)
        if binding.strength in (Strength.PREFERRED, Strength.EXAMPLE):
            return Validation(Outcome.UNKNOWN, "membership_not_required", True)
        if binding.strength is Strength.REQUIRED and (not members or members == {Outcome.INVALID}):
            return Validation(Outcome.INVALID, "required_value_set_member_missing", False)
        if binding.strength is Strength.EXTENSIBLE and alternative_justified is True:
            return Validation(Outcome.UNKNOWN, "justified_alternative_requires_review", None)
        return Validation(Outcome.UNKNOWN, "value_set_membership_unresolved", None)
