# PathoDesk — Logical Database Data Dictionary

**Phase 7, Step 3 — Design tables and columns**

Phase 10.2 extends the physical profile and referral records. The [laboratory administration guide](laboratory-administration.md) describes the canonical ownership, nullable case physician association and captured referral names.
Status: Logical baseline and extensions for the [22-table Step 8 PostgreSQL schema](database-schema.md). See the [key design](database-keys.md), [approved design policies](database-policies.md) and [integrity foundation](database-integrity.md). The physical mapping adds `case_id` to `report_versions` and `specimen_findings` to enforce same-case ownership.
Basis: [approved conceptual ERD](database-erd.md), [requirements](requirements.md), [prototype inventory](../DATABASE_DESIGN_CONTEXT.md), and the clinical, patient, draft and template models on `codex-dev`.

This document specifies 20 physical table candidates and one embedded logical entity. It does not implement a database or select a database technology. Use synthetic data exclusively until clinical security and privacy safeguards are verified.

## Conventions

- UUID: permanent internal identity; STRING: textual labels and identifiers; TEXT: narrative; INTEGER: whole number; BOOLEAN: true/false; DATE: calendar date; TIMESTAMP: timezone-aware date/time; ENUM: controlled values; JSON: structured data.
- Required means a value must exist. It can be entered or supplied by the system under the documented rules. PK and FK identify logical primary and foreign keys.
- Conditional attribution references may be nullable during the synthetic prototype before user management exists; require attributable users when the relevant clinical workflow is implemented.
- Server-generated identifiers and timestamps are not manually editable. Tables use plural snake_case and columns use snake_case. Exact defaults, lengths, indexes and constraints belong to subsequent steps.
- **Yes** means non-null and **No** means nullable. **Conditional** means a value is required when the stated attribution or workflow applies. Reference fields reuse the target identity. The server allocates new row UUIDs, lease and change-group identifiers, records timezone-aware operation timestamps at the corresponding transitions, and manages revisions. Preserve already allocated patient, case, specimen, report and contribution identities across edits and round-trips. Business identifier and version numbering policies remain open.

## Approved architectural decisions

- ERD-01: One permanent report identity per case, including amendments.
- ERD-02: Zero or one active working draft per report; at most one authorized editing session.
- ERD-03: Completed versions preserve clinical content and relevant patient, identifier, case and specimen metadata at completion.
- ERD-04: Canonical patients, cases and specimens own their own metadata. Reports own permanent report identity and lifecycle; drafts own working clinical content; completed versions own completed report-wide content; specimen findings own completed specimen-specific content.
- ERD-05: Removing a specimen preserves historical findings, versions, report-owned template responses and original context, and audit history. Permanent deletion and retention policies are separate.

# A. Core clinical records

## 1. patients

Authoritative independent patient record.

| Column | Logical type | Required / key |
|---|---|---|
| id | UUID | Yes, PK |
| first_name | STRING | Yes at ordinary registration, nullable with a recorded exception |
| middle_names | STRING | No |
| last_name | STRING | Yes at ordinary registration, nullable with a recorded exception |
| birth_date | DATE | Yes at ordinary registration, nullable with a recorded exception |
| demographic_exceptions | JSON | Yes, default empty object, reason keyed by each absent required demographic |
| administrative_gender | ENUM | No |
| street_address | STRING | No |
| address_line_2 | STRING | No |
| postal_code | STRING | No |
| city | STRING | No |
| region | STRING | No |
| country | STRING | No |
| telephone | STRING | No |
| email | STRING | No |
| comments | TEXT | No |
| created_at | TIMESTAMP | Yes |
| created_by | UUID | Conditional, FK users |
| modified_at | TIMESTAMP | Yes |
| modified_by | UUID | Conditional, FK users |
| revision | INTEGER | Yes |

Administrative gender: female, male, other, unknown; null represents unspecified. Preserve compound names, case, punctuation, internal spacing and Unicode. Registration requires a valid nonfuture birth date. Patient comments and contact data do not automatically appear in pathology reports. The laboratory identifier is stored in patient_identifiers. Demographic updates are independent of report editing; revision protects against stale demographic changes.

