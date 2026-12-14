# Phase 7 database acceptance

## Phase 10.2 laboratory administration

The disposable PostgreSQL backend suite passed all 144 tests. It ran the live editor browser workflow with the restricted application login and verified that creating a case made its new synthetic physician and institution searchable. Restricted-role integration tests covered migration from the previous head, stable case identity, historical referral text, concurrent directory creation, explicit distinct entries, duplicate submission, rollback, profile conflicts, role permissions, audit events and denial of direct protected writes. Alembic reported no pending model differences and the test harness found zero leftover disposable schemas.

The standalone Playwright run passed 131 tests, with the live PostgreSQL workflow separately executed in the backend run. TypeScript checking, Vite production packaging and Git whitespace checks passed. The ordinary local database and Keycloak realm were outside this verification run.

Step 14 verifies the local synthetic deployment. The project owner accepted the verification and closed Phase 7 on 2026-12-07. PostgreSQL 19.0 ran on Windows over IPv4 loopback. The ordinary editor used `pathodesk_app` in database and schema `pathodesk` with laboratory timezone `Europe/Berlin`. Destructive tests used UUID-named disposable schemas in `pathodesk_test` and the separate restricted `pathodesk_test_app` login. Browser checks used the installed Microsoft Edge through Playwright.

## Requirement verification matrix

| Approved area | Verification evidence | Disposition |
| --- | --- | --- |
| DB-01, DB-03, DB-05. Canonical entities, keys, ownership, schema | `test_migration_round_trip_and_schema_consistency`, `test_clinical_relationships_and_jsonb`, `test_composite_keys`, development schema comparison | Closes the schema and relationship checks, including invalid cross-case relationships and one draft and lease per report. |
| DB-06. Stable numbering, chronology, and validation | `test_accession_year_collision_exhaustion_and_rollback`, `test_specimen_collision_alphabetical_boundary_and_rollback`, `test_concurrent_allocations_and_committed_nonreuse`, `test_persistent_registration_revision_and_case_numbering`, `test_workflow_validation.py`, development cohort check | Confirms checksum and timezone rules, distinct namespaces, concurrent allocation, rollback and committed nonreuse. PostgreSQL patient sequence gaps are allowed. |
| Patient identity and ordinary corrections | `test_persistent_registration_revision_and_case_numbering`, `test_permanent_identity_and_demographic_exceptions`, `patients.spec.ts`, `persistentEditor.spec.ts` | Confirms Unicode, explicit duplicate decisions, revision conflicts, leading zeros and retained report associations. Contact details remain separate from report output. |
| DB-02, DB-09, DB-10. Lossless draft storage | `test_persistent_draft_round_trip_lease_and_template_archive`, `draftSerialization.spec.ts`, `persistentLive.spec.ts` | Confirms lossless JSONB, registry ownership, editable incomplete drafts, no completed version on save, exact text and approved provisional promotion. |
| DB-08, DB-09. Transaction boundaries and safe failures | `test_runtime_connects_with_restricted_login_and_manages_transactions`, `test_persistent_case_token_and_specimen_registration_coordinate_with_editor`, `test_database_runtime.py` | Checks isolated sessions, rollback and pool recovery, atomic draft refresh, and user-safe failure responses. |
| LOCK-01 and DB-10. Concurrent editing and operation reconciliation | `test_persistent_concurrency_and_historical_snapshots`, `persistentEditor.spec.ts`, `persistentLive.spec.ts` | Confirms separate browser contexts, lease isolation, renewal/expiry, stale tokens, read-only navigation and recovery of pending text. The new promotion test loses the response after commit and verifies there is no second promotion. |
| Template attribution and contributed text | `test_persistent_draft_round_trip_lease_and_template_archive`, `draftSerialization.spec.ts`, `diagnosis.spec.ts`, `workspace.spec.ts` | Covers exact version and context, UTF-16 ranges, report and specimen ownership, authored versus inserted text, and blocked regeneration when unavailable or incompatible. |
| Specimen handling and clinical review | `test_persistent_reset_requires_explicit_diagnosis_review_acknowledgment`, `test_persistent_chronology_reason_and_historical_case_snapshot_are_preserved`, `specimens.spec.ts`, `diagnosis.spec.ts` | Confirms reset and review boundaries, provisional removal and undo, retained Diagnosis, exact registered identities and independent chronology audit. |
| DB-07 and LIFE policies. Historical protection | `test_sealing_issuance_and_repeated_amendments`, `test_persistent_concurrency_and_historical_snapshots`, `test_template_and_audit_history` | Isolated evidence covers seal and protected history, issued selection during amendments, immutable patient and case snapshots, findings, archives and privileged operations. Production lifecycle remains deferred. |
| SEC-01 and least privilege | `test_non_owner_application_role`, `test_runtime_readiness_rejects_privilege_and_trigger_drift_without_writes`, `test_database_runtime.py`, listener check | Restricted-login DDL, ownership, admin tables and protected history controls, trigger and grant drift checks, and sanitized failures. Optional maintenance role is separate. |
| Startup and persistence | `persistentLive.spec.ts`, explicit temporary browser tests, ordinary launcher and actual development checks | The live fixture shuts down its backend and reopens the committed draft through a newly initialized backend against the same disposable schema. The owner previously verified a complete Windows restart. This round did not reboot Windows. |
| Seed integrity and recovery | `test_synthetic_dataset_counts_replay_and_interruption`, development manifest reconciliation and prior acceptance draft check | Confirms exact default counts, 28 forms, replay protection, case-boundary recovery and preservation of pre-existing records. |
| Basic backup recovery | `test_native_backup_recovers_disposable_schema` | Native PostgreSQL archive/restore in a disposable schema. The development database is outside the recovery operation. |

