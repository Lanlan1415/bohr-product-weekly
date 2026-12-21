"""Adversarial and boundary tests for scicode; standard library unittest."""
from __future__ import annotations

import copy
import csv
import importlib.util
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
CLI = HERE / "scicode.py"
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))
import codegen  # noqa: E402
import runner  # noqa: E402
import validator  # noqa: E402

ROWS = [
    {"sample": "S1", "x": "1", "y": "2"},
    {"sample": "S2", "x": "2", "y": "4"},
    {"sample": "S3", "x": "3", "y": "6"},
]
SPEC = {
    "case_id": "adversarial", "section": "scicode",
    "input": {"path": "data.csv", "format": "csv"},
    "columns": [{"name": "sample", "type": "id"},
                {"name": "x", "type": "numeric"}, {"name": "y", "type": "numeric"}],
    "metrics": ["x", "y"],
}
CASE = {"case_id": "adversarial", "case_payload": "case-value",
        "output_contract": {"status": "engine", "analysis_result": "engine",
                            "execution_result": "engine", "case_payload": "case",
                            "missing_payload": "null"}}


class CLIMixin:
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="scicode-adversarial-")
        self.root = Path(self.temporary.name)
        self.out = self.root / "out"
        with (self.root / "data.csv").open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=["sample", "x", "y"], lineterminator="\n")
            writer.writeheader()
            writer.writerows(ROWS)
        self.write_spec(SPEC)
        self.write_case(CASE)

    def tearDown(self):
        self.temporary.cleanup()

    def write_spec(self, value, raw=False):
        text = value if raw else json.dumps(value, ensure_ascii=False)
        (self.root / "spec.json").write_text(text, encoding="utf-8")

    def write_case(self, value, raw=False):
        text = value if raw else json.dumps(value, ensure_ascii=False)
        (self.root / "case.json").write_text(text, encoding="utf-8")

    def invoke(self, extra=(), case=True):
        command = [sys.executable, "-I", str(CLI), "--spec", str(self.root / "spec.json"),
                   "--out", str(self.out)]
        if case:
            command += ["--case", str(self.root / "case.json")]
        command += list(extra)
        process = subprocess.run(command, capture_output=True, text=True, timeout=30)
        result = json.loads((self.out / "result.json").read_text(encoding="utf-8"))
        self.assertNotIn("Traceback", process.stdout)
        self.assertNotIn("Traceback", process.stderr)
        return process, result

    def assert_refusal(self, process, result, rule, rc=5):
        self.assertEqual(process.returncode, rc, (process.stdout, process.stderr, result))
        self.assertEqual(result["status"], "undetermined" if rc == 5 else result["status"])
        self.assertIn(rule, {finding["rule"] for finding in result["findings"]})
        self.assertIn("case_id", result)
        self.assertIsNone(result["analysis_result"])
        self.assertFalse(result["execution_result"]["executed"])

    def assert_complete_contract(self, result):
        for key in CASE["output_contract"]:
            self.assertIn(key, result)
        for name in ("exit_code", "timed_out", "command", "shell", "isolated_python",
                     "timeout_seconds", "output_char_limit", "stdout", "stderr",
                     "stdout_truncated", "stderr_truncated", "spawn_error"):
            self.assertIn(name, result["execution_result"])
        self.assertIn(result["execution_result"], (result["execution"],))


