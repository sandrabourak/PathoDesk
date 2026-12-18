# Clinical terminology foundation

Phase 12.2 adds immutable domain values, an indexed local catalogue and a thin FHIR R4 4.0.1 datatype adapter. A service can explicitly initialize `pathology_catalogue()` once and reuse the read-only result. Imports, validation and conversion require no HTTP, database session, mutable registry or runtime download. Terminology identifiers are data. The package never resolves them as network destinations. Stable error codes omit supplied values.

## Values and serialization

- `Coding` preserves the system URI, code, optional release, display and explicitly supplied user-selection indicator. Use `http://loinc.org`, `http://snomed.info/sct`, `http://unitsofmeasure.org` and `http://terminology.hl7.org/CodeSystem/v2-0074` exactly. Prefer institution-controlled, stable canonical URIs for local systems. Register those systems and their evidence in an explicitly initialized catalogue. A ValueSet URI identifies a selection of codes and must never be used as `Coding.system`.
- `CodeableConcept` holds a tuple of codings and optional original wording. Use text-only concepts where the target permits them and omit the concept when no information was recorded. A repeated system/code is rejected. Equivalence of distinct codings requires evidence from the source workflow or a validated map.
- `Quantity` accepts finite bounded `Decimal` values and preserves fractional precision. A free-text unit can remain uncoded. A recorded comparator is optional. The R4 adapter retains `Decimal` in the field representation. Use `quantity_json()` for an exact decimal JSON number at the datatype boundary. Phase 12.3 must use a decimal-aware serializer when embedding the value in resources. Keep unit release evidence in the domain record because R4 Quantity has no version element. Clinical unit appropriateness needs its own context.
- Explicit absence, unknown, not performed, not assessable and not applicable are distinct structured states. `ClinicalState` provides vocabulary for later structured fields. Missing information and text-only clinical observations retain their own representations. Nothing converts report prose into a code, a quantity or a FHIR `dataAbsentReason`.

For example, the synthetic measurement below serializes as `{"value":1.230,"unit":"mm","system":"http://unitsofmeasure.org","code":"mm"}`.

```python
from pathodesk.interoperability.fhir.r4.terminology import quantity_json
from pathodesk.terminology.values import UCUM, Coding, Quantity

measurement = Quantity.from_text("1.230", unit="mm", coding=Coding(UCUM, "mm"))
wire_value = quantity_json(measurement)
```

## Pinned catalogue

