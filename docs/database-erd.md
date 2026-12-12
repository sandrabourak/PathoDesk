# PathoDesk conceptual ERD

This approved design completes Phase 7, Step 2 of the [database roadmap](roadmap.md). It describes the information and relationships needed by an independent laboratory receiving specimens from multiple organizations and independent physicians.

The current prototype registers patients separately and keeps patient records and report drafts in a temporary backend session. It provides revision-checked draft editing, validation, editable template contributions and unsigned report output. Backend restart clears session records. The [prototype inventory](../DATABASE_DESIGN_CONTEXT.md) describes the implemented contracts. Durable storage, clinical completion, authorization and release are future work. The entities below describe logical ownership and may map to records, associations or embedded data during schema design.

## Clinical records and ownership

```mermaid
erDiagram
    PATIENT ||--|{ PATIENT_IDENTIFIER : has
    PATIENT ||--o{ CASE : has
    ORGANIZATION |o--o{ CASE : refers
    ORGANIZATION |o--o{ REFERRING_PHYSICIAN : affiliation
    REFERRING_PHYSICIAN |o--o{ CASE : requests
    CASE ||--o{ SPECIMEN : contains
    CASE ||--|| REPORT : has
    REPORT ||--o| REPORT_DRAFT : has
    REPORT ||--o{ REPORT_VERSION : retains
    REPORT_VERSION ||--|{ SPECIMEN_FINDINGS : contains
    SPECIMEN ||--o{ SPECIMEN_FINDINGS : is_documented_by
```

| Entity | Responsibility and cardinality |
| --- | --- |
| PATIENT | Owns demographics, contact details and patient comments. Has one or more identifiers and zero or more cases. |
| PATIENT_IDENTIFIER | Associates one patient with an identifier namespace and string value. Multiple issuing authorities are supported. |
| ORGANIZATION | Represents a referring institution. An organization can refer zero or more cases. Each case can reference zero or one organization, so an independent physician referral can be recorded without one. |
| CASE | Owns accession and investigation metadata, including requesting details. Belongs to exactly one patient and has exactly one permanent report identity. An incomplete case may contain zero or more specimens. |
| SPECIMEN | Belongs to exactly one case and owns specimen metadata. Preserve its identity, human-readable identifier and ordering through draft operations. It can be referenced by zero or more findings records across report versions. |
| REPORT | Owns the permanent report identity and lifecycle for exactly one case. Has zero or one active draft and zero or more completed versions. |
| REPORT_DRAFT | Owns working clinical content and draft-specific metadata, including editor and unresolved review state where applicable. Belongs to exactly one report. |
| REPORT_VERSION | Belongs to exactly one report. Owns the completed report-wide content and preserves the relevant clinical snapshot at completion. Contains one or more specimen findings records. |
| SPECIMEN_FINDINGS | Owns the completed findings for exactly one version and one specimen. The specimen must belong to that report's case. |

| Clinical content | Working scope | Completed owner |
| --- | --- | --- |
| Diagnosis, Clinical information and Comments | Shared within REPORT_DRAFT | REPORT_VERSION |
| Gross description, Microscopic description, Immunohistochemistry, Special stains and Molecular studies | Grouped by specimen within REPORT_DRAFT | SPECIMEN_FINDINGS |

Diagnosis can include manually labelled specimen findings and integrated conclusions in one editable report-wide field. Patient comments stay in the patient record. Template results remain editable clinical text and enter the draft only through explicit user action. Dedicated demographic operations update the canonical patient independently of report editing. A draft can carry patient data needed for its lossless representation without acquiring authority over the patient registry.

## Report lifecycle and history

```mermaid
erDiagram
    REPORT ||--o{ DRAFT_CHANGE : records
    USER ||--o{ DRAFT_CHANGE : makes
    REPORT ||--o| EDITING_LOCK : admits
    USER ||--o{ EDITING_LOCK : holds
    USER ||--o{ REPORT_VERSION : completes
    REPORT_VERSION |o--o{ REPORT_VERSION : precedes
```

| Entity | Responsibility and cardinality |
| --- | --- |
| DRAFT_CHANGE | Records a change for exactly one report by exactly one responsible user, with the exact server-generated timestamp, affected record and field, operation, and previous and new values where applicable. A report and a user can each have zero or more such records. |
| EDITING_LOCK | Represents an active editing session for exactly one report held by exactly one authorized user. A report permits at most one active lock. A user can hold locks across different reports subject to future authorization policy. |
| REPORT_VERSION | Records exactly one completing user and may reference one predecessor within the same report. A user may complete multiple versions. |

- Ordinary saves preserve the editable draft. Draft change history provides attribution and records changes between draft states.
- Marking a report done creates a completed clinical version. Snapshot boundaries include the clinical content and relevant patient, identifier, case and specimen information as it appeared at completion. Later corrections leave completed historical versions intact.
- An amendment retains the permanent report identity and preserves earlier clinical versions. Restoring earlier content preserves intervening history. Detailed amendment, restoration and review workflows remain deferred.
- Formal signing, authorization and release are separate from clinical completion. A completed version can remain unsigned and unreleased. The future authorization workflow must evaluate unresolved specimen findings and Diagnosis review indications.

## Template attribution

