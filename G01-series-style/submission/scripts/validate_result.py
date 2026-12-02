#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""validate_result.py -- result.json gate for G01 (delivery licence).

Checks envelope, status set, figures non-empty, style_config + asset_mapping
paths, style_audit clean flag consistency, contract mirror.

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
CORE = ("figures", "style_config", "asset_mapping", "style_audit", "reusable")
STATUS_SET = {"success", "partial", "refused"}
LIST_FIELDS = {"figures", "sources", "uncertainty", "change_records", "limits"}


def load(path: Path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def contract_field_names(case, defaults):
    fields = list(defaults)
    raw = case.get("output_contract")
    names = []
    if isinstance(raw, list):
        names = [str(i) for i in raw]
    elif isinstance(raw, dict):
        for key in ("fields", "required"):
            if isinstance(raw.get(key), list):
                names.extend(str(i) for i in raw[key] if isinstance(i, str))
            elif isinstance(raw.get(key), dict):
                names.extend(str(i) for i in raw[key])
    for item in names:
        if item not in fields and item not in ENVELOPE:
            fields.append(item)
    return fields


def validate(payload, required):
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
    figs = payload.get("figures")
    if isinstance(figs, list) and status == "success" and not figs:
        errors.append("success requires at least one delivered figure")
    audit = payload.get("style_audit")
    if isinstance(audit, dict):
        if not isinstance(audit.get("problems"), list):
            errors.append("style_audit.problems must be a list")
        elif audit.get("problems") and payload.get("status") == "success":
            errors.append("style_audit has problems but status=success (dishonest)")
    if status == "success":
        for key in ("style_config", "asset_mapping"):
            if not str(payload.get(key) or "").strip():
                errors.append("success requires %s path" % key)
    return errors


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("result")
    ap.add_argument("--contract", required=True)
    ap.add_argument("--case", default="")
    args = ap.parse_args()
    try:
        payload = load(Path(args.result))
    except (OSError, json.JSONDecodeError) as e:
        print("result unreadable: %s" % e)
        return 1
    try:
        contract = load(Path(args.contract))
    except (OSError, json.JSONDecodeError) as e:
        print("contract unreadable: %s" % e)
        return 1
    case = None
    if args.case:
        try:
            case = load(Path(args.case))
        except (OSError, json.JSONDecodeError) as e:
            print("case unreadable: %s" % e)
            return 1
    errors = validate(payload, contract_field_names(case, list(contract.get("required", []))))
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
