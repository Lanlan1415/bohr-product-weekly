"""Independent cold-copy and official-interface smoke checks for the December fill package.

This script is test-only. It does not alter runtime behavior or construct answers
for organizer cases. The shipped example and synthetic empty/failure fixtures
exercise the public contract, retained-export evidence, status handling and
byte-level repeatability.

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

ROOT = Path(__file__).resolve().parent.parent
BASELINE = ROOT.parent / "p61-search-multi-db"
CLI = ROOT / "scripts" / "search_cli.py"
REPORT = ROOT / "scripts" / "report_dec_fill_smoke.json"
BASELINE_FILES = [
    "SKILL.md", "examples/corpus.json", "examples/multidb_case.json",
    "examples/query.json", "scripts/bench_multidb.py",
    "scripts/federated_search.py", "scripts/report_multidb.json",
    "scripts/search.py", "scripts/search_cli.py",
]


def sha(data):
    return hashlib.sha256(data).hexdigest()


def file_sha(path):
    return sha(path.read_bytes())


def invoke(cli, case, out, cwd):
    return subprocess.run(
        [sys.executable, "-B", "-I", "-X", "utf8", str(cli),
         "--case", str(case), "--out", str(out)],
        cwd=str(cwd), capture_output=True, text=True, encoding="utf-8",
        timeout=120, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
    )


def main():
    rows = []

    def check(name, condition, detail=""):
        rows.append({"check": name, "pass": bool(condition), "detail": detail})

    with tempfile.TemporaryDirectory(prefix="p61-dec-fill-") as td:
        tmp = Path(td)
        cold = tmp / "installed" / "weekly-skill"
        cold.parent.mkdir(parents=True)
        shutil.copytree(ROOT, cold, symlinks=True)
        cli = cold / "scripts" / "search_cli.py"

        all_files = sorted(p.relative_to(ROOT).as_posix() for p in ROOT.rglob("*") if p.is_file())
        check("no_cache_files", not any("__pycache__" in p or p.endswith((".pyc", ".pyo")) for p in all_files))
        check("no_symlinks", not any(p.is_symlink() for p in ROOT.rglob("*")))
        check("resource_count_le_50", len(all_files) <= 50, str(len(all_files)))
        check("resource_each_le_500kb", all(p.stat().st_size <= 500 * 1024 for p in ROOT.rglob("*") if p.is_file()))
        check("resource_total_le_2mb", sum(p.stat().st_size for p in ROOT.rglob("*") if p.is_file()) <= 2 * 1024 * 1024)

        hashes = {}
        baseline_hashes = {}
        for rel in BASELINE_FILES:
            new_path, old_path = ROOT / rel, BASELINE / rel
            hashes[rel] = file_sha(new_path)
            baseline_hashes[rel] = file_sha(old_path)
        check("november_runtime_byte_identical", hashes == baseline_hashes,
              json.dumps({"new": hashes, "baseline": baseline_hashes}, ensure_ascii=False, sort_keys=True))

        case = cold / "examples" / "multidb_case.json"
        spec = json.loads(case.read_text(encoding="utf-8"))
        out_a, out_b = tmp / "a", tmp / "b"
        pa = invoke(cli, case, out_a, tmp)
        pb = invoke(cli, case, out_b, tmp)
        blob_a = (out_a / "result.json").read_bytes()
        blob_b = (out_b / "result.json").read_bytes()
        result = json.loads(blob_a)

        baseline_proc = subprocess.run(
            [sys.executable, "-B", "-I", "-X", "utf8", str(BASELINE / "scripts" / "search_cli.py"),
             "--case", str(BASELINE / "examples" / "multidb_case.json"),
             "--out", str(tmp / "baseline-example")],
            cwd=str(tmp), capture_output=True, text=True, encoding="utf-8", timeout=120)
        baseline_result_blob = (tmp / "baseline-example" / "result.json").read_bytes()
        check("baseline_example_exit_0", baseline_proc.returncode == 0, str(baseline_proc.returncode))
        check("baseline_example_output_byte_identical",
              baseline_proc.returncode == 0 and blob_a == baseline_result_blob,
              sha(baseline_result_blob))
        check("cold_copy_example_exit_0", pa.returncode == 0 and pb.returncode == 0,
              f"a={pa.returncode}, b={pb.returncode}, stderr={pa.stderr[:200]}")
        check("cold_copy_no_traceback", "Traceback" not in pa.stderr and "Traceback" not in pb.stderr)
        check("repeat_byte_identical", blob_a == blob_b, sha(blob_a))
        check("single_line_json_stdout", len(pa.stdout.strip().splitlines()) == 1 and
              json.loads(pa.stdout)["status"] == result["status"], pa.stdout.strip())
        check("example_contract_fields", all(k in result for k in spec["output_contract"]))
        check("example_case_id", result.get("case_id") == spec["case_id"])
        check("example_real_record_counts", result["count_reconciliation"]["identified_records"] == 4 and
              result["unique_work_count"] == 2 and result["duplicate_observations"] == 2 and
              result["count_reconciliation"]["closed"] is True)
        check("example_real_query_evidence", all(t["execution_claim"] == "retained_export_only" and
              t["executed_query"] for t in result["query_translations"]))
        check("example_raw_lineage", all(all("raw_record" in obs and obs.get("raw_response_ref", obs.get("raw_record")) is not None
              for obs in work["source_records"]) for work in result["merged_records"]))
        network_tokens = ("import requests", "urllib" + ".request", "http" + ".client", "import socket")
        check("example_no_network_imports", not any(token in p.read_text(encoding="utf-8")
              for p in (cold / "scripts").glob("*.py") if p.name != Path(__file__).name
              for token in network_tokens))

        # Official-contract-shaped empty retained response: an honest empty, not a refusal.
        empty_spec = {
            "case_id": "smoke-empty-retained", "mode": "multi_db",
            "output_contract": ["case_id", "merged_records", "query_translations",
                                "source_coverage", "count_reconciliation", "status", "uncertainty"],
            "required_sources": ["crossref"],
            "query": {"title": "synthetic smoke only"},
            "sources": {"crossref": {"status": "ok", "records": [],
                                      "query": {"query.bibliographic": "synthetic smoke only"},
                                      "raw_response_ref": "smoke/crossref-empty.json"}},
        }
        empty_case = tmp / "empty.json"
        empty_case.write_text(json.dumps(empty_spec), encoding="utf-8")
        pe = invoke(cli, empty_case, tmp / "empty-out", tmp)
        empty_result = json.loads((tmp / "empty-out" / "result.json").read_text(encoding="utf-8"))
        check("empty_retained_exit_0", pe.returncode == 0, str(pe.returncode))
        check("empty_retained_no_fabrication", empty_result["merged_records"] == [] and
              empty_result["unique_work_count"] == 0 and empty_result["count_reconciliation"]["closed"])

        # A missing required source must degrade and retain the named gap.
        missing_spec = dict(empty_spec)
        missing_spec["case_id"] = "smoke-missing-source"
        missing_spec["required_sources"] = ["crossref", "europepmc"]
        missing_spec["sources"] = dict(empty_spec["sources"])
        missing_case = tmp / "missing.json"
        missing_case.write_text(json.dumps(missing_spec), encoding="utf-8")
        pm = invoke(cli, missing_case, tmp / "missing-out", tmp)
        missing_result = json.loads((tmp / "missing-out" / "result.json").read_text(encoding="utf-8"))
        check("missing_source_review_exit_3", pm.returncode == 3 and missing_result["status"] == "review")
        check("missing_source_gap_named", "europepmc" in missing_result["coverage"]["sources_with_gaps"] and
              any(f.get("rule") == "multidb.source_incomplete" and f.get("source") == "europepmc"
                  for f in missing_result["findings"]))

        # No sources must remain an explicit structured refusal.
        no_sources = tmp / "no-sources.json"
        no_sources.write_text(json.dumps({"case_id": "smoke-no-sources", "mode": "multi_db",
            "output_contract": ["case_id", "status", "refusal"]}), encoding="utf-8")
        pn = invoke(cli, no_sources, tmp / "no-sources-out", tmp)
        no_result = json.loads((tmp / "no-sources-out" / "result.json").read_text(encoding="utf-8"))
        check("no_sources_exit_5", pn.returncode == 5)
        check("no_sources_contract_retained", no_result["case_id"] == "smoke-no-sources" and
              no_result["status"] == "undetermined" and
              no_result["refusal"]["rule"] == "multidb.no_sources")

        # Legacy public CLI smoke, also executed from the cold package.
        legacy = subprocess.run([sys.executable, "-B", "-I", "-X", "utf8", str(cli),
            "--corpus", str(cold / "examples" / "corpus.json"),
            "--query-file", str(cold / "examples" / "query.json"),
            "--out", str(tmp / "legacy")], cwd=str(tmp), capture_output=True,
            text=True, encoding="utf-8", timeout=120)
        legacy_result = json.loads((tmp / "legacy" / "result.json").read_text(encoding="utf-8"))
        check("legacy_interface_smoke", legacy.returncode == 0 and legacy_result["ok"] and
              sorted(h["doc_id"] for h in legacy_result["hits"]) == ["epmc-001", "xref-001"])

    passed = sum(row["pass"] for row in rows)
    report = {"schema_version": "p61-dec-fill-smoke/v1", "passed": passed,
              "of": len(rows), "all_pass": passed == len(rows), "checks": rows,
              "baseline_sha256": baseline_hashes, "candidate_sha256": hashes,
              "notes": ["Synthetic/public-example smoke only; not organizer cases or a platform score.",
                        "139424 detailed status was unavailable locally; JudgeUnavailable evidence is from 141798."]}
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    for row in rows:
        print(("PASS" if row["pass"] else "FAIL") + "  " + row["check"] +
              (("  " + row["detail"]) if not row["pass"] and row["detail"] else ""))
    print(f"\n{passed}/{len(rows)} smoke checks pass")
    return 0 if report["all_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
