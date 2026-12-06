# Step 11 persistent clinical API

The local synthetic-only API lives under `/api/persistent`. Its writes use PostgreSQL. Existing patient and report routes and the report editor still use the separate temporary session repository. Health readiness reports both storage contracts. The persistent API never retries a failed operation on the temporary repository.

## Local activation

Apply the current Alembic head and reapply the approved grants using the migration owner as described in the [runtime guide](database-runtime.md). Under that identity, provision a clearly labelled, active development actor in the dedicated development schema. Keep this actor out of production.

```sql
INSERT INTO pathodesk.users (id, username, first_name, last_name, is_active)
VALUES (gen_random_uuid(), 'pathodesk-step11-development', 'Synthetic', 'Development', true)
ON CONFLICT (username) DO NOTHING;
SELECT id FROM pathodesk.users WHERE username = 'pathodesk-step11-development' AND is_active;
```

In the runtime shell, set `PATHODESK_PERSISTENT_DEV_ACTOR_ID` to that returned UUID, then enable and start the backend using the restricted `pathodesk_app` connection. The routes require a loopback request and the configured active development actor. Clients never supply an actor UUID. The system attributes mutations to this synthetic account and never claims it represents an authenticated pathologist. Use synthetic data exclusively. This is a local development boundary and provides no production user authentication or authorization.

Run Uvicorn with `--no-access-log` when exercising the persistent routes. Search URLs can contain identifiers and demographic search terms.

For private template files whose local use is authorized, run `python -m pathodesk.clinical_archive` with the migration-owner URL and target schema. The command archives the resolved definitions from the local catalog. It compares a deterministic SHA-256 content hash and rejects different content under an existing template key and version. It imports no patient data and does not require runtime template-write privileges.

## Backend responsibilities

- [Transport](../pathodesk/api_persistent.py) validates strict request contracts, checks local development access and sanitizes errors. Repository functions in [clinical_repository.py](../pathodesk/clinical_repository.py) retrieve canonical rows and build wire projections. Clinical service modules coordinate validation, repositories, numbering and audit writes within one service-owned transaction.
- Responses and issued identifiers are published after commit. Deferred database failures roll back the mutation and audit together. PostgreSQL uniqueness decides concurrent identifier collisions. The API returns structured conflict codes such as `identifier_already_registered`, `potential_duplicates`, `stale_patient_revision`, `stale_draft_revision`, `invalid_or_expired_lease` and `editing_lease_held`. Unsupported ownership and canonical edits have dedicated conflict codes. Schema and connection failures use the runtime's sanitized responses.
- Each mutation records its responsible development actor and timestamps. Draft change rows retain the exact before and after envelopes and revisions. Audit rows record actions and resource identities without clinical payload dumps. Repository calls use the request session without making independent commits. Leases exist as committed rows, so no database transaction remains open while a report is being edited.

## Endpoints

All paths below are relative to `/api/persistent`. List routes are bounded. Dates use ISO calendar dates and identifiers are strings.

| Method and path | Contract |
| --- | --- |
| `POST /patients` | Patient demographics, optional exact namespace/value external identifiers and explicit `confirmed_matches`. Returns the registered record and LAB identifier. |
| `GET /patients` | Query by `given`, `family`, `birth_date`, `identifier`, `namespace`, and `exact` for identifier searches. Use `limit` and `offset` for pagination. |
| `GET /patients/by-identifier` | Exact `system` and `value` query. |
| `GET /patients/{id}`, `PATCH /patients/{id}` | Read or correct canonical demographics. Corrections require `revision` and support adding external identifiers. Existing issued identifier rows remain permanent. |
| `GET /organizations` | List active referring organizations provisioned administratively. |
| `GET /patients/{id}/cases`, `GET /patients/{id}/reports` | List registered cases or permanent reports for a patient. |
| `POST /patients/{id}/cases` | Require an existing patient and `date_received`. Accept requesting physician, service, organization and optional `external_accession`. Registers the case and creates its permanent report atomically. |
| `GET /cases?accession=…`, `GET /cases/{id}`, `PUT /cases/{id}`, `GET /cases/{id}/report` | Find cases by partial or exact accession, read and correct permitted case metadata, and retrieve the associated report. |
| `GET /cases/{id}/specimens`, `POST /cases/{id}/specimens`, `GET /specimens/{id}` | List, register and retrieve specimens. Registration accepts an explicit specimen name, optional collection and preservation details, catalog context and `external_identifier`. |
| `PUT /cases/{id}/specimens/{specimen_id}`, `PUT /cases/{id}/specimen-order` | Correct a specimen or reorder registered specimens. Require the current draft revision and lease. A populated specimen with a changed identity requires explicit confirmation. |
| `GET /reports/{id}` | Read workflow status, working revision, latest completed version and current issued version independently. |
| `GET /reports/{id}/versions`, `GET /reports/{id}/versions/{version_id}` | Read completed snapshots, including historical specimen findings and authorization/issuance evidence in the version detail. |
| `POST /reports/{id}/lease`, `PUT /reports/{id}/lease`, `DELETE /reports/{id}/lease` | Acquire or renew a five-minute lease, or release it. Renewal and release require `lease_id`. An active lease excludes a second editor even with the same development account. |
| `GET /reports/{id}/draft`, `POST /reports/{id}/draft`, `PUT /reports/{id}/draft`, `DELETE /reports/{id}/draft` | Open, create, save or discard the working draft. Create takes `lease_id`. Save takes `lease_id`, `revision` and strict `draft`. Discard takes `lease_id` and `revision`. |
| `POST /reports/{id}/draft/specimens` | Promote an existing provisional specimen with its UUID, registration metadata, lease and draft revision. Its issued identifier is allocated at registration. |
| `GET /reports/{id}/draft/contributions/{id}/template` | Retrieve the recorded exact archived definition for regeneration. Unavailable or incompatible contributions return a conflict and retain their raw content and text. |

