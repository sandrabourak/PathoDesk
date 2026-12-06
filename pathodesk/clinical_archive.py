"""Administrative import of exact expanded template definitions."""

import hashlib
import json
import os

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from . import db_models as db
from .db_config import create_database_engine, database_schema
from .templates import load_templates


def archive_templates(connection, templates):
    template = db.Template.__table__
    version = db.TemplateVersion.__table__
    for definition in templates.values():
        payload = definition.model_dump(mode="json")
        serialized = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        digest = hashlib.sha256(serialized.encode("utf-8")).hexdigest()
        identity = connection.scalar(
            insert(template).values(template_key=definition.id, is_active=True)
            .on_conflict_do_nothing(index_elements=[template.c.template_key]).returning(template.c.id)
        )
        if identity is None:
            identity = connection.scalar(select(template.c.id).where(template.c.template_key == definition.id))
        inserted = connection.scalar(insert(version).values(
            template_id=identity, version=definition.version, label=definition.label, section=definition.section,
            definition=payload, content_hash=digest, source=definition.source,
            clinical_review_status=definition.clinical_review_status, licensing=definition.licensing,
        ).on_conflict_do_nothing(index_elements=[version.c.template_id, version.c.version]).returning(version.c.id))
        if inserted is None:
            existing = connection.scalar(select(version.c.content_hash).where(
                version.c.template_id == identity, version.c.version == definition.version,
            ))
            if existing != digest:
                raise ValueError(f"Archive conflict for template {definition.id} version {definition.version}")


def main():
    schema = database_schema(os.environ.get("PATHODESK_DATABASE_SCHEMA", "pathodesk"))
    engine = create_database_engine()
    try:
        with engine.begin() as connection:
            quoted = connection.dialect.identifier_preparer.quote_identifier(schema)
            connection.execute(select(func.set_config("search_path", f"{quoted}, pg_catalog, pg_temp", True)))
            archive_templates(connection, load_templates())
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
