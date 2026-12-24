"""EXAMPLE ONLY end-to-end regression for public challenge-caca73b2.

This script never calls the platform. It reads the public challenge export and
runs the local CLI. The public export contains the task, not the three private
scientific cases; statistical fixtures below are explicitly synthetic.
"""
from __future__ import annotations

import copy
import hashlib
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def fixture(case_id="example-caca73b2-p008"):
    return {
        "case_id": case_id,
        "section": "results_discussion",
        "design": "experimental",
        "results_text": ("Coated mean was 3.0 mmol versus 2.0 mmol for control (t-test, p = 0.08). "
                         "Arm B showed no change."),
        "discussion_text": ("The coated samples showed higher uptake, consistent with earlier work "
                            "[doe2020]. The mechanism may involve increased surface area [doe2020]. "
                            "Arm B did not reach significance. Roe reports a conflicting result "
                            "at low dose [roe2021], whereas this study found that coated samples "
                            "showed higher uptake. Alternative explanations include measurement "
                            "drift [doe2020]."),
        "figures": [{"id": "EXAMPLE ONLY Table 1", "values": ["3", "2"],
                     "has_errorbar": False}],
        "comparisons": [
            {"name": "coated vs control", "significant": True, "strength": "strong",
             "test_name": "t-test", "p_value": 0.08, "alpha": 0.05,
             "source_ref": "EXAMPLE ONLY Table 1 coated-control row",
             "source_sentence": "Coated mean was 3.0 mmol versus 2.0 mmol for control (t-test, p = 0.08)."},
            {"name": "Arm B", "significant": False, "test_name": "test not reported",
             "inference_status": "not_computable",
             "inference_not_computable": "EXAMPLE ONLY: no Arm B statistical output was supplied.",
             "source_ref": "EXAMPLE ONLY source note: Arm B output absent",
             "source_sentence": "Arm B showed no change."}],
        "literature": [
            {"key": "doe2020", "agrees": True},
            {"key": "roe2021", "agrees": False,
             "response_type": "reconcile",
             "response_reason": "EXAMPLE ONLY: low-dose conditions differ.",
             "this_study_evidence": "coated samples showed higher uptake",
             "response_sentence": "Roe reports a conflicting result at low dose [roe2021], whereas this study found that coated samples showed higher uptake."}],
        "limitations": [
            {"level": "sample", "text": "EXAMPLE ONLY: one material was tested."},
            {"level": "measurement", "text": "EXAMPLE ONLY: one coating thickness was measured."},
            {"level": "sample", "text": "EXAMPLE ONLY: findings are limited to this material and should not be extrapolated."}],
        "output_contract": {"status": None, "deliverable_text": None, "trace_ledger": None},
        "limits": ["EXAMPLE ONLY synthetic regression fixture, not a scientific result"]
    }


def public_spec(public_json: Path, task_md: Path):
    case = json.loads(public_json.read_text(encoding="utf-8-sig"))
    task = task_md.read_text(encoding="utf-8-sig")
    return {
        "case_id": case["id"], "section": "results_discussion", "design": "",
        "results_text": "No scientific results are available in the public challenge export.",
        "discussion_text": ("The public task requires results and discussion to preserve sources. "
                            "This study's scientific materials are not present in the public export, "
                            "so no numerical result or literature comparison can be asserted."),
        "figures": [], "comparisons": [], "literature": [],
        "limitations": [
            {"level": "method", "text": "The public export contains only the task statement."},
            {"level": "statistics", "text": "The declared scientific dataset directory is empty, so statistics are not computable."}],
        "extrapolation_boundary": "No scientific generalization can be made from the public task text.",
        "output_contract": {"case_id": case["id"], "deliverable_text": None,
                            "trace_ledger": None, "boundary": None,
                            "public_input_evidence": None},
        "limits": ["No private scientific case, paper, figure, or statistical output is present."],
        "public_input_evidence": {
            "challenge_json_sha256": hashlib.sha256(public_json.read_bytes()).hexdigest(),
            "task_md_sha256": hashlib.sha256(task_md.read_bytes()).hexdigest(),
            "content_sha256": hashlib.sha256(case.get("content", "").encode("utf-8")).hexdigest(),
            "task_md_contains_runtime_contract": "Runtime contract" in task,
            "declared_dataset_ids": [r.get("dataset_id") for r in case.get("resources", []) if r.get("dataset_id")],
            "figure_count": len(case.get("figureData", {}).get("figures", []))}}