## 2. patient_identifiers

Repeatable identifiers from multiple issuing namespaces.

| Column | Logical type | Required / key |
|---|---|---|
| id | UUID | Yes, PK |
| patient_id | UUID | Yes, FK patients |
| system | STRING | Yes |
| value | STRING | Yes |
| created_at | TIMESTAMP | Yes |
| created_by | UUID | Conditional, FK users |

The system is an absolute namespace URI. Values are strings, preserving leading zeros. Each registered patient has a laboratory identifier; external identifiers remain optional. This supports future FHIR mapping. Namespace uniqueness policies and numbering are deferred to Steps 5–6.

## 3. organizations

Referring hospitals, clinics and other institutions.

| Column | Logical type | Required / key |
|---|---|---|
| id | UUID | Yes, PK |
| name | STRING | Yes |
| street_address | STRING | No |
| address_line_2 | STRING | No |
| postal_code | STRING | No |
| city | STRING | No |
| region | STRING | No |
| country | STRING | No |
| telephone | STRING | No |
| email | STRING | No |
| is_active | BOOLEAN | Yes |
| created_at | TIMESTAMP | Yes |
| modified_at | TIMESTAMP | Yes |

Deactivation preserves historical case associations. Requesting physician and service remain editable text on cases; no separate registries yet.

## 4. cases

One accessioned pathology investigation.

| Column | Logical type | Required / key |
|---|---|---|
| id | UUID | Yes, PK |
| patient_id | UUID | Yes, FK patients |
| organization_id | UUID | No, FK organizations |
| accession_number | STRING | Yes |
| last_specimen_sequence | INTEGER | Yes, default 0, nonnegative |
| requesting_physician | STRING | No |
| requesting_service | STRING | No |
| date_received | DATE | No |
| created_at | TIMESTAMP | Yes |
| created_by | UUID | Conditional, FK users |
| modified_at | TIMESTAMP | Yes |
| modified_by | UUID | Conditional, FK users |

Independent physician referrals need no organization. Accession identifies the case, not the patient or specimen. Create case and permanent report together.

`last_specimen_sequence` is the current high-water mark for server-issued alphabetical suffixes. It is independent of specimen display order and retained after specimen cancellation or removal.

## 5. specimens

Canonical specimen identity and metadata.

| Column | Logical type | Required / key |
|---|---|---|
| id | UUID | Yes, PK |
| case_id | UUID | Yes, FK cases |
| identifier | STRING | Yes |
| position | INTEGER | Yes |
| specimen_name | STRING | No |
| template_specimen_name | STRING | No |
| specimen_type | STRING | No |
| anatomical_source | STRING | No |
| collection_date | DATE | No |
| fixative_preservation | STRING | No |
| removed_at | TIMESTAMP | No |
| removed_by | UUID | No, FK users |
| created_at | TIMESTAMP | Yes |
| created_by | UUID | Conditional, FK users |
| modified_at | TIMESTAMP | Yes |
| modified_by | UUID | Conditional, FK users |

Position preserves order separately from identifier; removing B does not rename C. Removal timestamp excludes a specimen from current investigation without destroying historical references; it is not permanent deletion. Legacy type/site and confirmed template specimen name remain for compatibility, not separate new UI fields. Incomplete specimen editing is supported by draft JSON.

## 6. reports

Permanent report identity and lifecycle, not clinical text.

| Column | Logical type | Required / key |
|---|---|---|
| id | UUID | Yes, PK |
| case_id | UUID | Yes, FK cases |
| assigned_pathologist_id | UUID | No, FK users |
| status | ENUM | Yes |
| created_at | TIMESTAMP | Yes |
| created_by | UUID | Conditional, FK users |
| modified_at | TIMESTAMP | Yes |
| modified_by | UUID | Conditional, FK users |

Exactly one report per case. Status is constrained to the seven workflow codes in the [integrity foundation](database-integrity.md). Transition services are deferred.

# B. Clinical content and historical snapshots

