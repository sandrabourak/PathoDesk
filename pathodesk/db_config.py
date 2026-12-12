"""Opt-in PostgreSQL configuration. Importing the module opens no connection."""

import os
import re
from dataclasses import dataclass, field
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import create_engine
from sqlalchemy.engine import URL, Engine, make_url
from sqlalchemy.exc import ArgumentError


class DatabaseConfigurationError(ValueError):
    """Configuration failure with a message that contains no secret values."""


DEMO_DATABASE = "pathodesk_demo"
DEMO_ROLE = "pathodesk_demo_app"
DEMO_OWNER = "pathodesk_demo_migrator"
DEMO_SCHEMA = "pathodesk_demo"
DEMO_MARKER = "PathoDesk disposable synthetic demo v1"
DEMO_LOCK = 1847653193


def _database_url(raw_url: str | None) -> URL:
    if not raw_url:
        raise DatabaseConfigurationError("Set PATHODESK_DATABASE_URL to a PostgreSQL psycopg URL")
    try:
        url = make_url(raw_url)
    except (ArgumentError, ValueError):
        raise DatabaseConfigurationError("Invalid PATHODESK_DATABASE_URL") from None
    if url.drivername != "postgresql+psycopg":
        raise DatabaseConfigurationError("PATHODESK_DATABASE_URL must use postgresql+psycopg")
    return url


def database_schema(name: str) -> str:
    if (not re.fullmatch(r"[a-z][a-z0-9_]{0,62}", name)
            or name in {"public", "information_schema"} or name.startswith("pg_")):
        raise DatabaseConfigurationError("Choose a dedicated PathoDesk schema name")
    return name


def database_enabled() -> bool:
    enabled = os.environ.get("PATHODESK_DATABASE_ENABLED", "0")
    if enabled not in {"0", "1"}:
        raise DatabaseConfigurationError("PATHODESK_DATABASE_ENABLED must be 0 or 1")
    return enabled == "1"


def _bounded_integer(name: str, default: int, minimum: int, maximum: int) -> int:
    try:
        value = int(os.environ.get(name, str(default)))
    except ValueError:
        value = minimum - 1
    if not minimum <= value <= maximum:
        raise DatabaseConfigurationError(f"{name} must be an integer from {minimum} to {maximum}")
    return value


@dataclass(frozen=True)
class RuntimeDatabaseSettings:
    url: URL = field(repr=False)
    schema: str
    lab_timezone: ZoneInfo
    pool_size: int = 5
    max_overflow: int = 2
    pool_timeout: int = 5
    connect_timeout: int = 5
    statement_timeout_ms: int = 15000

    def __post_init__(self):
        database_schema(self.schema)
        if self.url.drivername != "postgresql+psycopg":
            raise DatabaseConfigurationError("Runtime requires the PostgreSQL psycopg driver")
        if self.url.host not in {"localhost", "127.0.0.1", "::1"}:
            raise DatabaseConfigurationError("Runtime database host must be a loopback address")
        port = self.url.port
        if not self.url.username or not self.url.database or (port is not None and not 1 <= port <= 65535):
            raise DatabaseConfigurationError("Specify a valid runtime database, role and port")
        if self.url.query:
            raise DatabaseConfigurationError("Runtime database URL options are managed by PathoDesk")

    @classmethod
    def from_environment(cls):
        url = _database_url(os.environ.get("PATHODESK_DATABASE_URL"))
        schema = database_schema(os.environ.get("PATHODESK_DATABASE_SCHEMA", "pathodesk"))
        demo = (url.username, url.database, schema) == (DEMO_ROLE, DEMO_DATABASE, DEMO_SCHEMA)
        if not (demo and os.environ.get("PATHODESK_DISPOSABLE_DEMO") == "1") and (
            url.username != "pathodesk_app" or url.database != "pathodesk"
        ):
            raise DatabaseConfigurationError("Use the restricted pathodesk_app role and dedicated pathodesk database")
        return cls(
            url, schema, laboratory_timezone(),
            pool_size=_bounded_integer("PATHODESK_DB_POOL_SIZE", 5, 1, 20),
            max_overflow=_bounded_integer("PATHODESK_DB_MAX_OVERFLOW", 2, 0, 20),
            pool_timeout=_bounded_integer("PATHODESK_DB_POOL_TIMEOUT", 5, 1, 60),
            connect_timeout=_bounded_integer("PATHODESK_DB_CONNECT_TIMEOUT", 5, 2, 60),
            statement_timeout_ms=_bounded_integer("PATHODESK_DB_STATEMENT_TIMEOUT_MS", 15000, 100, 120000),
        )


def create_database_engine(settings: RuntimeDatabaseSettings | None = None) -> Engine:
    """Build the existing administrative engine or a bounded runtime pool."""
    if settings is None:
        return create_engine(_database_url(os.environ.get("PATHODESK_DATABASE_URL")),
                             hide_parameters=True, pool_pre_ping=True)
    # Explicit hostaddr and options prevent libpq environment defaults from
    # redirecting the runtime connection or overriding its search path.
    hostaddr = "127.0.0.1" if settings.url.host == "localhost" else settings.url.host
    return create_engine(
        settings.url, hide_parameters=True, pool_pre_ping=True,
        pool_size=settings.pool_size, max_overflow=settings.max_overflow, pool_timeout=settings.pool_timeout,
        connect_args={
            "hostaddr": hostaddr, "port": settings.url.port or 5432, "connect_timeout": settings.connect_timeout,
            "options": f"-csearch_path={settings.schema},pg_catalog,pg_temp "
                       f"-ctimezone=UTC -cstatement_timeout={settings.statement_timeout_ms}",
        },
    )


def laboratory_timezone() -> ZoneInfo:
    """Require the laboratory's IANA timezone before allocating identifiers."""
    name = os.environ.get("PATHODESK_LAB_TIMEZONE")
    if not name:
        raise DatabaseConfigurationError("Set PATHODESK_LAB_TIMEZONE to the laboratory's IANA timezone")
    try:
        return ZoneInfo(name)
    except (ValueError, ZoneInfoNotFoundError):
        raise DatabaseConfigurationError("Invalid laboratory IANA timezone") from None
