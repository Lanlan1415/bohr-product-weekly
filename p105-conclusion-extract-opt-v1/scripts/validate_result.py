#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""validate_result.py -- validate result.json against the skill contract and the case output_contract.

Checks:
  - envelope present: case_id, status, status_reason, sources, uncertainty,
    change_records
  - status is one of success / partial / refused
  - list-typed fields are lists
  - partial/refused carry uncertainty or limits
  - fields present (list); each reported/hedged entry has value + value_quote;
    not_reported entries have a note; evidence_ledger is a list;
    extraction_audit.errors is a list
  - every required field of resources/output_contract.json exists
  - every field named by the case output_contract exists (contract mirror)

Usage:
  python3 validate_result.py /app/output/result.json \
    --contract $SKILL/resources/output_contract.json --case /input/case.json
exit 0 = ok (the delivery license); 1 = violations listed.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ENVELOPE = ("case_id", "status", "status_reason", "sources", "uncertainty",
            "change_records")
CORE = ("fields", "evidence_ledger", "extraction_audit", "limitations")
STATUS_SET = {"success", "partial", "refused"}
ENTRY_STATUSES = {"reported", "hedged", "not_reported", "source_conflict",
                  "extraction_failed"}
LIST_FIELDS = {"fields", "evidence_ledger", "limitations", "sources",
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
    entries = payload.get("fields")
    if isinstance(entries, list):
        for i, entry in enumerate(entries):
            if not isinstance(entry, dict):
                errors.append("fields[%d] must be an object" % i)
                continue
            est = entry.get("status")
            if est not in ENTRY_STATUSES:
                errors.append("fields[%d].status %r invalid" % (i, est))
            elif est in {"reported", "hedged"}:
                value = entry.get("scalar", entry.get("value"))
                if value is None or (isinstance(value, str) and not value.strip()):
                    errors.append("fields[%d] (%s) needs a value" % (i, est))
                if not str(entry.get("value_quote") or "").strip() \
                        and not entry.get("evidence"):
                    errors.append("fields[%d] (%s) needs a value_quote or evidence" % (i, est))
            elif est == "not_reported" and not str(
                    entry.get("search_note") or entry.get("conditions_note") or "").strip():
                errors.append("fields[%d] not_reported needs a search note" % i)
            elif est == "source_conflict":
                conflicts = entry.get("conflicts") or entry.get("evidence") or []
                if not isinstance(conflicts, list) or len(conflicts) < 2:
                    errors.append("fields[%d] source_conflict needs two conflict sides" % i)
                if not str(entry.get("conflict_note") or "").strip():
                    errors.append("fields[%d] source_conflict needs conflict_note" % i)
            elif est == "extraction_failed" and not str(entry.get("failure_note") or "").strip():
                errors.append("fields[%d] extraction_failed needs failure_note" % i)
    audit = payload.get("extraction_audit")
    if isinstance(audit, dict) and not isinstance(audit.get("errors"), list):
        errors.append("extraction_audit.errors must be a list")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate an extraction result.json")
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
