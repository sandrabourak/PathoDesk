"""Print revision metadata for the dedicated local development database."""

import json
import os
from pathlib import Path
import sys

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import text

from pathodesk.db_config import create_database_engine


def inspect_migration():
    url = "postgresql+psycopg://pathodesk_migrator@127.0.0.1:5432/pathodesk"
    if os.environ.get("PATHODESK_DATABASE_URL") != url or os.environ.get("PATHODESK_DATABASE_SCHEMA") != "pathodesk":
        raise ValueError("Unexpected migration connection configuration.")
    root = Path(__file__).resolve().parents[1]
    scripts = ScriptDirectory.from_config(Config(str(root / "alembic.ini")))
    if len(scripts.get_heads()) != 1:
        raise ValueError("The repository must have exactly one Alembic head.")
    head = scripts.get_current_head()
    engine = create_database_engine()
    try:
        with engine.connect() as connection:
            connection.execute(text("SET TRANSACTION READ ONLY"))
            valid = connection.scalar(text("""
                SELECT current_database() = 'pathodesk' AND current_user = 'pathodesk_migrator'
                    AND inet_server_addr() = inet '127.0.0.1' AND inet_server_port() = 5432
                    AND EXISTS (SELECT 1 FROM pg_namespace WHERE nspname = 'pathodesk'
                                AND pg_get_userbyid(nspowner) = current_user)
            """))
            if not valid:
                raise ValueError("Unexpected database, login, server address or schema ownership.")
            if connection.scalar(text("SELECT to_regclass('pathodesk.alembic_version')")) is None:
                raise ValueError("No Alembic tracking table in the pathodesk schema. Use initial provisioning.")
            revisions = connection.scalars(text("SELECT version_num FROM pathodesk.alembic_version")).all()
    finally:
        engine.dispose()
    if len(revisions) != 1:
        raise ValueError("The database must have exactly one recorded Alembic revision.")
    current = revisions[0]
    if current not in {revision.revision for revision in scripts.walk_revisions()}:
        raise ValueError("The database revision is unknown to this checkout.")
    if current != head:
        for revision in scripts.iterate_revisions(head, current):
            action = getattr(revision.module, "manual_provisioning", None)
            if action:
                raise ValueError(f"Migration {revision.revision} requires operator action. {action}")
    return {"current": current, "head": head}


if __name__ == "__main__":
    try:
        print(json.dumps(inspect_migration()))
    except ValueError as error:
        print(json.dumps({"error": str(error)}))
        sys.exit(1)
    except Exception:
        print(json.dumps({"error": "Could not verify the local migration revision and database identity."}))
        sys.exit(1)
