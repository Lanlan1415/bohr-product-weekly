"""EXAMPLE ONLY synthetic smoke tests for path materials and protocol v3.

No organizer/hidden case is read.  Public v1 output is used only as a legacy
inline regression oracle.  Temporary files are created outside the package.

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
V1 = ROOT.parent / "p61-search-multi-db-dec-fill-v1"
CLI = ROOT / "scripts" / "search_cli.py"
REPORT = ROOT / "scripts" / "report_dec_fill_smoke.json"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def invoke(cli, case, out, cwd, compact=False):
    args = [sys.executable, "-B", "-I", "-X", "utf8", str(cli), "--case", str(case), "--out", str(out)]
    if compact:
        args.append("--compact")
    return subprocess.run(args, cwd=str(cwd), capture_output=True, text=True,
                          encoding="utf-8", timeout=120,
                          env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})


def dump(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def main():
    rows = []

    def check(name, condition, detail=""):
        rows.append({"check": name, "pass": bool(condition), "detail": detail})

    with tempfile.TemporaryDirectory(prefix="p61-v3-example-only-") as td:
        tmp = Path(td)
        case_root = tmp / "input"
        materials = case_root / "materials"
        materials.mkdir(parents=True)
        cr = [
            {"id": "cr-a", "DOI": "10.1000/alpha", "title": "Synthetic Detection Assay",
             "author": [{"given": "Jane", "family": "Doe"}],
             "issued": {"date-parts": [[2025, 4, 1]]}, "container-title": ["Synthetic Journal"],
             "huge_unused_field": "RAW-RESPONSE-SENTINEL" * 100000},
            {"id": "cr-b", "DOI": "10.1000/beta", "title": "Synthetic publisher record", "year": 2024},
        ]
        ep = {"status": "ok", "resultList": {"result": [
            {"id": "ep-a", "doi": "10.1000/alpha", "title": "Synthetic Detection Assay",
             "authorString": "Jane Doe", "pubYear": "2025", "source": "Synthetic Journal"},
            {"id": "ep-only", "doi": "10.1000/gamma", "title": "Synthetic Europe PMC record", "pubYear": "2023"},
        ]}}
        dump(materials / "crossref" / "page-1.json", {"message": {"items": cr}})
        dump(materials / "europepmc" / "response.json", ep)
        # Same bytes under an alias: one material hash, not two source files.
        shutil.copyfile(materials / "crossref" / "page-1.json", materials / "crossref" / "duplicate.json")
        (materials / "publisher").mkdir(parents=True)
        (materials / "publisher" / "notes.md").write_text(
            "# EXAMPLE ONLY\nRetained publisher note; not a retrieval answer.\n", encoding="utf-8")
        (materials / "publisher" / "rows.csv").write_text(
            "id,doi,title,year\ncr-p,10.1000/publisher,Synthetic publisher CSV,2022\n", encoding="utf-8")
        (materials / "publisher" / "rows.jsonl").write_text(json.dumps(
            {"id": "cr-j", "doi": "10.1000/jsonl", "title": "Synthetic publisher JSONL", "year": "2021"}) + "\n", encoding="utf-8")
        (materials / "crossref" / "notes.txt").write_text("EXAMPLE ONLY retained text, not an answer.\n", encoding="utf-8")
        graph = {"nodes": [{"id": "cr-a", "doi": "10.1000/alpha"},
                           {"id": "ref-1", "doi": "10.1000/reference-only"}],
                 "edges": [{"from": "cr-a", "to": "ref-1", "relation": "cites"}]}
        states = {"scope": "organizer-local", "cursor": "example-cursor", "imported": 2,
                  "last_material_sha256": sha((materials / "europepmc" / "response.json").read_bytes())}
        dump(materials / "reference_graph.json", graph)
        dump(materials / "import_states.json", states)
        case = {
            "case_id": "EXAMPLE-ONLY-path-case", "mode": "multi_db",
            "output_contract": ["case_id", "merged_records", "reference_graph", "query_workflow",
                                "reference_workflow", "iteration_workflow", "quality_workflow",
                                "incremental_import_states", "unknown_contract_field", "status"],
            "required_sources": ["crossref", "europepmc", "publisher"],
            "query": {"title": "Synthetic Detection Assay"},
            "sources": {"crossref": {"status": "ok", "raw_response_ref": "materials/crossref/page-1.json",
                                     "query": {"query.bibliographic": "retained synthetic request"}},
                        "europepmc": {"status": "ok", "raw_response_ref": "materials/europepmc/response.json",
                                      "query": "TITLE:synthetic"}},
            "reference_graph_ref": "materials/reference_graph.json",
            "query_workflow": {"steps": ["retained-query", "normalise"], "executed": True},
            "reference_workflow": {"steps": ["retain-edge", "do-not-infer"]},
            "iteration_workflow": {"steps": ["second-pass-from-reference"]},
            "quality_workflow": {"checks": ["identity", "provenance"]},
            "incremental_import_states_ref": "materials/import_states.json",
        }
        case_path = case_root / "case.json"
        dump(case_path, case)

        # Resource and cold-copy checks.
        all_files = sorted(p.relative_to(ROOT).as_posix() for p in ROOT.rglob("*") if p.is_file())
        check("no_cache_files", not any("__pycache__" in p or p.endswith((".pyc", ".pyo")) for p in all_files))
        check("no_symlinks", not any(p.is_symlink() for p in ROOT.rglob("*")))
        check("resource_count_le_50", len(all_files) <= 50, str(len(all_files)))
        check("resource_each_le_500kb", all(p.stat().st_size <= 500 * 1024 for p in ROOT.rglob("*") if p.is_file()))
        check("resource_total_le_2mb", sum(p.stat().st_size for p in ROOT.rglob("*") if p.is_file()) <= 2 * 1024 * 1024)
        cold = tmp / "installed" / "weekly-skill"
        cold.parent.mkdir(parents=True)
        shutil.copytree(ROOT, cold)
        cli = cold / "scripts" / "search_cli.py"
        out = tmp / "out"
        proc = invoke(cli, case_path, out, tmp)
        result = json.loads((out / "result.json").read_text(encoding="utf-8"))
        blob = (out / "result.json").read_bytes()
        check("path_case_exit_0", proc.returncode == 0, f"exit={proc.returncode} stderr={proc.stderr[:300]}")
        check("single_line_json_stdout", len(proc.stdout.strip().splitlines()) == 1 and
              json.loads(proc.stdout)["status"] == result["status"])
        check("no_traceback", "Traceback" not in proc.stderr)
        check("case_id_and_contract", result.get("case_id") == case["case_id"] and
              all(k in result for k in case["output_contract"]))
        check("unknown_contract_null", result["unknown_contract_field"] is None and
              any("unknown_contract_field" in limit for limit in result["limits"]))
        check("recursive_formats_loaded", {f["format"] for f in result["material_manifest"]} >=
              {".json", ".csv", ".jsonl", ".txt", ".md"})
        check("content_hash_dedup", len([f for f in result["material_manifest"] if f["path"].endswith("page-1.json") or f["path"].endswith("duplicate.json")]) == 1)
        cr_works = [w for w in result["merged_records"] if "10.1000/alpha" in w["identifiers"]["doi"]]
        check("cross_source_doi_merge", len(cr_works) == 1 and set(cr_works[0]["sources"]) == {"crossref", "europepmc"})
        check("source_identity_not_collapsed", result["count_reconciliation"]["included_source_records"] == 4 and
              result["unique_work_count"] == 3, json.dumps(result["count_reconciliation"], ensure_ascii=False))
        check("count_closure", result["count_reconciliation"]["closed"] is True)
        check("reference_graph_retained", result["reference_graph"]["status"] == "retained" and
              result["reference_graph"]["node_count"] == 2 and result["reference_graph"]["edge_count"] == 1)
        check("reference_graph_not_answer", all("10.1000/reference-only" not in w["identifiers"]["doi"]
                                                for w in result["merged_records"]))
        check("four_workflows_mapped", all(result[k]["status"] == "retained" for k in
              ("query_workflow", "reference_workflow", "iteration_workflow", "quality_workflow")))
        check("incremental_state_local", result["incremental_import_states"]["scope"] == "organizer-local only" and
              result["incremental_import_states"]["value"]["cursor"] == "example-cursor" and
              result["incremental_import_states"]["remote_sync_claimed"] is False)
        locators = [obs["raw_response_ref"] for w in result["merged_records"] for obs in w["source_records"]]
        check("path_locators_present", locators and all(isinstance(x, dict) and x.get("sha256") for x in locators))
        check("raw_response_not_copied", b"RAW-RESPONSE-SENTINEL" not in blob)
        check("result_size_bounded", len(blob) < 1024 * 1024, str(len(blob)))
        check("generated_query_not_execution", all(t["execution_claim"] == "retained_export_only"
              for t in result["query_translations"]))
        repeat = invoke(cli, case_path, tmp / "repeat", tmp)
        check("repeat_byte_identical", repeat.returncode == 0 and
              (tmp / "repeat" / "result.json").read_bytes() == blob)
        compact_out = tmp / "compact"
        compact_proc = invoke(cli, case_path, compact_out, tmp, compact=True)
        compact_result = json.loads((compact_out / "result.json").read_text(encoding="utf-8"))
        check("compact_mode", compact_proc.returncode == 0 and
              all(len(json.dumps(obs["raw_record"])) < 200 for w in compact_result["merged_records"] for obs in w["source_records"]))
        probe = subprocess.run([sys.executable, "-B", "-I", "-X", "utf8", str(cli.parent / "material_probe.py"),
            "--case", str(case_path), "--path", "materials/europepmc/response.json", "--record", "0",
            "--max-chars", "3000"], capture_output=True, text=True, encoding="utf-8", timeout=120)
        check("on_demand_reader", probe.returncode == 0 and "Synthetic Detection Assay" in probe.stdout)
        bad_probe = subprocess.run([sys.executable, "-B", "-I", "-X", "utf8", str(cli.parent / "material_probe.py"),
            "--case", str(case_path), "--path", "materials/europepmc/response.json", "--sha256", "0" * 64],
            capture_output=True, text=True, encoding="utf-8", timeout=120)
        check("hash_mismatch_refused", bad_probe.returncode == 5 and "sha256 mismatch" in bad_probe.stdout)

        # Missing evidence must be null/status=missing plus limits, not invented.
        missing = dict(case)
        missing["case_id"] = "EXAMPLE-ONLY-missing-evidence"
        missing["reference_graph_ref"] = "materials/does-not-exist.json"
        missing["incremental_import_states_ref"] = "materials/no-state.json"
        missing["sources"] = {}
        missing_path = case_root / "missing.json"
        dump(missing_path, missing)
        missing_proc = invoke(cli, missing_path, tmp / "missing-out", tmp)
        missing_result = json.loads((tmp / "missing-out" / "result.json").read_text(encoding="utf-8"))
        check("missing_graph_null_limits", missing_result["reference_graph"]["value"] is None and
              missing_result["reference_graph"]["status"] == "missing" and missing_result["reference_graph"]["limits"])
        check("missing_state_null_limits", missing_result["incremental_import_states"]["value"] is None and
              missing_result["incremental_import_states"]["limits"])

        # v1/v3 regression oracle on old public inline example.  Only intentional
        # schema version differs; scientific/merge/count content must match.
        old_case = V1 / "examples" / "multidb_case.json"
        old_out, new_out = tmp / "v1", tmp / "v3"
        old_proc = invoke(V1 / "scripts" / "search_cli.py", old_case, old_out, tmp)
        new_proc = invoke(cli, old_case, new_out, tmp)
        old_result = json.loads((old_out / "result.json").read_text(encoding="utf-8"))
        new_result = json.loads((new_out / "result.json").read_text(encoding="utf-8"))
        old_result.pop("schema_version", None)
        new_result.pop("schema_version", None)
        check("v1_inline_exit_0", old_proc.returncode == 0 and new_proc.returncode == 0)
        check("v1_inline_regression_identical", old_result == new_result)
        check("inline_example_counts", new_result["unique_work_count"] == 2 and
              new_result["count_reconciliation"]["identified_records"] == 4 and
              new_result["count_reconciliation"]["duplicate_observations"] == 2)
        legacy = subprocess.run([sys.executable, "-B", "-I", "-X", "utf8", str(cli),
            "--corpus", str(cold / "examples" / "corpus.json"), "--query-file", str(cold / "examples" / "query.json"),
            "--out", str(tmp / "legacy")], capture_output=True, text=True, encoding="utf-8", timeout=120)
        legacy_result = json.loads((tmp / "legacy" / "result.json").read_text(encoding="utf-8"))
        check("legacy_interface_smoke", legacy.returncode == 0 and
              sorted(h["doc_id"] for h in legacy_result["hits"]) == ["epmc-001", "xref-001"])
        no_sources = tmp / "no-sources.json"
        dump(no_sources, {"case_id": "EXAMPLE-ONLY-no-sources", "mode": "multi_db",
                         "output_contract": ["case_id", "status", "refusal"]})
        no_proc = invoke(cli, no_sources, tmp / "no-out", tmp)
        no_result = json.loads((tmp / "no-out" / "result.json").read_text(encoding="utf-8"))
        check("no_sources_exit_5_contract", no_proc.returncode == 5 and
              no_result["refusal"]["rule"] == "multidb.no_sources" and no_result["case_id"] == "EXAMPLE-ONLY-no-sources")
        network_tokens = ("import requests", "urllib" + ".request", "http" + ".client", "import socket")
        check("no_network_imports", not any(token in p.read_text(encoding="utf-8")
              for p in (cold / "scripts").glob("*.py") if p.name != Path(__file__).name
              for token in network_tokens))

    passed = sum(row["pass"] for row in rows)
    report = {"schema_version": "p61-v3-example-only-smoke/v1", "passed": passed,
              "of": len(rows), "all_pass": passed == len(rows), "checks": rows,
              "notes": ["EXAMPLE ONLY synthetic materials; no organizer or hidden case was accessed.",
                        "This is local verification, not a platform score or official fixed-case result."]}
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    for row in rows:
        print(("PASS" if row["pass"] else "FAIL") + "  " + row["check"] +
              (("  " + row["detail"]) if not row["pass"] and row["detail"] else ""))
    print(f"\n{passed}/{len(rows)} EXAMPLE ONLY smoke checks pass")
    return 0 if report["all_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
