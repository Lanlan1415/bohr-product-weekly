"""Regression tests for v2 cleaning semantics, anomaly archive and failure contract.

Run: python scripts/bench_v2.py
These are synthetic interface tests, not official cases or prepared answers.
"""
from __future__ import annotations

import copy
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cleaning as C
import contract as K
import dataquality as D
import quality_gates as Q
import units as U

ROOT = Path(__file__).resolve().parent
OUT = Path(tempfile.gettempdir()) / "p34-data-quality-v2-tests" / "regression"


def spec(rows, columns, **extra):
    base = {"case_id": "v2-synthetic", "rows": rows, "columns": columns,
            "output_contract": {"cleaned_table": "table", "quality_report": "report",
                                "change_ledger": "ledger", "anomaly_notes": "notes"}}
    base.update(extra)
    return base


def run(name, value):
    folder = OUT / name
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "spec.json"
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
    return D.build_and_audit(path, folder / "out")


class V2Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        OUT.mkdir(parents=True, exist_ok=True)

    def test_duplicate_after_units_and_dates(self):
        rows = [{"id": " S-1 ", "value": "3.20 eV", "date": "2023/05/14"},
                {"id": "s1", "value": "3200 meV", "date": "2023年5月14日"}]
        s = spec(rows, [{"name": "id", "semantic": "id"},
                        {"name": "value", "target_unit": "eV"},
                        {"name": "date", "semantic": "date"}],
                 key_columns=["id"], value_columns=["value", "date"])
        r = run("normalized_duplicate", s)
        self.assertEqual(r["duplicates"]["duplicate_records"], 1)
        self.assertEqual(r["duplicates"]["duplicate_experiments"], 0)

    def test_unit_and_uncertainty_not_collapsed(self):
        got = U.convert(0.5, "eV", "meV")
        self.assertAlmostEqual(got["value"], 500.0)
        s = spec([{"id": "a", "v": "0.5 ± 0.1 eV"},
                  {"id": "b", "v": "1-2 eV"}],
                 [{"name": "id", "semantic": "id"},
                  {"name": "v", "target_unit": "meV"}])
        r = run("range_uncertainty", s)
        self.assertEqual(r["cleaned_table"][0]["v"], "500 ± 100 meV")
        self.assertEqual(r["cleaned_table"][1]["v"], "1000-2000 meV")
        self.assertTrue(r["idempotent"])

    def test_equivalent_unit_does_not_rewrite_precision(self):
        s = spec([{"v": "1.2300 µg/L"}], [{"name": "v", "target_unit": "ug/L"}])
        r = run("equivalent_unit", s)
        self.assertEqual(r["cleaned_table"][0]["v"], "1.2300 µg/L")
        self.assertEqual(r["before_after"]["changed_cells"], 0)

    def test_missing_source_unit_is_refused(self):
        s = spec([{"v": "3.2"}], [{"name": "v", "target_unit": "eV"}])
        r = run("unit_required", s)
        self.assertEqual(r["cleaned_table"][0]["v"], "3.2")
        gate = next(v for v in r["validation_results"]
                    if v["expectation"] == "consistency.target_unit")
        self.assertEqual(gate["after_failed"], 1)

    def test_censored_and_true_zero_are_distinct(self):
        s = spec([{"id": "a", "v": "<0.5 mg/L"}, {"id": "b", "v": "0 mg/L"},
                  {"id": "c", "v": "ND"}],
                 [{"name": "id", "semantic": "id"},
                  {"name": "v", "target_unit": "mg/L"}])
        r = run("censored", s)
        self.assertEqual(r["quality_report"]["censored_cells"], 1)
        self.assertEqual(r["quality_report"]["missing_cells"], 1)
        self.assertEqual(r["cleaned_table"][1]["v"], "0 mg/L")
        censored = [a for a in r["anomaly_archive"] if a["kind"] == "censored"]
        self.assertEqual(len(censored), 1)
        self.assertFalse(censored[0]["imputed"])

    def test_non_scalar_and_non_finite_values_are_named(self):
        s = spec([{"id": "a", "v": [1, 2]}, {"id": "b", "v": float("inf")},
                  {"id": "c", "v": float("nan")}],
                 [{"name": "id", "semantic": "id"}, {"name": "v"}])
        # Python's non-standard Infinity/NaN literals are accepted locally; the
        # runtime still must classify them rather than stringify them as numbers.
        folder = OUT / "non_scalar"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / "spec.json"
        path.write_text(json.dumps(s), encoding="utf-8")
        r = D.build_and_audit(path, folder / "out")
        self.assertEqual(r["quality_report"]["unparsed_cells"], 3)
        self.assertEqual(r["anomaly_summary"]["unparsed"], 3)
        self.assertEqual(r["cleaned_table"][0]["v"], [1, 2])

    def test_archive_remains_complete_past_diagnostic_cap(self):
        rows = [{"id": f"s{i}", "v": " 3200 meV "} for i in range(1005)]
        s = spec(rows, [{"name": "id", "semantic": "id"},
                        {"name": "v", "target_unit": "eV"}])
        r = run("large_archive", s)
        self.assertEqual(r["quality_report"]["rows"], 1005)
        self.assertTrue(r["changes_truncated"])
        self.assertTrue(r["anomaly_archive_complete"])
        self.assertEqual(len(r["anomaly_archive"]), 2010)
        self.assertTrue(r["reversible_log_complete"])
        self.assertEqual(len(r["reversible_log"]), 1005)
        self.assertEqual(Q.restore_rows(r["cleaned_table"], r["reversible_log"], rows), rows)

    def test_out_of_range_is_finding_and_archived(self):
        s = spec([{"id": "a", "v": "99 eV"}],
                 [{"name": "id", "semantic": "id"},
                  {"name": "v", "target_unit": "eV", "plausible": [0, 6]}])
        r = run("range_archive", s)
        self.assertIn("clean.out_of_range", {f["rule"] for f in r["findings"]})
        issue = next(a for a in r["anomaly_archive"] if a["kind"] == "out_of_range")
        self.assertEqual(issue["disposition"], "unresolved")
        self.assertEqual(issue["action"], "flagged_and_retained")
        self.assertEqual(r["cleaned_table"][0]["v"], "99 eV")

    def test_missing_keys_do_not_form_duplicate_bucket(self):
        s = spec([{"id": "", "v": "1"}, {"id": "ND", "v": "2"}],
                 [{"name": "id", "semantic": "id"}, {"name": "v"}], key_columns=["id"])
        r = run("missing_keys", s)
        self.assertEqual(r["duplicates"]["duplicate_records"], 0)
        self.assertEqual(r["duplicates"]["duplicate_experiments"], 0)
        self.assertEqual(r["duplicates"]["incomplete_key_groups"], 2)

    def test_strict_report_counts_and_per_column(self):
        s = spec([{"v": "ND"}], [{"name": "v"}],
                 quality_report={"rows": "1 row", "missing_cells": 2,
                                 "per_column": [{"column": "v", "missing": 1}]})
        r = run("strict_report", s)
        fields = {f["field"] for f in r["findings"] if f["rule"] == "clean.report_inconsistent"}
        self.assertEqual(fields, {"rows", "missing_cells"})

    def test_report_missing_per_column_is_inconsistent(self):
        s = spec([{"v": "1"}], [{"name": "v"}], quality_report={"per_column": []})
        r = run("report_coverage", s)
        self.assertIn("per_column.v", {f.get("field") for f in r["findings"]})

    def test_anomaly_archive_counts_match_actual_cells(self):
        s = spec([{"a": "ND", "b": "<1 eV", "c": "junk", "d": "9 eV"}],
                 [{"name": "a"}, {"name": "b", "target_unit": "eV"},
                  {"name": "c"}, {"name": "d", "plausible": [0, 6]}])
        r = run("archive_counts", s)
        self.assertEqual(r["anomaly_summary"]["missing"], 1)
        self.assertEqual(r["anomaly_summary"]["censored"], 1)
        self.assertEqual(r["anomaly_summary"]["unparsed"], 1)
        self.assertEqual(r["anomaly_summary"]["out_of_range"], 1)
        self.assertTrue(r["anomaly_archive_complete"])

    def test_reversible_log_covers_equivalent_unit(self):
        s = spec([{"v": "1.2300 µg/L"}], [{"name": "v", "target_unit": "ug/L"}])
        r = run("equivalent_undo", s)
        # Equivalent spelling is intentionally not rewritten, so no undo is needed.
        self.assertEqual(r["reversible_log"], [])
        self.assertTrue(Q.restore_rows(r["cleaned_table"], r["reversible_log"], s["rows"]) == s["rows"])

    def test_refusal_preserves_prior_success(self):
        folder = OUT / "preserve_success"
        folder.mkdir(parents=True, exist_ok=True)
        good = spec([{"v": "1"}], [{"name": "v"}])
        first = run("preserve_success", good)
        self.assertNotEqual(first["status"], "undetermined")
        result_path = folder / "out" / "result.json"
        before = result_path.read_bytes()
        bad = spec([], [{"name": "v"}])
        failed = run("preserve_success", bad)
        self.assertEqual(failed["status"], "undetermined")
        self.assertEqual(result_path.read_bytes(), before)
        refused = json.loads((folder / "out" / "result-refused.json").read_text(encoding="utf-8"))
        self.assertEqual(refused["case_id"], "v2-synthetic")
        self.assertIn("cleaned_table", refused)
        self.assertIsNone(refused["cleaned_table"])

    def test_unreadable_case_keeps_all_contract_keys_null(self):
        case = {"case_id": "broken-case", "output_contract": {"cleaned_table": "x", "new_field": "y"}}
        path = OUT / "broken_case.json"
        path.write_text(json.dumps(case), encoding="utf-8")
        bad_spec = OUT / "broken_spec.json"
        bad_spec.write_text("{bad", encoding="utf-8")
        r = D.build_and_audit(bad_spec, OUT / "broken_case_out", path)
        self.assertEqual(r["output_contract_fields"], ["cleaned_table", "new_field"])
        self.assertIsNone(r["cleaned_table"])
        self.assertIsNone(r["new_field"])
        self.assertTrue(r["partial"])

    def test_undo_refuses_modified_table(self):
        s = spec([{"v": "3200 meV"}], [{"name": "v", "target_unit": "eV"}])
        r = run("tamper", s)
        cleaned = copy.deepcopy(r["cleaned_table"])
        cleaned[0]["v"] = "999 eV"
        with self.assertRaises(ValueError):
            Q.restore_rows(cleaned, r["reversible_log"], s["rows"])

    def test_undo_cli_rejects_truncated_ledger(self):
        s = spec([{"id": "a", "v": "3200 meV"}, {"id": "b", "v": "5000 meV"}],
                 [{"name": "id", "semantic": "id"}, {"name": "v", "target_unit": "eV"}])
        r = run("truncated_undo", s)
        r["reversible_log"] = r["reversible_log"][:1]
        path = OUT / "truncated_undo" / "out" / "result.json"
        path.write_text(json.dumps(r), encoding="utf-8")
        proc = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", str(ROOT / "undo_cleaning.py"),
                               "--result", str(path), "--out", str(OUT / "truncated_undo" / "restore")],
                              capture_output=True, text=True, timeout=60)
        self.assertEqual(proc.returncode, 5)
        self.assertNotIn("Traceback", proc.stderr)
        receipt = json.loads((OUT / "truncated_undo" / "restore" / "restoration.json").read_text(encoding="utf-8"))
        self.assertEqual(receipt["status"], "undetermined")

    def test_partial_write_has_no_success_marker(self):
        s = spec([{"v": "1"}], [{"name": "v"}])
        folder = OUT / "write_failure"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / "spec.json"
        path.write_text(json.dumps(s), encoding="utf-8")
        real_write = Path.write_text

        def fail_result(self, *args, **kwargs):
            if self.name == "result.json":
                raise PermissionError("synthetic write denial")
            return real_write(self, *args, **kwargs)

        with patch.object(Path, "write_text", fail_result):
            r = D.build_and_audit(path, folder / "out")
        self.assertEqual(r["status"], "undetermined")
        self.assertFalse((folder / "out" / "result.json").exists())

    def test_output_failure_receipt_retains_contract(self):
        s = spec([{"v": "1"}], [{"name": "v"}])
        folder = OUT / "receipt_failure"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / "spec.json"
        path.write_text(json.dumps(s), encoding="utf-8")
        real_write = Path.write_text

        def fail_result(self, *args, **kwargs):
            if self.name == "result.json":
                raise PermissionError("synthetic write denial")
            return real_write(self, *args, **kwargs)

        with patch.object(Path, "write_text", fail_result):
            D.build_and_audit(path, folder / "out")
        receipt = json.loads((folder / "out" / "result-error.json").read_text(encoding="utf-8"))
        self.assertEqual(receipt["output_contract_fields"], list(s["output_contract"]))
        self.assertIsNone(receipt["quality_report"])


if __name__ == "__main__":
    shutil.rmtree(OUT, ignore_errors=True)
    sys.dont_write_bytecode = True
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(V2Tests)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    report = {"schema_version": "dataquality-v2-regression/v1",
              "tests": result.testsRun, "failures": len(result.failures), "errors": len(result.errors),
              "pass": result.wasSuccessful()}
    (ROOT / "report_v2_regression.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    raise SystemExit(0 if result.wasSuccessful() else 1)
