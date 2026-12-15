#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""assemble_result.py -- build result.json for reading-06 (claim decomposition
+ 4-level verdict audit).

Code-over-inference: the agent writes /app/work/claims.json (the decomposition
draft with verbatim quotes and per-subclaim verdicts); this script re-runs the
verdict_check audit (quote verification + stance guard + coverage), locates
every quote's coordinates, mirrors every case output_contract field, and
writes the honest envelope.

Status semantics:
  refused   no source text or claims-to-verify unreadable
  partial   audit errors remain, or claims.json missing/empty
  success   all subclaims quote-verified and stance-consistent;
            insufficient_evidence findings and recorded conflicts are honest
            complete answers -- they ride in uncertainty, not in status.

Usage:
  python3 assemble_result.py --case /input/case.json --input-root /input \
    --claims /app/work/claims.json \
    --input-claims /input/claims-to-verify.json \
    --source S1=/app/work/a.txt --source S2=/app/work/b.txt \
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

from note_check import Source, read_text
from verdict_check import audit_claims, load_claims, load_input_claims

ENVELOPE = ("case_id", "status", "status_reason", "sources", "uncertainty",
            "change_records")
LIST_FIELDS = {"claims", "evidence_ledger", "limitations", "sources",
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


def parse_sources(specs, roots):
    """specs: list of 'ID=PATH' or bare PATH -> ({id: Source}, {id: path}, problems)"""
    texts, paths, problems = {}, {}, []
    for spec in specs:
        if "=" in spec:
            sid, p = spec.split("=", 1)
        else:
            sid, p = None, spec
        cand = Path(p)
        if not cand.exists():
            for root in roots:
                c2 = root / spec if "=" not in spec else root / p
                if c2.exists():
                    cand = c2
                    break
        if not cand.exists():
            problems.append("source file missing: %s" % p)
            continue
        if sid is None:
            sid = "S%d" % (len(texts) + 1)
        if sid in texts:
            problems.append("duplicate source id: %s" % sid)
            continue
        texts[sid] = Source(str(cand.resolve()), read_text(cand)[0])
        paths[sid] = str(cand.resolve())
    return texts, paths, problems


def build(case, case_path, input_root, claims_path, input_claims_path,
          source_specs):
    roots = [case_path.parent, Path("/input")]
    if input_root:
        roots.append(Path(input_root))
    src_texts, src_paths, problems = parse_sources(source_specs, roots)

    claims, claims_error = [], None
    try:
        claims = load_claims(claims_path)
    except (OSError, ValueError) as exc:
        claims_error = str(exc)
    input_claims, input_error = [], None
    if input_claims_path and Path(input_claims_path).exists():
        try:
            input_claims = load_input_claims(Path(input_claims_path))
        except (OSError, ValueError) as exc:
            input_error = str(exc)

    if problems and not src_texts:
        result = base_result(case_id_of(case), "refused",
                             "source text missing or unreadable: "
                             + "; ".join(problems))
        result["limits"] = ["no usable source text"]
        return result, "refused"
    if claims_error is not None:
        result = base_result(case_id_of(case), "partial",
                             "claims.json unreadable: %s" % claims_error)
        result["limits"] = ["claims draft missing"]
        return result, "partial"

    report = audit_claims(input_claims, claims, src_texts)
    if input_error:
        report["warnings"].append("claims-to-verify unreadable (%s) -- "
                                  "coverage check skipped" % input_error)
    for problem in problems:
        report["warnings"].append(problem)

    hard = list(report["errors"])
    n_insuff = len(report["insufficient"])
    n_conflicts = len(report["conflicts"])
    if not claims:
        status, reason = "partial", "claims.json missing or empty"
    elif hard:
        status = "partial"
        reason = "%d audit error(s): %s" % (len(hard), "; ".join(hard[:3]))
    else:
        status = "success"
        reason = ("all subclaims quote-verified with stance-consistent "
                  "verdicts; %d insufficient_evidence finding(s), %d "
                  "recorded conflict(s)" % (n_insuff, n_conflicts)
                  if (n_insuff or n_conflicts) else
                  "all subclaims quote-verified with stance-consistent verdicts")

    vc = report["verdict_counts"]
    result = base_result(case_id_of(case), status, reason)
    result.update({
        "claims": claims,
        "evidence_ledger": report["entries"],
        "verdict_audit": {
            "claims_total": report["claims_total"],
            "subclaims_total": report["subclaims_total"],
            "quotes_checked": report["quotes_checked"],
            "verdict_counts": vc,
            "errors": report["errors"],
            "warnings": report["warnings"],
            "coverage_checked": bool(input_claims),
        },
        "limitations": [],
    })
    result["sources"] = [
        {"source_id": sid, "path": src_paths[sid],
         "locator": "line/char via evidence_ledger"} for sid in src_paths]
    for problem in report["errors"]:
        result["uncertainty"].append({"item": "verdict-audit",
                                      "reason": problem, "needs_human": True})
    for problem in report["warnings"]:
        result["uncertainty"].append({"item": "verdict-audit",
                                      "reason": problem, "needs_human": False})
    for sub_id in report["insufficient"]:
        result["uncertainty"].append({
            "item": sub_id,
            "reason": "insufficient_evidence：源材料未提供可判定证据（诚实缺口，"
                      "非缺陷）；search_note 见 claims", "needs_human": False})
    for cf in report["conflicts"]:
        result["uncertainty"].append({
            "item": cf["sub_id"],
            "reason": "conflict recorded: 源 %s 与判定源并列（限定判定见 claims）"
                      % cf["source_id"], "needs_human": False})
    if status != "success":
        result["limits"] = [reason]
    result["change_records"].append({
        "id": "r06-1", "action": "trace",
        "before": "decomposition draft",
        "after": "%d claims, %d subclaims, %d quotes verified, %d audit errors"
                 % (report["claims_total"], report["subclaims_total"],
                    report["quotes_checked"], len(report["errors"])),
        "reason": "a verdict without a verbatim quote or against the quoted "
                  "sentence's stance words is a fabricated judgment",
    })
    return result, status


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Assemble result.json for reading-06 verdict deliverable.")
    parser.add_argument("--case", required=True)
    parser.add_argument("--input-root", default="/input")
    parser.add_argument("--claims", default="/app/work/claims.json")
    parser.add_argument("--input-claims", default="")
    parser.add_argument("--source", action="append", nargs="+", default=[],
                        metavar="ID=PATH")
    parser.add_argument("--work", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    args.source = [s for group in args.source for s in group]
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
                           Path(args.claims), args.input_claims, args.source)
    mirrored = mirror_contract(result, case)
    if mirrored:
        result["change_records"].append({
            "id": "r06-2", "action": "mirror",
            "before": "case output_contract",
            "after": "filled missing fields: " + ", ".join(mirrored),
            "reason": "the result must carry every output_contract field",
        })
    Path(args.work).mkdir(parents=True, exist_ok=True)
    write_json(Path(args.output), result)
    print("status=%s claims=%d subclaims=%d quotes=%d errors=%d mirrored=%d"
          % (status, len(result["claims"]),
             result["verdict_audit"]["subclaims_total"],
             result["verdict_audit"]["quotes_checked"],
             len(result["verdict_audit"]["errors"]), len(mirrored)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
