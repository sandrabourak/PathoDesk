# PathoDesk logical primary and foreign keys

Phase 7, Step 4 defines logical keys for the 20 tables in the [data dictionary](database-data-dictionary.md). The [conceptual ERD](database-erd.md) and its five approved decisions govern this design. The [Step 8 schema foundation](database-schema.md) records their PostgreSQL implementation.

## Key inventory

Each foreign key targets the named table's primary key. **Required**, **optional** and **conditional** preserve the column rules in the data dictionary. A conditional reference must resolve whenever it is populated and becomes mandatory when its attribution workflow requires it. Column groups in parentheses form one composite primary key. Every listed key component is a UUID.

| Table | Primary key | Required foreign keys | Optional foreign keys | Conditional foreign keys |
| --- | --- | --- | --- | --- |
| `patients` | `id` | — | — | `created_by`, `modified_by` → `users.id` |
| `patient_identifiers` | `id` | `patient_id` → `patients.id` | — | `created_by` → `users.id` |
| `organizations` | `id` | — | — | — |
| `cases` | `id` | `patient_id` → `patients.id` | `organization_id` → `organizations.id` | `created_by`, `modified_by` → `users.id` |
| `specimens` | `id` | `case_id` → `cases.id` | `removed_by` → `users.id` | `created_by`, `modified_by` → `users.id` |
| `reports` | `id` | `case_id` → `cases.id` | `assigned_pathologist_id` → `users.id` | `created_by`, `modified_by` → `users.id` |
| `report_drafts` | `report_id` | `report_id` → `reports.id` | `base_version_id` → `report_versions.id` | `created_by`, `modified_by` → `users.id` |
| `report_versions` | `id` | `report_id` → `reports.id`, `completed_by` → `users.id` | `previous_version_id`, `restored_from_version_id` → `report_versions.id` | `reporting_pathologist_id` → `users.id` |
| `specimen_findings` | `id` | `report_version_id` → `report_versions.id`, `specimen_id` → `specimens.id` | — | — |
| `templates` | `id` | — | `retired_by` → `users.id` | `created_by` → `users.id` |
| `template_versions` | `id` | `template_id` → `templates.id` | — | `created_by` → `users.id` |
| `draft_changes` | `id` | `report_id` → `reports.id` | — | `actor_id` → `users.id` |
| `editing_locks` | `report_id` | `report_id` → `reports.id`, `user_id` → `users.id` | — | — |
| `audit_events` | `id` | — | `patient_id` → `patients.id`, `report_id` → `reports.id` | `actor_id` → `users.id` |
| `deletion_requests` | `id` | `requested_by` → `users.id` | `processed_by` → `users.id` | — |
| `users` | `id` | — | `organization_id` → `organizations.id` | — |
| `roles` | `id` | — | — | — |
| `permissions` | `id` | — | — | — |
| `user_roles` | `(user_id, role_id)` | `user_id` → `users.id`, `role_id` → `roles.id` | — | `assigned_by` → `users.id` |
| `role_permissions` | `(role_id, permission_id)` | `role_id` → `roles.id`, `permission_id` → `permissions.id` | — | `granted_by` → `users.id` |

## Relationship rules

| Relationship | Required invariant |
| --- | --- |
| Patient and identifiers | Each identifier belongs to one patient. Every registered patient has at least one identifier, including the laboratory identifier. Registration creates the patient and required identifier together. |
| Case and report | A required reference from `reports.case_id` gives each report one case. That column must be unique to allow at most one report per case. Create the case and report together to guarantee that each case has a report. Amendments retain that report identity. |
| Active draft and editing lease | `report_id` serves as both PK and FK in each table, permitting at most one active draft and one active editing lease per report. `lease_id` distinguishes separate editing sessions for stale-write checks. A draft can exist without a lock. |
| Report history | A draft's base version and a completed version's predecessor and restoration source must belong to the same report as the referencing row. Foreign keys to version IDs establish existence. Enforce report membership when writing the reference. |
| Completed specimen findings | Each row has one report version and one specimen. The specimen's `case_id` must match the case of the version's report. Store one findings row per specimen captured in a given version, with that version and specimen pair unique. Version creation must commit the version and at least one findings row together. An incomplete draft can still have zero specimens. |
| Template history | Each immutable template version belongs to one template. Embedded historical contributions retain the exact archived version used, regardless of template retirement or current availability for new reports. |
| User attribution and authorization | Conditional attribution supports the synthetic prototype. Clinical completion requires a completing user, a lock requires its authorized holder, and user-originated audits require an actor. A pending deletion request can omit a processor, while an authorized decision records one. References preserve identity and attribution. Resource-level permissions and development-only access remain governed by the approved security requirements. |

Simple foreign keys establish the target row's existence. The logical rules also require same-report and same-case membership, minimum child counts, and workflow-dependent attribution. The future physical design must choose enforcement mechanisms that preserve those rules through concurrent writes.

The approved physical additions use `accession_counters.registration_year` as a standalone integer primary key and `cases.last_specimen_sequence` as a non-key column. The approved `report_versions.case_id` and `specimen_findings.case_id` columns participate in restrictive composite foreign keys described in the [schema foundation](database-schema.md). These foreign keys enforce same-case relationships directly in PostgreSQL.

The integrity foundation adds `report_version_authorizations.report_version_id` as a shared PK/FK to `report_versions.id`. Its required `authorized_by` and optional `issued_by` reference `users.id`. These FKs use restrictive deletion. The other added integrity columns are non-key fields.

## Embedded and historical references

- `template_contribution` remains embedded. Its UUID identifies the contribution within the report and may recur across distinct historical representations. Its report reference must match the enclosing draft or version. Specimen-scoped ownership must resolve within that representation's specimen scope. Original applicability context remains historical provenance even after the specimen leaves the active draft.
- The archived template version UUID resolves to `template_versions.id`. Retain the engine's string template ID and version label in the existing wire contract. Specify exact archive-link storage during physical design.
- `resource_type` and `resource_id` in change history, audit events and deletion requests identify resources across different tables. They are typed logical references. A single foreign key cannot target them all. The optional fixed audit links to a patient or report use the foreign keys listed above. Group and correlation identifiers serve their history and audit purposes without a separate parent table in this design.
- Working-draft specimen removal keeps the canonical specimen identity available for completed findings. Deactivation and retirement preserve user and template identities. Future referential actions must protect immutable snapshots, report-owned contribution provenance and audit history. Permanent deletion and retention policies are deferred.

See the schema foundation for implemented identifier allocation, uniqueness, named constraints and indexes. Registration integration, migrations and permanent deletion workflows remain later work.
