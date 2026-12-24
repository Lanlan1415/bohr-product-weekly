#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""assemble_result.py -- build result.json for reading-07 (formula restore +
variable table + numeric recheck triple audit).

Code-over-inference: the agent writes /app/work/formulas.json (the restore
draft with balanced latex, quote-bound variable definitions and recheck
chains); this script re-runs the formula_check audit, locates every quote's
coordinates, mirrors every case output_contract field, and writes the honest
envelope.

Status semantics (受控范围):
  refused   case or all source text missing
  partial   audit errors remain, OR any not_available formula exists
            (the honest missing branch -- e.g. C02 snapshots carry no formula
            representations; the gap rides in uncertainty)
  success   all restored formulas balance, every symbol quote-bound, every
            recheck within tolerance

Usage:
  python3 assemble_result.py --case /input/case.json --input-root /input \
    --formulas /app/work/formulas.json \
    --source /app/work/paper.txt --source /input/artifacts/publisher-source.xml \
    [--formulas-source /input/artifacts/source-formulas.xml] \
    --work /app/work --output /app/output/result.json
Exit 0 whenever a result.json was written; exit 2 only when args/case are
unreadable.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from formula_check import audit_formulas, load_formulas
from note_check import Source, read_text

ENVELOPE = ("case_id", "status", "status_reason", "sources", "uncertainty",
            "change_records")
LIST_FIELDS = {"formulas", "evidence_ledger", "limitations", "sources",
               "uncertainty", "change_records"}


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8")


def case_id_of(case: dict[str, Any]) -> str:
    for key in ("case_id", "id", "caseId"):
        if case.get(key):
            return str(case[key])
    return "unknown"


def base_result(case_id: str, status: str, reason: str) -> dict[str, Any]:
    return {"case_id": case_id, "status": status, "status_reason": reason,
            "sources": [], "uncertainty": [], "change_records": [],
            "limits": []}


def default_for(spec: Any) -> Any:
    if isinstance(spec, str):
        low = spec.lower()
        if "list" in low or "array" in low:
            return []
        if "object" in low or "dict" in low or "map" in low:
            return {}
        if "number" in low or "int" in low or "float" in low:
            return None
        if "bool" in low:
            return False
        return ""
    if isinstance(spec, dict):
        return {}
    if isinstance(spec, list):
        return []
    return ""


def mirror_contract(result: dict[str, Any], case: dict[str, Any]) -> list[str]:
    raw = case.get("output_contract") if isinstance(case, dict) else None
    mirrored: list[str] = []

    def ensure(payload: dict[str, Any], spec: Any, top: bool) -> None:
        if isinstance(spec, list):
            for item in spec:
                if isinstance(item, str):
                    if item not in payload:
                        payload[item] = [] if item in LIST_FIELDS else default_for("string")
                        if top:
                            mirrored.append(item)
                else:
                    ensure(payload, item, top)
            return
        if not isinstance(spec, dict):
            return
        for key, sub in spec.items():
            if key in ("required", "fields", "lists", "optional", "notes"):
                ensure(payload, sub, top)
                continue
            if isinstance(sub, dict):
                existed = key in payload
                child = payload.setdefault(key, {})
                if isinstance(child, dict):
                    ensure(child, sub, False)
                if top and not existed:
                    mirrored.append(key)
            elif key not in payload:
                payload[key] = [] if key in LIST_FIELDS else (default_for(sub) if sub is not None else "")
                if top:
                    mirrored.append(key)

    if raw is not None:
        ensure(result, raw, True)
    return mirrored


