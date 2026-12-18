"""Version-level clinical facts and separate R4 resource status mappings."""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from uuid import UUID

from ....report_lifecycle import ReportStatus
from . import MappingError
from .identity import source_uuid


class Revision(StrEnum):
    ORIGINAL = "original"
    AMENDMENT = "amendment"
    ADDENDUM = "addendum"


@dataclass(frozen=True)
class Issuance:
    sealed_at: datetime | None
    authorized_at: datetime | None
    authorized_by: UUID | None
    issued_at: datetime | None
    issued_by: UUID | None
    revision: Revision
    predecessor_id: UUID | None = None


@dataclass(frozen=True)
class ResourceStatuses:
    diagnostic_report: str
    observation: str
    composition: str


def issued_statuses(workflow: ReportStatus, version: Issuance | None) -> ResourceStatuses | None:
    """Return no external status for unissued content. Keep historical status fixed."""
    if not isinstance(workflow, ReportStatus) or workflow is ReportStatus.CANCELLED:
        raise MappingError("unsupported_report_lifecycle")
    if version is None:
        return None
    if not isinstance(version.revision, Revision):
        raise MappingError("unsupported_revision_kind")
    if (version.revision is Revision.ORIGINAL) != (version.predecessor_id is None):
        raise MappingError("inconsistent_revision_lineage")
    if version.predecessor_id is not None:
        source_uuid(version.predecessor_id)
    if (version.authorized_at is None) != (version.authorized_by is None) or (
        (version.issued_at is None) != (version.issued_by is None)
    ):
        raise MappingError("inconsistent_authorization")
    times = (version.sealed_at, version.authorized_at, version.issued_at)
    present = tuple(value for value in times if value is not None)
    for actor in (version.authorized_by, version.issued_by):
        if actor is not None:
            source_uuid(actor)
    if times[:len(present)] != present or any(
        not isinstance(value, datetime) or value.utcoffset() is None for value in present
    ) or tuple(sorted(present)) != present:
        raise MappingError("inconsistent_authorization_chronology")
    if version.issued_at is None:
        return None
    # Existing reason categories do not establish a validated corrected subtype.
    return {
        Revision.ORIGINAL: ResourceStatuses("final", "final", "final"),
        Revision.AMENDMENT: ResourceStatuses("amended", "final", "amended"),
        Revision.ADDENDUM: ResourceStatuses("appended", "final", "amended"),
    }[version.revision]
