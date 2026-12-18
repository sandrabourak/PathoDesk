# FHIR R4 pathology document export

Phase 12.3 introduced the Python service for synthetic clinical review. It builds a pathology document from an issued version in PostgreSQL and returns validated JSON bytes only after its audit transaction commits. Phase 12.4 exposes a separate [loopback machine document route](fhir-r4-api.md) with current-issued-version and namespace restrictions. Production exchange, delivery and recipient acknowledgement remain deferred.

## Calling the service

Use `pathodesk.interoperability.fhir.r4.export.export_document` with the database runtime, an authenticated application `Principal`, a report UUID, an exact version UUID or `VersionSelection.LATEST_ISSUED`, `ExportPurpose.SYNTHETIC_CLINICAL_REVIEW`, and an explicit `Representation`. Pass the live browser principal from `authenticated()`. That boundary supplies an opaque session lookup digest after provider and local session verification. Each export checks its expiry, existence and account generation again. The exporter requires `PATHODESK_ENVIRONMENT=development`. A caller-supplied permission set cannot grant access. Latest selection chooses the latest issued row and validates it; unusable latest data never cause a fallback to an older version.

The service rechecks active synthetic access and actual database grants in the operating laboratory. The final authorization decision is the snapshot of one PostgreSQL READ COMMITTED statement under the report lock. A committed session, role, permission or exact-version grant change visible before that statement is applied to the export, including changes made directly by a privileged database administrator. A concurrent change committed after that snapshot orders after the export decision. There is no global authorization lock and this boundary cannot retract bytes already released. The report lock continues through audit commit. Export acquires no account or authorization table locks. [PostgreSQL transaction isolation](https://www.postgresql.org/docs/current/transaction-iso.html) Internal report readers can request an exact or latest version. External clinician access requires an exact issued-version grant. The Development Superadmin override is excluded. No patient history or clinical drafts are included in the exported graph. See [clinical access](clinical-access.md) for role policy. The Phase 12.4 machine endpoint uses its own integration policy and namespace grants for current-version retrieval.

`ExportResult` distinguishes validated base R4 bytes, unresolved MII profile requirements, invalid graph or snapshot, unsupported clinical data, unsafe exchange, access denial and database or audit failure. MII requests are explicitly rejected while full mandatory evidence is missing. No profile assertions are emitted.

## Historical source and resources

The selected sealed, authorized, issued version supplies demographics, identifiers, report sections, referral displays, letterhead and historical specimen findings. Nested Python projections and tuples isolate the context from mutable ORM JSON and draft models. The case and patient association are checked against canonical ownership. The bounded issued lineage must agree with the sealed version chain, the selected case, issuance chronology and applicable revision audit history.

The mapper builds a document Bundle, Composition, DiagnosticReport, Patient, Specimen, Observation, Practitioner and Provenance. Organization and PractitionerRole resources are included where historical identity and documented relationships are recorded. Recorded free-text referral information is preserved in the Composition narrative. New codec-1 authorizations capture the operating laboratory UUID and established initial referral identity. Unchanged amendments and addenda retain established referral provenance. Historical versions remain immutable. A corrected referral lacking an approved historical identity is represented as recorded text. Display-only laboratory references cover older snapshots. No directory record is substituted for missing history.

A case alone supplies no examination request status or intent. Legacy issued versions without authoritative request evidence omit ServiceRequest and its links. A version containing an immutable recorded examination-request snapshot can include its ServiceRequest, local links and recorded narrative facts in base R4. Those facts do not establish full MII conformance. The accession remains separate from the order identifier. The mapper preserves date-only collection precision, existing specimen order, source and preservation text. It omits unrecorded category, missing findings and unsupported clinical codes.

Gross and microscopic Observations use verified structural concepts. Additional specimen observations use text-only concepts and the exact source narrative. No structured diagnosis, grade or absent result is inferred. DiagnosticReport preserves the report-level conclusion. Composition sections preserve clinical information, comments, referral text, specimen findings and supplementary findings. Clinical text is escaped inside XHTML `pre` elements. The FHIR serializer accepts explicit booleans and exact Decimal numbers, rejects floats and non-finite quantities, and limits nesting to 32 levels and output to 8 MiB. The graph is limited to 2,048 entries.

## Identity, lineage and safety

Existing deterministic UUID contracts identify the report, composition, observations, document and historical Bundle entries. Local references resolve to the representations in this Bundle. Previous documents are identified by their stable document identifiers. FHIR REST version metadata remains unallocated. Bundle.timestamp and Bundle.meta.lastUpdated use the immutable issuance time as the deterministic document date. Composition.date uses the selected revision authorization time, and the audit timestamp comes from the current protected database operation.

Original, amended and appended DiagnosticReports use the existing lifecycle mapping. Composition records replacement or append relationships using recorded predecessors. Supplementary findings retain their individual attribution, including those carried into amendments. Provenance separates clinical authorization and issuance from payload generation. It makes no cryptographic signature claim.

The report lock spans version selection, both safety checks and audit commit. The clinical revision, discard, finalize, resolution and notification services take the same report lock. Read-only safety evaluation queries only version metadata and the bounded shared follow-up projection. Unknown or malformed events, unrecognized transitions, missing issued revision evidence, and a lineage or relevant event history above 4,096 records block the export.

An unresolved urgent concern blocks the entire lineage until verified disposition. A completed correction blocks all versions before the verified correction. The corrected and subsequent versions can be exported once remaining warning and notification obligations are cleared. An active potential warning or outstanding notification obligation blocks release. Ordinary supersession is returned as `ExportResult.superseded` separately from the immutable bytes. A future endpoint must provide explicit version and supersession context to the consumer before delivery. No cancelled or entered-in-error state is inferred.

The synthetic installation uses the fixed `https://pathodesk.example` system root from trusted application code. It is independent of request and deployment hostnames, survives reinstalls with the same code, and cannot be changed through an environment variable or export argument. Future institutions need a verified durable installation namespace, a controlled identity transition and a release contract for immutable representation. Existing patient identifier systems are preserved. This correction changes the representation of synthetic documents only.

Subject and Composition header narrative precede ordered section narratives. Component author references carry their historical name and title. One practitioner UUID can have multiple recorded names, with the event-specific display retained on each reference. Consolidated addenda omit whole-document attestation and authorization Provenance. Their component authorization is represented with section author and narrative. The original and complete amendment retain scoped attestation. Issuance Provenance is distinct from authorization and export generation. [FHIR R4 document presentation](https://hl7.org/fhir/R4/documents.html#presentation)

## Verification and limits

The internal validator checks the generated resource subset, including document identity and composition placement, required fields and lifecycle values, local references and their target types, selected patient, and ordered specimen and observation associations. Verified terminology support uses the pinned [clinical terminology catalogue](clinical-terminology.md). The MII package defines requirements beyond these checks, including report category evidence, request metadata and profile-specific specimen and observation constraints. Licensed terminology evidence and independent conformance verification remain open. No HL7 certification or MII conformance claim is made. [FHIR R4 document rules](https://hl7.org/fhir/R4/documents.html)

Run the synthetic two-specimen original, amendment and addendum fixture from the repository root:

```powershell
& .\.local-python\tools\python.exe -m unittest discover -s tests -p test_fhir_export.py -v
```

The fixture constructs in-memory documents by default. The disposable PostgreSQL live clinical access regression exercises the service under the restricted application login. Audit events identify generation outcome, actor, representation and authorized resource scope. They contain neither document bytes nor clinical narrative.

### Reproduce official base R4 validation

Use HL7 Validator CLI 6.5.26 (build 90d1a4cd6d2f) with Java 26.0.1. The [official release](https://github.com/hapifhir/org.hl7.fhir.core/releases/tag/6.5.26) supplies `validator_cli.jar`. The SHA-256 verified for this run was `3a63b27b228c64aca670d57bcbf11f92440f4a51dbcb8ed27320241bdfde143e`.

Download the pinned public packages from the [FHIR package registry](https://packages.fhir.org/) and extract each archive into `local-data/fhir-validation/.fhir/packages/{id}#{version}`. Preserve the `package/` directory inside each entry. The CLI uses these as local implementation dependencies. Generated documents and validation core both use R4 4.0.1. The core archive SHA-256 was `ebd7731df7d36b5b7d39d5fb6c9d77b44bb7fe5742f1a2e87f164738c3289d44`.

| Package | Version |
| --- | --- |
| hl7.fhir.r4.core | 4.0.1 |
| hl7.fhir.xver-extensions | 0.1.0 |
| hl7.terminology.r4 | 6.2.0 |
| hl7.terminology | 6.2.0 |
| hl7.terminology.r5 | 6.2.0 |
| hl7.fhir.uv.extensions.r4 | 5.2.0 |
| hl7.fhir.uv.extensions.r5 | 5.1.0 |
| hl7.fhir.uv.extensions | 5.2.0 |

With the [disposable database test environment](database-runtime.md) active, run the focused integration and legacy snapshot fixtures. This explicit opt-in writes synthetic documents to the ignored fixture directory.

```powershell
$env:PATHODESK_TEST_FHIR_ARTIFACTS = '1'
& .\.local-python\tools\python.exe -m unittest discover -s tests -p test_database_schema.py -k test_live_clinical_access_and_handover -v
& .\.local-python\tools\python.exe -m unittest discover -s tests -p test_fhir_export.py -v
Remove-Item Env:PATHODESK_TEST_FHIR_ARTIFACTS
$validationRoot = (Resolve-Path local-data/fhir-validation).Path
java "-Duser.home=$validationRoot" '-Dfile.encoding=UTF-8' -jar local-data/validator-6.5.26.jar local-data/fhir-validation/live -version 4.0.1 -tx n/a
```

Run the validator with outbound network access blocked. The CLI may still attempt package-version discovery and will use the locally pinned versions. `-tx n/a` disables remote terminology validation. Remove the generated fixture JSON after the validation run. Java and the downloaded artifacts are development-only.

The CLI reports optional DomainResource narratives for supporting resources, optional Observation performer and effective time, and preferred Provenance activity coding. The subject, Composition and section narratives provide the collated document presentation. Actual examination time and individual observation performer are omitted where not recorded. Provenance activities remain text where the available vocabulary would overstate the event. LOINC system and membership warnings reflect unavailable official validation evidence. PathoDesk checks the curated structural codes locally. No official MII or complete terminology validation is claimed. The independent automated XML presentation check is not a viewer integration test.

The final official run reported zero errors and zero notes for all six documents. The validator accepted the deterministic document-entry URNs, local resource references and document invariants without changes to the identity algorithms.

| Synthetic document | Source | Warnings |
| --- | --- | ---: |
| Two-specimen original | Authorized service, disposable PostgreSQL | 29 |
| Supplementary addendum | Authorized service, disposable PostgreSQL | 28 |
| Amendment carrying supplementary findings | Authorized service, disposable PostgreSQL | 29 |
| Addendum following an amendment | Authorized service, disposable PostgreSQL | 28 |
| Corrective amendment after notifications | Authorized service, disposable PostgreSQL | 30 |
| Legacy codec-1 document with missing optional data and escaped Unicode narrative | Pure construction fixture | 39 |

The [synthetic FHIR API](fhir-r4-api.md) also uses this exporter with a distinct machine principal, a current-issue grant and an explicit representation-version discriminator.

Phase 12.4 corrective hardening checks every historical external patient and request identifier namespace at the machine export's final decision. A missing grant for a namespace prevents release of the complete document. [Document disclosure policy](fhir-r4-api.md#phase-124-corrective-hardening)
