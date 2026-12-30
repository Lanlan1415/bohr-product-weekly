"""EXAMPLE ONLY regression checks for the safe-v1 supplementary reconciliation fix."""
from __future__ import annotations
import copy, json, sys
from pathlib import Path
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from verify_coverage import verify


def base_result():
    return {
        "coverage_metrics": {"reference_total_after_internal_dedup": 3, "covered_references": 2,
                             "missed_references": 1, "unmatched_references": 1,
                             "awaiting_adjudication": 0, "known_set_recall": 2/3,
                             "known_set_miss_rate": 1/3},
        "coverage_matrix": [
            {"ref_id": "R1", "covered": True, "status": "covered"},
            {"ref_id": "R2", "covered": True, "status": "covered"},
            {"ref_id": "R3", "covered": False, "status": "missed"},
        ],
        "supplementary_search": {
            "before": {"covered_references": 0, "reference_total_after_internal_dedup": 3},
            "after": {"covered_references": 2, "reference_total_after_internal_dedup": 3},
            "marginal_gain": 2, "newly_covered_ref_ids": ["R1", "R2"],
            "supplementary_rounds": [
                {"marginal_gain": 1, "newly_covered_ref_ids": ["R1"]},
                {"marginal_gain": 2, "newly_covered_ref_ids": ["R1", "R2"]},
            ],
        },
    }


def main():
    passed = 0
    result = base_result()
    report = verify(result)
    assert report["valid"], report
    passed += 1
    bad = copy.deepcopy(result)
    bad["supplementary_search"]["supplementary_rounds"][1]["newly_covered_ref_ids"] = ["R3"]
    report = verify(bad)
    assert not report["valid"] and any("unions differ" in e for e in report["errors"]), report
    passed += 1
    legacy = copy.deepcopy(result)
    for row in legacy["supplementary_search"]["supplementary_rounds"]:
        row.pop("newly_covered_ref_ids")
    report = verify(legacy)
    assert report["valid"] and report.get("notes"), report
    passed += 1
    bad_metric = copy.deepcopy(result)
    bad_metric["coverage_metrics"]["covered_references"] = 3
    assert not verify(bad_metric)["valid"]
    passed += 1
    print(json.dumps({"suite": "verify_safe", "passed": passed, "total": 4, "example_only": True}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
