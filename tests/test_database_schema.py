import json
import os
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from threading import Barrier
from unittest import TestCase, skipUnless
from unittest.mock import patch
from uuid import uuid4
from zoneinfo import ZoneInfo

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, insert, inspect, select, text, update
from sqlalchemy.dialects import postgresql
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import configure_mappers
from sqlalchemy.schema import CreateIndex, CreateTable, DropSchema

from pathodesk.api import app
from pathodesk.db_config import RuntimeDatabaseSettings, create_database_engine, laboratory_timezone
from pathodesk.db_grants import grant_database_access
from pathodesk.db_integrity import current_issued_version
from pathodesk.db_models import Base
from pathodesk.db_numbering import insert_numbered_case, insert_numbered_specimen
from pathodesk.db_runtime import DatabaseFailure, DatabaseProblem, DatabaseRuntime
from pathodesk.drafts import ReportDraft
from pathodesk.numbering import format_accession


class SchemaMetadataTests(TestCase):
    def test_mappers_and_postgresql_ddl_compile(self):
        configure_mappers()
        self.assertEqual(len(Base.registry.mappers), 22)
        dialect = postgresql.dialect()
        for table in Base.metadata.sorted_tables:
            with self.subTest(table=table.name):
                ddl = str(CreateTable(table).compile(dialect=dialect))
                self.assertIn("PRIMARY KEY", ddl)
                self.assertNotIn("CASCADE", ddl)
                for index in table.indexes:
                    self.assertIn("CREATE INDEX", str(CreateIndex(index).compile(dialect=dialect)))
        self.assertIsInstance(Base.metadata.tables["report_drafts"].c.payload.type, JSONB)
        for name, columns in {
            "accession_counters": ["registration_year"],
            "report_version_authorizations": ["report_version_id"],
            "report_drafts": ["report_id"], "editing_locks": ["report_id"],
            "user_roles": ["user_id", "role_id"], "role_permissions": ["role_id", "permission_id"],
        }.items():
            self.assertEqual(list(Base.metadata.tables[name].primary_key.columns.keys()), columns)

    def test_connection_configuration_is_lazy_and_postgresql_only(self):
        with patch.dict(os.environ, {"PATHODESK_DATABASE_URL": "sqlite:///local.db"}):
            with self.assertRaisesRegex(ValueError, "postgresql"):
                create_database_engine()
        with patch.dict(os.environ, {
            "PATHODESK_DATABASE_URL": "postgresql+psycopg://pathodesk@127.0.0.1:5432/pathodesk",
            "PATHODESK_LAB_TIMEZONE": "Europe/Berlin",
        }):
            engine = create_database_engine()
            self.addCleanup(engine.dispose)
            self.assertTrue(engine.hide_parameters)
            self.assertEqual(laboratory_timezone().key, "Europe/Berlin")

    def test_scoped_references_compile_as_composite_foreign_keys(self):
        expected = {
            "report_drafts": {("report_id", "base_version_id")},
            "report_versions": {
                ("case_id", "report_id"),
                ("report_id", "previous_version_id"),
                ("report_id", "restored_from_version_id"),
            },
            "specimen_findings": {("case_id", "report_version_id"), ("case_id", "specimen_id")},
        }
        for name, keys in expected.items():
            with self.subTest(table=name):
                constraints = Base.metadata.tables[name].foreign_key_constraints
                self.assertEqual(
                    {tuple(fk.column_keys) for fk in constraints if len(fk.column_keys) > 1},
                    keys,
                )
                self.assertTrue(all(fk.ondelete == "RESTRICT" for fk in constraints))


