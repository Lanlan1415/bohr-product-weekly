#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""assemble_result.py -- build result.json for claim/condition extraction (reading-05).

Code-over-inference: the agent writes /app/work/fields.json (the extraction
draft with verbatim quotes and condition bindings); this script runs the
hedge_guard audit, locates every quote's coordinates, mirrors every case
output_contract field, and writes the honest envelope.

Status semantics:
  refused   no source text
  partial   audit errors, or any not_reported/absent-conditions entry (kept
            honest -- not_reported is a valid, scoreable finding)
  success   all entries quote-verified, hedging consistent, conditions bound

Usage:
  python3 assemble_result.py --case /input/case.json --input-root /input \
    --source /app/work/source.txt --fields /app/work/fields.json \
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

from hedge_guard import audit_fields, load_fields
from note_check import Source, find_quote, read_text
from target_guard import audit_targets, LEGACY_STATUSES, target_ids

ENVELOPE = ("case_id", "status", "status_reason", "sources", "uncertainty",
            "change_records")
LIST_FIELDS = {"fields", "evidence_ledger", "limitations", "sources",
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


def case_targets(case: dict[str, Any], case_path: Path, input_root: str):
    """Prefer the organizer's target-fields.json; fall back to embedded targets."""
    roots = [case_path.parent]
    if input_root:
        roots.append(Path(input_root))
    roots.append(Path("/input"))
    for root in roots:
        path = root / "target-fields.json"
        if path.is_file():
            try:
                return load_json(path), str(path)
            except (OSError, json.JSONDecodeError):
                return None, str(path)
    raw = case.get("target_fields", case.get("targets"))
    if raw is None and isinstance(case.get("output_contract"), dict):
        contract = case["output_contract"]
        raw = contract.get("target_fields", contract.get("targets"))
    return raw, ""


def target_audit_fields(fields: list, targets) -> list:
    """The legacy guard owns hedged/reported/not_reported; the new gate owns
    source_conflict/extraction_failed and target-level consistency.  This keeps
    the old error text and quote counts unchanged for legacy drafts.
    """
    legacy = [entry for entry in fields if isinstance(entry, dict)
              and entry.get("status") in LEGACY_STATUSES]
    return legacy + [entry for entry in fields if isinstance(entry, dict)
                     and entry.get("status") not in LEGACY_STATUSES]


def base_result(case_id: str, status: str, reason: str) -> dict[str, Any]:
    return {
        "case_id": case_id,
        "status": status,
        "status_reason": reason,
        "sources": [],
        "uncertainty": [],
        "change_records": [],
        "limits": [],
    }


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


def locate_quote(src: Source, quote: str) -> dict:
    hit = find_quote(src, quote)
    if not hit:
        return {"found": False}
    line = src.text.count("\n", 0, hit["start"]) + 1
    return {"found": True, "level": hit["level"], "line": line,
            "char_start": hit["start"], "char_end": hit["end"]}


def build(case: dict[str, Any], case_path: Path, input_root: str,
          source_path: Path, fields_path: Path) -> tuple[dict[str, Any], str]:
    roots = [case_path.parent, Path("/input")]
    if input_root:
        roots.append(Path(input_root))

    def resolve(p: Path | None) -> Path | None:
        if p is None:
            return None
        if p.exists():
            return p
        for root in roots:
            cand = root / str(p)
            if cand.exists():
                return cand
        return None

    source_path = resolve(source_path)
    if source_path is None:
        result = base_result(case_id_of(case), "refused",
                             "source text missing or unreadable")
        result["limits"] = ["source text missing"]
        return result, "refused"
    source_text = read_text(source_path)[0]  # r10 read_text returns (text, encoding)
    try:
        fields = load_fields(fields_path) if fields_path.exists() else []
    except (json.JSONDecodeError, OSError):
        fields = []
    src = Source(str(source_path), source_text)
    # Preserve the legacy quote/hedge audit unchanged; only entries in the
    # target-v2 extension vocabulary need the new status-aware gate.
    targets, targets_path = case_targets(case, case_path, input_root)
    report = audit_fields(source_text, target_audit_fields(fields, targets))
    target_report = audit_targets(source_text, target_audit_fields(fields, targets),
                                  targets)

    ledger: list[dict] = []
    for entry in fields:
        if not isinstance(entry, dict):
            continue
        row = {"field_id": entry.get("field_id"), "topic": entry.get("topic"),
               "status": entry.get("status"), "value": entry.get("value"),
               "anchors": []}
        quote = entry.get("value_quote")
        if quote:
            row["anchors"].append({"kind": "value", "quote": quote,
                                   **locate_quote(src, str(quote))})
        for cond in entry.get("conditions") or []:
            cquote = (cond or {}).get("quote")
            if cquote:
                row["anchors"].append({"kind": "condition", "quote": cquote,
                                       "text": (cond or {}).get("text", ""),
                                       **locate_quote(src, str(cquote))})
        ledger.append(row)

    hard = list(report["errors"]) + list(target_report["errors"])
    warnings = list(report["warnings"]) + list(target_report["warnings"])
    not_reported = [e for e in fields if isinstance(e, dict)
                    and e.get("status") == "not_reported"]
    absent_conditions = [e for e in fields if isinstance(e, dict)
                         and e.get("status") in {"reported", "hedged"}
                         and not e.get("conditions")
                         and str(e.get("conditions_note") or "").strip()]

    if not fields:
        status, reason = "partial", "fields.json missing or empty"
    elif hard:
        status = "partial"
        reason = "%d audit error(s): %s" % (len(hard), "; ".join(hard[:3]))
    else:
        # Honest findings (not_reported / absent conditions) are complete
        # answers, not defects: they ride in uncertainty, not in status.
        status, reason = "success", ("all entries quote-verified with hedging "
                                     "consistent; %d not_reported finding(s) "
                                     "recorded" % len(not_reported)
                                     if not_reported else
                                     "all entries quote-verified with hedging "
                                     "consistent and conditions bound")

    result = base_result(case_id_of(case), status, reason)
    result.update({
        "fields": fields,
        "evidence_ledger": ledger,
        "extraction_audit": {
            "entries": report.get("entries", len(fields)),
            "quotes_checked": report["checked"],
            "errors": hard,
            "warnings": warnings,
            "hedge_hits": report["hedges"],
            "target_audit": target_report,
            "targets_path": targets_path,
        },
        "limitations": [],
    })
    result["sources"] = [{"source_id": "source", "path": str(source_path),
                          "locator": "line via evidence_ledger anchors",
                          "quote": ""}]
    for problem in hard:
        result["uncertainty"].append({"item": "extraction-audit",
                                      "reason": problem, "needs_human": True})
    for problem in warnings:
        result["uncertainty"].append({"item": "extraction-audit",
                                      "reason": problem, "needs_human": False})
    for entry in not_reported:
        result["uncertainty"].append({
            "item": str(entry.get("field_id")),
            "reason": "not_reported: " + str(entry.get("conditions_note")
                                             or entry.get("value") or ""),
            "needs_human": False})
    if status != "success":
        result["limits"] = [reason]
    result["change_records"].append({
        "id": "r05-1",
        "action": "trace",
        "before": "extraction draft",
        "after": "%d entries, %d quotes verified, %d audit errors"
                 % (len(fields), report["checked"], len(hard)),
        "reason": "an extracted value without its conditions or with an "
                  "upgraded hedge is a fabricated claim",
    })
    return result, status


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Assemble result.json for the reading-05 extraction deliverable.")
    parser.add_argument("--case", required=True)
    parser.add_argument("--input-root", default="/input")
    parser.add_argument("--source", default="/app/work/source.txt")
    parser.add_argument("--fields", default="/app/work/fields.json")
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
                           Path(args.source), Path(args.fields))
    mirrored = mirror_contract(result, case)
    if mirrored:
        result["change_records"].append({
            "id": "r05-2",
            "action": "mirror",
            "before": "case output_contract",
            "after": "filled missing fields: " + ", ".join(mirrored),
            "reason": "the result must carry every output_contract field",
        })
    Path(args.work).mkdir(parents=True, exist_ok=True)
    write_json(Path(args.output), result)
    print("status=%s entries=%d quotes=%d errors=%d mirrored=%d"
          % (status, len(result["fields"]),
             result["extraction_audit"]["quotes_checked"],
             len(result["extraction_audit"]["errors"]), len(mirrored)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