## 7. report_drafts

Zero or one active working draft per report.

| Column | Logical type | Required / key |
|---|---|---|
| report_id | UUID | Yes, PK/FK reports |
| base_version_id | UUID | No, FK report_versions |
| payload | JSON | Yes |
| format_version | INTEGER | Yes |
| revision | INTEGER | Yes |
| created_at | TIMESTAMP | Yes |
| created_by | UUID | Conditional, FK users |
| modified_at | TIMESTAMP | Yes |
| modified_by | UUID | Conditional, FK users |

Payload preserves the existing lossless ReportDraft contract in `pathodesk/drafts.py` and `frontend/src/draftSerialization.ts`, including report identity, patient projection, case/specimen metadata and order, report-wide diagnosis/clinical_information/comments, all five specimen-specific sections, confirmed template contributions, optional expansion state, specimen findings review flags, diagnosis review flag, report date, reporting pathologist/title and existing draft metadata (including unverified imported signature metadata and synthetic example flag).

Patient data in payload is a projection; report saves cannot overwrite canonical demographics. Case/specimen metadata is reconciled with canonical records in transactional saves; JSON is not a competing permanent registry. Incomplete raw clinical content remains lossless. Unconfirmed template inputs, selection, undo, validation cache and print UI state remain transient. Format version identifies JSON structure; revision identifies saved working state; neither is a clinical version number.

## 8. report_versions

Immutable completed clinical content and historical snapshots.

The physical table also carries required UUID `case_id` as part of the foreign key to `reports(case_id, id)`.

| Column | Logical type | Required / key |
|---|---|---|
| id | UUID | Yes, PK |
| report_id | UUID | Yes, FK reports |
| version_number | INTEGER | Yes |
| previous_version_id | UUID | No, FK report_versions |
| restored_from_version_id | UUID | No, FK report_versions |
| diagnosis | TEXT | No |
| clinical_information | TEXT | No |
| comments | TEXT | No |
| report_date | DATE | No |
| reporting_pathologist_id | UUID | Conditional, FK users |
| reporting_pathologist_name | STRING | Yes |
| pathologist_title | STRING | No |
| patient_snapshot | JSON | Yes |
| case_snapshot | JSON | Yes |
| letterhead_snapshot | JSON | Yes |
| template_contributions_snapshot | JSON | Yes |
| review_state_snapshot | JSON | Yes |
| amendment_reason | TEXT | No |
| completed_at | TIMESTAMP | Yes |
| completed_by | UUID | Yes, FK users |
| sealed_at | TIMESTAMP | Required at commit, null during construction |

Snapshot contents:

| Snapshot | Contents |
|---|---|
| patient_snapshot | Name, birth date, administrative gender and applicable identifiers |
| case_snapshot | Accession, requesting physician/service, referring organization, receipt date |
| letterhead_snapshot | Institutional header details used for the report |
| template_contributions_snapshot | Confirmed forms, versions, original contexts and inserted text |
| review_state_snapshot | Outstanding clinical review indications at completion |

Do not unnecessarily copy patient contact data or private patient comments into clinical snapshots. Clinical content and snapshots are immutable at completion. Predecessor and restored-from versions must belong to the same report. Restoring earlier content preserves intervening history. Ordinary saves do not create completed versions. Completion does not imply signing or release. Genuine authorization records and signature implementation remain deferred; imported signature strings are not authorization. Future authorization must evaluate unresolved specimen and Diagnosis review indications.

## 9. specimen_findings

Completed specimen-specific clinical findings and historical specimen metadata.

The physical table also carries required UUID `case_id` as part of both the version and specimen foreign keys.

| Column | Logical type | Required / key |
|---|---|---|
| id | UUID | Yes, PK |
| report_version_id | UUID | Yes, FK report_versions |
| specimen_id | UUID | Yes, FK specimens |
| specimen_identifier | STRING | Yes |
| specimen_name | STRING | Yes |
| position | INTEGER | Yes |
| collection_date | DATE | No |
| fixative_preservation | STRING | No |
| specimen_type | STRING | No |
| anatomical_source | STRING | No |
| template_specimen_name | STRING | No |
| gross_description | TEXT | No |
| microscopic_description | TEXT | No |
| immunohistochemistry | TEXT | No |
| special_stains | TEXT | No |
| molecular_studies | TEXT | No |

