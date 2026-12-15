#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""validate_result.py -- validate the reading-06 result.json (delivery license).

Checks:
  - envelope present: case_id, status, status_reason, sources, uncertainty,
    change_records; status ∈ {success, partial, refused}
  - core fields present: claims, evidence_ledger, verdict_audit, limitations
    (plus every field named by the case output_contract / skill contract)
  - claims[].subclaims[]: verdict ∈ {supported, partially_supported,
    contradicted, insufficient_evidence}; kind ∈ {fact, comparison, causal,
    scope}; supported/partially_supported/contradicted need a quote and a
    source_id; insufficient_evidence needs a search_note
  - verdict_audit.errors is a list; partial/refused carry uncertainty or limits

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
CORE = ("claims", "evidence_ledger", "verdict_audit", "limitations")
STATUS_SET = {"success", "partial", "refused"}
VERDICTS = {"supported", "partially_supported", "contradicted",
            "insufficient_evidence"}
KINDS = {"fact", "comparison", "causal", "scope"}
QUOTED = {"supported", "partially_supported", "contradicted"}
LIST_FIELDS = {"claims", "evidence_ledger", "limitations", "sources",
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
    claims = payload.get("claims")
    if isinstance(claims, list):
        for i, claim in enumerate(claims):
            if not isinstance(claim, dict):
                errors.append("claims[%d] must be an object" % i)
                continue
            subs = claim.get("subclaims")
            if not isinstance(subs, list) or not subs:
                errors.append("claims[%d] (%s) needs non-empty subclaims"
                              % (i, claim.get("claim_id")))
                continue
            for j, sub in enumerate(subs):
                if not isinstance(sub, dict):
                    errors.append("claims[%d].subclaims[%d] must be an object"
                                  % (i, j))
                    continue
                tag = "claims[%d].%s" % (i, sub.get("sub_id") or j)
                verdict = sub.get("verdict")
                if verdict not in VERDICTS:
                    errors.append("%s: verdict %r invalid" % (tag, verdict))
                    continue
                if verdict in QUOTED:
                    if not str(sub.get("quote") or "").strip():
                        errors.append("%s: verdict=%s needs a quote" % (tag, verdict))
                    if not str(sub.get("source_id") or "").strip():
                        errors.append("%s: verdict=%s needs a source_id"
                                      % (tag, verdict))
                elif verdict == "insufficient_evidence" and \
                        not str(sub.get("search_note") or "").strip():
                    errors.append("%s: insufficient_evidence needs a search_note"
                                  % tag)
                if sub.get("kind") not in KINDS:
                    errors.append("%s: kind %r invalid" % (tag, sub.get("kind")))
    audit = payload.get("verdict_audit")
    if isinstance(audit, dict) and not isinstance(audit.get("errors"), list):
        errors.append("verdict_audit.errors must be a list")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Validate a reading-06 verdict result.json")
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
