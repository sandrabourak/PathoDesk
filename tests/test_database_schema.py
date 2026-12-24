import json
import os
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from threading import Barrier
from unittest import TestCase, skipUnless
from unittest.mock import patch
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from alembic import command
from alembic.config import Config
from fastapi import Request
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, func, insert, inspect, select, text, update
from sqlalchemy.dialects import postgresql
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session, configure_mappers
from sqlalchemy.schema import CreateIndex, CreateTable, DropSchema

from auth_fixture import TEST_AUTH, authenticated_fixture

from pathodesk.api import app
from pathodesk import clinical_cases, clinical_drafts, clinical_patients
from pathodesk.clinical_archive import archive_templates
from pathodesk.clinical_commands import RegisterCase, RegisterPersistentPatient, SavePersistentDraft
from pathodesk.clinical_repository import ClinicalError
from pathodesk.db_config import RuntimeDatabaseSettings, create_database_engine, laboratory_timezone
from pathodesk.db_grants import grant_database_access
from pathodesk.db_integrity import current_issued_version
from pathodesk.db_models import Base
from pathodesk.db_numbering import insert_numbered_case, insert_numbered_specimen
from pathodesk.db_runtime import DatabaseFailure, DatabaseProblem, DatabaseRuntime
from pathodesk.drafts import DraftSpecimen, ReportDraft
from pathodesk.numbering import format_accession, format_lab_identifier, valid_lab_identifier
from pathodesk.patients import LAB_SYSTEM
from pathodesk.synthetic_dataset import DATASET_ACTOR_USERNAME
from pathodesk.templates import Template