@skipUnless(os.environ.get("PATHODESK_TEST_DATABASE_URL"), "No disposable PostgreSQL test URL configured")
class PostgreSQLSchemaTests(TestCase):
    def setUp(self):
        url = make_url(os.environ["PATHODESK_TEST_DATABASE_URL"])
        if url.drivername != "postgresql+psycopg":
            raise ValueError("The schema test requires a PostgreSQL psycopg URL")
        engine = create_engine(url, hide_parameters=True)
        self.addCleanup(engine.dispose)
        self.connection = engine.connect()
        self.addCleanup(self.connection.close)
        transaction = self.connection.begin()
        self.addCleanup(transaction.rollback)
        self.schema = "pathodesk_test_" + uuid4().hex
        self.migration = self.config(self.connection, self.schema)
        command.upgrade(self.migration, "head")

    @staticmethod
    def config(connection, schema):
        config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
        config.attributes.update(connection=connection, schema=schema)
        return config

    def test_migration_round_trip_and_schema_consistency(self):
        connection = self.connection
        version_table = f'"{self.schema}".alembic_version'
        tables = {*Base.metadata.tables, "alembic_version"}

        def schema_state():
            return set(inspect(connection).get_table_names(schema=self.schema))

        def trigger_definitions():
            return list(connection.scalars(text("""
                SELECT pg_get_triggerdef(t.oid)
                FROM pg_trigger t JOIN pg_class c ON c.oid = t.tgrelid
                JOIN pg_namespace n ON n.oid = c.relnamespace
                WHERE n.nspname = :schema AND NOT t.tgisinternal
                ORDER BY c.relname, t.tgname
            """), {"schema": self.schema}))

        def functions():
            return connection.execute(text("""
                SELECT proname, proconfig
                FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
                WHERE n.nspname = :schema ORDER BY proname
            """), {"schema": self.schema}).all()

        self.assertEqual(schema_state(), tables)
        self.assertEqual(connection.scalar(text(f"SELECT version_num FROM {version_table}")), "0001_initial")
        command.check(self.migration)
        information = inspect(connection)
        columns = information.get_columns("report_drafts", schema=self.schema)
        self.assertIsInstance(next(column["type"] for column in columns if column["name"] == "payload"), JSONB)
        self.assertIsInstance(next(column["type"] for column in columns if column["name"] == "report_id"), postgresql.UUID)
        self.assertEqual(len(information.get_foreign_keys("specimen_findings", schema=self.schema)), 2)
        self.assertTrue(information.get_indexes("cases", schema=self.schema))
        triggers = trigger_definitions()
        self.assertGreater(len(triggers), 40)
        expected_functions = functions()
        self.assertEqual(len(expected_functions), 6)
        self.assertTrue(all(
            config == [f'search_path="{self.schema}", pg_catalog, pg_temp']
            for _, config in expected_functions
        ))

        command.upgrade(self.migration, "head")
        self.assertEqual(trigger_definitions(), triggers)
        self.assertEqual(schema_state(), tables)
        command.downgrade(self.migration, "base")
        self.assertEqual(schema_state(), {"alembic_version"})
        self.assertIsNone(connection.scalar(text(f"SELECT version_num FROM {version_table}")))
        self.assertEqual(functions(), [])
        self.assertEqual(trigger_definitions(), [])
        command.upgrade(self.migration, "head")
        self.assertEqual(schema_state(), tables)
        self.assertEqual(trigger_definitions(), triggers)
        self.assertEqual(functions(), expected_functions)
        command.check(self.migration)

    def require_disposable_role(self, role):
        membership = self.connection.execute(text("""
            SELECT pg_has_role(current_user, oid, 'SET'), pg_has_role(current_user, oid, 'USAGE')
            FROM pg_roles WHERE rolname = :role
        """), {"role": role}).one_or_none()
        if not membership or not membership[0]:
            self.skipTest(f"Disposable role {role} or SET membership not provisioned")
        self.assertFalse(membership[1], f"The test runner must not inherit {role} privileges")

    def check_rejected_sql(self, connection, cases):
        for expected_state, statement in cases:
            with self.subTest(sql=statement):
                with self.assertRaises(DBAPIError) as rejected, connection.begin_nested():
                    connection.execute(text(statement))
                self.assertEqual(rejected.exception.orig.sqlstate, expected_state)

    def test_non_owner_application_role(self):
        role = "pathodesk_test_app"
        self.require_disposable_role(role)
        tables = Base.metadata.tables
        actor, report, version = uuid4(), uuid4(), uuid4()
        now = datetime.now(timezone.utc)
        issuance = now + timedelta(minutes=2)
        with self.committed_schema() as transaction:
            with transaction() as connection:
                schema = connection.scalar(text("SELECT current_schema()"))
                for _ in range(2):
                    grant_database_access(connection, schema=schema, application_role=role)
                connection.execute(insert(tables["users"]).values(
                    id=actor, username="synthetic", first_name="Synthetic", last_name="User", is_active=True,
                ))

            with transaction() as connection:
                connection.execute(text("SET LOCAL ROLE pathodesk_test_app"))
                self.assertEqual(connection.scalar(text("SELECT current_user")), role)
                self.assertNotEqual(connection.scalar(text("""
                    SELECT pg_get_userbyid(nspowner) FROM pg_namespace WHERE nspname = current_schema()
                """)), role)

                def add(table, **values):
                    connection.execute(insert(tables[table]).values(**values))

                patient = self.synthetic_patient(connection)
                add("patient_identifiers", patient_id=patient, system="urn:lab", value="00012")
                case = insert_numbered_case(connection, now, ZoneInfo("Europe/Berlin"), patient_id=patient)
                specimen = insert_numbered_specimen(connection, case, position=0)
                spare = insert_numbered_specimen(connection, case, position=1)
                add("reports", id=report, case_id=case, status="draft")
                add("report_drafts", report_id=report, payload={}, format_version=1, revision=1)
                connection.execute(update(tables["report_drafts"]).values(payload={"editable": True}, revision=2))
                self.assertEqual(connection.scalar(select(tables["report_drafts"].c.payload)), {"editable": True})
                connection.execute(delete(tables["report_drafts"]))
                self.assertIsNone(connection.scalar(select(tables["report_drafts"].c.report_id)))
                add("editing_locks", report_id=report, user_id=actor, lease_id=uuid4(),
                    acquired_at=now, renewed_at=now, expires_at=now + timedelta(minutes=5))
                renewed = now + timedelta(minutes=1)
                connection.execute(update(tables["editing_locks"]).values(renewed_at=renewed))
                self.assertEqual(connection.scalar(select(tables["editing_locks"].c.renewed_at)), renewed)
                connection.execute(delete(tables["editing_locks"]))
                self.assertIsNone(connection.scalar(select(tables["editing_locks"].c.report_id)))
                add("report_versions", id=version, report_id=report, case_id=case, version_number=1,
                    completed_at=now, completed_by=actor, reporting_pathologist_name="Synthetic Pathologist",
                    patient_snapshot={}, case_snapshot={}, letterhead_snapshot={},
                    template_contributions_snapshot=[], review_state_snapshot={})
                add("specimen_findings", report_version_id=version, specimen_id=specimen, case_id=case,
                    specimen_identifier="A", specimen_name="Synthetic biopsy", position=0)
                connection.execute(update(tables["report_versions"]).values(sealed_at=now))
                add("report_version_authorizations", report_version_id=version,
                    authorized_by=actor, authorized_at=now)
                self.assertIsNone(connection.scalar(current_issued_version(report)))
                connection.execute(update(tables["report_version_authorizations"]).values(
                    issued_by=actor, issued_at=issuance,
                ))
                self.assertEqual(connection.scalar(current_issued_version(report)), version)
                add("audit_events", actor_type="user", actor_id=actor, action="synthetic.issue",
                    resource_type="report", outcome="success", report_id=report)
                self.check_rejected_sql(connection, (
                    ("42501", "CREATE SCHEMA forbidden"),
                    ("42501", "CREATE TABLE forbidden (id integer)"),
                    ("42501", "ALTER TABLE reports ADD COLUMN forbidden integer"),
                    ("42501", "ALTER TABLE reports DISABLE TRIGGER USER"),
                    ("42501", "CREATE OR REPLACE TRIGGER pathodesk_protected_fields BEFORE UPDATE ON reports "
                              "FOR EACH ROW EXECUTE FUNCTION pathodesk_protect_fields()"),
                    ("42501", "SET LOCAL session_replication_role = replica"),
                    ("42501", "DROP TABLE reports"),
                    ("42501", "TRUNCATE audit_events"),
                    ("42501", "UPDATE audit_events SET action = 'rewrite'"),
                    ("42501", "DELETE FROM audit_events"),
                    ("42501", "DELETE FROM patients"),
                    ("42501", "DELETE FROM cases"),
                    ("42501", "DELETE FROM specimens"),
                    ("42501", "SELECT * FROM alembic_version"),
                    ("42501", "UPDATE alembic_version SET version_num = 'rewrite'"),
                    ("42501", "UPDATE patient_identifiers SET value = 'rewrite'"),
                    ("23514", "UPDATE cases SET accession_number = 'rewrite'"),
                    ("23514", "UPDATE specimens SET identifier = 'rewrite'"),
                    ("23514", "UPDATE cases SET last_specimen_sequence = 0"),
                    ("23514", "UPDATE accession_counters SET last_sequence = 0"),
                    ("42501", "UPDATE report_versions SET diagnosis = 'rewrite'"),
                    ("23514", "UPDATE report_versions SET sealed_at = NULL"),
                    ("42501", "UPDATE specimen_findings SET specimen_name = 'rewrite'"),
                    ("42501", "UPDATE report_version_authorizations SET authorized_at = now()"),
                    ("23514", "UPDATE report_version_authorizations SET issued_at = now()"),
                    ("42501", "DELETE FROM report_version_authorizations"),
                ))
                with self.assertRaises(IntegrityError) as rejected, connection.begin_nested():
                    add("specimen_findings", report_version_id=version, specimen_id=spare, case_id=case,
                        specimen_identifier="B", specimen_name="Synthetic biopsy", position=1)
                self.assertEqual(rejected.exception.orig.sqlstate, "23514")
                self.assertFalse(connection.scalar(text("""
                    SELECT has_table_privilege(current_user, 'reports', 'UPDATE WITH GRANT OPTION')
                """)))

            with transaction() as connection:
                self.assertEqual(connection.scalar(select(tables["report_versions"].c.sealed_at)), now)
                self.assertEqual(connection.scalar(select(tables["report_version_authorizations"].c.issued_at)), issuance)
                self.assertEqual(connection.scalar(select(tables["specimen_findings"].c.specimen_id)), specimen)
                self.assertEqual(connection.scalar(select(tables["audit_events"].c.action)), "synthetic.issue")

    def test_non_owner_maintenance_role(self):
        role = "pathodesk_test_maintenance"
        self.require_disposable_role(role)
        connection = self.connection
        patient = self.synthetic_patient(connection)
        grant_database_access(connection, schema=self.schema,
                              application_role="pathodesk_test_app", maintenance_role=role)
        connection.execute(text("SET LOCAL ROLE pathodesk_test_maintenance"))
        self.assertEqual(connection.scalar(text("SELECT current_user")), role)
        self.assertEqual(connection.scalar(select(Base.metadata.tables["patients"].c.id)), patient)
        self.check_rejected_sql(connection, (
            ("42501", "INSERT INTO patients (id, first_name, last_name, birth_date, revision) "
                      "SELECT id, first_name, last_name, birth_date, revision FROM patients"),
            ("42501", "UPDATE patients SET first_name = 'rewrite'"),
            ("42501", "DELETE FROM patients"),
            ("42501", "TRUNCATE patients"),
            ("42501", "CREATE TABLE forbidden (id integer)"),
            ("42501", "SELECT * FROM alembic_version"),
        ))

    def test_runtime_connects_with_restricted_login_and_manages_transactions(self):
        password = os.environ.get("PATHODESK_TEST_RUNTIME_PASSWORD")
        if not password:
            self.skipTest("Disposable runtime login password not supplied")
        owner_url = make_url(os.environ["PATHODESK_TEST_DATABASE_URL"])
        self.assertEqual(owner_url.database, "pathodesk_test")
        application_url = owner_url.set(username="pathodesk_test_app", password=password)
        actor = uuid4()
        tables = Base.metadata.tables
        instant = datetime.now(timezone.utc)
        berlin = ZoneInfo("Europe/Berlin")
        with self.committed_schema() as owner_transaction:
            with owner_transaction() as connection:
                schema = connection.scalar(text("SELECT current_schema()"))
                grant_database_access(connection, schema=schema, application_role=application_url.username)
                connection.execute(insert(tables["users"]).values(
                    id=actor, username="synthetic", first_name="Synthetic", last_name="User", is_active=True,
                ))
            settings = RuntimeDatabaseSettings(application_url, schema, berlin, pool_size=1, max_overflow=1)
            runtime = DatabaseRuntime(settings)
            try:
                try:
                    runtime.verify_ready()
                except DatabaseFailure as failure:
                    self.fail(f"Runtime readiness failed: {failure.problem} ({failure.sqlstate})")
                with runtime.session() as first:
                    first_pid = first.scalar(text("SELECT pg_backend_pid()"))
                    self.assertEqual(first.execute(text("SELECT session_user, current_user, current_schema()")).one(),
                                     ("pathodesk_test_app", "pathodesk_test_app", schema))
                    with runtime.session() as second:
                        self.assertIsNot(first, second)
                        second_pid = second.scalar(text("SELECT pg_backend_pid()"))
                        self.assertNotEqual(second_pid, first_pid)
                self.assertEqual(runtime.engine.pool.checkedout(), 0)
                with runtime.session() as reused:
                    self.assertIn(reused.scalar(text("SELECT pg_backend_pid()")), (first_pid, second_pid))
                patient = uuid4()
                with self.assertRaisesRegex(RuntimeError, "force rollback"), runtime.transaction() as session:
                    session.execute(insert(tables["patients"]).values(
                        id=patient, first_name="Synthetic", last_name="Rollback", birth_date=date(2000, 1, 1), revision=1,
                    ))
                    insert_numbered_case(session.connection(), instant, berlin, patient_id=patient)
                    raise RuntimeError("force rollback")
                with runtime.session() as session:
                    self.assertIsNone(session.scalar(select(tables["patients"].c.id)))
                    self.assertIsNone(session.scalar(select(tables["accession_counters"].c.last_sequence)))
                self.assertEqual(runtime.engine.pool.checkedout(), 0)

                report, version = uuid4(), uuid4()
                with runtime.transaction() as session:
                    session.execute(insert(tables["patients"]).values(
                        id=patient, first_name="Synthetic", last_name="Commit", birth_date=date(2000, 1, 1), revision=1,
                    ))
                    case = insert_numbered_case(session.connection(), instant, berlin, patient_id=patient)
                    specimen = insert_numbered_specimen(session.connection(), case, position=0)
                    session.execute(insert(tables["reports"]).values(id=report, case_id=case, status="completed"))
                    session.execute(insert(tables["report_versions"]).values(
                        id=version, report_id=report, case_id=case, version_number=1,
                        completed_at=instant, completed_by=actor, reporting_pathologist_name="Synthetic Pathologist",
                        patient_snapshot={}, case_snapshot={}, letterhead_snapshot={},
                        template_contributions_snapshot=[], review_state_snapshot={},
                    ))
                    session.execute(insert(tables["specimen_findings"]).values(
                        report_version_id=version, specimen_id=specimen, case_id=case,
                        specimen_identifier="A", specimen_name="Synthetic specimen", position=0,
                    ))
                    session.execute(update(tables["report_versions"]).where(
                        tables["report_versions"].c.id == version,
                    ).values(sealed_at=instant))
                with self.assertRaises(DatabaseFailure) as denied, runtime.transaction() as session:
                    session.execute(text("CREATE TABLE forbidden (id integer)"))
                self.assertEqual(denied.exception.sqlstate, "42501")
                with self.assertRaises(DatabaseFailure) as denied, runtime.transaction() as session:
                    session.execute(update(tables["cases"]).values(accession_number="rewrite"))
                self.assertEqual(denied.exception.problem, DatabaseProblem.INTEGRITY)
                with runtime.session() as session:
                    self.assertEqual(session.scalar(select(tables["report_versions"].c.sealed_at)), instant)
                    self.assertEqual(session.scalar(select(tables["cases"].c.accession_number)), format_accession(instant.astimezone(berlin).year, 1))
                self.assertEqual(runtime.engine.pool.checkedout(), 0)
            finally:
                runtime.close()

            with patch.dict(os.environ, {"PATHODESK_DATABASE_ENABLED": "1"}), patch(
                "pathodesk.api_database.RuntimeDatabaseSettings.from_environment", return_value=settings,
            ), TestClient(app) as client:
                self.assertEqual(client.get("/api/health/ready").json(), {
                    "database": "ready", "database_connectivity": "connected",
                    "clinical_storage": "temporary_session",
                })
                active = client.app.state.database
                pool = active.engine.pool
                self.assertEqual(pool.checkedin(), 1)
                self.assertEqual(pool.checkedout(), 0)
                # PostgreSQL may terminate an idle connection. Pre-ping must
                # replace the broken client before the next readiness request.
                with self.assertRaises(DatabaseFailure), active.session() as session:
                    session.execute(text("SELECT pg_terminate_backend(pg_backend_pid())"))
                self.assertEqual(client.get("/api/health/ready").json()["database"], "ready")
            self.assertIsNone(app.state.database)
            self.assertEqual(pool.checkedin(), 0)

            wrong_schema = RuntimeDatabaseSettings(application_url, "pathodesk_test_missing", berlin)
            with patch.dict(os.environ, {"PATHODESK_DATABASE_ENABLED": "1"}), patch(
                "pathodesk.api_database.RuntimeDatabaseSettings.from_environment", return_value=wrong_schema,
            ), TestClient(app) as client:
                unavailable = client.get("/api/health/ready")
                self.assertEqual((unavailable.status_code, unavailable.json()), (503, {
                    "database": "not_ready", "database_connectivity": "connected",
                    "clinical_storage": "temporary_session",
                }))

    def test_runtime_readiness_rejects_privilege_and_trigger_drift_without_writes(self):
        password = os.environ.get("PATHODESK_TEST_RUNTIME_PASSWORD")
        if not password:
            self.skipTest("Disposable runtime login password not supplied")
        owner_url = make_url(os.environ["PATHODESK_TEST_DATABASE_URL"])
        self.assertEqual(owner_url.database, "pathodesk_test")
        application_url = owner_url.set(username="pathodesk_test_app", password=password)
        current_role = "pathodesk_test_app"
        patients = Base.metadata.tables["patients"]

        with self.committed_schema() as owner_transaction:
            with owner_transaction() as connection:
                schema = connection.scalar(text("SELECT current_schema()"))
                grant_database_access(connection, schema=schema, application_role=current_role)
                self.synthetic_patient(connection)
                before = connection.execute(select(patients)).all()
                trigger_definition = connection.scalar(text("""
                    SELECT pg_get_triggerdef(oid) FROM pg_trigger
                    WHERE tgrelid = 'audit_events'::regclass AND tgname = 'pathodesk_retain_rows'
                """))
            settings = RuntimeDatabaseSettings(application_url, schema, ZoneInfo("Europe/Berlin"))
            with patch.dict(os.environ, {"PATHODESK_DATABASE_ENABLED": "1"}), patch(
                "pathodesk.api_database.RuntimeDatabaseSettings.from_environment", return_value=settings,
            ), TestClient(app) as client:
                self.assertEqual(client.get("/api/health/live").status_code, 200)
                original_ready = client.get("/api/health/ready")
                self.assertEqual((original_ready.status_code, original_ready.json()), (200, {
                    "database": "ready", "database_connectivity": "connected",
                    "clinical_storage": "temporary_session",
                }))
                changes = (
                    ("REVOKE INSERT ON audit_events FROM", "GRANT INSERT ON audit_events TO"),
                    ("REVOKE DELETE ON editing_locks FROM", "GRANT DELETE ON editing_locks TO"),
                    ("REVOKE UPDATE (issued_by) ON report_version_authorizations FROM",
                     "GRANT UPDATE (issued_by) ON report_version_authorizations TO"),
                    ("GRANT DELETE ON patients TO", "REVOKE DELETE ON patients FROM"),
                    ("GRANT UPDATE (diagnosis) ON report_versions TO",
                     "REVOKE UPDATE (diagnosis) ON report_versions FROM"),
                    ("GRANT TRUNCATE ON audit_events TO", "REVOKE TRUNCATE ON audit_events FROM"),
                    ("GRANT SELECT ON alembic_version TO", "REVOKE SELECT ON alembic_version FROM"),
                    (f'GRANT CREATE ON SCHEMA "{schema}" TO', f'REVOKE CREATE ON SCHEMA "{schema}" FROM'),
                )
                statements = [(f"{change} {current_role}", f"{restore} {current_role}") for change, restore in changes]
                statements.extend((
                    ("ALTER TABLE cases DISABLE TRIGGER pathodesk_protected_fields",
                     "ALTER TABLE cases ENABLE TRIGGER pathodesk_protected_fields"),
                    ("ALTER TABLE report_versions ENABLE REPLICA TRIGGER pathodesk_version_requires_seal",
                     "ALTER TABLE report_versions ENABLE TRIGGER pathodesk_version_requires_seal"),
                    ("DROP TRIGGER pathodesk_retain_rows ON audit_events", trigger_definition),
                ))
                for change, restore in statements:
                    with self.subTest(change=change):
                        with owner_transaction() as connection:
                            connection.exec_driver_sql(change)
                        try:
                            response = client.get("/api/health/ready")
                            self.assertEqual((response.status_code, response.json()), (503, {
                                "database": "not_ready", "database_connectivity": "connected",
                                "clinical_storage": "temporary_session",
                            }))
                        finally:
                            with owner_transaction() as connection:
                                connection.exec_driver_sql(restore)
                self.assertEqual(client.get("/api/health/ready").status_code, 200)
            with owner_transaction() as connection:
                self.assertEqual(connection.execute(select(patients)).all(), before)

    def add(self, table_name, **values):
        table = Base.metadata.tables[table_name]
        self.connection.execute(insert(table).values(**values))

    def reject(self, table, **values):
        with self.assertRaises(IntegrityError), self.connection.begin_nested():
            self.add(table, **values)

    def test_clinical_relationships_and_jsonb(self):
        payload = json.loads((Path(__file__).parent / "fixtures" / "report_draft.json").read_text(encoding="utf-8"))
        draft = ReportDraft.model_validate(payload)
        payload = draft.model_dump(mode="json")
        patient, case, report = draft.patient.id, draft.case.id, draft.id
        other_case, other_report, other_patient = uuid4(), uuid4(), uuid4()
        for patient_id in (patient, other_patient):
            self.add("patients", id=patient_id, first_name="Synthetic", last_name="Example",
                     birth_date=date(1990, 1, 1), revision=1)
        self.add("patient_identifiers", patient_id=patient, system="urn:example:mrn", value="00012")
        self.reject("patient_identifiers", patient_id=other_patient, system="urn:example:mrn", value="00012")
        self.add("patient_identifiers", patient_id=other_patient, system="urn:other:mrn", value="00012")
        accession = format_accession(2026, 1)
        self.reject("cases", patient_id=uuid4(), accession_number=accession)
        self.add("cases", id=case, patient_id=patient, accession_number=accession)
        self.reject("cases", patient_id=other_patient, accession_number=accession)
        self.add("cases", id=other_case, patient_id=patient, accession_number=format_accession(2026, 2))
        self.add("reports", id=report, case_id=case, status="draft")
        self.reject("reports", case_id=case, status="draft")
        self.add("reports", id=other_report, case_id=other_case, status="draft")
        specimen = draft.case.specimens[0].id
        self.add("specimens", id=specimen, case_id=case, identifier="A", position=0)
        self.reject("specimens", case_id=case, identifier="A", position=1)
        other_specimen = uuid4()
        self.add("specimens", id=other_specimen, case_id=other_case, identifier="A", position=0)
        self.add("report_drafts", report_id=report, payload=payload, format_version=1, revision=1)
        self.reject("report_drafts", report_id=report, payload=payload, format_version=1, revision=2)
        saved = self.connection.scalar(select(Base.metadata.tables["report_drafts"].c.payload))
        self.assertEqual(saved, payload)
        self.assertEqual(ReportDraft.model_validate(saved), draft)

        actor, version = uuid4(), uuid4()
        self.add("users", id=actor, username="synthetic", first_name="Synthetic", last_name="User", is_active=True)
        now = datetime.now(timezone.utc)
        lease = dict(report_id=report, user_id=actor, acquired_at=now, renewed_at=now,
                     expires_at=now + timedelta(minutes=5))
        self.add("editing_locks", lease_id=uuid4(), **lease)
        self.reject("editing_locks", lease_id=uuid4(), **lease)
        version_values = dict(
            id=version, report_id=report, case_id=case, version_number=1,
            reporting_pathologist_name="Synthetic User", completed_by=actor, patient_snapshot={},
            case_snapshot={}, letterhead_snapshot={}, template_contributions_snapshot=[], review_state_snapshot={},
        )
        self.reject("report_versions", **(version_values | {"case_id": other_case}))
        self.add("report_versions", **version_values)
        self.reject("report_versions", **(version_values | {"id": uuid4()}))
        self.reject("report_versions", **(version_values | {
            "id": uuid4(), "report_id": other_report, "case_id": other_case, "previous_version_id": version,
        }))
        self.reject("report_drafts", report_id=other_report, base_version_id=version,
                    payload=payload, format_version=1, revision=1)
        self.reject("specimen_findings", report_version_id=version, specimen_id=specimen,
                    case_id=other_case, specimen_identifier="A", specimen_name="Biopsy", position=0)
        self.reject("specimen_findings", report_version_id=version, specimen_id=other_specimen,
                    case_id=case, specimen_identifier="A", specimen_name="Biopsy", position=0)
        self.add("specimen_findings", report_version_id=version, specimen_id=specimen,
                 case_id=case, specimen_identifier="A", specimen_name="Biopsy", position=0)
        with self.assertRaises(IntegrityError), self.connection.begin_nested():
            specimens = Base.metadata.tables["specimens"]
            self.connection.execute(delete(specimens).where(specimens.c.id == specimen))

    def test_composite_keys(self):
        user, role, permission = uuid4(), uuid4(), uuid4()
        self.add("users", id=user, username="synthetic", first_name="Synthetic", last_name="User", is_active=True)
        self.add("roles", id=role, name="Synthetic role", is_active=True)
        self.add("permissions", id=permission, code="synthetic.read")
        self.add("user_roles", user_id=user, role_id=role)
        self.reject("user_roles", user_id=user, role_id=role)
        self.add("role_permissions", role_id=role, permission_id=permission)
        self.reject("role_permissions", role_id=role, permission_id=permission)

    def test_counter_bounds(self):
        self.add("accession_counters", registration_year=2026, last_sequence=0)
        self.add("accession_counters", registration_year=2027, last_sequence=999999)
        for year, sequence in ((0, 0), (10000, 0), (2028, -1), (2029, 1000000), (2030, None)):
            self.reject("accession_counters", registration_year=year, last_sequence=sequence)
        patient = self.synthetic_patient(self.connection)
        self.reject("cases", patient_id=patient, accession_number="external", last_specimen_sequence=-1)

    @staticmethod
    def synthetic_patient(connection):
        return connection.scalar(insert(Base.metadata.tables["patients"]).values(
            first_name="Synthetic", last_name="Example", birth_date=date(1990, 1, 1), revision=1,
        ).returning(Base.metadata.tables["patients"].c.id))

    def test_accession_year_collision_exhaustion_and_rollback(self):
        connection = self.connection
        patient = self.synthetic_patient(connection)
        instant = datetime(2025, 12, 31, 23, 30, tzinfo=timezone.utc)
        berlin = ZoneInfo("Europe/Berlin")
        cases = Base.metadata.tables["cases"]
        counters = Base.metadata.tables["accession_counters"]
        first = format_accession(2026, 1)
        self.add("cases", patient_id=patient, accession_number=first)

        with connection.begin_nested() as pending:
            rolled_back = insert_numbered_case(connection, instant, berlin, patient_id=patient)
            pending.rollback()
        self.assertIsNone(connection.scalar(select(cases.c.id).where(cases.c.id == rolled_back)))
        self.assertIsNone(connection.scalar(select(counters.c.last_sequence)))

        for zone, year, expected_sequence in ((berlin, 2026, 2), (berlin, 2026, 3), (ZoneInfo("UTC"), 2025, 1)):
            case = insert_numbered_case(connection, instant, zone, patient_id=patient)
            number = connection.scalar(select(cases.c.accession_number).where(cases.c.id == case))
            self.assertEqual(number, format_accession(year, expected_sequence))
        self.assertEqual(connection.scalar(select(cases.c.accession_number).where(cases.c.accession_number == first)), first)

        connection.execute(update(counters).where(counters.c.registration_year == 2026).values(last_sequence=999999))
        with self.assertRaises(OverflowError):
            insert_numbered_case(connection, instant, berlin, patient_id=patient)

    def test_specimen_collision_alphabetical_boundary_and_rollback(self):
        connection = self.connection
        case, patient = uuid4(), self.synthetic_patient(connection)
        self.add("cases", id=case, patient_id=patient, accession_number="EX-00007", last_specimen_sequence=24)
        self.add("specimens", case_id=case, identifier="EX-00007-Y", position=0)
        specimens = Base.metadata.tables["specimens"]
        with connection.begin_nested() as pending:
            rolled_back = insert_numbered_specimen(connection, case, position=4)
            pending.rollback()
        self.assertIsNone(connection.scalar(select(specimens.c.id).where(specimens.c.id == rolled_back)))
        for suffix, position in (("Z", 8), ("AA", 1)):
            specimen = insert_numbered_specimen(connection, case, position=position)
            self.assertEqual(connection.execute(
                select(specimens.c.identifier, specimens.c.position).where(specimens.c.id == specimen)
            ).one(), (f"EX-00007-{suffix}", position))
        with self.assertRaisesRegex(ValueError, "unknown case"):
            insert_numbered_specimen(connection, uuid4(), position=0)

    @contextmanager
    def committed_schema(self):
        """A disposable namespace visible to multiple independent transactions."""
        engine = self.connection.engine
        schema = "pathodesk_test_" + uuid4().hex

        @contextmanager
        def transaction():
            with engine.begin() as connection:
                connection.execute(text(f'SET LOCAL search_path TO "{schema}"'))
                connection.execute(text("SET LOCAL lock_timeout TO '15s'"))
                yield connection

        with engine.begin() as connection:
            command.upgrade(self.config(connection, schema), "head")
        try:
            yield transaction
        finally:
            with engine.begin() as connection:
                connection.execute(DropSchema(schema, cascade=True))
            with engine.connect() as connection:
                self.assertIsNone(connection.scalar(text("SELECT to_regnamespace(:schema)"), {"schema": schema}))

    def test_concurrent_allocations_and_committed_nonreuse(self):
        instant = datetime(2026, 4, 1, tzinfo=timezone.utc)
        berlin = ZoneInfo("Europe/Berlin")
        cases = Base.metadata.tables["cases"]
        specimens = Base.metadata.tables["specimens"]
        counters = Base.metadata.tables["accession_counters"]
        with self.committed_schema() as transaction:
            with transaction() as connection:
                patient = self.synthetic_patient(connection)

            def race(allocate):
                barrier = Barrier(4, timeout=15)

                def worker(slot):
                    with transaction() as connection:
                        pid = connection.scalar(text("SELECT pg_backend_pid()"))
                        barrier.wait()
                        identity = allocate(connection, slot)
                    return pid, identity

                with ThreadPoolExecutor(max_workers=4) as pool:
                    results = list(pool.map(worker, range(4)))
                self.assertEqual(len({pid for pid, _ in results}), 4)
                self.assertEqual(len({identity for _, identity in results}), 4)
                return results[0][1]

            case = race(lambda conn, _: insert_numbered_case(conn, instant, berlin, patient_id=patient))
            with transaction() as connection:
                self.assertEqual(set(connection.scalars(select(cases.c.accession_number))),
                                 {format_accession(2026, seq) for seq in range(1, 5)})
                next_case = insert_numbered_case(connection, instant, berlin, patient_id=patient)
                self.assertEqual(connection.scalar(select(cases.c.last_specimen_sequence).where(cases.c.id == next_case)), 0)
                self.assertEqual(connection.scalar(select(counters.c.last_sequence)), 5)

            first_specimen = race(lambda conn, slot: insert_numbered_specimen(conn, case, position=slot))
            with transaction() as connection:
                accession = connection.scalar(select(cases.c.accession_number).where(cases.c.id == case))
                self.assertEqual(set(connection.scalars(select(specimens.c.identifier))),
                                 {f"{accession}-{suffix}" for suffix in "ABCD"})
                connection.execute(update(specimens).where(specimens.c.id == first_specimen).values(
                    removed_at=instant,
                ))
            with transaction() as connection:
                new_specimen = insert_numbered_specimen(connection, case, position=0)
                self.assertEqual(connection.scalar(
                    select(specimens.c.identifier).where(specimens.c.id == new_specimen)
                ), f"{accession}-E")

    def test_permanent_identity_and_demographic_exceptions(self):
        connection = self.connection
        tables = Base.metadata.tables
        patient, case, specimen = uuid4(), uuid4(), uuid4()
        self.reject("patients", id=patient, revision=1)
        self.add("patients", id=patient, revision=1, demographic_exceptions={
            "first_name": "Identity unavailable", "last_name": "Identity unavailable",
            "birth_date": "Date unavailable",
        })
        self.add("patient_identifiers", patient_id=patient, system="urn:lab", value="00012")
        self.add("cases", id=case, patient_id=patient, accession_number="EX-00007", last_specimen_sequence=1)
        self.add("specimens", id=specimen, case_id=case, identifier="EX-00007-A", position=0)
        self.add("accession_counters", registration_year=2026, last_sequence=3)
        for statement in (
            update(tables["patients"]).values(id=uuid4()),
            update(tables["patients"]).values(created_at=datetime(2026, 1, 1, tzinfo=timezone.utc)),
            update(tables["patient_identifiers"]).values(value="00013"),
            update(tables["cases"]).values(accession_number="other"),
            update(tables["cases"]).values(last_specimen_sequence=0),
            update(tables["specimens"]).values(identifier="other"),
            update(tables["accession_counters"]).values(last_sequence=2),
            *(delete(tables[name]) for name in ("patients", "patient_identifiers", "cases", "specimens", "accession_counters")),
        ):
            with self.assertRaises(IntegrityError), connection.begin_nested():
                connection.execute(statement)
        self.reject("specimens", case_id=case, identifier="EX-00007-A", position=1)
        connection.execute(update(tables["patients"]).values(
            first_name="Synthetic", last_name="Corrected", birth_date=date(2000, 1, 1),
            demographic_exceptions={}, revision=2,
        ))
        connection.execute(update(tables["specimens"]).values(position=2))

    def test_sealing_issuance_and_repeated_amendments(self):
        tables = Base.metadata.tables
        instant = datetime(2026, 1, 1, tzinfo=timezone.utc)
        case, report, specimen, spare_specimen, user = (uuid4() for _ in range(5))
        versions = tables["report_versions"]
        findings = tables["specimen_findings"]
        auth = tables["report_version_authorizations"]
        reports = tables["reports"]
        drafts = tables["report_drafts"]
        with self.committed_schema() as transaction:
            with transaction() as connection:
                patient = self.synthetic_patient(connection)
                connection.execute(insert(tables["cases"]).values(id=case, patient_id=patient, accession_number="000-EX"))
                connection.execute(insert(reports).values(id=report, case_id=case, status="draft"))
                connection.execute(insert(tables["specimens"]), [
                    dict(id=specimen, case_id=case, identifier="A", position=0),
                    dict(id=spare_specimen, case_id=case, identifier="B", position=1),
                ])
                connection.execute(insert(tables["users"]).values(
                    id=user, username="synthetic", first_name="Synthetic", last_name="User", is_active=True,
                ))
                for status in ("draft", "in_progress", "completed", "finalized", "amendment_in_progress", "amended", "cancelled"):
                    connection.execute(update(reports).values(status=status))
                with self.assertRaises(IntegrityError), connection.begin_nested():
                    connection.execute(update(reports).values(status="unsupported"))

            def version_values(number, predecessor=None):
                return dict(report_id=report, case_id=case, version_number=number, completed_by=user,
                            reporting_pathologist_name="Synthetic User", patient_snapshot={}, case_snapshot={},
                            letterhead_snapshot={}, template_contributions_snapshot=[], review_state_snapshot={},
                            completed_at=instant, previous_version_id=predecessor,
                            amendment_reason="Synthetic amendment" if predecessor else None)

            with self.assertRaises(IntegrityError), transaction() as connection:
                connection.execute(insert(versions).values(**version_values(1)))

            def create_version(connection, number, predecessor=None):
                version = connection.scalar(insert(versions).values(
                    **version_values(number, predecessor),
                ).returning(versions.c.id))
                with self.assertRaises(IntegrityError), connection.begin_nested():
                    connection.execute(update(versions).where(versions.c.id == version).values(sealed_at=instant))
                connection.execute(insert(findings).values(
                    report_version_id=version, specimen_id=specimen, case_id=case,
                    specimen_identifier="A", specimen_name="Biopsy", position=0,
                ))
                connection.execute(update(versions).where(versions.c.id == version).values(sealed_at=instant))
                return version

            def authorize(connection, version):
                connection.execute(insert(auth).values(
                    report_version_id=version, authorized_at=instant, authorized_by=user,
                ))

            def issue(connection, version, offset):
                connection.execute(update(auth).where(auth.c.report_version_id == version).values(
                    issued_at=instant + timedelta(minutes=offset), issued_by=user,
                ))

            with transaction() as connection:
                original = create_version(connection, 1)
                self.assertIsNone(connection.scalar(current_issued_version(report)))
                authorize(connection, original)
                self.assertIsNone(connection.scalar(current_issued_version(report)))
                issue(connection, original, 1)
                connection.execute(update(reports).values(status="finalized"))

            with transaction() as connection:
                connection.execute(update(reports).values(status="amendment_in_progress"))
                connection.execute(insert(drafts).values(
                    report_id=report, base_version_id=original, payload={}, format_version=1, revision=1,
                ))
                connection.execute(update(drafts).values(payload={"editable": True}, revision=2))
                self.assertEqual(connection.scalar(current_issued_version(report)), original)
                for statement in (
                    update(versions).values(diagnosis="rewrite"),
                    delete(versions),
                    update(findings).values(gross_description="rewrite"),
                    delete(findings),
                    insert(findings).values(report_version_id=original, specimen_id=spare_specimen, case_id=case,
                                            specimen_identifier="B", specimen_name="Biopsy", position=1),
                    update(auth).values(issued_at=instant + timedelta(minutes=2)),
                    delete(auth),
                ):
                    with self.assertRaises(IntegrityError), connection.begin_nested():
                        connection.execute(statement)
                # Abandon only the working copy and return to the previous issued status.
                connection.execute(delete(drafts))
                connection.execute(update(reports).values(status="finalized"))
                self.assertEqual(connection.scalar(current_issued_version(report)), original)

            predecessor = original
            for number in (2, 3):
                with transaction() as connection:
                    connection.execute(update(reports).values(status="amendment_in_progress"))
                    amendment = create_version(connection, number, predecessor)
                    authorize(connection, amendment)
                    self.assertEqual(connection.scalar(current_issued_version(report)), predecessor)
                    issue(connection, amendment, number)
                    connection.execute(update(reports).values(status="amended"))
                    predecessor = amendment
            with transaction() as connection:
                connection.execute(update(reports).values(status="cancelled"))
                self.assertEqual(connection.scalar(current_issued_version(report)), predecessor)
                self.assertEqual(list(connection.scalars(select(versions.c.version_number).order_by(versions.c.version_number))), [1, 2, 3])
                self.assertEqual(connection.scalar(select(auth.c.issued_by).where(auth.c.report_version_id == original)), user)
                self.assertEqual(connection.scalar(select(tables["cases"].c.accession_number)), "000-EX")
                self.assertEqual(connection.execute(select(reports.c.id, reports.c.case_id)).one(), (report, case))

    def test_template_and_audit_history(self):
        connection = self.connection
        tables = Base.metadata.tables
        template = uuid4()
        self.add("templates", id=template, template_key="synthetic", is_active=True)
        for version in ("1", "2"):
            self.add("template_versions", template_id=template, version=version, label="Synthetic",
                     section="diagnosis", definition={}, content_hash=version, source="Synthetic",
                     clinical_review_status="draft", licensing="Synthetic")
        self.add("audit_events", actor_type="system", action="synthetic.test", resource_type="report", outcome="success")
        for statement in (
            update(tables["template_versions"]).values(definition={"changed": True}),
            delete(tables["template_versions"]),
            update(tables["audit_events"]).values(action="changed"),
            delete(tables["audit_events"]),
        ):
            with self.assertRaises(IntegrityError), connection.begin_nested():
                connection.execute(statement)