class AdversarialCLI(CLIMixin, unittest.TestCase):
    def test_clean_exit_and_contract(self):
        process, result = self.invoke()
        self.assertEqual(process.returncode, 0)
        self.assertEqual(result["case_payload"], "case-value")
        self.assertIsNone(result["missing_payload"])
        self.assertTrue(any("missing_payload" in x for x in result["limits"]))

    def test_bad_json(self):
        self.write_spec("{bad", raw=True)
        process, result = self.invoke()
        self.assert_refusal(process, result, "input.spec_unreadable")
        self.assertEqual(result["case_payload"], "case-value")
        self.assertIn("missing_payload", result)

    def test_non_object_spec(self):
        for value in ([], "text", 42, None):
            with self.subTest(value=value):
                self.write_spec(value)
                process, result = self.invoke()
                self.assert_refusal(process, result, "input.spec_not_object")

    def test_missing_spec_file(self):
        (self.root / "spec.json").unlink()
        process, result = self.invoke()
        self.assert_refusal(process, result, "input.spec_unreadable")

    def test_missing_input_file(self):
        (self.root / "data.csv").unlink()
        process, result = self.invoke()
        self.assert_refusal(process, result, "input.file_missing")

    def test_missing_case_file(self):
        (self.root / "case.json").unlink()
        process, result = self.invoke()
        self.assert_refusal(process, result, "input.case_unreadable")
        self.assertEqual(result["case_id"], "adversarial")

    def test_bad_case_json_still_uses_spec_contract(self):
        self.write_case("[", raw=True)
        process, result = self.invoke()
        self.assert_refusal(process, result, "input.case_unreadable")
        self.assertEqual(result["case_id"], "adversarial")

    def test_wrong_input_types(self):
        for value in ("data.csv", [], None, 42):
            with self.subTest(value=value):
                spec = copy.deepcopy(SPEC)
                spec["input"] = value
                self.write_spec(spec)
                process, result = self.invoke()
                self.assert_refusal(process, result, "input.path_invalid")

    def test_empty_csv(self):
        (self.root / "data.csv").write_text("sample,x,y\n", encoding="utf-8")
        process, result = self.invoke()
        self.assertEqual(process.returncode, 5)
        self.assertIn("input.no_rows", {f["rule"] for f in result["findings"]})
        self.assertTrue(result["execution_result"]["executed"])
        self.assertEqual(result["execution_result"]["stderr"], "")
        self.assert_complete_contract(result)
        self.assertEqual(result["validation"]["status"], "not_run")
        self.assertEqual(result["validation"]["checks"], [])

    def test_duplicate_header_and_wide_row_refused(self):
        for text, rule in (("sample,x,x,y\nS,1,2,3\n", "input.duplicate_columns"),
                           ("sample,x,y\nS,1,2,unexpected\n", "input.row_shape")):
            with self.subTest(rule=rule):
                (self.root / "data.csv").write_text(text, encoding="utf-8")
                process, result = self.invoke()
                self.assertEqual(process.returncode, 4)
                self.assertIn(rule, {f["rule"] for f in result["findings"]})
                self.assertEqual(result["execution_result"]["stderr"], "")

    def test_malformed_json_input_is_structured(self):
        spec = copy.deepcopy(SPEC)
        spec["input"] = {"path": "data.json", "format": "json"}
        self.write_spec(spec)
        (self.root / "data.json").write_text("{bad", encoding="utf-8")
        process, result = self.invoke()
        self.assertEqual(process.returncode, 5)
        self.assertIn("execution.analysis_error", {f["rule"] for f in result["findings"]})
        self.assertNotIn("Traceback", result["execution_result"]["stderr"])

    def test_json_non_list_and_scalar_rows(self):
        for value in ({"x": 1}, [1, 2]):
            with self.subTest(value=value):
                spec = copy.deepcopy(SPEC)
                spec["input"] = {"path": "data.json", "format": "json"}
                self.write_spec(spec)
                (self.root / "data.json").write_text(json.dumps(value), encoding="utf-8")
                process, result = self.invoke()
                self.assertEqual(process.returncode, 5)
                self.assertTrue({f["rule"] for f in result["findings"]} &
                                {"input.rows_type", "input.row_type"})

    def test_unknown_section(self):
        spec = copy.deepcopy(SPEC)
        spec["section"] = "database-cleaning"
        self.write_spec(spec)
        process, result = self.invoke()
        self.assert_refusal(process, result, "section.unknown")

    def test_network_url_refused(self):
        spec = copy.deepcopy(SPEC)
        spec["input"]["path"] = "https://example.invalid/data.csv"
        self.write_spec(spec)
        process, result = self.invoke()
        self.assert_refusal(process, result, "input.network_forbidden")

    def test_outside_allowlist_refused(self):
        outside = self.root / "outside"
        outside.mkdir()
        (outside / "secret.csv").write_text("sample,x,y\nS,1,2\n", encoding="utf-8")
        case_dir = self.root / "nested"
        case_dir.mkdir()
        spec = copy.deepcopy(SPEC)
        spec["input"]["path"] = str(outside / "secret.csv")
        (case_dir / "spec.json").write_text(json.dumps(spec), encoding="utf-8")
        (case_dir / "case.json").write_text(json.dumps(CASE), encoding="utf-8")
        process = subprocess.run([sys.executable, "-I", str(CLI), "--spec", str(case_dir / "spec.json"),
                                  "--case", str(case_dir / "case.json"), "--out", str(self.out)],
                                 capture_output=True, text=True, timeout=30)
        result = json.loads((self.out / "result.json").read_text(encoding="utf-8"))
        self.assert_refusal(process, result, "input.path_outside_allowlist")

    def test_input_output_overlap_refused(self):
        self.out.mkdir()
        (self.out / "data.csv").write_text("sample,x,y\nS,1,2\n", encoding="utf-8")
        spec = copy.deepcopy(SPEC)
        spec["input"]["path"] = str(self.out / "data.csv")
        self.write_spec(spec)
        process, result = self.invoke()
        self.assert_refusal(process, result, "input.output_overlap")

    def test_oversize_input_refused(self):
        (self.root / "data.csv").write_text("sample,x,y\n" + "S,1,2\n" * 100, encoding="utf-8")
        process, result = self.invoke(extra=("--max-input-bytes", "100"))
        self.assert_refusal(process, result, "input.too_large")

    def test_bad_contract_type_blocks_without_traceback(self):
        case = copy.deepcopy(CASE)
        case["output_contract"] = 42
        self.write_case(case)
        process, result = self.invoke()
        self.assertEqual(process.returncode, 4)
        self.assertEqual(result["status"], "blocked")
        self.assertIn("contract.invalid", {f["rule"] for f in result["findings"]})

    def test_contract_list_wrong_entry_degrades(self):
        case = copy.deepcopy(CASE)
        case["output_contract"] = ["status", "case_payload", 42]
        self.write_case(case)
        process, result = self.invoke()
        self.assertEqual(process.returncode, 0)
        self.assertTrue(any("output_contract[2]" in x for x in result["limits"]))

    def test_idempotent_rerun_same_bytes_and_exit(self):
        first_process, _ = self.invoke()
        first = (self.out / "result.json").read_bytes()
        first_analysis = (self.out / "analysis.json").read_bytes()
        second_process, _ = self.invoke()
        self.assertEqual(first_process.returncode, second_process.returncode)
        self.assertEqual(first, (self.out / "result.json").read_bytes())
        self.assertEqual(first_analysis, (self.out / "analysis.json").read_bytes())
        self.assertFalse((self.out / ".scicode-stdout.tmp").exists())

    def test_caller_credentials_not_in_environment_or_result(self):
        public_canary = "PUBLIC_TEST_CANARY_NOT_A_CREDENTIAL"
        with mock.patch.dict(os.environ, {"AWS_SECRET_ACCESS_KEY": public_canary, "HTTP_PROXY": "http://proxy.invalid"}):
            process, result = self.invoke()
        self.assertEqual(process.returncode, 0)
        self.assertNotIn(public_canary, json.dumps(result, ensure_ascii=False))

    def test_generate_only_and_refusal_keep_full_execution_shape(self):
        process, result = self.invoke(extra=("--mode", "generate"))
        self.assertEqual(process.returncode, 0)
        self.assertEqual(result["status"], "generated")
        self.assert_complete_contract(result)
        self.assertFalse(result["execution_result"]["execution_attempted"])
        self.assertIsNone(result["execution_result"]["exit_code"])
        self.write_spec("{bad", raw=True)
        process, result = self.invoke()
        self.assertEqual(process.returncode, 5)
        self.assert_complete_contract(result)
        self.assertFalse(result["execution_result"]["execution_attempted"])

    def test_success_then_failed_rerun_never_reuses_stale_analysis(self):
        process, first = self.invoke()
        self.assertEqual(process.returncode, 0)
        self.assertIsInstance(first["analysis_result"], dict)
        (self.root / "data.csv").write_text("sample,x,y\n", encoding="utf-8")
        process, second = self.invoke()
        self.assertEqual(process.returncode, 5)
        self.assertIn("input.no_rows", {f["rule"] for f in second["findings"]})
        self.assertEqual(second["analysis_result"]["status"], "undetermined")
        self.assertEqual(second["analysis_result"]["statistics"], {})
        self.assertTrue(second["execution_result"]["executed"])
        self.assertFalse((self.out / "cleaned.csv").exists())
        self.assertFalse((self.out / "figure.svg").exists())
        self.assertNotEqual(first["analysis_result"], second["analysis_result"])

    def test_generate_only_removes_prior_artifacts_without_touching_unrelated_files(self):
        process, _ = self.invoke()
        self.assertEqual(process.returncode, 0)
        self.assertTrue((self.out / "analysis.json").is_file())
        self.assertTrue((self.out / "cleaned.csv").is_file())
        self.assertTrue((self.out / "execution-log.json").is_file())
        unrelated = self.out / "keep.txt"
        unrelated.write_text("keep me", encoding="utf-8")
        input_before = (self.root / "data.csv").read_bytes()

        process, result = self.invoke(extra=("--mode", "generate"))

        self.assertEqual(process.returncode, 0)
        self.assertEqual(result["status"], "generated")
        self.assertFalse(result["execution_result"]["executed"])
        self.assertIsNone(result["analysis_result"])
        for name in ("analysis.json", "extracted_rows.csv", "cleaned.csv", "figure.svg",
                     "execution-log.json"):
            self.assertFalse((self.out / name).exists(), name)
        self.assertEqual(unrelated.read_text(encoding="utf-8"), "keep me")
        self.assertEqual((self.root / "data.csv").read_bytes(), input_before)

    def test_refusal_removes_prior_artifacts_and_never_promotes_old_analysis(self):
        for bad_kind in ("bad_spec", "missing_input", "hash_mismatch"):
            with self.subTest(bad_kind=bad_kind):
                self.write_spec(copy.deepcopy(SPEC))
                if (self.root / "data.csv").exists():
                    (self.root / "data.csv").unlink()
                with (self.root / "data.csv").open("w", encoding="utf-8", newline="") as handle:
                    writer = csv.DictWriter(handle, fieldnames=["sample", "x", "y"], lineterminator="\n")
                    writer.writeheader()
                    writer.writerows(ROWS)
                process, first = self.invoke()
                self.assertEqual(process.returncode, 0)
                self.assertIsInstance(first["analysis_result"], dict)
                self.assertTrue((self.out / "cleaned.csv").is_file())
                unrelated = self.out / "keep.txt"
                unrelated.write_text("keep me", encoding="utf-8")

                if bad_kind == "bad_spec":
                    self.write_spec("{bad", raw=True)
                    rule = "input.spec_unreadable"
                elif bad_kind == "missing_input":
                    (self.root / "data.csv").unlink()
                    rule = "input.file_missing"
                else:
                    import hashlib
                    spec = copy.deepcopy(SPEC)
                    spec["validation"] = {"expected_input_sha256": hashlib.sha256(
                        b"different synthetic snapshot").hexdigest()}
                    self.write_spec(spec)
                    rule = "validation.expected_input_sha256"

                process, second = self.invoke()
                self.assert_refusal(process, second, rule)
                self.assertNotEqual(first["analysis_result"], second["analysis_result"])
                for name in ("analysis.json", "extracted_rows.csv", "cleaned.csv", "figure.svg",
                             "execution-log.json"):
                    self.assertFalse((self.out / name).exists(), name)
                self.assertEqual(unrelated.read_text(encoding="utf-8"), "keep me")

    def test_cleanup_does_not_modify_input_or_unrelated_output_file(self):
        self.invoke()
        before = (self.root / "data.csv").read_bytes()
        unrelated = self.out / "keep.txt"
        unrelated.write_text("keep me", encoding="utf-8")
        self.invoke()
        self.assertEqual(before, (self.root / "data.csv").read_bytes())
        self.assertEqual(unrelated.read_text(encoding="utf-8"), "keep me")

    def test_sqlite_long_query_is_interrupted_before_outer_timeout(self):
        db = self.root / "long.db"
        connection = sqlite3.connect(db)
        connection.execute("CREATE TABLE t (x INTEGER)")
        connection.executemany("INSERT INTO t VALUES (?)", [(i,) for i in range(3000)])
        connection.commit()
        connection.close()
        spec = copy.deepcopy(SPEC)
        spec["input"] = {"path": "long.db", "format": "sqlite", "max_rows": 10,
                         "query": ("WITH RECURSIVE c(x) AS (VALUES(1) UNION ALL "
                                   "SELECT x+1 FROM c WHERE x<1000000000) "
                                   "SELECT sum(x) FROM c")}
        spec["columns"] = [{"name": "x", "type": "numeric"}]
        spec["metrics"] = ["x"]
        spec["validation"] = {}
        self.write_spec(spec)
        started = time.monotonic()
        process, result = self.invoke(extra=("--timeout", "6"))
        elapsed = time.monotonic() - started
        self.assertEqual(process.returncode, 5, (elapsed, result))
        self.assertIn("query.timeout", {f["rule"] for f in result["findings"]})
        self.assertFalse(result["execution_result"]["timed_out"])
        self.assertLess(elapsed, 8)

    def test_locked_sqlite_query_has_named_finding(self):
        db = self.root / "locked.db"
        keeper = sqlite3.connect(db)
        try:
            keeper.execute("CREATE TABLE t (x INTEGER)")
            keeper.execute("INSERT INTO t VALUES (1)")
            keeper.commit()
            keeper.execute("BEGIN EXCLUSIVE")
            spec = copy.deepcopy(SPEC)
            spec["input"] = {"path": "locked.db", "format": "sqlite",
                             "query": "SELECT x FROM t", "sqlite_timeout_ms": 50}
            spec["columns"] = [{"name": "x", "type": "numeric"}]
            spec["metrics"] = ["x"]
            spec["validation"] = {}
            self.write_spec(spec)
            process, result = self.invoke()
            self.assertEqual(process.returncode, 5)
            self.assertIn("query.locked", {f["rule"] for f in result["findings"]})
            self.assert_complete_contract(result)
        finally:
            keeper.rollback()
            keeper.close()


