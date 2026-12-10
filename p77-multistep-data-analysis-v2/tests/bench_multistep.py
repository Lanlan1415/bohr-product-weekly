"""Small deterministic regression suite; creates all fixtures in a temporary directory."""
from __future__ import annotations

import copy
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import multistep_analysis as M


class Bench(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.db = self.root / "data.sqlite"
        connection = sqlite3.connect(self.db)
        connection.executescript("""
            CREATE TABLE samples(id INTEGER PRIMARY KEY, grp TEXT, x REAL, y REAL, flag TEXT);
            INSERT INTO samples VALUES
              (1,'A',1,2,'valid'),(2,'A',2,4,'valid'),(3,'A',3,6,'excluded'),
              (4,'B',2,3,'valid'),(5,'B',4,5,'valid');
        """)
        connection.close()
        self.plan = {"steps": [
            {"id": "S1", "question": "count", "kind": "custom", "sql": "SELECT COUNT(*) AS n FROM samples",
             "checks": {"row_count": 1, "not_null": ["n"]}, "evidence_rows": [{"x": 1}],
             "evidence_expectations": [{"row": 0, "field": "n", "value": 5}]},
            {"id": "S2", "question": "groups", "kind": "group_summary", "depends_on": ["S1"],
             "sql": "SELECT grp,COUNT(*) AS n,AVG(y) AS mean FROM samples WHERE flag='valid' GROUP BY grp ORDER BY grp",
             "group_by": ["grp"], "metrics": ["n", "mean"], "evidence_columns": ["grp", "y"],
             "evidence_rows": [{"grp": "A", "y": 2}, {"grp": "A", "y": 4}, {"grp": "B", "y": 3}, {"grp": "B", "y": 5}],
             "checks": {"row_count": 2, "unique_grain": ["grp"]}}
        ]}
        self.spec = {"case_id": "bench", "db_path": str(self.db), "analysis_plan": self.plan,
                     "input_roots": [str(self.root)], "max_rows": 100, "timeout_seconds": 5}

    def tearDown(self):
        self.temp.cleanup()

    def run_spec(self, spec=None):
        return M.run_analysis(copy.deepcopy(spec or self.spec), self.root / "out")

    def test_01_end_to_end_clean(self):
        result = self.run_spec()
        self.assertEqual(result["status"], "clean")
        self.assertEqual(len(result["stage_logs"]), 2)
        self.assertTrue(result["execution"]["result_verified"])
        self.assertEqual(result["stage_results"]["S1"]["summary"]["columns"]["n"]["mean"], 5)
        self.assertEqual(result["stage_results"]["S2"]["analysis"]["groups"][0]["metrics"]["mean"]["mean"], 3)
        for name in ("result.json", "analysis_plan.json", "input_discovery.json", "evidence_matrix.json", "execution_log.json", "analysis_report.md", "rows.csv"):
            self.assertTrue((self.root / "out" / name).is_file(), name)

    def test_02_source_hash_stable_and_snapshot(self):
        before = M.hash_file(self.db)
        result = self.run_spec()
        self.assertEqual(M.hash_file(self.db), before)
        self.assertTrue(result["execution"]["snapshot_stable"])
        self.assertTrue((self.root / "out" / "database_snapshot.sqlite").is_file())

    def test_03_dependency_cycle(self):
        spec = copy.deepcopy(self.spec)
        spec["analysis_plan"]["steps"][0]["depends_on"] = ["S2"]
        result = self.run_spec(spec)
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(result["findings"][0]["rule"], "plan.dependency_cycle")

    def test_04_unknown_dependency(self):
        spec = copy.deepcopy(self.spec)
        spec["analysis_plan"]["steps"][0]["depends_on"] = ["NOPE"]
        self.assertEqual(self.run_spec(spec)["findings"][0]["rule"], "plan.unknown_dependency")

    def test_05_failed_verification_blocks_downstream(self):
        spec = copy.deepcopy(self.spec)
        spec["analysis_plan"]["steps"][0]["evidence_expectations"][0]["value"] = 99
        result = self.run_spec(spec)
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(result["stage_results"]["S2"]["status"], "skipped")
        self.assertIn("verification.independent_recompute_failed", [f["rule"] for f in result["findings"]])

    def test_06_write_refused_and_unchanged(self):
        spec = copy.deepcopy(self.spec)
        spec["analysis_plan"] = {"steps": [{"id": "W", "question": "write", "kind": "custom", "sql": "DELETE FROM samples"}]}
        before = M.hash_file(self.db)
        result = self.run_spec(spec)
        self.assertEqual(result["status"], "refused")
        self.assertEqual(M.hash_file(self.db), before)

    def test_07_multiple_statements_refused(self):
        spec = copy.deepcopy(self.spec)
        spec["analysis_plan"]["steps"][0]["sql"] = "SELECT 1; SELECT 2"
        result = self.run_spec(spec)
        self.assertEqual(result["status"], "refused")
        self.assertEqual(result["findings"][0]["rule"], "query.multiple_statements")

    def test_08_dangerous_function_refused(self):
        spec = copy.deepcopy(self.spec)
        spec["analysis_plan"]["steps"][0]["sql"] = "SELECT load_extension('x')"
        result = self.run_spec(spec)
        self.assertEqual(result["status"], "refused")
        self.assertEqual(result["findings"][0]["rule"], "security.read_only_violation")

    def test_09_truncation_blocks(self):
        spec = copy.deepcopy(self.spec)
        spec["max_rows"] = 1
        spec["analysis_plan"]["steps"][0]["sql"] = "SELECT id FROM samples ORDER BY id"
        result = self.run_spec(spec)
        self.assertEqual(result["status"], "blocked")
        self.assertIn("query.rows_truncated", [f["rule"] for f in result["findings"]])

    def test_10_missing_source_is_not_empty_success(self):
        spec = copy.deepcopy(self.spec)
        spec["db_path"] = str(self.root / "missing.sqlite")
        result = self.run_spec(spec)
        self.assertEqual(result["status"], "undetermined")
        self.assertIsNone(result["execution"].get("row_count"))
        self.assertEqual(result["execution"]["status"], "not_completed")

    def test_11_output_contract_echo_and_stale_cleanup(self):
        spec = copy.deepcopy(self.spec)
        spec["output_contract"] = ["status", "case_id", "analysis_plan", "evidence_matrix", "limits", "unknown_field"]
        first = self.run_spec(spec)
        self.assertEqual(first["status"], "review")
        self.assertIn("unknown_field", first)
        self.assertIsNone(first["unknown_field"])
        spec["db_path"] = str(self.root / "missing.sqlite")
        failed = self.run_spec(spec)
        self.assertEqual(failed["status"], "undetermined")
        self.assertEqual(failed["stage_results"], {})

    def test_12_csv_actual_discovery(self):
        source = self.root / "data.csv"
        source.write_text("id,grp,value\n1,A,2\n2,A,\n3,B,4\n", encoding="utf-8")
        spec = {"case_id": "csv", "input_path": str(source), "input_roots": [str(self.root)],
                "analysis_plan": {"steps": [{"id": "P", "question": "profile", "kind": "profile"}]}}
        result = self.run_spec(spec)
        self.assertEqual(result["status"], "clean")
        self.assertEqual(result["input_discovery"]["row_count"], 3)
        self.assertEqual(result["input_discovery"]["profile"]["columns"]["value"]["blank_count"], 1)
        self.assertEqual(result["input_discovery"]["profile"]["columns"]["value"]["null_count"], 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
