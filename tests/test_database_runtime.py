import os
import subprocess
import sys
from contextlib import contextmanager
from unittest import TestCase
from unittest.mock import patch

from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from psycopg import errors
from sqlalchemy.exc import DBAPIError, TimeoutError

from auth_fixture import authenticated_fixture
from pathodesk.api import app
from pathodesk.api_database import database_error, database_lifespan, get_database_session
from pathodesk.db_config import DatabaseConfigurationError, RuntimeDatabaseSettings
from pathodesk.db_runtime import DatabaseFailure, DatabaseProblem, _failure


LOCAL_URL = "postgresql+psycopg://pathodesk_app@127.0.0.1:5432/pathodesk"
SETTINGS = {
    "PATHODESK_DATABASE_URL": LOCAL_URL,
    "PATHODESK_LAB_TIMEZONE": "Europe/Berlin",
    "PATHODESK_DATABASE_ENABLED": "1",
}


class RuntimeConfigurationTests(TestCase):
    def test_validate_runtime_configuration(self):
        with patch.dict(os.environ, SETTINGS, clear=True):
            settings = RuntimeDatabaseSettings.from_environment()
            self.assertEqual(settings.lab_timezone.key, "Europe/Berlin")
            self.assertEqual(settings.schema, "pathodesk")
            for key, value in (
                ("PATHODESK_DATABASE_URL", ""),
                ("PATHODESK_DATABASE_URL", "invalid"),
                ("PATHODESK_DATABASE_URL", "postgresql://pathodesk_app@localhost/pathodesk"),
                ("PATHODESK_DATABASE_URL", LOCAL_URL.replace("127.0.0.1", "example.org")),
                ("PATHODESK_DATABASE_URL", LOCAL_URL.replace("5432", "0")),
                ("PATHODESK_DATABASE_URL", LOCAL_URL.replace("pathodesk_app", "postgres")),
                ("PATHODESK_DATABASE_URL", LOCAL_URL.replace("/pathodesk", "/pathodesk_test")),
                ("PATHODESK_DATABASE_URL", LOCAL_URL + "?hostaddr=198.51.100.1"),
                ("PATHODESK_DATABASE_SCHEMA", "public"),
                ("PATHODESK_DATABASE_SCHEMA", "pathodesk,public"),
                ("PATHODESK_LAB_TIMEZONE", "Invalid/Zone"),
                ("PATHODESK_DB_POOL_SIZE", "0"),
            ):
                with self.subTest(key=key, value=value), patch.dict(os.environ, {key: value}):
                    with self.assertRaises(DatabaseConfigurationError):
                        RuntimeDatabaseSettings.from_environment()

    def test_import_never_builds_a_database_engine(self):
        script = """
from unittest.mock import patch
with patch('sqlalchemy.create_engine', side_effect=AssertionError('unexpected engine')):
    import pathodesk.api
"""
        result = subprocess.run([sys.executable, "-c", script], env=os.environ | SETTINGS, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr.decode(errors="replace"))

    def test_public_status_and_disabled_configuration(self):
        for enabled, database_url, expected in (
            ("0", "", "disabled"), ("1", "", "configuration"), ("invalid", LOCAL_URL, "configuration"),
        ):
            with self.subTest(expected=expected), patch.dict(os.environ, SETTINGS | {
                "PATHODESK_DATABASE_ENABLED": enabled, "PATHODESK_DATABASE_URL": database_url,
            }), TestClient(app) as client:
                self.assertEqual(client.get("/api/health/live").json(), {"status": "available"})
                ready = client.get("/api/health/ready")
                self.assertEqual(ready.status_code, 503)
                self.assertEqual(ready.json(), {
                    "database": expected,
                    "database_connectivity": "not_checked",
                    "clinical_storage": "temporary_session",
                    "persistent_api_storage": "disabled", "authentication": "unavailable",
                })
                self.assertEqual(client.get("/api/specimen-names").status_code, 503)

    def test_dependency_can_be_overridden_without_falling_back(self):
        test_app = FastAPI(lifespan=database_lifespan)
        test_app.add_exception_handler(DatabaseFailure, database_error)

        @test_app.get("/")
        def dependency_endpoint(session=Depends(get_database_session)):
            return {"session": session}

        with patch.dict(os.environ, SETTINGS | {"PATHODESK_DATABASE_URL": ""}), TestClient(test_app) as client:
            response = client.get("/")
            self.assertEqual((response.status_code, response.json()), (503, {"detail": "Database operation unavailable."}))
            test_app.dependency_overrides[get_database_session] = lambda: "test override"
            self.assertEqual(client.get("/").json(), {"session": "test override"})

    def test_database_outage_has_a_safe_response_and_can_recover(self):
        with patch.dict(os.environ, SETTINGS), patch(
            "pathodesk.db_runtime.DatabaseRuntime.verify_ready",
            side_effect=(DatabaseFailure(DatabaseProblem.AUTHENTICATION), None),
        ), TestClient(app) as client:
            response = client.get("/api/health/ready")
            self.assertEqual((response.status_code, response.json()), (503, {
                "database": "unavailable", "database_connectivity": "unconfirmed",
                "clinical_storage": "temporary_session",
                "persistent_api_storage": "disabled", "authentication": "unavailable",
            }))
            self.assertEqual(client.get("/api/health/ready").json(), {
                "database": "ready", "database_connectivity": "connected",
                "clinical_storage": "temporary_session",
                "persistent_api_storage": "disabled", "authentication": "unavailable",
            })

    def test_persistent_endpoint_does_not_fall_back_to_the_session_api(self):
        with authenticated_fixture(), patch.dict(os.environ, {"PATHODESK_DATABASE_ENABLED": "0"}), TestClient(
            app, client=("127.0.0.1", 50000),
        ) as client:
            response = client.get("/api/persistent/patients")
            self.assertEqual((response.status_code, response.json()), (503, {"detail": "Database operation unavailable."}))
            self.assertEqual(client.get("/api/patients").status_code, 200)

    def test_request_sessions_are_independent_and_cleaned_up(self):
        sessions = []
        closed = []

        class FakeRuntime:
            @contextmanager
            def session(self):
                local_session = object()
                sessions.append(local_session)
                try:
                    yield local_session
                finally:
                    closed.append(local_session)

            def close(self):
                pass

        test_app = FastAPI(lifespan=database_lifespan)
        test_app.add_exception_handler(DatabaseFailure, database_error)

        @test_app.get("/")
        def dependency_endpoint(fail: bool = False, session=Depends(get_database_session)):
            self.assertIs(session, sessions[-1])
            if fail:
                raise DatabaseFailure(DatabaseProblem.INTEGRITY)
            return {"success": True}

        with patch.dict(os.environ, SETTINGS), patch("pathodesk.api_database.DatabaseRuntime", return_value=FakeRuntime()), TestClient(test_app) as client:
            self.assertEqual(client.get("/").status_code, 200)
            self.assertEqual(client.get("/?fail=true").status_code, 409)
        self.assertEqual(len(sessions), 2)
        self.assertIsNot(sessions[0], sessions[1])
        self.assertEqual(sessions, closed)

    def test_sensitive_driver_errors_are_classified_without_details(self):
        for driver_error, category in (
            (errors.InvalidPassword("private password"), DatabaseProblem.AUTHENTICATION),
            (errors.UniqueViolation("private clinical value"), DatabaseProblem.INTEGRITY),
            (errors.SerializationFailure("private row"), DatabaseProblem.SERIALIZATION),
            (errors.DeadlockDetected("private SQL"), DatabaseProblem.DEADLOCK),
            (errors.QueryCanceled("private command"), DatabaseProblem.TIMEOUT),
            (errors.ConnectionFailure("private address"), DatabaseProblem.UNAVAILABLE),
            (errors.SyntaxError("private SQL"), DatabaseProblem.TRANSACTION),
        ):
            failure = _failure(DBAPIError("private statement", {"data": "private row"}, driver_error))
            self.assertEqual(failure.problem, category)
            self.assertNotIn("private", str(failure))
        self.assertEqual(_failure(TimeoutError("private detail")).problem, DatabaseProblem.TIMEOUT)
