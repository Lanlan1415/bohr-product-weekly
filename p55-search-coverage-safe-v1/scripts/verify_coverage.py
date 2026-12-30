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
    if isinstance(actual, (int, float)) and isinstance(expected, (int, float)):
        return math.isclose(float(actual), float(expected), rel_tol=tolerance, abs_tol=tolerance)
    return actual == expected


def verify(result: dict) -> dict:
    errors = []
    report_notes = []
    metrics = result.get("coverage_metrics")
    matrix = result.get("coverage_matrix")
    supplement = result.get("supplementary_search")
    if not isinstance(metrics, dict) or not isinstance(matrix, list) or not isinstance(supplement, dict):
        return {"valid": False, "errors": ["coverage_metrics, coverage_matrix and supplementary_search are required"]}
    ref_ids = [row.get("ref_id") for row in matrix if isinstance(row, dict)]
    if any(not isinstance(ref_id, str) or not ref_id for ref_id in ref_ids):
        errors.append("matrix contains an empty or invalid ref_id")
    if len(ref_ids) != len(set(ref_ids)):
        errors.append("matrix contains duplicate ref_id values")
    covered = {row["ref_id"] for row in matrix if isinstance(row, dict) and row.get("covered") is True}
    awaiting = {row["ref_id"] for row in matrix if isinstance(row, dict)
                and (row.get("status") == "awaiting_adjudication" or row.get("covered") is None)}
    total = len(matrix)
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
    if not isinstance(supplement.get("before"), dict) or not isinstance(supplement.get("after"), dict):
        errors.append("supplementary_search requires before and after metric objects")
    else:
        before = supplement["before"]
        after = supplement["after"]
        if not close(before.get("covered_references"), len(covered) - supplement.get("marginal_gain", -1)):
            errors.append("before.covered_references does not reconcile with marginal_gain")
        if not close(after.get("covered_references"), len(covered)):
            errors.append("after.covered_references does not match the delivered matrix")
        if not close(before.get("reference_total_after_internal_dedup"), total) or not close(after.get("reference_total_after_internal_dedup"), total):
            errors.append("supplementary_search changed the frozen denominator")
        gain = supplement.get("marginal_gain")
        if not isinstance(gain, int) or gain < 0 or gain > total:
            errors.append("marginal_gain must be a non-negative integer no larger than the reference set")
        elif not close(len(covered) - before.get("covered_references", -1), gain):
            errors.append("marginal_gain is not the difference between after and before covered sets")
        newly = supplement.get("newly_covered_ref_ids")
        if not isinstance(newly, list) or len(newly) != len(set(newly)) or any(ref not in covered for ref in newly):
            errors.append("newly_covered_ref_ids must be unique covered reference ids")
        elif not close(len(newly), gain):
            errors.append("newly_covered_ref_ids count differs from marginal_gain")
        rounds = supplement.get("supplementary_rounds", [])
        if isinstance(rounds, list):
            # Different rounds may rediscover the same reference.  The total gain is
            # the cardinality of the union, not the sum of per-round cardinalities.
            round_sets = [set(row.get("newly_covered_ref_ids") or []) for row in rounds
                          if isinstance(row, dict) and isinstance(row.get("newly_covered_ref_ids"), list)]
            if len(round_sets) == len(rounds) and rounds:
                union = set().union(*round_sets)
                if union != set(newly):
                    errors.append("supplementary round newly-covered unions differ from marginal_gain references")
            elif rounds:
                # Legacy outputs may record only scalar gains.  Without per-round
                # reference ids overlap cannot be reconstructed, so do not turn an
                # unverifiable internal detail into a manuscript defect.
                report_notes.append("per-round reference sets unavailable; overlap closure not independently checked")
    return {"valid": not errors, "errors": errors, "reference_total": total,
            "covered": len(covered), "missed": missed,
            "known_set_recall": round(len(covered) / total, 12) if total else None,
            "marginal_gain": supplement.get("marginal_gain"),
            "notes": report_notes,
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
    report = verify(result)
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False))
    return 0 if report["valid"] else 4


if __name__ == "__main__":
    raise SystemExit(main())
