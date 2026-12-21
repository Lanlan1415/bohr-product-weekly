"""Synthetic protocol-compatibility smoke; EXAMPLE ONLY, never an official score.

python -B -I -X utf8 scripts/smoke_protocol_v3.py
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
PACKAGE = HERE.parent
CLI = HERE / "academic_cli.py"
ENV = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1")


def run(case: Path, out: Path):
    proc = subprocess.run([sys.executable, "-B", "-I", "-X", "utf8", str(CLI), "--case", str(case), "--out", str(out)],
                          cwd=out.parent, env=ENV, capture_output=True, text=True, timeout=120)
    path = out / "result.json"
    return proc, json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def synthetic_record(rid: str, title: str, text: str) -> dict:
    return {"id": rid, "title": title, "abstract": text, "authors": ["Synthetic Protocol Author"],
            "year": 2024, "journal": "Synthetic Protocol Fixture (not a journal claim)", "language": "en",
            "source": "EXAMPLE ONLY synthetic organizer-local fixture"}


def main() -> int:
    checks = []
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        materials = root / "materials" / "files" / "nested"
        materials.mkdir(parents=True)
        docs = [synthetic_record("doc-a", "Protein attention alpha", "protein folding attention synthetic alpha"),
                synthetic_record("doc-b", "Protein attention beta", "protein folding attention synthetic beta"),
                synthetic_record("doc-c", "Protein attention gamma", "protein folding attention synthetic gamma"),
                synthetic_record("doc-d", "Protein attention delta", "protein folding attention synthetic delta"),
                synthetic_record("doc-e", "Protein attention epsilon", "protein folding attention synthetic epsilon")]
        (materials / "a.json").write_text(json.dumps({"documents": docs[:2]}), encoding="utf-8")
        (materials / "b.jsonl").write_text("\n".join(json.dumps(x) for x in docs[2:4]), encoding="utf-8")
        (materials / "c.csv").write_text("id,title,abstract,authors,year,journal,language\ndoc-e,Protein attention epsilon,protein folding attention synthetic epsilon,Synthetic Author,2024,Synthetic Fixture,en\n", encoding="utf-8")
        (materials / "d.txt").write_text("Protein attention text synthetic excerpt", encoding="utf-8")
        (materials / "e.md").write_text("# Protein attention markdown\n\nSynthetic excerpt", encoding="utf-8")
        raw = root / "raw-response.json"
        raw.write_text(json.dumps({"message": {"items": [synthetic_record("raw-only", "Raw response protein attention", "raw response protein attention")]}}), encoding="utf-8")
        graph = {"retained_edges": [{"from": "doc-a", "to": "doc-b", "kind": "cites"},
                                    {"from": "missing-doc", "to": "doc-c", "kind": "example_only"}]}
        workflow = [
            {"id": "query-step", "query": {"all": ["protein", "attention"]}},
            {"id": "reference-step", "action": "retain reference graph"},
            {"id": "iteration-step", "action": "review uncovered facet"},
            {"id": "quality-step", "action": "human review required"},
        ]
        state = {"scope": "EXAMPLE ONLY organizer-local", "imported": 2, "next_cursor": "example-cursor"}
        case = {"case_id": "EXAMPLE-ONLY-protocol-smoke", "research_question": "protein attention",
                "materials": "materials/files", "raw_response_ref": "raw-response.json",
                "reference_graph": graph, "query_workflow": workflow, "reference_workflow": workflow,
                "iteration_workflow": workflow, "quality_workflow": workflow,
                "incremental_state": state, "future_unknown_workflow": {"opaque": True},
                "output_contract": ["case_id", "检索结果", "证据记录", "状态说明", "protocol_mapping", "unknown_contract_field"]}
        case_path = root / "case.json"
        case_path.write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
        proc, result = run(case_path, root / "out")

        def check(name, fn):
            try:
                value = fn()
                ok, detail = bool(value), ""
            except Exception as exc:
                ok, detail = False, f"{type(exc).__name__}: {exc}"
            checks.append({"scenario": name, "pass": bool(ok), "detail": detail})
            print(("PASS" if ok else "FAIL") + "  " + name + ("  " + detail if detail else ""))

        check("directory_cli_no_refusal", lambda: proc.returncode == 3 and result is not None and "refusal" not in result and
              result["candidate_set_summary"]["source_export_records"] == 7)
        check("all_five_material_formats_loaded", lambda: result["material_provenance"]["records_loaded"] == 7 and
              {Path(f["path"]).suffix for f in result["material_provenance"]["files"] if f.get("records_loaded", 0) > 0} == {".json", ".jsonl", ".csv", ".txt", ".md"})
        check("raw_response_ref_hashed_not_duplicated", lambda:
              result["material_provenance"]["raw_response_refs"][0]["sha256"] == hashlib.sha256(raw.read_bytes()).hexdigest() and
              result["material_provenance"]["raw_response_refs"][0]["records_available"] == 1 and
              result["candidate_set_summary"]["source_export_records"] == 7 and
              "raw-only" not in {x["record_id"] for x in result["candidate_set"]})
        def source_hash_recomputable():
            mismatches = [(f["path"], f["sha256"], hashlib.sha256(Path(f["path"]).read_bytes()).hexdigest())
                          for f in result["material_provenance"]["files"] if f.get("records_loaded", 0) > 0
                          and f["sha256"] != hashlib.sha256(Path(f["path"]).read_bytes()).hexdigest()]
            if mismatches:
                raise AssertionError(str(mismatches))
            return True
        check("source_hash_recomputable", source_hash_recomputable)
        check("reference_graph_resolved_and_unresolved", lambda:
              result["protocol_mapping"]["reference_graph"]["edge_count"] == 2 and
              result["protocol_mapping"]["reference_graph"]["unresolved_edge_count"] == 1 and
              result["protocol_mapping"]["reference_graph"]["edges"][0]["status"] == "resolved")
        check("four_workflows_mapped_not_executed", lambda: all(
            result["protocol_mapping"][name]["execution_status"] == "mapped_not_executed" and
            len(result["protocol_mapping"][name]["items"]) == 4 and
            result["protocol_mapping"][name]["results"] == [None] * 4
            for name in ("query_workflow", "reference_workflow", "iteration_workflow", "quality_workflow")))
        check("incremental_state_retained_read_only", lambda:
              result["protocol_mapping"]["incremental_states"]["count"] == 1 and
              result["protocol_mapping"]["incremental_states"]["applied_count"] == 0 and
              result["protocol_mapping"]["incremental_states"]["items"][0]["newly_imported"] is None and
              result["protocol_mapping"]["incremental_states"]["items"][0]["declared_state"]["next_cursor"] == "example-cursor")
        check("unknown_contract_null_plus_limits", lambda: result["unknown_contract_field"] is None and
              any("unknown_contract_field" in x for x in result["limits"]))
        check("unknown_protocol_null_plus_limits", lambda:
              result["protocol_mapping"]["unknown_fields"]["case.future_unknown_workflow"] is None and
              any("Unknown protocol-shaped fields" in x for x in result["limits"]))
        check("case_id_and_contract_preserved", lambda: result["case_id"] == case["case_id"] and
              result["output_contract"] == case["output_contract"])
        check("no_remote_or_quality_claim", lambda: all(q["remote_hit_count"] is None for q in result["query_log"]) and
              result["protocol_mapping"]["quality_workflow"]["execution_status"] == "mapped_not_executed" and
              not any("peer-review" in x for x in result["protocol_mapping"]["quality_workflow"]["results"] if isinstance(x, str)))

        # A directory of sidecars must contribute zero candidate records.
        side_root = root / "sidecar-case"
        side_dir = side_root / "materials"
        side_dir.mkdir(parents=True)
        (side_dir / "reference_graph.json").write_text(json.dumps(graph), encoding="utf-8")
        (side_dir / "query_workflow.json").write_text(json.dumps(workflow), encoding="utf-8")
        side_case = {"case_id": "EXAMPLE-ONLY-sidecars", "research_question": "protein attention",
                     "records": docs[:1], "materials": "materials", "output_contract": ["case_id"]}
        side_path = side_root / "case.json"
        side_path.write_text(json.dumps(side_case), encoding="utf-8")
        sp, sr = run(side_path, side_root / "out")
        check("sidecar_directory_zero_fake_hits", lambda: sp.returncode == 3 and
              sr["candidate_set_summary"]["source_export_records"] == 1 and
              len(sr["material_provenance"]["protocol_sidecars"]) == 2 and
              sr["protocol_mapping"]["reference_graph"]["edge_count"] == 2)

        # raw_response_ref is a fallback when there are no inline/material records.
        fallback_root = root / "fallback"
        fallback_root.mkdir()
        (fallback_root / "raw.json").write_text(raw.read_text(encoding="utf-8"), encoding="utf-8")
        fallback_case = {"case_id": "EXAMPLE-ONLY-raw-fallback", "research_question": "protein attention",
                         "raw_response_ref": "raw.json", "output_contract": ["case_id"]}
        fp = fallback_root / "case.json"
        fp.write_text(json.dumps(fallback_case), encoding="utf-8")
        fproc, fres = run(fp, fallback_root / "out")
        check("raw_response_ref_on_demand_fallback", lambda: fproc.returncode == 3 and
              fres["candidate_set_summary"]["source_export_records"] == 1 and
              fres["material_provenance"]["selection"] == "raw_response_ref_fallback")

        # Missing/empty/malformed inputs remain structured, never a zero-hit claim.
        empty_root = root / "empty-dir"
        (empty_root / "materials").mkdir(parents=True)
        ep = empty_root / "case.json"
        ep.write_text(json.dumps({"case_id": "EXAMPLE-ONLY-empty-dir", "research_question": "protein attention",
                                  "materials": "materials", "output_contract": ["case_id"]}), encoding="utf-8")
        eproc, eres = run(ep, empty_root / "out")
        check("empty_directory_structured_refusal", lambda: eproc.returncode == 5 and
              eres["refusal"]["rule"] == "retrieval.material_unsupported" and not eres["状态说明"]["空结果"])

        # A directory must not silently discard an invalid scientific JSON file.
        bad_root = root / "bad-dir"
        (bad_root / "materials").mkdir(parents=True)
        (bad_root / "materials" / "bad.json").write_text("{not json", encoding="utf-8")
        bp = bad_root / "case.json"
        bp.write_text(json.dumps({"case_id": "EXAMPLE-ONLY-bad-dir", "research_question": "protein attention",
                                  "materials": "materials", "output_contract": ["case_id"]}), encoding="utf-8")
        bproc, bres = run(bp, bad_root / "out")
        check("malformed_directory_structured_refusal", lambda: bproc.returncode == 4 and
              bres["refusal"]["rule"] == "retrieval.no_documents" and not bres["状态说明"]["空结果"])

        # A mixed directory keeps usable hits but reports skipped files explicitly.
        mixed_root = root / "mixed-dir"
        (mixed_root / "materials").mkdir(parents=True)
        (mixed_root / "materials" / "good.json").write_text(json.dumps({"documents": [docs[0]]}), encoding="utf-8")
        (mixed_root / "materials" / "bad.json").write_text("{not json", encoding="utf-8")
        mp = mixed_root / "case.json"
        mp.write_text(json.dumps({"case_id": "EXAMPLE-ONLY-mixed", "research_question": "protein attention",
                                  "materials": "materials", "output_contract": ["case_id"]}), encoding="utf-8")
        mproc, mres = run(mp, mixed_root / "out")
        check("mixed_directory_partial_not_silent", lambda: mproc.returncode == 3 and
              mres["candidate_set_summary"]["source_export_records"] == 1 and
              any(f["rule"] == "academic.material_partial" for f in mres["findings"]) and
              len(mres["material_provenance"]["material_issues"]) == 1)

        # No silent truncation: a huge record is rejected with the material limit rule.
        huge_root = root / "huge"
        huge_root.mkdir()
        huge = synthetic_record("huge", "Huge protein attention", "protein attention " * 3000)
        (huge_root / "case.json").write_text(json.dumps({"case_id": "EXAMPLE-ONLY-limit", "research_question": "protein attention",
                                                        "records": [huge], "output_contract": ["case_id"]}), encoding="utf-8")
        hproc, hres = run(huge_root / "case.json", huge_root / "out")
        check("oversized_material_explicit_limit", lambda: hproc.returncode == 5 and
              hres["refusal"]["rule"] == "retrieval.material_limit" and hres["case_id"] == "EXAMPLE-ONLY-limit")

        # A protocol sidecar is bounded too; truncation is explicit, not silent.
        overflow_root = root / "overflow"
        overflow_root.mkdir()
        (overflow_root / "records.json").write_text(json.dumps({"documents": docs[:1]}), encoding="utf-8")
        (overflow_root / "query_workflow.json").write_text(json.dumps([{"id": f"step-{i}"} for i in range(105)]), encoding="utf-8")
        op = overflow_root / "case.json"
        op.write_text(json.dumps({"case_id": "EXAMPLE-ONLY-workflow-limit", "research_question": "protein attention",
                                  "records": docs[:1], "materials": ".", "output_contract": ["case_id"]}), encoding="utf-8")
        oproc, ores = run(op, overflow_root / "out")
        check("workflow_limit_explicit_not_silent", lambda: oproc.returncode == 3 and
              len(ores["protocol_mapping"]["query_workflow"]["items"]) == 100 and
              ores["protocol_mapping"]["query_workflow"]["limits"] == 100 and
              any("query_workflow definitions were mapped" in x for x in ores["limits"]))

    passed = sum(x["pass"] for x in checks)
    report = {"schema_version": "academic-protocol-smoke/v3", "official_score": False,
              "example_only": True, "inputs": "all synthetic organizer-local fixtures; no hidden cases",
              "scenarios": checks, "totals": {"passed": passed, "of": len(checks)}}
    (HERE / "report_protocol_smoke.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"\n{passed}/{len(checks)} synthetic protocol scenarios pass")
    return 0 if passed == len(checks) else 1


if __name__ == "__main__":
    raise SystemExit(main())