Metadata duplication is intentional: specimens contains current metadata; specimen_findings captures the metadata at completion. Each findings row belongs to one completed version and one specimen of that report's case. Completed versions contain one or more specimen findings records. Preserve ordering, association and prior versions. Diagnosis remains report-wide, not a specimen_findings column. Blank narrative becomes null in the validated clinical representation; nonblank text preserves meaningful whitespace, line breaks and Unicode.

# C. Template system

## 10. templates

Stable template identity.

| Column | Logical type | Required / key |
|---|---|---|
| id | UUID | Yes, PK |
| template_key | STRING | Yes |
| is_active | BOOLEAN | Yes |
| created_at | TIMESTAMP | Yes |
| created_by | UUID | Conditional, FK users |
| retired_at | TIMESTAMP | No |
| retired_by | UUID | No, FK users |

Template key corresponds to the existing engine string ID (e.g. g085_general_mucosal_biopsy_gross); UUID is internal identity. Retirement must preserve historical definitions and contributions.

## 11. template_versions

Exact immutable template definition.

| Column | Logical type | Required / key |
|---|---|---|
| id | UUID | Yes, PK |
| template_id | UUID | Yes, FK templates |
| version | STRING | Yes |
| label | STRING | Yes |
| section | ENUM | Yes |
| definition | JSON | Yes |
| content_hash | STRING | Yes |
| source | TEXT | Yes |
| clinical_review_status | STRING | Yes |
| licensing | TEXT | Yes |
| created_at | TIMESTAMP | Yes |
| created_by | UUID | Conditional, FK users |

Definition stores complete applicability, elements, options, groups, conditions, units, validation rules, narrative patterns and other definition metadata. Store exact historical definitions, including resolved shared components where applicable. Hash detects changed content under a reused version label. Duplicated searchable metadata must agree with the stored definition. No separate tables for every template question or choice. Publication, clinical review and retirement workflows are deferred. Respect source licensing and restrictions on redistribution.

## Embedded logical entity: template_contribution

Not an independent physical table. Embedded in report_drafts.payload and preserved in report_versions.template_contributions_snapshot and historical draft representations.

| JSON field | Type |
|---|---|
| id | UUID |
| report_id | UUID |
| template_id | STRING |
| template_version | STRING |
| section | ENUM |
| owner | JSON object |
| context | JSON object |
| optional | JSON array |
| inputs | JSON object |
| mode | ENUM |
| generated_text | TEXT |
| inserted_text | TEXT |
| location | JSON object |

Preserve existing wire contract. Durable representation additionally resolves the exact template_versions.id when archived. Owner is report or specimen scope, with specimen_id required for specimen ownership. Context retains original specimen_id, specimen_identifier, catalog_name, specimen_type and anatomical_source independently of ownership. Location retains intact/changed/deleted state and exact UTF-16 offsets when intact. Mode preserves narrative/synoptic output; inputs preserve variable form values and optional element selections. Same contribution identity may appear in multiple historical representations with separate preserved states. Removing a specimen must not delete report-owned contributions or their original context. Missing or incompatible definitions block regeneration, not inspection or manual text editing. Clinical narrative is authoritative, not the template response.

# D. History, concurrency and audit

## 12. draft_changes

Attributable draft modification history.

| Column | Logical type | Required / key |
|---|---|---|
| id | UUID | Yes, PK |
| report_id | UUID | Yes, FK reports |
| actor_id | UUID | Conditional, FK users |
| revision_before | INTEGER | No |
| revision_after | INTEGER | Yes |
| format_version | INTEGER | Yes |
| resource_type | STRING | Yes |
| resource_id | UUID | Yes |
| field_path | STRING | No |
| operation | ENUM | Yes |
| previous_value | JSON | No |
| new_value | JSON | No |
| change_group_id | UUID | Yes |
| occurred_at | TIMESTAMP | Yes |