class GeneratorAndRunner(unittest.TestCase):
    def test_read_only_sql_validation(self):
        for query in ("DELETE FROM t", "PRAGMA table_info(t)", "SELECT 1; SELECT 2",
                      "WITH x AS (SELECT 1) SELECT * FROM x; DROP TABLE t",
                      "SELECT load_extension('x')"):
            with self.subTest(query=query):
                spec = copy.deepcopy(SPEC)
                spec["input"] = {"path": "x.db", "format": "sqlite", "query": query}
                with self.assertRaises(codegen.SpecError):
                    codegen.normalize_spec(spec)

    def test_generator_deterministic_and_static_audit(self):
        first, _ = codegen.generate_code(SPEC, resolved_input="data.csv")
        reordered = dict(reversed(list(SPEC.items())))
        second, _ = codegen.generate_code(reordered, resolved_input="data.csv")
        self.assertEqual(first, second)
        self.assertTrue(codegen.audit_generated_code(first))
        with self.assertRaises(codegen.SpecError):
            codegen.audit_generated_code("import os\n")
        with self.assertRaises(codegen.SpecError):
            codegen.audit_generated_code("eval('1+1')\n")

    def test_sanitized_environment_drops_secrets(self):
        with mock.patch.dict(os.environ, {"AWS_SECRET_ACCESS_KEY": "x", "PLAYGROUND_TOKEN": "y",
                                          "HTTP_PROXY": "http://proxy", "SYSTEMROOT": os.environ.get("SYSTEMROOT", "")}):
            env = runner._sanitized_environment()
        self.assertNotIn("AWS_SECRET_ACCESS_KEY", env)
        self.assertNotIn("PLAYGROUND_TOKEN", env)
        self.assertNotIn("HTTP_PROXY", env)
        self.assertEqual(env["PYTHONHASHSEED"], "0")

    def test_timeout_kills_generated_style_child(self):
        with tempfile.TemporaryDirectory(prefix="scicode-timeout-") as temporary:
            root = Path(temporary)
            code = root / "analysis.py"
            code.write_text("while True:\n    pass\n", encoding="utf-8")
            result = runner.execute_generated(code, root, timeout=1, max_output_chars=100)
            self.assertTrue(result["timed_out"])
            self.assertFalse(result["executed"])
            self.assertTrue((root / "execution-log.json").is_file())

    def test_stdout_capture_limit(self):
        with tempfile.TemporaryDirectory(prefix="scicode-output-cap-") as temporary:
            root = Path(temporary)
            code = root / "analysis.py"
            code.write_text("print('x' * 10000)\n", encoding="utf-8")
            result = runner.execute_generated(code, root, timeout=5, max_output_chars=100)
            self.assertTrue(result["executed"])
            self.assertTrue(result["stdout_truncated"])
            self.assertLessEqual(len(result["stdout"]), 100)

    def test_audit_rejects_unlisted_method_and_dynamic_calls(self):
        for code in ("import json\njson.dump({}, open('x','w'))\n",
                     "import os\nos.getenv('SECRET')\n",
                     "getattr(object, 'x')\n"):
            with self.subTest(code=code):
                with self.assertRaises(codegen.SpecError):
                    codegen.audit_generated_code(code)

    def test_isolated_environment_disables_user_site_and_unsafe_path(self):
        env = runner._sanitized_environment()
        self.assertEqual(env["PYTHONNOUSERSITE"], "1")
        self.assertEqual(env["PYTHONSAFEPATH"], "1")
        self.assertNotIn("PYTHONPATH", env)

    def test_validator_missing_cleaned_table_fails_instead_of_skipping(self):
        with tempfile.TemporaryDirectory(prefix="scicode-validator-missing-") as temporary:
            root = Path(temporary)
            analysis = {"status": "clean", "input": {"sha256": "abc", "rows_analysed": 1},
                        "statistics": {"x": {"rows": 1, "n": 1, "missing": 0,
                                              "unparsed": 0, "mean": 1.0}}}
            validation, findings = validator.validate_result(
                analysis, {}, root, "code", "abc")
            self.assertEqual(validation["status"], "failed")
            self.assertIn("validation.cleaned_artifact", {f["rule"] for f in findings})
            self.assertNotIn("validation.cleaned_recomputation", {f["rule"] for f in findings})

    def test_validator_missing_metric_column_fails(self):
        with tempfile.TemporaryDirectory(prefix="scicode-validator-column-") as temporary:
            root = Path(temporary)
            (root / "analysis.py").write_text("# fixture", encoding="utf-8")
            (root / "cleaned.csv").write_text("other\n1\n", encoding="utf-8")
            analysis = {"status": "clean", "input": {"sha256": "abc", "rows_analysed": 1},
                        "statistics": {"x": {"rows": 1, "n": 1, "missing": 0,
                                              "unparsed": 0, "mean": 1.0}}}
            validation, findings = validator.validate_result(
                analysis, {}, root, validator.file_sha256(root / "analysis.py"), "abc")
            self.assertEqual(validation["status"], "failed")
            self.assertIn("validation.cleaned_column.x", {f["rule"] for f in findings})

    def test_validator_rejects_corrupted_summary_group_and_correlation(self):
        with tempfile.TemporaryDirectory(prefix="scicode-validator-derived-") as temporary:
            root = Path(temporary)
            (root / "analysis.py").write_text("# fixture", encoding="utf-8")
            (root / "cleaned.csv").write_text("x,y,g\n1,4,a\n3,6,a\n", encoding="utf-8")
            summary = {"rows": 2, "n": 2, "missing": 0, "unparsed": 0, "mean": 2.0,
                       "sample_sd": 999, "min": -999, "median": 999, "max": 999,
                       "q1": 999, "q3": 999}
            analysis = {"status": "clean",
                        "input": {"sha256": "abc", "rows_analysed": 2, "rows_read": 2,
                                  "source_columns": ["x", "y", "g"]},
                        "statistics": {"x": dict(summary),
                                       "y": {**summary, "mean": 5.0}},
                        "groups": {"group_by": "g", "metrics": {
                            "x": [{**summary, "group": "a", "mean": 999}]}},
                        "correlations": [{"x": "x", "y": "y", "n": 2, "pearson_r": -0.99}]}
            validation, findings = validator.validate_result(
                analysis, {}, root, validator.file_sha256(root / "analysis.py"), "abc")
            self.assertEqual(validation["status"], "failed")
            rules = {f["rule"] for f in findings}
            self.assertIn("validation.summary_recomputed.x.sample_sd", rules)
            self.assertIn("validation.grouped_summary.x.a", rules)
            self.assertIn("validation.correlation_recomputed.0", rules)


if __name__ == "__main__":
    unittest.main(verbosity=2)
