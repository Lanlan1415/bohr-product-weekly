"""Adversarial CLI, contract, cold-import and idempotence checks for compliancecheck.

  python -B probe_compliance_case.py

The first 13 probes are the original hostile suite (unchanged).  The push85 probes add
the optional inputs (--manual, --task-md, --registry, --guideline): each must degrade
to a note, never to a traceback or a lost result.
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPT = Path(__file__).resolve().with_name("compliancecheck.py")
EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "case.json"
RESULTS = []


def record(name, passed, detail=""):
    RESULTS.append({"probe": name, "passed": bool(passed), "detail": detail})
    if not passed:
        print("FAIL", name, detail)


def execute(root, raw, args=()):
    root.mkdir(parents=True, exist_ok=True)
    case = root / "case.json"
    case.write_text(raw if isinstance(raw, str) else json.dumps(raw, ensure_ascii=False), encoding="utf-8")
    out = root / "out"
    proc = subprocess.run([sys.executable, "-B", "-I", str(SCRIPT), "--case", str(case), "--out", str(out), *args],
                          capture_output=True, text=True, encoding="utf-8")
    path = out / "result.json"
    result = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    return proc, result, out


def main():
    with tempfile.TemporaryDirectory(prefix="compliance-probe-") as tmp:
        root = Path(tmp)
        good = json.loads(EXAMPLE.read_text(encoding="utf-8"))
        for name, raw in (("malformed_json", "{broken"), ("case_not_object", [1, 2]),
                          ("missing_manuscript", {"case_id": "empty", "output_contract": ["audit_report", "unknown"]})):
            proc, result, _ = execute(root / name, raw)
            record(name + "_refusal", proc.returncode == 5 and result.get("status") == "undetermined" and (root / name / "out" / "result.json").is_file(), result)
            record(name + "_no_traceback", "Traceback" not in proc.stderr, proc.stderr)

        proc, result, _ = execute(root / "refusal_contract", {"case_id": "refusal-compliance", "status": "clean",
                                                               "output_contract": ["status", "审查报告", "依据与边界", "结果状态", "missing_field"]})
        record("refusal_contract_complete", result.get("case_id") == "refusal-compliance" and result.get("status") == "undetermined"
               and result.get("审查报告") == [] and "依据与边界" in result and result.get("missing_field") is None
               and any("missing_field" in x for x in result.get("limits", [])), result)

        case = dict(good)
        case["output_contract"] = 42
        proc, result, _ = execute(root / "bad_contract", case)
        record("bad_contract_degrades", proc.returncode == 0 and any("unsupported type" in x for x in result.get("limits", [])), result)

        case = dict(good)
        case["output_contract"] = [{"field": "case_id"}, {"name": "compliance_matrix"}, {"key": "custom"}, None]
        case["custom"] = "case-carried"
        proc, result, _ = execute(root / "object_contract", case)
        record("object_contract_and_case_value", result.get("custom") == "case-carried" and len(result.get("output_contract_fields", [])) == 3, result)

        case = dict(good)
        for key in ("authors", "author_contributions", "images", "references", "journal_requirements", "comparison_corpus",
                    "review_facets", "task", "subjects"):
            case[key] = 7
        case["checklist"] = "just a string"
        case["doi_registry"] = [1, 2, {"no_doi": True}, "text"]
        case["reference_metadata"] = {"10.1/x": "title only"}
        proc, result, _ = execute(root / "wrong_nested_shapes", case)
        record("wrong_nested_shapes_no_crash", proc.returncode in (0, 3, 4, 5) and result.get("case_id") == "compliance-clean-smoke" and "Traceback" not in proc.stderr, proc.stderr)

        case = dict(good)
        case["manuscript_text"] = None
        case["materials"] = [{"role": "manuscript", "path": "missing.pdf"}]
        proc, result, _ = execute(root / "unreadable_pdf", case)
        record("unreadable_pdf_no_fake_clean", proc.returncode == 5 and result.get("status") == "undetermined" and not result.get("compliance_matrix"), result)

        out = root / "idem"
        args = [sys.executable, "-B", "-I", str(SCRIPT), "--case", str(EXAMPLE), "--out", str(out)]
        first = subprocess.run(args, capture_output=True, text=True, encoding="utf-8")
        payloads_a = {name: (out / name).read_bytes() for name in ("result.json", "audit_report.md", "run_log.json")}
        second = subprocess.run(args, capture_output=True, text=True, encoding="utf-8")
        payloads_b = {name: (out / name).read_bytes() for name in payloads_a}
        record("idempotent_byte_exact_rerun", first.returncode == second.returncode == 0 and payloads_a == payloads_b)

        code = ("import importlib.util; p=importlib.util.spec_from_file_location('cold_compliance', r'" + str(SCRIPT) + "'); "
                "m=importlib.util.module_from_spec(p); p.loader.exec_module(m); print(m.C.SCHEMA_VERSION)")
        cold = subprocess.run([sys.executable, "-B", "-I", "-c", code], capture_output=True, text=True, encoding="utf-8")
        record("cold_import_isolated", cold.returncode == 0 and cold.stdout.strip() == "source-review/v1" and not cold.stderr, cold.stderr)

        # --- push85 probes: optional inputs degrade to notes --------------------
        (root / "opt").mkdir()
        (root / "opt" / "manual.json").write_text("{not json", encoding="utf-8")
        (root / "opt" / "registry.json").write_text('"just a string"', encoding="utf-8")
        (root / "opt" / "guideline.txt").write_text("   \n", encoding="utf-8")
        proc, result, _ = execute(root / "opt_case", good, ["--manual", str(root / "opt" / "manual.json"), "--registry", str(root / "opt" / "registry.json"),
                                                             "--task-md", str(root / "opt" / "missing_task.md"), "--guideline", str(root / "opt" / "guideline.txt")])
        notes = " | ".join(result.get("notes") or [])
        record("unreadable_optional_inputs_degrade_to_notes", proc.returncode == 0 and result.get("status") == "clean"
               and "manual findings file ignored" in notes and "registry file ignored" in notes and "task.md ignored" in notes and "empty file" in notes
               and "Traceback" not in proc.stderr, {"rc": proc.returncode, "notes": notes, "err": proc.stderr})

        (root / "opt" / "manual_list.json").write_text("[1, 2, 3]", encoding="utf-8")
        proc, result, _ = execute(root / "opt_case2", good, ["--manual", str(root / "opt" / "manual_list.json")])
        record("manual_file_not_an_object_is_ignored_with_warning", proc.returncode == 0 and (result.get("validation") or {}).get("status") == "manual_file_not_object"
               and any("not a JSON object" in w for w in (result.get("validation") or {}).get("warnings", [])), result.get("validation"))

        (root / "opt" / "manual_findings.json").write_text(json.dumps({"findings": ["a string", 42, None, {"quote": "x"}],
                                                                       "checklist_results": [{"status": "maybe"}]}), encoding="utf-8")
        proc, result, _ = execute(root / "opt_case3", good, ["--manual", str(root / "opt" / "manual_findings.json")])
        record("malformed_manual_entries_are_skipped_not_fatal", proc.returncode in (0, 3) and (result.get("validation") or {}).get("findings_added") == 1
               and (result.get("validation") or {}).get("quote_not_found") and "Traceback" not in proc.stderr, result.get("validation"))

        help_proc = subprocess.run([sys.executable, "-B", "-I", str(SCRIPT), "--help"], capture_output=True, text=True, encoding="utf-8")
        record("help_documents_every_flag", help_proc.returncode == 0 and all(flag in help_proc.stdout for flag in ("--manual", "--task-md", "--registry", "--guideline", "--material")), help_proc.stdout[:200])

        case = dict(good)
        case["output_contract"] = {"findings_summary": {}, "coverage_matrix": {}, "pending_items": [], "revision_suggestions": [], "evidence": {}, "nothing_like_it": None}
        proc, result, _ = execute(root / "heuristic_contract", case)
        record("unknown_contract_names_filled_or_honestly_null", proc.returncode == 0 and all(result.get(k) is not None for k in ("findings_summary", "coverage_matrix", "pending_items", "revision_suggestions", "evidence"))
               and result.get("nothing_like_it") is None and any("nothing_like_it" in x for x in result.get("limits", [])), result.get("contract_fill"))

        # --- push85 extra hostile probes: partial deliverables and nested manual shapes --
        missing_root = root / "missing_case_file"
        missing_out = missing_root / "out"
        miss_proc = subprocess.run([sys.executable, "-B", "-I", str(SCRIPT), "--case", str(missing_root / "case.json"), "--out", str(missing_out)],
                                   capture_output=True, text=True, encoding="utf-8")
        miss_result = json.loads((missing_out / "result.json").read_text(encoding="utf-8")) if (missing_out / "result.json").is_file() else {}
        record("missing_case_file_partial_result_and_review_report_written",
               miss_proc.returncode == 5 and miss_result.get("status") == "undetermined" and "case_id" in miss_result
               and (missing_out / "review_report.md").is_file() and (missing_out / "review_report.md").stat().st_size > 100
               and "Traceback" not in miss_proc.stderr, miss_result.get("status"))

        proc, result, out_dir = execute(root / "malformed_review_md", "{broken")
        record("refusal_path_also_writes_human_review_report",
               proc.returncode == 5 and (out_dir / "review_report.md").is_file()
               and (out_dir / "review_report.md").read_text(encoding="utf-8").startswith("# Academic compliance review report"), result.get("status"))

        (root / "opt" / "bad_task.md").write_bytes(b"\xff\xfe\x80invalid")
        proc, result, _ = execute(root / "bad_task_utf8", good, ["--task-md", str(root / "opt" / "bad_task.md")])
        record("non_utf8_task_md_flag_degrades_to_note_and_stays_clean",
               proc.returncode == 0 and result.get("status") == "clean"
               and "task.md ignored" in " | ".join(result.get("notes") or []) and "Traceback" not in proc.stderr, result.get("notes"))

        (root / "opt" / "manual_nonlist.json").write_text(json.dumps(
            {"findings": 7, "checklist_results": 123, "not_checked": "bad", "limits": "not a list"}), encoding="utf-8")
        proc, result, _ = execute(root / "manual_nonlist", good, ["--manual", str(root / "opt" / "manual_nonlist.json")])
        validation = result.get("validation") or {}
        record("non_list_manual_sections_degrade_without_refusing_clean_run",
               proc.returncode == 0 and result.get("status") == "clean" and validation.get("status") == "merged"
               and len(validation.get("warnings") or []) >= 4 and "Traceback" not in proc.stderr, validation)

        quote = good["manuscript_text"][40:160]
        (root / "opt" / "manual_badfields.json").write_text(json.dumps(
            {"findings": [{"rule": "agent.check", "quote": quote, "basis": "test basis", "suggestion": "test fix",
                           "location": 42, "basis_documents": "not a list", "category": {"bad": 1}}]}), encoding="utf-8")
        proc, result, out_dir = execute(root / "manual_badfields", good, ["--manual", str(root / "opt" / "manual_badfields.json")])
        added = [f for f in result.get("findings") or [] if f.get("rule") == "agent.check"]
        record("manual_location_and_documents_wrong_types_still_write_artifacts",
               proc.returncode in (0, 3) and result.get("status") != "undetermined" and len(added) == 1
               and isinstance(added[0].get("location"), str) and "42" in added[0]["location"]
               and added[0].get("basis_source", {}).get("documents") == []
               and (out_dir / "review_report.md").is_file() and "Traceback" not in proc.stderr, added[:1])

    passed = sum(r["passed"] for r in RESULTS)
    print(json.dumps({"suite": "compliance_hostile", "passed": passed, "total": len(RESULTS), "failed": len(RESULTS)-passed}, ensure_ascii=False))
    return 0 if passed == len(RESULTS) else 1


if __name__ == "__main__":
    raise SystemExit(main())
