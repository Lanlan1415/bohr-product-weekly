#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""validate_result.py -- validate the reading-07 result.json (delivery license).

Checks:
  - envelope present: case_id, status, status_reason, sources, uncertainty,
    change_records; status ∈ {success, partial, refused}
  - core fields present: formulas, evidence_ledger, formula_audit, limitations
    (plus every field named by the case output_contract / skill contract)
  - formulas[]: status ∈ {restored, not_available}; restored needs source_id,
    non-empty latex and vars[]; not_available needs availability_note;
    vars entries need symbol + provenance ∈ {defined_in_source,
    inferred_context, common_knowledge}; recheck needs expr/values/reported
  - formula_audit.errors is a list; partial/refused carry uncertainty or limits
  - a successful audit may not contain structure_unknown/fail, and an
    evidence-ledger structure_check may never label unknown as pass

Usage:
  python3 validate_result.py /app/output/result.json \
    --contract $SKILL/resources/output_contract.json --case /input/case.json
exit 0 = ok; 1 = violations listed.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ENVELOPE = ("case_id", "status", "status_reason", "sources", "uncertainty",
            "change_records")
CORE = ("formulas", "evidence_ledger", "formula_audit", "limitations")
STATUS_SET = {"success", "partial", "refused"}
STATUS_FORMULA = {"restored", "not_available"}
PROVENANCE = {"defined_in_source", "inferred_context", "common_knowledge"}
LIST_FIELDS = {"formulas", "evidence_ledger", "limitations", "sources",
               "uncertainty", "change_records"}


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def unwrap(payload: dict) -> dict:
    if "case_id" not in payload and isinstance(payload.get("result"), dict):
        return payload["result"]
    return payload


def contract_field_names(case, defaults):
    fields = list(defaults)
    raw = case.get("output_contract") if isinstance(case, dict) else None
    names = []
    if isinstance(raw, list):
        names = [str(item) for item in raw]
    elif isinstance(raw, dict):
        for key in ("fields", "required"):
            if isinstance(raw.get(key), list):
                names.extend(str(item) for item in raw[key] if isinstance(item, str))
            elif isinstance(raw.get(key), dict):
                names.extend(str(item) for item in raw[key])
    for item in names:
        if item not in fields and item not in ENVELOPE:
            fields.append(item)
    return fields


def validate(payload: dict, required) -> list:
    errors = []
    for key in list(ENVELOPE) + list(CORE) + list(required):
        if key not in payload:
            errors.append("missing field: %s" % key)
    status = payload.get("status")
    if status not in STATUS_SET:
        errors.append("status must be success, partial, or refused")
    for key in LIST_FIELDS:
        if key in payload and not isinstance(payload[key], list):
            errors.append("%s must be a list" % key)
    if status in {"partial", "refused"}:
        if not payload.get("uncertainty") and not payload.get("limits"):
            errors.append("%s needs uncertainty or limits" % status)
    if "case_id" in payload and not payload.get("case_id"):
        errors.append("case_id must be non-empty")
    formulas = payload.get("formulas")
    if isinstance(formulas, list):
        for i, f in enumerate(formulas):
            if not isinstance(f, dict):
                errors.append("formulas[%d] must be an object" % i)
                continue
            tag = "formulas[%d].%s" % (i, f.get("formula_id") or i)
            fstatus = f.get("status")
            if fstatus not in STATUS_FORMULA:
                errors.append("%s: status %r must be restored|not_available"
                              % (tag, fstatus))
                continue
            if fstatus == "not_available":
                if not str(f.get("availability_note") or "").strip():
                    errors.append("%s: not_available needs availability_note"
                                  % tag)
                continue
            if not str(f.get("source_id") or "").strip():
                errors.append("%s: restored needs source_id" % tag)
            if not str(f.get("latex") or "").strip():
                errors.append("%s: restored needs latex" % tag)
            vars_list = f.get("vars")
            if not isinstance(vars_list, list) or not vars_list:
                errors.append("%s: restored needs non-empty vars[]" % tag)
                continue
            for j, v in enumerate(vars_list):
                if not isinstance(v, dict):
                    errors.append("%s.vars[%d] must be an object" % (tag, j))
                    continue
                if not str(v.get("symbol") or "").strip():
                    errors.append("%s.vars[%d] needs a symbol" % (tag, j))
                if v.get("provenance") not in PROVENANCE:
                    errors.append("%s.vars[%d] provenance %r invalid"
                                  % (tag, j, v.get("provenance")))
            rc = f.get("recheck")
            if rc is not None:
                if not isinstance(rc, dict) or not str(rc.get("expr") or "").strip() \
                        or not isinstance(rc.get("values"), list) \
                        or "reported_result" not in rc:
                    errors.append("%s: recheck needs expr/values/reported_result"
                                  % tag)
    audit = payload.get("formula_audit")
    if isinstance(audit, dict):
        if not isinstance(audit.get("errors"), list):
            errors.append("formula_audit.errors must be a list")
        if status == "success":
            if audit.get("errors"):
                errors.append("success result cannot carry formula_audit.errors")
            if audit.get("structure_unknown", 0) or audit.get("structure_fail", 0):
                errors.append("success result cannot carry structure_unknown/fail")
    ledger = payload.get("evidence_ledger")
    if isinstance(ledger, list):
        for i, item in enumerate(ledger):
            if not isinstance(item, dict):
                continue
            check = item.get("structure_check")
            if isinstance(check, dict) and check.get("status") == "unknown" \
                    and check.get("structure_verdict") == "pass":
                errors.append("evidence_ledger[%d] labels unknown structure as pass" % i)
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Validate a reading-07 formula result.json")
    parser.add_argument("result")
    parser.add_argument("--contract", required=True)
    parser.add_argument("--case", default="")
    args = parser.parse_args()
    try:
        payload = unwrap(load_json(Path(args.result)))
    except (OSError, json.JSONDecodeError) as e:
        print("result unreadable: %s" % e)
        return 1
    try:
        contract = load_json(Path(args.contract))
    except (OSError, json.JSONDecodeError) as e:
        print("contract unreadable: %s" % e)
        return 1
    case = None
    if args.case:
        try:
            case = load_json(Path(args.case))
        except (OSError, json.JSONDecodeError) as e:
            print("case unreadable: %s" % e)
            return 1
    required = contract_field_names(case, list(contract.get("required", [])))
    errors = validate(payload, required)
    for key in contract.get("lists", []):
        if key in payload and not isinstance(payload[key], list):
            errors.append("%s must be a list" % key)
    if errors:
        print("\n".join(errors))
        return 1
    print("ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