The draft response includes the strict draft, revision, format version and template availability metadata. `DELETE` operations affect only the editable draft or lease. Registered cases, specimens and patients have no deletion endpoints. Discarding an amendment and controlled specimen or case cancellation remain lifecycle operations.

## Registration and draft ownership

Revision `0002_lab_identifier_sequence` adds one dedicated BIGINT sequence. The 22 application tables and original migration remain intact. Newly registered patients use `LAB-` followed by twelve digits and a Damm check digit, for example `LAB-000000000001-C` where `C` stands for the computed digit. Retain the same laboratory namespace as the existing application. Existing LAB identifiers stay unchanged. Sequence values are intentionally non-reusable and can have gaps after rollback. An already committed identifier is never renumbered. Application privileges on the LAB sequence are limited to USAGE. Case and specimen allocations still use their transactional persistence counters and are published only after registration commits.

Registration preserves canonical spelling, Unicode, meaningful spacing, exact external identifier values and leading zeros. Demographic duplicate matching uses normalized name similarity on candidates with the same date of birth. A warning requires explicit selection or confirmation. No matching process merges patients or reassigns reports. Dedicated patient updates can add external identifiers. The approved identity triggers prohibit rewriting or deleting existing issued identifiers. Legitimate missing required demographics need the existing explicit exception reasons.

The API registers a case before a persistent working draft can be created. Neither opening a draft nor adding draft-only specimen content consumes an official identifier. An unregistered standalone working copy stays client-side until registration. The strict draft wire is persisted inside a versioned JSONB envelope with archival template bindings. On reopen, patient demographics, case metadata and registered specimen metadata and order are projected from canonical rows. A draft cannot change them through a save. Clinical sections, exact whitespace, review state, contribution provenance and UTF-16 ranges remain draft content. A working save never creates a historical version. Historical retrieval returns stored snapshots and never rebuilds them from current demographics.

An unregistered specimen can be removed from a draft. The save preserves report-owned contributions whose original specimen is no longer present, provided the provenance belonged to that draft. Specimen-owned contributions must retain a valid owner. A registered specimen cannot disappear from a draft through an ordinary save. For an identity change affecting findings, use the appropriate correction operation and preserve the review flag. Removing registered specimens, cancellation, full amendment and issuance transitions, and authorized forced lease release are future workflows.

## Step 12 frontend integration

Keep temporary and PostgreSQL record identities separate. Use the persistent patient search and registration workflow with explicit duplicate checking before creating a case. Collect a receipt date at case registration. Enter specimen registration details before issuing specimen numbers and use the provisional promotion operation when preserving existing draft content. Acquire and renew a lease, include it and the current revision with writes, handle stale revisions by reopening the latest server copy, and release the lease on exit when possible. Route demographic and registered specimen corrections through their dedicated endpoints. Preserve unregistered local copies before case registration. Use the archive endpoint and availability metadata for exact template regeneration. Display durability accurately and never present historical versions as authorized unless issuance and authorization records support it.

## Verification

The local development database was upgraded to `0002_lab_identifier_sequence`, with no Alembic drift. The restricted development login passed readiness. On PostgreSQL 19.0, the full live backend suite passed 107 tests with only the optional maintenance-role test skipped. Live tests covered exact identifier and draft round-trips, duplicate detection, concurrent registration and lease acquisition across independent connections, stale revisions, provisional specimen promotion and reordering, commit-time rollback of a registered case and its accession, archive availability, and historical snapshot and issuance retrieval. Fresh connections found zero leftover disposable schemas before and after the suites. The PostgreSQL listener remained on `127.0.0.1:5432`.

All 100 Playwright tests and 10 local narrative tests passed. TypeScript checking, the Vite production build and the Git whitespace check passed.
