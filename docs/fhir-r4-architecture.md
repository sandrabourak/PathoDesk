# FHIR R4 architecture

Phase 12.1 targets [HL7 FHIR R4 4.0.1](https://hl7.org/fhir/R4/) and [MII Pathology Report IG 2026.0.2](https://www.medizininformatik-initiative.de/Kerndatensatz/KDS_Pathologie_Befund_2026_EN/MIIIGModulePathologieBefund.html). The reserved route prefix is `/fhir/R4/`. PostgreSQL, SQLAlchemy, Alembic and the existing clinical services remain authoritative.

## Mapping boundaries

`pathodesk.interoperability.fhir.r4` contains pure mapping primitives. `identity` validates IDs, namespaces and local references. `lifecycle` maps version facts to distinct R4 status sets. `mapping` selects allowed canonical fields. `snapshot` constructs historical document context from the selected report, version, authorization row and specimen findings. These functions take preloaded inputs and run without a session, network service or router. No additional dependency or migration is needed. See the [mapping contract](fhir-r4-mapping.md).

Future retrieval authorizes the exact report version and chooses bounded, indexed reads by report UUID, version UUID and same-case ownership. Use `issued_snapshot()` for version selection, then load the associated authorization and all specimen findings with separate bounded queries. Supply the immutable Case.patient_id to check snapshot ownership. `version_document()` is the existing editor preview reconstruction and can inform future orchestration. Its dynamic warning data and draft-shaped output stay separate from the immutable exchange context. The mapper uses the existing rows directly to preserve distinctions such as absent and empty findings.

## Identity and versioning

- One stable DiagnosticReport logical UUID identifies the Report across all issued versions. Patient, recorded ExaminationRequest, Specimen, Laboratory, Organization and explicitly attributable Practitioner reuse immutable entity UUIDs. A case alone supplies no ServiceRequest identity. PractitionerRole IDs derive from documented affiliation endpoints.
- The fixed UUIDv5 namespace in `identity.py` and its case-sensitive input grammar form a durable contract. Observation inputs are version UUID, specimen UUID and finding kind. Composition and document Bundle use the ReportVersion UUID and distinct discriminators. Narrative, numbering position, display names and export time are outside identity generation.
- The clinical version number is an ordinal in a report lineage. ReportVersion UUID identifies the immutable clinical snapshot. Draft revision and format version are working-storage metadata. Clinical ordinal, UUID and future FHIR `meta.versionId` have separate contracts. Phase 12.1 allocates no REST history versions and assigns no `meta.lastUpdated`. Future REST versions need an explicit change contract, including canonical resource updates. Exporting a fixed snapshot cannot create a new logical document identity.
- Document references use matching Bundle-local `urn:uuid:` values. Historical demographic, referral, specimen, laboratory and clinician entries come from the selected snapshot. The entry ID primitive pins a resource type and entity UUID to the selected document version. Relative REST references may use an explicitly allocated FHIR version, with authorization checked on the target.

## Namespace readiness

An invoking service explicitly supplies a stable, allocated HTTPS identifier namespace root. The root is an identifier naming authority independent of the FHIR endpoint or request hostname. Dedicated suffixes distinguish accession, specimen, external order, report and document identifiers. A specimen business identifier combines percent-encoded accession and specimen label because labels repeat per case. Accession and specimen numbering services stay authoritative.

`Namespaces.require_external()` rejects common synthetic/local roots. Deployment must verify global uniqueness and institutional control, along with any collisions with separately configured authorities. Stored patient system/value pairs are preserved, including the reserved synthetic laboratory namespace `https://pathodesk.example/laboratory-patient`. Real exchange requires a separately approved identity-preserving transition for affected identifiers, such as an authoritative crosswalk and retained historical alias where profiles permit. This phase performs no rewrite or startup configuration check. Existing issuing-authority validation remains authoritative.

## Access and safety

Future services deny by default and check live database-backed grants, laboratory ownership, exact issued-version access and every referenced resource in the bounded graph. Access to one report grants no general patient-record access. Machine integrations need distinct service identities and resource-level grants. Existing human login, MFA, restricted database identities and audit controls remain authoritative.

Provenance is immutable attribution. Current supersession, correction warnings and communication obligations are independently evaluated. `require_safe_exchange()` rejects unknown or unrepresented affected states. The export service applies that boundary before releasing bytes. Explicit external representation of affected safety states remains deferred. Mapping failures carry fixed codes. Log neither clinical input nor validation payloads. Validate inbound resource types, IDs and local references, bound payload and collection sizes, limit requests, allowlist extensions, escape narrative, and reject remote or cross-patient references before retrieval. Remote URLs may appear as identifier systems and are never dereferenced by these helpers.

## Next packages

- **12.2** Implemented immutable [terminology values, local bindings and R4 datatypes](clinical-terminology.md). Authoritative expansion and deployment licensing remain future exchange work.
- **12.3** Implemented [authorized base R4 document export](fhir-r4-export.md), including historical references, provenance and mandatory safety evaluation.
- **12.4** Implemented the [synthetic FHIR API](fhir-r4-api.md) with integration identity, local grants, bounded search, inbound Patient and ServiceRequest and issued document delivery.
- **12.5** Run official profile validation, independent exchange and security verification, and publish final capability documentation.

## Phase 12.3 export

The [authorized document service](fhir-r4-export.md) constructs and validates historical base R4 documents. Secured REST exchange and official conformance verification remain in Phases 12.4 and 12.5.

The [Phase 12.3 corrective contract](fhir-r4-export.md) defines the trusted browser principal, final PostgreSQL authorization snapshot, immutable synthetic namespace and conservative lineage safety policy.
