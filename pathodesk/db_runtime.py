"""Synchronous PostgreSQL sessions and explicit transaction boundaries."""

from contextlib import contextmanager
from enum import StrEnum

from sqlalchemy import event, text
from sqlalchemy.exc import DBAPIError, SQLAlchemyError, TimeoutError
from sqlalchemy.orm import sessionmaker

from .db_config import DEMO_DATABASE, DEMO_LOCK, DEMO_MARKER, DEMO_ROLE, DEMO_SCHEMA, RuntimeDatabaseSettings, create_database_engine
from .db_grants import (
    APPLICATION_COLUMN_UPDATES, APPLICATION_SEQUENCE_GRANTS, APPLICATION_TABLE_GRANTS, PRIVILEGED_ROLE_NAMES,
)
from .db_integrity import integrity_triggers


_TABLE_PRIVILEGES = ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE", "REFERENCES", "TRIGGER")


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
        if settings.url.database == DEMO_DATABASE and settings.schema == DEMO_SCHEMA:
            event.listen(self.engine, "begin", self._demo_access)

    @staticmethod
    def _demo_access(connection):
        if connection.get_execution_options().get("pathodesk_read_only"):
            connection.exec_driver_sql("SET TRANSACTION READ ONLY")
        marked = connection.scalar(text("SELECT shobj_description(oid, 'pg_database') = :marker "
                                        "FROM pg_database WHERE datname = current_database()"), {"marker": DEMO_MARKER})
        if not marked:
            raise DatabaseFailure(DatabaseProblem.IDENTITY)
        connection.execute(text("SELECT pg_advisory_xact_lock_shared(:key)"), {"key": DEMO_LOCK})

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
        if database == DEMO_DATABASE and login != DEMO_ROLE:
            raise DatabaseFailure(DatabaseProblem.IDENTITY)

    @contextmanager
    def session(self, *, read_only=False):
        """One unit of work. Closing the session rolls back uncommitted changes."""
        try:
            with self._sessions() as session:
                if read_only:
                    if self.settings.url.database == DEMO_DATABASE and self.settings.schema == DEMO_SCHEMA:
                        session.connection(execution_options={"pathodesk_read_only": True})
                    else:
                        session.execute(text("SET TRANSACTION READ ONLY"))
                yield session
        except SQLAlchemyError as error:
            raise _failure(error) from None

    @contextmanager
    def transaction(self):
        """Commit on success, roll back on failure. Publish results after exit."""
        with self.session() as session, session.begin():
            yield session

    def verify_ready(self) -> None:
        with self.session(read_only=True) as session:
            schema = self.settings.schema
            if not _privileges_match(session, schema) or not _triggers_match(session, schema):
                raise DatabaseFailure(DatabaseProblem.SCHEMA)

    def close(self) -> None:
        self.engine.dispose()


