"""Harbor fast-path CLI for frozen-reference coverage and miss analysis.

Standard platform run (one command produces all deliverables):
  python -B -X utf8 /skills/weekly-skill/scripts/coverage_cli.py --case /input/case.json --out /app/output

Optional second pass with small human/semantic overlay (never required for partial):
  python -B -X utf8 /skills/weekly-skill/scripts/coverage_cli.py --case /input/case.json --out /app/output --manual /app/work/manual.json

Exit 0 clean, 3 review/partial-review deliverable, 4 case-not-object (or internal arithmetic blocked), 5 unreadable/undetermined.
Every expected failure writes result.json AND coverage_report.md without a traceback,
preserving case_id and all output_contract fields. No network calls are made.
"""
from __future__ import annotations

import argparse
import copy
import json
import sys
sys.dont_write_bytecode = True
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import case_common as C  # noqa: E402
import case_intake as I  # noqa: E402
import coverage as engine  # noqa: E402
from report_render import render_coverage_report  # noqa: E402
from verify_coverage import verify  # noqa: E402

ALLOWED_SECTION_EXACT = {"", "coverage", "search-coverage", "search_coverage", "coverage_analysis",
                         "检索覆盖率与遗漏分析", "ir", "search", "retrieval"}
ALLOWED_SECTION_TOKENS = ("coverage", "search", "retriev", "literature", "覆盖", "检索", "漏检", "文献检索")


def _section_allowed(section: Any) -> bool:
    if section is None:
        return True
    if not isinstance(section, str):
        return False
    s = section.strip().casefold()
    if s in ALLOWED_SECTION_EXACT:
        return True
    if s.startswith(("non-", "non_", "not-", "other", "unknown")):
        return False
    return any(tok in s for tok in ALLOWED_SECTION_TOKENS)


def _write_deliverables(out: Path, result: dict[str, Any]) -> None:
    out.mkdir(parents=True, exist_ok=True)
    result["artifacts"] = {
        "structured_result": "result.json",
        "human_report": "coverage_report.md",
        "hit_matrix_jsonl": "coverage_matrix.jsonl",
        "supplementary_search": "supplementary_search.json",
        "search_protocol": "search_protocol.json",
        "miss_classification": "miss_classification.json",
        "reference_freeze": "reference_freeze.json",
    }
    C.write_json(out / "result.json", result)
    C.write_jsonl(out / "coverage_matrix.jsonl", result.get("coverage_matrix") or [])
    C.write_json(out / "supplementary_search.json", result.get("supplementary_search") or {})
    C.write_json(out / "search_protocol.json", {
        "sources_and_queries": result.get("sources", []),
        "search_protocol": result.get("search_protocol") or {},
        "reference_freeze": result.get("reference_freeze") or {},
        "scope": "supplied finite local snapshot only; no live remote search was performed",
    })
    C.write_json(out / "miss_classification.json", result.get("miss_classification") or {})
    rf_standalone = dict(result.get("reference_freeze") or {})
    rf_standalone["frozen_reference_records"] = result.get("frozen_reference_set") or []
    C.write_json(out / "reference_freeze.json", rf_standalone)
    C.write_text(out / "coverage_report.md", render_coverage_report(result))
    # Byte-stable human alias commonly used by reviewers (identical content).
    C.write_text(out / "review_report.md", render_coverage_report(result))


def _refuse(out: Path, case: Any, rule: str, message: str) -> dict[str, Any]:
    result = C.refusal_result(case, rule, message, "coverage", engine.SCHEMA_VERSION)
    result["coverage_matrix"] = []
    result["coverage_metrics"] = {"reference_total_after_internal_dedup": 0, "covered_references": 0,
                                  "missed_references": 0, "unmatched_references": 0, "awaiting_adjudication": 0,
                                  "known_set_recall": None, "known_set_miss_rate": None,
                                  "candidate_precision": None, "absolute_coverage": None,
                                  "scope": "undetermined_no_analysis"}
    result["missed_references"] = []
    result["supplementary_search"] = {"before": {}, "after": {}, "marginal_gain": None, "newly_covered_ref_ids": []}
    result["candidate_set"] = []
    result["sources"] = []
    result["change_records"] = []
    result["evidence_ledger"] = []
    result["checklist_coverage"] = []
    result["status"] = "undetermined"
    C.complete_contract(result, case if isinstance(case, dict) else {}, "coverage")
    result["运行状态"] = "undetermined"
    result["状态说明"]["运行状态"] = "undetermined"
    order = ["schema_version", "case_id", "status", "运行状态", "summary", "refusal", "limits", "检索结果", "证据记录", "状态说明"]
    ordered = {k: result[k] for k in order if k in result}
    for k, v in result.items():
        if k not in ordered:
            ordered[k] = v
    _write_deliverables(out, ordered)
    return ordered


