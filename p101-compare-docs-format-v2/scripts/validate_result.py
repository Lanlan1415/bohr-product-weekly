#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""validate_result.py -- result.json 终检（reading-03 对照矩阵，出厂许可）。

检查：
  - 信封齐全：case_id, status, status_reason, sources, uncertainty, change_records
  - status ∈ success|partial|refused；partial/refused 必须带 uncertainty 或 limits
  - 核心字段：documents, field_defs, cells, conflicts, matrix_audit, evidence_ledger
  - cells[i].status ∈ reported|not_reported；reported 须有 value+value_quote+
    paragraph_id；not_reported 须有 search_note
  - conflicts[i].direction ∈ consistent|partial|conflict
  - 契约：resources/output_contract.json required 全在 + case output_contract 命名
    的字段全在（镜像证明）

用法：
  python3 -I validate_result.py /app/output/result.json \
    --contract $SKILL/resources/output_contract.json --case /input/case.json
退出码：0 = ok（出厂许可）；1 = 违规列表。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ENVELOPE = ("case_id", "status", "status_reason", "sources", "uncertainty",
            "change_records")
CORE = ("documents", "field_defs", "cells", "conflicts", "matrix_audit",
        "evidence_ledger", "limitations")
STATUS_SET = {"success", "partial", "refused"}
CELL_STATUSES = {"reported", "not_reported"}
DIRECTIONS = {"consistent", "partial", "conflict"}
LIST_FIELDS = {"documents", "field_defs", "cells", "conflicts", "limitations",
               "sources", "uncertainty", "change_records", "evidence_ledger"}


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def unwrap(payload: dict):
    if "case_id" not in payload and isinstance(payload.get("result"), dict):
        return payload["result"]
    return payload


def contract_field_names(case, defaults):
    fields = list(defaults)
    names = []
    for holder in (case,):
        raw = holder.get("output_contract") if isinstance(holder, dict) else None
        if isinstance(raw, list):
            names += [str(item) for item in raw]
        elif isinstance(raw, dict):
            for key in ("fields", "required"):
                if isinstance(raw.get(key), list):
                    names += [str(i) for i in raw[key] if isinstance(i, str)]
                elif isinstance(raw.get(key), dict):
                    names += [str(i) for i in raw[key]]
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
    cells = payload.get("cells")
    if isinstance(cells, list):
        for i, cell in enumerate(cells):
            if not isinstance(cell, dict):
                errors.append("cells[%d] must be an object" % i)
                continue
            st = cell.get("status")
            if st not in CELL_STATUSES:
                errors.append("cells[%d].status %r invalid" % (i, st))
            elif st == "reported":
                if not str(cell.get("value") or "").strip():
                    errors.append("cells[%d] (%s) needs a value" % (i, cell.get("cell_id")))
                if not str(cell.get("value_quote") or "").strip():
                    errors.append("cells[%d] (%s) needs a value_quote" % (i, cell.get("cell_id")))
                if not str(cell.get("paragraph_id") or "").strip():
                    errors.append("cells[%d] (%s) needs a paragraph_id" % (i, cell.get("cell_id")))
            elif st == "not_reported" and not str(cell.get("search_note") or "").strip():
                errors.append("cells[%d] not_reported needs a search_note" % i)
    conflicts = payload.get("conflicts")
    if isinstance(conflicts, list):
        for i, conf in enumerate(conflicts):
            if not isinstance(conf, dict):
                errors.append("conflicts[%d] must be an object" % i)
                continue
            if conf.get("direction") not in DIRECTIONS:
                errors.append("conflicts[%d].direction %r invalid" % (i, conf.get("direction")))
            if conf.get("direction") in {"conflict", "partial"} \
                    and not str(conf.get("attribution") or "").strip():
                errors.append("conflicts[%d] (%s) needs attribution" % (i, conf.get("conflict_id")))
    audit = payload.get("matrix_audit")
    if isinstance(audit, dict) and not isinstance(audit.get("errors"), list):
        errors.append("matrix_audit.errors must be a list")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate a comparison-matrix result.json")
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
    required = contract_field_names(case or {}, list(contract.get("required", [])))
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