def _privileges_match(session, schema: str, role: str | None = None) -> bool:
    parameters = {"schema": schema, "role": role}
    safe_role = session.scalar(text("""
        SELECT has_schema_privilege(COALESCE(CAST(:role AS name), current_user), n.oid, 'USAGE')
               AND NOT has_schema_privilege(COALESCE(CAST(:role AS name), current_user), n.oid, 'USAGE WITH GRANT OPTION')
               AND NOT has_schema_privilege(COALESCE(CAST(:role AS name), current_user), n.oid, 'CREATE')
               AND NOT has_database_privilege(COALESCE(CAST(:role AS name), current_user), d.oid, 'CREATE')
               AND NOT pg_has_role(COALESCE(CAST(:role AS name), current_user), n.nspowner, 'MEMBER')
               AND NOT pg_has_role(COALESCE(CAST(:role AS name), current_user), d.datdba, 'MEMBER')
               AND NOT EXISTS (
                   SELECT 1 FROM pg_roles r
                   WHERE (r.rolsuper OR r.rolcreatedb OR r.rolcreaterole OR r.rolreplication
                          OR r.rolbypassrls OR r.rolname = ANY(:privileged_roles))
                     AND pg_has_role(COALESCE(CAST(:role AS name), current_user), r.oid, 'MEMBER')
               )
               AND NOT EXISTS (
                   SELECT 1 FROM pg_proc p WHERE p.pronamespace = n.oid
                   AND (has_function_privilege(COALESCE(CAST(:role AS name), current_user), p.oid, 'EXECUTE') OR pg_has_role(COALESCE(CAST(:role AS name), current_user), p.proowner, 'MEMBER'))
               )
        FROM pg_namespace n CROSS JOIN pg_database d
        WHERE n.nspname = :schema AND d.datname = current_database()
    """), {**parameters, "privileged_roles": list(PRIVILEGED_ROLE_NAMES)})
    if not safe_role:
        return False

    version = session.connection().dialect.server_version_info
    table_modes = (*_TABLE_PRIVILEGES, "MAINTAIN") if version >= (17,) else _TABLE_PRIVILEGES
    relations = session.execute(text("""
        SELECT c.relname, c.relkind,
               ARRAY(SELECT mode FROM unnest(CAST(:table_modes AS text[])) AS mode
                     WHERE has_table_privilege(COALESCE(CAST(:role AS name), current_user), c.oid, mode)),
               ARRAY(SELECT mode || ':' || a.attname
                     FROM pg_attribute a CROSS JOIN unnest(ARRAY['SELECT','INSERT','UPDATE','REFERENCES']) AS mode
                     WHERE a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped
                       AND NOT has_table_privilege(COALESCE(CAST(:role AS name), current_user), c.oid, mode)
                       AND has_column_privilege(COALESCE(CAST(:role AS name), current_user), c.oid, a.attnum, mode)),
               pg_has_role(COALESCE(CAST(:role AS name), current_user), c.relowner, 'MEMBER')
               OR EXISTS (SELECT 1 FROM unnest(CAST(:table_modes AS text[])) AS mode
                          WHERE has_table_privilege(COALESCE(CAST(:role AS name), current_user), c.oid, mode || ' WITH GRANT OPTION'))
               OR EXISTS (SELECT 1 FROM unnest(ARRAY['SELECT','INSERT','UPDATE','REFERENCES']) AS mode
                          WHERE has_any_column_privilege(COALESCE(CAST(:role AS name), current_user), c.oid, mode || ' WITH GRANT OPTION'))
        FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = :schema AND c.relkind IN ('r', 'p', 'v', 'm', 'f')
    """), {**parameters, "table_modes": list(table_modes)})
    found = set()
    for name, kind, table_modes_found, column_modes_found, elevated in relations:
        if kind == "r":
            found.add(name)
        expected = {mode for mode, tables in APPLICATION_TABLE_GRANTS.items() if name in tables}
        expected_columns = {f"UPDATE:{column}" for column in APPLICATION_COLUMN_UPDATES.get(name, ())}
        if elevated or set(table_modes_found) != expected or set(column_modes_found) != expected_columns:
            return False
    sequences = session.execute(text("""
        SELECT c.relname, has_sequence_privilege(COALESCE(CAST(:role AS name), current_user), c.oid, 'USAGE'),
               has_sequence_privilege(COALESCE(CAST(:role AS name), current_user), c.oid, 'SELECT') OR has_sequence_privilege(COALESCE(CAST(:role AS name), current_user), c.oid, 'UPDATE')
               OR has_sequence_privilege(COALESCE(CAST(:role AS name), current_user), c.oid, 'USAGE WITH GRANT OPTION') OR pg_has_role(COALESCE(CAST(:role AS name), current_user), c.relowner, 'MEMBER')
        FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = :schema AND c.relkind = 'S'
    """), parameters)
    expected_sequences = set(APPLICATION_SEQUENCE_GRANTS)
    granted_sequences = set()
    for name, allowed, elevated in sequences:
        if elevated:
            return False
        if allowed:
            granted_sequences.add(name)
    return set(APPLICATION_TABLE_GRANTS["SELECT"]) <= found and granted_sequences == expected_sequences


def _triggers_match(session, schema: str) -> bool:
    installed = set(session.execute(text("""
        SELECT c.relname, t.tgname, p.proname, t.tgtype, t.tgdeferrable, t.tginitdeferred
        FROM pg_trigger t JOIN pg_class c ON c.oid = t.tgrelid
        JOIN pg_namespace n ON n.oid = c.relnamespace
        JOIN pg_proc p ON p.oid = t.tgfoid
        WHERE n.nspname = :schema AND p.pronamespace = n.oid
          AND NOT t.tgisinternal AND t.tgenabled IN ('O', 'A')
    """), {"schema": schema}))
    return all(
        (spec.table, spec.name, spec.function, spec.catalog_type, spec.deferred, spec.deferred) in installed
        for spec in integrity_triggers()
    )
