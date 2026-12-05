# PathoDesk approved database design policies

These approved decisions govern Phase 7, Steps 5–7. See the [schema foundation](database-schema.md) for what Step 8 implements, the [conceptual ERD](database-erd.md) for ownership, and the [requirements](requirements.md) for application scope.

The finalization matrix governs future formal authorization and issuance. Clinical completion creates a version under LIFE-01. It remains separate from authorization and release.

## Step 5 — Identifiers

- Permanent internal UUID identities.
- Existing hospital MRNs preserved.
- Patient identifiers stored as namespace and value pairs.
- Annual accession numbering with four-digit year, six-digit sequence and Damm check digit.
- Alphabetical hierarchical specimen identifiers.
- Human-facing report reference based on the accession number.
- Sequential official report versions starting at 1.
- No new official version for ordinary draft edits.
- Stable and non-reusable issued identifiers.
- Automatic server-side identifier allocation.
- Partial identifier searches supported in future services.
- Full generated identifiers validated using the checksum.
- No silent identifier correction.
- No personal or diagnostic information encoded into generated identifiers.
- Future standalone patient numbering may use a sequential identifier with a check digit.
- Externally assigned identifiers are preserved and are not required to comply with PathoDesk's internal numbering format.
- The accession checksum protects the numeric accession portion, not the alphabetical specimen suffix.

## Step 6 — Constraints and validation

All ten design policies below are approved.

### Policy 1 — Progressive validation

Validation requirements increase as records progress through their lifecycle.

- Incomplete drafts remain saveable.
- Registered patients and cases must satisfy administrative requirements.
- Clinical information is validated as appropriate during editing.
- Finalization requires all applicable mandatory information.
- Structural database constraints remain enforced at all stages.
- Do not create blank canonical patient records to accommodate incomplete drafts.

### Policy 2 — Mandatory fields

Apply this validation matrix at the corresponding workflow transitions.

| Field | Case registration | Report finalization |
|---|---|---|
| Given name | Required, subject to explicit exceptions | Required, subject to explicit exceptions |
| Family name | Required, subject to explicit exceptions | Required, subject to explicit exceptions |
| Date of birth | Required, subject to explicit exceptions | Required, subject to explicit exceptions |
| Administrative sex | Optional | Optional |
| Patient identifier | Required | Required |
| Accession number | Automatically assigned or valid existing identifier | Required |
| Date collected | Optional | Optional |
| Date received | Required | Required |
| Requesting physician | Optional | Optional |
| Requesting service | Optional | Optional |
| Clinical information | Optional | Optional |
| Specimen identifier | Automatic or valid external identifier at specimen registration | Required |
| Specimen name | Required at specimen registration | Required |
| Fixative / preservation | Optional | Optional |
| Gross description | Optional | Conditional |
| Microscopic description | Optional | Conditional |
| Diagnosis | Optional | Required for each reportable specimen |
| Immunohistochemistry | Optional | Conditional |
| Special stains | Optional | Conditional |
| Molecular studies | Optional | Conditional |
| Comments | Optional | Optional |
| Reporting pathologist | Optional | Required |
| Authorization | Not applicable | Required |

Conditional means required when applicable to the examination or procedure.

The existing report-wide diagnosis architecture must be preserved. The finalization workflow must ensure that the diagnosis adequately addresses each reportable specimen without unnecessarily introducing separate mandatory diagnosis columns.

Accommodate legitimate clinical exceptions, including unidentified patients and unavailable demographic information, through future explicit exception workflows.

Do not invent placeholder patient identities or dates to satisfy database constraints.

The [integrity foundation](database-integrity.md) documents nullable demographic values with mandatory explicit exception reasons. Ordinary registration still requires complete demographics.

### Policy 3 — Missing information

Preserve the semantic distinctions between:

- Unrecorded information.
- Unknown information.
- Not applicable.
- Not performed.
- Pending results.
- Negative clinical findings.

An empty field must never imply a normal or negative result.

Do not force unnecessary controls into every optional clinical section.

### Policy 4 — Errors, warnings and information

Distinguish three validation severity levels:

- Error: blocks an invalid or unsafe operation.
- Warning: requires appropriate review but may permit continuation.
- Information: provides non-interruptive feedback.

Examples:

| Situation | Behaviour |
|---|---|
| Invalid complete PathoDesk accession checksum | Error |
| Duplicate identifier within the same namespace | Error for duplicate creation |
| Broken structural relationship | Error |
| Missing mandatory finalization field | Error at finalization |
| Potential demographic duplicate | Warning |
| Incompatible specimen and template association | Warning requiring review |
| Reliably detectable contradictory findings | Warning |
| Unusually high patient age | Warning |
| Missing optional clinical information | Information |
| Unusual but legitimate diagnosis | Allow |
| Free-text diagnosis not recognized by the application | Allow |

