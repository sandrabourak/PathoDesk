"""Stable resource identities, business identifiers and local references."""

from dataclasses import dataclass
from enum import StrEnum
import re
from typing import TypedDict
from urllib.parse import quote, urlsplit
from uuid import UUID, uuid5

from ....numbering import LAB_SYSTEM
from . import MappingError

_LOGICAL_ID = re.compile(r"[A-Za-z0-9.-]{1,64}")
_URI = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*:[^\s\x00-\x1f\x7f]+")
_DERIVATION_NAMESPACE = UUID("72e108ee-f41d-4c45-8b5c-836699e71c1d")


class Resource(StrEnum):
    PATIENT = "Patient"
    ORGANIZATION = "Organization"
    PRACTITIONER = "Practitioner"
    PRACTITIONER_ROLE = "PractitionerRole"
    REQUEST = "ServiceRequest"
    SPECIMEN = "Specimen"
    REPORT = "DiagnosticReport"
    OBSERVATION = "Observation"
    COMPOSITION = "Composition"
    BUNDLE = "Bundle"
    PROVENANCE = "Provenance"
    AUDIT_EVENT = "AuditEvent"


class Finding(StrEnum):
    GROSS = "gross_description"
    MICROSCOPIC = "microscopic_description"
    IMMUNOHISTOCHEMISTRY = "immunohistochemistry"
    SPECIAL_STAINS = "special_stains"
    MOLECULAR = "molecular_studies"


class IdentifierKind(StrEnum):
    ACCESSION = "accession"
    SPECIMEN = "specimen"
    EXTERNAL_ORDER = "external-order"
    REPORT = "report"
    DOCUMENT = "document"


class Identifier(TypedDict):
    system: str
    value: str


def logical_id(value: str | UUID) -> str:
    """Validate an R4 id without changing its spelling."""
    identifier = str(value) if isinstance(value, UUID) else value
    if not isinstance(identifier, str) or not _LOGICAL_ID.fullmatch(identifier):
        raise MappingError("invalid_resource_id")
    return identifier


def source_uuid(value: str | UUID) -> UUID:
    """Accept immutable source UUIDs and their canonical snapshot spelling."""
    if isinstance(value, UUID) and value.int:
        return value
    if isinstance(value, str) and len(value) == 36:
        try:
            identity = UUID(value)
        except ValueError:
            pass
        else:
            if identity.int and str(identity) == value:
                return identity
    raise MappingError("invalid_source_identity")


def observation_id(version_id: UUID, specimen_id: UUID, finding: Finding) -> UUID:
    """Identify a single specimen finding within an immutable clinical version."""
    if not isinstance(finding, Finding):
        raise MappingError("invalid_finding_kind")
    return uuid5(_DERIVATION_NAMESPACE, f"Observation/{source_uuid(version_id)}/{source_uuid(specimen_id)}/{finding}")


def composition_id(version_id: UUID) -> UUID:
    return uuid5(_DERIVATION_NAMESPACE, f"Composition/{source_uuid(version_id)}")


def bundle_id(version_id: UUID, representation_version: str | None = None) -> UUID:
    grammar = f"Bundle/document/{source_uuid(version_id)}"
    if representation_version is not None:
        grammar += "/" + logical_id(representation_version)
    return uuid5(_DERIVATION_NAMESPACE, grammar)


def document_entry_id(version_id: UUID, resource: Resource, identity: UUID) -> UUID:
    """Pin an entity's document reference to its selected historical representation."""
    if not isinstance(resource, Resource):
        raise MappingError("invalid_resource_type")
    return uuid5(_DERIVATION_NAMESPACE, f"BundleEntry/{source_uuid(version_id)}/{resource}/{source_uuid(identity)}")


def affiliation_id(practitioner_id: UUID, organization_id: UUID) -> UUID:
    """Identify one documented practitioner–organization affiliation."""
    return uuid5(_DERIVATION_NAMESPACE, f"PractitionerRole/{source_uuid(practitioner_id)}/{source_uuid(organization_id)}")


def relative_reference(resource: Resource, identity: str | UUID, *, version: str | UUID | None = None) -> str:
    """Build a local reference using a caller-supplied FHIR version, if allocated."""
    if not isinstance(resource, Resource):
        raise MappingError("invalid_resource_type")
    path = f"{resource}/{logical_id(identity)}"
    return f"{path}/_history/{logical_id(version)}" if version is not None else path


def document_reference(entry_id: UUID) -> str:
    """Build a Bundle fullUrl/reference for a pinned document entry."""
    return f"urn:uuid:{source_uuid(entry_id)}"


def identifier(system: str, value: str) -> Identifier:
    """Validate a recorded pair and preserve both values verbatim."""
    if not isinstance(system, str) or not _URI.fullmatch(system):
        raise MappingError("invalid_identifier_system")
    if not isinstance(value, str) or not value.strip() or any(ord(char) < 32 for char in value):
        raise MappingError("invalid_identifier_value")
    return {"system": system, "value": value}


_RESERVED_SUFFIXES = (".localhost", ".local", ".localdomain", ".home.arpa", ".example", ".invalid",
                      ".test", ".example.com", ".example.net", ".example.org")


@dataclass(frozen=True)
class Namespaces:
    """An explicitly allocated HTTPS namespace root, independent of routing."""

    root: str

    def __post_init__(self) -> None:
        if not isinstance(self.root, str) or len(self.root) > 512 or not re.fullmatch(
            r"https://[a-z0-9.-]+(?:/[A-Za-z0-9_-]+)*", self.root
        ):
            raise MappingError("invalid_namespace")
        host = urlsplit(self.root).hostname or ""
        if len(host) > 253 or not re.fullmatch(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}", host):
            raise MappingError("invalid_namespace")
        if self.root == LAB_SYSTEM:
            raise MappingError("reserved_laboratory_identifier_system")

    def require_external(self) -> None:
        """Reject example/local domains. Deployment must verify allocation."""
        host = urlsplit(self.root).hostname or ""
        if ("." + host).endswith(_RESERVED_SUFFIXES):
            raise MappingError("external_namespace_required")

    def business_identifier(self, kind: IdentifierKind, value: str) -> Identifier:
        if not isinstance(kind, IdentifierKind):
            raise MappingError("invalid_identifier_kind")
        return identifier(f"{self.root}/{kind}", value)

    def specimen_identifier(self, accession: str, specimen: str) -> Identifier:
        # Local specimen labels repeat between cases. Encode both segments without ambiguity.
        parts = [identifier(self.root, value)["value"] for value in (accession, specimen)]
        return self.business_identifier(IdentifierKind.SPECIMEN, "/".join(quote(part, safe="") for part in parts))
