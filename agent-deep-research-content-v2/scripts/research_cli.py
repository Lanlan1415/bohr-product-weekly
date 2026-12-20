"""Deep research CLI: offline, deterministic, source-bound, resumable artifacts.

python -I -X utf8 scripts/research_cli.py --case /input/case.json --out /app/output
python -I -X utf8 scripts/research_cli.py --task /input/task.md --case /input/case.json --out /app/output

Exit codes: 0 clean, 3 review, 4 blocked input shape, 5 undetermined/internal.
Expected scientific failures produce structured artifacts and no traceback.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import retrieval_common as C  # noqa: E402
import research_engine as E  # noqa: E402


def _json_cell(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")) if isinstance(value, (dict, list)) else value


def write_outputs(out: Path, result: dict) -> None:
    out.mkdir(parents=True, exist_ok=True)
    C.write_json(out / "evidence_matrix.json", result.get("evidence_matrix", []))
    evidence_fields = ["evidence_id", "source_id", "record_id", "work_id", "field", "start", "end", "quote",
                       "term", "role", "subquestion_ids", "query_ids", "title", "doi", "year",
                       "relevance_normalized", "offset_basis", "locator", "status"]
    C.write_csv(out / "evidence_matrix.csv", result.get("evidence_matrix", []), evidence_fields)
    C.write_csv(out / "screening_decisions.csv", result.get("screening_decisions", []),
                ["decision_id", "work_id", "record_id", "subquestion_id", "decision", "included", "reason",
                 "criteria_evaluation", "missing_metadata", "access_blocked", "method"])
    C.write_json(out / "query_log.json", result.get("query_log", []))
    run_log = {"schema_version": E.SCHEMA_VERSION, "case_id": result.get("case_id"),
               "run_status": result.get("run_status"), "status": result.get("status"),
               "tool_calls": result.get("tool_calls", []), "search_plan": result.get("search_plan", {}),
               "state": result.get("state说明", {}), "limits": result.get("limits", []),
               "recovery": {"rerun": "same --case/--task and --out", "idempotence": "overwrites known artifacts atomically; unrelated files retained",
                            "partial_result": "partial checkpoints are written before material parsing and after each subquestion"}}
    C.write_json(out / "run_log.json", run_log)
    C.write_json(out / "change_records.json", result.get("change_records", []))
    (out / "research_report.md").write_text(E.report_markdown(result), encoding="utf-8")
    # result.json itself is excluded from hashes to avoid a self-referential digest.
    artifacts = []
    for name in result.get("deliverables", ["result.json"]):
        if name == "result.json":
            continue
        path = out / name
        if path.is_file():
            artifacts.append({"path": name, "bytes": path.stat().st_size,
                              "sha256": hashlib.sha256(path.read_bytes()).hexdigest()})
    result["artifacts"] = artifacts
    C.write_json(out / "result.json", result)


def _atomic_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(C.dumps(value), encoding="utf-8")
    temp.replace(path)


def failure_result(case, rule: str, message: str, exit_code: int) -> dict:
    if exit_code == 4:
        result = E.empty_result(case or {}, "blocked")
        result["status"] = "blocked"
    else:
        # Missing/unreadable/unreadable-format materials are operational
        # blockage, not an unknown scientific result.
        if rule.startswith("retrieval.material_") or rule == "retrieval.no_documents":
            exit_code = 4
            result = E.empty_result(case or {}, "blocked")
            result["status"] = "blocked"
        else:
            result = C.refusal_result(case, rule, message)
            result["schema_version"] = E.SCHEMA_VERSION
            result["run_status"] = "undetermined"
            for key, value in E.empty_result(case or {}, "undetermined").items():
                result.setdefault(key, value)
            result["deliverables"] = ["result.json", "evidence_matrix.csv", "evidence_matrix.json",
                                      "screening_decisions.csv", "query_log.json", "run_log.json",
                                      "research_report.md", "change_records.json"]
    result["run_status"] = "blocked" if exit_code == 4 else "undetermined"
    result["state说明"] = {"运行状态": result["run_status"], "失败": {"rule": rule, "message": str(message)[:1000]},
                           "恢复路径": "correct input/material access and rerun the same command; partial result is retained"}
    result.setdefault("refusal", {"rule": rule, "message": str(message)[:1000]})
    result.setdefault("findings", []).append({"rule": rule, "severity": "high" if exit_code == 4 else "medium",
                                              "message": str(message)[:1000]})
    result.setdefault("limits", []).append("Run did not complete; no scientific conclusion was inferred from the failure.")
    result.setdefault("change_records", []).append({"operation": "failure", "rule": rule, "message": str(message)[:1000]})
    return C.complete_contract(result, C.merged_spec(case) if isinstance(case, dict) else {}, case or {})


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="deep-research", description=__doc__)
    parser.add_argument("--case", "--spec", dest="case")
    parser.add_argument("--task", help="task.md background; never treated as an answer or research evidence")
    parser.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    if not args.case and not args.task:
        parser.error("--case or --task is required")
    out = Path(args.out)
    case, case_path, result = None, None, None
    exit_code = 5
    try:
        if args.task:
            task_path = Path(args.task)
            try:
                background = task_path.read_text(encoding="utf-8-sig")
            except (OSError, UnicodeDecodeError) as exc:
                raise C.RetrievalError("research.task_unreadable", f"task.md is not readable UTF-8: {exc}", 4) from exc
            # Background is deliberately not parsed into answers or search terms.
            if not background.strip():
                raise C.RetrievalError("research.task_empty", "task.md is empty", 4)
        if args.case:
            case_path = Path(args.case)
            case = C.load_case(case_path)
            initial = E.empty_result(case)
            initial["research_question"] = C.research_question_text(C.merged_spec(case)) or None
            initial["task_background"] = {"path": str(args.task), "usage": "background_only_not_evidence"} if args.task else None
            initial = C.complete_contract(initial, C.merged_spec(case), case)
            _atomic_json(out / "result.json", initial)
            write_outputs(out, initial)
        else:
            raise C.RetrievalError("research.case_required_with_task",
                                   "--task supplies background only; --case is required for research question/materials/contract", 4)
        base_dir = case_path.resolve().parent
        def checkpoint(partial):
            partial = C.complete_contract(partial, C.merged_spec(case), case)
            _atomic_json(out / "result.json", partial)
        result = E.build_result(case, base_dir, checkpoint=checkpoint)
        write_outputs(out, result)
        exit_code = C.EXIT.get(result.get("status"), 5)
    except C.RetrievalError as exc:
        result = failure_result(case, exc.rule, str(exc), exc.exit_code)
        write_outputs(out, result)
        exit_code = 4 if result.get("status") == "blocked" else exc.exit_code
    except Exception as exc:
        # Expected operational failures are structured; deliberately no traceback.
        result = failure_result(case, "research.internal_error", f"{type(exc).__name__}: {exc}", 5)
        write_outputs(out, result)
        exit_code = 5
    print(json.dumps({"status": result.get("status"), "run_status": result.get("run_status"),
                      "case_id": result.get("case_id"), "evidence": len(result.get("evidence_matrix", [])),
                      "conclusions": len(result.get("conclusions", [])), "exit_code": exit_code,
                      "wrote": str(out / "result.json")}, ensure_ascii=False))
    return exit_code


def _fallback_out() -> Path:
    for i, token in enumerate(sys.argv):
        if token == "--out" and i + 1 < len(sys.argv):
            return Path(sys.argv[i + 1])
        if token.startswith("--out="):
            return Path(token.split("=", 1)[1])
    return Path.cwd() / "output"


def _entrypoint() -> int:
    try:
        return main()
    except SystemExit:
        raise
    except Exception as exc:
        # Includes artifact-permission/disk failures after the main handler.
        result = failure_result(None, "research.output_or_entrypoint_error",
                                f"{type(exc).__name__}: {exc}", 5)
        try:
            write_outputs(_fallback_out(), result)
        except Exception:
            pass
        print(json.dumps({"status": "undetermined", "run_status": "undetermined", "case_id": None,
                          "evidence": 0, "conclusions": 0, "exit_code": 5,
                          "error": "research.output_or_entrypoint_error"}, ensure_ascii=False))
        return 5


if __name__ == "__main__":
    raise SystemExit(_entrypoint())
