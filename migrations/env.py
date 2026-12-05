"""Explicit PostgreSQL migrations with credentials supplied by the environment."""

import os
import re

from alembic import context
from sqlalchemy import func, select
from sqlalchemy.schema import CreateSchema

from pathodesk.db_config import create_database_engine
from pathodesk.db_models import Base


def include_name(name, type_, parent_names):
    # PostgreSQL reflects the selected default schema as unqualified, while
    # Alembic's explicitly scoped version table has a schema in its own metadata.
    return type_ != "table" or name != "alembic_version"


def migrate(connection):
    schema = context.config.attributes.get("schema", os.environ.get("PATHODESK_DATABASE_SCHEMA", "pathodesk"))
    if not re.fullmatch(r"[a-z][a-z0-9_]{0,62}", schema) or schema in {"public", "information_schema"} or schema.startswith("pg_"):
        raise ValueError("Choose a dedicated PathoDesk schema name")
    if connection.dialect.name != "postgresql":
        raise ValueError("PathoDesk migrations require PostgreSQL")
    quoted = connection.dialect.identifier_preparer.quote_identifier(schema)
    original_schema = connection.dialect.default_schema_name
    try:
        # Compare unqualified metadata against the selected schema.
        connection.dialect.default_schema_name = schema
        context.configure(
            connection=connection, target_metadata=Base.metadata,
            version_table_schema=schema, compare_server_default=True, include_name=include_name,
        )
        with context.begin_transaction():
            connection.execute(CreateSchema(schema, if_not_exists=True))
            connection.execute(select(func.set_config("search_path", f"{quoted}, pg_catalog, pg_temp", True)))
            context.run_migrations()
    finally:
        connection.dialect.default_schema_name = original_schema


if context.is_offline_mode():
    raise RuntimeError("Run PathoDesk migrations online against PostgreSQL")

provided_connection = context.config.attributes.get("connection")
if provided_connection is not None:
    migrate(provided_connection)
else:
    engine = create_database_engine()
    try:
        with engine.connect() as connection:
            migrate(connection)
    finally:
        engine.dispose()
