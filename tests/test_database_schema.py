import json
import os
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest import TestCase, skipUnless
from unittest.mock import patch
from uuid import uuid4

from sqlalchemy import create_engine, delete, insert, select, text
from sqlalchemy.dialects import postgresql
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import configure_mappers
from sqlalchemy.schema import CreateIndex, CreateTable

from pathodesk.db_config import create_database_engine, laboratory_timezone
from pathodesk.db_models import Base
from pathodesk.drafts import ReportDraft
from pathodesk.numbering import format_accession


class SchemaMetadataTests(TestCase):
    def test_mappers_and_postgresql_ddl_compile(self):
        configure_mappers()
        self.assertEqual(len(Base.registry.mappers), 20)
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