def _load_manual_overlay(path_text: str | None) -> tuple[dict[str, Any], list[str]]:
    """Validate optional manual overlay; wrong shapes become deterministic warnings, never crashes."""
    overlay: dict[str, Any] = {
        "adjudications": [], "synonyms_merge": {}, "labels": None, "labels_complete": None,
        "extra_refs": [], "extra_docs": [], "notes": None, "applied": False,
    }
    warnings: list[str] = []
    if not path_text:
        return overlay, warnings
    p = Path(path_text)
    try:
        raw_text = p.read_text(encoding="utf-8-sig")
        if p.suffix.lower() == ".jsonl":
            raw = []
            bad_lines = 0
            for line in raw_text.splitlines():
                if line.strip():
                    try:
                        raw.append(json.loads(line))
                    except json.JSONDecodeError:
                        bad_lines += 1
            if bad_lines:
                warnings.append(f"manual overlay: {bad_lines} invalid JSONL line(s) ignored")
            raw = {"manual_adjudications": raw}
        else:
            raw = json.loads(raw_text)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        warnings.append(f"manual overlay ignored (unreadable/invalid JSON): {type(exc).__name__}")
        return overlay, warnings
    if isinstance(raw, list):
        raw = {"manual_adjudications": raw}
    if not isinstance(raw, dict):
        warnings.append("manual overlay ignored: top-level JSON is neither object nor list")
        return overlay, warnings

    adj = raw.get("manual_adjudications", raw.get("adjudications", []))
    if adj is not None:
        if not isinstance(adj, list):
            warnings.append("manual overlay field 'manual_adjudications' ignored: expected list")
        else:
            bad = 0
            for item in adj:
                if not isinstance(item, dict):
                    bad += 1
                    continue
                rid = C.as_text(C.first(item, "ref_id", "reference_id", "known_id")).strip()
                dec = C.as_text(C.first(item, "decision", "verdict", "status")).strip().lower()
                if not rid or not dec:
                    bad += 1
                    continue
                clean_item = dict(item)
                clean_item["ref_id"] = rid
                clean_item["decision"] = dec
                overlay["adjudications"].append(clean_item)
            if bad:
                warnings.append(f"manual overlay: {bad} invalid adjudication item(s) missing ref_id/decision ignored")

    for sk in ("synonyms", "term_synonyms"):
        sv = raw.get(sk)
        if isinstance(sv, dict):
            overlay["synonyms_merge"].update(sv)
        elif sv is not None:
            warnings.append(f"manual overlay field '{sk}' ignored: expected object mapping")

    lbl = C.first(raw, "candidate_relevance_judgements", "relevance_judgements")
    if lbl is not None:
        if isinstance(lbl, (list, dict)):
            overlay["labels"] = lbl
        else:
            warnings.append("manual overlay relevance judgements ignored: expected list or object")
    if isinstance(raw.get("candidate_labels_complete"), bool):
        overlay["labels_complete"] = raw["candidate_labels_complete"]

    for rk, dst in (("extra_reference_items", "extra_refs"), ("extra_references", "extra_refs"),
                    ("extra_candidate_items", "extra_docs"), ("extra_documents", "extra_docs")):
        val = raw.get(rk)
        if val is None:
            continue
        if isinstance(val, list):
            good = [x for x in val if isinstance(x, dict)]
            if len(good) != len(val):
                warnings.append(f"manual overlay field '{rk}': {len(val) - len(good)} non-object item(s) ignored")
            overlay[dst].extend(good)
        else:
            warnings.append(f"manual overlay field '{rk}' ignored: expected list")
    notes = C.first(raw, "notes", "review_notes")
    if isinstance(notes, (list, dict, str)):
        overlay["notes"] = notes
    overlay["applied"] = True
    return overlay, warnings


