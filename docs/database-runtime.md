# PathoDesk local PostgreSQL runtime

Phase 7, Step 10 adds an opt-in synchronous SQLAlchemy runtime for FastAPI. Existing patient and report endpoints still use the temporary session repository in both modes. The separate [Step 11 persistent clinical API](database-persistence.md) uses PostgreSQL. Database-enabled health checks and dependencies report configuration or connectivity failures directly.

## Provision the local development database

Use the [migration guide](database-migrations.md) to inspect existing roles and provision only missing resources. The development database is `pathodesk`; keep `pathodesk_test` exclusively for isolated synthetic tests. The `pathodesk_migrator` login owns the database and applies migrations and grants. The `pathodesk_app` login uses those grants at runtime. The optional `pathodesk_maintenance` role has scoped read-only access. Keep PostgreSQL and Uvicorn bound to loopback.

In PowerShell at the project root, substitute the Python executable for your environment if needed. The password prompt avoids writing credentials to the command history or the connection URL.

```powershell
python -m pip install -r requirements-web.txt
$env:PATHODESK_DATABASE_URL = 'postgresql+psycopg://pathodesk_migrator@127.0.0.1:5432/pathodesk'
$env:PATHODESK_DATABASE_SCHEMA = 'pathodesk'
$env:PATHODESK_DATABASE_APP_ROLE = 'pathodesk_app'
$env:PATHODESK_DATABASE_MAINTENANCE_ROLE = 'pathodesk_maintenance'
$migrationSecret = Read-Host 'PathoDesk migration-role password' -AsSecureString
try {
    $env:PGPASSWORD = [pscredential]::new('pathodesk_migrator', $migrationSecret).GetNetworkCredential().Password
    python -m alembic upgrade head
    if ($LASTEXITCODE) { throw 'Migration failed' }
    python -m alembic current
    if ($LASTEXITCODE) { throw 'Revision check failed' }
    python -m alembic check
    if ($LASTEXITCODE) { throw 'Schema consistency check failed' }
    python -m pathodesk.db_grants
    if ($LASTEXITCODE) { throw 'Grant provisioning failed' }
} finally {
    Remove-Item Env:PGPASSWORD -ErrorAction SilentlyContinue
    $migrationSecret.Dispose()
}
```