Avoid alert fatigue and unnecessary workflow interruptions.

### Policy 5 — Chronological validation

- Future date of birth: error.
- Future actual collection date: error.
- Future actual receipt date: error.
- Collection before birth: error where applicable.
- Receipt before collection: error requiring correction.
- Finalization before receipt: error.
- Amendment before original finalization: error.
- Unusually long reporting time: no restriction.
- Unusually high patient age: warning.

Support explicit clinical exceptions where appropriate, including prenatal specimens and imported historical records.

Distinguish static database constraints from contextual validation performed by application services.

### Policy 6 — Duplicate patients

- Enforce identifier namespace and value uniqueness.
- Existing matching identifiers should lead to retrieval and identity verification rather than duplicate patient creation.
- Identical name and date of birth: warn.
- Similar name and identical date of birth: warn.
- Identical name alone: allow.
- Identical identifiers in different namespaces: allow.
- Never automatically merge patients.
- Future patient merging must be authorized and audited.

### Policy 7 — Deletion

| Record | Policy |
|---|---|
| Abandoned unregistered draft | Hard deletion permitted |
| Unregistered specimen draft | Hard deletion permitted |
| Registered specimen | Controlled cancellation or entered-in-error workflow |
| Registered case | Controlled cancellation |
| Finalized report | Retain with controlled correction or invalidation |
| Previous report version | Retain |
| User account | Deactivate |
| Published template | Retire |
| Audit event | No ordinary user deletion |

Production retention, lawful erasure and exceptional administrative workflows remain separate future requirements.

### Policy 8 — Mutability

Immutable:

- Internal UUIDs.
- Issued accession numbers.
- Issued specimen identifiers.
- Creation timestamps.
- Finalized report versions.

Editable during drafting:

- Clinical information.
- Diagnosis.
- Microscopic findings.
- Other clinical narrative fields.
- Specimen display order.

Controlled and traceable correction:

- Patient demographics.
- Registered specimen names.
- Registered collection dates.
- Registered receipt dates.

Corrections to canonical patient records must not silently rewrite previously issued reports.

### Policy 9 — Report integrity

- Finalized reports must not be overwritten.
- Preserve immutable historical snapshots.
- Amendments use editable working drafts.
- Each newly issued revision requires new authorization.
- Record amendment reasons.
- Preserve historical patient, case, specimen and template information.
- Protect report versions and their associated findings as one coherent historical record.

Database-level immutability protections should be designed with migrations and database roles in Step 9. Complete authorization and amendment workflows belong to report lifecycle development.

### Policy 10 — Clinical freedom

PathoDesk assists clinical judgment rather than replacing it.

- Preserve legitimate free-text findings and diagnoses.
- Do not require template use.
- Do not reject clinically unusual content solely because it is unusual.
- Warn about reliably detectable incompatibilities.
- Block genuinely invalid structural relationships and missing mandatory finalization requirements.

## Step 7 — Technology and architectural principles

Approved stack:

- PostgreSQL.
- SQLAlchemy 2.x.
- psycopg.
- Alembic for migration management.
- Relational storage for canonical clinical entities and completed report content.
- Schema-versioned JSONB for flexible drafts, template definitions and historical snapshots.

Preserve the following architectural priorities:

- Simplicity.
- Modularity.
- Extensibility.
- Configurability.
- Security by design.
- Data integrity.
- Separation of concerns.
- Future FHIR interoperability.

The architecture must accommodate future authentication, role-based permissions, record-level authorization, clinical audit trails, report authorization, secure editing leases, encryption, backup and recovery.

These features belong to the later security, lifecycle and interoperability phases.

## Approved Step 8 physical extensions

- Use `report_versions.case_id` and `specimen_findings.case_id` as controlled redundancy to enforce same-case ownership through composite keys.
- Track the annual accession sequence in `accession_counters` and the specimen sequence in `cases.last_specimen_sequence`.
- Allocate generated numbers and insert their records in the same transaction. Publish a number only after commit. A rolled-back, unpublished number may be reused. Cancelled or entered-in-error registered records retain issued identifiers. Working drafts consume no official numbers.
- Preserve exact existing external identifiers. When a candidate matches an already assigned identifier, skip that candidate atomically without changing the existing record. For a case with an external accession, use that accession as the exact prefix to generated specimen suffixes. Its format remains external.
