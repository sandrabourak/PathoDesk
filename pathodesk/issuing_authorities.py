"""Installation-specific directory of established external identifier systems."""

import os
from functools import lru_cache

from pydantic import TypeAdapter, ValidationError

from .clinical_repository import ClinicalError
from .models import Label, PatientIdentifier, RecordModel
from .numbering import LAB_SYSTEM


class IssuingAuthority(RecordModel):
    system: Label
    name: Label


@lru_cache(maxsize=1)
def _parse_authorities(config: str) -> tuple[IssuingAuthority, ...]:
    try:
        entries = TypeAdapter(tuple[IssuingAuthority, ...]).validate_json(config)
        systems, names = set(), set()
        for entry in entries:
            PatientIdentifier(system=entry.system, value=entry.name)
            name = entry.name.casefold()
            if entry.system == LAB_SYSTEM or entry.system in systems or name in names:
                raise ValueError("Duplicate or reserved issuing authority")
            systems.add(entry.system)
            names.add(name)
    except (ValidationError, ValueError):
        raise ClinicalError(503, "issuing_authorities_unavailable") from None
    return tuple(sorted(entries, key=lambda entry: entry.name.casefold()))


def issuing_authorities() -> tuple[IssuingAuthority, ...]:
    return _parse_authorities(os.environ.get("PATHODESK_ISSUING_AUTHORITIES") or "[]")


def require_configured_authorities(identifiers) -> None:
    if not identifiers:
        return
    if any(item.system == LAB_SYSTEM for item in identifiers):
        raise ClinicalError(422, "laboratory_identifier_reserved")
    allowed = {entry.system for entry in issuing_authorities()}
    if any(item.system not in allowed for item in identifiers):
        raise ClinicalError(422, "issuing_authority_not_configured")