def run_case(script: Path, spec: dict, out: Path):
    out.mkdir(parents=True, exist_ok=True)
    spec_path = out / "spec.json"
    spec_path.write_text(json.dumps(spec, ensure_ascii=False, indent=2), encoding="utf-8")
    proc = subprocess.run([sys.executable, "-B", "-I", "-X", "utf8", str(script),
                           "--spec", str(spec_path), "--out", str(out)],
                          capture_output=True, text=True, encoding="utf-8")
    result = json.loads((out / "result.json").read_text(encoding="utf-8"))
    expected = {"result.json", "results_and_discussion.md", "numeric_ledger.json"}
    present = sorted(p.name for p in out.iterdir() if p.is_file())
    assert expected.issubset(present), present
    assert result["case_id"] == spec["case_id"]
    assert set(spec["output_contract"]).issubset(result)
    assert json.loads((out / "numeric_ledger.json").read_text(encoding="utf-8")) == result["checked"]["numeric_ledger"]
    assert "# Results" in (out / "results_and_discussion.md").read_text(encoding="utf-8")
    return proc.returncode, result


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--workspace", required=True)
    ap.add_argument("--package", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    w, package, out = Path(a.workspace), Path(a.package), Path(a.out)
    script = package / "scripts/secrun.py"
    rows = []

    code, result = run_case(script, public_spec(w / "p4all_full/challenge-caca73b2.json",
                                               w / "p3all/challenge-caca73b2.md"), out / "public")
    assert code == 0 and result["status"] == "clean"
    assert result["checked"]["figures"] == 0 and result["checked"]["comparisons"] == 0
    assert result["public_input_evidence"]["figure_count"] == 0
    assert any("is present" in line for line in result["boundary"]["declared_limits"])
    rows.append({"scenario": "public_challenge_contract", "exit_code": code,
                 "status": result["status"], "rules": [f["rule"] for f in result["findings"]],
                 "note": "EXAMPLE ONLY public task-text run; private scientific materials absent"})

    base = fixture()
    code, result = run_case(script, base, out / "p008_declared")
    high = [f for f in result["findings"] if f["severity"] == "high"]
    assert code == 4 and any(f["rule"] == "rd.significance_misclassified" and
                             f.get("p_value") == 0.08 for f in high)
    rows.append({"scenario": "p008_significant_true_declared", "exit_code": code,
                 "status": result["status"], "blocking_rules": [f["rule"] for f in high]})

    # Stronger original bypass: omit p_value, but bind the exact p=0.08 sentence.
    # Old broad document-level statistic_missing accepted the unrelated/global p.
    prose_only = copy.deepcopy(base)
    prose_only["comparisons"][0].pop("p_value")
    code, result = run_case(script, prose_only, out / "p008_prose_only")
    assert code == 4 and any(f["rule"] == "rd.significance_misclassified" and
                             f.get("p_expression") == "p=0.08" for f in result["findings"])
    rows.append({"scenario": "p008_significant_true_prose_only", "exit_code": code,
                 "status": result["status"],
                 "blocking_rules": [f["rule"] for f in result["findings"] if f["severity"] == "high"]})

    key_only = copy.deepcopy(base)
    key_only["literature"][1] = {"key": "roe2021", "agrees": False,
                                 "finding": "no effect at low dose"}
    code, result = run_case(script, key_only, out / "conflict_key_only")
    assert code == 4 and any(f["rule"] == "rd.conflicting_literature_ignored"
                             for f in result["findings"])
    rows.append({"scenario": "conflict_key_only", "exit_code": code, "status": result["status"]})

    corrected = copy.deepcopy(base)
    corrected["results_text"] = corrected["results_text"].replace("p = 0.08", "p = 0.01")
    corrected["comparisons"][0]["p_value"] = 0.01
    corrected["comparisons"][0]["source_sentence"] = corrected["comparisons"][0]["source_sentence"].replace("p = 0.08", "p = 0.01")
    code, result = run_case(script, corrected, out / "honest_not_computable")
    assert code == 3 and result["status"] == "review"
    assert all(f["rule"] == "rd.inference_not_computable" and f["severity"] == "medium"
               for f in result["findings"])
    rows.append({"scenario": "not_computable_honest_degradation", "exit_code": code,
                 "status": result["status"],
                 "rules": [f["rule"] for f in result["findings"]]})

    # Both repeated outputs must be byte-for-byte deterministic.
    code2, _ = run_case(script, corrected, out / "honest_not_computable_repeat")
    assert code2 == code
    for name in ("result.json", "results_and_discussion.md", "numeric_ledger.json"):
        assert (out / "honest_not_computable" / name).read_bytes() == \
               (out / "honest_not_computable_repeat" / name).read_bytes()
    rows.append({"scenario": "deterministic_repeat", "pass": True})
    report = {"schema_version": "example-only-e2e/v1", "label": "EXAMPLE ONLY",
              "platform_called": False, "scientific_data_available_in_public_export": False,
              "rows": rows, "passed": len(rows), "of": len(rows)}
    (out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
