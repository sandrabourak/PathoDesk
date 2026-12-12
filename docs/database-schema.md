# PathoDesk PostgreSQL schema foundation

Phase 7, Step 8 implements the [data dictionary](database-data-dictionary.md) and [logical keys](database-keys.md) as SQLAlchemy 2 mappings in [db_models.py](../pathodesk/db_models.py). FastAPI still uses the session repository. Step 9 installs this foundation explicitly through [Alembic migrations](database-migrations.md).

## Physical mapping

Phase 10.2 extends `laboratories` and `organizations` and adds `referring_physicians`. Cases keep recorded referral names alongside optional identities. See the [laboratory administration guide](laboratory-administration.md) for the current model.

The [approved Steps 5–7 policies](database-policies.md) govern the foundation. There are 22 physical tables, including the annual counter and the separate version authorization and issuance table. The [integrity foundation](database-integrity.md) describes the validators, triggers, workflow status codes and deferred services.

| Area | Logical and physical table names |
| --- | --- |
| Clinical registration | `patients`, `patient_identifiers`, `organizations`, `cases`, `specimens`, `accession_counters` |
| Reporting | `reports`, `report_drafts`, `report_versions`, `specimen_findings`, `report_version_authorizations` |
| Templates | `templates`, `template_versions` |
| History and administration | `draft_changes`, `editing_locks`, `audit_events`, `deletion_requests` |
| Identity and access | `users`, `roles`, `permissions`, `user_roles`, `role_permissions` |

The approved `report_versions.case_id` and `specimen_findings.case_id` columns intentionally duplicate case identity to support composite foreign keys. A version must match its report's case. A findings row must match both its version's and its specimen's case. Composite foreign keys also scope base, predecessor and restoration references by report. Their referenced tuples have supporting unique constraints.

SQLAlchemy supplies new UUIDs for omitted primary identities and preserves supplied UUIDs. System timestamps are timezone-aware and have insert defaults where appropriate. Future services update modification times and supply workflow event times. Clinical dates use calendar dates. Draft payloads, snapshots, definitions and structured history use JSONB. Draft format version is separate from edit revision and template definition version. Snapshot codec versions and exact template archive links belong to the durable storage representation outside the strict contribution wire object. Contributions remain embedded.

## Enforcement

| Rule | Database enforcement | Service or migration responsibility |
| --- | --- | --- |
| Identity and deletion | UUID keys, restrictive foreign keys, same-report and same-case ownership, one report per case maximum, one active draft and lease per report, composite role assignments and grants. | Create each registered case and report atomically. Preserve UUIDs, implement controlled cancellation, and protect retained records. Permanent retention and erasure policy remains deferred. |
| Identifiers | Exact namespace/value uniqueness across patients, global accession uniqueness, case-scoped specimen identifier uniqueness, and bounded counters. | The allocation foundation inserts numbered rows transactionally. Future registration services must publish only after commit, preserve issued identifiers and retain cancelled records. Demographic duplicates remain eligible for review and distinct registration. |
| Draft and completion | Required canonical columns, positive revisions and format versions, object-shaped draft payload, unique positive version numbers per report, unique version/specimen pairs, required nonblank historical specimen name. | Validate the strict lossless draft wire contract. Create a registered patient with at least one identifier and complete a report with at least one findings row. Implement LIFE-04 and allocate the next version transactionally. Preserve optional free text and distinctions between missing, unknown, pending, not applicable, not performed and negative findings. |
| Dates and leases | Timezone-aware system timestamps and acquisition, renewal and expiry ordering. | Validate actual dates, collection and receipt order, completion and amendment chronology, and clinical exceptions using laboratory context. Authorize editing and reject stale leases. |
| History | Scoped version FKs, one-way sealing, protected historical findings and templates, append-only audit events and independent authorization/issuance evidence. | Step 9 installs protections and grants. Preserve embedded contribution provenance. Lifecycle services supply verified actor and clinical data. |
| Controlled values and actors | Report status, known administrative gender and template sections are checked. User-originated audit events require an actor. | Deletion status, audit outcome and draft operation vocabularies remain deferred. Resource authorization and conditional attribution remain service responsibilities. |

Unique keys cover accession and namespace/value lookups, specimens by case, reports by case, report versions, template keys and versions, and both report and session lease lookups. Nonunique indexes support identifiers and cases by patient, findings by specimen, and draft changes by report.

The session backend currently checks accessions per patient and external identifiers within each patient's record. Importing any future legacy data into PostgreSQL requires identifying conflicts with the approved database-wide uniqueness rules first. Never silently renumber records or merge patients.

## Number formatting and allocation

