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

from sqlalchemy import create_engine, delete, insert, select, text, update
from sqlalchemy.dialects import postgresql
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import configure_mappers
from sqlalchemy.schema import CreateIndex, CreateSchema, CreateTable, DropSchema

from pathodesk.db_config import create_database_engine, laboratory_timezone
from pathodesk.db_models import Base
from pathodesk.db_numbering import insert_numbered_case, insert_numbered_specimen
from pathodesk.drafts import ReportDraft
from pathodesk.numbering import format_accession


class SchemaMetadataTests(TestCase):
    def test_mappers_and_postgresql_ddl_compile(self):
        configure_mappers()
        self.assertEqual(len(Base.registry.mappers), 21)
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
        schema = "pathodesk_test_" + uuid4().hex
        # Only a locally generated ASCII identifier is interpolated.
        self.connection.execute(text(f'CREATE SCHEMA "{schema}"'))
        self.connection.execute(text(f'SET LOCAL search_path TO "{schema}"'))
        Base.metadata.create_all(self.connection, checkfirst=False)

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
            connection.execute(CreateSchema(schema))
            connection.execute(text(f'SET LOCAL search_path TO "{schema}"'))
            Base.metadata.create_all(connection, checkfirst=False)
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
