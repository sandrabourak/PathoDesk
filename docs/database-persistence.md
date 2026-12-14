# Persistent clinical API and report editor

The local synthetic-only API lives under `/api/persistent` and uses PostgreSQL. The report editor can use this API or the original temporary session repository. Health readiness reports both storage contracts. Failed persistent operations stay in the persistent workflow.

## Local activation

For a new database, apply the current Alembic head and the approved grants using the migration owner as described in the [runtime guide](database-runtime.md). The [Windows setup guide](gui.md#one-time-setup) describes provisioning the synthetic actor in the dedicated development schema.

Start both servers using the [Windows launcher procedure](gui.md#everyday-postgresql-startup). Persistent clinical routes require a verified Keycloak session and a mapped active synthetic user. The server derives attribution from the permanent PathoDesk UUID. See the [local identity setup](authentication.md). Use synthetic data exclusively.

Run Uvicorn with `--no-access-log` when exercising the persistent routes. Search URLs can contain identifiers and demographic search terms.

For private template files whose local use is authorized, run `python -m pathodesk.clinical_archive` with the migration-owner URL and target schema. The command archives the resolved definitions from the local catalog. It compares a deterministic SHA-256 content hash and rejects different content under an existing template key and version. It imports no patient data and does not require runtime template-write privileges.

## Backend responsibilities

Referral resolution runs inside the existing case registration or correction transaction. The canonical case records the clinical-event labels independently of directory edits. The [laboratory administration guide](laboratory-administration.md) documents the additional case command fields, endpoints, permissions and conflict handling.

- [Transport](../pathodesk/api_persistent.py) validates strict request contracts, checks local development access and sanitizes errors. Repository functions in [clinical_repository.py](../pathodesk/clinical_repository.py) retrieve canonical rows and build wire projections. Clinical service modules coordinate validation, repositories, numbering and audit writes within one service-owned transaction.
- Responses and issued identifiers are published after commit. Deferred database failures roll back the mutation and audit together. PostgreSQL uniqueness decides concurrent identifier collisions. The API returns structured conflict codes such as `identifier_already_registered`, `potential_duplicates`, `stale_patient_revision`, `stale_draft_revision`, `invalid_or_expired_lease` and `editing_lease_held`. Unsupported ownership and canonical edits have dedicated conflict codes. Schema and connection failures use the runtime's sanitized responses.
- Each mutation records its responsible PathoDesk user and timestamps. Draft change rows retain the exact before and after envelopes and revisions. Audit rows record actions and resource identities without clinical payload dumps. Repository calls use the request session without making independent commits. Leases exist as committed rows, so no database transaction remains open while a report is being edited.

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
| `GET /cases?accession=…`, `GET /cases/{id}`, `PUT /cases/{id}`, `GET /cases/{id}/report` | Find cases by partial or exact accession, read and correct permitted case metadata, and retrieve the associated report. The correction takes `expected_modified_at` and the editing context when required. |
| `GET /cases/{id}/specimens`, `POST /cases/{id}/specimens`, `GET /specimens/{id}` | List, register and retrieve specimens. Registration accepts a specimen name, optional collection and preservation details, catalog context, an external identifier, and the editing context when required. |
| `GET /specimens/{id}/chronology-exceptions` | Retrieve accepted prenatal reasons, the responsible PathoDesk user, operation and timestamp for one registered specimen. |
| `PUT /cases/{id}/specimens/{specimen_id}`, `PUT /cases/{id}/specimen-order` | Correct a specimen or reorder registered specimens. Require the current draft revision and lease. A populated specimen with a changed identity requires explicit confirmation. |
| `GET /reports/{id}` | Read workflow status, working revision, latest completed version and current issued version independently. |
| `GET /reports/{id}/versions`, `GET /reports/{id}/versions/{version_id}` | Read completed snapshots, including historical specimen findings and authorization/issuance evidence in the version detail. |
| `POST /reports/{id}/lease`, `PUT /reports/{id}/lease`, `DELETE /reports/{id}/lease` | Acquire or renew a five-minute lease, or release it. Renewal and release require `lease_id`. An active lease excludes a second editor even with the same development account. |
| `GET /reports/{id}/draft`, `POST /reports/{id}/draft`, `PUT /reports/{id}/draft`, `DELETE /reports/{id}/draft` | Open, create, save or discard the working draft. Create takes `lease_id`. Save takes `lease_id`, `revision` and strict `draft`. Discard takes `lease_id` and `revision`. |
| `POST /reports/{id}/draft/specimens` | Promote an existing provisional specimen with its UUID, registration metadata, lease and draft revision. Its issued identifier is allocated at registration. |
| `POST /reports/{id}/draft/specimens/{specimen_id}/reset` | Clear the selected specimen's draft findings, expansion, specimen review and specimen-owned forms. Requires `lease_id` and `revision`. Preserves its registered identity and metadata, other specimens, report-owned forms and Diagnosis text. |
| `POST /reports/{id}/draft/diagnosis-review/acknowledge` | Explicitly acknowledge Diagnosis review with `lease_id` and `revision`. Returns the saved draft and its new revision. It has no authorization effect. |
| `GET /reports/{id}/draft/contributions/{id}/template` | Retrieve the recorded exact archived definition for regeneration. Unavailable or incompatible contributions return a conflict and retain their raw content and text. |
| `POST /reports/{id}/draft/contributions/{id}/template/generate` | Apply the existing deterministic renderer to the exact archived definition and explicit selections. |
| `POST /reports/{id}/preview` | Validate a printable working snapshot, verify registered specimen ownership and order, and project canonical demographics and case metadata. Return unsigned clinical output without writing records or creating a version. |

The draft response includes the strict draft, revision, format version and template availability metadata. `DELETE` operations affect only the editable draft or lease. Registered cases, specimens and patients have no deletion endpoints. Discarding an amendment and controlled specimen or case cancellation remain lifecycle operations.

## Registration and draft ownership

Revision `0002_lab_identifier_sequence` installed the dedicated BIGINT sequence. Phase 8.1 issues new numbers using six sequence digits and the calculated Damm check digit, such as `LAB-000572-4`. The allocator rejects sequence values above 999999 with `laboratory_identifier_sequence_exhausted` before committing a registration. The sequence retains its original bounds so upgrading a database with an existing higher sequence position requires no reset or destructive migration. At or beyond capacity, existing patient reads and updates continue. The sequence keeps its non-cycling allocation and can have gaps after rollback. Issued identifiers remain unchanged, including twelve-digit historical values. Application privileges on the LAB sequence remain limited to USAGE.

`GET /api/issuing-authorities` returns the configured `system` and `name` entries for patient screens. Identifier writes retain the existing `system` and `value` pair and validate new pairs against the installation directory. The reserved laboratory namespace is handled by the allocator. Database-wide namespace/value uniqueness and immutable issued associations remain authoritative. The directory maps systems independently of case-referring organizations, allowing several systems per institution without altering patient or report snapshots. See the [startup and configuration guide](gui.md#configure-external-issuing-authorities).

Patient list search accepts `laboratory_identifier` as a numerical sequence with an optional hyphen-delimited checksum. The backend builds exact six- and twelve-digit keys in the reserved namespace and uses the existing namespace/value index. An omitted checksum allows all stored suffixes for that exact sequence. Invalid input produces an empty result. The backend sends `X-PathoDesk-Laboratory-Search: applied` on successful responses to this filter. The editor requires that header before displaying results, so an older running backend that ignores the parameter cannot produce a default list for a laboratory search. `identifier`, `namespace` and `exact` cover external matching. Requests explicitly selecting the laboratory namespace through the earlier list query use the same normalized match. Structured demographic criteria and identifier criteria combine with AND. The direct namespace/value lookup continues to retrieve a single exact stored pair.

Registration preserves canonical spelling, Unicode, meaningful spacing, exact external identifier values and leading zeros. Demographic duplicate matching uses normalized name similarity on candidates with the same date of birth. A warning requires explicit selection or confirmation. No matching process merges patients or reassigns reports. Dedicated patient updates can add external identifiers. The approved identity triggers prohibit rewriting or deleting existing issued identifiers. Legitimate missing required demographics need the existing explicit exception reasons.

The API registers a case before a persistent working draft can be created. Neither opening a draft nor adding draft-only specimen content consumes an official identifier. An unregistered standalone working copy stays client-side until registration. The strict draft wire is persisted inside a versioned JSONB envelope with archival template bindings. On reopen, patient demographics, case metadata and registered specimen metadata and order are projected from canonical rows. A draft cannot change them through a save. Clinical sections, exact whitespace, review state, contribution provenance and UTF-16 ranges remain draft content. A working save never creates a historical version. Historical retrieval returns stored snapshots and never rebuilds them from current demographics.

An unregistered specimen can be removed from a draft. The save preserves report-owned contributions whose original specimen is no longer present, provided the provenance belonged to that draft. Specimen-owned contributions must retain a valid owner. A registered specimen cannot disappear from a draft through an ordinary save. For an identity change affecting findings, use the appropriate correction operation and preserve the review flag. Removing registered specimens, cancellation, full amendment and issuance transitions, and authorized forced lease release are future workflows.

### Case and specimen editing context

Use the case's exact `modified_at` string as `expected_modified_at` for `PUT /cases/{id}`. Preserve the full timestamp precision, including microseconds. The server compares and advances it while holding the case and report row locks. A stale correction returns HTTP 409 with `detail.code: stale_case_metadata` and the current `modified_at`. Case UUID, accession, patient ownership and historical snapshots stay intact. The timestamp token uses the existing column and needs no schema change.

For case corrections and direct specimen registration, omit `lease_id` and `draft_revision` when neither an active lease nor a working draft exists. With an active lease and no draft, send only its `lease_id`. If a working draft exists, acquire or renew the lease and send both `lease_id` and the current `draft_revision`. A conflicting editing context returns HTTP 409 before specimen numbering. On success, the response returns the updated `draft_revision`, or null when no draft exists. The operation and draft refresh commit together. Provisional specimen promotion continues to use its existing endpoint and `revision` field.

### Diagnosis review and exceptions

When a reset removes findings or specimen-owned forms and Diagnosis remains populated, the server marks Diagnosis for review. Ordinary saves also detect removed specimen findings, forms or specimens conservatively. Saving a false review flag cannot dismiss a pending review while Diagnosis remains populated. Use the acknowledgment endpoint after explicit review, or clear Diagnosis to clear the flag. These operations only update the working draft and its audit history.

At registration, promotion or correction, a collection before birth still requires an explicitly supplied prenatal reason. The server retains the exact accepted reason in the append-only specimen audit event with the actor and server timestamp. Ordinary collection dates create no prenatal exception event. Patient demographic exception reasons remain on the canonical record. New registrations and updates also retain their reasons in the audit history, including previous reasons when they change. Reasons omitted by earlier versions cannot be recovered.

## Step 12 frontend integration

The editor uses typed adapters in `frontend/src/persistence.ts`, with the existing lossless draft serializers. At startup it reads readiness before enabling patient and report operations. The normal URL requires a ready persistent API. Append `?storage=temporary` only for an explicitly selected demonstration session. Missing settings, disabled persistence or an unavailable database block registration and report creation. Unsaved drafts and lease tokens live in page memory. Existing reading-size preferences still use browser storage.

The patient screen offers structured name, date-of-birth and identifier search. Registration receives its LAB identifier from the server. Exact identifier matches offer the existing patient record, and demographic matches require the user to select a record or confirm a distinct person. Patient corrections use the canonical record revision. Already registered external identifiers remain read-only.

The patient record opens existing reports by permanent report UUID or registers a case from the receipt date and optional referrer details. Before registration no accession is consumed. In the editor, add a provisional specimen to draft findings, then register it with the existing UUID, or enter details and register a specimen directly. Registered metadata uses separate correction actions. Registered identifiers remain stable when moving earlier or later. Registered specimens can be reset, and provisional specimens support draft removal and undo. The explicit Diagnosis acknowledgment updates the saved review state through the existing endpoint and has no authorization effect.

Save sends the current working copy, server revision and report lease. The editor keeps dirty text when a save fails, renews its five-minute lease ahead of server expiry and attempts to release it on navigation or page exit. On conflict it can preview the saved copy without discarding local input. Reopening the saved draft requires confirmation when local changes would be lost. Case corrections preserve the exact server timestamp token. Ordinary saves and previews create no completed versions. Archived forms use the exact server-bound template definition for reopening and generation. An unavailable or incompatible archive leaves the stored form and inserted text intact.

Follow the [startup and computer-restart acceptance procedure](gui.md#computer-restart-acceptance-check). The launcher performs a read-only PostgreSQL preflight and never applies migrations or replaces development records.

The opt-in browser fixture runs inside the existing disposable PostgreSQL backend suite. Set `$env:PATHODESK_TEST_BROWSER = '1'` in the verification shell and use the same local test runner and restricted application login as the [live backend tests](database-runtime.md). The fixture migrates a disposable schema, seeds its synthetic actor and locally authorized template definitions, runs a loopback browser session, and drops the schema. Ordinary Playwright runs the temporary editor regressions and simulated persistent outage and conflict cases without PostgreSQL passwords.

Live verification on loopback PostgreSQL ran 112 backend tests with 111 passing and the optional maintenance-role test skipped. The restricted-login browser workflow verified patient and case registration, specimen promotion, draft save and reopen, exact archived template rendering, unsigned preview, and working draft discard. Restarting the backend lifecycle against the same disposable schema returned the newly saved Unicode draft. Cleanup checks found zero disposable schemas before and after the suites. Existing historical retrieval continues through the persistent API. The editor focuses on working drafts.

### Final Step 12 review

Read-only reports retain specimen navigation, selectable clinical text, patient and case metadata, and the validated preview. Editing, template insertion and specimen operations remain protected by the same server lease. A lease retry checks the saved revision and current canonical projection before enabling writes.

When a registration response is lost, the form retains the entered details and blocks repeat submission until the user retrieves and reviews the current records. Patient reconciliation uses the submitted identifier or demographics. Case reconciliation lists the latest registered cases. Specimen reconciliation retrieves the registered case and working draft together. The recovery screen identifies a confirmed registration separately when a subsequent draft or record read fails. Search-based reconciliation is a user review, since a matching record alone cannot prove which request created it.

Demographic conflicts keep the pending form open, show newer values and use the newer revision only after acknowledgment. Case and specimen recovery reloads the server tokens and presents the current metadata. The user must confirm before replacing a changed working copy that still contains unsaved report text. There is no automatic clinical merge. The patient report list retrieves 25 cases at a time through **Load more reports**.

The managed Playwright server harness previously reported a Windows teardown timeout after completing every test. Running the suite against already-started servers exited normally, and the live fixture stopped its Uvicorn thread before verifying startup against the same PostgreSQL schema. For a Windows regression run that avoids the managed shutdown path, use the [temporary launcher](gui.md#temporary-session-for-demonstrations) with `-ApiPort 18000 -WebPort 15173 -NoBrowser`. In the test terminal set `$env:PATHODESK_PLAYWRIGHT_EXTERNAL_SERVERS = '1'` before running Playwright. Stop the launcher from its own terminal after the run. The live browser fixture still uses its disposable PostgreSQL schema and restricted login.

The final live run passed 111 backend tests with one optional maintenance-role skip. Two independent browser contexts verified that the second context could read the report while the first held the editing lease. The browser also verified preservation of inserted text when archive retrieval failed and successful regeneration against the recorded archive once it was available. PostgreSQL listened only on IPv4 loopback, and the disposable schema inventory was empty after the suites.

Start a fresh temporary backend for each full browser regression so previously registered synthetic patients cannot affect repeated runs. The draft-loading fixture matches the module pathname because Vite can append cache-busting timestamps to module URLs during development.

### Startup correction verification

The original direct Uvicorn launch returned `database: disabled` and `persistent_api_storage: disabled`. The development database had no patients, cases, specimens or drafts before acceptance testing. The initial preflight also found no active approved synthetic actor, and there were no archived definitions. The migration owner added the missing synthetic actor and archived the authorized local catalog using the existing administrative commands. Existing clinical records were left intact.

The Windows launcher reached readiness under the restricted `pathodesk_app` login on loopback. A browser registered and saved a synthetic patient, case, specimen and template response. After both servers stopped, a fresh launcher session reopened the same LAB identifier, accession, specimen, report text and exact saved form selection. Disabled and unreachable readiness kept the ordinary editor closed to clinical writes. The explicit temporary launcher and 105 browser regression tests passed. Full Windows restart acceptance remains pending.

Keep temporary and PostgreSQL record identities separate. Use the persistent patient search and registration workflow with explicit duplicate checking before creating a case. Collect a receipt date at case registration. Enter specimen registration details before issuing specimen numbers and use provisional promotion when preserving existing draft content. Acquire and renew a lease, include it and the current revision with writes, handle stale revisions by reopening the latest server copy, and release the lease on exit when possible.

Use the case timestamp token and editing context for corrections and direct specimen additions. Save pending editor changes before these operations, or keep those changes locally and merge the returned canonical data explicitly. After success, refresh the draft and use the returned revision. After a conflict, preserve unsaved input and show the newer server state for review before submitting again. Use the dedicated reset and acknowledgment endpoints and render the returned review flag. Prompt for and submit actual prenatal reasons where applicable. Route demographic and registered specimen corrections through their dedicated endpoints.

Preserve unregistered local copies before case registration. Use the archive endpoint and availability metadata for exact template regeneration. Display durability accurately and never present historical versions as authorized unless issuance and authorization records support it.

## Verification

The local development database was upgraded to `0002_lab_identifier_sequence`, with no Alembic drift. The restricted development login passed readiness. The final review required no schema or migration change. On PostgreSQL 19.0, the targeted suite passed 22 tests and the full live backend suite passed 110 tests. The optional maintenance-role test was the only skip in both runs. The review regressions verified competing case corrections, lease-gated specimen registration with no allocation on conflict, Diagnosis review and explicit acknowledgment, prenatal exception traceability, and preservation of historical case snapshots. Fresh connections found zero leftover disposable schemas before and after the suites. The PostgreSQL listener remained on `127.0.0.1:5432`.

All 100 Playwright tests and 10 local narrative tests passed. TypeScript checking, the Vite production build and the Git whitespace check passed.
