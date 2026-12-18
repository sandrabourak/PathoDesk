# PathoDesk database migrations

Use the [Windows update procedure](gui.md#update-and-restart) for an already provisioned local development database. The updater verifies the old revision, makes a PostgreSQL archive and checks its table of contents before applying migrations. It verifies the new revision and reapplies established restricted grants. The commands below remain available for initial provisioning and manual recovery.

If a future revision cannot be safely applied by the normal migration owner and grant command, declare a `manual_provisioning` string in that revision with the operator procedure. The updater reports that procedure before running the migration. Keep credentials and record data out of the message.

Phase 10.2 adds revision `0010_laboratory_referrals`. Apply it as the migration owner and reapply the restricted grants. The [laboratory administration guide](laboratory-administration.md#local-upgrade) covers data preservation and rollback.

Phase 11.1 adds revision `0011_report_review_status`. It extends the existing report status constraint and preserves legacy rows. See [report status upgrade and rollback](report-status.md#local-upgrade-and-manual-check).

Alembic revision **`0001_initial`** installs the approved [22-table PostgreSQL schema](database-schema.md), plus its separate `alembic_version` infrastructure table. It also installs the [integrity functions and triggers](database-integrity.md). Revision **`0002_lab_identifier_sequence`** adds the approved laboratory patient sequence without editing the initial migration. Revision **`0003_user_identity`** adds the optional unique issuer/subject pair and an explicit synthetic-access marker, disabled by default. It leaves existing attribution and clinical records intact. Revision **`0004_shared_auth_state`** adds the encrypted authentication state table. It preserves clinical records and user mappings. Its data is short-lived and does not need restoration with clinical backups. The application role can read, insert and delete rows. It can update only the idle deadline and encrypted credentials. The maintenance role has no authentication-state access. Revision **`0005_clinical_access`** adds operating-laboratory ownership and recipient/version grants, and seeds the permission catalogue. See [clinical access](clinical-access.md) for the upgrade and verification procedure. Migration execution is an explicit administrative operation. See the [local identity setup](authentication.md) for user provisioning.

Revision **`0006_workspace_preferences`** adds per-user reading preferences, recent report references and the account directory permission. Revision **`0007_account_administration`** adds session generations, hashed activation challenges and administrative permissions. Revision **`0008_demo_maintenance`** adds the demo approval and catalog tables and enforces monotonic session generations. Upgrade as migration owner and reapply restricted grants. See the [administration guide](administration.md) for local setup.

Revision **`0009_account_credential_state`** separates invitation and recovery from administrative suspension. It classifies pending challenges using existing audit events and preserves existing suspension timestamps. An inactive mapped account with no pending challenge remains blocked pending explicit reactivation. The migration leaves active accounts and historical identity mappings in place. Reapply the restricted grants so the backend can update the new column.

See the [local database runtime guide](database-runtime.md) for PowerShell initialization, separate login configuration and FastAPI readiness verification.

## Files and configuration

| File | Purpose |
| --- | --- |
| [alembic.ini](../alembic.ini) | Points Alembic to the migration directory. |
| [migrations/env.py](../migrations/env.py) | Reads environment configuration, selects the dedicated schema and uses `Base.metadata` for schema comparison and future autogeneration. |
| [migrations/script.py.mako](../migrations/script.py.mako) | Template for new revisions. |
| [migrations/versions/0001_initial.py](../migrations/versions/0001_initial.py) | Immutable revision with explicit PostgreSQL table, index, function and trigger definitions. |
| [pathodesk/db_grants.py](../pathodesk/db_grants.py) | Applies environment-specific privileges separately from schema migrations. |

Use the [database dependencies](../requirements-db.txt) and Python 3.11 or newer. Set `PATHODESK_DATABASE_URL` to an environment-provided `postgresql+psycopg` URL for the **migration owner**. Use a hidden prompt, a protected libpq password file or your deployment secret manager. Keep connection secrets out of the repo and shell history. `PATHODESK_DATABASE_SCHEMA` defaults to `pathodesk`. Use a dedicated schema and run from the project root.

## Initialize and upgrade

Run these commands in the project's Python environment.

```powershell
python -m pip install -r requirements-db.txt
$env:PATHODESK_DATABASE_SCHEMA = 'pathodesk'
python -m alembic upgrade head
python -m alembic current
python -m alembic check
```

The migration creates the schema if it is absent. The revision is transactional and independent of future ORM changes. Function search paths are pinned to the migration schema, PostgreSQL built-ins and temporary relations in that order. On downgrade, dropping the tables removes their dependent triggers, then the revision removes its functions. The designated schema and the empty Alembic tracking table are retained intentionally.

For a future change, edit the model, upgrade the disposable design database to the current head, then run `python -m alembic revision --autogenerate -m "Describe the schema change"`. Review the generated revision, especially defaults, CHECK constraints, triggers, privileges and data transitions. Alembic comparison alone does not capture every PostgreSQL CHECK or trigger change. Verify upgrade and downgrade in a disposable schema before applying the revision to a managed database. Never edit an applied revision to change the database.

Run `python -m alembic downgrade base` only against a disposable schema for this verification. Confirm the target database and schema first. Production rollback requires an approved backup and recovery plan.

## Role provisioning

A PostgreSQL administrator creates distinct roles in a local tool. Example role names and grants for a new dedicated database follow. Use `\password role_name` in local `psql` or pgAdmin's password field for login credentials. Leave PostgreSQL's loopback configuration in force.

```sql
CREATE ROLE pathodesk_migrator LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
CREATE ROLE pathodesk_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
CREATE ROLE pathodesk_maintenance NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
CREATE DATABASE pathodesk OWNER pathodesk_migrator;
REVOKE ALL ON DATABASE pathodesk FROM PUBLIC;
GRANT CONNECT ON DATABASE pathodesk TO pathodesk_app;
ALTER ROLE pathodesk_app IN DATABASE pathodesk SET search_path = pathodesk, pg_catalog, pg_temp;
```

The migrator owns the database and application schema. It runs migrations outside the application. The app login is a non-owner and must have no privileged memberships or inherited broad grants. The maintenance role has scoped read access for troubleshooting through separately approved membership. Destructive maintenance, trigger changes and retention require an authorized administrative procedure. On an existing server, check database and `public` schema privileges before assigning application access. The app must lack database-level `CREATE` and grant options.

After upgrading, run the grant procedure with the **migration owner** connection:

```powershell
$env:PATHODESK_DATABASE_APP_ROLE = 'pathodesk_app'
$env:PATHODESK_DATABASE_MAINTENANCE_ROLE = 'pathodesk_maintenance'
python -m pathodesk.db_grants
```

The grant procedure removes direct privileges for the provisioned roles and PUBLIC in the dedicated schema before applying the allowlist. It gives the app read access to application tables, scoped data mutations, and deletion of working drafts and editing locks. Completed clinical versions get a column-limited seal update and authorization rows get a column-limited issuance update. The app has no migration tracking access, schema CREATE, ownership, ordinary record deletion, schema changes, trigger administration, truncate or grant options. Reapply the grants when a future revision changes the allowlist or adds an object. Future application services remain responsible for clinical and user-level authorization.

## Disposable verification

The backend tests use the separate `PATHODESK_TEST_DATABASE_URL` environment variable. They run Alembic against randomly named test schemas inside the existing disposable test database. Most schemas roll back at the end of the test. The tests that require several connections create a committed isolated schema and explicitly remove it when finished.

To exercise least privilege on PostgreSQL 16+, a local administrator can create a disposable non-login role and let the existing test runner assume it.

```sql
CREATE ROLE pathodesk_test_app NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS NOINHERIT;
GRANT pathodesk_test_app TO pathodesk_test_runner WITH INHERIT FALSE, SET TRUE;
```

To exercise the separate read-only maintenance role, provision a second disposable role.

```sql
CREATE ROLE pathodesk_test_maintenance NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS NOINHERIT;
GRANT pathodesk_test_maintenance TO pathodesk_test_runner WITH INHERIT FALSE, SET TRUE;
```

The test runner owns the isolated migration schema and applies the same grants as the documented procedure. The application test checks that the runner can assume the role without inheriting it, then commits a synthetic clinical record under the non-owner identity. The test removes the entire disposable schema after verification. The maintenance test assumes its separate role and checks that reads succeed while writes and schema changes fail. Each role check is skipped when its disposable role or membership is unavailable. Use synthetic data for all verification.

### Verification on PostgreSQL 19.0

- The empty-schema upgrade, repeated `upgrade head`, downgrade to base and re-upgrade passed. The migrated schema contained 22 application tables and one Alembic tracking table recording `0001_initial`. Downgrade removed application tables, triggers and functions and left an empty revision table.
- Alembic reported no model/schema drift on the first upgrade or the re-upgrade. Live tests checked PostgreSQL UUID and JSONB types, scoped foreign keys, indexes, restricted function search paths and integrity behavior on migrated tables.
- Final live application-role verification passed. `pathodesk_test_runner` could assume `pathodesk_test_app` without inheriting its privileges. Under that role, PostgreSQL allowed patient registration, transactional case and specimen numbering, draft and lease creation, editing and deletion, version and findings insertion before sealing, sealing, authorization, first issuance, and audit insertion. The committed snapshot, issuance and audit event were readable in a fresh transaction.
- PostgreSQL rejected schema and trigger changes, replication-role override, migration tracking access, registered record deletion, identifier changes, counter reduction, sealed-version changes, late findings insertion, authorization and issuance rewrites, audit changes and truncation. The application role lacked the report update grant option. The test distinguishes permissions errors from integrity-trigger rejections.
- The final targeted suite passed 14 tests and the complete backend suite passed 94 tests. Each had one skip for the separate maintenance role or its `SET ROLE` membership, which was unavailable. No application-role test was skipped. The existing grant definitions passed without modification.
- PostgreSQL listened only on `127.0.0.1:5432`. Fresh connections found zero leftover disposable schemas before and after the targeted and full suites. All 100 browser tests and 10 local narrative tests passed. TypeScript checking and the Vite production build succeeded.

Migration 0015 introduces protected FHIR integration, grant, immutable examination-request and rate-window storage. See [synthetic FHIR deployment](fhir-r4-api.md).

Migration 0016 adds workspace appearance and sidebar expansion preferences to the existing per-user table. It retains all existing reading sizes and adds Hematoxylin Light and expanded navigation defaults. The application grant permits updates to those preference columns. See the [preference contract](PHASE_13_THEME_AND_PREFERENCES.md).
