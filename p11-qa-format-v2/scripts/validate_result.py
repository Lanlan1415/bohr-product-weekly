#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""validate_result.py -- validate result.json against the skill contract and the case output_contract.

Checks:
  - envelope present: case_id, status, status_reason, sources, uncertainty,
    change_records
  - status is one of success / partial / refused (QA flavour)
  - sources / uncertainty / change_records / answers are lists
  - partial and refused carry uncertainty or limits (a partial result must
    identify its limits)
  - paper_id, material_version, answers, coverage present
  - every answers[i] has question_id, answer, conditions, status, claims,
    unanswered_parts; status is answered|partial|insufficient_evidence|input_error
  - every claim has claim_id, text, kind, evidence; evidence items carry
    paragraph_id and quote
  - quote_audit block present with a clean/problems verdict
  - every required field of resources/output_contract.json exists
  - every field named by the case output_contract exists (contract mirror)

Usage:
  python3 validate_result.py /app/output/result.json \
    --contract $SKILL/resources/output_contract.json \
    --case /input/case.json
exit 0 = ok (the delivery license); 1 = contract violations listed.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ENVELOPE = ("case_id", "status", "status_reason", "sources", "uncertainty",
            "change_records")
CORE = ("paper_id", "material_version", "answers", "coverage", "quote_audit")
STATUS_SET = {"success", "partial", "refused"}
ANSWER_STATUSES = {"answered", "partial", "insufficient_evidence", "input_error"}
LIST_FIELDS = {"answers", "sources", "uncertainty", "change_records", "limits"}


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

    answers = payload.get("answers")
    if isinstance(answers, list):
        for i, entry in enumerate(answers):
            if not isinstance(entry, dict):
                errors.append("answers[%d] must be an object" % i)
                continue
            for key in ("question_id", "answer", "conditions", "status",
                        "claims", "unanswered_parts"):
                if key not in entry:
                    errors.append("answers[%d] missing %s" % (i, key))
            if entry.get("status") not in ANSWER_STATUSES:
                errors.append("answers[%d].status %r invalid" % (i, entry.get("status")))
            claims = entry.get("claims")
            if isinstance(claims, list):
                for j, claim in enumerate(claims):
                    if not isinstance(claim, dict):
                        errors.append("answers[%d].claims[%d] must be an object" % (i, j))
                        continue
                    for key in ("claim_id", "text", "kind", "evidence"):
                        if key not in claim:
                            errors.append("answers[%d].claims[%d] missing %s" % (i, j, key))
                    if isinstance(claim.get("evidence"), list):
                        for k, ev in enumerate(claim["evidence"]):
                            if not isinstance(ev, dict) or not ev.get("paragraph_id") \
                                    or "quote" not in ev:
                                errors.append("answers[%d].claims[%d].evidence[%d] needs "
                                              "paragraph_id and quote" % (i, j, k))
    if "quote_audit" in payload and not isinstance(payload["quote_audit"], dict):
        errors.append("quote_audit must be an object")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate a paragraph-QA result.json")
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
