"""Minimal pathology catalogue derived from the pinned MII profile artifacts."""

from enum import StrEnum

from .catalogue import Binding, Catalogue, CodeConstraint, Entry, Strength, ValueSet
from .values import DIAGNOSTIC_SECTION, LOINC, SNOMED_CT, UCUM, Coding, TerminologyError

GUIDE_VERSION = "2026.0.2"
PROFILE_VERSION = "2026.0.0"
PACKAGE = "https://packages.simplifier.net/de.medizininformatikinitiative.kerndatensatz.patho/2026.0.2"
_CANONICAL = "https://www.medizininformatik-initiative.de/fhir/ext/modul-patho"
LOINC_LICENSE = "https://loinc.org/license"
UCUM_SPECIFICATION = "https://ucum.org/ucum"
UCUM_LICENSE = "https://ucum.org/license"
HL7_TERMS = "https://www.hl7.org/legal/ippolicy.cfm"
MII_TERMS = "https://www.medizininformatik-initiative.de/Kerndatensatz/KDS_Pathologie_Befund_2026_EN/MIIIGModulePathologieBefund.html"
_XDS_TYPE = "http://ihe-d.de/CodeSystems/IHEXDStypeCode"
_XDS_CLASS = "http://ihe-d.de/CodeSystems/IHEXDSclassCode"
_KDL = "http://dvmd.de/fhir/CodeSystem/kdl"


class Context(StrEnum):
    REPORT_CODE = "report_code"
    REPORT_CATEGORY = "report_category"
    COMPOSITION_REPORT_SECTION = "composition_report_section"
    COMPOSITION_XDS_TYPE = "composition_xds_type"
    COMPOSITION_XDS_CLASS = "composition_xds_class"
    COMPOSITION_SCT_TYPE = "composition_sct_type"
    COMPOSITION_SCT_CATEGORY = "composition_sct_category"
    COMPOSITION_KDL_TYPE = "composition_kdl_type"
    FINDING_SECTION_CATEGORY = "finding_section_category"
    GROSS_GROUPER = "gross_grouper"
    MICROSCOPIC_GROUPER = "microscopic_grouper"
    DIAGNOSIS_GROUPER = "diagnosis_grouper"
    INTRAOPERATIVE_GROUPER = "intraoperative_grouper"
    ADDITIONAL_GROUPER = "additional_grouper"
    FINDING_CODE = "finding_code"
    REQUEST_CODE = "request_code"
    REQUEST_CATEGORY = "request_category"
    SPECIMEN_COLLECTION = "specimen_collection"
    SPECIMEN_PROCESSING = "specimen_processing"
    SPECIMEN_CONTAINER = "specimen_container"
    SPECIMEN_SITE = "specimen_site"
    SPECIMEN_TYPE = "specimen_type"
    SPECIMEN_BODY_SITE = "specimen_body_site"
    SPECIMEN_CONDITION = "specimen_condition"
    SPECIMEN_ADDITIVE = "specimen_additive"
    PATHOLOGY_UNITS = "pathology_units"


class ReportCategory(StrEnum):
    SURGICAL = "SP"
    CYTOPATHOLOGY = "CP"


# Profile roles are explicit. Finding category and Observation.code are separate paths.
_GROUPERS = (
    (Context.GROSS_GROUPER, "macroscopic", "22634-0", "Pathology report gross observation Narrative"),
    (Context.MICROSCOPIC_GROUPER, "microscopic", "22635-7", "Pathology report microscopic observation Narrative Other stain"),
    (Context.DIAGNOSIS_GROUPER, "diagnostic-conclusion", "22637-3", "Pathology report final diagnosis Narrative"),
    (Context.INTRAOPERATIVE_GROUPER, "intraoperative", "83321-0", "Pathology report intraoperative observation in Specimen Document"),
    (Context.ADDITIONAL_GROUPER, "additional-specified", "100969-5", "Pathology report additional specified observation in Specimen Narrative"),
)
_ADDITIONAL_CATEGORY = "77599-9"
_REPORT_CODE = "60568-3"
_REPORT_SECTION = "60567-5"
_UNITS = (
    ("mm", "millimeter"), ("cm", "centimeter"), ("um", "micrometer"), ("g", "gram"),
    ("mg", "milligram"), ("mL", "milliliter"), ("%", "percent"),
)


def _set(name: str, *members: Coding, complete: bool = False, systems: tuple[str, ...] = ()) -> ValueSet:
    return ValueSet(f"{_CANONICAL}/ValueSet/mii-vs-patho-{name}", PROFILE_VERSION, frozenset(members),
                    complete, frozenset(systems))


