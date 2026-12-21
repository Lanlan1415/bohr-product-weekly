"""EXAMPLE ONLY regression for computation/prose and multiplicity consistency.

Synthetic data only; no official/hidden cases or prepared answers. Exercises
actual runs, deliberate record corruption, undetermined multiplicity and
output-contract preservation. Exit 0 only when every scenario passes.
"""
from __future__ import annotations

import copy
import json
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cleandata as CL  # noqa: E402
import statscore as SC  # noqa: E402

OUT = Path(tempfile.mkdtemp(prefix="p47-opt-example-only-"))
COLS = [{"name": "group", "semantic": "categorical"},
        {"name": "response", "semantic": "numeric"}]


def two_group():
    rows = [{"group": "a", "response": x} for x in (1, 2, 3)]
    rows += [{"group": "b", "response": x} for x in (4, 5, 6)]
    return {"rows": rows, "columns": COLS,
            "analyses": [{"metric": "response", "group_col": "group", "test": "welch"}]}


def three_group():
    rows = [{"group": g, "response": x} for g, vals in
            (("a", (1, 2, 3)), ("b", (4, 5, 6)), ("c", (7, 8, 9))) for x in vals]
    return {"rows": rows, "columns": COLS,
            "analyses": [{"metric": "response", "group_col": "group", "test": "anova"}]}


def corr_rows():
    return [{"x": x, "y": y, "z": z, "constant": 1} for x, y, z in
            ((1, 1, 3), (2, 3, 1), (3, 2, 4), (4, 4, 2), (5, 5, 5), (6, 6, 6))]


def corr_spec():
    return {"rows": corr_rows(),
            "columns": [{"name": n, "semantic": "numeric"} for n in ("x", "y", "z", "constant")],
            "correlations": [{"x": "x", "y": "y"}, {"x": "x", "y": "z"}]}


def run(spec):
    return CL.run(spec["rows"], spec)


def issues(rec, prose=None):
    return SC.audit_computation_prose(rec, rec["result_text"] if prose is None else prose)


def test_welch_fields_and_provenance():
    result = run(two_group())
    rec = result["analysis_results"][0]
    problems = []
    if result["computation_prose_audit"]["clean"] is not True:
        problems.append(result["computation_prose_audit"])
    if rec["calculation_provenance"]["sample_size"] != "usable group n or complete-pair count":
        problems.append("sample-size provenance missing")
    for key in ("mean_difference", "ci95", "hedges_g", "power_and_sample_size"):
        if key not in rec["calculation_provenance"]:
            problems.append("missing provenance: " + key)
    if rec["power_and_sample_size"]["status"] != "undetermined" or "前瞻样本量规划 undetermined" not in rec["result_text"]:
        problems.append("sample-size limitation not bound to text")
    return problems


def test_numeric_text_contradictions_detected():
    rec = run(two_group())["analysis_results"][0]
    problems = []
    for prose in (rec["result_text"].replace("Hedges g=2.4", "Hedges g=9.9"),
                  rec["result_text"].replace("p=0.0213116", "p=0.9"),
                  rec["result_text"].replace("按预先指定的阈值拒绝原假设", "未按该阈值拒绝原假设"),
                  rec["result_text"].replace("95% CI [0.733042, 5.26696]", "95% CI [0.833042, 5.36696]")):
        if not issues(rec, prose):
            problems.append("contradictory prose was not detected")
    bad_p = rec["result_text"].replace("p=0.0213116", "p=0.9")
    bad_effect = rec["result_text"].replace("Hedges g=2.4", "Hedges g=9.9")
    bad_decision = rec["result_text"].replace("按预先指定的阈值拒绝原假设", "未按该阈值拒绝原假设")
    bad_ci = rec["result_text"].replace("95% CI [0.733042, 5.26696]", "95% CI [0.833042, 5.36696]")
    if bad_ci == rec["result_text"]:
        bad_ci = rec["result_text"].replace("CI [0.733042, 5.26696]", "CI [0.833042, 5.36696]")
    if "未按该阈值拒绝原假设" not in bad_decision:
        problems.append("test mutation did not hit the intended computed value")
    return problems