Group changes in a successful committed save or persistent operation. Preserve enough history to reconstruct earlier working states, including initial state, specimen changes and confirmed forms. No per-keystroke logging. Ordinary draft changes are not completed clinical versions.

## 13. editing_locks

Exclusive renewable editing lease.

| Column | Logical type | Required / key |
|---|---|---|
| report_id | UUID | Yes, PK/FK reports |
| user_id | UUID | Yes, FK users |
| lease_id | UUID | Yes |
| acquired_at | TIMESTAMP | Yes |
| renewed_at | TIMESTAMP | Yes |
| expires_at | TIMESTAMP | Yes |

Lease distinguishes separate editing sessions, even for the same user. Future backend checks lease and revision; expired or superseded leases cannot authorize writes. Handle disconnects, abandoned sessions, expiry and audited forced release. Keep transactions short. Previous lock events belong to audit history.

## 14. audit_events

Accountability for actions affecting protected resources.

| Column | Logical type | Required / key |
|---|---|---|
| id | UUID | Yes, PK |
| actor_type | ENUM | Yes |
| actor_id | UUID | Conditional, FK users |
| action | STRING | Yes |
| resource_type | STRING | Yes |
| resource_id | UUID | Conditional |
| patient_id | UUID | No, FK patients |
| report_id | UUID | No, FK reports |
| outcome | ENUM | Yes |
| details | JSON | No |
| correlation_id | UUID | No |
| occurred_at | TIMESTAMP | Yes |

Distinguish user-originated and system-generated events; final system attribution policy is deferred. Audit reads, exports, creation, modification, signing, amendments, deletion and security actions. Audit records accountability; draft_changes records content differences and reconstruction. Details must not become uncontrolled dumps of patient information, credentials or sensitive requests. Protect audit history against unauthorized changes.

## 15. deletion_requests

Controlled deletion request and decision workflow.

| Column | Logical type | Required / key |
|---|---|---|
| id | UUID | Yes, PK |
| resource_type | STRING | Yes |
| resource_id | UUID | Yes |
| requested_by | UUID | Yes, FK users |
| reason | TEXT | Yes |
| status | ENUM | Yes |
| requested_at | TIMESTAMP | Yes |
| processed_by | UUID | No, FK users |
| processed_at | TIMESTAMP | No |
| decision_reason | TEXT | No |

A request does not automatically delete data. Authorized processing, retention, restoration, anonymization and execution rules remain deferred.

# E. Users and permissions

## 16. users

Individual attributable identity.

| Column | Logical type | Required / key |
|---|---|---|
| id | UUID | Yes, PK |
| username | STRING | Yes |
| email | STRING | No |
| first_name | STRING | Yes |
| last_name | STRING | Yes |
| professional_title | STRING | No |
| organization_id | UUID | No, FK organizations |
| is_active | BOOLEAN | Yes |
| created_at | TIMESTAMP | Yes |
| modified_at | TIMESTAMP | Yes |
| deactivated_at | TIMESTAMP | No |

Deactivation preserves historical attribution. Credentials, MFA and session storage are deferred to authentication design.

## 17. roles

Extensible role definitions.

| Column | Logical type | Required / key |
|---|---|---|
| id | UUID | Yes, PK |
| name | STRING | Yes |
| description | TEXT | No |
| is_active | BOOLEAN | Yes |
| created_at | TIMESTAMP | Yes |
| modified_at | TIMESTAMP | Yes |

Examples: Administrator, Pathologist, External clinician, Development Superadmin (development only). Technical administration is separate from clinical authority. Exclude development Superadmin accounts and unrestricted developer access from clinical production; no hidden accounts or backdoors.

## 18. permissions

Individual permitted capabilities.

| Column | Logical type | Required / key |
|---|---|---|
| id | UUID | Yes, PK |
| code | STRING | Yes |
| description | TEXT | No |
| created_at | TIMESTAMP | Yes |

