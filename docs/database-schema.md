# PathoDesk PostgreSQL schema foundation

Phase 7, Step 8 implements the [data dictionary](database-data-dictionary.md) and [logical keys](database-keys.md) as SQLAlchemy 2 mappings in [db_models.py](../pathodesk/db_models.py). FastAPI still uses the session repository. Importing the mappings establishes no connection or schema. `Base.metadata` is available as Alembic target metadata for Step 9.

## Physical mapping

All 20 logical table names map directly to identically named PostgreSQL tables.

| Area | Logical and physical table names |
| --- | --- |
| Clinical registration | `patients`, `patient_identifiers`, `organizations`, `cases`, `specimens` |
| Reporting | `reports`, `report_drafts`, `report_versions`, `specimen_findings` |
| Templates | `templates`, `template_versions` |
| History and administration | `draft_changes`, `editing_locks`, `audit_events`, `deletion_requests` |
| Identity and access | `users`, `roles`, `permissions`, `user_roles`, `role_permissions` |

Two additional UUID columns, `report_versions.case_id` and `specimen_findings.case_id`, support composite foreign keys. A version must match its report's case. A findings row must match both its version's and its specimen's case. Composite foreign keys also scope base, predecessor and restoration references by report. Their referenced tuples have supporting unique constraints.

SQLAlchemy supplies new UUIDs for omitted primary identities and preserves supplied UUIDs. System timestamps are timezone-aware and have insert defaults where appropriate. Future services update modification times and supply workflow event times. Clinical dates use calendar dates. Draft payloads, snapshots, definitions and structured history use JSONB. Draft format version is separate from edit revision and template definition version. Snapshot codec versions and exact template archive links belong to the durable storage representation outside the strict contribution wire object. Contributions remain embedded.

## Enforcement

| Rule | Database enforcement | Service or migration responsibility |
| --- | --- | --- |
| Identity and deletion | UUID keys, restrictive foreign keys, same-report and same-case ownership, one report per case maximum, one active draft and lease per report, composite role assignments and grants. | Create each registered case and report atomically. Preserve UUIDs, implement controlled cancellation, and protect retained records. Permanent retention and erasure policy remains deferred. |
| Identifiers | Exact namespace/value uniqueness across patients, global accession uniqueness, and case-scoped specimen identifier uniqueness, including against retained rows. | Allocate official numbers and keep issued identifiers unchanged. Preserve external identifiers and leading zeros. Demographic duplicates remain eligible for review and distinct registration. |
| Draft and completion | Required canonical columns, positive revisions and format versions, object-shaped draft payload, unique positive version numbers per report, unique version/specimen pairs, required nonblank historical specimen name. | Validate the strict lossless draft wire contract. Create a registered patient with at least one identifier and complete a report with at least one findings row. Implement LIFE-04 and allocate the next version transactionally. Preserve optional free text and distinctions between missing, unknown, pending, not applicable, not performed and negative findings. |
| Dates and leases | Timezone-aware system timestamps and acquisition, renewal and expiry ordering. | Validate actual dates, collection and receipt order, completion and amendment chronology, and clinical exceptions using laboratory context. Authorize editing and reject stale leases. |
| History | Scoped version FKs, self-reference checks, required snapshots and unique template identity/version. Restrict removal of referenced rows. | Write snapshots and exact definitions once. Define database mutation protections in Step 9 through migration and role design. Preserve embedded contribution provenance. Completion and signing remain separate. |
| Controlled values and actors | Known administrative gender and template sections are checked. User-originated audit events require an actor. | Report and deletion status, audit outcome and draft operation vocabularies remain deferred. Their required strings leave room for the eventual workflow definitions. Resource authorization and conditional attribution remain service responsibilities. |

Unique keys cover accession and namespace/value lookups, specimens by case, reports by case, report versions, template keys and versions, and both report and session lease lookups. Nonunique indexes support identifiers and cases by patient, findings by specimen, and draft changes by report.

The session backend currently checks accessions per patient and external identifiers within each patient's record. Importing any future legacy data into PostgreSQL requires identifying conflicts with the approved database-wide uniqueness rules first. Never silently renumber records or merge patients.

## Number formatting and allocation

[numbering.py](../pathodesk/numbering.py) formats and validates complete Damm accessions, derives the registration year in the configured laboratory timezone and generates alphabetical specimen suffixes. The Damm utility can also serve a future standalone patient sequence. The specimen suffix is outside checksum coverage. The example `572 → 5724` appears in the published description and independently in python-stdnum. [Damm worked example](https://en.wikipedia.org/wiki/Damm_algorithm#Example) and [python-stdnum doctest](https://sources.debian.org/src/python-stdnum/1.10-1/tests/test_damm.doctest).

The approved 20-table baseline lacks a persistent annual counter. Before issuing official accessions, approve a durable counter keyed by registration year with a bounded sequence and atomic advancement under PostgreSQL locking or an upsert. If issuing before the case transaction commits, durably reserve the number first and retain that reservation after failed or cancelled registration. Establish equivalent per-case specimen sequence reservation and define how it coexists with external identifiers. There is no allocator or counter table in Step 8. Opening a working draft consumes no official number. Partial identifier search remains a future service.

## Configuration and verification

Install optional database dependencies with `python -m pip install -r requirements-db.txt`. Set `PATHODESK_DATABASE_URL` to an environment-provided `postgresql+psycopg` URL and `PATHODESK_LAB_TIMEZONE` to the laboratory's IANA timezone. [.env.example](../.env.example) contains placeholders. The engine is lazy, hides SQL parameters and leaves SQL logging disabled. Use private connections, a dedicated least-privilege application role and a separate migration role.

`python -m unittest discover -s tests` runs the backend suite, including PostgreSQL DDL compilation and numbering regressions. For live PostgreSQL verification, provide a dedicated disposable database URL in `PATHODESK_TEST_DATABASE_URL`. Tests use synthetic data in a random schema created inside a transaction with an isolated search path. They roll back the transaction when finished. The role needs schema creation rights on that test database.