Test names refer to `tests/test_database_schema.py` unless another file is named. The matrix covers implemented capabilities. Production user authentication and scoped authorization, signing, release, cancellation, full amendment services, service-level recovery objectives, retention and production deployment are deferred. The optional maintenance login is not required by the implemented editor.

## Development inspection and schema comparison

Run `scripts/verify-development-dataset.py --index <local scenario index> --prior-acceptance <local acceptance fixture>` under the restricted development login. The script uses a repeatable read-only snapshot and checks the cohort by recorded patient identity and accession. It prints aggregate counts and a digest of data-bearing tables. Audit and lease rows are excluded from the digest. The local scenario index is read in place. Save output outside Git.

The development baseline was 102 patients, 252 cases, 603 specimens and 252 permanent reports. The cohort had 100 patients, 250 cases, 600 specimens, 250 reports, 250 unsigned working drafts and 28 saved forms. The recorded prior acceptance draft and its exact contribution UUID were present. Completeness was 25 new, 50 early, 75 partial and 100 full unsigned drafts. Domain counts agreed with the approved seed plan. Generated dates and checksums, accession year, specimen suffixes, ownership and maternity chronology exception attribution passed.

The final snapshot matched the baseline clinical digest and record counts. The audit and lease counts changed by one during testing, consistent with release of an existing editing lease. Both are excluded from the clinical digest. The scenario index stayed unchanged. Read-only persistent requests confirmed that all 28 saved forms resolved to their exact archived ID and version. The fresh launcher was checked on alternate ports to leave the existing editor running. It reopened the prior acceptance draft and the 27-specimen report. The latter printed to nine unsigned A4 pages.

`scripts/verify-development-schema.py` compares the current revision and SQLAlchemy metadata using Alembic inside a PostgreSQL read-only transaction. Development was at `0002_lab_identifier_sequence`, with zero autogenerate differences. The ordinary migration command initializes a schema when needed, so the read-only inspector avoids running that path. The disposable migration suite separately executes upgrade, no-op upgrade, downgrade to base, re-upgrade, and schema comparisons. The restricted tests exercise configured grants and enabled integrity triggers.

## Confirmed correction

When a provisional specimen promotion committed but its HTTP response was lost, reconciliation could leave the promotion button available for a specimen that was already registered. The editor now recognizes the original specimen UUID among the server's canonical specimens after explicit review and closes the promotion form. It preserves the findings and uses the committed identifier. This was an operation-recovery defect. The server already rejected an invalid repeated promotion, protecting ownership and numbering. The focused browser regression checks a lost response after a simulated commit and asserts a single promotion attempt.