[numbering.py](../pathodesk/numbering.py) formats and validates complete Damm accessions, derives the registration year in the configured laboratory timezone and generates alphabetical specimen suffixes. The Damm utility can also serve a future standalone patient sequence. The specimen suffix is outside checksum coverage. The example `572 → 5724` appears in the published description and independently in python-stdnum. [Damm worked example](https://en.wikipedia.org/wiki/Damm_algorithm#Example) and [python-stdnum doctest](https://sources.debian.org/src/python-stdnum/1.10-1/tests/test_damm.doctest).

[db_numbering.py](../pathodesk/db_numbering.py) provides `insert_numbered_case` and `insert_numbered_specimen`. The caller supplies an active PostgreSQL transaction and a configured laboratory timezone for accession allocation. An atomic upsert advances `accession_counters` by year. A row update advances `cases.last_specimen_sequence` for one case. The candidate insert skips collisions against existing canonical identifiers using the corresponding unique constraint. Other constraint violations still fail. The functions return only the inserted row's internal UUID. A future case registration service must create the permanent report in the same transaction and retrieve the accession for publication after commit. Retries after serialization failures or deadlocks must rerun the entire registration transaction.

Unpublished allocations roll back with their insert. Retain committed records and counters across cancellation so previously issued numbers stay used. No separate reservation record is needed under commit-before-publication. External records may use ordinary inserts with their exact identifiers. Generated specimen identifiers preserve an external case accession as their prefix. Draft editing consumes no official numbers. Partial search and authorized registration remain future services.

## Configuration and verification

Install optional database dependencies with `python -m pip install -r requirements-db.txt`. Set `PATHODESK_DATABASE_URL` to an environment-provided `postgresql+psycopg` URL and `PATHODESK_LAB_TIMEZONE` to the laboratory's IANA timezone. [.env.example](../.env.example) contains placeholders. The engine is lazy, hides SQL parameters and leaves SQL logging disabled. Use private connections, a dedicated least-privilege application role and a separate migration role.

`python -m unittest discover -s tests` runs the backend suite, including PostgreSQL DDL compilation and numbering regressions. For live PostgreSQL verification, provide a dedicated disposable database URL in `PATHODESK_TEST_DATABASE_URL`. Most tests roll back a random schema and its contents. Concurrency tests commit an isolated random schema so multiple connections can use it, then drop that schema and verify its removal. The role needs schema creation rights on the disposable database.

On Windows, use `pg_isready -h 127.0.0.1 -p 5432` to check the listener. For the dedicated `pathodesk_test` database, provision a separate login with `CONNECT` and `CREATE` on that database. The login needs no superuser, database creation or role administration privileges. Set its password at a local `psql` `\password` prompt. Use `postgresql+psycopg://pathodesk_test_runner@127.0.0.1:5432/pathodesk_test` with a separate local password mechanism, and set `PATHODESK_LAB_TIMEZONE=Europe/Berlin`. Verify from a fresh connection that the count of schemas matching `^pathodesk_test_[0-9a-f]{32}$` is zero before and after the suites.

### Windows verification on 2026-12-05

PostgreSQL 19.0 accepted authenticated connections on `127.0.0.1:5432` to the disposable `pathodesk_test` database. The test role had database-level schema creation privileges and lacked superuser, database creation, role administration, replication and row-level security bypass privileges. The runner used a process-local password entered at a hidden prompt and set the laboratory timezone to `Europe/Berlin`.

| Check | Result |
| --- | --- |
| Targeted schema suite | 12 passed, including all 9 live PostgreSQL tests |
| Complete backend suite | 92 passed, zero skipped |
| Persistent numbering | Verified annual counter bounds, timezone rollover, sequence exhaustion, rollback and external collisions. Four simultaneous independent PostgreSQL transactions exercised both accession and specimen allocation. Specimen tests covered Z to AA, retained the cancelled specimen identifier and confirmed the next allocation advanced. |
| Live constraints | PostgreSQL rejected orphan references, duplicate identifiers and accessions, duplicate specimen identifiers within a case, duplicate report versions, duplicate shared and composite keys, cross-report version references, cross-case findings and deletion of a referenced specimen. |
| Integrity protections | Verified permanent identifiers and creation timestamps, monotonic counters, conditional demographic exceptions, successful sealing and rejection of unsealed commits, historical findings append protection, repeated amendments, separate issuance, retained audit and template history, and editable working drafts. |
| JSONB | The synthetic working draft round-tripped through PostgreSQL and matched the validated draft, including its UUIDs and template contribution data. |
| Cleanup | Fresh connections found zero matching test schemas before testing, after the targeted run and after the full backend run. |
| Other regressions | 100 Playwright tests and 10 local narrative tests passed. TypeScript checking and the Vite production build succeeded. |

The initial listener used a wildcard IPv4 binding. After local reconfiguration and restart, `netstat` showed only `127.0.0.1:5432` listening on the PostgreSQL port.

The Windows service `postgresql-x64-19` uses `C:\Program Files\PostgreSQL\19\data`. In a pgAdmin query window connected as the PostgreSQL administrator, use `SHOW config_file` to confirm the main configuration file. Run `ALTER SYSTEM SET listen_addresses = 'localhost';` as a standalone statement to change only that setting in PostgreSQL's `postgresql.auto.conf` override. Restart the service when local database activity is idle, using `Restart-Service -Name 'postgresql-x64-19' -ErrorAction Stop` from an elevated PowerShell. Confirm that port 5432 listens only on `127.0.0.1` or `::1`, then rerun the full backend suite against the disposable test database.