def _binding(context: Context, profile: str, path: str, value_set: ValueSet | None = None,
             strength: Strength | None = None, *, fixed: CodeConstraint | None = None,
             pattern: CodeConstraint | None = None) -> Binding:
    return Binding(context, path, f"{_CANONICAL}/StructureDefinition/mii-pr-patho-{profile}", PROFILE_VERSION,
                   value_set, strength, fixed, pattern)


def pathology_catalogue() -> Catalogue:
    """Build the checked-in catalogue when requested. Reuse the result across mappings."""
    sections = _set("section-types-loinc", *(Coding(LOINC, code) for _, _, code, _ in _GROUPERS[:-1]),
                    Coding(LOINC, _ADDITIONAL_CATEGORY), complete=True)
    categories = _set("report-category-hl7", *(Coding(DIAGNOSTIC_SECTION, code.value) for code in ReportCategory), complete=True)
    composition_types = _set("composition-type-snomed-ct", systems=(SNOMED_CT,))
    all_loinc = _set("all-loinc", *(Coding(LOINC, code) for _, _, code, _ in _GROUPERS),
                     Coding(LOINC, _REPORT_CODE), Coding(LOINC, _REPORT_SECTION), Coding(LOINC, _ADDITIONAL_CATEGORY),
                     systems=(LOINC,))
    units = ValueSet("urn:pathodesk:valueset:pathology-units", "1",
                     frozenset(Coding(UCUM, code) for code, _ in _UNITS), True)
    bindings = (
        _binding(Context.REPORT_CODE, "report", "DiagnosticReport.code.coding:pathology-report",
                 pattern=CodeConstraint(_REPORT_CODE, LOINC)),
        _binding(Context.REPORT_CATEGORY, "report", "DiagnosticReport.category", categories, Strength.EXTENSIBLE),
        _binding(Context.COMPOSITION_REPORT_SECTION, "composition", "Composition.section:patho-diagnostic-report.code.coding",
                 pattern=CodeConstraint(_REPORT_SECTION, LOINC)),
        _binding(Context.COMPOSITION_XDS_TYPE, "composition", "Composition.type.coding:XDS",
                 fixed=CodeConstraint("PATH", _XDS_TYPE)),
        _binding(Context.COMPOSITION_XDS_CLASS, "composition", "Composition.category.coding:IHE",
                 fixed=CodeConstraint("BEF", _XDS_CLASS)),
        _binding(Context.COMPOSITION_SCT_TYPE, "composition", "Composition.type.coding:sct",
                 composition_types, Strength.EXTENSIBLE, pattern=CodeConstraint(system=SNOMED_CT)),
        _binding(Context.COMPOSITION_SCT_CATEGORY, "composition", "Composition.category.coding:sct",
                 composition_types, Strength.EXTENSIBLE, pattern=CodeConstraint(system=SNOMED_CT)),
        _binding(Context.COMPOSITION_KDL_TYPE, "composition", "Composition.type.coding:KDL",
                 _set("composition-type-kdl", systems=(_KDL,)), Strength.EXTENSIBLE),
        _binding(Context.FINDING_SECTION_CATEGORY, "finding", "Observation.category:section-type", sections, Strength.REQUIRED),
        *(_binding(context, f"{profile}-grouper", "Observation.code", pattern=CodeConstraint(code, LOINC))
          for context, profile, code, _ in _GROUPERS),
        _binding(Context.FINDING_CODE, "base-observation", "Observation.code.coding", all_loinc, Strength.PREFERRED),
        _binding(Context.REQUEST_CODE, "service-request", "ServiceRequest.code",
                 _set("service-request-code", systems=(SNOMED_CT, LOINC)), Strength.EXTENSIBLE),
        _binding(Context.REQUEST_CATEGORY, "service-request", "ServiceRequest.category",
                 pattern=CodeConstraint("726007", SNOMED_CT)),
        _binding(Context.SPECIMEN_COLLECTION, "specimen", "Specimen.collection.method",
                 _set("collection-method-snomed-ct", systems=(SNOMED_CT,)), Strength.EXTENSIBLE),
        _binding(Context.SPECIMEN_PROCESSING, "specimen", "Specimen.processing.procedure",
                 _set("processing-procedure-snomed-ct", systems=(SNOMED_CT,)), Strength.EXTENSIBLE),
        _binding(Context.SPECIMEN_CONTAINER, "specimen", "Specimen.container.type",
                 _set("container-type-snomed-ct", systems=(SNOMED_CT,)), Strength.REQUIRED),
        _binding(Context.SPECIMEN_TYPE, "specimen", "Specimen.type",
                 ValueSet("http://terminology.hl7.org/ValueSet/v2-0487", None, frozenset(), False), Strength.EXAMPLE),
        _binding(Context.SPECIMEN_BODY_SITE, "specimen", "Specimen.collection.bodySite",
                 ValueSet("http://hl7.org/fhir/ValueSet/body-site", None, frozenset(), False), Strength.EXAMPLE),
        _binding(Context.SPECIMEN_CONDITION, "specimen", "Specimen.condition",
                 ValueSet("http://terminology.hl7.org/ValueSet/v2-0493", None, frozenset(), False), Strength.EXTENSIBLE),
        _binding(Context.SPECIMEN_ADDITIVE, "specimen", "Specimen.container.additiveCodeableConcept",
                 ValueSet("http://terminology.hl7.org/ValueSet/v2-0371", None, frozenset(), False), Strength.EXAMPLE),
        _binding(Context.SPECIMEN_SITE, "base-observation", "Observation.bodySite.coding:sct",
                 ValueSet("https://www.medizininformatik-initiative.de/fhir/ext/modul-biobank/ValueSet/sct-body-structures",
                          None, frozenset(), False), Strength.REQUIRED, pattern=CodeConstraint(system=SNOMED_CT)),
        Binding(Context.PATHOLOGY_UNITS, "Quantity.code", "urn:pathodesk:profile:measurement-units", "1", units, Strength.REQUIRED),
    )
    entries = [
        Entry(Coding(LOINC, code, display=label), "Report section grouper", f"https://loinc.org/{code}/",
              LOINC_LICENSE, (context, Context.FINDING_CODE) + ((Context.FINDING_SECTION_CATEGORY,)
              if context != Context.ADDITIONAL_GROUPER else ()))
        for context, _, code, label in _GROUPERS
    ]
    for code, label, context in (
        (_REPORT_CODE, "Pathology synoptic report", Context.REPORT_CODE),
        (_REPORT_SECTION, "Comprehensive pathology report panel", Context.COMPOSITION_REPORT_SECTION),
        (_ADDITIONAL_CATEGORY, "Additional documentation", Context.FINDING_SECTION_CATEGORY),
    ):
        entries.append(Entry(Coding(LOINC, code, display=label), "Report structure", f"https://loinc.org/{code}/",
                             LOINC_LICENSE, (context, Context.FINDING_CODE)))
    entries.extend((
        Entry(Coding(DIAGNOSTIC_SECTION, "SP", "2.9", "Surgical Pathology"), "Explicit report category",
              "https://hl7.org/fhir/R4/v2/0074/index.html", HL7_TERMS, (Context.REPORT_CATEGORY,)),
        Entry(Coding(DIAGNOSTIC_SECTION, "CP", "2.9", "Cytopathology"), "Explicit report category",
              "https://hl7.org/fhir/R4/v2/0074/index.html", HL7_TERMS, (Context.REPORT_CATEGORY,)),
        Entry(Coding(_XDS_TYPE, "PATH"), "MII Composition XDS type slice", PACKAGE, MII_TERMS, (Context.COMPOSITION_XDS_TYPE,)),
        Entry(Coding(_XDS_CLASS, "BEF"), "MII Composition IHE class slice", PACKAGE, MII_TERMS, (Context.COMPOSITION_XDS_CLASS,)),
    ))
    entries.extend(Entry(Coding(UCUM, code, "2.3", label), "Supported unit subset", UCUM_SPECIFICATION,
                         UCUM_LICENSE, (Context.PATHOLOGY_UNITS,)) for code, label in _UNITS)
    return Catalogue(revision="1", guide_version=GUIDE_VERSION,
                     systems=(LOINC, SNOMED_CT, UCUM, DIAGNOSTIC_SECTION, _XDS_TYPE, _XDS_CLASS, _KDL),
                     entries=entries, bindings=bindings)


def report_category(category: ReportCategory | None) -> Coding | None:
    """Map a confirmed category. An unknown pathology workflow supplies no default."""
    if category is None:
        return None
    if not isinstance(category, ReportCategory):
        raise TerminologyError("unconfirmed_report_category")
    return Coding(DIAGNOSTIC_SECTION, category.value)