Illustrative codes: patient.read, patient.update, report.edit, report.complete, report.sign, report.export, template.publish. Final permission catalogue and resource scopes are deferred.

## 19. user_roles

Many-to-many user role assignments.

| Column | Logical type | Required / key |
|---|---|---|
| user_id | UUID | Yes, composite PK/FK users |
| role_id | UUID | Yes, composite PK/FK roles |
| assigned_at | TIMESTAMP | Yes |
| assigned_by | UUID | Conditional, FK users |

One user can hold multiple roles. Composite key candidate: (user_id, role_id).

## 20. role_permissions

Many-to-many role permission grants.

| Column | Logical type | Required / key |
|---|---|---|
| role_id | UUID | Yes, composite PK/FK roles |
| permission_id | UUID | Yes, composite PK/FK permissions |
| granted_at | TIMESTAMP | Yes |
| granted_by | UUID | Conditional, FK users |

Composite key candidate: (role_id, permission_id). Role assignment alone does not solve resource-level access authorization. Define additional scope relationships in the access-control phase.

## 21. accession_counters

The approved physical annual counter for generated case accessions.

| Column | Logical type | Required / key |
|---|---|---|
| registration_year | INTEGER | Yes, PK, 1–9999 rendered as a four-digit year |
| last_sequence | INTEGER | Yes, 0–999999 |

Advance the counter atomically in the case registration transaction. The first generated sequence for a year is 1. Counter rollback is permitted for unpublished accessions. Cancelled registered cases retain their issued numbers.

## 22. report_version_authorizations

Independent authorization and issuance evidence, with at most one row per sealed version.

| Column | Logical type | Required / key |
|---|---|---|
| report_version_id | UUID | Yes, PK/FK report_versions |
| authorized_at | TIMESTAMP | Yes, at or after the version seal |
| authorized_by | UUID | Yes, FK users |
| issued_at | TIMESTAMP | Optional until issued, at or after authorization |
| issued_by | UUID | Required together with issued_at, FK users |

Version history remains independent of report status, and issuance leaves sealed clinical content intact.

# F. Principal relationships

```mermaid
erDiagram
    patients ||--|{ patient_identifiers : has
    patients ||--o{ cases : has
    organizations |o--o{ cases : refers
    cases ||--o{ specimens : contains
    cases ||--|| reports : has
    reports ||--o| report_drafts : has
    reports ||--o{ report_versions : retains
    report_versions ||--o| report_version_authorizations : carries
    report_versions ||--|{ specimen_findings : contains
    specimens ||--o{ specimen_findings : referenced_by
    report_versions |o--o{ report_versions : precedes
    templates ||--|{ template_versions : has
    reports ||--o{ draft_changes : records
    reports ||--o| editing_locks : protected_by
    users ||--o{ editing_locks : holds
    users ||--o{ audit_events : performs
    users ||--o{ deletion_requests : requests
    users ||--o{ user_roles : receives
    roles ||--o{ user_roles : assigned
    roles ||--o{ role_permissions : grants
    permissions ||--o{ role_permissions : included
    organizations |o--o{ users : affiliated
```

The diagram shows principal relationships; attribution references and embedded historical associations are specified in the table descriptions.

# G. Proposed implementation priorities

| Phase | Table candidates |
|---|---|
| Initial persistence (9) | patients, patient_identifiers, organizations, cases, specimens, reports, report_drafts, draft_changes, accession_counters |
| Clinical lifecycle (4) | report_versions, specimen_findings, editing_locks, report_version_authorizations |
| Template persistence (2) | templates, template_versions |
| Administration and security (7) | users, roles, permissions, user_roles, role_permissions, audit_events, deletion_requests |

This grouping is not a strict migration order. User attribution requires an early minimal user table or temporarily nullable references. Durable template provenance requires exact archived definitions when confirmed forms are persisted. Resolve dependencies during migration planning.

# H. Design selections and deferred boundaries