The local catalogue is revision **1**. Its profile and ValueSet rules come from MII package **2026.0.2**, SHA-1 `909046879b3f600f23a520fc5a3e8f0cc4527b20`. Its individual pathology StructureDefinition and ValueSet resources declare **2026.0.0**. Those versions never stand in for LOINC, SNOMED CT or other terminology releases. The catalogue records HL7 v2 table 0074 version **2.9** and the case-sensitive UCUM **2.3** subset. LOINC entries are verified against the pinned profile references without an asserted LOINC release. A caller-supplied LOINC release requires separate verification. [Pinned package](https://packages.simplifier.net/de.medizininformatikinitiative.kerndatensatz.patho/2026.0.2) · [HL7 R4 table 0074](https://hl7.org/fhir/R4/v2/0074/index.html) · [UCUM specification](https://ucum.org/ucum)

| Context | Verified local scope |
|---|---|
| DiagnosticReport pathology code | LOINC `60568-3` on the pathology-report coding slice. |
| Composition pathology report section | LOINC `60567-5` on the report-section coding. |
| Composition type and category | Fixed `PATH` and `BEF` in the respective IHE XDS slices, paired with the inherited systems from the snapshot. KDL and SNOMED CT type/category bindings are represented with unresolved expansions. |
| Report category | HL7 v2-0074 `SP` or `CP` only with a documented classification. The helper supplies no default. |
| Gross, microscopic, diagnostic conclusion and intraoperative groupers | LOINC `22634-0`, `22635-7`, `22637-3`, `83321-0` respectively. |
| Additional-observation grouper | LOINC `100969-5` in `mii-pr-patho-additional-specified-grouper`. |
| Finding section category | The five enumerated section-category members, including LOINC `77599-9` for additional documentation. Individual IHC, stain or molecular findings need their own examination code where required. |
| Specimen and request | Structural binding metadata covers type, body site, collection, condition, processing, container and additive where applicable. Request category checks the pinned SNOMED CT pattern and relies on separately supplied terminology verification. |
| Units | UCUM `mm`, `cm`, `um`, `g`, `mg`, `mL`, `%`. A code outside this application subset may be valid UCUM elsewhere. |

The narrative terminology guide lists `77599-9` in the section ValueSet. The machine-readable profile separately patterns the additional-specified grouper with `100969-5`. The English request guide describes a preferred binding and fixed completed status. The packaged StructureDefinition gives `ServiceRequest.code` an **extensible** binding, patterns the intent as `order` and marks status Must Support. The catalogue follows the packaged constraints. A local case alone supplies no authoritative order intent, status or code. Phase 12.4 can preserve these facts when an imported examination request is captured in the issued snapshot. This supports base R4 representation while MII terminology evidence remains incomplete. [MII terminology guide](https://www.medizininformatik-initiative.de/Kerndatensatz/KDS_Pathologie_Befund_2026_EN/MIIIGModulePathologieBefund-Technicalimplementation-Terminologies.html)

## Validation and integration

Model construction checks structure and bounds. Recognition checks exact code-system and release evidence in the catalogue. A versionless lookup can use a unique catalogue entry without adding its version to the recorded value. Context validation checks fixed codes and patterns independently of ValueSet membership. A fixed rule operates on the applicable coding slice, with exact supplied constraints and one coding. A pattern can match a member of a concept with equivalent codings. Callers must select the slice before validating it.

- A complete ValueSet can disprove membership. An incomplete set leaves unavailable membership unresolved. Required bindings reject missing coded information, and unresolved membership cannot support exchange.
- Extensible bindings need an appropriate member or a justified alternative with contextual review. An explicit justification is recorded in the validation result as requiring review. Preferred and example bindings permit alternatives while reporting unverified membership. The result distinguishes `verified`, `invalid`, `unknown` and `unsupported`. A permitted alternative carries no conformance claim.
- Later authoritative validation can resolve missing release information, active status, hierarchy and membership using the original values and the same binding context. Supply licensed data or an authorized validation service in a future phase. This phase implements neither expansion nor terminology-network integration.
- Future template definitions can associate versioned answer options with these values, measurement types and explicit states. Persist original system, code, release, recorded display, wording and clinical attribution in authorized snapshots. Catalogue updates do not rewrite historical representations. Corrections follow the existing amendment workflow.

## Distribution

This material contains content from LOINC (http://loinc.org). LOINC is copyright © Regenstrief Institute, Inc. and the Logical Observation Identifiers Names and Codes (LOINC) Committee and is available at no cost under the license at http://loinc.org/license. LOINC® is a registered United States trademark of Regenstrief Institute, Inc.

The catalogue includes only the small set of referenced LOINC terms and corresponding displays, case-sensitive UCUM symbols, HL7 category entries and MII-derived profile constraints. Preserve the LOINC notice with distribution, make it accessible from the download location, and retain the other linked notices. The unit symbols follow the UCUM specification © Regenstrief Institute, Inc. and the UCUM Organization. MII profile constraint attribution follows the published guide. No vendor terminology package or extracted SNOMED CT catalogue entries are included. The request-category pattern records the identifier printed in the MII profile. SNOMED CT specimen concepts and KDL membership remain unresolved until appropriately licensed evidence is supplied. Deployments must consult the applicable license for their distribution and use. [LOINC license](https://loinc.org/license) · [UCUM license](https://ucum.org/license) · [HL7 IP policy](https://www.hl7.org/legal/ippolicy.cfm) · [MII guide notices](https://www.medizininformatik-initiative.de/Kerndatensatz/KDS_Pathologie_Befund_2026_EN/MIIIGModulePathologieBefund.html) · [MII terminology licensing](https://mii-termserv.de/en/licenses)

The [document export boundary](fhir-r4-export.md) validates structural codes and preserves exact nested Decimal values and explicit selection flags. Unresolved profile requirements prevent MII export.