## Local performance

These are warm loopback API measurements on the populated development database, including response parsing. Each row has twelve timed requests after one warm-up. No write operation was used for development timings.

| Endpoint operation | Median ms | P90 ms |
| --- | ---: | ---: |
| Readiness | 3.6 | 4.2 |
| Partial family search | 6.4 | 7.3 |
| Exact LAB identifier search | 5.9 | 7.0 |
| Canonical patient | 5.4 | 5.6 |
| Case page, 25 | 20.5 | 21.1 |
| Next case page, 3 | 8.2 | 8.6 |
| Ordinary draft with form | 8.4 | 9.0 |
| 27-specimen draft | 8.7 | 11.3 |
| Exact template archive | 9.3 | 10.6 |
| Long report preview validation | 10.7 | 13.0 |

The case list uses a bounded offset page and currently queries report and specimen details per case. This is a bounded N+1 query pattern. The measured first page did not demonstrate a defect requiring a query redesign. These timings do not establish production latency, throughput or capacity.

The fresh launcher took approximately 1.12 seconds from backend process creation through the readiness check and start of Vite, and 1.31 seconds to the Vite ready log. This single observation excludes the password prompt and launcher preflight. The isolated restricted-login commit timings below are five service operations each after backup restore.

| Write operation | Median ms | Maximum ms |
| --- | ---: | ---: |
| Patient registration | 2.5 | 3.0 |
| Case and report registration | 3.5 | 3.6 |
| Specimen registration | 3.7 | 4.0 |
| Draft save | 6.3 | 7.8 |

## Backup and recovery

`pg_dump` and `pg_restore` 19.0 produced and restored a custom archive of one UUID-named disposable schema in `pathodesk_test`. The fixture then compared records and JSONB drafts, protected historical content, template definitions, audit rows, the laboratory sequence and accession counters with the pre-backup snapshot. A sealed specimen finding and the current issued version were recovered. Alembic found no unexplained drift. The fixture reapplied the existing grants and verified readiness and new registration under `pathodesk_test_app`. The archive used `--no-owner --no-privileges`. Roles and credentials were provisioned separately.

The fixture removed the temporary dump and disposable schema. It used the existing disposable database and created no recovery database. Recoverability beyond this local fixture, including disaster recovery orchestration, credential restoration, and backup retention, remains outside this check.

## Regression results and remaining gaps

| Suite | Passed | Failed | Skipped |
| --- | ---: | ---: | ---: |
| Complete live backend, including the restricted browser fixture | 116 | 0 | 1 |
| Targeted migrated PostgreSQL schema suite, subset of backend | 25 | 0 | 1 |
| Ordinary Playwright regression | 105 | 0 | 1 |
| Targeted browser failure and recovery, subset of Playwright | 5 | 0 | 0 |
| Narrative regressions | 10 | 0 | 0 |

The backend skip is the optional `pathodesk_test_maintenance` login and SET membership. The ordinary Playwright skip is the restricted PostgreSQL browser fixture, which passed in the live backend run. TypeScript, Vite production build and Git whitespace checks passed. The PostgreSQL listener remained at `127.0.0.1:5432`. The isolated inventory was zero before and after each suite.

The first backup attempt exposed a missing required case ID in the test fixture. Correcting the fixture allowed backup and recovery to complete without database changes. No blocking database integrity defect remained in the executed checks. Management-role verification is optional and still unexecuted. Performance evidence is local and small-scale. Step 14 relied on the previously accepted Windows restart check.

## Manual acceptance checklist

1. Start PathoDesk with `powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .scriptsStart-PathoDesk.ps1`. Enter the restricted application password and confirm **PostgreSQL storage**.
2. Find Michael Élodie Anne Scott and use **Load more reports**. Open the mapping case listed in the [local scenario index guide](synthetic-dataset.md). Select specimen AA and preview the unsigned report.
3. Use a separate, clearly identified synthetic acceptance draft if testing changes. Save, leave the editor, restart both servers from a fresh terminal, and reopen the same draft. Compare the identifiers, exact text and saved form. The earlier full Windows restart is already on record.
4. Keep the synthetic development data and its ignored scenario index for later regression checks.
