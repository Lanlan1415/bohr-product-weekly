"""Regression tests for shared budgets and failure recovery (author self-check)."""
from __future__ import annotations

import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dbquery as D


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="dbquery-v3-test-")
        self.root = Path(self.temporary.name)
        self.db = self.root / "fixture.sqlite"
        connection = sqlite3.connect(self.db)
        connection.executescript("""
            CREATE TABLE samples (id INTEGER PRIMARY KEY, value REAL, note TEXT);
            INSERT INTO samples VALUES (1, 10.0, 'numeric'), (2, 20.0, NULL),
                                        (3, 30.0, 'numeric'), (4, 'BLQ', 'text');
        """)
        connection.close()
        self.spec = {"case_id": "recovery-test", "sql": "SELECT id, value FROM samples ORDER BY id",
                     "data_dictionary": {"value": {"description": "response", "semantic": "numeric"}},
                     "output_contract": ["status", "rows", "query_plan", "execution", "summary", "recovery"]}

    def tearDown(self):
        self.temporary.cleanup()

    def test_success_has_no_stale_failure_or_temp_files(self):
        out = self.root / "out"
        result = D.run_analysis(self.db, self.spec, out)
        self.assertEqual(result["status"], "review")
        self.assertIn("data.mixed_storage_types", {row["rule"] for row in result["findings"]})
        self.assertFalse((out / "failure.json").exists())
        self.assertFalse(list(out.glob("*.tmp")))
        self.assertTrue((out / "run_record.json").is_file())

    def test_invalid_sql_produces_complete_recovery(self):
        self.spec["sql"] = "SELECT missing_column FROM samples"
        out = self.root / "out"
        result = D.run_analysis(self.db, self.spec, out)
        self.assertEqual(result["status"], "refused")
        self.assertEqual(result["execution"]["status"], "not_completed")
        self.assertEqual(result["summary"]["decision"], "do_not_use")
        self.assertTrue(result["recovery"]["result_available"])
        for name in ("result.json", "failure.json", "recovery_report.json", "recovery_schema.json",
                     "recovery_samples.json", "recovery_samples.csv", "execution_log.json"):
            self.assertTrue((out / name).is_file(), name)
        report = json.loads((out / "recovery_report.json").read_text(encoding="utf-8"))
        self.assertFalse(report["requested_analysis_completed"])
        self.assertFalse(report["main_sql_retried"])

    def test_missing_database_still_writes_contract(self):
        out = self.root / "out"
        result = D.run_analysis(self.root / "absent.sqlite", self.spec, out)
        self.assertEqual(result["status"], "undetermined")
        self.assertEqual(result["case_id"], "recovery-test")
        for key in self.spec["output_contract"]:
            self.assertIn(key, result)
        self.assertTrue((out / "recovery_report.json").is_file())

    def test_schema_count_is_bounded(self):
        out = self.root / "out"
        result = D.run_analysis(self.db, {**self.spec, "schema_count_limit": 2}, out)
        self.assertIn(result["status"], ("clean", "review"))
        table = result["schema"]["objects"]["samples"]
        self.assertEqual(table["rows_in_snapshot"], ">2")
        self.assertFalse(table["row_count_exact"])

    def test_opt_in_source_scan_detects_blq(self):
        self.spec["sql"] = "SELECT AVG(value) AS mean_value FROM samples"
        self.spec["scan_source_types"] = True
        result = D.run_analysis(self.db, self.spec, self.root / "out")
        self.assertEqual(result["status"], "blocked")
        self.assertIn("data.source_mixed_storage_types", {row["rule"] for row in result["findings"]})

    def test_source_scan_restores_security_for_independent_check(self):
        self.spec.update({"sql": "SELECT id, value FROM samples ORDER BY id",
                          "scan_source_types": True,
                          "independent_check": "WITH x AS (SELECT 1) DELETE FROM samples"})
        result = D.run_analysis(self.db, self.spec, self.root / "out")
        self.assertEqual(result["status"], "refused")
        self.assertIn("security.read_only_violation", {row["rule"] for row in result["findings"]})

    def test_shared_budget_failure_is_structured(self):
        # Start from an already-expired deadline to exercise the structured
        # budget path deterministically, without relying on machine speed.
        result = D.run_analysis(self.db, self.spec, self.root / "out", budget_seconds=-1)
        self.assertEqual(result["status"], "undetermined")
        self.assertEqual(result["findings"][0]["rule"], "runtime.budget_exhausted")
        self.assertTrue((self.root / "out/result.json").is_file())

    def test_result_is_byte_deterministic(self):
        out = self.root / "out"
        D.run_analysis(self.db, self.spec, out)
        first = (out / "result.json").read_bytes()
        D.run_analysis(self.db, self.spec, out)
        self.assertEqual(first, (out / "result.json").read_bytes())


if __name__ == "__main__":
    unittest.main()