The five ERD decisions are explicitly approved. The following are logical design selections proposed in Step 3, not previously individually approved requirements: embedded contributions; separate identifier rows including the laboratory identifier; JSON working draft; relational completed content; immutable JSON patient/case snapshots; historical specimen metadata columns; removal timestamp; immutable template definitions with hashes; committed-operation change groups; renewable leases; free-text physician/service; naming conventions; deferred authentication credential design. Additional proposed metadata includes organization contact fields, historical letterhead and review snapshots, lifecycle status placeholder and restoration provenance.

Step 8 establishes PostgreSQL and SQLAlchemy types, defaults, keys, constraints, indexes and persistent accession and specimen allocation. Registration integration, migrations, resource-specific permissions, authorization, signing, release, retention, deletion enforcement, FHIR interoperability and production security remain deferred.

## Compatibility review against the prototype

| Area | Current contract and proposed storage boundary |
|---|---|
| Patient registration and identifiers | [PatientDetails and RegisteredPatient](../pathodesk/patients.py) already expose the proposed demographic fields, server timestamps and independent revision. The current API keeps a separate laboratory identifier and a collection of external identifiers. Map both to namespace/value rows and reconstruct the existing projection on reads. The legacy clinical snapshot can carry combined given names or a missing birth date. Required registration columns apply to canonical registered records. Any future legacy import must explicitly handle missing or unsplit demographics without guessing. |
| Cases and specimens | [Clinical models](../pathodesk/models.py) and [report state](../frontend/src/report.ts) already retain specimen UUIDs and ordering. The draft's specimen array supplies editor order and may contain incomplete metadata. Keep draft-only raw input until it can be reconciled with valid canonical values. The proposed removal markers apply to canonical specimens once removal is durably committed, leaving previous findings and shared contributions untouched. Referring organization is a future association outside the current payload. |
| Working draft and ownership | [ReportDraft](../pathodesk/drafts.py) and [serialization](../frontend/src/draftSerialization.ts) preserve raw values and contribution state. Storage envelope fields such as format version and revision stay outside the strict wire object. Rebuild the patient projection from the authoritative patient record for an active draft, as the prototype does. Reconcile validated case and specimen metadata transactionally. Restore historical representations from their preserved data so later canonical changes cannot rewrite history. A base version, when present, belongs to the draft's report. |
| Completed report | The validated preview already requires a reporting pathologist name and retains report-wide Diagnosis, Clinical information and Comments and the five specimen sections. Completed versions, snapshots, completion attribution, lifecycle status and restoration provenance are proposed. Completion requires an attributable user. A linked reporting pathologist identity depends on the later user and attribution workflow. Capture review and letterhead state at completion. |
| Template definitions and contributions | The [template model](../pathodesk/templates.py) provides the string ID, version, section, source, clinical review status and licensing. The database UUID and hash are storage metadata. Archive the exact resolved definition used at generation and preserve historical contribution values and ranges. Store the archive association in the durable representation outside the strict contribution wire object. Restore the original wire fields when returning a draft. Keep a contribution's original UTF-16 range and integrity state with the text representation it describes. Hash calculation and historical draft reconstruction details remain deferred. |
| History and administration | The prototype has session timestamps and revisions. Change history, leases, user attribution, permissions, audit and deletion workflows are future features. User-originated audit events require a user actor. System attribution is deferred. Resource-bound events must identify their affected resource, and a processed deletion request requires a decision actor and timestamp under the future workflow. |

### Approved legacy specimen mapping at completion

`specimen_findings.specimen_name` is non-nullable. During future clinical version creation:

1. Preserve an explicit valid specimen name when supplied.
2. With no valid explicit name, require a valid legacy `specimen_type` and `anatomical_source` pair. Format the historical name as `<specimen_type> · <anatomical_source>`, following the [A4 specimen heading](../frontend/src/ReportPreview.tsx) and [legacy Diagnosis display](../pathodesk/diagnosis.py). Preserve the original type and source in their dedicated historical columns. Derive only the display label, without inferring clinical information or assigning a template association.
3. If both routes fail, reject clinical completion. A completed version must still contain at least one specimen findings record.

The mapping runs only when creating the clinical version. Incomplete working drafts remain saveable and preview keeps its own validation contract.
