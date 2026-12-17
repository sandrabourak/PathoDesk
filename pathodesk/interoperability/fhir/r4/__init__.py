"""Pure HL7 FHIR R4 mapping foundations."""

FHIR_VERSION = "4.0.1"
MII_PATHOLOGY_VERSION = "2026.0.2"
API_BASE_PATH = "/fhir/R4/"


class MappingError(ValueError):
    """A mapping cannot be established from the supplied data."""