def run_case(case: dict[str, Any], case_dir: Path, out: Path,
             task_text: str = "", manual_overlay: dict[str, Any] | None = None,
             extra_limits: list[str] | None = None) -> dict[str, Any]:
    spec_base = C.merged_spec(case)
    spec_a = copy.deepcopy(spec_base)
    spec_a["_task_md_text"] = task_text or ""
    mo = manual_overlay or {}
    if mo.get("adjudications"):
        existing = C.first(spec_a, "manual_adjudications") or []
        if not isinstance(existing, list):
            existing = []
        spec_a["manual_adjudications"] = list(existing) + list(mo["adjudications"])
    if mo.get("synonyms_merge"):
        syn = dict(spec_a.get("synonyms") or {}) if isinstance(spec_a.get("synonyms"), dict) else {}
        syn.update(mo["synonyms_merge"])
        spec_a["synonyms"] = syn
    if mo.get("labels") is not None:
        spec_a["candidate_relevance_judgements"] = mo["labels"]
    if mo.get("labels_complete") is not None:
        spec_a["candidate_labels_complete"] = mo["labels_complete"]
    if mo.get("extra_refs"):
        spec_a["_extra_reference_items"] = mo["extra_refs"]
    if mo.get("extra_docs"):
        spec_a["_extra_candidate_items"] = mo["extra_docs"]

    result = engine.analyze(spec_a, case_dir)
    for note in extra_limits or []:
        if note not in result["limits"]:
            result["limits"].append(note)
    if mo.get("notes") is not None:
        result["manual_notes"] = {"origin": "caller_manual_overlay_unverified_text",
                                  "note": "调用方补充文字说明（未自动作为已核验证据提升命中状态）",
                                  "content": mo["notes"]}
    if mo.get("applied"):
        result.setdefault("change_records", []).append({
            "operation": "apply_manual_overlay",
            "adjudications_merged": len(mo.get("adjudications") or []),
            "extra_references": len(mo.get("extra_refs") or []),
            "extra_candidates": len(mo.get("extra_docs") or []),
        })

    # Populate Chinese three sections & evidence ledger first so contract aliases are complete.
    engine.attach_rubric(result)
    result = C.complete_contract(result, case, "coverage", aliases=engine.contract_aliases(result))

    # Independent arithmetic verification on delivered values.
    arith = verify(result)
    result["arithmetic_recompute"] = arith
    if not arith.get("valid"):
        result["status"] = "blocked"
        result.setdefault("findings", []).append({
            "rule": "coverage.arithmetic_mismatch", "severity": "high",
            "finding_type": "insufficient_evidence", "finding_type_zh": "证据不足",
            "message": "delivered coverage arithmetic failed independent recomputation",
            "errors": arith.get("errors", []), "affects_status": True,
            "ref_ids": [], "recommendation": "核对冻结分母、逐篇矩阵与补检前后集合后重新生成结果",
        })
        engine._sort_and_id_findings(result)

    # Re-attach Chinese sections, status mirrors and summary AFTER final status is known.
    engine.attach_rubric(result)
    engine.attach_summary(result)
    _write_deliverables(out, result)
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="search-coverage", description=__doc__)
    parser.add_argument("--case", "--spec", dest="case", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--work", default=None, help="optional work directory (deliverables always go to --out)")
    parser.add_argument("--task-md", default=None, help="optional explicit task.md path (auto-detected beside case.json otherwise)")
    parser.add_argument("--manual", default=None, help="optional small JSON/JSONL overlay (adjudications/synonyms/labels); invalid shapes degrade to limits")
    args = parser.parse_args(argv)
    out = Path(args.out)
    case: Any = {}
    try:
        try:
            case_path = Path(args.case)
            case = json.loads(case_path.read_text(encoding="utf-8-sig"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            _refuse(out, {}, "coverage.case_unreadable", f"case file not readable: {exc}")
            return 5
        if not isinstance(case, dict):
            _refuse(out, {}, "coverage.case_not_object", "case.json must be a JSON object")
            return 4
        if not _section_allowed(case.get("section")):
            _refuse(out, case, "coverage.unknown_section", f"unknown section '{case.get('section')}'")
            return 5

        if args.work:
            try:
                Path(args.work).mkdir(parents=True, exist_ok=True)
            except OSError:
                pass

        # Save honest early partial deliverables immediately (all core fields pre-populated so contract completion never nulls them).
        partial = {
            "schema_version": engine.SCHEMA_VERSION, "status": "undetermined",
            "coverage_matrix": [], "missed_references": [], "candidate_set": [], "ranking_and_screening": [],
            "frozen_reference_set": [], "evidence_ledger": [], "checklist_coverage": [], "findings": [],
            "sources": [], "omissions": [], "change_records": [],
            "reference_freeze": {}, "search_protocol": {}, "miss_classification": {}, "independent_recompute": {},
            "coverage_metrics": {"reference_total_after_internal_dedup": 0, "covered_references": 0,
                                 "missed_references": 0, "unmatched_references": 0, "awaiting_adjudication": 0,
                                 "known_set_recall": None, "known_set_miss_rate": None, "candidate_precision": None,
                                 "absolute_coverage": None},
            "supplementary_search": {"before": {}, "after": {}, "marginal_gain": 0, "newly_covered_ref_ids": [],
                                     "supplementary_rounds": [], "basis": "partial_in_progress"},
            "limits": ["partial deliverable written right after reading case.json; replaced on completion"],
            "uncertainty": ["Coverage analysis was still running when this partial snapshot was saved."],
        }
        engine.attach_rubric(partial)
        C.complete_contract(partial, case, "coverage", aliases=engine.contract_aliases(partial))
        partial["status"] = "undetermined"
        engine.attach_rubric(partial)
        engine.attach_summary(partial)
        partial["summary"]["覆盖状态"] = "partial_in_progress"
        partial["summary"]["结论概述"] = "已读取 case.json，正在执行参考集冻结与逐篇覆盖分析；此为先行落盘的诚实 partial 快照。"
        _write_deliverables(out, partial)

        task_text, _task_path, task_warn = I.read_task_md(Path(args.case), args.task_md)
        mo, manual_warnings = _load_manual_overlay(args.manual)
        extra_limits = list(manual_warnings)
        if task_warn:
            extra_limits.append(task_warn)

        result = run_case(case, Path(args.case).resolve().parent, out,
                          task_text=task_text, manual_overlay=mo, extra_limits=extra_limits)
        # attach_summary ran before extra limits could affect status? status only depends on findings; keep summary fresh.
        engine.attach_summary(result)
        C.write_json(out / "result.json", result)
        metrics = result["coverage_metrics"]
        print(json.dumps({"status": result["status"], "case_id": result.get("case_id"),
                          "recall": metrics["known_set_recall"],
                          "covered": metrics["covered_references"],
                          "reference_total": metrics["reference_total_after_internal_dedup"],
                          "marginal_gain": result["supplementary_search"]["marginal_gain"],
                          "verify_ok": (result.get("arithmetic_recompute") or {}).get("valid"),
                          "checklist": (result.get("summary") or {}).get("checklist_counts"),
                          "report": "coverage_report.md"}, ensure_ascii=False))
        return {"clean": 0, "review": 3, "blocked": 4, "undetermined": 5}.get(result["status"], 5)
    except C.MaterialError as exc:
        _refuse(out, case, exc.rule, str(exc))
        return exc.exit_code
    except Exception as exc:  # The formal boundary must never leak a traceback.
        try:
            _refuse(out, case, "coverage.internal_error", f"{type(exc).__name__}: {exc}")
        except Exception:
            try:
                out.mkdir(parents=True, exist_ok=True)
                C.write_json(out / "result.json", {"case_id": (case or {}).get("case_id") if isinstance(case, dict) else None,
                                                   "status": "undetermined", "limits": ["internal error while writing deliverables"]})
            except Exception:
                pass
        return 5


if __name__ == "__main__":
    raise SystemExit(main())