```mermaid
erDiagram
    TEMPLATE ||--|{ TEMPLATE_VERSION : has
    TEMPLATE_VERSION ||--o{ TEMPLATE_CONTRIBUTION : defines
    REPORT ||--o{ TEMPLATE_CONTRIBUTION : retains
    SPECIMEN |o--o{ TEMPLATE_CONTRIBUTION : owns_when_specimen_scoped
    REPORT_VERSION |o--o{ TEMPLATE_CONTRIBUTION : captures_when_completed
```

| Entity | Responsibility and cardinality |
| --- | --- |
| TEMPLATE | Stable identity for a reusable definition with one or more immutable versions. |
| TEMPLATE_VERSION | Belongs to exactly one template and may be referenced by zero or more contributions. Preserve the exact definition for historical attribution. |
| TEMPLATE_CONTRIBUTION | Is associated with exactly one report and one template version. Holds stable contribution identity, section, selected values, output mode, generated and inserted text, and text-location integrity information where applicable. A specimen owner is required for specimen-scoped content and omitted for report-scoped content. A specimen may own multiple contributions. |

The original specimen applicability context records the specimen identity and catalog or type/site context under which the form was confirmed, independently of content ownership. Report-owned contributions retain that original context even if the specimen changes or is removed. Historical context may therefore refer to a specimen outside the current working draft. Keep definition availability, exact version compatibility, specimen applicability and text-location integrity separate. Preserve template review and manual editing when safe regeneration is unavailable.

Contributions belong to the relevant draft or completed version representation. A completed representation associates its retained contribution state with exactly one completed version, and a version can retain zero or more contributions. Draft contributions stay with the corresponding draft representation, including any retained historical draft state. The same contribution identity can be carried across representations while each preserves its own values and text. A contribution can remain embedded in draft JSON. Historical storage and the physical representation of these associations are deferred.

## Users, permissions and administration

```mermaid
erDiagram
    USER ||--o{ USER_ROLE : receives
    ROLE ||--o{ USER_ROLE : assigns
    ROLE ||--o{ ROLE_PERMISSION : grants
    PERMISSION ||--o{ ROLE_PERMISSION : is_granted_by
    USER ||--o{ AUDIT_EVENT : performs
    USER ||--o{ DELETION_REQUEST : submits
    USER |o--o{ DELETION_REQUEST : processes
```

| Entity | Responsibility and cardinality |
| --- | --- |
| USER | Attributable user identity. May hold multiple roles, perform multiple auditable actions and submit or process multiple deletion requests subject to permissions. Deactivation preserves attribution. |
| ROLE | Named set of permissions. Can be assigned to multiple users and grant multiple permissions. |
| PERMISSION | Individually defined action or capability. Can be granted by multiple roles. |
| USER_ROLE | Each assignment links exactly one user and one role. Each user and role may have zero or more assignments. |
| ROLE_PERMISSION | Each grant links exactly one role and one permission. Each role and permission may have zero or more grants. |
| AUDIT_EVENT | Identifies the affected resource and action. The diagram covers user-originated events, each with one actor. System-generated event attribution is deferred. |
| DELETION_REQUEST | Identifies the affected resource and exactly one submitting user. It may have zero or one processing user, who must be authorized. |

Resource-level authorization, system-generated events and detailed deletion, retention and audit workflows are later design phases. Development Superadmin access is restricted to synthetic-data development and testing environments.

## Approved architectural decisions

| Decision | Approved design |
| --- | --- |
| ERD-01 · One report per case | Each case has one permanent report identity across specimens, completed versions and amendments. |
| ERD-02 · One active working draft per report | A report has zero or one active working draft. Only one authorized editing session may modify it at a time. The future lock or lease must handle expiration, disconnects, abandoned sessions, audited forced release and rejection of expired or superseded submissions. Keep transactions short. |
| ERD-03 · Historical clinical snapshots | Completed versions preserve relevant clinical content and patient, identifier, case and specimen data at completion. Subsequent corrections and amendments preserve prior versions. Physical snapshot representation remains open. |
| ERD-04 · Canonical record ownership | Patient, identifiers, case and specimen own their respective canonical data. Report owns permanent identity and lifecycle. Draft owns active clinical content and editor metadata. Version owns completed shared content and specimen findings own completed specimen-specific content. Dedicated demographic updates remain separate from report editing. |
| ERD-05 · Preserve referenced historical records | Removing a specimen from a working draft preserves completed findings, historical report versions, report-owned template responses and original context, and audit history. Permanent deletion, restoration, retention and anonymization have separate design rules. |

## Preferred logical storage and deferred design

Prefer relational storage for canonical patients and identifiers, referring organizations, cases, specimens, permanent reports, completed versions and specimen findings, template identities and version metadata, users, permissions and resource relationships, and audit and history records. Prefer structured JSON for lossless working drafts, template definitions, confirmed selections and variable form inputs, and flexible contribution metadata or structured change data where appropriate. Any duplication of mutable information across these representations needs a defined authoritative owner. Historical snapshots have their own completion boundary.

The [logical data dictionary](database-data-dictionary.md) records the Step 3 table and column design. Step 4 defines primary and foreign keys. The [Step 8 schema foundation](database-schema.md) uses PostgreSQL and SQLAlchemy. Persistent numbering, migrations, repositories and CRUD, and exact historical storage codecs remain deferred. Authentication and authorization, report signing and release, retention and deletion enforcement, and FHIR interoperability belong to their respective later phases.
