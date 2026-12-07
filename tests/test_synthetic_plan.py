from collections import Counter
from contextlib import redirect_stdout
from io import StringIO
import json
from unittest import TestCase
from unittest.mock import patch
from zoneinfo import ZoneInfo

from sqlalchemy.engine import make_url

from pathodesk.db_config import RuntimeDatabaseSettings
from pathodesk.synthetic_dataset import check_target, main, summary
from pathodesk.synthetic_plan import COMPLETENESS, COMPLEXITY, DOMAINS, PATIENT_CASES, SPECIMEN_COUNTS, build_plan


class SyntheticPlanTests(TestCase):
    def test_exact_default_quotas_and_reproducibility(self):
        plan = build_plan(13)
        self.assertEqual(plan, build_plan(13))
        self.assertNotEqual(plan, build_plan(14))
        self.assertEqual(tuple(len(patient.cases) for patient in plan), PATIENT_CASES)
        result = summary(plan)
        self.assertEqual((result["patients"], result["cases"], result["specimens"]), (100, 250, 600))
        self.assertEqual(result["domains"], DOMAINS)
        self.assertEqual(result["complexity"], COMPLEXITY)
        self.assertEqual(result["completeness"], COMPLETENESS)
        self.assertEqual(result["specimens_per_case"], Counter(SPECIMEN_COUNTS))
        for patient in plan:
            dates = [case.received for case in patient.cases]
            self.assertEqual(dates, sorted(set(dates)))
            self.assertTrue(all(case.received > patient.registration.birth_date or case.prenatal for case in patient.cases))

    def test_dry_run_never_constructs_engine(self):
        out = StringIO()
        with patch("pathodesk.synthetic_dataset.DatabaseRuntime") as runtime, redirect_stdout(out):
            main(["--dry-run", "--profile", "small"])
        runtime.assert_not_called()
        self.assertEqual(json.loads(out.getvalue())["cases"], 12)

    def test_unknown_database_and_schema_are_rejected(self):
        url = make_url("postgresql+psycopg://pathodesk_app@127.0.0.1:5432/pathodesk")
        for schema, database in [("pathodesk_wrong", "pathodesk"), ("pathodesk", "unrelated")]:
            settings = RuntimeDatabaseSettings(url.set(database=database), schema, ZoneInfo("Europe/Berlin"))
            with self.assertRaisesRegex(ValueError, "approved development database"):
                check_target(settings, "development")
