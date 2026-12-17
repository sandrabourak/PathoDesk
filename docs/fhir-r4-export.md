# FHIR R4 pathology document export

Phase 12.3 adds a Python service for synthetic clinical review. It builds a pathology document from an issued version in PostgreSQL and returns validated JSON bytes only after its audit transaction commits. The service has no HTTP route. Production exchange, delivery and recipient acknowledgement remain outside this phase.

## Calling the service

Use `pathodesk.interoperability.fhir.r4.export.export_document` with the database runtime, an authenticated application `Principal`, a report UUID, an exact version UUID or `VersionSelection.LATEST_ISSUED`, `ExportPurpose.SYNTHETIC_CLINICAL_REVIEW`, a configured `Namespaces` value, and an explicit `Representation`. Pass the principal from the established authentication boundary. A caller-supplied permission set cannot grant access. Latest selection chooses the latest issued row and validates it; unusable latest data never cause a fallback to an older version.

The service rechecks active synthetic access and actual database grants in the operating laboratory. Internal report readers can request an exact or latest version. External clinician access requires an exact issued-version grant. The Development Superadmin override is excluded. No patient history or clinical drafts are included in the exported graph. See [clinical access](clinical-access.md) for role policy. A future endpoint must authenticate and authorize the request and its purpose, manage namespaces and external identity, and retain version-scoped access.

`ExportResult` distinguishes validated base R4 bytes, unresolved MII profile requirements, invalid graph or snapshot, unsupported clinical data, unsafe exchange, access denial and database or audit failure. MII requests are explicitly rejected while full mandatory evidence is missing. No profile assertions are emitted.

## Historical source and resources

The selected sealed, authorized, issued version supplies demographics, identifiers, report sections, referral displays, letterhead and historical specimen findings. Nested Python projections and tuples isolate the context from mutable ORM JSON and draft models. The case and patient association are checked against canonical ownership. A revision must identify its immediately preceding issued version in the same case.

The mapper builds a document Bundle, Composition, DiagnosticReport, Patient, Specimen, Observation, Practitioner and Provenance. Organization and PractitionerRole resources are included where historical identity and documented relationships are recorded. Recorded free-text referral information is preserved in the Composition narrative. New codec-1 authorizations capture the operating laboratory UUID and established initial referral identity. Unchanged amendments and addenda retain established referral provenance. Historical versions remain immutable. A corrected referral lacking an approved historical identity is represented as recorded text. Display-only laboratory references cover older snapshots. No directory record is substituted for missing history.

The case contract does not establish a genuine examination request status and intent. Consequently, ServiceRequest and its links are omitted. Undocumented affiliations and structured examination requests remain outside the exported graph. No accession is repurposed as an order identifier. The mapper preserves date-only collection precision, existing specimen order, source and preservation text. It omits unrecorded category, missing findings and unsupported clinical codes.

Gross and microscopic Observations use verified structural concepts. Additional specimen observations use text-only concepts and the exact source narrative. No structured diagnosis, grade or absent result is inferred. DiagnosticReport preserves the report-level conclusion. Composition sections preserve clinical information, comments, referral text, specimen findings and supplementary findings. Clinical text is escaped inside XHTML `pre` elements. The FHIR serializer accepts explicit booleans and exact Decimal numbers, rejects floats and non-finite quantities, and limits nesting to 32 levels and output to 8 MiB. The graph is limited to 2,048 entries.

## Identity, lineage and safety

Existing deterministic UUID contracts identify the report, composition, observations, document and historical Bundle entries. Local references resolve to the representations in this Bundle. Previous documents are identified by their stable document identifiers. No FHIR REST version or last-updated metadata is allocated. Bundle.timestamp uses the immutable issuance time, Composition.date uses the selected revision authorization time, and the audit timestamp comes from the current protected database operation.

Original, amended and appended DiagnosticReports use the existing lifecycle mapping. Composition records replacement or append relationships using recorded predecessors. Supplementary findings retain their individual attribution, including those carried into amendments. Provenance separates clinical authorization and issuance from payload generation. It makes no cryptographic signature claim.

The report lock spans selection, safety evaluation and audit commit. Export reads the existing revision-follow-up projection and then rechecks access and safety before audit commit. Ordinary revisions and supersession can leave an older report exchangeable. Applicable unresolved urgent warnings, active potential warnings, outstanding notification obligations, and selected versions subject to an issued correction are blocked while external safety representation remains unavailable. A resolved concern without any remaining exchange obligation does not itself block export. Safety evaluation fails closed on malformed state or a history above 4,096 relevant events. The service never marks a superseded report cancelled.

## Verification and limits

The internal validator checks the generated resource subset, including document identity and composition placement, required fields and lifecycle values, local references and their target types, selected patient, and ordered specimen and observation associations. Verified terminology support uses the pinned [clinical terminology catalogue](clinical-terminology.md). The MII package defines requirements beyond these checks, including report category evidence, request metadata and profile-specific specimen and observation constraints. Licensed terminology evidence and independent conformance verification remain open. No HL7 certification or MII conformance claim is made. [FHIR R4 document rules](https://hl7.org/fhir/R4/documents.html)

Run the synthetic two-specimen original, amendment and addendum fixture from the repository root:

```powershell
& .\.local-python\tools\python.exe -m unittest discover -s tests -p test_fhir_export.py -v
```

The fixture constructs in-memory documents and writes no payload files. The disposable PostgreSQL live clinical access regression exercises the service under the restricted application login. Audit events identify generation outcome, actor, representation and authorized resource scope. They contain neither document bytes nor clinical narrative.