def build(case, case_path, input_root, formulas_path, source_specs,
          formulas_source):
    roots = [case_path.parent, Path("/input")]
    if input_root:
        roots.append(Path(input_root))

    def resolve(p: str) -> Path | None:
        cand = Path(p)
        if cand.exists():
            return cand
        for root in roots:
            c2 = root / p
            if c2.exists():
                return c2
        return None

    sources, src_paths, problems = [], [], []
    for spec in [s for group in source_specs for s in group]:
        cand = resolve(spec)
        if cand is None:
            problems.append("source file missing: %s" % spec)
            continue
        sources.append(Source(str(cand.resolve()), read_text(cand)[0]))
        src_paths.append(str(cand.resolve()))

    formulas, formulas_error = [], None
    try:
        formulas = load_formulas(formulas_path)
    except (OSError, ValueError) as exc:
        formulas_error = str(exc)

    formulas_source_text = None
    fs_problem = None
    if formulas_source:
        fp = resolve(formulas_source)
        if fp is None:
            fs_problem = "--formulas-source not found: %s" % formulas_source
        else:
            formulas_source_text = read_text(fp)[0]

    if not sources:
        result = base_result(case_id_of(case), "refused",
                             "source text missing or unreadable: "
                             + "; ".join(problems))
        result["limits"] = ["no usable source text"]
        return result, "refused"
    if formulas_error is not None:
        result = base_result(case_id_of(case), "partial",
                             "formulas.json unreadable: %s" % formulas_error)
        result["limits"] = ["formulas draft missing"]
        return result, "partial"

    report = audit_formulas(formulas, sources, formulas_source_text)
    if fs_problem:
        report["warnings"].append(fs_problem)
    for problem in problems:
        report["warnings"].append(problem)

    hard = list(report["errors"])
    n_notavail = report["not_available"]
    if not formulas:
        status, reason = "partial", "formulas.json missing or empty"
    elif hard:
        status = "partial"
        reason = "%d audit error(s): %s" % (len(hard), "; ".join(hard[:3]))
    elif n_notavail:
        # 受控范围：缺失对象的推导/复算须报告 partial（诚实缺口，不冒充满分）
        status = "partial"
        reason = ("audit clean but %d formula(s) not_available in the source "
                  "snapshot -- honest missing branch recorded in uncertainty"
                  % n_notavail)
    else:
        status = "success"
        reason = ("all restored formulas pass MathML/LaTeX structural comparison "
                  "with quote-bound variables and rechecks within tolerance")
    if formulas_source_text is None and report["restored"]:
        reason += "; missing-branch guard: restored without --formulas-source is an error"

    result = base_result(case_id_of(case), status, reason)
    result.update({
        "formulas": formulas,
        "evidence_ledger": report["entries"],
        "formula_audit": {
            "formulas_total": report["formulas_total"],
            "restored": report["restored"],
            "not_available": report["not_available"],
            "vars_checked": report["vars_checked"],
            "rechecks": report["rechecks"],
            "quotes_checked": report["quotes_checked"],
            "structure_checks": report["structure_checks"],
            "structure_pass": report["structure_pass"],
            "structure_fail": report["structure_fail"],
            "structure_unknown": report["structure_unknown"],
            "errors": report["errors"],
            "warnings": report["warnings"],
            "missing_branch": formulas_source_text is None,
        },
        "limitations": [],
    })
    result["sources"] = [
        {"source_id": "P%d" % (i + 1), "path": p,
         "locator": "line/char via evidence_ledger"}
        for i, p in enumerate(src_paths)]
    if formulas_source:
        result["sources"].append({"source_id": "formulas-source",
                                  "path": formulas_source,
                                  "locator": "formula node ids"})
    for problem in report["errors"]:
        result["uncertainty"].append({"item": "formula-audit",
                                      "reason": problem, "needs_human": True})
    for problem in report["warnings"]:
        result["uncertainty"].append({"item": "formula-audit",
                                      "reason": problem, "needs_human": False})
    for entry in report["entries"]:
        if entry.get("status") == "not_available":
            result["uncertainty"].append({
                "item": entry["formula_id"],
                "reason": "not_available：%s（诚实缺口——不反推公式、未知不填 0）"
                          % entry.get("availability_note", ""),
                "needs_human": False})
    if status != "success":
        result["limits"] = [reason]
    result["change_records"].append({
        "id": "r07-1", "action": "trace",
        "before": "formula restore draft",
        "after": "%d formulas (%d restored / %d not_available), %d vars, %d "
                 "rechecks, %d quotes verified, %d audit errors"
                 % (report["formulas_total"], report["restored"],
                    report["not_available"], report["vars_checked"],
                    report["rechecks"], report["quotes_checked"],
                    len(report["errors"])),
        "reason": "an unbalanced latex, a MathML structure mismatch/unknown, an "
                  "unbound symbol or a recompute mismatch is a fabricated "
                  "formula claim",
    })
    return result, status


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Assemble result.json for the reading-07 formula deliverable.")
    parser.add_argument("--case", required=True)
    parser.add_argument("--input-root", default="/input")
    parser.add_argument("--formulas", default="/app/work/formulas.json")
    parser.add_argument("--source", action="append", nargs="+", default=[],
                        metavar="PATH")
    parser.add_argument("--formulas-source", dest="formulas_source", default="")
    parser.add_argument("--work", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    case_path = Path(args.case)
    if not case_path.exists():
        sys.stderr.write("[assemble_result] case not found: %s\n" % case_path)
        return 2
    try:
        case = load_json(case_path)
    except (json.JSONDecodeError, OSError) as e:
        sys.stderr.write("[assemble_result] case unreadable: %s\n" % e)
        return 2
    result, status = build(case, case_path, args.input_root,
                           Path(args.formulas), args.source,
                           args.formulas_source)
    mirrored = mirror_contract(result, case)
    if mirrored:
        result["change_records"].append({
            "id": "r07-2", "action": "mirror",
            "before": "case output_contract",
            "after": "filled missing fields: " + ", ".join(mirrored),
            "reason": "the result must carry every output_contract field",
        })
    Path(args.work).mkdir(parents=True, exist_ok=True)
    write_json(Path(args.output), result)
    print("status=%s formulas=%d restored=%d not_available=%d vars=%d "
          "rechecks=%d quotes=%d errors=%d mirrored=%d"
          % (status, len(result["formulas"]),
             result["formula_audit"]["restored"],
             result["formula_audit"]["not_available"],
             result["formula_audit"]["vars_checked"],
             result["formula_audit"]["rechecks"],
             result["formula_audit"]["quotes_checked"],
             len(result["formula_audit"]["errors"]), len(mirrored)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