For ordinary startup, use the [Windows launcher procedure](gui.md#everyday-postgresql-startup). It configures the restricted login, schema and timezone, and verifies the local Keycloak realm and mapped users, checks readiness, and starts both servers. Keep the migration-owner session separate from everyday use.

## Engine, sessions and transactions

FastAPI creates one lazy engine per application process in its lifespan. The pool uses pre-ping, a fixed connection search path of the dedicated schema followed by `pg_catalog` and `pg_temp`, and UTC connection timestamps. The application rejects non-loopback hosts, URL options that could override connection settings, administration roles, and the disposable database. Each new database connection verifies the effective identity, database and current schema. SQL parameters are hidden and SQL echo is disabled.

| Environment setting | Default | Purpose |
| --- | --- | --- |
| `PATHODESK_DB_POOL_SIZE` | 5 | Pooled connections per worker |
| `PATHODESK_DB_MAX_OVERFLOW` | 2 | Additional concurrent connections per worker |
| `PATHODESK_DB_POOL_TIMEOUT` | 5 seconds | Time a request waits for the pool |
| `PATHODESK_DB_CONNECT_TIMEOUT` | 5 seconds | PostgreSQL connection establishment |
| `PATHODESK_DB_STATEMENT_TIMEOUT_MS` | 15000 | PostgreSQL statement timeout per connection |

Use `Depends(get_database_session)` in synchronous database handlers or run the entire synchronous unit of work in a worker thread. Every dependency invocation supplies a new SQLAlchemy session and closes it after use. Tests can override the dependency. The engine is disposed at shutdown. Sessions serve short units of work and do not survive an interactive editing session.

Use `with session.begin():` at the service boundary, or `with runtime.transaction() as session:` outside a request. Pass that session or `session.connection()` to the numbering and sealing operations within the same transaction. Return an operation-success response and publish allocated identifiers only after the transaction commits. Lower-level repository calls should never commit independently. Keep database sessions short-lived. After a persistent database operation fails, report the failure without falling back to temporary storage.

Restart the backend after changes to database grants, credentials or runtime connection configuration. This disposes the pool and establishes fresh, verified connections under the new settings.

### PostgreSQL locale for patient-name search

Patient-name search compares lowercased strings. PostgreSQL lowercases the stored name using the column's collation, normally inherited from the database, and Python lowercases the supplied search text. Provision new installations with UTF-8 and Unicode-aware case mapping. The disposable verification uses ICU `de-DE`. The `C` and `POSIX` collations can leave accented uppercase letters unchanged, causing case-insensitive searches to miss matching names. Case-insensitive search preserves diacritics. [PostgreSQL collation support](https://www.postgresql.org/docs/current/collation.html)

Run this read-only check on the PathoDesk database. The case mapping result should be true.

```sql
SELECT current_setting('server_encoding') AS encoding,
       lower(U&'\00C4NA') = U&'\00E4na' AS accented_case_mapping;
```

Changing the locale of an existing installation requires a separately approved database change.

## Readiness and error handling

`GET /api/health/live` reports process availability. `GET /api/health/ready` preserves its `database` field and returns HTTP 200 when PostgreSQL is ready and the authentication settings are configured. It also reports `database_connectivity` as `connected`, `unconfirmed`, or `not_checked`. The original clinical routes still report `clinical_storage: temporary_session`. The separate `persistent_api_storage` field reports whether the persistent API is configured as `postgresql` or `disabled`. `authentication: configured` reports local configuration, while the launcher separately checks provider discovery. Each request independently verifies the current provider session and mapped PathoDesk user. HTTP 503 distinguishes disabled mode, invalid configuration, connection failure, and a connected database with an unsuitable identity, grants, or schema.

Readiness performs catalog inspection in a read-only transaction. It compares all required effective table and column privileges with the same policy used to provision grants. It rejects unexpected privileges such as schema creation, unauthorized deletion, historical modification, truncation, trigger administration, grant options and migration tracking access. It checks every required integrity trigger for its table, target function, event, execution level, deferral and enabled state in normal application sessions. No extra grants are required.

Readiness does not read the contents of `alembic_version`. Confirm that `alembic current` reports `0009_account_credential_state (head)` and check schema drift with `alembic check` under the migrator identity before enabling the application. Startup performs no migration. Readiness does not verify trigger function bodies, exact migration revisions or the entire server security configuration.

Database failures retain an internal category and SQLSTATE where available. Constraint failures map to a generic 409. Connectivity, authentication, timeout, serialization and deadlock failures return a generic 503. Unexpected transaction errors return a generic 500. Public responses must never include raw driver errors, SQL, credentials, or clinical values. Future services may retry an entire serializable or deadlocked transaction with bounded attempts after confirming it did not commit and that the operation is safe to retry. The foundation performs no automatic write retries.

## Local verification

Use the disposable URL `PATHODESK_TEST_DATABASE_URL` for the migration-owner test login. Keep `pathodesk_test_app` restricted and give it a local password and `CONNECT` on `pathodesk_test` to run a real-login verification. Supply its password to the test process as `PATHODESK_TEST_RUNTIME_PASSWORD` through a hidden prompt. Unset the password variables once the command finishes.

```powershell
python -m unittest discover -s tests
```

The test fixtures migrate UUID-named disposable schemas and remove them after testing. Test data is synthetic. The optional maintenance-role check remains separate. The [persistent editor guide](database-persistence.md#step-12-frontend-integration) explains which routes and storage mode the editor uses.

### Verified on local PostgreSQL 19.0

- Provisioned `pathodesk` separately from `pathodesk_test`. Connected as `pathodesk_migrator`, applied `0001_initial`, verified no schema drift and applied the approved application and maintenance grants.
- FastAPI readiness returned HTTP 200 using the real `pathodesk_app` login. Final readiness refinements were verified with the restricted disposable application login on migrated schemas. Tests rejected revoked table and column privileges, excessive schema, table and column privileges, migration tracking access, and missing, disabled or replica-only triggers. Restoring the approved state restored readiness, and the synthetic patient row remained unchanged. No schema, migration or grant policy changes were needed.
- The complete live backend suite passed 103 tests with one skip for optional maintenance-role testing. The direct disposable application login exercised independent sessions, pool reuse, rollback and atomic commit, case and specimen numbering, report-version sealing, rejection of protected changes, incorrect schema handling, pre-ping recovery, and pool disposal. No test schemas remained before or after either suite.
- All 100 browser tests and 10 local narrative tests passed. TypeScript checking and the Vite production build succeeded. PostgreSQL listened only on `127.0.0.1:5432`.
