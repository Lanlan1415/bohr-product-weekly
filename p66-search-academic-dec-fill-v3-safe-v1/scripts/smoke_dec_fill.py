"""Cold-copy and contract regression for v3; all inputs are EXAMPLE ONLY.

python -B -I -X utf8 scripts/smoke_dec_fill.py
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
PACKAGE = HERE.parent
ENV = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1")
sys.path.insert(0, str(HERE))
import retrieval_common as C  # noqa: E402


def run(cli, case, out, cwd):
    proc = subprocess.run([sys.executable, "-B", "-I", "-X", "utf8", str(cli), "--case", str(case), "--out", str(out)],
                          cwd=cwd, env=ENV, capture_output=True, text=True, timeout=120)
    path = out / "result.json"
    return proc, json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def hashes(out):
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(out.iterdir()) if p.is_file()}


def main() -> int:
    checks = []
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        cold = tmp / "cold-package"
        shutil.copytree(PACKAGE, cold, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "_run*"))
        cli = cold / "scripts" / "academic_cli.py"
        p1, r1 = run(cli, cold / "examples" / "case.json", tmp / "example-a", tmp)
        p2, r2 = run(cli, cold / "examples" / "case.json", tmp / "example-b", tmp)

        def add(name, fn):
            try:
                value = fn()
                ok, detail = bool(value), ""
            except Exception as exc:
                ok, detail = False, f"{type(exc).__name__}: {exc}"
            checks.append({"check": name, "pass": ok, "detail": detail})
            print(("PASS" if ok else "FAIL") + "  " + name + ("  " + detail if detail else ""))

        add("cold_cli_example_exit3", lambda: p1.returncode == 3)
        add("case_id_preserved", lambda: r1["case_id"] == "synthetic-orchestration-real-public-metadata-v2")
        add("output_contract_echo", lambda: r1["output_contract"] == json.loads((cold / "examples" / "case.json").read_text(encoding="utf-8"))["output_contract"])
        add("all_contract_fields_present", lambda: all(x in r1 for x in r1["output_contract_fields"]) and r1["unknown_review_field"] is None)
        add("dedup_three_rows_two_works", lambda: r1["candidate_set_summary"]["source_export_records"] == 3 and r1["candidate_set_summary"]["deduplicated_works"] == 2)
        add("quote_locators_exact_field_slices", lambda: all(
            e["status"] == "verbatim" and e["quote"] == next(w for w in C_WORKS(r1) if w["work_id"] == e["work_id"])["fields"][e["field"]][e["locator"]["start"]:e["locator"]["end"]]
            for item in r1["candidate_set"] for e in item["evidence"]))
        add("remote_not_faked", lambda: all(q["remote_hit_count"] is None for q in r1["query_log"]))
        add("two_runs_byte_identical", lambda: hashes(tmp / "example-a") == hashes(tmp / "example-b"))
        add("single_json_stdout_no_traceback", lambda: json.loads(p1.stdout)["case_id"] == r1["case_id"] and "Traceback" not in p1.stdout + p1.stderr)

        failure_case = tmp / "failure.json"
        failure_case.write_text(json.dumps({"case_id": "EXAMPLE-ONLY-failure", "records": [], "output_contract": ["case_id", "custom"]}), encoding="utf-8")
        fproc, fres = run(cli, failure_case, tmp / "failure-out", tmp)
        add("failure_state_structured_contract", lambda: fproc.returncode == 4 and fres["status"] == "blocked" and fres["case_id"] == "EXAMPLE-ONLY-failure" and fres["custom"] is None)

        zero_case = tmp / "zero.json"
        zero_case.write_text(json.dumps({"case_id": "EXAMPLE-ONLY-zero", "query": {"all": ["missing-token-zzzz"]},
                                        "records": json.loads((cold / "examples" / "records.json").read_text(encoding="utf-8")),
                                        "output_contract": ["case_id"]}), encoding="utf-8")
        zproc, zres = run(cli, zero_case, tmp / "zero-out", tmp)
        add("empty_result_honest", lambda: zproc.returncode == 3 and zres["candidate_set"] == [] and zres["状态说明"]["空结果"])

        # Check original v1 package against the copied source manifest. v3 edits
        # must never mutate v1; this is a local regression, not an archive audit.
        manifest = json.loads((cold / "scripts" / "v1_source_manifest.json").read_text(encoding="utf-8"))["files"]
        v1 = PACKAGE.parent / "p66-search-academic-dec-fill-v1"
        add("original_v1_package_unchanged", lambda: all(hashlib.sha256((v1 / rel).read_bytes()).hexdigest() == digest for rel, digest in manifest.items()))
        add("no_package_cache", lambda: not list(PACKAGE.rglob("*.pyc")) and not list(PACKAGE.rglob("__pycache__")))
        files = [p for p in PACKAGE.rglob("*") if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc"]
        add("resource_limits", lambda: len(files) <= 50 and all(p.stat().st_size <= 500 * 1024 for p in files) and sum(p.stat().st_size for p in files) <= 2 * 1024 * 1024)

    passed = sum(x["pass"] for x in checks)
    report = {"schema_version": "p66-v3-cold-contract-smoke/v1", "official_score": False,
              "example_only": True, "checks": checks, "totals": {"passed": passed, "of": len(checks)}}
    (HERE / "report_dec_fill_smoke.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"\n{passed}/{len(checks)} cold-copy/contract checks pass")
    return 0 if passed == len(checks) else 1


def C_WORKS(result):
    records = C.load_records({"records": json.loads((PACKAGE / "examples" / "records.json").read_text(encoding="utf-8"))}, PACKAGE / "examples")
    return C.deduplicate(records)[0]


if __name__ == "__main__":
    raise SystemExit(main())
