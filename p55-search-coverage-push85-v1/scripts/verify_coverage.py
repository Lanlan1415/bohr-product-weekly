"""Independently recompute coverage metrics from the delivered matrix.

This checks internal arithmetic and set closure only. It does not prove that the
reference set, identity matches, query history or scientific judgements are
correct; those remain source-bound claims requiring human review.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path


def close(actual, expected, tolerance: float = 1e-9) -> bool:
    if isinstance(actual, (int, float)) and not isinstance(actual, bool) and isinstance(expected, (int, float)) and not isinstance(expected, bool):
        return math.isclose(float(actual), float(expected), rel_tol=tolerance, abs_tol=tolerance)
    return actual == expected


def verify(result: dict) -> dict:
    errors = []
    metrics = result.get("coverage_metrics")
    matrix = result.get("coverage_matrix")
    supplement = result.get("supplementary_search")
    if not isinstance(metrics, dict) or not isinstance(matrix, list) or not isinstance(supplement, dict):
        return {"valid": False, "errors": ["coverage_metrics, coverage_matrix and supplementary_search are required"],
                "reference_total": 0, "covered": 0, "missed": 0, "known_set_recall": None, "marginal_gain": None,
                "note": "Arithmetic and set-closure check only; not a validation of source truth or scientific relevance."}
    matrix = [row for row in matrix if isinstance(row, dict)]
    ref_ids = [row.get("ref_id") for row in matrix]
    if any(not isinstance(ref_id, str) or not ref_id for ref_id in ref_ids):
        errors.append("matrix contains an empty or invalid ref_id")
    if len(ref_ids) != len(set(ref_ids)):
        errors.append("matrix contains duplicate ref_id values")
    covered = {row["ref_id"] for row in matrix if row.get("covered") is True and isinstance(row.get("ref_id"), str)}
    awaiting = {row["ref_id"] for row in matrix if isinstance(row.get("ref_id"), str)
                and (row.get("status") == "awaiting_adjudication" or row.get("covered") is None)}
    total = len(result.get("coverage_matrix") or [])
    missed = total - len(covered)
    checks = {
        "reference_total_after_internal_dedup": total,
        "covered_references": len(covered),
        "missed_references": missed,
        "unmatched_references": missed - len(awaiting - covered),
        "awaiting_adjudication": len(awaiting - covered),
    }
    if total:
        checks["known_set_recall"] = len(covered) / total
        checks["known_set_miss_rate"] = missed / total
    for key, expected in checks.items():
        if not close(metrics.get(key), expected):
            errors.append(f"{key}: reported {metrics.get(key)!r}, recomputed {expected!r}")
    gain = supplement.get("marginal_gain")
    before = supplement.get("before")
    after = supplement.get("after")
    if not isinstance(before, dict) or not isinstance(after, dict):
        errors.append("supplementary_search requires before and after metric objects")
    else:
        if isinstance(gain, int) and not isinstance(gain, bool):
            if not close(before.get("covered_references"), len(covered) - gain):
                errors.append("before.covered_references does not reconcile with marginal_gain")
        if not close(after.get("covered_references"), len(covered)):
            errors.append("after.covered_references does not match the delivered matrix")
        if not close(before.get("reference_total_after_internal_dedup"), total) or not close(after.get("reference_total_after_internal_dedup"), total):
            errors.append("supplementary_search changed the frozen denominator")
        if not isinstance(gain, int) or isinstance(gain, bool) or gain < 0 or gain > total:
            errors.append("marginal_gain must be a non-negative integer no larger than the reference set")
        elif isinstance(before.get("covered_references"), (int, float)) and not isinstance(before.get("covered_references"), bool):
            if not close(len(covered) - before.get("covered_references"), gain):
                errors.append("marginal_gain is not the difference between after and before covered sets")
        newly = supplement.get("newly_covered_ref_ids")
        if not isinstance(newly, list) or len(newly) != len(set(x for x in newly if isinstance(x, str))) \
                or any(not isinstance(ref, str) or ref not in covered for ref in newly):
            errors.append("newly_covered_ref_ids must be unique covered reference ids")
        elif isinstance(gain, int) and not isinstance(gain, bool) and not close(len(newly), gain):
            errors.append("newly_covered_ref_ids count differs from marginal_gain")
        rounds = supplement.get("supplementary_rounds", [])
        if isinstance(rounds, list):
            round_gain = sum(row.get("marginal_gain", 0) for row in rounds
                             if isinstance(row, dict) and isinstance(row.get("marginal_gain", 0), (int, float)))
            if isinstance(gain, int) and not isinstance(gain, bool) and not close(round_gain, gain):
                errors.append("supplementary round gains do not sum to marginal_gain")
    return {"valid": not errors, "errors": errors, "reference_total": total,
            "covered": len(covered), "missed": missed,
            "known_set_recall": round(len(covered) / total, 12) if total else None,
            "marginal_gain": gain,
            "note": "Arithmetic and set-closure check only; not a validation of source truth or scientific relevance."}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--result", required=True, help="path to result.json")
    parser.add_argument("--out", help="optional verification_report.json path")
    args = parser.parse_args()
    try:
        result = json.loads(Path(args.result).read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        print(json.dumps({"valid": False, "errors": [f"unreadable result: {exc}"]}, ensure_ascii=False))
        return 5
    if not isinstance(result, dict):
        print(json.dumps({"valid": False, "errors": ["result.json is not a JSON object"]}, ensure_ascii=False))
        return 5
    report = verify(result)
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False))
    return 0 if report["valid"] else 4


if __name__ == "__main__":
    raise SystemExit(main())
