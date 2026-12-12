"""Run only with the dedicated, freshly created disposable demo database."""

import os
from time import time
from unittest import TestCase, skipUnless
from unittest.mock import patch
from uuid import UUID, uuid4

from alembic import command
from fastapi import Request
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, insert, select, text

from auth_fixture import authenticated_fixture
from pathodesk.api import app, library
from pathodesk.authentication import Principal, authenticated
from pathodesk.clinical_archive import archive_templates
from pathodesk.db_config import DEMO_MARKER, DEMO_ROLE, DEMO_SCHEMA, RuntimeDatabaseSettings, laboratory_timezone
from pathodesk.db_grants import grant_database_access
from pathodesk.db_models import Role, User, UserRole
from pathodesk.demo_maintenance import maintain, matching_url, search_path
from pathodesk.permissions import PERMISSIONS
from pathodesk.synthetic_dataset import DATASET_ACTOR_USERNAME, GROSS_TEMPLATE


@skipUnless(os.environ.get("PATHODESK_TEST_DEMO_OWNER_URL"), "Requires a fresh disposable demo PostgreSQL database")
class DemoMaintenanceTests(TestCase):
    def test_demo_requires_marker_and_review_then_keeps_history_and_archives(self):
        from test_database_schema import PostgreSQLSchemaTests
        owner_url = os.environ["PATHODESK_TEST_DEMO_OWNER_URL"]
        runtime_url = os.environ["PATHODESK_TEST_DEMO_RUNTIME_URL"]
        owner = create_engine(matching_url(owner_url, "pathodesk_demo_migrator"), hide_parameters=True)
        self.addCleanup(owner.dispose)
        actor = uuid4()
        with owner.begin() as connection:
            marker = connection.scalar(text("SELECT shobj_description(oid, 'pg_database') "
                                            "FROM pg_database WHERE datname=current_database()"))
            self.assertEqual(marker, DEMO_MARKER)
            self.assertIsNone(connection.scalar(text("SELECT to_regnamespace('pathodesk_demo')")))
            command.upgrade(PostgreSQLSchemaTests.config(connection, DEMO_SCHEMA), "head")
            search_path(connection, DEMO_SCHEMA)
            grant_database_access(connection, schema=DEMO_SCHEMA, application_role=DEMO_ROLE)
            connection.execute(insert(User).values(id=actor, username="demo-owner", first_name="Synthetic",
                last_name="Owner", is_active=True, synthetic_access=True, oidc_issuer="http://127.0.0.1/realms/pathodesk-demo",
                oidc_subject=str(actor)))
            connection.execute(insert(User).values(username=DATASET_ACTOR_USERNAME, first_name="Synthetic",
                last_name="Generator", is_active=True))
            superadmin = connection.scalar(select(Role.id).where(Role.name == "Development Superadmin"))
            connection.execute(insert(UserRole).values(user_id=actor, role_id=superadmin))
            archive_templates(connection, {GROSS_TEMPLATE: library[GROSS_TEMPLATE]})

        def principal(request: Request):
            request.state.auth_time = time()
            return Principal(actor, "Synthetic Owner", ("Development Superadmin",), PERMISSIONS)

        environment = {
            "PATHODESK_DATABASE_URL": owner_url,
            "PATHODESK_DATABASE_ENABLED": "1",
            "PATHODESK_DISPOSABLE_DEMO": "1",
            "PATHODESK_DEMO_EXPERIMENTAL_TEMPLATES": GROSS_TEMPLATE,
            "PATHODESK_LAB_TIMEZONE": "Europe/Berlin",
        }
        with (
            patch.dict(os.environ, environment),
            authenticated_fixture(actor),
            patch.dict(app.dependency_overrides, {authenticated: principal}),
            patch("pathodesk.api_database.RuntimeDatabaseSettings.from_environment", return_value=
                  RuntimeDatabaseSettings(matching_url(runtime_url, DEMO_ROLE), DEMO_SCHEMA, laboratory_timezone())),
            TestClient(app) as client,
        ):
            base = "/api/administration/demo"
            self.assertEqual(client.get(base + "/impact").status_code, 200)
            self.assertEqual(client.put(base + "/templates/" + GROSS_TEMPLATE, json={"enabled": False}).status_code, 204)
            self.assertEqual(client.get("/api/templates/" + GROSS_TEMPLATE).status_code, 404)
            self.assertEqual(client.put(base + "/templates/a-different-template", json={"enabled": False}).status_code, 404)

            def approve(operation):
                preview = client.get(base + "/impact").json()
                response = client.post(base + "/approvals", json={
                    "operation": operation, "fingerprint": preview["fingerprint"], "confirmation": "pathodesk_demo",
                })
                self.assertEqual(response.status_code, 200, response.text)
                return UUID(response.json()["approval_id"])

            self.assertEqual(client.post(base + "/approvals", json={
                "operation": "reset", "fingerprint": "wrong", "confirmation": "pathodesk_demo",
            }).status_code, 409)
            self.assertEqual(client.post(base + "/approvals", json={
                "operation": "reset", "fingerprint": "wrong", "confirmation": "pathodesk",
            }).status_code, 422)
            load = approve("load")
            with owner.begin() as writer:
                from pathodesk.db_config import DEMO_LOCK
                writer.execute(text("SELECT pg_advisory_xact_lock_shared(:key)"), {"key": DEMO_LOCK})
                with self.assertRaisesRegex(ValueError, "Demo is busy"):
                    maintain(load, runtime_url)
            retained_empty = maintain(load, runtime_url)
            counts = client.get(base + "/impact").json()["counts"]
            self.assertEqual((counts["patients"], counts["cases"]), (8, 12))
            self.assertEqual(client.get("/api/templates/" + GROSS_TEMPLATE).status_code, 404)
            reset = approve("reset")
            retained_loaded = maintain(reset, runtime_url)
            self.assertEqual(client.get(base + "/impact").json()["counts"]["cases"], 12)
            remove = approve("remove")
            maintain(remove, runtime_url)
            self.assertEqual(client.get(base + "/impact").json()["counts"]["cases"], 0)

            with owner.begin() as connection:
                self.assertEqual(connection.scalar(text(f"SELECT count(*) FROM {retained_loaded}.cases")), 12)
                self.assertEqual(connection.scalar(text(f"SELECT count(*) FROM {retained_empty}.cases")), 0)
                self.assertEqual(connection.scalar(text("SELECT count(*) FROM pathodesk_demo.template_versions")), 1)
                self.assertEqual(connection.scalar(text("SELECT count(*) FROM pathodesk_demo.users")), 2)
                self.assertFalse(connection.scalar(text("SELECT has_schema_privilege(:role, :schema, 'USAGE')"),
                                                   {"role": DEMO_ROLE, "schema": retained_loaded}))
                self.assertFalse(connection.scalar(text("SELECT has_table_privilege(:role, :table, 'SELECT')"),
                                                   {"role": DEMO_ROLE, "table": f"{retained_loaded}.cases"}))
