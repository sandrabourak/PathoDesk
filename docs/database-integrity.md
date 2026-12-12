# Step 8 clinical validation and database integrity

The [approved database policies](database-policies.md) govern the foundation. The existing editor and session repository continue to use their existing contracts. The functions below are available to later backend services.

## Progressive clinical validation

The [referral directory](laboratory-administration.md) retains institution and physician identities using restrictive foreign keys, retention triggers and column-limited runtime updates. Case transactions capture the referral names and roll back newly created entries when the clinical operation fails.

[workflow_validation.py](../pathodesk/workflow_validation.py) returns structured issues with severity, code, field path and message. Errors block the requested transition. Warnings require contextual review and may permit continuation. Information is non-interruptive. Each validator preserves the source text and makes no clinical inference from free text.

| Transition | Foundation |
| --- | --- |
| Working draft | Validate the existing lossless wire contract, including identifiers, relationships and template contribution integrity. Missing clinical content is saveable. |
| Patient registration | Require names, birth date and a real namespace/value identifier. A missing required demographic needs an explicit per-field reason. Identifier duplication blocks creation. Potential demographic duplicates and unusual age are warnings when reliably identified by the caller. |
| Case and specimen registration | Require receipt, a valid existing or allocated accession, and an explicit specimen name and existing or allocated identifier at specimen registration. Generated accessions use checksum validation. External identifiers retain their exact values. Optional collection dates are checked against birth, receipt and the current laboratory date. An explicit prenatal reason permits collection before birth where appropriate. |
| Clinical completion | Apply administrative checks, require a reporting pathologist and at least one specimen findings record. LIFE-04 permits the approved historical display name from a complete legacy type/site pair. Completion establishes a clinical snapshot and grants no authorization. |
| Authorization and formal finalization | Require a sealed version, chronology, explicit examination context for conditional findings, resolved clinical reviews, and clinician confirmation that the report-wide diagnosis covers every reportable specimen. Formal issuance additionally requires verified authorization. The future service supplies these facts from trusted records and must validate the sealed content being issued. |
| Amendment | Require the applicable report status, a matching issued base version, aware timestamps and appropriate chronology, a reason and a responsible actor. The future service verifies permissions, records metadata and creates the distinct editable draft. |

`ClinicalInformation` distinguishes unrecorded, unknown, not applicable, not performed, pending and recorded information. An explicit non-recorded state other than unrecorded requires a reason. Recorded information requires actual text, including explicitly negative findings. Blank content supplies no conclusion. The state model is usable in future versioned JSON and service inputs. It does not alter today's strict draft wire format. Conditional requirements are supplied for a specific specimen and examination. An explicit status inconsistent with recorded findings can generate a warning, with no attempt to interpret narrative diagnoses.

The patient schema makes `first_name`, `last_name` and `birth_date` nullable only with matching nonblank reasons in `patients.demographic_exceptions`. A reason cannot coexist with a recorded value for the same field. Ordinary registration still requires all three values. A future unidentified-patient workflow must establish a genuine assigned identity and identifier, record the exceptions and attribute subsequent corrections. The current prototype registration forms stay unchanged. No fabricated names, dates or identifiers are needed. Detailed authorization of imported-data exceptions belongs to registration services.

## Lifecycle and history

The report's constrained string is a workflow label. The [status definitions](../pathodesk/report_lifecycle.py) keep display labels separate from these seven stored codes.

| Code | Display label | Meaning |
| --- | --- | --- |
| `draft` | Draft | Created and being prepared |
| `in_progress` | In progress | Clinical work is underway |
| `completed` | Completed | Clinical content is complete |
| `finalized` | Finalized | The original report has been authorized and issued |
| `amendment_in_progress` | Amendment in progress | A revision of a previously issued report is underway |
| `amended` | Amended | A revised report has been authorized and issued |
| `cancelled` | Cancelled | The report was invalidated through a controlled process |

Original workflow proceeds from Draft through In progress and Completed to Finalized. Revisions proceed from Finalized or Amended through Amendment in progress to Amended. A completed amendment can remain in Amendment in progress while it awaits authorization or issuance. A working draft uses its base-version reference. Ordinary saves preserve draft revisions. Clinical completion creates a new sequential sealed version with reason and actor for amendments. Each revision has its own authorization and issuance. Issuing the revision supersedes the older issued version for current display while preserving its historical authorization.

One can query the active draft, latest committed clinical version, and latest issued version independently. `current_issued_version()` selects from actual issued records by issuance timestamp, using version number only to break ties. Future services prevent issuance of an obsolete version and apply cancellation or other controlled invalidation before releasing a report. Abandoning an amendment removes the working draft and restores Finalized or Amended according to the last issued version. Previously issued content and any sealed clinical history remain. Cancellation retains the accession, report, versions and findings. The future lifecycle service records actor, reason and timestamp through the protected audit record in the cancellation transaction.

## PostgreSQL protections

[db_integrity.py](../pathodesk/db_integrity.py) describes the runtime-compatible protection definitions. The [initial Alembic revision](database-migrations.md) contains a versioned copy and installs it into the trusted application schema. Isolated PostgreSQL tests exercise the migrated schema. Normal backend startup has no installation hook.

- Row triggers protect primary identities and creation timestamps, registered ownership links, accession and specimen identifiers, identifier namespace/value pairs and template keys. Counter guards reject decreases. Delete and truncate triggers retain registered clinical rows, issued identifier history, counters, immutable versions and audit records. Unregistered content stays in working draft JSON. Deleting a working copy is possible and leaves its registered parent and history intact.
- To complete a version, insert the unsealed version, insert all findings and set `sealed_at` once in the same transaction. The database requires at least one findings row before the seal and rejects an unsealed version at commit. A findings insert locks its parent and rejects appends after sealing. Completed contents and findings stay immutable. Subsequent corrections create a different version.
- `report_version_authorizations` is separate from the sealed clinical rows. It records one authorization per sealed version with actor and time. Issuance records its own actor and time, either with authorization or as a one-time update. Authorization history and issuance remain immutable once issued. The database checks structure and chronology. Authenticating the signer and determining clinical and organizational authority are later responsibilities.
- Archived template definitions are immutable from insertion. Corrections create new definition versions. Audit events permit append-only writes. Demographic corrections, specimen display ordering, ordinary draft edits and template retirement on the parent record remain possible.

The [database provisioning procedure](database-migrations.md) assigns separate migration, maintenance and least-privilege application roles. Triggers constrain ordinary row operations. Schema owners and superusers can alter or bypass these protections. Authorized maintenance, historical invalidation, report authorization and audit workflows require separate design and implementation.
