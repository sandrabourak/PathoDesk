"""Synchronous PostgreSQL sessions and explicit transaction boundaries."""

from contextlib import contextmanager
from enum import StrEnum

from sqlalchemy import event, text
from sqlalchemy.exc import DBAPIError, SQLAlchemyError, TimeoutError
from sqlalchemy.orm import sessionmaker

from .db_config import RuntimeDatabaseSettings, create_database_engine
from .db_models import Base


class DatabaseProblem(StrEnum):
    DISABLED = "disabled"
    CONFIGURATION = "configuration"
    UNAVAILABLE = "unavailable"
    TIMEOUT = "timeout"
    AUTHENTICATION = "authentication"
    IDENTITY = "identity"
    SCHEMA = "schema"
    INTEGRITY = "integrity"
    SERIALIZATION = "serialization"
    DEADLOCK = "deadlock"
    TRANSACTION = "transaction"


class DatabaseFailure(RuntimeError):
    def __init__(self, problem: DatabaseProblem, *, sqlstate: str | None = None):
        super().__init__(problem.value)
        self.problem = problem
        self.sqlstate = sqlstate


def _failure(error: SQLAlchemyError) -> DatabaseFailure:
    original = error.orig if isinstance(error, DBAPIError) else None
    sqlstate = getattr(original, "sqlstate", None) or ""
    if sqlstate == "40001":
        problem = DatabaseProblem.SERIALIZATION
    elif sqlstate == "40P01":
        problem = DatabaseProblem.DEADLOCK
    elif sqlstate.startswith("23"):
        problem = DatabaseProblem.INTEGRITY
    elif isinstance(error, TimeoutError) or sqlstate in {"57014", "55P03"}:
        problem = DatabaseProblem.TIMEOUT
    elif sqlstate.startswith("28"):
        problem = DatabaseProblem.AUTHENTICATION
    elif isinstance(error, DBAPIError) and (not sqlstate or sqlstate.startswith("08") or sqlstate in {"57P01", "57P02", "57P03"}):
        # libpq can report failed connection attempts without a SQLSTATE.
        # Inspect the driver message here only, without returning or logging it.
        driver_message = str(original).casefold()
        if any(marker in driver_message for marker in ("authentication failed", "no password supplied", "no pg_hba.conf entry")):
            problem = DatabaseProblem.AUTHENTICATION
        elif "timeout" in driver_message or "timed out" in driver_message:
            problem = DatabaseProblem.TIMEOUT
        else:
            problem = DatabaseProblem.UNAVAILABLE
    else:
        problem = DatabaseProblem.TRANSACTION
    return DatabaseFailure(problem, sqlstate=sqlstate or None)


class DatabaseRuntime:
    def __init__(self, settings: RuntimeDatabaseSettings):
        self.settings = settings
        self.engine = create_database_engine(settings)
        self._sessions = sessionmaker(self.engine, expire_on_commit=False, close_resets_only=False)
        event.listen(self.engine, "connect", self._verify_connection)

    def _verify_connection(self, dbapi_connection, _):
        with dbapi_connection.cursor() as cursor:
            cursor.execute("""
                SELECT current_database(), session_user, current_user, current_schema(),
                       NOT (r.rolsuper OR r.rolcreatedb OR r.rolcreaterole OR r.rolreplication OR r.rolbypassrls)
                           AND NOT has_database_privilege(current_user, current_database(), 'CREATE')
                           AND NOT pg_has_role(r.oid, d.datdba, 'MEMBER')
                           AND NOT pg_has_role(r.oid, n.nspowner, 'MEMBER'),
                       has_schema_privilege(current_user, current_schema(), 'CREATE')
                FROM pg_roles r
                JOIN pg_database d ON d.datname = current_database()
                LEFT JOIN pg_namespace n ON n.nspname = current_schema()
                WHERE r.rolname = current_user
            """)
            database, login, role, schema, restricted, can_create = cursor.fetchone()
        dbapi_connection.rollback()
        if schema != self.settings.schema:
            raise DatabaseFailure(DatabaseProblem.SCHEMA)
        if (database != self.settings.url.database or login != self.settings.url.username
                or role != login or not restricted or can_create):
            raise DatabaseFailure(DatabaseProblem.IDENTITY)

    @contextmanager
    def session(self):
        """One unit of work. Closing the session rolls back uncommitted changes."""
        try:
            with self._sessions() as session:
                yield session
        except SQLAlchemyError as error:
            raise _failure(error) from None

    @contextmanager
    def transaction(self):
        """Commit on success, roll back on failure. Publish results after exit."""
        with self.session() as session, session.begin():
            yield session

    def verify_ready(self) -> None:
        with self.session() as session:
            schema = self.settings.schema
            privileges = {
                name: (readable, writable)
                for name, readable, writable in session.execute(text("""
                SELECT c.relname, has_table_privilege(c.oid, 'SELECT'),
                       CASE c.relname
                           WHEN 'patients' THEN has_table_privilege(c.oid, 'INSERT')
                           WHEN 'report_drafts' THEN has_table_privilege(c.oid, 'UPDATE')
                           WHEN 'report_versions' THEN has_column_privilege(c.oid, 'sealed_at', 'UPDATE')
                           ELSE true
                       END
                FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
                WHERE n.nspname = :schema AND c.relkind = 'r'
                """), {"schema": schema})
            }
            if (not all(all(privileges.get(name, (False, False))) for name in Base.metadata.tables)
                    or privileges.get("alembic_version", (False, False))[0]):
                raise DatabaseFailure(DatabaseProblem.SCHEMA)
            protection_exists = session.scalar(text("""
                SELECT count(*) = 3
                FROM pg_trigger t JOIN pg_class c ON c.oid = t.tgrelid
                JOIN pg_namespace n ON n.oid = c.relnamespace
                WHERE n.nspname = :schema AND t.tgenabled IN ('O', 'A')
                  AND (c.relname, t.tgname) IN (
                    ('report_versions', 'pathodesk_version_requires_seal'),
                    ('specimen_findings', 'pathodesk_add_findings'),
                    ('accession_counters', 'pathodesk_monotonic_counter')
                  )
            """), {"schema": schema})
            if not protection_exists:
                raise DatabaseFailure(DatabaseProblem.SCHEMA)

    def close(self) -> None:
        self.engine.dispose()
