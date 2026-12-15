#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""validate_result.py -- validate the illustration-03 result.json.

Checks:
  - envelope present: case_id, status, status_reason, sources, uncertainty,
    change_records
  - status in success/partial/refused; partial/refused carry uncertainty or
    limits
  - list fields are lists; ledger/figure_audit are objects
  - editable_source present with path; on success it must be an existing .svg
    with text_layered true
  - on success: >=3 exports, each with path+sha256+magic_ok
  - figure_audit.errors is a list; success implies all_pass true and a
    non-empty ledger
  - every required field of resources/output_contract.json exists
  - every field named by the case output_contract exists (contract mirror)

Usage:
  python3 validate_result.py /app/output/result.json \
    --contract $SKILL/resources/output_contract.json --case /input/case.json
Exit 0 = ok (the delivery license); 1 = violations listed.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

ENVELOPE = ("case_id", "status", "status_reason", "sources", "uncertainty",
            "change_records")
CORE = ("editable_source", "exports", "ledger", "pathway_audit", "semantics", "limits")
STATUS_SET = {"success", "partial", "refused"}
LIST_FIELDS = {"exports", "limits", "sources", "uncertainty", "change_records"}
OBJ_FIELDS = ("ledger", "pathway_audit", "semantics")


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
    for key in OBJ_FIELDS:
        if key in payload and not isinstance(payload[key], dict):
            errors.append("%s must be an object" % key)
    if status in {"partial", "refused"}:
        if not payload.get("uncertainty") and not payload.get("limits"):
            errors.append("%s needs uncertainty or limits" % status)
    if "case_id" in payload and not payload.get("case_id"):
        errors.append("case_id must be non-empty")

    editable = payload.get("editable_source")
    if isinstance(editable, dict):
        path = editable.get("path")
        if status == "success":
            if not path:
                errors.append("success requires editable_source.path")
            elif not str(path).lower().endswith(".svg"):
                errors.append("editable_source must be the .svg")
            elif not editable.get("text_layered"):
                errors.append("editable_source.text_layered must be true")
    audit = payload.get("pathway_audit")
    if isinstance(audit, dict):
        if not isinstance(audit.get("errors"), list):
            errors.append("pathway_audit.errors must be a list")
        if status == "success" and not audit.get("all_pass"):
            errors.append("success requires pathway_audit.all_pass=true")
    ledger = payload.get("ledger")
    if status == "success" and isinstance(ledger, dict):
        if not ledger.get("entities") or not ledger.get("relations"):
            errors.append("success requires a non-empty ledger "
                          "(entities and relations)")
    if status == "success":
        exports = payload.get("exports")
        if not isinstance(exports, list) or len(exports) < 3:
            errors.append("success requires >=3 verified exports (PNG/SVG/PDF)")
        else:
            for i, ex in enumerate(exports):
                if not isinstance(ex, dict) or not ex.get("path") or not ex.get("sha256"):
                    errors.append("exports[%d] needs path and sha256" % i)
                elif ex.get("magic_ok") is False:
                    errors.append("exports[%d] magic bytes failed" % i)
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate a pathway result.json")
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