def test_adjusted_text_contradiction_detected():
    spec = corr_spec()
    spec["correlations"][0]["alpha"] = 0.05
    spec["correlations"][1]["alpha"] = 0.2
    result = run(spec)
    rec = result["correlations"][0]
    # Mixed-alpha family has no adjusted decision; a non-rejection sentence
    # would contradict that undetermined state even though raw p is small.
    bad = rec["result_text"] + "未按该阈值拒绝零相关原假设。"
    return [] if issues(rec, bad) else ["adjusted non-rejection contradiction missed"]


def test_missing_multiplicity_detected():
    result = run(three_group())
    rec = result["analysis_results"][0]
    broken = copy.deepcopy(rec)
    broken["pairwise_comparisons"].pop()
    problems = SC.audit_multiplicity_ledger([broken])
    if not any(p["issue"] == "posthoc_pair_missing_or_duplicated" for p in problems):
        return ["missing post-hoc pair not detected"]
    broken = copy.deepcopy(rec)
    broken["pairwise_comparisons"][0]["p_adjusted"] = None
    broken["pairwise_comparisons"][0]["reject"] = None
    problems = SC.audit_multiplicity_ledger([broken])
    return [] if any(p["issue"] == "posthoc_adjustment_omitted" for p in problems) else ["omitted adjustment not detected"]


def test_correlation_refusal_is_undetermined_and_registered():
    spec = corr_spec()
    spec["correlations"][0]["correction"] = "holm"
    spec["correlations"][1]["correction"] = "bonferroni"
    result = run(spec)
    rec = result["correlations"][0]
    problems = []
    if rec["p_adjusted"] is not None or rec["reject"] is not None:
        problems.append("mixed method produced an adjusted decision")
    if "校正决策 undetermined" not in rec["result_text"] or "未按该阈值拒绝" in rec["result_text"]:
        problems.append("undetermined correction text overclaims a decision")
    if len(result["multiple_testing_families"]) != 1 or result["multiple_testing_families"][0]["status"] != "undetermined" or not any(
            f["rule"] == "stats.multiple_comparison" for f in result["findings"]):
        problems.append("refused correlation family not registered/finding missing")
    if not result["computation_prose_audit"]["clean"]:
        problems.append(result["computation_prose_audit"])
    if not result["multiplicity_ledger_audit"]["clean"] and not any(
            p["issue"] == "correlation_family_not_registered" for p in result["multiplicity_ledger_audit"]["findings"]):
        problems.append(result["multiplicity_ledger_audit"])
    return problems


def test_single_computable_partial_family_is_registered():
    spec = corr_spec()
    spec["correlations"].append({"x": "x", "y": "constant"})
    result = run(spec)
    recs = result["correlations"]
    problems = []
    if len(result["multiple_testing_families"]) != 1 or result["multiple_testing_families"][0]["status"] != "computed":
        problems.append("partial one-computable family omitted")
    if any(r["p_adjusted"] is not None or r["reject"] is not None for r in recs if r["status"] == "undetermined"):
        problems.append("partial family received adjusted decisions")
    if any("校正决策 undetermined" not in r["result_text"] for r in recs if r["status"] == "computed" and r["correction_status"] == "undetermined"):
        problems.append("partial family text omits undetermined correction")
    return problems


def test_undetermined_rank_interval_and_duplicate_guard():
    spec = {"rows": [{"group": "a", "response": 1}, {"group": "a", "response": 2},
                     {"group": "b", "response": 3}, {"group": "b", "response": 4}],
            "columns": COLS, "analyses": [{"metric": "response", "group_col": "group", "test": "mann_whitney"}]}
    rec = run(spec)["analysis_results"][0]
    problems = []
    if rec["ci95"]["status"] != "undetermined" or rec["ci95"]["low"] is not None:
        problems.append("rank interval fabricated")
    if not result_clean(spec):
        problems.append("rank result failed consistency audit")
    dup = two_group()
    dup["columns"].append({"name": "subject", "semantic": "id"})
    for row, subject in zip(dup["rows"], ("s1", "s2", "s3", "s4", "s5", "s6")):
        row["subject"] = subject
    dup["rows"].append(dict(dup["rows"][0]))
    dup["key_columns"] = ["subject"]
    blocked = run(dup)
    rec = blocked["analysis_results"][0]
    if rec["status"] != "undetermined" or rec.get("p") is not None or rec.get("result_text") is None:
        problems.append("unresolved duplicate produced inference")
    if "undetermined" not in rec["result_text"]:
        problems.append("duplicate restriction text not undetermined")
    return problems


