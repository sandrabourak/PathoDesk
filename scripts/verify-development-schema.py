"""Compare the development schema to Alembic metadata without running DDL."""

import os
from pathlib import Path
import sys

from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import text
from sqlalchemy.engine import make_url

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
from pathodesk.db_config import create_database_engine
from pathodesk.db_models import Base


def main():
    url = make_url(os.environ.get("PATHODESK_DATABASE_URL", ""))
    if (url.host, url.database, url.username) != ("127.0.0.1", "pathodesk", "pathodesk_migrator"):
        raise SystemExit("Use the local development migration owner for this read-only check.")
    engine = create_database_engine()
    try:
        with engine.begin() as connection:
            connection.execute(text("SET TRANSACTION READ ONLY"))
            connection.execute(text("SET LOCAL search_path TO pathodesk, pg_catalog, pg_temp"))
            connection.dialect.default_schema_name = "pathodesk"
            context = MigrationContext.configure(connection, opts={
                "version_table_schema": "pathodesk", "compare_server_default": True,
                "include_name": lambda name, kind, _: kind != "table" or name != "alembic_version",
            })
            head = ScriptDirectory.from_config(Config(str(root / "alembic.ini"))).get_current_head()
            revision = context.get_current_revision()
            changes = compare_metadata(context, Base.metadata)
            if revision != head or changes:
                raise SystemExit(f"Schema verification failed. Actual revision {revision}, expected {head}, differences {len(changes)}.")
            print(f"Development Alembic head {head}. No autogenerate drift.")
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