class SchemaMetadataTests(TestCase):
    def test_mappers_and_postgresql_ddl_compile(self):
        configure_mappers()
        self.assertEqual(len(Base.registry.mappers), 35)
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

    def test_account_state_upgrade_preserves_suspension_and_pending_challenges(self):
        command.downgrade(self.migration, "0008_demo_maintenance")
        connection = self.connection
        identities = {name: uuid4() for name in ("active", "invited", "recovering", "suspended")}
        for name, identity in identities.items():
            connection.execute(text("""
                INSERT INTO users (id, username, first_name, last_name, is_active, oidc_issuer, oidc_subject,
                                   deactivated_at, synthetic_access)
                VALUES (:id, :name, 'Synthetic', 'Account', :active, 'http://127.0.0.1/realm', :subject,
                        CASE WHEN :suspended THEN now() END, true)
            """), {"id": identity, "name": name, "subject": str(identity),
                   "active": name == "active", "suspended": name == "suspended"})
        for index, name in enumerate(("invited", "recovering", "suspended"), 1):
            identity = identities[name]
            connection.execute(text("""
                INSERT INTO account_activations (user_id, digest, expires_at) VALUES (:id, :digest, now())
            """), {"id": identity, "digest": bytes([index]) * 32})
            connection.execute(insert(Base.metadata.tables["audit_events"]).values(
                actor_type="user", actor_id=identities["active"], resource_type="user", resource_id=identity,
                action="account.invited" if name == "invited" else "account.recovery_started", outcome="success",
            ))
        command.upgrade(self.migration, "head")
        rows = connection.execute(text("""
            SELECT username, is_active, deactivated_at IS NOT NULL, credential_state, oidc_subject FROM users
        """)).all()
        self.assertCountEqual(rows, [
            ("active", True, False, None, str(identities["active"])),
            ("invited", False, False, "invitation", str(identities["invited"])),
            ("recovering", False, False, "recovery", str(identities["recovering"])),
            ("suspended", False, True, "recovery", str(identities["suspended"])),
        ])

    def test_referral_migration_preserves_legacy_case(self):
        command.downgrade(self.migration, "0009_account_credential_state")
        connection = self.connection
        tables = Base.metadata.tables
        actor, patient, organization, case = (uuid4() for _ in range(4))
        connection.execute(insert(tables["users"]).values(
            id=actor, username="legacy", first_name="Synthetic", last_name="Actor", is_active=True,
        ))
        connection.execute(insert(tables["patients"]).values(
            id=patient, first_name="Synthetic", last_name="Legacy", birth_date=date(2000, 1, 1),
            administrative_gender="unknown", revision=1, created_by=actor, modified_by=actor,
        ))
        connection.execute(text("INSERT INTO organizations (id, name, is_active) VALUES (:id, 'Synthetic referral', true)"),
                           {"id": organization})
        connection.execute(text("""
            INSERT INTO cases (id, patient_id, organization_id, accession_number, requesting_physician,
                               date_received, created_by, modified_by)
            VALUES (:case, :patient, :organization, 'LEGACY', 'Dr. Synthetic', '2025-01-02', :actor, :actor)
        """), {"case": case, "patient": patient, "organization": organization, "actor": actor})
        existing_lab = connection.execute(text("SELECT id, name FROM laboratories")).one()
        command.upgrade(self.migration, "head")
        self.assertEqual(connection.execute(text("SELECT id, name FROM laboratories")).one(), existing_lab)
        self.assertEqual(connection.execute(text("""
            SELECT id, patient_id, organization_id, requesting_physician, requesting_physician_id, referring_organization_name
            FROM cases
        """)).one(), (case, patient, organization, "Dr. Synthetic", None, "Synthetic referral"))
        self.assertTrue(connection.scalar(text("SELECT referral_eligible FROM organizations")))

    def test_laboratory_and_referrals_under_restricted_login(self):
        from pathodesk.authentication import Principal, authenticated
        from pathodesk.permissions import PERMISSIONS, ROLE_DEFAULTS
        from time import time

        with self.persistent_environment() as (owner, actor), TestClient(app) as client:
            with owner() as connection:
                tables = Base.metadata.tables
                connection.execute(update(tables["users"]).where(tables["users"].c.id == actor).values(synthetic_access=True))
                role = connection.scalar(select(tables["roles"].c.id).where(tables["roles"].c.name == "Development Superadmin"))
                connection.execute(insert(tables["user_roles"]).values(user_id=actor, role_id=role))

            def principal(request: Request):
                request.state.csrf = "fixture"
                request.state.auth_time = time()
                return Principal(actor, "Synthetic fixture", ("Development Superadmin",), PERMISSIONS)

            profile = "/api/administration/laboratory"
            original = client.get(profile).json()
            payload = {"name": "  Synthetisches Labor München  ", "postal_code": "01234",
                       "website": "https://example.invalid", "expected_modified_at": original["modified_at"]}
            self.assertEqual(client.put(profile, json=payload).status_code, 403)
            with patch.dict(app.dependency_overrides, {authenticated: principal}):
                self.assertEqual(client.put(profile, json={**payload, "website": "file:///test"}).status_code, 422)
                response = client.put(profile, json=payload)
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual(response.json()["id"], original["id"])
                self.assertEqual(response.json()["postal_code"], "01234")
                self.assertEqual(client.put(profile, json=payload).status_code, 409)

            patient = client.post("/api/persistent/patients", json={
                "first_name": "Synthetic", "last_name": "Referral", "birth_date": "1980-01-01",
            }).json()
            registration = f"/api/persistent/patients/{patient['id']}/cases"
            org, doc = str(uuid4()), str(uuid4())
            created = client.post(registration, json={"date_received": "2025-01-02", "external_accession": "REF-1",
                "new_referring_organization": {"id": org, "name": "Klinik  München"},
                "new_requesting_physician": {"id": doc, "name": "Dr. Léa Test"}})
            self.assertEqual(created.status_code, 201, created.text)
            self.assertEqual(created.json()["requesting_physician_id"], doc)
            self.assertEqual(created.json()["organization_id"], org)
            matched = client.get("/api/persistent/organizations", params={"directory": True, "q": "klinik münchen"})
            self.assertEqual([item["id"] for item in matched.json()], [org])
            self.assertEqual(client.get("/api/persistent/referrals/physicians", params={"q": "léa"}).json()[0]["id"], doc)
            retry = client.post(registration, json={"date_received": "2025-01-02", "external_accession": "REF-1",
                "new_referring_organization": {"id": org, "name": "Klinik  München"},
                "new_requesting_physician": {"id": doc, "name": "Dr. Léa Test"}})
            self.assertEqual(retry.json()["detail"]["code"], "accession_already_registered")

            failed = client.post(registration, json={"date_received": "2025-01-02", "external_accession": "REF-1",
                "new_referring_organization": {"id": str(uuid4()), "name": "Rolled back clinic"}})
            self.assertEqual(failed.status_code, 409, failed.text)
            self.assertEqual(client.get("/api/persistent/organizations", params={"directory": True, "q": "Rolled back"}).json(), [])
            correction_failed = client.put(f"/api/persistent/cases/{created.json()['id']}", json={
                "date_received": "2025-01-02", "expected_modified_at": created.json()["modified_at"],
                "new_referring_organization": {"id": str(uuid4()), "name": "Rolled back correction"},
                "requesting_physician_id": str(uuid4()),
            })
            self.assertEqual(correction_failed.status_code, 422, correction_failed.text)
            self.assertEqual(client.get("/api/persistent/organizations", params={"directory": True, "q": "Rolled back"}).json(), [])
            reused = client.post(registration, json={"date_received": "2025-01-02",
                                                   "organization_id": org, "requesting_physician_id": doc})
            self.assertEqual(reused.status_code, 201, reused.text)
            entries = client.get("/api/administration/referrals/physicians").json()
            self.assertEqual(len(entries), 1)
            item = entries[0]
            edited = client.put(f"/api/administration/referrals/physicians/{doc}", json={
                "name": "Corrected directory name", "organization_id": org, "is_active": False,
                "expected_modified_at": item["modified_at"],
            })
            self.assertEqual(edited.status_code, 200, edited.text)
            self.assertEqual(client.get("/api/persistent/referrals/physicians").json(), [])
            self.assertEqual(client.get(f"/api/persistent/cases/{created.json()['id']}").json()["requesting_physician"],
                             "Dr. Léa Test")
            with owner() as connection:
                actions = set(connection.scalars(select(tables["audit_events"].c.action)))
                self.assertTrue({"laboratory.profile_update", "referral.create", "referral.correct",
                                 "referral.deactivate"} <= actions)
                connection.execute(text("SET LOCAL ROLE pathodesk_test_app"))
                self.check_rejected_sql(connection, [
                    ("42501", "DELETE FROM referring_physicians"),
                    ("42501", "UPDATE organizations SET id = id"),
                    ("42501", "UPDATE laboratories SET id = id"),
                ])
            barrier = Barrier(2, timeout=15)

            def register_concurrently(name):
                barrier.wait()
                return client.post(registration, json={"date_received": "2025-01-02",
                    "new_referring_organization": {"id": str(uuid4()), "name": name}})

            with ThreadPoolExecutor(max_workers=2) as pool:
                concurrent = list(pool.map(register_concurrently, ("Parallel Clinic", "parallel  clinic")))
            self.assertCountEqual([result.status_code for result in concurrent], [201, 409])
            distinct = client.post(registration, json={"date_received": "2025-01-02",
                "new_referring_organization": {"id": str(uuid4()), "name": "Parallel Clinic", "distinct": True},
                "new_requesting_physician": {"id": str(uuid4()), "name": "Dr. Léa Test"}})
            self.assertEqual(distinct.status_code, 201, distinct.text)
            self.assertEqual(len(client.get("/api/persistent/organizations", params={"directory": True, "q": "parallel clinic"}).json()), 2)
            for role, grants in ROLE_DEFAULTS.items():
                def role_principal():
                    return Principal(actor, "Synthetic role", (role,), frozenset(grants))

                with self.subTest(role=role), patch.dict(app.dependency_overrides, {authenticated: role_principal}):
                    self.assertEqual(client.get(profile).status_code, 200 if "laboratory.read" in grants else 403)
                    self.assertEqual(client.get("/api/persistent/referrals/physicians").status_code,
                                     200 if "referral.read" in grants else 403)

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
        self.assertEqual(connection.scalar(text(f"SELECT version_num FROM {version_table}")), "0016_workspace_appearance")
        self.assertEqual(inspect(connection).get_sequence_names(schema=self.schema), ["laboratory_patient_sequence"])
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
        self.assertEqual(len(expected_functions), 8)
        self.assertTrue(all(
            config == [f'search_path="{self.schema}", pg_catalog, pg_temp']
            for _, config in expected_functions
        ))

        command.upgrade(self.migration, "head")
        self.assertEqual(trigger_definitions(), triggers)
        self.assertEqual(schema_state(), tables)
        command.downgrade(self.migration, "base")
        self.assertEqual(schema_state(), {"alembic_version"})
        self.assertEqual(inspect(connection).get_sequence_names(schema=self.schema), [])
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
            ("42501", "SELECT * FROM browser_auth_state"),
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
                    "persistent_api_storage": "disabled",
                    "authentication": "unavailable",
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
                    "persistent_api_storage": "disabled",
                    "authentication": "unavailable",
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
            with patch.dict(os.environ, {**TEST_AUTH, "PATHODESK_DATABASE_ENABLED": "1"}), patch(
                "pathodesk.api_database.RuntimeDatabaseSettings.from_environment", return_value=settings,
            ), TestClient(app) as client:
                self.assertEqual(client.get("/api/health/live").status_code, 200)
                original_ready = client.get("/api/health/ready")
                self.assertEqual((original_ready.status_code, original_ready.json()), (200, {
                    "database": "ready", "database_connectivity": "connected",
                    "clinical_storage": "temporary_session",
                    "persistent_api_storage": "postgresql",
                    "authentication": "configured",
                }))
                changes = (
                    ("REVOKE INSERT ON audit_events FROM", "GRANT INSERT ON audit_events TO"),
                    ("REVOKE UPDATE (valid_until) ON browser_auth_state FROM",
                     "GRANT UPDATE (valid_until) ON browser_auth_state TO"),
                    ("REVOKE UPDATE (ciphertext) ON browser_auth_state FROM",
                     "GRANT UPDATE (ciphertext) ON browser_auth_state TO"),
                    ("GRANT UPDATE (scope) ON browser_auth_state TO",
                     "REVOKE UPDATE (scope) ON browser_auth_state FROM"),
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
                                "persistent_api_storage": "disabled",
                                "authentication": "configured",
                            }))
                        finally:
                            with owner_transaction() as connection:
                                connection.exec_driver_sql(restore)
                self.assertEqual(client.get("/api/health/ready").status_code, 200)
            with owner_transaction() as connection:
                self.assertEqual(connection.execute(select(patients)).all(), before)

    @contextmanager
    def persistent_environment(self, roles=("Development Superadmin",)):
        password = os.environ.get("PATHODESK_TEST_RUNTIME_PASSWORD")
        if not password:
            self.skipTest("Disposable runtime login password not supplied")
        owner_url = make_url(os.environ["PATHODESK_TEST_DATABASE_URL"])
        self.assertEqual(owner_url.database, "pathodesk_test")
        app_url = owner_url.set(username="pathodesk_test_app", password=password)
        actor = uuid4()
        with self.committed_schema() as owner_transaction:
            with owner_transaction() as connection:
                schema = connection.scalar(text("SELECT current_schema()"))
                grant_database_access(connection, schema=schema, application_role=app_url.username)
                connection.execute(insert(Base.metadata.tables["users"]).values(
                    id=actor, username=DATASET_ACTOR_USERNAME, first_name="Synthetic", last_name="Development", is_active=True,
                ))
            settings = RuntimeDatabaseSettings(app_url, schema, ZoneInfo("Europe/Berlin"))
            with patch.dict(os.environ, {
                "PATHODESK_DATABASE_ENABLED": "1",
                "PATHODESK_ISSUING_AUTHORITIES": json.dumps([
                    {"system": "urn:one", "name": "Synthetic Hospital MRN"},
                    {"system": "urn:two", "name": "Synthetic Hospital EHR"},
                    {"system": "urn:race", "name": "Synthetic Concurrent System"},
                    {"system": "urn:synthetic:browser", "name": "Synthetic Browser Hospital"},
                ]),
            }), authenticated_fixture(actor, roles=roles), patch("pathodesk.api_database.RuntimeDatabaseSettings.from_environment", return_value=settings):
                yield owner_transaction, actor

    def test_appearance_migration_preserves_existing_reading_sizes(self):
        connection = self.connection
        command.downgrade(self.migration, "0015_fhir_interoperability")
        sizes = ["compact", "comfortable", "large", "extra-large"]
        for size in sizes:
            identity = uuid4()
            connection.execute(insert(Base.metadata.tables["users"]).values(
                id=identity, username=size, first_name="Synthetic", last_name="Preferences", is_active=True))
            connection.execute(text("INSERT INTO workspace_preferences (user_id, reading_size) VALUES (:user, :size)"),
                               {"user": identity, "size": size})
        command.upgrade(self.migration, "head")
        rows = connection.execute(text("SELECT reading_size, appearance, sidebar_expanded FROM workspace_preferences"))
        self.assertCountEqual(rows, [(size, "hematoxylin-light", True) for size in sizes])

    def test_case_registry(self):
        from time import perf_counter
        from pathodesk.authentication import Principal, authenticated
        from pathodesk.permissions import ROLE_DEFAULTS

        with self.persistent_environment(("Pathologist",)) as (owner, actor), TestClient(app) as client:
            tables = Base.metadata.tables
            size = int(os.getenv("PATHODESK_REGISTRY_SAMPLE", "105"))
            with owner() as connection:
                patient = connection.scalar(insert(tables["patients"]).values(
                    first_name="Synthetic", middle_names="Marie", last_name="Example-L\u00f3pez",
                    birth_date=date(1990, 1, 1), revision=1).returning(tables["patients"].c.id))
                connection.execute(insert(tables["patient_identifiers"]), [
                    dict(patient_id=patient, system=LAB_SYSTEM, value=format_lab_identifier(105)),
                    dict(patient_id=patient, system="urn:one", value="0000123456789")])
                outside = uuid4()
                connection.execute(insert(tables["laboratories"]).values(id=outside, name="Synthetic other lab"))
                foreign = connection.scalar(insert(tables["patients"]).values(
                    first_name="Outside", last_name="Laboratory", laboratory_id=outside,
                    birth_date=date(1990, 1, 1), revision=1).returning(tables["patients"].c.id))
                other = connection.scalar(insert(tables["cases"]).values(
                    patient_id=foreign, accession_number="OUTSIDE").returning(tables["cases"].c.id))
                connection.execute(insert(tables["reports"]).values(case_id=other, status="draft"))
                patients = [patient]
                if size > 200:
                    patients.extend(connection.scalars(insert(tables["patients"]).returning(tables["patients"].c.id), [
                        dict(first_name="Synthetic", last_name=f"Registry {i}", birth_date=date(1990, 1, 1),
                             revision=1) for i in range(size // 3)]))
                directory_user = uuid4()
                connection.execute(insert(tables["users"]).values(
                    id=directory_user, username="synthetic_directory", first_name="Test",
                    last_name="Pathologist", is_active=True, synthetic_access=True))
                ids = [uuid4() for _ in range(size)]
                connection.execute(insert(tables["cases"]), [
                    dict(id=value, patient_id=patients[i % len(patients)], accession_number=f"2026-{i:06}",
                         date_received=date(2026, 1, 1) if i else None)
                    for i, value in enumerate(ids)])
                connection.execute(insert(tables["reports"]), [
                    dict(case_id=value, status="draft" if i % 2 else "in_progress",
                         assigned_pathologist_id=directory_user if i == 2 else actor if i % 3 else None)
                    for i, value in enumerate(ids)])
                connection.execute(insert(tables["specimens"]), [
                    dict(case_id=value, position=j, identifier=str(j), specimen_name=name)
                    for i, value in enumerate(ids)
                    for j, name in enumerate(["Colon biopsy", "Gallbladder"][:1 + i % 2])])
            def clinical_state():
                with owner() as connection:
                    return [connection.execute(select(tables[name]).order_by(tables[name].c.id)).all()
                            for name in ("cases", "reports", "specimens")] + [
                        connection.execute(select(tables[name])).all()
                        for name in ("editing_locks", "report_drafts", "recent_reports")]

            before_search = clinical_state()
            url = "/api/persistent/case-registry/search"

            def query(**criteria):
                before = perf_counter()
                response = client.post(url, json=criteria)
                self.assertEqual(response.status_code, 200, response.text[:300])
                if size > 200:
                    print(list(criteria), round((perf_counter() - before)*1000), len(response.content))
                return response.json()

            count_url = "/api/persistent/case-registry/count"

            def total(**criteria):
                before = perf_counter()
                response = client.post(count_url, json=criteria)
                self.assertEqual(response.status_code, 200, response.text[:300])
                if size > 200:
                    print("Count", list(criteria), round((perf_counter() - before) * 1000), "ms", flush=True)
                return response.json()["count"]

            if size > 200:
                from sqlalchemy import event
                from sqlalchemy.engine import Engine

                def inspect_plan(conn, cursor, statement, params, context, many):
                    if "count(cases.id)" in statement:
                        cursor.execute("EXPLAIN (ANALYZE, BUFFERS) " + statement, params)
                        print("\n".join(line[0] for line in cursor), flush=True)

                event.listen(Engine, "before_cursor_execute", inspect_plan)
                try:
                    self.assertEqual(total(), size)
                    self.assertEqual(total(search="gALLbLADDER"), size // 2)
                finally:
                    event.remove(Engine, "before_cursor_execute", inspect_plan)

            batch = query()
            self.assertEqual(batch["laboratory_timezone"], os.environ.get("PATHODESK_LAB_TIMEZONE", "Europe/Berlin"))
            self.assertEqual(total(), size)
            self.assertEqual(total(view="mine"), sum(i % 3 != 0 and i != 2 for i in range(size)))
            self.assertEqual(total(view="unassigned"), (size + 2) // 3)
            for received in (dict(start="2026-01-01"), dict(end="2026-01-01"),
                             dict(start="2026-01-01", end="2026-01-01")):
                self.assertEqual(total(**received), size - 1)
                self.assertTrue(all(row["received"] == "2026-01-01" for row in query(**received)["rows"]))
            for endpoint in (url, count_url):
                for field in ("start", "end"):
                    self.assertEqual(client.post(endpoint, json={field: "9999-12-31"}).status_code, 422)
            self.assertEqual(total(search="Outside"), 0)
            self.assertEqual(total(materials=["Colon biopsy", "Gallbladder"]), size)
            self.assertEqual(len(batch["rows"]), 50)
            cursor = batch["cursor"]
            self.assertTrue(cursor)
            self.assertFalse({row["id"] for row in batch["rows"]} &
                             {row["id"] for row in query(cursor=cursor)["rows"]})
            for bad in (dict(cursor=cursor + "x"), dict(cursor=cursor, view="mine"),
                        dict(search="x " * 11), dict(sort="notes"), dict(start="2026-02-01", end="2026-01-01")):
                self.assertEqual(client.post(url, json=bad).status_code, 422)
            self.assertTrue(all(not row["assigned_pathologist_id"] for row in query(view="unassigned")["rows"]))
            for term in ("Marie example-l\u00f3pez", "LAB-105", "0000123456789", "Example synthetic",
                         "01.01.1990", "2026-01-01", "colon biopsy", "Unassigned",
                         "in progress", "2026-000001", "development"):
                self.assertTrue(query(search=term)["rows"], term)
            for term in ("Outside", "123456789", "%", "_", "' OR 1=1"):
                self.assertFalse(query(search=term)["rows"])
            filtered = query(view="mine", search="gallBLADDER", statuses=["draft"], materials=["Colon biopsy"],
                             start="2026-01-01", end="2026-01-01", assignee=str(actor))
            self.assertEqual(total(view="mine", search="gallBLADDER", statuses=["draft"], materials=["Colon biopsy"],
                                   start="2026-01-01", end="2026-01-01", assignee=str(actor)),
                             sum(i % 2 == 1 and i % 3 != 0 for i in range(size)))
            self.assertTrue(filtered["rows"])
            for row in filtered["rows"]:
                self.assertEqual(row["materials"], ["Colon biopsy", "Gallbladder"])
                self.assertEqual(row["assigned_pathologist_id"], str(actor))
            choices = "/api/persistent/case-registry/options"
            for category, name in (("pathologist", "Test Pathologist"), ("material", "Gallbladder")):
                self.assertTrue(client.post(choices, json={"category": category}).json())
                for term in (name[:4].lower(), name[:4].upper(), name[:4].swapcase(), name.upper(), f"  {name}  "):
                    options = client.post(choices, json={"category": category, "search": term})
                    self.assertEqual(options.status_code, 200)
                    self.assertEqual(options.json(), [{"id": str(directory_user) if category == "pathologist" else name,
                                                       "name": name}])
            for sort in ("accession", "received", "material", "status", "patient", "pathologist"):
                for descending in (True, False):
                    found = []
                    token = None
                    while True:
                        page = query(sort=sort, descending=descending, cursor=token)
                        found.extend(row["id"] for row in page["rows"])
                        token = page["cursor"]
                        if not token or size > 200:
                            break
                        self.assertLess(len(found), size)
                    if size <= 200:
                        self.assertCountEqual(found, map(str, ids))
            roles = ("Pathologist", "Administrator")
            combined = Principal(actor, "Synthetic", roles, frozenset().union(*(ROLE_DEFAULTS[r] for r in roles)))
            with patch.dict(app.dependency_overrides, {authenticated: lambda: combined}):
                self.assertTrue(query(view="mine")["rows"])
                self.assertTrue(client.get("/api/persistent/cases", params={"accession": "2026-000001"}).json())
            for role in ("Administrator", "External Clinician", "Accessioning Staff", "Pathologist"):
                identity = uuid4() if role == "Pathologist" else actor
                principal = Principal(identity, "Synthetic", (role,), frozenset(ROLE_DEFAULTS[role]))
                with patch.dict(app.dependency_overrides, {authenticated: lambda: principal}):
                    if role in ("Administrator", "External Clinician"):
                        self.assertEqual(client.post(url, json={}).status_code, 403)
                        self.assertEqual(client.post(count_url, json={}).status_code, 403)
                        self.assertEqual(client.post(url, json={"cursor": cursor}).status_code, 403)
                        self.assertEqual(client.post("/api/persistent/case-registry/options",
                                                     json={"category": "material"}).status_code, 403)
                    elif role == "Accessioning Staff":
                        self.assertIsNone(query()["rows"][0]["report_id"])
                        self.assertFalse(query(search="Draft")["rows"])
                        self.assertEqual(total(search="Draft"), 0)
                        self.assertEqual(client.post(count_url, json={"statuses": ["draft"]}).status_code, 403)
                        self.assertEqual(client.post(count_url, json={"view": "mine"}).status_code, 403)
                        self.assertEqual(client.post(url, json={"sort": "status"}).status_code, 403)
                    else:
                        self.assertEqual(client.post(url, json={"cursor": cursor}).status_code, 422)

            self.assertEqual(clinical_state(), before_search)

    def test_workspace_preferences_and_account_directory_are_user_scoped(self):
        from pathodesk.authentication import Principal, authenticated

        with self.persistent_environment() as (owner, actor):
            ordinary, privileged = uuid4(), uuid4()
            with owner() as connection:
                tables = Base.metadata.tables
                for user_id, first, role in (
                    (ordinary, "Ordinary", "Pathologist"),
                    (privileged, "Privileged", "Administrator"),
                ):
                    connection.execute(insert(tables["users"]).values(
                        id=user_id, username=str(user_id), first_name=first, last_name="Synthetic",
                        is_active=True, synthetic_access=True, oidc_issuer=TEST_AUTH["PATHODESK_OIDC_ISSUER"],
                        oidc_subject=str(user_id),
                    ))
                    role_id = connection.scalar(select(tables["roles"].c.id).where(tables["roles"].c.name == role))
                    connection.execute(insert(tables["user_roles"]).values(user_id=user_id, role_id=role_id))
            preferences = "/api/workspace/preferences"
            default = {"reading_size": "comfortable", "appearance": "hematoxylin-light", "sidebar_expanded": True}
            directory = "/api/administration/users"
            with TestClient(app) as client:
                self.assertEqual(client.get(preferences).json(), default)
                for appearance in ("hematoxylin-light", "hematoxylin-dark", "hematoxylin-system",
                                   "eosin-light", "eosin-dark", "eosin-system"):
                    response = client.put(preferences, json={"appearance": appearance})
                    self.assertEqual(response.json(), {**default, "appearance": appearance})
                changes = ({"reading_size": "large"}, {"sidebar_expanded": False})
                barrier = Barrier(2)

                def save_preference(change):
                    barrier.wait(timeout=10)
                    return client.put(preferences, json=change).status_code

                with ThreadPoolExecutor(max_workers=2) as executor:
                    self.assertEqual(list(executor.map(save_preference, changes)), [200, 200])
                expected = {"reading_size": "large", "appearance": "eosin-system", "sidebar_expanded": False}
                self.assertEqual(client.put(preferences, json={}).json(), expected)
                self.assertEqual(client.put(preferences, json={"reading_size": "huge"}).status_code, 422)
                self.assertEqual(client.put(preferences, json={"appearance": "custom"}).status_code, 422)
                self.assertEqual(client.put(preferences, json={"user_id": str(privileged)}).status_code, 422)
                self.assertEqual({row["id"] for row in client.get(directory).json()}, {str(ordinary), str(privileged)})
                self.assertEqual(client.get("/api/administration/development").json(), {
                    "patients": 0, "cases": 0, "specimens": 0, "reports": 0, "maintenance": False,
                })
                with patch.dict(app.dependency_overrides, {
                    authenticated: lambda: Principal(privileged, "Synthetic Administrator", ("Administrator",),
                                                     frozenset({"account.directory"})),
                }):
                    self.assertEqual(client.get(preferences).json(), default)
                    response = client.get(directory, params={"name": "ORDINARY", "status": "active", "role": "Pathologist"})
                    self.assertEqual([row["id"] for row in response.json()], [str(ordinary)])
                    self.assertEqual(client.get(directory, params={"role": "Administrator"}).json(), [])
                    self.assertEqual(client.get("/api/administration/development").status_code, 403)
                    self.assertEqual(client.get("/api/workspace/recent").status_code, 403)
                    self.assertEqual(client.get("/api/persistent/patients").status_code, 403)
                with patch.dict(app.dependency_overrides, {
                    authenticated: lambda: Principal(ordinary, "Synthetic Pathologist", ("Pathologist",),
                                                     frozenset({"report.read"})),
                }):
                    self.assertEqual(client.get(directory).status_code, 403)
                    self.assertEqual(client.get(preferences).json(), default)
                self.assertEqual(client.get(preferences).json(), expected)
            with TestClient(app) as restarted:
                self.assertEqual(restarted.get(preferences).json(), expected)

    def test_account_invitation_and_recovery_with_restricted_database_login(self):
        from time import time
        from fastapi import Request
        from pathodesk.authentication import Principal, authenticated
        from pathodesk.permissions import PERMISSIONS

        with self.persistent_environment() as (owner, actor):
            user_table = Base.metadata.tables["users"]
            roles_table = Base.metadata.tables["roles"]
            memberships = Base.metadata.tables["user_roles"]
            with owner() as connection:
                connection.execute(update(user_table).where(user_table.c.id == actor).values(
                    synthetic_access=True, oidc_issuer=TEST_AUTH["PATHODESK_OIDC_ISSUER"], oidc_subject=str(actor),
                ))
                admin = connection.scalar(select(roles_table.c.id).where(roles_table.c.name == "Development Superadmin"))
                connection.execute(insert(memberships).values(user_id=actor, role_id=admin))

            fresh = False

            def identity(request: Request):
                request.state.auth_time = time() if fresh else time() - 301
                return Principal(actor, "Synthetic administrator", ("Development Superadmin",), PERMISSIONS)

            with (
                patch.dict(app.dependency_overrides, {authenticated: identity}),
                TestClient(app) as client,
                patch("pathodesk.api_accounts.KeycloakAdministration") as factory,
            ):
                provider = factory.return_value
                provider.issuer = TEST_AUTH["PATHODESK_OIDC_ISSUER"]
                provider.provision.return_value = str(uuid4())
                invitation_id = str(uuid4())
                command = {"invitation_id": invitation_id, "first_name": "Synthetic", "last_name": "Invite",
                           "email": "invite@example.invalid", "roles": ["Pathologist"]}
                url = "/api/administration"
                self.assertEqual(client.post(url + "/invitations", json=command).json()["detail"]["code"],
                                 "fresh_authentication_required")
                fresh = True
                self.assertEqual(client.post(url + "/invitations", json={**command, "roles": ["Development Superadmin"]})
                                 .json()["detail"]["code"], "role_assignment_denied")
                provider.provision.side_effect = ClinicalError(502, "identity_provider_failed")
                self.assertEqual(client.post(url + "/invitations", json=command).status_code, 502)
                self.assertEqual(client.get(url + "/users", params={"name": "Invite"}).json(), [])
                provider.provision.side_effect = None
                first = client.post(url + "/invitations", json=command)
                self.assertEqual(first.status_code, 200, first.text)
                second = client.post(url + "/invitations", json=command)
                self.assertEqual(second.status_code, 200, second.text)
                self.assertNotEqual(first.json()["activation_code"], second.json()["activation_code"])
                self.assertEqual(provider.provision.call_count, 2)
                self.assertEqual(client.post(url + "/invitations", json={**command, "invitation_id": str(uuid4())})
                                 .json()["detail"]["code"], "account_email_in_use")

                password = "Synthetic-fixture-only"
                headers = {"origin": TEST_AUTH["PATHODESK_WEB_ORIGIN"]}
                self.assertEqual(client.post(url + "/activate", json={
                    "token": second.json()["activation_code"], "password": password,
                }).status_code, 403)
                self.assertEqual(client.post(url + "/activate", headers=headers, json={
                    "token": first.json()["activation_code"], "password": password,
                }).status_code, 404)
                activation = {"token": second.json()["activation_code"], "password": password}
                self.assertEqual(client.post(url + "/activate", headers=headers, json=activation).status_code, 204)
                self.assertEqual(client.post(url + "/activate", headers=headers, json=activation).status_code, 404)
                provider.password.assert_called_once_with(provider.provision.return_value, password)

                target = url + "/users/" + invitation_id
                row = client.get(url + "/users", params={"name": "Invite"}).json()[0]
                edit = {key: value for key, value in command.items() if key != "invitation_id"}
                edit.update(expected_modified_at=row["modified_at"], roles=["Pathologist", "Accessioning Staff"])
                self.assertEqual(client.put(target, json=edit).status_code, 204)
                self.assertEqual(client.put(target, json=edit).json()["detail"]["code"], "account_changed")
                verified = {"identity_verified": True, "reason": "Synthetic workflow verification"}
                self.assertEqual(client.post(url + f"/users/{actor}/status/false", json=verified).status_code, 403)
                self.assertEqual(client.post(target + "/status/false", json=verified).status_code, 204)
                self.assertEqual(client.post(target + "/status/true", json=verified).status_code, 204)
                recovered = client.post(target + "/recovery", json={**verified, "reset_mfa": True})
                self.assertEqual(recovered.status_code, 200, recovered.text)
                provider.remove_otp.assert_called_once_with(provider.provision.return_value)
                self.assertEqual(client.post(target + "/status/true", json=verified).status_code, 409)
                self.assertEqual(client.post(url + "/demo/approvals", json={
                    "confirmation": "pathodesk_demo", "fingerprint": "fixture", "operation": "reset",
                }).status_code, 403)
                with owner() as connection:
                    flags = connection.execute(select(user_table.c.is_active, user_table.c.session_generation)
                                               .where(user_table.c.id == UUID(invitation_id))).one()
                    self.assertEqual(flags, (False, 4))
                    activations = Base.metadata.tables["account_activations"]
                    connection.execute(update(activations).where(activations.c.user_id == UUID(invitation_id))
                                       .values(expires_at=datetime.now(timezone.utc) - timedelta(seconds=1)))
                self.assertEqual(client.post(url + "/activate", headers=headers, json={
                    "token": recovered.json()["activation_code"], "password": password,
                }).status_code, 404)
                self.assertEqual(client.post(target + "/status/false", json=verified).status_code, 204)
                recovery = client.post(target + "/recovery", json=verified).json()
                self.assertTrue(recovery["suspended"])
                self.assertEqual(recovery["roles"], ["Accessioning Staff", "Pathologist"])
                response = client.post(url + "/activate", headers=headers, json={
                    "token": recovery["activation_code"], "password": password,
                })
                self.assertEqual(response.json(), {"can_sign_in": False})
                provider.update.assert_called_with(provider.provision.return_value, enabled=False)
                row = client.get(url + "/users", params={"status": "suspended", "name": "Invite"}).json()[0]
                self.assertFalse(row["active"])
                self.assertIsNone(row["credential_state"])
                self.assertEqual(client.post(target + "/status/true", json=verified).status_code, 204)
                provider.update.assert_called_with(provider.provision.return_value, enabled=True)

    @skipUnless(os.environ.get("PATHODESK_PG_BIN"), "Set PATHODESK_PG_BIN to run native PostgreSQL backup recovery")
    def test_native_backup_recovers_disposable_schema(self):
        import subprocess
        from statistics import median
        from tempfile import TemporaryDirectory
        from time import perf_counter

        from pathodesk.api import library
        from pathodesk.clinical_commands import DirectRegisterSpecimen
        from pathodesk.synthetic_dataset import populate, provision_organizations
        from pathodesk.synthetic_plan import build_plan

        owner_url = make_url(os.environ["PATHODESK_TEST_DATABASE_URL"])
        self.assertEqual((owner_url.database, owner_url.username), ("pathodesk_test", "pathodesk_test_runner"))
        self.assertIn(owner_url.host, ("localhost", "127.0.0.1", "::1"))
        self.assertFalse(owner_url.query)
        self.assertIsNone(owner_url.password, "Provide credentials through libpq instead of the backup command.")
        address = ["-h", owner_url.host, "-p", str(owner_url.port or 5432), "-U", owner_url.username,
                   "-d", owner_url.database, "-w"]
        binaries = Path(os.environ["PATHODESK_PG_BIN"])
        executable_suffix = ".exe" if os.name == "nt" else ""

        def native(program, arguments):
            result = subprocess.run([str(binaries / (program + executable_suffix)), *address, *arguments],
                                    capture_output=True, timeout=60, check=False)
            self.assertEqual(result.returncode, 0, f"{program} failed ({result.returncode}): "
                             f"{result.stderr.decode(errors='replace')[-1600:]}")

        with self.persistent_environment() as (owner, actor), TemporaryDirectory() as output:
            settings = RuntimeDatabaseSettings.from_environment()
            schema = settings.schema
            self.assertRegex(schema, r"^pathodesk_test_[0-9a-f]{32}$")
            runtime = DatabaseRuntime(settings)
            try:
                with owner() as connection:
                    provision_organizations(connection)
                    archive_templates(connection, library)
                populate(runtime, "test", 81, build_plan(81, 8, 12), Path(output) / "index.json", progress=lambda _: None)
            finally:
                runtime.close()
            tables = Base.metadata.tables
            with owner() as connection:
                report, case = connection.execute(select(tables["reports"].c.id, tables["reports"].c.case_id).limit(1)).one()
                specimen = connection.scalar(select(tables["specimens"].c.id).where(tables["specimens"].c.case_id == case))
                instant = datetime.now(timezone.utc)
                version = connection.scalar(insert(tables["report_versions"]).values(
                    report_id=report, case_id=case, version_number=1, completed_at=instant, completed_by=actor,
                    reporting_pathologist_name="Synthetic Recovery",
                    patient_snapshot={"name": "Synthetic snapshot"}, case_snapshot={"case": "Synthetic recovery fixture"},
                    letterhead_snapshot={}, template_contributions_snapshot=[], review_state_snapshot={},
                ).returning(tables["report_versions"].c.id))
                connection.execute(insert(tables["specimen_findings"]).values(
                    report_version_id=version, specimen_id=specimen, case_id=case, specimen_identifier="A",
                    specimen_name="Biopsy", position=0, gross_description="Synthetic historical gross findings.",
                ))
                connection.execute(update(tables["report_versions"]).where(tables["report_versions"].c.id == version)
                                   .values(sealed_at=instant))
                connection.execute(insert(tables["report_version_authorizations"]).values(
                    report_version_id=version, authorized_at=instant, authorized_by=actor,
                    issued_at=instant, issued_by=actor,
                ))

            def inventory(connection):
                counts = {name: connection.scalar(select(text("count(*)")).select_from(table))
                          for name, table in tables.items()}
                sequence = connection.execute(text("SELECT last_value, is_called FROM laboratory_patient_sequence")).one()
                drafts = connection.execute(select(tables["report_drafts"].c.report_id, tables["report_drafts"].c.payload)
                                            .order_by(tables["report_drafts"].c.report_id)).all()
                counters = connection.execute(select(tables["accession_counters"]).order_by(
                    tables["accession_counters"].c.registration_year)).all()
                protected = {name: connection.execute(select(tables[name]).order_by(tables[name].c.id)).all()
                             for name in ("patients", "cases", "specimens", "template_versions", "audit_events", "report_versions")}
                return counts, sequence, drafts, counters, protected

            with owner() as connection:
                before = inventory(connection)
            backup = str(Path(output) / "disposable-schema.dump")
            native("pg_dump", ["--format=custom", "--no-owner", "--no-privileges", "--schema", schema, "--file", backup])
            # Only the UUID-named schema created by persistent_environment is replaced.
            with owner() as connection:
                connection.execute(DropSchema(schema, cascade=True))
            native("pg_restore", ["--exit-on-error", "--single-transaction", "--no-owner", "--no-privileges", backup])
            with owner() as connection:
                self.assertEqual(inventory(connection), before)
                command.check(self.config(connection, schema))
                grant_database_access(connection, schema=schema, application_role=settings.url.username)
            recovered = DatabaseRuntime(settings)
            try:
                recovered.verify_ready()
                with recovered.session() as session:
                    self.assertEqual(session.scalar(select(tables["specimen_findings"].c.gross_description)),
                                     "Synthetic historical gross findings.")
                    self.assertEqual(session.scalar(current_issued_version(report)), version)
                with recovered.session() as session:
                    created = clinical_patients.register_patient(session, RegisterPersistentPatient(
                        first_name="Synthetic", last_name="After Restore", birth_date=date(1981, 1, 1),
                    ), actor, date(2026, 12, 7))
                with recovered.session() as session:
                    registered = clinical_cases.register_case(session, created["id"], RegisterCase(
                        date_received=date(2025, 10, 1),
                    ), actor, settings.lab_timezone)
                    specimen = clinical_drafts.register_specimen(session, registered["id"], DirectRegisterSpecimen(
                        specimen_name="Synthetic recovery biopsy",
                    ), actor, settings.lab_timezone)
                    self.assertTrue(specimen["identifier"].endswith("-A"))
                operations = {key: [] for key in ("patient", "case", "specimen", "save")}

                def measured(key, operation, *args):
                    start = perf_counter()
                    result = operation(*args)
                    operations[key].append((perf_counter() - start) * 1000)
                    return result

                with recovered.session() as session:
                    for number in range(5):
                        person = measured("patient", clinical_patients.register_patient, session,
                                          RegisterPersistentPatient(first_name="Synthetic", last_name=f"Timing {number}",
                                                                    birth_date=date(1980, 1, number + 1)),
                                          actor, date(2026, 12, 7))
                        case = measured("case", clinical_cases.register_case, session, person["id"],
                                        RegisterCase(date_received=date(2025, 10, 1)), actor, settings.lab_timezone)
                        measured("specimen", clinical_drafts.register_specimen, session, case["id"],
                                 DirectRegisterSpecimen(specimen_name="Synthetic timing biopsy"), actor, settings.lab_timezone)
                        report = case["report_id"]
                        lease = clinical_drafts.acquire_lease(session, report, actor)["lease_id"]
                        draft = clinical_drafts.create_draft(session, report, actor, lease)
                        measured("save", clinical_drafts.save_draft, session, report, SavePersistentDraft(
                            lease_id=lease, revision=draft["revision"], draft=draft["draft"],
                        ), actor)
                        clinical_drafts.release_lease(session, report, actor, lease)
                print("Disposable write timings (ms; 5 samples, median/max): " +
                      ", ".join(f"{key} {median(values):.1f}/{max(values):.1f}" for key, values in operations.items()))
            finally:
                recovered.close()

    def test_synthetic_dataset_counts_replay_and_interruption(self):
        from tempfile import TemporaryDirectory

        from pathodesk.api import library
        from pathodesk.numbering import valid_accession
        from pathodesk import synthetic_dataset
        from pathodesk.synthetic_dataset import populate, provision_organizations
        from pathodesk.synthetic_plan import build_plan

        with self.persistent_environment() as (owner, actor), TemporaryDirectory() as directory:
            with owner() as connection:
                provision_organizations(connection)
                provision_organizations(connection)
                archive_templates(connection, library)
            settings = RuntimeDatabaseSettings.from_environment()
            runtime = DatabaseRuntime(settings)
            try:
                tables = Base.metadata.tables
                with runtime.session() as session:
                    before = session.scalar(select(text("count(*)")).select_from(tables["patients"]))
                # Preserve a separately registered synthetic record.
                with runtime.session() as session:
                    existing = clinical_patients.register_patient(session, RegisterPersistentPatient(
                        first_name="Synthetic", last_name="Existing", birth_date=date(1980, 1, 1),
                    ), actor, date(2025, 10, 1))
                index = Path(directory) / "default.json"
                plan = build_plan(13)
                manifest = populate(runtime, "test", 13, plan, index, progress=lambda _: None)
                self.assertIsNotNone(manifest)
                self.assertIsNone(populate(runtime, "test", 13, plan, index, progress=lambda _: None))
                self.assertEqual(json.loads(index.read_text(encoding="utf-8"))["state"], "complete")
                with runtime.session() as session:
                    for table, count in (("patients", before + 101), ("cases", 250), ("specimens", 600),
                                         ("reports", 250), ("report_drafts", 250), ("organizations", 5),
                                         ("report_versions", 0)):
                        self.assertEqual(session.scalar(select(text("count(*)")).select_from(tables[table])), count, table)
                    self.assertEqual(session.scalar(select(tables["patients"].c.last_name)
                                                    .where(tables["patients"].c.id == existing["id"])), "Existing")
                    accessions = list(session.scalars(select(tables["cases"].c.accession_number)))
                    self.assertTrue(all(map(valid_accession, accessions)))
                    self.assertEqual(len(set(accessions)), 250)
                    case = manifest["patients"][0]["cases"][0]
                    specimens = list(session.scalars(select(tables["specimens"].c.identifier).join(tables["cases"])
                                      .where(tables["cases"].c.accession_number == case["accession"])
                                      .order_by(tables["specimens"].c.position)))
                    self.assertTrue(specimens[25].endswith("-Z"))
                    self.assertTrue(specimens[26].endswith("-AA"))
                    drafts = [ReportDraft.model_validate(payload["draft"]) for payload in
                              session.scalars(select(tables["report_drafts"].c.payload))]
                    self.assertTrue(any(item.diagnosis_review_required for item in drafts))
                    forms = [form for item in drafts for form in item.template_contributions]
                    self.assertEqual(len(forms), manifest["template_contributions"])
                    if "g085_general_mucosal_biopsy_gross" in library:
                        self.assertGreater(len(forms), 0)
                    self.assertTrue(all(item.signature is None for item in drafts))
                with TestClient(app, client=("127.0.0.1", 50000)) as client:
                    url = f"/api/persistent/patients/{manifest['patients'][0]['patient_id']}/cases"
                    first, rest = client.get(url).json(), client.get(url, params={"offset": 25}).json()
                    self.assertEqual((len(first), len(rest)), (25, 3))
                    self.assertEqual(len({case["id"] for case in [*first, *rest]}), 28)
                partial_index = Path(directory) / "interrupted.json"
                with patch("pathodesk.synthetic_dataset._write_case", side_effect=KeyboardInterrupt):
                    with self.assertRaises(KeyboardInterrupt):
                        populate(runtime, "test", 904, build_plan(904, 8, 12), partial_index)
                with self.assertRaisesRegex(ValueError, "interrupted dataset"):
                    populate(runtime, "test", 904, build_plan(904, 8, 12), partial_index)
                # An interruption at a case boundary can resume without registering the same patient twice.
                interrupted_id = json.loads(partial_index.read_text(encoding="utf-8"))["patients"][0]["patient_id"]
                plan = build_plan(904, 8, 12)
                original_write = synthetic_dataset._write_case

                def stop_after_case(*args, **kwargs):
                    if args[5] == 1:
                        raise KeyboardInterrupt
                    return original_write(*args, **kwargs)

                with patch("pathodesk.synthetic_dataset._write_case", side_effect=stop_after_case):
                    with self.assertRaises(KeyboardInterrupt):
                        populate(runtime, "test", 904, plan, partial_index, resume=True)
                recovered = json.loads(partial_index.read_text(encoding="utf-8"))
                self.assertEqual(len(recovered["patients"]), 1)
                self.assertEqual(recovered["patients"][0]["patient_id"], interrupted_id)
                self.assertEqual(len(recovered["patients"][0]["cases"]), 1)
            finally:
                runtime.close()

    @skipUnless(os.environ.get("PATHODESK_TEST_BROWSER") == "1", "Disposable PostgreSQL browser verification not requested")
    def test_persistent_editor_in_browser(self):
        import shutil
        import socket
        import subprocess
        import threading
        from time import monotonic, sleep

        import uvicorn

        npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
        self.assertIsNotNone(npm, "Node.js and frontend dependencies are required")
        root = Path(__file__).resolve().parents[1]
        with self.persistent_environment(roles=("Development Superadmin", "Pathologist")) as (owner, _), socket.socket() as listener:
            from pathodesk.api import library

            with owner() as connection:
                archive_templates(connection, library)
            listener.bind(("127.0.0.1", 0))
            port = listener.getsockname()[1]
            server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
            thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
            thread.start()
            try:
                deadline = monotonic() + 10
                while thread.is_alive() and not server.started and monotonic() < deadline:
                    sleep(0.05)
                self.assertTrue(server.started, "Disposable API did not start")
                environment = {key: value for key, value in os.environ.items()
                               if key not in {"PGPASSWORD", "PATHODESK_TEST_RUNTIME_PASSWORD",
                                              "PATHODESK_TEST_DATABASE_URL", "PATHODESK_DATABASE_URL",
                                              "PATHODESK_OIDC_CLIENT_SECRET"}}
                environment["PATHODESK_PLAYWRIGHT_DISPOSABLE_API"] = f"http://127.0.0.1:{port}"
                with socket.socket() as frontend_port:
                    frontend_port.bind(("127.0.0.1", 0))
                    environment["PATHODESK_PLAYWRIGHT_WEB_PORT"] = str(frontend_port.getsockname()[1])
                result = subprocess.run(
                    [npm, "--prefix", "frontend", "test", "--", "persistentLive.spec.ts"],
                    env=environment, cwd=root, timeout=100, check=False,
                )
                self.assertEqual(result.returncode, 0)
            finally:
                server.should_exit = True
                thread.join(timeout=10)
            self.assertFalse(thread.is_alive())
            with TestClient(app, client=("127.0.0.1", 50000)) as restarted:
                patients = restarted.get("/api/persistent/patients", params={"given": "Synthetic"}).json()
                self.assertEqual(len(patients), 1)
                self.assertEqual(patients[0]["identifiers"][0]["value"], format_lab_identifier(1))
                self.assertEqual(patients[0]["identifiers"][1]["system"], "urn:synthetic:browser")
                cases = restarted.get(f"/api/persistent/patients/{patients[0]['id']}/cases").json()
                self.assertEqual(len(cases), 1)
                draft = restarted.get(f"/api/persistent/reports/{cases[0]['report_id']}/draft").json()["draft"]
                self.assertEqual(draft["sections"]["comments"], "Synthetic restart verification 🧪.")

    def test_shared_auth_state_concurrency_restart_expiry_and_temporary_lock(self):
        from secrets import token_urlsafe
        from time import time
        from pathodesk.auth_store import AuthStore
        from pathodesk.authentication import Settings
        from pathodesk.temporary_workspaces import TemporaryWorkspaces

        with self.persistent_environment() as (owner, actor), TestClient(app):
            runtime = app.state.database
            other_runtime = DatabaseRuntime(runtime.settings)
            self.addCleanup(other_runtime.close)
            settings = Settings.from_environment()
            first = app.state.authentication.store
            second = AuthStore(other_runtime, settings.session_key, settings.issuer, settings.client_id, settings.origin)
            pending = token_urlsafe(32)
            first.put("login", pending, {"verifier": "private-pkce-verifier"}, time() + 60)
            with ThreadPoolExecutor(max_workers=2) as pool:
                results = list(pool.map(lambda store: store.read("login", pending, consume=True), [first, second]))
            self.assertCountEqual(results, [None, {"verifier": "private-pkce-verifier"}])

            key = token_urlsafe(32)
            payload = {"user_id": str(actor), "access_token": "private-access-token", "csrf": "private-csrf"}
            first.put("session", key, payload, time() + 60)
            with owner() as connection:
                row = connection.execute(select(Base.metadata.tables["browser_auth_state"])).one()
                self.assertNotEqual(row.key_hash, key.encode())
                self.assertNotIn(b"private-access-token", row.ciphertext)
                self.assertNotIn(b"private-csrf", row.ciphertext)
            self.assertEqual(second.read("session", key), payload)
            wrong_key = AuthStore(other_runtime, bytes([1]) * 32, settings.issuer, settings.client_id, settings.origin)
            with self.assertRaises(DatabaseFailure):
                wrong_key.read("session", key)
            wrong_origin = AuthStore(other_runtime, settings.session_key, settings.issuer, settings.client_id,
                                     "http://127.0.0.1:15174")
            self.assertIsNone(wrong_origin.read("session", key))
            with ThreadPoolExecutor(max_workers=2) as pool:
                futures = [pool.submit(first.confirm, key, activity=True), pool.submit(second.revoke, key)]
                for future in futures:
                    future.result()
            self.assertFalse(first.confirm(key, activity=True))
            self.assertIsNone(second.read("session", key))

            first.put("login", pending, {"verifier": "expired"}, time() - 1)
            first.put("session", key, payload, time() + 60)
            with owner() as connection:
                table = Base.metadata.tables["browser_auth_state"]
                connection.execute(update(table).where(table.c.kind == "session").values(
                    valid_until=func.now() - text("interval '1 second'")
                ))
            self.assertFalse(second.confirm(key, activity=True))
            self.assertIsNone(first.read("login", pending, consume=True))
            self.assertEqual(second.cleanup(), 2)

            workspace = TemporaryWorkspaces(runtime)
            try:
                self.assertIs(workspace.repository(actor), workspace.repository(actor))
                self.assertIsNot(workspace.repository(actor), workspace.repository(uuid4()))
                with self.assertRaises(DatabaseFailure):
                    TemporaryWorkspaces(other_runtime)
                original = workspace.repository(actor)
                with other_runtime.session() as db:
                    # Only terminate this test's known, dedicated advisory-lock connection.
                    db.execute(text("SELECT pg_terminate_backend(:pid)"), {"pid": workspace.pid})
                with self.assertRaises(DatabaseFailure):
                    workspace.repository(actor)
            finally:
                workspace.close()
            restarted = TemporaryWorkspaces(other_runtime)
            try:
                self.assertIsNot(restarted.repository(actor), original)
            finally:
                restarted.close()

    def test_access_token_rotation_serializes_workers_without_moving_session_deadlines(self):
        from secrets import token_urlsafe
        from time import time
        from pathodesk.authentication import Authentication, Settings

        with self.persistent_environment() as (owner, actor), TestClient(app):
            first = app.state.authentication
            other_runtime = DatabaseRuntime(app.state.database.settings)
            self.addCleanup(other_runtime.close)
            second = Authentication(Settings.from_environment(), other_runtime)
            key = token_urlsafe(32)
            original = {"user_id": str(actor), "access_token": "old-access", "refresh_token": "old-refresh",
                        "access_expires_at": time() - 1, "csrf": "synthetic-csrf", "auth_time": 100}
            first.store.put("session", key, original, time() + 1800)
            before = first.store.confirm(key, activity=False)
            with (
                patch.object(Authentication, "metadata", return_value={"token_endpoint": "http://127.0.0.1/token"}),
                patch("pathodesk.authentication.OAuth2Client.refresh_token") as rotate,
            ):
                for generation in range(2):
                    rotate.reset_mock()
                    rotate.return_value = {"access_token": f"access-{generation}",
                                           "refresh_token": f"refresh-{generation}", "expires_in": 60}
                    with ThreadPoolExecutor(max_workers=2) as pool:
                        requests = [pool.submit(worker.renew, key, original) for worker in (first, second)]
                        answers = [request.result() for request in requests]
                    rotate.assert_called_once_with("http://127.0.0.1/token", refresh_token=original["refresh_token"])
                    self.assertEqual(answers[0], answers[1])
                    self.assertEqual(answers[1]["auth_time"], 100)
                    self.assertEqual(answers[1]["refresh_token"], f"refresh-{generation}")
                    self.assertEqual(second.store.confirm(key, activity=False), before)
                    original = first.store.change_session(key, lambda value: {**value, "access_expires_at": time() - 1})
            with owner() as connection:
                table = Base.metadata.tables["browser_auth_state"]
                self.assertNotIn(b"refresh-1", connection.scalar(select(table.c.ciphertext)))
                connection.execute(update(table).values(valid_until=func.now() - text("interval '1 second'")))
            self.assertIsNone(second.renew(key, original))
            self.assertIsNone(first.store.confirm(key, activity=True))
            key = token_urlsafe(32)
            first.store.put("session", key, original, time() + 30)
            cap = first.store.confirm(key, activity=True)
            self.assertEqual(cap.valid_until, cap.expires_at)
            self.assertEqual(second.store.confirm(key, activity=True), cap)
            with owner() as connection:
                past = func.now() - text("interval '1 second'")
                connection.execute(update(table).values(expires_at=past, valid_until=past))
            self.assertIsNone(second.store.confirm(key, activity=True))

    def test_verified_identity_owns_persistent_editing_lease(self):
        from time import time
        from pathodesk.authentication import COOKIE, authenticated
        from pathodesk.api_persistent import clinical_session
        from secrets import token_urlsafe

        with self.persistent_environment() as (owner, actor), TestClient(app) as client:
            start = client.post("/api/persistent/patients", json={
                "first_name": "Identity", "last_name": "Synthetic", "birth_date": "2000-01-01",
            })
            self.assertEqual(start.status_code, 201, start.text)
            case = client.post(f"/api/persistent/patients/{start.json()['id']}/cases",
                               json={"date_received": "2025-01-02"})
            self.assertEqual(case.status_code, 201, case.text)
            path = f"/api/persistent/reports/{case.json()['report_id']}/lease"
            users, roles, memberships = (Base.metadata.tables[name] for name in ("users", "roles", "user_roles"))
            role = uuid4()
            with owner() as connection:
                connection.execute(update(users).where(users.c.id == actor).values(
                    oidc_issuer=TEST_AUTH["PATHODESK_OIDC_ISSUER"], oidc_subject="synthetic-subject",
                    synthetic_access=True,
                ))
                role = connection.scalar(select(roles.c.id).where(roles.c.name == "Pathologist"))
                reports = Base.metadata.tables["reports"]
                connection.execute(update(reports).where(reports.c.id == UUID(case.json()["report_id"])).values(assigned_pathologist_id=actor))
                connection.execute(insert(memberships).values(user_id=actor, role_id=role))
            auth = app.state.authentication
            key = token_urlsafe(32)
            auth.store.put("session", key, {"user_id": str(actor), "subject": "synthetic-subject",
                                           "access_token": "synthetic-provider-token", "csrf": "synthetic-csrf"},
                           time() + 60)
            headers = {"cookie": f"{COOKIE}={key}", "origin": auth.settings.origin,
                       "x-pathodesk-csrf": "synthetic-csrf"}
            with patch.dict(app.dependency_overrides), patch.object(auth, "active", return_value=True):
                del app.dependency_overrides[authenticated]
                del app.dependency_overrides[clinical_session]
                response = client.post(path, headers=headers)
                self.assertEqual(response.status_code, 201, response.text)
                with owner() as connection:
                    locks = Base.metadata.tables["editing_locks"]
                    self.assertEqual(connection.scalar(select(locks.c.user_id)), actor)
                    connection.execute(update(users).where(users.c.id == actor).values(is_active=False))
                self.assertEqual(client.get("/api/auth/session", headers=headers).status_code, 401)

    def test_fhir_rate_limit_is_shared_between_database_workers(self):
        from pathodesk.interoperability.fhir.r4.machine import throttle

        with self.persistent_environment(), TestClient(app):
            settings = app.state.database.settings
            workers = [DatabaseRuntime(settings), DatabaseRuntime(settings)]
            barrier = Barrier(2)
            bucket = "test:" + str(uuid4())

            def request(runtime):
                barrier.wait(timeout=10)
                try:
                    throttle(runtime, bucket, 1)
                    return 200
                except ClinicalError as error:
                    return error.status

            try:
                with ThreadPoolExecutor(max_workers=2) as pool:
                    results = list(pool.map(request, workers))
                self.assertCountEqual(results, [200, 429])
            finally:
                for worker in workers:
                    worker.close()

    def test_fhir_report_pages_are_bounded_and_recheck_grants(self):
        from sqlalchemy import event
        from time import time
        from pathodesk.interoperability.fhir.r4.exchange import REPORT_SEARCH, reports
        from pathodesk.interoperability.fhir.r4.machine import MachinePrincipal
        from pathodesk.permissions import OPERATING_LAB

        with self.persistent_environment() as (owner, signer), TestClient(app):
            tables = Base.metadata.tables
            integration_id = uuid4()
            instant = datetime(2026, 1, 1, tzinfo=timezone.utc)
            principal = MachinePrincipal("synthetic-issuer", "page-sender", "page-subject", int(time()) + 200)
            independent = os.environ.get("PATHODESK_TEST_FHIR_JAVA_JAR")
            if independent:
                principal = MachinePrincipal(os.environ["PATHODESK_TEST_FHIR_ISSUER"], "pathodesk-fhir-sender",
                                             os.environ["PATHODESK_TEST_FHIR_SUBJECT"], int(time()) + 200)
            granted = {}
            with owner() as connection:
                patient = self.synthetic_patient(connection)
                connection.execute(insert(tables["users"]).values(
                    id=integration_id, username="page-integration", first_name="Synthetic", last_name="Machine", is_active=False))
                connection.execute(insert(tables["fhir_integrations"]).values(
                    id=integration_id, issuer=principal.issuer, client_id=principal.client, subject=principal.subject,
                    label="Synthetic pagination", laboratory_id=OPERATING_LAB, active=True, synthetic_access=True,
                    identifier_systems=[], permissions=[REPORT_SEARCH]))
                connection.execute(insert(tables["fhir_grants"]).values(
                    id=uuid4(), integration_id=integration_id, patient_id=patient))
                for number in range(24):
                    case, report, specimen, version = (uuid4() for _ in range(4))
                    connection.execute(insert(tables["cases"]).values(
                        id=case, patient_id=patient, accession_number=f"SYN-PAGE-{number}"))
                    connection.execute(insert(tables["reports"]).values(id=report, case_id=case, status="finalized"))
                    connection.execute(insert(tables["specimens"]).values(
                        id=specimen, case_id=case, identifier="A", position=0))
                    versions = tables["report_versions"]
                    connection.execute(insert(versions).values(
                        id=version, case_id=case, report_id=report, version_number=1, completed_at=instant,
                        completed_by=signer, reporting_pathologist_name="Synthetic Pathologist",
                        patient_snapshot={"id": str(patient)}, case_snapshot={"id": str(case)},
                        letterhead_snapshot={"codec": 1}, review_state_snapshot={}, template_contributions_snapshot=[]))
                    connection.execute(insert(tables["specimen_findings"]).values(
                        report_version_id=version, case_id=case, specimen_id=specimen,
                        specimen_identifier="A", specimen_name="Synthetic biopsy", position=0))
                    connection.execute(update(versions).where(versions.c.id == version).values(sealed_at=instant))
                    connection.execute(insert(tables["report_version_authorizations"]).values(
                        report_version_id=version, authorized_at=instant, authorized_by=signer,
                        issued_at=instant, issued_by=signer))
                    if number % 2 == 0:
                        connection.execute(insert(tables["fhir_grants"]).values(
                            id=uuid4(), integration_id=integration_id, version_id=version))
                        granted[report] = version

            runtime = app.state.database
            def page(count, after=None):
                queries = []
                def collect(_connection, _cursor, statement, *_):
                    if statement.lstrip().upper().startswith("SELECT"):
                        queries.append(statement)
                event.listen(runtime.engine, "before_cursor_execute", collect)
                try:
                    result = reports(runtime, principal, patient=patient, after=after, count=count,
                                     prepare=lambda rows, following: ([UUID(row["id"]) for row in rows], following))
                finally:
                    event.remove(runtime.engine, "before_cursor_execute", collect)
                return result, len(queries)

            if independent:
                from fhir_independent_fixture import verify_independent_exchange

                peer = UUID(os.environ["PATHODESK_TEST_FHIR_PEER_SUBJECT"])
                with owner() as connection:
                    connection.execute(insert(tables["users"]).values(
                        id=peer, username="page-peer", first_name="Synthetic", last_name="Peer", is_active=False))
                    connection.execute(insert(tables["fhir_integrations"]).values(
                        id=peer, issuer=principal.issuer, client_id="pathodesk-fhir-peer", subject=str(peer),
                        label="Synthetic peer", laboratory_id=OPERATING_LAB, active=True, synthetic_access=True,
                        identifier_systems=[], permissions=[REPORT_SEARCH]))
                verify_independent_exchange(app, {
                    "PATHODESK_ENVIRONMENT": "development", "PATHODESK_FHIR_ENABLED": "1",
                    "PATHODESK_FHIR_ISSUER": principal.issuer, "PATHODESK_FHIR_AUDIENCE": "pathodesk-fhir-api",
                    "PATHODESK_FHIR_INTROSPECTION_CLIENT": "pathodesk-fhir-api",
                    "PATHODESK_FHIR_INTROSPECTION_SECRET": os.environ["PATHODESK_TEST_FHIR_INTROSPECTION_SECRET"],
                    "PATHODESK_FHIR_CURSOR_KEY": "ab" * 32,
                }, os.environ["PATHODESK_TEST_FHIR_TOKEN"], os.environ["PATHODESK_TEST_FHIR_PEER_TOKEN"],
                    "pages", str(patient), ",".join(map(str, granted)))

            expected = sorted(granted)
            (_, small_queries) = page(1)
            ((first, cursor), large_queries) = page(5)
            self.assertEqual(first, expected[:5])
            self.assertEqual(large_queries, small_queries)
            revoked = expected.pop(5)
            with owner() as connection:
                grants = tables["fhir_grants"]
                connection.execute(delete(grants).where(grants.c.version_id == granted[revoked],
                                                        grants.c.integration_id == integration_id))
            ((second, following), _) = page(5, cursor)
            ((last, end), _) = page(5, following)
            self.assertEqual(first + second + last, expected)
            self.assertIsNone(end)

    def test_fhir_uvicorn_access_log_redacts_request_path_and_query(self):
        from contextlib import closing
        import socket
        import subprocess
        import sys
        from time import monotonic, sleep
        import httpx2 as httpx

        with closing(socket.socket()) as listener:
            listener.bind(("127.0.0.1", 0))
            port = listener.getsockname()[1]
        base = f"http://127.0.0.1:{port}"
        env = {**os.environ, "PATHODESK_DATABASE_ENABLED": "0", "PATHODESK_FHIR_ENABLED": "0"}
        server = subprocess.Popen([sys.executable, "-m", "uvicorn", "pathodesk.api:app", "--host", "127.0.0.1",
                                   "--port", str(port)], env=env, stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT, text=True)
        try:
            with httpx.Client(timeout=2, trust_env=False) as client:
                deadline = monotonic() + 15
                while True:
                    try:
                        client.get(base + "/normal-access-sentinel")
                        break
                    except httpx.TransportError:
                        if server.poll() is not None or monotonic() >= deadline:
                            raise
                        sleep(0.1)
                denied = client.post(base + "/fhir/R4/Patient?identifier=urn:fixture%7Cquery-sensitive",
                                     headers={"Authorization": "Bearer credential-sensitive"},
                                     content='{"text":"body-sensitive"}')
                self.assertEqual(denied.status_code, 404)
        finally:
            server.terminate()
            logs, _ = server.communicate(timeout=10)
        self.assertIn("normal-access-sentinel", logs)
        for value in ("query-sensitive", "credential-sensitive", "body-sensitive", "/fhir/R4/Patient"):
            self.assertNotIn(value, logs)

    def test_live_clinical_access_and_handover(self):
        from pathodesk.permissions import OPERATING_LAB
        from secrets import token_urlsafe
        from time import time
        from pathodesk.api_persistent import clinical_session
        from pathodesk.authentication import COOKIE, authenticated

        with self.persistent_environment() as (owner, _), TestClient(app, client=("127.0.0.1", 50000)) as client:
            tables = Base.metadata.tables
            auth = app.state.authentication
            actor_headers = {}
            identities = {}
            groups = {
                "accession": ("Accessioning Staff",),
                "first": ("Pathologist",),
                "second": ("Pathologist",),
                "admin": ("Administrator",),
                "multiple": ("Administrator", "Accessioning Staff"),
                "external": ("External Clinician",),
                "developer": ("Development Superadmin",),
            }
            with owner() as connection:
                for name, roles in groups.items():
                    identities[name] = actor = uuid4()
                    connection.execute(insert(tables["users"]).values(
                        id=actor, username=name, first_name="Synthetic", last_name=name,
                        is_active=True, synthetic_access=True, oidc_issuer=auth.settings.issuer, oidc_subject=name))
                    for role in roles:
                        role_id = connection.scalar(select(tables["roles"].c.id).where(tables["roles"].c.name == role))
                        connection.execute(insert(tables["user_roles"]).values(user_id=actor, role_id=role_id))
                distant = uuid4()
                connection.execute(insert(tables["laboratories"]).values(id=distant, name="Isolated test laboratory"))
                other_patient = uuid4()
                connection.execute(insert(tables["patients"]).values(
                    id=other_patient, laboratory_id=distant, first_name="Excluded", last_name="Synthetic",
                    birth_date=date(2000, 1, 1), revision=1))
                other_case, other_report = uuid4(), uuid4()
                connection.execute(insert(tables["cases"]).values(
                    id=other_case, patient_id=other_patient, accession_number="EXCLUDED-SYNTHETIC"))
                connection.execute(insert(tables["reports"]).values(id=other_report, case_id=other_case, status="draft"))
            for name, actor in identities.items():
                key = token_urlsafe(32)
                auth.store.put("session", key, {"user_id": str(actor), "subject": name,
                    "access_token": "fixture-token", "csrf": "fixture-csrf"}, time() + 120)
                actor_headers[name] = {"cookie": f"{COOKIE}={key}", "origin": auth.settings.origin,
                                       "x-pathodesk-csrf": "fixture-csrf"}
            prefix = "/api/persistent"

            def call(actor, method, path, status, **kwargs):
                response = client.request(method, prefix + path, headers=actor_headers[actor], **kwargs)
                self.assertEqual(response.status_code, status, response.text)
                return response.json() if response.content else None

            with patch.dict(app.dependency_overrides), patch.object(auth, "active", return_value=True):
                del app.dependency_overrides[authenticated]
                del app.dependency_overrides[clinical_session]
                call("admin", "GET", "/patients", 403)
                call("external", "GET", "/patients", 403)
                self.assertEqual(call("multiple", "GET", "/patients", 200), [])
                self.assertEqual(call("accession", "GET", "/patients?given=Excluded", 200), [])
                call("accession", "GET", f"/patients/{other_patient}", 404)
                call("first", "POST", f"/reports/{other_report}/lease", 404)
                patient = call("accession", "POST", "/patients", 201, json={
                    "first_name": "Prepared", "last_name": "Synthetic", "birth_date": "1980-01-01",
                })
                case = call("accession", "POST", f"/patients/{patient['id']}/cases", 201, json={
                    "date_received": "2025-01-02", "requesting_physician": "Referrer",
                    "clinical_information": "Synthetic referral text.",
                })
                self.assertIsNone(case["assigned_pathologist_id"])
                case_path, report = f"/cases/{case['id']}", f"/reports/{case['report_id']}"
                clinical_history = f"/api/audit/clinical?report_id={case['report_id']}&limit=100"
                admin_history = "/api/audit/administrative"
                call("first", "GET", f"/patients/{patient['id']}?intent=open", 200)
                call("first", "GET", case_path + "?intent=open", 200)
                call("first", "GET", report + "?intent=open", 200)
                specimen = call("accession", "POST", case_path + "/specimens", 201, json={"specimen_name": "Synthetic biopsy"})
                call("accession", "GET", report + "/draft", 403)
                call("accession", "PUT", report + "/draft", 403, json={"draft": {"diagnosis": "Forged"}})
                unassigned_lease = call("first", "POST", report + "/lease", 201)
                self.assertIsNone(call("first", "GET", report, 200)["assigned_pathologist_id"])
                call("first", "DELETE", report + "/lease", 204, json={"lease_id": unassigned_lease["lease_id"]})
                self.assertTrue(call("first", "GET", report, 200)["can_claim"])
                self.assertTrue(call("first", "GET", report, 200)["can_edit"])
                collaborator = call("second", "POST", report + "/lease", 201)
                call("accession", "PUT", case_path + "/assignment", 200, json={
                    "expected_pathologist_id": None, "pathologist_id": str(identities["first"]),
                })
                call("first", "POST", report + "/lease", 409)
                call("second", "DELETE", report + "/lease", 204, json={"lease_id": collaborator["lease_id"]})
                self.assertTrue(call("first", "GET", report, 200)["can_edit"])
                self.assertTrue(call("second", "GET", report, 200)["can_edit"])
                draft = call("first", "GET", report + "/draft", 200)
                self.assertEqual(draft["draft"]["sections"]["clinical_information"], "Synthetic referral text.")
                self.assertEqual(draft["draft"]["reporting_pathologist"], "")
                lease = call("first", "POST", report + "/lease", 201)
                call("second", "POST", report + "/lease", 409)
                draft["draft"]["reporting_pathologist"] = "Spoofed pathologist"
                draft["draft"]["sections"]["diagnosis"] = "Synthetic findings"
                save = {"lease_id": lease["lease_id"], "revision": draft["revision"], "draft": draft["draft"],
                        "save_id": str(uuid4())}
                written = call("first", "PUT", report + "/draft", 200, json=save)
                self.assertEqual(call("first", "GET", report + "/draft", 200)["last_save_id"], save["save_id"])
                self.assertEqual(written["report_status"], "draft")
                status_path = report + "/status"
                change = {"lease_id": lease["lease_id"], "revision": written["revision"]}
                call("admin", "PUT", status_path, 403, json={**change, "status": "ready_for_review"})
                call("second", "PUT", status_path, 409, json={**change, "status": "ready_for_review"})
                call("first", "PUT", status_path, 409, json={**change, "status": "finalized"})
                self.assertEqual(call("first", "PUT", status_path, 200,
                                      json={**change, "status": "ready_for_review"})["report_status"], "ready_for_review")
                self.assertEqual(call("first", "PUT", status_path, 200,
                                      json={**change, "status": "draft"})["report_status"], "draft")
                call("first", "PUT", status_path, 200, json={**change, "status": "ready_for_review"})
                written = call("first", "PUT", report + "/draft", 200, json={**change, "draft": written["draft"]})
                self.assertEqual(written["report_status"], "ready_for_review")
                recent_path = "/api/workspace/recent"
                self.assertEqual(client.put(recent_path + "/" + case["report_id"], headers=actor_headers["first"]).status_code, 204)
                [summary] = client.get(recent_path, headers=actor_headers["first"]).json()
                self.assertEqual(summary["patient"], "Prepared Synthetic")
                self.assertEqual(summary["specimens"], ["Synthetic biopsy"])
                self.assertEqual(summary["status"], "ready_for_review")
                self.assertNotIn("draft", summary)
                self.assertEqual(client.get(recent_path, headers=actor_headers["second"]).json(), [])
                self.assertEqual(written["draft"]["reporting_pathologist"], "Synthetic first")
                saved = written["draft"]
                specimen_metadata = [{key: value for key, value in item.items()
                    if key not in {"sections", "expanded_findings", "findings_review_required"}}
                    for item in saved["case"]["specimens"]]
                preview = call("second", "POST", report + "/preview", 200, json={
                    "id": saved["id"], "case_id": saved["case"]["id"],
                    "patient": {**saved["patient"], "cases": [{**saved["case"], "specimens": specimen_metadata}]},
                    "reporting_pathologist": "Spoofed pathologist", "diagnosis": "Forged preview diagnosis",
                })
                self.assertEqual(preview["report"]["diagnosis"], "Synthetic findings")
                self.assertEqual(preview["report"]["reporting_pathologist"], "Synthetic first")
                self.assertEqual(call("first", "GET", report, 200)["status"], "ready_for_review")
                saved["sections"]["comments"] = "New synthetic clinical comments"
                changed = call("first", "PUT", report + "/draft", 200, json={
                    "lease_id": lease["lease_id"], "revision": written["revision"], "draft": saved,
                })
                self.assertEqual(changed["report_status"], "draft")
                call("first", "POST", report + "/export", 204)
                call("first", "DELETE", report + "/lease", 204, json={"lease_id": lease["lease_id"]})
                other_lease = call("second", "POST", report + "/lease", 201)
                other_draft = call("second", "GET", report + "/draft", 200)
                other_draft["draft"]["case"]["specimens"][0]["sections"]["gross_description"] = "Synthetic tissue"
                call("second", "PUT", report + "/draft", 200, json={
                    "lease_id": other_lease["lease_id"], "revision": other_draft["revision"], "draft": other_draft["draft"],
                })
                self.assertEqual(call("second", "GET", report, 200)["assigned_pathologist_id"], str(identities["first"]))
                call("second", "DELETE", report + "/lease", 204, json={"lease_id": other_lease["lease_id"]})
                history = client.get(clinical_history, headers=actor_headers["first"]).json()
                self.assertTrue({"case.access", "report.access", "report.preview", "report.export"} <= {row["action"] for row in history})
                saves = [row for row in history if row["action"] == "draft.save"]
                self.assertEqual(len(saves), 3)
                self.assertEqual(saves[0]["actor_id"], str(identities["second"]))
                self.assertIn({"field": "gross_description", "specimen_id": specimen["id"],
                               "specimen_identifier": specimen["identifier"], "previous": "", "new": "Synthetic tissue"},
                              saves[0]["details"]["changes"])
                reset = next(row for row in history if row["action"] == "report.status_change"
                             and row["details"]["reason"] == "clinical_content_changed")
                self.assertEqual(reset["correlation_id"], saves[1]["correlation_id"])
                self.assertEqual(client.get(clinical_history, headers=actor_headers["admin"]).status_code, 403)
                self.assertEqual(client.get(clinical_history, headers=actor_headers["external"]).status_code, 403)
                self.assertEqual(client.get(admin_history, headers=actor_headers["first"]).status_code, 403)
                denied = client.get(admin_history + "?action=auth.access_denied", headers=actor_headers["admin"])
                self.assertEqual(denied.status_code, 200, denied.text)
                self.assertTrue(denied.json())
                self.assertTrue(all(row["report_id"] is None and "fixture-token" not in str(row) for row in denied.json()))
                audit_path = "/api/audit/clinical"
                scope = {"report_id": case["report_id"], "pagination": "cursor", "limit": 2}
                def audit_page(**params):
                    response = client.get(audit_path, params={**scope, **params}, headers=actor_headers["first"])
                    self.assertEqual(response.status_code, 200, response.text)
                    return response.json()

                page = audit_page()
                self.assertEqual(page["timezone"], "Europe/Berlin")
                self.assertEqual(len(page["events"]), 2)
                self.assertTrue(page["next_cursor"])
                baseline = audit_page(limit=100)["events"]
                with owner() as connection:
                    inactive = uuid4()
                    connection.execute(insert(tables["users"]).values(
                        id=inactive, username="history-inactive", first_name="Synthetic", last_name="Inactive",
                        is_active=False, synthetic_access=True))
                    connection.execute(insert(tables["audit_events"]).values(
                        actor_type="user", actor_id=inactive, action="report.preview", resource_type="report",
                        resource_id=UUID(case["report_id"]), report_id=UUID(case["report_id"]),
                        patient_id=UUID(patient["id"]), outcome="success",
                    ))
                    connection.execute(insert(tables["audit_events"]).values(
                        actor_type="system", action="report.preview", resource_type="report", resource_id=UUID(case["report_id"]),
                        report_id=UUID(case["report_id"]), patient_id=UUID(patient["id"]), outcome="success",
                    ))
                self.assertEqual(audit_page()["events"][0]["actor_display_name"], "System")
                self.assertEqual(audit_page()["events"][1]["actor_display_name"], "Synthetic Inactive")
                self.assertEqual(audit_page()["events"][1]["actor_name_source"], "current_profile")
                self.assertEqual(audit_page(cursor=page["next_cursor"])["events"], baseline[2:4])
                self.assertTrue(all(row["action"] in {"report.access", "report.preview", "report.export", "case.access"}
                                    for row in audit_page(category="access", limit=100)["events"]))
                self.assertEqual(client.get(audit_path, params={**scope, "report_id": other_report},
                                            headers=actor_headers["first"]).status_code, 404)
                legacy_reply = client.get(admin_history, params={"pagination": "cursor"}, headers=actor_headers["admin"])
                self.assertEqual(legacy_reply.status_code, 200)
                self.assertTrue(all(row["report_id"] is None for row in legacy_reply.json()["events"]))
                rollback_lease = call("first", "POST", report + "/lease", 201)
                rollback_before = call("first", "GET", report + "/draft", 200)
                with owner() as connection:
                    connection.exec_driver_sql("""
                        CREATE FUNCTION fixture_block_save_audit() RETURNS trigger LANGUAGE plpgsql AS $$
                        BEGIN
                            IF NEW.action = 'draft.save' THEN RAISE EXCEPTION 'fixture audit failure' USING ERRCODE = '23514'; END IF;
                            RETURN NEW;
                        END $$;
                        CREATE TRIGGER fixture_block_save_audit BEFORE INSERT ON audit_events
                        FOR EACH ROW EXECUTE FUNCTION fixture_block_save_audit()
                    """)
                try:
                    rollback_before["draft"]["sections"]["diagnosis"] = "Synthetic rejected change"
                    call("first", "PUT", report + "/draft", 409, json={
                        "lease_id": rollback_lease["lease_id"], "revision": rollback_before["revision"],
                        "draft": rollback_before["draft"],
                    })
                    restored = call("first", "GET", report + "/draft", 200)
                    self.assertEqual(restored["revision"], rollback_before["revision"])
                    self.assertEqual(restored["draft"]["sections"]["diagnosis"], "Synthetic findings")
                finally:
                    with owner() as connection:
                        connection.exec_driver_sql("DROP TRIGGER fixture_block_save_audit ON audit_events")
                        connection.exec_driver_sql("DROP FUNCTION fixture_block_save_audit()")
                call("first", "PUT", case_path + "/assignment", 200, json={
                    "expected_pathologist_id": str(identities["first"]), "pathologist_id": str(identities["second"]),
                    "reason": "Handover",
                })
                call("first", "PUT", report + "/draft", 409, json=save)
                call("second", "POST", report + "/lease", 201)
                self.assertEqual(call("second", "GET", report + "/draft", 200)["draft"]["sections"]["diagnosis"], "Synthetic findings")
                active = call("admin", "GET", report + "/administrative-lease", 200)
                call("admin", "POST", report + "/administrative-lease/release", 204,
                     json={"lease_id": active["lease_id"], "reason": "Synthetic intervention"})
                call("developer", "POST", report + "/lease", 201)

                from contextlib import nullcontext
                from pathodesk.interoperability.fhir.r4 import exchange as fhir_exchange

                machine_id = uuid4()
                machine_issuer = os.environ.get("PATHODESK_TEST_FHIR_ISSUER", "http://127.0.0.1:8080/realms/synthetic-fhir")
                machine_subject = os.environ.get("PATHODESK_TEST_FHIR_SUBJECT", str(uuid4()))
                machine_token = os.environ.get("PATHODESK_TEST_FHIR_TOKEN")
                fhir_config = {
                    "PATHODESK_ENVIRONMENT": "development", "PATHODESK_FHIR_ENABLED": "1",
                    "PATHODESK_FHIR_BASE_URL": "http://127.0.0.1:8000/fhir/R4", "PATHODESK_FHIR_ISSUER": machine_issuer,
                    "PATHODESK_FHIR_AUDIENCE": "pathodesk-fhir-api", "PATHODESK_FHIR_INTROSPECTION_CLIENT": "pathodesk-fhir-api",
                    "PATHODESK_FHIR_INTROSPECTION_SECRET": os.environ.get("PATHODESK_TEST_FHIR_INTROSPECTION_SECRET", "fixture"),
                    "PATHODESK_FHIR_CURSOR_KEY": "ab" * 32,
                }
                fhir_permissions = sorted(value for value in vars(fhir_exchange).values()
                                          if isinstance(value, str) and value.startswith("fhir."))
                import subprocess
                import sys

                with owner() as connection:
                    schema = connection.scalar(text("SELECT current_schema()"))
                owner_settings = {**os.environ, **fhir_config,
                                  "PATHODESK_DATABASE_URL": os.environ["PATHODESK_TEST_DATABASE_URL"],
                                  "PATHODESK_DATABASE_SCHEMA": schema}

                def exchange_audit(actor, path):
                    response = client.get("/api/audit/" + path, headers=actor_headers[actor])
                    self.assertEqual(response.status_code, 200, response.text)
                    return response.json()

                def manage(*args, expected=0, settings=None):
                    result = subprocess.run([sys.executable, "scripts/manage-fhir-integration.py", *map(str, args)],
                                            env=settings or owner_settings, capture_output=True, text=True, timeout=15)
                    self.assertEqual(result.returncode, expected, result.stderr)
                    return result.stdout.strip()

                machine_id = UUID(manage("create", "--label", "Synthetic exchange",
                                         "--client", "pathodesk-fhir-sender", "--subject", machine_subject,
                                         *(item for permission in fhir_permissions for item in ("--permission", permission)),
                                         "--identifier-system", "urn:one", "--identifier-system", "urn:two"))
                with owner() as connection:
                    self.assertFalse(connection.scalar(select(tables["fhir_integrations"].c.active)
                                                       .where(tables["fhir_integrations"].c.id == machine_id)))
                    user = connection.execute(select(tables["users"]).where(tables["users"].c.id == machine_id)).one()
                    self.assertFalse(user.is_active)
                    self.assertIsNone(user.oidc_subject)
                manage("enable", machine_id)
                for damage, repair in (
                    ("ALTER TABLE audit_events DISABLE TRIGGER pathodesk_retain_rows",
                     "ALTER TABLE audit_events ENABLE TRIGGER pathodesk_retain_rows"),
                    ("GRANT DELETE ON fhir_grants TO pathodesk_test_app",
                     "REVOKE DELETE ON fhir_grants FROM pathodesk_test_app"),
                    ("ALTER TABLE fhir_grants DROP CONSTRAINT ck_fhir_grants_single_resource",
                     "ALTER TABLE fhir_grants ADD CONSTRAINT ck_fhir_grants_single_resource "
                     "CHECK (num_nonnulls(patient_id, request_id, version_id) = 1)"),
                ):
                    with owner() as connection:
                        connection.exec_driver_sql(damage)
                    try:
                        manage("disable", machine_id, expected=1)
                    finally:
                        with owner() as connection:
                            connection.exec_driver_sql(repair)
                manage("grant", machine_id, "patient", patient["id"])
                manage("grant", machine_id, "patient", patient["id"])
                manage("grant", machine_id, "patient", other_patient, expected=1)
                manage("grant", machine_id, "request", uuid4(), expected=1)
                manage("enable", machine_id, expected=1,
                       settings={**owner_settings, "PATHODESK_ENVIRONMENT": "production"})
                manage("enable", machine_id, expected=1,
                       settings={**owner_settings, "PATHODESK_DATABASE_SCHEMA": "wrong_target"})
                restricted = make_url(owner_settings["PATHODESK_DATABASE_URL"]).set(username="pathodesk_test_app")
                manage("enable", machine_id, expected=1,
                       settings={**owner_settings, "PATHODESK_DATABASE_URL": restricted.render_as_string(hide_password=False)})
                with owner() as connection:
                    connection.exec_driver_sql("""
                        CREATE FUNCTION fixture_block_integration_audit() RETURNS trigger LANGUAGE plpgsql AS $$
                        BEGIN
                            IF NEW.action = 'fhir.integration_manage' THEN
                                RAISE EXCEPTION 'fixture management audit failure' USING ERRCODE = '23514';
                            END IF;
                            RETURN NEW;
                        END $$;
                        CREATE TRIGGER fixture_block_integration_audit BEFORE INSERT ON audit_events
                        FOR EACH ROW EXECUTE FUNCTION fixture_block_integration_audit();
                        REVOKE ALL ON FUNCTION fixture_block_integration_audit() FROM PUBLIC
                    """)
                try:
                    manage("disable", machine_id, expected=1)
                    manage("revoke", machine_id, "patient", patient["id"], expected=1)
                    with owner() as connection:
                        self.assertTrue(connection.scalar(select(tables["fhir_integrations"].c.active)
                                                          .where(tables["fhir_integrations"].c.id == machine_id)))
                        grant = tables["fhir_grants"]
                        self.assertIsNotNone(connection.scalar(select(grant.c.id).where(
                            grant.c.integration_id == machine_id, grant.c.patient_id == UUID(patient["id"]))))
                finally:
                    with owner() as connection:
                        connection.exec_driver_sql("DROP TRIGGER fixture_block_integration_audit ON audit_events")
                        connection.exec_driver_sql("DROP FUNCTION fixture_block_integration_audit()")
                peer_subject = os.environ.get("PATHODESK_TEST_FHIR_PEER_SUBJECT", str(uuid4()))
                peer_token = os.environ.get("PATHODESK_TEST_FHIR_PEER_TOKEN")
                peer_id = UUID(manage("create", "--label", "Synthetic peer", "--client", "pathodesk-fhir-peer",
                                      "--subject", peer_subject, "--permission", fhir_exchange.PATIENT_READ,
                                      "--identifier-system", "urn:one"))
                manage("enable", peer_id)

                def machine(method, path, status, *, headers=None, peer=False, **kwargs):
                    token = peer_token if peer else machine_token
                    provider = nullcontext() if token else patch(
                        "pathodesk.interoperability.fhir.r4.machine._claims", return_value={
                            "active": True, "iss": machine_issuer, "typ": "Bearer", "aud": "pathodesk-fhir-api",
                            "client_id": "pathodesk-fhir-peer" if peer else "pathodesk-fhir-sender",
                            "sub": peer_subject if peer else machine_subject, "exp": int(time()) + 240,
                            "scope": "pathodesk-fhir",
                        })
                    options = {"authorization": "Bearer " + (token or "synthetic-token"),
                               "content-type": "application/fhir+json", **(headers or {})}
                    with patch.dict(os.environ, fhir_config), provider:
                        response = client.request(method, "/fhir/R4/" + path, headers=options, **kwargs)
                    self.assertEqual(response.status_code, status, response.text if not response.is_success else "")
                    self.assertEqual(response.headers["content-type"], "application/fhir+json")
                    self.assertEqual(response.headers["cache-control"], "no-store")
                    if os.environ.get("PATHODESK_TEST_FHIR_ARTIFACTS") == "1" and method == "GET" and status in (200, 400):
                        folder = Path("local-data/fhir-validation/phase124")
                        folder.mkdir(parents=True, exist_ok=True)
                        name = ("OperationOutcome" if status == 400 else "document" if path.endswith("/$document")
                                else path.split("/")[0].split("?")[0])
                        (folder / (name + ("-search" if "?" in path else "") + ".json")).write_bytes(response.content)
                    return response.json()

                self.assertEqual(client.get("/fhir/R4/metadata").status_code, 404)
                self.assertEqual(machine("GET", "metadata", 200)["fhirVersion"], "4.0.1")
                machine("GET", "OperationDefinition/pathology-document", 200)
                manage("disable", machine_id)
                machine("GET", f"Patient/{patient['id']}", 403)
                manage("enable", machine_id)
                admin_exchange = exchange_audit("admin", "administrative?action=fhir.integration_manage&pagination=cursor")
                self.assertTrue(any(row["resource_id"] == str(machine_id) for row in admin_exchange["events"]))
                grants = [row for row in admin_exchange["events"] if row["details"].get("grant_kind") == "patient"]
                self.assertEqual(len(grants), 2)
                self.assertEqual(len({row["details"]["grant_id"] for row in grants}), 1)
                self.assertEqual({row["details"]["changed"] for row in grants}, {False, True})
                self.assertTrue(all(row["actor_type"] == "system" and row["patient_id"] is None for row in grants))
                for suffix in ("", "&pagination=cursor"):
                    response = exchange_audit("admin", "administrative?action=fhir.integration_manage" + suffix)
                    self.assertNotIn("verified_grant_target", json.dumps(response))
                manage("revoke", machine_id, "patient", uuid4())
                with owner() as connection:
                    audit_table = tables["audit_events"]
                    latest = connection.scalar(select(audit_table.c.details).where(
                        audit_table.c.resource_id == machine_id, audit_table.c.action == "fhir.integration_manage"
                    ).order_by(audit_table.c.occurred_at.desc()).limit(1))
                    self.assertFalse(latest["changed"])
                    self.assertIsNone(latest["grant_id"])
                    self.assertNotIn("verified_grant_target", latest)
                machine("GET", "Patient", 400)
                machine("GET", f"Patient/{other_patient}", 404)
                machine("GET", f"Patient/{patient['id']}", 401, headers={"authorization": ""})
                imported = {"resourceType": "Patient", "identifier": [{"system": "urn:one", "value": "FHIR-001"}],
                            "name": [{"given": ["Interop"], "family": "Synthetic"}],
                            "birthDate": "1994-06-05", "gender": "unknown"}
                condition = {"if-none-exist": "identifier=urn%3Aone%7CFHIR-001"}
                from pathodesk.interoperability.fhir.r4 import MappingError
                with patch.object(fhir_exchange, "fhir_json", side_effect=MappingError("fhir_payload_limit")):
                    machine("POST", "Patient", 422, json=imported, headers=condition)
                machine("GET", "Patient?identifier=urn%3Aone%7CFHIR-001", 200)
                fhir_patient = machine("POST", "Patient", 201, json=imported, headers=condition)
                self.assertEqual(fhir_patient, machine("POST", "Patient", 200, json=imported, headers=condition))
                locked_wire = fhir_exchange._patient_wire

                def verify_match_lock(session, clinical, namespaces):
                    with self.assertRaises(DBAPIError) as busy, owner() as connection:
                        canonical = tables["patients"]
                        connection.execute(select(canonical.c.id).where(canonical.c.id == clinical.id)
                                           .with_for_update(nowait=True))
                    self.assertEqual(busy.exception.orig.sqlstate, "55P03")
                    return locked_wire(session, clinical, namespaces)

                with patch.object(fhir_exchange, "_patient_wire", side_effect=verify_match_lock):
                    self.assertEqual(fhir_patient, machine("POST", "Patient", 200, json=imported, headers=condition))
                machine("POST", "Patient", 409, json=imported)
                self.assertEqual(fhir_patient, machine("GET", "Patient/" + fhir_patient["id"], 200))
                machine("GET", "Patient/" + fhir_patient["id"], 404, peer=True)
                manage("grant", peer_id, "patient", fhir_patient["id"])
                self.assertEqual(machine("GET", "Patient/" + fhir_patient["id"], 200, peer=True), fhir_patient)
                manage("revoke", peer_id, "patient", fhir_patient["id"])
                machine("GET", "Patient/" + fhir_patient["id"], 404, peer=True)
                self.assertEqual(len(machine("GET", "Patient?identifier=urn%3Aone%7CFHIR-001", 200)["entry"]), 1)
                scoped_identifier = tables["patient_identifiers"]
                with owner() as connection:
                    connection.execute(insert(scoped_identifier).values(
                        id=uuid4(), patient_id=UUID(fhir_patient["id"]), system="urn:two", value="SCOPED-002",
                        created_by=identities["first"]))
                original_wire = fhir_exchange._patient_wire

                def revoke_namespace(session, clinical, namespaces):
                    body = original_wire(session, clinical, namespaces)
                    with owner() as connection:
                        row = tables["fhir_integrations"]
                        connection.execute(update(row).where(row.c.id == machine_id).values(identifier_systems=["urn:one"]))
                    return body

                with patch.object(fhir_exchange, "_patient_wire", side_effect=revoke_namespace):
                    denied = machine("GET", "Patient?identifier=urn%3Aone%7CFHIR-001", 409)
                    self.assertEqual(denied["resourceType"], "OperationOutcome")
                with owner() as connection:
                    row = tables["fhir_integrations"]
                    connection.execute(update(row).where(row.c.id == machine_id).values(identifier_systems=["urn:one", "urn:two"]))
                audit_prepared_search = fhir_exchange._audit_search

                def revoke_after_search_decision(session, actor_id, kind, resources):
                    with owner() as connection:
                        integrations = tables["fhir_integrations"]
                        connection.execute(update(integrations).where(integrations.c.id == machine_id).values(
                            permissions=[permission for permission in fhir_permissions
                                         if permission != fhir_exchange.PATIENT_SEARCH]))
                    audit_prepared_search(session, actor_id, kind, resources)

                try:
                    with patch.object(fhir_exchange, "_audit_search", side_effect=revoke_after_search_decision):
                        released = machine("GET", "Patient?identifier=urn%3Aone%7CFHIR-001", 200)
                    self.assertEqual(len(released["entry"]), 1)
                    machine("GET", "Patient?identifier=urn%3Aone%7CFHIR-001", 403)
                finally:
                    with owner() as connection:
                        integrations = tables["fhir_integrations"]
                        connection.execute(update(integrations).where(integrations.c.id == machine_id)
                                           .values(permissions=fhir_permissions))
                scoped = exchange_audit("first", f"clinical?patient_id={fhir_patient['id']}&category=access&action=fhir.exchange&pagination=cursor")
                self.assertTrue(any(row["actor_id"] == str(machine_id) and row["actor_type"] == "integration"
                                    for row in scoped["events"]))
                denied_history = exchange_audit("admin", "administrative?action=fhir.security&pagination=cursor")
                self.assertTrue(denied_history["events"])
                self.assertTrue(all(row["patient_id"] is None for row in denied_history["events"]))
                self.assertEqual(client.get("/api/audit/administrative?action=fhir.security",
                                            headers=actor_headers["external"]).status_code, 403)
                from pathodesk.interoperability.fhir.r4 import api as fhir_transport
                original_search_bundle = fhir_transport._search_bundle

                def disable_during_empty_search(base, kind, query, resources, next_cursor=None):
                    self.assertEqual(resources, [])
                    bundle = original_search_bundle(base, kind, query, resources, next_cursor)
                    with owner() as connection:
                        row = tables["fhir_integrations"]
                        connection.execute(update(row).where(row.c.id == machine_id).values(active=False))
                    return bundle

                try:
                    with patch.object(fhir_transport, "_search_bundle", side_effect=disable_during_empty_search):
                        machine("GET", "Patient?identifier=urn%3Aone%7CMISSING", 409)
                finally:
                    manage("enable", machine_id)
                machine("POST", "Patient", 400, content='{"resourceType":"Patient","resourceType":"Patient"}')
                machine("GET", "Patient/" + fhir_patient["id"], 406, headers={"accept": "application/fhir+xml"})
                race = {**imported, "identifier": [{"system": "urn:one", "value": "FHIR-RACE"}],
                        "name": [{"given": ["Concurrent"], "family": "Synthetic"}], "birthDate": "1993-07-07"}
                race_claims = {"active": True, "iss": machine_issuer, "typ": "Bearer", "aud": "pathodesk-fhir-api",
                               "client_id": "pathodesk-fhir-sender", "sub": machine_subject, "exp": int(time()) + 240,
                               "scope": "pathodesk-fhir"}
                provider = nullcontext() if machine_token else patch(
                    "pathodesk.interoperability.fhir.r4.machine._claims", return_value=race_claims)
                race_headers = {"authorization": "Bearer " + (machine_token or "synthetic-token"),
                                "if-none-exist": "identifier=urn%3Aone%7CFHIR-RACE"}
                barrier = Barrier(2)

                def concurrent_create():
                    barrier.wait(timeout=10)
                    return client.post("/fhir/R4/Patient", json=race, headers=race_headers)

                with patch.dict(os.environ, fhir_config), provider, ThreadPoolExecutor(max_workers=2) as pool:
                    calls = [pool.submit(concurrent_create) for _ in range(2)]
                    requests = [item.result(timeout=20) for item in calls]
                self.assertCountEqual([item.status_code for item in requests], [200, 201])
                self.assertEqual(requests[0].json()["id"], requests[1].json()["id"])
                order = {"resourceType": "ServiceRequest", "identifier": [{"system": "urn:one", "value": "ORDER-001"}],
                         "subject": {"reference": f"Patient/{patient['id']}"}, "intent": "order", "status": "active",
                         "code": {"text": "Synthetic histopathology examination"}, "authoredOn": "2025-01-01",
                         "note": [{"text": "Synthetic request context"}]}
                order_condition = {"if-none-exist": "identifier=urn%3Aone%7CORDER-001"}
                fhir_order = machine("POST", "ServiceRequest", 201, json=order, headers=order_condition)
                self.assertEqual(fhir_order, machine("POST", "ServiceRequest", 200, json=order, headers=order_condition))
                self.assertEqual(fhir_order, machine("GET", "ServiceRequest/" + fhir_order["id"], 200))
                self.assertEqual(len(machine("GET", "ServiceRequest?identifier=urn%3Aone%7CORDER-001", 200)["entry"]), 1)
                machine("POST", "ServiceRequest", 422, json={**order, "status": "completed"}, headers=order_condition)
                for authored in ("2025-01-01T10:00:00+12:60", "2025-01-01T10:00:00-14:01",
                                 "2025-01-01T24:00:00Z", "2025-02-30", "2025-01-01T10:00:00"):
                    rejected = {**order, "authoredOn": authored,
                                "identifier": [{"system": "urn:one", "value": "ORDER-BAD-TIME"}]}
                    outcome = machine("POST", "ServiceRequest", 422, json=rejected)
                    self.assertNotIn(authored, json.dumps(outcome))
                self.assertFalse(machine("GET", "ServiceRequest?identifier=urn%3Aone%7CORDER-BAD-TIME", 200).get("entry"))

                def verify_fresh(name):
                    key = actor_headers[name]["cookie"].split("=", 1)[1]
                    auth.store.change_session(key, lambda current: {**current, "auth_time": time()})

                with owner() as connection:
                    connection.execute(insert(tables["patient_identifiers"]).values(
                        id=uuid4(), patient_id=UUID(patient["id"]), system="urn:two", value="HISTORICAL-002",
                        created_by=identities["first"]))
                final_case = call("accession", "POST", f"/patients/{patient['id']}/cases", 201, json={
                    "date_received": "2025-01-02", "clinical_information": "Synthetic finalization referral.",
                    "examination_request_id": fhir_order["id"],
                })
                final_path = f"/reports/{final_case['report_id']}"
                final_case_path = f"/cases/{final_case['id']}"
                call("accession", "POST", final_case_path + "/specimens", 201, json={"specimen_name": "Synthetic biopsy"})
                call("accession", "POST", final_case_path + "/specimens", 201, json={"specimen_name": "Synthetic excision"})
                call("accession", "PUT", final_case_path + "/assignment", 200, json={
                    "expected_pathologist_id": None, "pathologist_id": str(identities["first"]),
                })
                final_lease = call("second", "POST", final_path + "/lease", 201)
                pending = call("second", "GET", final_path + "/draft", 200)
                finalize_command = {"lease_id": final_lease["lease_id"], "revision": pending["revision"], "confirmed": True}
                call("admin", "POST", final_path + "/finalize", 403, json=finalize_command)
                self.assertEqual(call("second", "POST", final_path + "/finalize", 403, json=finalize_command)["detail"]["code"],
                                 "fresh_authentication_required")
                verify_fresh("second")
                call("second", "POST", final_path + "/finalize", 422, json=finalize_command)
                pending["draft"]["sections"]["diagnosis"] = "Synthetic diagnosis for authorization"
                pending["draft"]["case"]["specimens"][0]["sections"].update(
                    gross_description="Synthetic gross tissue < 4 mm & intact.",
                    microscopic_description="Synthetische Schleimhaut mit \u00c4nderungen.",
                )
                pending["draft"]["case"]["specimens"][1]["sections"]["immunohistochemistry"] = "Synthetic stain narrative."
                pending["draft"]["diagnosis_review_required"] = True
                reviewed = call("second", "PUT", final_path + "/draft", 200, json={
                    **{key: finalize_command[key] for key in ("lease_id", "revision")}, "draft": pending["draft"],
                })
                call("second", "POST", final_path + "/finalize", 409, json=finalize_command)
                finalize_command["revision"] = reviewed["revision"]
                call("second", "POST", final_path + "/finalize", 422, json=finalize_command)
                clean = call("second", "POST", final_path + "/draft/diagnosis-review/acknowledge", 200, json={
                    "lease_id": finalize_command["lease_id"], "revision": finalize_command["revision"],
                })
                finalize_command["revision"] = clean["revision"]
                call("second", "POST", final_path + "/finalize", 409, json={**finalize_command, "lease_id": str(uuid4())})
                call("second", "PUT", final_path + "/status", 200, json={**{
                    key: finalize_command[key] for key in ("lease_id", "revision")
                }, "status": "ready_for_review"})
                with owner() as connection:
                    connection.exec_driver_sql("""
                        CREATE FUNCTION fixture_block_issue() RETURNS trigger LANGUAGE plpgsql AS $$
                        BEGIN
                            IF NEW.action = 'report.issue' THEN RAISE EXCEPTION 'fixture issue audit failure' USING ERRCODE = '23514'; END IF;
                            RETURN NEW;
                        END $$;
                        CREATE TRIGGER fixture_block_issue BEFORE INSERT ON audit_events
                        FOR EACH ROW EXECUTE FUNCTION fixture_block_issue()
                    """)
                try:
                    call("second", "POST", final_path + "/finalize", 409, json=finalize_command)
                    self.assertEqual(call("second", "GET", final_path + "/versions", 200), [])
                    self.assertEqual(call("second", "GET", final_path, 200)["status"], "ready_for_review")
                finally:
                    with owner() as connection:
                        connection.exec_driver_sql("DROP TRIGGER fixture_block_issue ON audit_events")
                        connection.exec_driver_sql("DROP FUNCTION fixture_block_issue()")

                def sign():
                    return client.post(prefix + final_path + "/finalize", headers=actor_headers["second"], json=finalize_command)

                with ThreadPoolExecutor(max_workers=2) as pool:
                    responses = list(pool.map(lambda _: sign(), range(2)))
                self.assertCountEqual([response.status_code for response in responses], [200, 409],
                                      [response.text for response in responses])
                signed = next(response.json() for response in responses if response.status_code == 200)
                self.assertEqual(signed["draft"]["reporting_pathologist"], "Synthetic second")
                self.assertEqual(signed["draft"]["sections"]["diagnosis"], "Synthetic diagnosis for authorization")
                self.assertTrue(call("first", "GET", final_path, 200)["has_authorized_snapshot"])
                self.assertEqual(call("first", "GET", final_path, 200)["assigned_pathologist_id"], str(identities["first"]))
                call("first", "POST", final_path + "/lease", 409)
                call("external", "GET", final_path + "/finalized", 403)
                with owner() as connection:
                    connection.execute(update(tables["patients"]).where(tables["patients"].c.id == UUID(patient["id"]))
                                       .values(first_name="Changed synthetic demographic"))
                    connection.execute(update(tables["laboratories"]).where(tables["laboratories"].c.id == OPERATING_LAB)
                                       .values(name="Changed synthetic laboratory"))
                    connection.execute(update(tables["users"]).where(tables["users"].c.id == identities["second"])
                                       .values(first_name="Changed synthetic signer", professional_title="Changed title"))
                    event = tables["audit_events"]
                    signed_events = connection.execute(select(event.c.action, event.c.correlation_id).where(
                        event.c.report_id == UUID(final_case["report_id"]),
                        event.c.details["version_id"].astext == signed["version_id"],
                    )).all()
                    self.assertEqual(len({item.correlation_id for item in signed_events}), 1)
                    self.assertCountEqual([item.action for item in signed_events],
                                          ["report.finalize", "report.authorize", "report.issue", "report.status_change"])
                from pathodesk.interoperability.fhir.r4.export import (
                    ExportOutcome, ExportPurpose, Representation, VersionSelection, export_document,
                )

                def fhir_principal(actor):
                    request = Request({"type": "http", "method": "GET", "app": app, "path": "/",
                                       "headers": [(b"cookie", actor_headers[actor]["cookie"].encode())]})
                    return authenticated(request, auth)

                def fhir(actor, version, representation=Representation.BASE_R4, *, report_id=None, principal=None):
                    principal = principal or fhir_principal(actor)
                    with patch.dict(os.environ, {"PATHODESK_ENVIRONMENT": "development"}):
                        return export_document(app.state.database, principal, UUID(report_id or final_case["report_id"]),
                                               version if isinstance(version, VersionSelection) else UUID(version),
                                               purpose=ExportPurpose.SYNTHETIC_CLINICAL_REVIEW,
                                               representation=representation)

                machine("GET", "DiagnosticReport/" + final_case["report_id"], 404)
                machine("GET", "DiagnosticReport/" + final_case["report_id"] + "/$document", 404)
                manage("grant", machine_id, "version", signed["version_id"])
                manage("grant", machine_id, "request", fhir_order["id"])
                manage("revoke", machine_id, "version", signed["version_id"])
                machine("GET", "DiagnosticReport/" + final_case["report_id"] + "/$document", 404)
                with patch.object(fhir_exchange, "operation_audit",
                                  side_effect=DatabaseFailure(DatabaseProblem.UNAVAILABLE)):
                    with self.assertLogs("pathodesk.interoperability.fhir.r4.export", level="ERROR") as logged:
                        machine("GET", "DiagnosticReport/" + final_case["report_id"] + "/$document", 404)
                self.assertEqual(logged.records[0].getMessage(), "Could not persist a FHIR security audit event")
                manage("grant", machine_id, "version", signed["version_id"])
                standalone = machine("GET", "DiagnosticReport/" + final_case["report_id"], 200)
                self.assertNotIn("urn:uuid:", json.dumps(standalone))
                results = machine("GET", f"DiagnosticReport?patient={patient['id']}", 200)
                self.assertEqual([item["resource"]["id"] for item in results["entry"]], [final_case["report_id"]])
                with self.assertRaises(IntegrityError), owner() as connection:
                    connection.execute(update(tables["cases"]).where(
                        tables["cases"].c.id == UUID(final_case["id"])).values(patient_id=other_patient))
                with self.assertRaises(IntegrityError), owner() as connection:
                    connection.execute(update(tables["reports"]).where(
                        tables["reports"].c.id == UUID(final_case["report_id"])).values(case_id=other_case))

                report_wire = fhir_exchange._report_wire

                def revoke_during_report_search(*args):
                    output = report_wire(*args)
                    with owner() as connection:
                        grants = tables["fhir_grants"]
                        connection.execute(delete(grants).where(
                            grants.c.integration_id == machine_id, grants.c.version_id == UUID(signed["version_id"])))
                    return output

                try:
                    with patch.object(fhir_exchange, "_report_wire", side_effect=revoke_during_report_search):
                        machine("GET", f"DiagnosticReport?patient={patient['id']}", 409)
                finally:
                    manage("grant", machine_id, "version", signed["version_id"])
                exchange_bundle = machine("GET", "DiagnosticReport/" + final_case["report_id"] + "/$document", 200)
                self.assertTrue(any(item["resource"]["resourceType"] == "ServiceRequest" and
                                    item["resource"]["id"] == fhir_order["id"] for item in exchange_bundle["entry"]))
                self.assertIn("Request information", exchange_bundle["entry"][0]["resource"]["text"]["div"])
                if os.environ.get("PATHODESK_TEST_FHIR_JAVA_JAR"):
                    from fhir_independent_fixture import verify_independent_exchange

                    verify_independent_exchange(app, fhir_config, machine_token, peer_token,
                                                patient["id"], final_case["report_id"])
                    with owner() as connection:
                        connection.execute(delete(tables["fhir_rate_windows"]))
                with owner() as connection:
                    integration_row = tables["fhir_integrations"]
                    connection.execute(update(integration_row).where(integration_row.c.id == machine_id)
                                       .values(identifier_systems=["urn:one"]))
                machine("GET", "DiagnosticReport/" + final_case["report_id"] + "/$document", 404)
                with owner() as connection:
                    connection.execute(update(integration_row).where(integration_row.c.id == machine_id)
                                       .values(identifier_systems=["urn:two"]))
                machine("GET", "DiagnosticReport/" + final_case["report_id"] + "/$document", 404)
                with owner() as connection:
                    connection.execute(update(integration_row).where(integration_row.c.id == machine_id)
                                       .values(identifier_systems=["urn:one", "urn:two"]))
                self.assertEqual(machine("GET", "DiagnosticReport/" + final_case["report_id"] + "/$document", 200),
                                 exchange_bundle)
                report_exchange = exchange_audit("first", f"clinical?report_id={final_case['report_id']}&category=access&action=fhir.exchange&pagination=cursor")
                self.assertTrue(any(row["details"].get("version_id") == signed["version_id"]
                                    and row["version_number"] == signed["version_number"] for row in report_exchange["events"]))
                with owner() as connection:
                    connection.execute(update(integration_row).where(integration_row.c.id == machine_id)
                                       .values(label="Renamed synthetic integration", active=False))
                    invalid_audit = uuid4()
                    connection.execute(insert(tables["audit_events"]).values(
                        id=invalid_audit, actor_type="integration", actor_id=machine_id, action="fhir.exchange",
                        resource_type="DiagnosticReport", resource_id=UUID(final_case["report_id"]),
                        report_id=UUID(final_case["report_id"]), patient_id=UUID(fhir_patient["id"]), outcome="success",
                        details={"version_id": signed["version_id"]},
                    ))
                retrieved = exchange_audit("first", f"clinical?report_id={final_case['report_id']}&action=fhir.exchange&pagination=cursor")
                self.assertEqual({item["actor_display_name"] for item in retrieved["events"]}, {"Synthetic exchange"})
                self.assertTrue(all(item["actor_name_source"] == "recorded" for item in retrieved["events"]))
                self.assertNotIn(str(invalid_audit), {item["id"] for item in retrieved["events"]})
                with owner() as connection:
                    connection.execute(update(integration_row).where(integration_row.c.id == machine_id).values(active=True))
                from pathodesk.interoperability.fhir.r4 import export as machine_export
                build_exchange = machine_export._build_document

                def revoke_machine_grant(context, namespaces, format_version=None):
                    bundle = build_exchange(context, namespaces, format_version)
                    with owner() as connection:
                        grants = tables["fhir_grants"]
                        connection.execute(delete(grants).where(grants.c.integration_id == machine_id,
                                                                grants.c.version_id == UUID(signed["version_id"])))
                    return bundle

                with patch.object(machine_export, "_build_document", side_effect=revoke_machine_grant):
                    raced = machine("GET", "DiagnosticReport/" + final_case["report_id"] + "/$document", 404)
                self.assertEqual(raced["resourceType"], "OperationOutcome")
                with owner() as connection:
                    a = tables["audit_events"]
                    registration = connection.execute(select(a).where(
                        a.c.action == "patient.register", a.c.actor_id == machine_id,
                        a.c.patient_id == UUID(fhir_patient["id"]))).one()
                    self.assertEqual(registration.actor_type, "integration")
                    self.assertEqual(registration.details["integration_label"], "Synthetic exchange")
                    correlated = connection.execute(select(a).where(
                        a.c.correlation_id == registration.correlation_id)).all()
                    self.assertCountEqual([row.action for row in correlated], ["patient.register", "fhir.exchange"])
                    self.assertTrue(all(row.actor_id == machine_id and
                                        row.details["integration_label"] == "Synthetic exchange" for row in correlated))
                    grant_history = connection.execute(select(a.c.details).where(
                        a.c.action == "fhir.integration_manage", a.c.resource_id == machine_id)).scalars().all()
                    targets = {item["grant_kind"]: item["verified_grant_target"]
                               for item in grant_history if "verified_grant_target" in item}
                    self.assertEqual(targets, {"patient": patient["id"], "request": fhir_order["id"],
                                               "version": signed["version_id"]})
                    version_grants = {item["grant_id"] for item in grant_history
                                      if item.get("grant_kind") == "version" and item["operation"] == "grant"}
                    self.assertGreaterEqual(len(version_grants), 2)
                    self.assertTrue(any(item["operation"] == "revoke" and
                                        item.get("verified_grant_target") == signed["version_id"] for item in grant_history))
                    connection.execute(insert(tables["fhir_grants"]).values(
                        id=uuid4(), integration_id=machine_id, version_id=UUID(signed["version_id"])))
                    connection.exec_driver_sql("""
                        CREATE FUNCTION fixture_block_machine_release() RETURNS trigger LANGUAGE plpgsql AS $$
                        BEGIN
                            IF NEW.action = 'fhir.exchange' AND NEW.outcome = 'success' THEN
                                RAISE EXCEPTION 'fixture FHIR exchange audit failure' USING ERRCODE = '23514';
                            END IF;
                            RETURN NEW;
                        END $$;
                        CREATE TRIGGER fixture_block_machine_release BEFORE INSERT ON audit_events
                        FOR EACH ROW EXECUTE FUNCTION fixture_block_machine_release()
                    """)
                try:
                    blocked = machine("GET", "DiagnosticReport/" + final_case["report_id"] + "/$document", 503)
                    self.assertEqual(blocked["resourceType"], "OperationOutcome")
                    unsaved = {**order, "identifier": [{"system": "urn:one", "value": "ORDER-BLOCKED"}]}
                    machine("POST", "ServiceRequest", 503, json=unsaved)
                    blocked_patient = {**imported, "identifier": [{"system": "urn:one", "value": "PATIENT-BLOCKED"}],
                                       "name": [{"given": ["Synthetic"], "family": "Blocked Import"}]}
                    machine("POST", "Patient", 503, json=blocked_patient)
                    with owner() as connection:
                        persisted = tables["examination_requests"]
                        self.assertIsNone(connection.scalar(select(persisted.c.id).where(
                            persisted.c.system == "urn:one", persisted.c.value == "ORDER-BLOCKED")))
                        identifiers = tables["patient_identifiers"]
                        self.assertIsNone(connection.scalar(select(identifiers.c.id).where(
                            identifiers.c.system == "urn:one", identifiers.c.value == "PATIENT-BLOCKED")))
                finally:
                    with owner() as connection:
                        connection.exec_driver_sql("DROP TRIGGER fixture_block_machine_release ON audit_events")
                with owner() as connection:
                    connection.exec_driver_sql("""
                        CREATE CONSTRAINT TRIGGER fixture_block_machine_commit AFTER INSERT ON audit_events
                        DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION fixture_block_machine_release()
                    """)
                try:
                    failed = {**order, "identifier": [{"system": "urn:one", "value": "ORDER-COMMIT-FAILED"}]}
                    self.assertEqual(machine("POST", "ServiceRequest", 409, json=failed)["resourceType"],
                                     "OperationOutcome")
                    with owner() as connection:
                        persisted = tables["examination_requests"]
                        self.assertIsNone(connection.scalar(select(persisted.c.id).where(
                            persisted.c.system == "urn:one", persisted.c.value == "ORDER-COMMIT-FAILED")))
                finally:
                    with owner() as connection:
                        connection.exec_driver_sql("DROP TRIGGER fixture_block_machine_commit ON audit_events")
                        connection.exec_driver_sql("DROP FUNCTION fixture_block_machine_release()")
                exported = fhir("first", signed["version_id"])
                self.assertEqual(exported.outcome, ExportOutcome.VALID_BASE_R4, exported.code)
                from dataclasses import replace
                self.assertEqual(fhir("second", signed["version_id"],
                                      principal=replace(fhir_principal("first"), id=identities["second"])).outcome,
                                 ExportOutcome.UNAUTHORIZED)
                def validator_fixture(label, result):
                    if os.environ.get("PATHODESK_TEST_FHIR_ARTIFACTS") == "1":
                        fixtures = Path("local-data/fhir-validation/live")
                        fixtures.mkdir(exist_ok=True, parents=True)
                        (fixtures / f"{label}.json").write_bytes(result.payload)

                validator_fixture("original", exported)
                exported_resources = [entry["resource"] for entry in json.loads(exported.payload)["entry"]]
                self.assertEqual(exported_resources[0]["resourceType"], "Composition")
                self.assertEqual(sum(resource["resourceType"] == "Specimen" for resource in exported_resources), 2)
                self.assertEqual(sum(resource["resourceType"] == "Observation" for resource in exported_resources), 3)
                self.assertIn(b"Synthetic second", exported.payload)
                self.assertNotIn(b"Changed synthetic", exported.payload)
                self.assertEqual(exported.payload, fhir("second", VersionSelection.LATEST_ISSUED).payload)
                self.assertEqual(fhir("external", signed["version_id"]).outcome, ExportOutcome.UNAUTHORIZED)
                self.assertEqual(fhir("first", signed["version_id"], report_id=str(other_report)).outcome,
                                 ExportOutcome.UNAUTHORIZED)
                self.assertEqual(fhir("first", signed["version_id"], Representation.MII).outcome,
                                 ExportOutcome.PROFILE_UNRESOLVED)
                with owner() as connection:
                    event = tables["audit_events"]
                    details = connection.execute(select(event.c.details).where(
                        event.c.report_id == UUID(final_case["report_id"]), event.c.action == "report.export",
                        event.c.outcome == "success").limit(1)).scalar_one()
                    self.assertEqual(details["version_id"], signed["version_id"])
                    self.assertNotIn("Synthetic diagnosis", str(details))
                    connection.execute(insert(tables["issued_report_access"]).values(
                        version_id=UUID(signed["version_id"]), user_id=identities["external"]))
                self.assertEqual(fhir("external", signed["version_id"]).payload, exported.payload)
                self.assertEqual(fhir("external", VersionSelection.LATEST_ISSUED).outcome, ExportOutcome.UNAUTHORIZED)
                from pathodesk.interoperability.fhir.r4 import export as fhir_export

                def revoke_during_construction(context, namespaces):
                    bundle = build_document(context, namespaces)
                    with self.assertRaises(DBAPIError) as busy, owner() as connection:
                        reports = tables["reports"]
                        connection.execute(select(reports.c.id).where(reports.c.id == context.report_id)
                                           .with_for_update(nowait=True))
                    self.assertEqual(busy.exception.orig.sqlstate, "55P03")
                    with owner() as connection:
                        grants = tables["issued_report_access"]
                        connection.execute(delete(grants).where(grants.c.version_id == UUID(signed["version_id"]),
                                                                grants.c.user_id == identities["external"]))
                    return bundle

                build_document = fhir_export._build_document
                with patch.object(fhir_export, "_build_document", side_effect=revoke_during_construction):
                    revoked = fhir("external", signed["version_id"])
                self.assertEqual(revoked.outcome, ExportOutcome.UNAUTHORIZED)
                self.assertIsNone(revoked.payload)
                self.assertEqual(fhir("external", signed["version_id"]).outcome, ExportOutcome.UNAUTHORIZED)

                def invalidate_during_construction(context, namespaces):
                    bundle = build_document(context, namespaces)
                    with owner() as connection:
                        users = tables["users"]
                        connection.execute(update(users).where(users.c.id == identities["first"])
                                           .values(session_generation=1))
                    return bundle

                with patch.object(fhir_export, "_build_document", side_effect=invalidate_during_construction):
                    invalidated = fhir("first", signed["version_id"])
                self.assertEqual(invalidated.code, "export_session_invalid")
                self.assertIsNone(invalidated.payload)
                fresh_cookie = token_urlsafe(32)
                auth.store.put("session", fresh_cookie, {"user_id": str(identities["first"]), "subject": "first",
                               "access_token": "fixture-token", "csrf": "fixture-csrf", "generation": 1}, time() + 120)
                actor_headers["first"]["cookie"] = f"{COOKIE}={fresh_cookie}"

                def deactivate_role_during_construction(context, namespaces):
                    bundle = build_document(context, namespaces)
                    with owner() as connection:
                        roles = tables["roles"]
                        connection.execute(update(roles).where(roles.c.name == "Pathologist").values(is_active=False))
                    return bundle

                try:
                    with patch.object(fhir_export, "_build_document", side_effect=deactivate_role_during_construction):
                        deactivated = fhir("first", signed["version_id"])
                    self.assertEqual(deactivated.outcome, ExportOutcome.UNAUTHORIZED)
                    self.assertIsNone(deactivated.payload)
                finally:
                    with owner() as connection:
                        roles = tables["roles"]
                        connection.execute(update(roles).where(roles.c.name == "Pathologist").values(is_active=True))

                write_audit = fhir_export.audit

                def revoke_after_final_decision(*args, **kwargs):
                    with owner() as connection:
                        roles = tables["roles"]
                        connection.execute(update(roles).where(roles.c.name == "Pathologist").values(is_active=False))
                    write_audit(*args, **kwargs)

                try:
                    prior_principal = fhir_principal("first")
                    with patch.object(fhir_export, "audit", side_effect=revoke_after_final_decision):
                        ordered_export = fhir("first", signed["version_id"], principal=prior_principal)
                    self.assertEqual(ordered_export.payload, exported.payload)
                    self.assertEqual(fhir("first", signed["version_id"], principal=prior_principal).outcome,
                                     ExportOutcome.UNAUTHORIZED)
                finally:
                    with owner() as connection:
                        roles = tables["roles"]
                        connection.execute(update(roles).where(roles.c.name == "Pathologist").values(is_active=True))
                with owner() as connection:
                    connection.exec_driver_sql("""
                        CREATE FUNCTION fixture_block_fhir_export() RETURNS trigger LANGUAGE plpgsql AS $$
                        BEGIN
                            IF NEW.action = 'report.export' THEN
                                RAISE EXCEPTION 'fixture FHIR audit failure' USING ERRCODE = '23514';
                            END IF;
                            RETURN NEW;
                        END $$;
                        CREATE TRIGGER fixture_block_fhir_export BEFORE INSERT ON audit_events
                        FOR EACH ROW EXECUTE FUNCTION fixture_block_fhir_export()
                    """)
                try:
                    denied_payload = fhir("first", signed["version_id"])
                    self.assertEqual(denied_payload.outcome, ExportOutcome.UNAVAILABLE)
                    self.assertIsNone(denied_payload.payload)
                finally:
                    with owner() as connection:
                        connection.exec_driver_sql("DROP TRIGGER fixture_block_fhir_export ON audit_events")
                        connection.exec_driver_sql("DROP FUNCTION fixture_block_fhir_export()")
                for intent in ("preview", "export"):
                    self.assertEqual(call("first", "GET", final_path + "/finalized?intent=" + intent, 200), signed)
                # Start the independent revision scenarios in a fresh test window.
                # The shared rate limits are exercised by their own concurrency test.
                with owner() as connection:
                    connection.execute(delete(tables["fhir_rate_windows"]))
                revisions_path = final_path + "/revisions"
                version_path = final_path + "/versions/" + signed["version_id"]
                start = {"base_version_id": signed["version_id"], "kind": "addendum",
                         "reason": "Synthetic pending urgent clarification", "impact": "urgent"}
                call("admin", "POST", revisions_path, 403, json=start)
                call("first", "POST", f"/reports/{other_report}/revisions", 404, json=start)
                # Commit a non-blocking revision through the normal workflow after the
                # search has populated its identity map and before it locks its page.
                execute = Session.execute
                revision_during_search = None

                def start_before_page_lock(session, statement, *args, **kwargs):
                    nonlocal revision_during_search
                    if (revision_during_search is None and getattr(statement, "_for_update_arg", None) is not None
                        and "ORDER BY reports.id FOR UPDATE" in str(statement)):
                        revision_during_search = call("first", "POST", revisions_path, 201,
                                                      json={**start, "impact": "none"})
                    return execute(session, statement, *args, **kwargs)

                with patch.object(Session, "execute", start_before_page_lock):
                    refreshed = machine("GET", f"DiagnosticReport?patient={patient['id']}", 200)
                self.assertIsNotNone(revision_during_search)
                self.assertEqual(refreshed["entry"][0]["resource"]["id"], final_case["report_id"])
                call("first", "DELETE", revisions_path, 204, json={
                    "lease_id": revision_during_search["lease"]["lease_id"],
                    "revision": revision_during_search["revision"],
                })
                working = call("first", "POST", revisions_path, 201, json=start)
                self.assertEqual(working["report_status"], "addendum_in_progress")
                self.assertEqual(fhir("first", signed["version_id"]).outcome, ExportOutcome.UNSAFE)
                call("second", "POST", revisions_path, 409, json=start)
                self.assertEqual(call("second", "GET", final_path + "/finalized", 200)["version_id"], signed["version_id"])
                self.assertIn("subject to an urgent correction", call("second", "GET", version_path + "?rendering=document", 200)["urgent_warning"])
                revision_access = {"lease_id": working["lease"]["lease_id"], "revision": working["revision"]}
                verify_fresh("first")
                call("first", "POST", final_path + "/finalize", 422, json={**revision_access, "confirmed": True})
                altered = {**working["draft"], "sections": {"diagnosis": "Must remain protected"}}
                call("first", "PUT", final_path + "/draft", 409, json={**revision_access, "draft": altered})
                call("first", "DELETE", revisions_path, 204, json=revision_access)
                self.assertIn("subject to an urgent correction", call("second", "GET", version_path + "?rendering=document", 200)["urgent_warning"])
                followup_path = final_path + "/revision-followup"
                concern = working["revision_metadata"]["revision_id"]
                call("first", "POST", final_path + "/revision-notifications", 204, json={
                    "revision_id": concern, "recipient": "Synthetic clinician", "organization": "Synthetic ward",
                    "method": "Telephone", "communicated_at": datetime.now(timezone.utc).isoformat(),
                    "information": "Synthetic safety warning", "outcome": "failed_contact", "notification_kind": "error_warning",
                })
                urgent_followup = next(item for item in call("first", "GET", followup_path, 200)
                                       if item["revision_id"] == concern)
                self.assertEqual(len(urgent_followup["attempts"]), 1)
                call("first", "POST", final_path + "/resolve-urgent-concern", 204,
                     json={"revision_id": concern, "reason": "Synthetic resolution"})
                working = call("first", "POST", revisions_path, 201, json={**start, "impact": "potential"})
                self.assertGreater(working["revision"], revision_access["revision"])
                current_access = {"lease_id": working["lease"]["lease_id"], "revision": working["revision"]}
                additional = {**working["draft"], "supplementary_findings": "Synthetic supplementary findings"}
                saved_addendum = call("first", "PUT", final_path + "/draft", 200, json={**current_access, "draft": additional})
                call("first", "POST", final_path + "/finalize", 409, json={**current_access, "confirmed": True})
                appended = call("first", "POST", final_path + "/finalize", 200,
                                json={**current_access, "revision": saved_addendum["revision"], "confirmed": True})
                self.assertEqual(appended["version_number"], 2)
                self.assertEqual(appended["addenda"][0]["number"], 1)
                self.assertEqual(appended["addenda"][0]["name"], "Synthetic first")
                self.assertEqual(appended["clinical_authorization"]["name"], "Synthetic second")
                self.assertEqual(appended["letterhead"], signed["letterhead"])
                self.assertIsNone(appended["urgent_warning"])
                self.assertEqual(fhir("first", appended["version_id"]).outcome, ExportOutcome.UNSAFE)
                self.assertEqual(fhir("external", appended["version_id"]).outcome, ExportOutcome.UNAUTHORIZED)
                machine("GET", "DiagnosticReport/" + final_case["report_id"] + "/$document", 404)
                call("first", "GET", version_path + "?rendering=document&intent=export&expected_superseded=false", 409)
                historical_doc = call("first", "GET", version_path + "?rendering=document&intent=export&expected_superseded=true", 200)
                self.assertTrue(historical_doc["superseded"])
                self.assertEqual(historical_doc["authorized_at"], signed["authorized_at"])
                amendment = {**start, "kind": "amendment", "category": "diagnostic", "impact": "none"}
                call("first", "POST", revisions_path, 409, json=amendment)
                amendment["base_version_id"] = appended["version_id"]
                working = call("first", "POST", revisions_path, 201, json=amendment)
                self.assertEqual(working["draft"]["carried_findings"], [
                    {"number": 1, "text": "Synthetic supplementary findings", "removal_reason": None},
                ])
                revision_access = {"lease_id": working["lease"]["lease_id"], "revision": working["revision"]}
                call("first", "POST", final_path + "/finalize", 422, json={**revision_access, "confirmed": True})
                canonical_path = revisions_path + "/canonical-review"
                review = call("first", "GET", canonical_path, 200)
                self.assertIn("patient", {item["field"] for item in review["changes"]})
                self.assertEqual(working["draft"]["patient"], signed["draft"]["patient"])
                call("first", "POST", canonical_path, 409, json={**revision_access, "review_token": "stale"})
                working = call("first", "POST", canonical_path, 200, json={
                    **revision_access, "review_token": review["review_token"],
                })
                self.assertEqual(working["draft"]["patient"]["given_names"], "Changed synthetic demographic")
                revision_access["revision"] = working["revision"]
                working["draft"]["sections"]["diagnosis"] = "Synthetic corrected diagnosis with supplementary findings"
                working["draft"]["carried_findings"][0]["text"] = "Synthetic corrected supplementary finding"
                corrected = call("first", "PUT", final_path + "/draft", 200, json={**revision_access, "draft": working["draft"]})
                self.assertEqual(call("first", "GET", final_path + "/draft", 200)["draft"]["carried_findings"],
                                 working["draft"]["carried_findings"])
                amendment_command = {**revision_access, "revision": corrected["revision"], "confirmed": True}
                call("first", "POST", final_path + "/finalize", 422, json=amendment_command)
                amended = call("first", "POST", final_path + "/finalize", 200,
                               json={**amendment_command, "prior_addenda_reviewed": True})
                self.assertEqual(amended["version_number"], 3)
                self.assertEqual(amended["carried_findings"][0]["name"], "Synthetic first")
                self.assertEqual(amended["carried_findings"][0]["text"], "Synthetic corrected supplementary finding")
                self.assertEqual(amended["addenda"], [])
                self.assertEqual(amended["original_authorization"]["name"], "Synthetic second")
                self.assertEqual(amended["draft"]["sections"]["diagnosis"], working["draft"]["sections"]["diagnosis"])
                self.assertEqual(call("first", "GET", final_path, 200)["status"], "amended")
                self.assertNotEqual(amended["letterhead"], signed["letterhead"])
                next_addendum = call("second", "POST", revisions_path, 201, json={
                    **start, "base_version_id": amended["version_id"], "impact": "none",
                })
                next_access = {"lease_id": next_addendum["lease"]["lease_id"], "revision": next_addendum["revision"]}
                next_addendum["draft"]["supplementary_findings"] = "Second synthetic supplementary finding"
                new_saved = call("second", "PUT", final_path + "/draft", 200, json={**next_access, "draft": next_addendum["draft"]})
                verify_fresh("second")
                later = call("second", "POST", final_path + "/finalize", 200,
                             json={**next_access, "revision": new_saved["revision"], "confirmed": True})
                self.assertEqual(later["version_number"], 4)
                self.assertEqual(later["addenda"][0]["number"], 2)
                self.assertEqual(later["carried_findings"], amended["carried_findings"])
                for revision in call("first", "GET", followup_path, 200):
                    if not revision["issued_version_id"]:
                        continue
                    attempt = {"revision_id": revision["revision_id"], "recipient": "Synthetic referrer",
                               "organization": "Synthetic organization", "method": "Telephone",
                               "communicated_at": datetime.now(timezone.utc).isoformat(),
                               "information": "Synthetic issuance notification", "outcome": "successful"}
                    call("first", "POST", final_path + "/revision-notifications", 204,
                         json={**attempt, "notification_kind": "issued_revision"})
                validator_fixture("addendum", fhir("first", appended["version_id"]))
                validator_fixture("amendment-carried", fhir("first", amended["version_id"]))
                issued_revision = fhir("first", later["version_id"])
                self.assertEqual(issued_revision.outcome, ExportOutcome.VALID_BASE_R4, issued_revision.code)
                self.assertIn(b"Synthetic corrected supplementary finding", issued_revision.payload)
                self.assertIn(b"Second synthetic supplementary finding", issued_revision.payload)
                validator_fixture("addendum-after-amendment", issued_revision)
                self.assertEqual(fhir("first", signed["version_id"]).payload, exported.payload)
                from pathodesk import db_models
                from pathodesk.clinical_finalization import issued_snapshot
                from pathodesk.interoperability.fhir.r4.snapshot import document_context

                with owner() as connection, Session(bind=connection) as session:
                    report_row = session.get(db_models.Report, UUID(final_case["report_id"]))
                    case_patient_id = session.get(db_models.Case, report_row.case_id).patient_id
                    original, signature = issued_snapshot(session, report_row.id, version_id=UUID(signed["version_id"]))
                    historical = document_context(report_row, original, signature, session.scalars(
                        select(db_models.SpecimenFindings).where(db_models.SpecimenFindings.report_version_id == original.id)),
                        case_patient_id=case_patient_id)
                    self.assertEqual(historical.patient.given_names, signed["draft"]["patient"]["given_names"])
                    self.assertEqual(historical.clinical_author.name, "Synthetic second")
                    self.assertEqual(historical.statuses.diagnostic_report, "final")
                    newest, signature = issued_snapshot(session, report_row.id)
                    current = document_context(report_row, newest, signature, session.scalars(
                        select(db_models.SpecimenFindings).where(db_models.SpecimenFindings.report_version_id == newest.id)),
                        case_patient_id=case_patient_id)
                    self.assertEqual(current.statuses.diagnostic_report, "appended")
                    self.assertEqual(current.carried_findings[0].number, 1)
                    self.assertEqual(current.addenda[0].number, 2)
                urgent = {**amendment, "base_version_id": later["version_id"], "impact": "urgent"}
                pending = call("first", "POST", revisions_path, 201, json=urgent)
                concern_id = pending["revision_metadata"]["revision_id"]
                call("first", "DELETE", revisions_path, 204, json={"lease_id": pending["lease"]["lease_id"], "revision": pending["revision"]})
                pending = call("first", "POST", revisions_path, 201, json={**urgent, "concern_id": concern_id})
                resumed_id = pending["revision_metadata"]["revision_id"]
                notification_attempt = {"revision_id": resumed_id, "recipient": "Synthetic referrer", "organization": "Synthetic organization",
                                        "method": "Telephone", "communicated_at": datetime.now(timezone.utc).isoformat(),
                                        "information": "Synthetic safety warning", "outcome": "successful"}
                call("first", "POST", final_path + "/revision-notifications", 409,
                     json={**notification_attempt, "notification_kind": "issued_revision"})
                with owner() as connection:
                    # Previously recorded warning attempts may reference the resumed draft UUID.
                    connection.execute(insert(tables["audit_events"]).values(
                        actor_type="user", actor_id=identities["second"], action="report.notification_attempt",
                        resource_type="report_version", resource_id=UUID(later["version_id"]),
                        report_id=UUID(final_case["report_id"]), patient_id=UUID(patient["id"]), outcome="success",
                        details={**notification_attempt, "notification_kind": "error_warning", "outcome": "failed_contact"},
                    ))
                call("first", "POST", final_path + "/revision-notifications", 204,
                     json={**notification_attempt, "notification_kind": "error_warning"})
                related = {row["revision_id"]: row for row in call("first", "GET", followup_path, 200)}
                self.assertFalse(related[concern_id]["warning_outstanding"])
                self.assertFalse(related[resumed_id]["warning_outstanding"])
                self.assertEqual([attempt["revision_id"] for attempt in related[concern_id]["attempts"]], [resumed_id, concern_id])
                self.assertEqual([attempt["actor_id"] for attempt in related[concern_id]["attempts"]],
                                 [str(identities["second"]), str(identities["first"])])
                self.assertEqual(related[resumed_id]["attempts"], [])
                access_pending = {"lease_id": pending["lease"]["lease_id"], "revision": pending["revision"]}
                self.assertEqual([item["number"] for item in pending["draft"]["carried_findings"]], [1, 2])
                self.assertEqual(sum(row["urgent_pending"] for row in call("first", "GET", followup_path, 200)), 1)
                pending["draft"]["carried_findings"][0]["removal_reason"] = " "
                call("first", "PUT", final_path + "/draft", 422, json={**access_pending, "draft": pending["draft"]})
                pending["draft"]["carried_findings"][0]["removal_reason"] = "Synthetic superseded conclusion"
                pending = call("first", "PUT", final_path + "/draft", 200, json={**access_pending, "draft": pending["draft"]})
                self.assertFalse(next(row for row in call("first", "GET", followup_path, 200)
                                      if row["revision_id"] == resumed_id)["notification_outstanding"])
                replacement = call("first", "POST", final_path + "/finalize", 200, json={
                    **access_pending, "revision": pending["revision"], "confirmed": True, "prior_addenda_reviewed": True,
                })
                self.assertEqual([item["number"] for item in replacement["carried_findings"]], [2])
                affected = call("first", "GET", final_path + "/versions/" + later["version_id"] + "?rendering=document", 200)
                self.assertTrue(affected["correction_issued"])
                self.assertIsNone(affected["urgent_warning"])
                rows = call("first", "GET", followup_path, 200)
                notification = next(row for row in rows if row["issued_version_id"] == replacement["version_id"])
                self.assertTrue(notification["notification_outstanding"])
                for outcome in ("failed_contact", "acknowledgment_pending", "successful"):
                    call("first", "POST", final_path + "/revision-notifications", 204, json={
                        "revision_id": notification["revision_id"], "recipient": "Synthetic referring physician",
                        "organization": "Synthetic service", "method": "Telephone",
                        "communicated_at": datetime.now(timezone.utc).isoformat(),
                        "information": "Synthetic communication record", "outcome": outcome, "notification_kind": "issued_revision",
                    })
                    notification = next(row for row in call("first", "GET", followup_path, 200)
                                        if row["revision_id"] == notification["revision_id"])
                    self.assertEqual(notification["notification_outstanding"], outcome != "successful")
                self.assertEqual(len(notification["attempts"]), 3)
                self.assertEqual(notification["attempts"][0]["recorded_by"], "Synthetic first")
                self.assertEqual(fhir("first", later["version_id"]).outcome, ExportOutcome.UNSAFE)
                self.assertEqual(fhir("first", signed["version_id"]).outcome, ExportOutcome.UNSAFE)
                corrected_export = fhir("first", replacement["version_id"])
                self.assertEqual(corrected_export.outcome, ExportOutcome.VALID_BASE_R4, corrected_export.code)
                validator_fixture("corrective-amendment", corrected_export)
                with owner() as connection:
                    connection.execute(insert(tables["audit_events"]).values(
                        actor_type="user", actor_id=identities["first"], action="report.notification_attempt",
                        resource_type="report_version", resource_id=UUID(replacement["version_id"]),
                        report_id=UUID(final_case["report_id"]), outcome="success", details={"revision_id": str(uuid4())},
                    ))
                malformed_history = fhir("first", replacement["version_id"])
                self.assertEqual(malformed_history.code, "exchange_safety_state_unknown")
                self.assertIsNone(malformed_history.payload)
                version_history = call("first", "GET", final_path + "/issued-versions?history=true", 200)
                self.assertEqual([row["revision_type"] for row in version_history],
                                 ["amendment", "addendum", "amendment", "addendum", "original"])
                self.assertEqual(version_history[0]["id"], replacement["version_id"])
                self.assertFalse(version_history[0]["superseded"])
                self.assertEqual(version_history[-2]["authorizer_name"], "Synthetic first")
                self.assertTrue(version_history[-1]["superseded"])
                call("admin", "GET", final_path + "/issued-versions?history=true", 403)
                communication = audit_page(report_id=final_case["report_id"], category="communication", limit=100)["events"]
                self.assertTrue(any(row["version_number"] == replacement["version_number"] and
                                    row["details"].get("recipient") == "Synthetic referring physician" for row in communication))
                with owner() as connection:
                    # Removing a role grant applies to the already-issued cookie.
                    code = connection.scalar(select(tables["permissions"].c.id).where(tables["permissions"].c.code == "draft.edit"))
                    role = connection.scalar(select(tables["roles"].c.id).where(tables["roles"].c.name == "Pathologist"))
                    connection.execute(delete(tables["role_permissions"]).where(
                        tables["role_permissions"].c.permission_id == code, tables["role_permissions"].c.role_id == role))
                call("second", "POST", report + "/lease", 403)

                version = uuid4()
                instant = datetime.now(timezone.utc)
                historical = report + "/versions/" + str(version)
                with owner() as connection:
                    connection.execute(insert(tables["report_versions"]).values(
                        id=version, report_id=UUID(case["report_id"]), case_id=UUID(case["id"]), version_number=1,
                        completed_at=instant, completed_by=identities["first"], diagnosis="Synthetic issued text",
                        reporting_pathologist_name="Synthetic first", patient_snapshot={}, case_snapshot={},
                        letterhead_snapshot={}, template_contributions_snapshot=[], review_state_snapshot={}))
                    connection.execute(insert(tables["specimen_findings"]).values(
                        report_version_id=version, specimen_id=UUID(specimen["id"]), case_id=UUID(case["id"]),
                        specimen_identifier=specimen["identifier"], specimen_name="Synthetic biopsy", position=0))
                    connection.execute(update(tables["report_versions"]).where(
                        tables["report_versions"].c.id == version).values(sealed_at=instant))
                call("external", "GET", historical, 404)
                call("external", "HEAD", historical, 404)
                manage("grant", machine_id, "version", version, expected=1)

                with patch.dict(os.environ, {"PATHODESK_ENVIRONMENT": "development",
                                             "PATHODESK_DEVELOPMENT_SUPERADMIN_ID": str(identities["developer"])}):
                    extra = call("accession", "POST", f"/patients/{patient['id']}/cases", 201, json={
                        "date_received": "2025-01-02", "clinical_information": "Synthetic override check.",
                    })
                    extra_report = f"/reports/{extra['report_id']}"
                    call("accession", "POST", f"/cases/{extra['id']}/specimens", 201, json={"specimen_name": "Synthetic biopsy"})
                    self.assertTrue(call("developer", "GET", extra_report, 200)["can_claim"])
                    assigned = call("developer", "PUT", f"/cases/{extra['id']}/assignment", 200, json={
                        "expected_pathologist_id": None, "pathologist_id": str(identities["developer"]),
                    })
                    self.assertEqual(assigned, {"assigned_pathologist_id": str(identities["developer"]),
                                                "assigned_pathologist_name": "Synthetic developer"})
                    self.assertTrue(call("developer", "GET", extra_report, 200)["can_manage_review"])
                    access = call("developer", "POST", extra_report + "/lease", 201)
                    draft = call("developer", "GET", extra_report + "/draft", 200)
                    transition = {"lease_id": access["lease_id"], "revision": draft["revision"]}
                    self.assertEqual(call("developer", "PUT", extra_report + "/status", 200,
                                          json={**transition, "status": "ready_for_review"})["report_status"], "ready_for_review")
                    self.assertEqual(call("developer", "PUT", extra_report + "/status", 200,
                                          json={**transition, "status": "draft"})["report_status"], "draft")
                    draft["draft"]["sections"]["diagnosis"] = "Synthetic override diagnosis."
                    override_draft = call("developer", "PUT", extra_report + "/draft", 200,
                                 json={**transition, "draft": draft["draft"]})
                    verify_fresh("developer")
                    signed_override = call("developer", "POST", extra_report + "/finalize", 200,
                                           json={**transition, "revision": override_draft["revision"], "confirmed": True})
                    self.assertEqual(signed_override["draft"]["reporting_pathologist"], "Synthetic developer")
                    override_revision = call("developer", "POST", extra_report + "/revisions", 201, json={
                        "base_version_id": signed_override["version_id"], "kind": "addendum",
                        "reason": "Synthetic override supplement", "impact": "none",
                    })
                    override_access = {"lease_id": override_revision["lease"]["lease_id"], "revision": override_revision["revision"]}
                    override_revision["draft"]["supplementary_findings"] = "Synthetic override addendum"
                    override_saved = call("developer", "PUT", extra_report + "/draft", 200, json={
                        **override_access, "draft": override_revision["draft"],
                    })
                    override_addendum = call("developer", "POST", extra_report + "/finalize", 200, json={
                        **override_access, "revision": override_saved["revision"], "confirmed": True,
                    })
                    self.assertEqual(override_addendum["addenda"][0]["actor_id"], str(identities["developer"]))
                    self.assertEqual(client.get(f"/api/audit/clinical?report_id={extra['report_id']}",
                                                headers=actor_headers["developer"]).status_code, 200)
                    self.assertEqual(client.get(admin_history, headers=actor_headers["developer"]).status_code, 200)
                    developer_page = client.get("/api/audit/clinical", params={
                        "pagination": "cursor", "report_id": extra["report_id"], "category": "authorization",
                    }, headers=actor_headers["developer"])
                    self.assertEqual(developer_page.status_code, 200)
                    self.assertTrue(any(event["actor_display_name"] == "Synthetic developer"
                                        for event in developer_page.json()["events"]))
                    with owner() as connection:
                        event = tables["audit_events"]
                        self.assertEqual(set(connection.scalars(select(event.c.actor_id).where(
                            event.c.resource_id == UUID(extra["report_id"]), event.c.action == "report.status_change",
                        ))), {identities["developer"]})
                self.assertEqual(call("first", "GET", historical, 200)["document_status"], "NON-FINAL")
                with owner() as connection:
                    connection.execute(insert(tables["issued_report_access"]).values(version_id=version, user_id=identities["external"]))
                call("external", "GET", historical, 404)
                with owner() as connection:
                    connection.execute(insert(tables["report_version_authorizations"]).values(
                        report_version_id=version, authorized_at=instant, authorized_by=identities["first"],
                        issued_at=instant, issued_by=identities["first"]))
                issued = call("external", "GET", historical, 200)
                self.assertEqual(issued["report"]["diagnosis"], "Synthetic issued text")
                self.assertIsNone(issued["document_status"])
                call("external", "HEAD", historical, 204)
                self.assertEqual(len(call("external", "GET", "/issued-reports", 200)), 1)
                call("external", "GET", report + "/versions", 403)
                call("external", "GET", report + "/draft", 403)
                call("external", "GET", report, 403)
                call("external", "POST", report + "/preview", 403, json={})
                call("external", "PUT", status_path, 403, json={**change, "status": "ready_for_review"})
                with owner() as connection:
                    connection.execute(update(tables["reports"]).where(
                        tables["reports"].c.id == UUID(case["report_id"])).values(status="finalized"))
                call("developer", "POST", report + "/lease", 409)
                locked_preview = call("developer", "POST", report + "/preview", 200, json={
                    "id": saved["id"], "case_id": saved["case"]["id"],
                    "patient": {**saved["patient"], "cases": [{**saved["case"], "specimens": specimen_metadata}]},
                    "diagnosis": "Forged preview diagnosis",
                })
                self.assertEqual(locked_preview["report"]["diagnosis"], "Synthetic findings")
                self.assertEqual(call("external", "GET", historical, 200)["report"]["diagnosis"], "Synthetic issued text")
                with owner() as connection:
                    connection.execute(delete(tables["issued_report_access"]).where(tables["issued_report_access"].c.version_id == version))
                call("external", "GET", historical, 404)
                call("external", "HEAD", historical, 404)

    def test_persistent_registration_revision_and_case_numbering(self):
        with self.persistent_environment() as (owner, actor), TestClient(app, client=("127.0.0.1", 50000)) as client:
            def register(first, birth, identifiers=(), confirmed=()):
                return client.post("/api/persistent/patients", json={
                    "first_name": first, "last_name": "López", "birth_date": birth,
                    "external_identifiers": identifiers, "confirmed_matches": confirmed,
                })

            external = [{"system": "urn:one", "value": "00012"}, {"system": "urn:two", "value": "00012"}]
            for value in ("20220-05-12", "1980-02-30", "2090-05-12", None):
                rejected = register("Synthetic invalid date", value)
                self.assertEqual(rejected.status_code, 422)
                self.assertEqual(rejected.json()["detail"]["issues"][0]["path"][-1], "birth_date")
            response = register("Äna  María", "1990-01-01", external)
            self.assertEqual(response.status_code, 201, response.text)
            patient = response.json()
            self.assertEqual(patient["first_name"], "Äna  María")
            self.assertRegex(patient["identifiers"][0]["value"], r"^LAB-[0-9]{6}-[0-9]$")
            self.assertTrue(valid_lab_identifier(patient["identifiers"][0]["value"]))
            self.assertEqual(patient["identifiers"][0]["system"], LAB_SYSTEM)
            same = register("Äna  María", "1990-01-01")
            self.assertEqual(same.json()["detail"]["code"], "potential_duplicates")
            candidate, = same.json()["detail"]["matches"]
            self.assertEqual(candidate["id"], patient["id"])
            self.assertEqual(candidate["laboratory_identifier"], patient["identifiers"][0]["value"])
            self.assertCountEqual(candidate["external_identifiers"], external)
            self.assertEqual(candidate["match_reason"], "exact_names")
            self.assertEqual(register("Äna  María", "1990-01-01", confirmed=[patient["id"]]).status_code, 201)
            duplicate = register("Other", "1991-01-01", external[:1])
            self.assertEqual(duplicate.json()["detail"], {
                "code": "identifier_already_registered", "patient_id": patient["id"],
            })
            search = client.get("/api/persistent/patients", params={
                "family": "LÓ", "birth_date": "1990-01-01", "identifier": "001", "namespace": "urn:one",
            })
            self.assertEqual([row["id"] for row in search.json()], [patient["id"]])
            exact = client.get("/api/persistent/patients/by-identifier", params={"system": "urn:two", "value": "00012"})
            self.assertEqual(exact.json()["id"], patient["id"])
            distinct = register("Other", "1991-01-01", [
                {"system": "urn:race", "value": "00012"}, {"system": "urn:race", "value": "A-00/β"},
            ])
            self.assertEqual(distinct.status_code, 201, distinct.text)
            ambiguous = client.get("/api/persistent/patients", params={"identifier": "00012", "exact": True})
            self.assertEqual({row["id"] for row in ambiguous.json()}, {patient["id"], distinct.json()["id"]})
            punctuation = client.get("/api/persistent/patients", params={
                "identifier": "A-00/β", "namespace": "urn:race", "exact": True,
            })
            self.assertEqual([row["id"] for row in punctuation.json()], [distinct.json()["id"]])
            combined = client.get("/api/persistent/patients", params={
                "given": "äNA  mArÍA", "family": "LÓ", "birth_date": "1990-01-01",
                "laboratory_identifier": patient["identifiers"][0]["value"],
                "identifier": "00012", "namespace": "urn:two",
            })
            self.assertEqual([row["id"] for row in combined.json()], [patient["id"]])
            for system, code in ((LAB_SYSTEM, "laboratory_identifier_reserved"),
                                 ("urn:unknown", "issuing_authority_not_configured")):
                refused = register("Unconfigured", "1992-01-01", [{"system": system, "value": "00012"}])
                self.assertEqual(refused.status_code, 422)
                self.assertEqual(refused.json()["detail"]["code"], code)
            path = f"/api/persistent/patients/{patient['id']}"
            bad_case = client.post(path + "/cases", json={"date_received": "2099-01-01"})
            self.assertEqual(bad_case.status_code, 422)
            with owner() as connection:
                connection.exec_driver_sql("""
                    CREATE FUNCTION synthetic_reject_commit() RETURNS trigger LANGUAGE plpgsql AS $$
                    BEGIN IF NEW.action = 'case.register' THEN
                         RAISE EXCEPTION 'synthetic commit failure' USING ERRCODE = '23514';
                    END IF; RETURN NEW; END $$;
                """)
                connection.exec_driver_sql("REVOKE ALL ON FUNCTION synthetic_reject_commit() FROM PUBLIC")
                connection.exec_driver_sql("""
                    CREATE CONSTRAINT TRIGGER synthetic_reject_case AFTER INSERT ON audit_events
                    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION synthetic_reject_commit()
                """)
            failed = client.post(path + "/cases", json={"date_received": "2025-01-02"})
            self.assertEqual(failed.status_code, 409)
            self.assertNotIn("synthetic commit failure", failed.text)
            with owner() as connection:
                for table in ("cases", "reports", "accession_counters"):
                    self.assertIsNone(connection.scalar(select(Base.metadata.tables[table])))
                connection.exec_driver_sql("DROP TRIGGER synthetic_reject_case ON audit_events")
                connection.exec_driver_sql("DROP FUNCTION synthetic_reject_commit()")
            registered = client.post(path + "/cases", json={"date_received": "2025-01-02"})
            self.assertEqual(registered.status_code, 201, registered.text)
            case = registered.json()
            local_year = datetime.now(timezone.utc).astimezone(ZoneInfo("Europe/Berlin")).year
            self.assertEqual(case["accession_number"], format_accession(local_year, 1))
            second = client.post(path + "/cases", json={"date_received": "2025-01-02", "external_accession": "LAB-000EX"})
            self.assertEqual(second.status_code, 201, second.text)
            self.assertEqual(second.json()["accession_number"], "LAB-000EX")
            correction = client.patch(path, json={"revision": 1, "first_name": "Corrected  Äna"})
            self.assertEqual(correction.status_code, 200, correction.text)
            self.assertEqual(correction.json()["revision"], 2)
            self.assertEqual(client.patch(path, json={"revision": 1, "first_name": "Stale"}).status_code, 409)
            self.assertEqual(len(client.get(path + "/reports").json()), 2)

    def test_persistent_one_edit_duplicate_review_and_confirmation(self):
        with self.persistent_environment(), TestClient(app, client=("127.0.0.1", 50000)) as client:
            def register(first_name, confirmed=()):
                return client.post("/api/persistent/patients", json={
                    "first_name": first_name, "last_name": "A", "birth_date": "2001-01-01",
                    "confirmed_matches": confirmed,
                })

            first = register("Ahmed")
            self.assertEqual(first.status_code, 201)
            identity = first.json()["id"]
            rejected = register("Ahmad")
            self.assertEqual(rejected.status_code, 409)
            self.assertEqual(rejected.json()["detail"]["matches"][0]["match_reason"], "first_name_one_edit")
            distinct = register("Ahmad", [identity])
            self.assertEqual(distinct.status_code, 201)
            refreshed = register("Ahmed", [identity])
            self.assertEqual(refreshed.status_code, 409)
            self.assertEqual({row["id"]: row["match_reason"] for row in refreshed.json()["detail"]["matches"]}, {
                identity: "exact_names", distinct.json()["id"]: "first_name_one_edit",
            })

    def test_laboratory_number_progression_legacy_and_exhaustion(self):
        with self.persistent_environment() as (owner, actor), TestClient(app, client=("127.0.0.1", 50000)) as client:
            path = "/api/persistent/patients"
            legacy_id = uuid4()
            legacy_number = "LAB-000000000105-5"
            with owner() as connection:
                connection.execute(insert(Base.metadata.tables["patients"]).values(
                    id=legacy_id, first_name="Synthetic", last_name="Historical", birth_date=date(1970, 1, 1),
                    created_by=actor, modified_by=actor, revision=1,
                ))
                connection.execute(insert(Base.metadata.tables["patient_identifiers"]).values(
                    patient_id=legacy_id, system=LAB_SYSTEM, value=legacy_number, created_by=actor,
                ))
                connection.exec_driver_sql("SELECT setval('laboratory_patient_sequence', 999998, false)")

            for sequence in (999998, 999999):
                admitted = client.post(path, json={"first_name": "Synthetic", "last_name": str(sequence),
                                                   "birth_date": "1980-01-01"})
                self.assertEqual(admitted.status_code, 201, admitted.text)
                self.assertEqual(admitted.json()["identifiers"][0]["value"], format_lab_identifier(sequence))
            for _ in range(2):
                exhausted = client.post(path, json={"first_name": "Synthetic", "last_name": "Capacity",
                                                    "birth_date": "1981-01-01"})
                self.assertEqual(exhausted.status_code, 409)
                self.assertEqual(exhausted.json()["detail"]["code"], "laboratory_identifier_sequence_exhausted")
            for value in (legacy_number, "lab-000105-5", "105", "000105", "LAB-000105", "LAB-000105-"):
                historical = client.get(path, params={"laboratory_identifier": value})
                self.assertEqual(historical.headers["X-PathoDesk-Laboratory-Search"], "applied")
                self.assertEqual([row["id"] for row in historical.json()], [str(legacy_id)], value)
                self.assertEqual(historical.json()[0]["identifiers"][0]["value"], legacy_number)
            for value in ("10", "105-9", "1059", "LAB-000105-9", "", "bad value"):
                empty = client.get(path, params={"laboratory_identifier": value})
                self.assertEqual(empty.headers["X-PathoDesk-Laboratory-Search"], "applied")
                self.assertEqual(empty.json(), [], value)
            self.assertNotIn("X-PathoDesk-Laboratory-Search", client.get(path).headers)
            self.assertEqual(client.get(path, params={"identifier": "000105"}).json(), [])
            self.assertEqual(client.get(path + f"/{legacy_id}").json()["identifiers"][0]["value"], legacy_number)
            with owner() as connection:
                self.assertEqual(connection.scalar(select(func.count()).select_from(Base.metadata.tables["patients"])), 3)

    def test_persistent_draft_round_trip_lease_and_template_archive(self):
        with self.persistent_environment() as (owner, _):
            template = Template.model_validate({
                "id": "synthetic_clinical", "version": "1", "label": "Synthetic clinical information",
                "section": "clinical_information", "source": "Synthetic tests", "clinical_review_status": "Draft",
                "licensing": "Synthetic",
                "applicability": {"specimen_types": ["biopsy"], "specimen_names": [{"name": "Synthetic biopsy"}]},
                "elements": [{"id": "details", "label": "Details", "kind": "text"}],
                "narrative": [[{"pattern": "{details}"}]],
            })
            with owner() as connection:
                archive_templates(connection, {template.id: template})
                archive_templates(connection, {template.id: template})
            with TestClient(app, client=("127.0.0.1", 50000)) as client:
                patient = client.post("/api/persistent/patients", json={
                    "first_name": "Synthetic", "last_name": "Patient", "birth_date": "1980-01-01",
                }).json()
                response = client.post(f"/api/persistent/patients/{patient['id']}/cases", json={"date_received": "2025-01-02"})
                self.assertEqual(response.status_code, 201, response.text)
                case = response.json()
                report_path = f"/api/persistent/reports/{case['report_id']}"
                specimen_path = f"/api/persistent/cases/{case['id']}/specimens"
                for name in ("Synthetic biopsy", "Synthetic excision"):
                    response = client.post(specimen_path, json={"specimen_name": name})
                    self.assertEqual(response.status_code, 201, response.text)
                self.assertTrue(response.json()["identifier"].endswith("-B"))
                response = client.post(report_path + "/lease")
                self.assertEqual(response.status_code, 201, response.text)
                token = {"lease_id": response.json()["lease_id"]}
                self.assertEqual(client.post(report_path + "/lease").status_code, 409)
                response = client.post(report_path + "/draft", json=token)
                self.assertEqual(response.status_code, 201, response.text)
                draft = response.json()["draft"]
                specimens = draft["case"]["specimens"]
                specimens[0]["sections"]["immunohistochemistry"] = "  Negative finding.\n"
                specimens[0]["expanded_findings"] = ["immunohistochemistry"]
                specimens[0]["findings_review_required"] = True
                draft["sections"]["diagnosis"] = "😀 Diagnosis\n"
                draft["diagnosis_review_required"] = True
                contribution = str(uuid4())
                owner_scope = {"scope": "report"} if template.section in ("diagnosis", "clinical_information", "comments") else {
                    "scope": "specimen", "specimen_id": specimens[0]["id"],
                }
                target = draft["sections"] if owner_scope["scope"] == "report" else specimens[0]["sections"]
                target[template.section] = "😀 Text\n"
                draft["template_contributions"] = [{
                    "id": contribution, "report_id": case["report_id"], "template_id": "missing_exact_template",
                    "template_version": "1", "section": template.section, "owner": owner_scope,
                    "context": {"specimen_id": specimens[0]["id"], "specimen_identifier": specimens[0]["identifier"],
                                "catalog_name": "Synthetic biopsy", "specimen_type": None, "anatomical_source": None},
                    "optional": [], "inputs": {}, "mode": "narrative", "generated_text": "😀",
                    "inserted_text": "😀", "location": {"kind": "intact", "start": 0, "end": 2},
                }]
                save = {**token, "revision": 1, "draft": draft}
                response = client.put(report_path + "/draft", json=save)
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual(response.json()["draft"], draft)
                self.assertEqual(response.json()["templates"][contribution]["state"], "unavailable")
                self.assertEqual(client.put(report_path + "/draft", json=save).json()["detail"]["code"], "stale_draft_revision")
                draft["patient"]["given_names"] = "Overwrite forbidden"
                denial = client.put(report_path + "/draft", json={**save, "revision": 2})
                self.assertEqual(denial.json()["detail"]["code"], "canonical_patient_changed")
                draft["patient"]["given_names"] = "Synthetic"
                wrong = client.put(report_path + "/draft", json={**save, "revision": 2, "lease_id": str(uuid4())})
                self.assertEqual(wrong.json()["detail"]["code"], "invalid_or_expired_lease")
                if owner_scope["scope"] == "report":
                    contribution = str(uuid4())
                    draft["template_contributions"][0].update(id=contribution, template_id=template.id,
                                                               template_version=template.version)
                    response = client.put(report_path + "/draft", json={**save, "revision": 2})
                    self.assertEqual(response.status_code, 200, response.text)
                    self.assertEqual(client.get(report_path + f"/draft/contributions/{contribution}/template").json()["version"],
                                     template.version)
                self.assertEqual(client.get(report_path + "/versions").json(), [])
                draft_revision = response.json()["revision"]
                provisional_id = uuid4()
                provisional = DraftSpecimen(id=provisional_id, specimen_name="Synthetic biopsy")
                draft["case"]["specimens"].append(provisional.model_dump(mode="json"))
                response = client.put(report_path + "/draft", json={**token, "revision": draft_revision, "draft": draft})
                self.assertEqual(response.status_code, 200, response.text)
                with owner() as connection:
                    self.assertEqual(connection.scalar(select(Base.metadata.tables["cases"].c.last_specimen_sequence)), 2)
                response = client.post(report_path + "/draft/specimens", json={
                    **token, "revision": response.json()["revision"], "provisional_id": str(provisional_id),
                    "specimen_name": "Synthetic biopsy",
                })
                self.assertEqual(response.status_code, 200, response.text)
                promoted = response.json()["draft"]["case"]["specimens"][-1]
                self.assertEqual(promoted["id"], str(provisional_id))
                self.assertTrue(promoted["identifier"].endswith("-C"))
                order = [specimens[1]["id"], specimens[0]["id"], str(provisional_id)]
                ordered = client.put(f"/api/persistent/cases/{case['id']}/specimen-order", json={
                    **token, "revision": response.json()["revision"], "specimen_ids": order,
                })
                self.assertEqual(ordered.status_code, 200, ordered.text)
                draft = ordered.json()["draft"]
                self.assertEqual([item["id"] for item in draft["case"]["specimens"]], order)
                self.assertEqual(client.put(report_path + "/lease", json=token).status_code, 200)
            with TestClient(app, client=("127.0.0.1", 50000)) as restarted:
                reopened = restarted.get(report_path + "/draft").json()
                self.assertEqual(reopened["draft"], draft)
                self.assertEqual(restarted.request("DELETE", report_path + "/draft", json={
                    **token, "revision": reopened["revision"],
                }).status_code, 204)
                self.assertEqual(restarted.get(report_path + "/draft").status_code, 404)
                self.assertEqual(restarted.get(specimen_path).json()[0]["identifier"], specimens[1]["identifier"])

    def test_persistent_concurrency_and_historical_snapshots(self):
        timezone_id = ZoneInfo("Europe/Berlin")
        with self.persistent_environment() as (owner, actor), TestClient(app, client=("127.0.0.1", 50000)) as client:
            runtime = app.state.database

            def race(operation):
                barrier = Barrier(2, timeout=15)

                def worker(slot):
                    with runtime.engine.connect() as connection:
                        pid = connection.scalar(text("SELECT pg_backend_pid()"))
                        connection.rollback()
                        with Session(connection) as session:
                            barrier.wait()
                            try:
                                return pid, operation(session, slot), None
                            except ClinicalError as error:
                                return pid, None, error.detail["code"]

                with ThreadPoolExecutor(max_workers=2) as pool:
                    results = list(pool.map(worker, range(2)))
                self.assertEqual(len({item[0] for item in results}), 2)
                return [item for _, item, code in results if code is None], [code for _, _, code in results if code]

            registrations, conflicts = race(lambda session, slot: clinical_patients.register_patient(
                session, RegisterPersistentPatient.model_validate({
                    "first_name": f"Synthetic{slot}", "last_name": "Concurrent", "birth_date": "1980-01-01",
                    "external_identifiers": [{"system": "urn:race", "value": "00001"}],
                }), actor, date(2026, 12, 6),
            ))
            self.assertEqual(conflicts, ["identifier_already_registered"])
            patient = registrations[0]
            others, conflicts = race(lambda session, slot: clinical_patients.register_patient(
                session, RegisterPersistentPatient.model_validate({
                    "first_name": "Synthetic", "last_name": "Parallel", "birth_date": f"1982-01-0{slot + 1}",
                }), actor, date(2026, 12, 6),
            ))
            self.assertEqual(conflicts, [])
            laboratory_numbers = {row["identifiers"][0]["value"] for row in [patient, *others]}
            self.assertEqual(len(laboratory_numbers), 3)
            self.assertTrue(all(valid_lab_identifier(value) for value in laboratory_numbers))
            cases, conflicts = race(lambda session, _: clinical_cases.register_case(
                session, patient["id"], RegisterCase(date_received=date(2025, 1, 2)), actor, timezone_id,
            ))
            self.assertEqual(conflicts, [])
            year = datetime.now(timezone.utc).astimezone(timezone_id).year
            self.assertEqual({row["accession_number"] for row in cases}, {format_accession(year, 1), format_accession(year, 2)})
            case = cases[0]
            report_id = case["report_id"]
            report_path = f"/api/persistent/reports/{report_id}"
            leases, conflicts = race(lambda session, _: clinical_drafts.acquire_lease(session, report_id, actor))
            self.assertEqual(conflicts, ["editing_lease_held"])
            lease = leases[0]["lease_id"]
            specimen_response = client.post(f"/api/persistent/cases/{case['id']}/specimens", json={
                "specimen_name": "Synthetic", "lease_id": str(lease),
            })
            self.assertEqual(specimen_response.status_code, 201, specimen_response.text)
            specimen = specimen_response.json()
            opened = client.post(report_path + "/draft", json={"lease_id": str(lease)}).json()
            draft = ReportDraft.model_validate(opened["draft"])
            saved, conflicts = race(lambda session, slot: clinical_drafts.save_draft(
                session, report_id, SavePersistentDraft(
                    lease_id=lease, revision=opened["revision"],
                    draft=draft.model_copy(update={"sections": draft.sections.model_copy(update={"comments": f"  Text {slot}\n"})}),
                ), actor,
            ))
            self.assertEqual(conflicts, ["stale_draft_revision"])
            self.assertEqual(client.get(report_path + "/draft").json()["draft"]["sections"]["comments"],
                             saved[0]["draft"].sections.comments)
            tables = Base.metadata.tables
            version1, version2 = uuid4(), uuid4()
            now = datetime.now(timezone.utc)
            with owner() as connection:
                # Set server timestamps into the past without violating the lease time constraint.
                connection.execute(update(tables["editing_locks"]).values(
                    acquired_at=now - timedelta(minutes=10), renewed_at=now - timedelta(minutes=8),
                    expires_at=now - timedelta(minutes=3),
                ))
                for number, version in ((1, version1), (2, version2)):
                    connection.execute(insert(tables["report_versions"]).values(
                        id=version, report_id=report_id, case_id=case["id"], version_number=number,
                        previous_version_id=None if number == 1 else version1,
                        completed_by=actor, completed_at=now, reporting_pathologist_name="Synthetic Pathologist",
                        patient_snapshot={"name": "Historical identity"}, case_snapshot={"accession": case["accession_number"]},
                        letterhead_snapshot={}, review_state_snapshot={}, template_contributions_snapshot=[],
                    ))
                    connection.execute(insert(tables["specimen_findings"]).values(
                        report_version_id=version, case_id=case["id"], specimen_id=specimen["id"],
                        specimen_identifier=specimen["identifier"], specimen_name="Historical specimen", position=0,
                    ))
                    connection.execute(update(tables["report_versions"]).where(
                        tables["report_versions"].c.id == version,
                    ).values(sealed_at=now))
                connection.execute(insert(tables["report_version_authorizations"]).values(
                    report_version_id=version1, authorized_at=now, authorized_by=actor,
                    issued_at=now, issued_by=actor,
                ))
            new_lease = client.post(report_path + "/lease")
            self.assertEqual(new_lease.status_code, 201, new_lease.text)
            self.assertNotEqual(new_lease.json()["lease_id"], str(lease))
            self.assertEqual(client.put(report_path + "/lease", json={"lease_id": str(lease)}).status_code, 409)
            corrected = client.patch(f"/api/persistent/patients/{patient['id']}", json={"revision": 1, "first_name": "Corrected"})
            self.assertEqual(corrected.status_code, 200, corrected.text)
            metadata = client.get(report_path).json()
            self.assertEqual(metadata["latest_completed_version_id"], str(version2))
            self.assertEqual(metadata["current_issued_version_id"], str(version1))
            history = client.get(report_path + f"/versions/{version1}").json()
            self.assertEqual(history["version"]["patient_snapshot"], {"name": "Historical identity"})
            self.assertEqual(history["specimen_findings"][0]["specimen_name"], "Historical specimen")
            self.assertEqual(history["authorization"]["issued_by"], str(actor))

    def test_persistent_case_token_and_specimen_registration_coordinate_with_editor(self):
        with self.persistent_environment() as (owner, _), TestClient(app, client=("127.0.0.1", 50000)) as client:
            patient = client.post("/api/persistent/patients", json={
                "first_name": "Synthetic", "last_name": "Coordination", "birth_date": "1980-01-01",
            }).json()
            case = client.post(f"/api/persistent/patients/{patient['id']}/cases", json={
                "date_received": "2025-01-02", "requesting_service": "Original service",
            }).json()
            case_path = f"/api/persistent/cases/{case['id']}"
            report_path = f"/api/persistent/reports/{case['report_id']}"
            specimens_path = case_path + "/specimens"
            original = {"date_received": "2025-01-02", "expected_modified_at": case["modified_at"]}
            barrier = Barrier(2, timeout=15)

            def correct(value):
                barrier.wait()
                return client.put(case_path, json={**original, "requesting_service": value})

            with ThreadPoolExecutor(max_workers=2) as pool:
                responses = list(pool.map(correct, ("First correction", "Second correction")))
            self.assertCountEqual([response.status_code for response in responses], [200, 409])
            accepted = next(response for response in responses if response.status_code == 200).json()
            denied = next(response for response in responses if response.status_code == 409).json()
            self.assertEqual(denied["detail"], {
                "code": "stale_case_metadata", "modified_at": accepted["modified_at"],
            })
            self.assertEqual(client.get(case_path).json()["requesting_service"], accepted["requesting_service"])

            outside = client.post(specimens_path, json={"specimen_name": "First specimen"})
            self.assertEqual(outside.status_code, 201, outside.text)
            self.assertTrue(outside.json()["identifier"].endswith("-A"))
            self.assertIsNone(outside.json()["draft_revision"])
            token = {"lease_id": client.post(report_path + "/lease").json()["lease_id"]}
            bypass = client.post(specimens_path, json={"specimen_name": "Denied specimen"})
            self.assertEqual(bypass.json()["detail"]["code"], "invalid_or_expired_lease")
            corrected_metadata = {**original, "expected_modified_at": accepted["modified_at"], "requesting_service": "Retained service"}
            self.assertEqual(client.put(case_path, json=corrected_metadata).json()["detail"]["code"], "invalid_or_expired_lease")
            before_draft = client.post(specimens_path, json={"specimen_name": "Second specimen", **token})
            self.assertEqual(before_draft.status_code, 201, before_draft.text)
            self.assertTrue(before_draft.json()["identifier"].endswith("-B"))
            working = client.post(report_path + "/draft", json=token).json()
            working["draft"]["sections"]["clinical_information"] = "  Saved clinical text\n"
            saved = client.put(report_path + "/draft", json={
                **token, "revision": working["revision"], "draft": working["draft"],
            }).json()
            for context in ({}, {"lease_id": str(uuid4()), "draft_revision": saved["revision"]},
                            {**token, "draft_revision": working["revision"]}):
                with self.subTest(context=context):
                    self.assertEqual(client.post(specimens_path, json={"specimen_name": "Denied", **context}).status_code, 409)
                    self.assertEqual(client.put(case_path, json={**corrected_metadata, **context}).status_code, 409)
            with owner() as connection:
                self.assertEqual(connection.scalar(select(Base.metadata.tables["cases"].c.last_specimen_sequence)), 2)

            case_response = client.put(case_path, json={
                **corrected_metadata, **token, "draft_revision": saved["revision"],
            })
            self.assertEqual(case_response.status_code, 200, case_response.text)
            self.assertEqual(case_response.json()["draft_revision"], saved["revision"] + 1)
            self.assertEqual(client.put(report_path + "/draft", json={
                **token, "revision": saved["revision"], "draft": saved["draft"],
            }).json()["detail"]["code"], "stale_draft_revision")
            added = client.post(specimens_path, json={
                "specimen_name": "Third specimen", **token, "draft_revision": case_response.json()["draft_revision"],
            })
            self.assertEqual(added.status_code, 201, added.text)
            self.assertTrue(added.json()["identifier"].endswith("-C"))
            opened = client.get(report_path + "/draft").json()
            self.assertEqual(opened["revision"], added.json()["draft_revision"])
            self.assertEqual(opened["draft"]["sections"]["clinical_information"], "  Saved clinical text\n")
            self.assertEqual(opened["draft"]["case"]["requesting_service"], "Retained service")
            self.assertEqual(len(opened["draft"]["case"]["specimens"]), 3)
            self.assertEqual(opened["draft"]["case"]["accession_number"], case["accession_number"])
            self.assertEqual(opened["draft"]["patient"]["id"], patient["id"])

    def test_persistent_reset_requires_explicit_diagnosis_review_acknowledgment(self):
        with self.persistent_environment(), TestClient(app, client=("127.0.0.1", 50000)) as client:
            patient = client.post("/api/persistent/patients", json={
                "first_name": "Synthetic", "last_name": "Reset", "birth_date": "1980-01-01",
            }).json()
            case = client.post(f"/api/persistent/patients/{patient['id']}/cases", json={"date_received": "2025-01-02"}).json()
            specimen_path = f"/api/persistent/cases/{case['id']}/specimens"
            first = client.post(specimen_path, json={"specimen_name": "Reset specimen"}).json()
            client.post(specimen_path, json={"specimen_name": "Unrelated specimen"}).raise_for_status()
            report = f"/api/persistent/reports/{case['report_id']}"
            token = {"lease_id": client.post(report + "/lease").json()["lease_id"]}
            working = client.post(report + "/draft", json=token).json()
            payload = working["draft"]
            first_draft, second_draft = payload["case"]["specimens"]
            first_draft["sections"]["microscopic_description"] = "Supporting synthetic finding"
            first_draft["expanded_findings"] = ["immunohistochemistry"]
            second_draft["sections"]["gross_description"] = "Unrelated finding"
            payload["sections"]["diagnosis"] = "😀 Diagnosis\n"
            contribution = {
                "id": str(uuid4()), "report_id": case["report_id"], "template_id": "unavailable_synthetic",
                "template_version": "1", "section": "diagnosis", "owner": {"scope": "report"},
                "context": {"specimen_id": first["id"], "specimen_identifier": first["identifier"],
                            "catalog_name": "Reset specimen", "specimen_type": None, "anatomical_source": None},
                "optional": [], "inputs": {}, "mode": "narrative", "generated_text": "😀",
                "inserted_text": "😀", "location": {"kind": "intact", "start": 0, "end": 2},
            }
            payload["template_contributions"] = [contribution]

            def save(revision, draft):
                response = client.put(report + "/draft", json={**token, "revision": revision, "draft": draft})
                self.assertEqual(response.status_code, 200, response.text)
                return response.json()

            saved = save(working["revision"], payload)
            first_draft["sections"]["microscopic_description"] = ""
            self.assertFalse(payload["diagnosis_review_required"])
            ordinary_save = save(saved["revision"], payload)
            self.assertTrue(ordinary_save["draft"]["diagnosis_review_required"])
            still_required = save(ordinary_save["revision"], payload)
            self.assertTrue(still_required["draft"]["diagnosis_review_required"])
            acknowledged = client.post(report + "/draft/diagnosis-review/acknowledge", json={
                **token, "revision": still_required["revision"],
            })
            self.assertEqual(acknowledged.status_code, 200, acknowledged.text)
            self.assertFalse(acknowledged.json()["draft"]["diagnosis_review_required"])
            first_draft["sections"]["microscopic_description"] = "Restored finding"
            restored = save(acknowledged.json()["revision"], payload)
            reset = client.post(report + f"/draft/specimens/{first['id']}/reset", json={
                **token, "revision": restored["revision"],
            })
            self.assertEqual(reset.status_code, 200, reset.text)
            result = reset.json()
            draft = result["draft"]
            self.assertTrue(draft["diagnosis_review_required"])
            self.assertEqual(draft["sections"]["diagnosis"], "😀 Diagnosis\n")
            self.assertEqual(draft["template_contributions"], [contribution])
            self.assertEqual(draft["case"]["specimens"][0]["id"], first["id"])
            self.assertEqual(draft["case"]["specimens"][0]["identifier"], first["identifier"])
            self.assertEqual(draft["case"]["specimens"][0]["specimen_name"], first["specimen_name"])
            self.assertEqual(draft["case"]["specimens"][0]["expanded_findings"], [])
            self.assertEqual(draft["case"]["specimens"][1], second_draft)
            self.assertEqual(client.get(report + "/versions").json(), [])
            draft["sections"]["diagnosis"] = ""
            draft["template_contributions"][0]["location"] = {"kind": "deleted"}
            self.assertFalse(save(result["revision"], draft)["draft"]["diagnosis_review_required"])

    def test_persistent_chronology_reason_and_historical_case_snapshot_are_preserved(self):
        with self.persistent_environment() as (owner, actor), TestClient(app, client=("127.0.0.1", 50000)) as client:
            demographic_reason = "Synthetic identity incomplete"
            patient = client.post("/api/persistent/patients", json={
                "last_name": "Synthetic", "birth_date": "2000-01-01",
                "demographic_exceptions": {"first_name": demographic_reason},
            }).json()
            physician, organization = str(uuid4()), str(uuid4())
            case = client.post(f"/api/persistent/patients/{patient['id']}/cases", json={
                "date_received": "2000-01-02", "requesting_service": "Historical service",
                "new_requesting_physician": {"id": physician, "name": "Br. Synthetic"},
                "new_referring_organization": {"id": organization, "name": "Old case institution"},
            }).json()
            case_path = f"/api/persistent/cases/{case['id']}"
            report = f"/api/persistent/reports/{case['report_id']}"
            specimen = {"specimen_name": "Synthetic prenatal specimen", "collection_date": "1999-12-29"}
            self.assertEqual(client.post(case_path + "/specimens", json=specimen).status_code, 422)
            response = client.post(case_path + "/specimens", json={**specimen, "prenatal_reason": "  Documented exception A  "})
            self.assertEqual(response.status_code, 201, response.text)
            first = response.json()
            self.assertTrue(first["identifier"].endswith("-A"))
            token = {"lease_id": client.post(report + "/lease").json()["lease_id"]}
            draft = client.post(report + "/draft", json=token).json()
            changed = client.put(case_path + f"/specimens/{first['id']}", json={
                **specimen, **token, "revision": draft["revision"], "collection_date": "1999-12-30",
                "prenatal_reason": "Documented exception B",
            })
            self.assertEqual(changed.status_code, 200, changed.text)
            exceptions = client.get(f"/api/persistent/specimens/{first['id']}/chronology-exceptions").json()
            self.assertEqual([(item["operation"], item["reason"], item["actor_id"]) for item in exceptions], [
                ("specimen.correct", "Documented exception B", str(actor)),
                ("specimen.register", "  Documented exception A  ", str(actor)),
            ])
            self.assertTrue(all(item["occurred_at"] and item["kind"] == "prenatal_collection" for item in exceptions))
            version = uuid4()
            now = datetime.now(timezone.utc)
            tables = Base.metadata.tables
            with owner() as connection:
                event = tables["audit_events"]
                self.assertEqual(connection.scalar(select(event.c.details).where(event.c.action == "patient.register"))["demographic_exceptions"],
                                 {"first_name": demographic_reason})
                connection.execute(insert(tables["report_versions"]).values(
                    id=version, report_id=case["report_id"], case_id=case["id"], version_number=1,
                    completed_by=actor, completed_at=now, reporting_pathologist_name="Synthetic Pathologist",
                    patient_snapshot={}, case_snapshot={
                        "requesting_service": "Historical service", "requesting_physician": "Br. Synthetic",
                        "referring_organization_name": "Old case institution",
                    },
                    letterhead_snapshot={}, review_state_snapshot={}, template_contributions_snapshot=[],
                ))
                connection.execute(insert(tables["specimen_findings"]).values(
                    report_version_id=version, case_id=case["id"], specimen_id=first["id"],
                    specimen_identifier=first["identifier"], specimen_name=first["specimen_name"], position=0,
                ))
                connection.execute(update(tables["report_versions"]).where(
                    tables["report_versions"].c.id == version,
                ).values(sealed_at=now))
            correction = {
                **token, "draft_revision": changed.json()["revision"], "expected_modified_at": case["modified_at"],
                "date_received": "2000-01-02", "requesting_service": "Current service",
                "requesting_physician_id": physician, "requesting_physician": "Dr. Synthetic",
                "referring_organization_name": "Corrected case institution",
            }
            from pathodesk.authentication import Principal, authenticated

            with patch.dict(app.dependency_overrides, {authenticated: lambda: Principal(actor, "Synthetic reader", (), frozenset())}):
                self.assertEqual(client.put(case_path, json=correction).status_code, 403)
            updated_case = client.put(case_path, json=correction)
            self.assertEqual(updated_case.status_code, 200, updated_case.text)
            corrected = updated_case.json()
            self.assertEqual(corrected["requesting_physician"], "Dr. Synthetic")
            self.assertEqual(corrected["requesting_physician_id"], physician)
            self.assertEqual(corrected["organization_id"], organization)
            self.assertEqual(corrected["referring_organization_name"], "Corrected case institution")
            self.assertEqual(client.get(case_path).json()["requesting_physician"], "Dr. Synthetic")
            self.assertEqual(client.get(report + "/draft").json()["draft"]["case"]["requesting_physician"], "Dr. Synthetic")
            with owner() as connection:
                self.assertEqual(connection.scalar(select(tables["report_drafts"].c.payload))["draft"]["case"]["requesting_physician"],
                                 "Dr. Synthetic")
                self.assertEqual(connection.scalars(select(tables["referring_physicians"].c.name)).all(), ["Br. Synthetic"])
                self.assertEqual(connection.scalars(select(tables["organizations"].c.name)).all(), ["Old case institution"])
                event = tables["audit_events"]
                event_actor, details = connection.execute(
                    select(event.c.actor_id, event.c.details).where(event.c.action == "case.correct")).one()
                self.assertEqual(event_actor, actor)
                self.assertEqual(details["fields"], ["referring_organization_name", "requesting_physician", "requesting_service"])
                self.assertIn({"field": "requesting_physician", "previous": "Br. Synthetic", "new": "Dr. Synthetic"}, details["changes"])
            stale = client.put(case_path, json={**correction, "draft_revision": corrected["draft_revision"]})
            self.assertEqual(stale.json()["detail"]["code"], "stale_case_metadata")
            with owner() as connection:
                connection.execute(update(tables["referring_physicians"]).values(name="Directory physician"))
                connection.execute(update(tables["organizations"]).values(name="Directory institution"))
                other = uuid4()
                connection.execute(insert(tables["referring_physicians"]).values(
                    id=other, name="Another synthetic physician", created_by=actor, modified_by=actor,
                ))
            unrelated = client.put(case_path, json={**token, "draft_revision": corrected["draft_revision"],
                "expected_modified_at": corrected["modified_at"], "date_received": "2000-01-02",
                "requesting_service": "Another service", "organization_id": organization, "requesting_physician_id": physician})
            self.assertEqual(unrelated.status_code, 200, unrelated.text)
            self.assertEqual(unrelated.json()["requesting_physician"], "Dr. Synthetic")
            self.assertEqual(unrelated.json()["referring_organization_name"], "Corrected case institution")
            reassigned = client.put(case_path, json={**token, "draft_revision": unrelated.json()["draft_revision"],
                "expected_modified_at": unrelated.json()["modified_at"], "date_received": "2000-01-02",
                "requesting_physician_id": str(other)})
            self.assertEqual(reassigned.status_code, 200, reassigned.text)
            self.assertEqual(reassigned.json()["requesting_physician_id"], str(other))
            self.assertEqual(reassigned.json()["requesting_physician"], "Another synthetic physician")
            history = client.get(report + f"/versions/{version}").json()
            self.assertEqual(history["version"]["case_snapshot"], {
                "requesting_service": "Historical service", "requesting_physician": "Br. Synthetic",
                "referring_organization_name": "Old case institution",
            })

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
                connection.execute(DropSchema(schema, cascade=True, if_exists=True))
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
                for status in ("draft", "in_progress", "ready_for_review", "completed", "finalized", "amendment_in_progress", "amended", "cancelled"):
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