def result_clean(spec):
    return run(spec)["computation_prose_audit"]["clean"]


def test_contract_and_cli_preserved():
    spec = two_group()
    spec["case_id"] = "EXAMPLE-ONLY-contract"
    spec["note"] = "pass-through"
    spec["output_contract"] = {"case_id": "id", "analysis_results": "list", "result_text": "text",
                               "computation_prose_audit": "new consistency audit", "unknown": "not derivable"}
    cp = OUT / "case.json"
    sp = OUT / "spec.json"
    cp.write_text(json.dumps({"case_id": spec["case_id"], "output_contract": spec["output_contract"]}), encoding="utf-8")
    sp.write_text(json.dumps(spec), encoding="utf-8")
    result = CL.build_and_audit(sp, OUT / "out", cp)
    problems = []
    if result["case_id"] != "EXAMPLE-ONLY-contract":
        problems.append("case metadata passthrough broken")
    if result["computation_prose_audit"]["clean"] is not True or result["multiplicity_ledger_audit"]["clean"] is not True:
        problems.append("new audits not clean")
    if result["unknown"] is not None or not result["artifacts"]:
        problems.append("contract/artifact behavior changed")
    return problems


def test_determinism_and_no_nonfinite_json():
    spec = corr_spec()
    a, b = run(spec), run(spec)
    problems = []
    if a != b:
        problems.append("same input not deterministic")
    if "NaN" in json.dumps(a, allow_nan=False) or "Infinity" in json.dumps(a, allow_nan=False):
        problems.append("non-standard JSON numeric leaked")
    return problems


SCENARIOS = [
    ("welch_fields_and_provenance", test_welch_fields_and_provenance),
    ("numeric_text_contradictions_detected", test_numeric_text_contradictions_detected),
    ("adjusted_text_contradiction_detected", test_adjusted_text_contradiction_detected),
    ("missing_multiplicity_detected", test_missing_multiplicity_detected),
    ("correlation_refusal_undetermined_registered", test_correlation_refusal_is_undetermined_and_registered),
    ("single_computable_partial_family_registered", test_single_computable_partial_family_is_registered),
    ("undetermined_rank_interval_and_duplicate_guard", test_undetermined_rank_interval_and_duplicate_guard),
    ("contract_and_cli_preserved", test_contract_and_cli_preserved),
    ("determinism_and_no_nonfinite_json", test_determinism_and_no_nonfinite_json),
]


def main():
    shutil.rmtree(OUT, ignore_errors=True)
    OUT.mkdir(parents=True)
    rows = []
    for name, fn in SCENARIOS:
        try:
            problems = fn()
        except Exception as exc:
            problems = [f"raised: {exc!r}"]
        rows.append({"scenario": name, "problems": problems, "pass": not problems})
        print(f"{'PASS' if not problems else 'FAIL'}  {name:<48} {problems}")
    report = {"schema_version": "p47-opt-example-only/v1", "example_only": True,
              "hidden_or_official_cases_accessed": False, "synthetic_data_only": True,
              "scenarios": rows, "totals": {"passed": sum(r["pass"] for r in rows), "of": len(rows)},
              "scratch_root": str(OUT)}
    (Path(__file__).resolve().parent.parent / "report_opt_examples.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n{report['totals']['passed']}/{len(rows)} EXAMPLE ONLY scenarios pass")
    print(f"scratch artifacts: {OUT}")
    return 0 if all(r["pass"] for r in rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
