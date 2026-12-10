"""Score-impacting regression tests for v2; no network or third-party packages.

Run: python scripts/test_regressions_v2.py [--report examples/v2-regression-report.json]
"""
from __future__ import annotations

import argparse
import copy
import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import compare_cli as C  # noqa: E402
import compare_engine as E  # noqa: E402

BASE = json.loads((ROOT / "examples" / "spec.json").read_text(encoding="utf-8"))
RESULTS = []


def check(name, condition, detail=""):
    RESULTS.append({"name": name, "passed": bool(condition), "detail": detail})


def plan(spec, pid):
    return next(x["plan"] for x in spec["candidate_plans"] if x["plan_id"] == pid)


def rules(result):
    return {x["rule"] for x in result.get("findings", [])}


def test_engine():
    baseline = E.compare(copy.deepcopy(BASE))
    check("v2 keeps clean baseline and original ranking/scores",
          baseline["status"] == "clean" and baseline["findings"] == []
          and [(x["plan_id"], x["score"]) for x in baseline["ranking"]] == [("P3", 66.8), ("P1", 62.25)])
    check("v2 keeps all 15 evidence cells located",
          len(baseline["evidence_matrix"]) == 15
          and all(x["evidence_status"] == "present" for x in baseline["evidence_matrix"]))
    check("score interpretation is explicit, not a probability",
          "not a success probability" in baseline["recommendation"]["score_interpretation"])

    for label, bounds in (("reversed", [5, 1]), ("equal", [2, 2]), ("wrong type", "1,5"),
                          ("nan endpoint", [0, float("nan")]), ("three values", [0, 1, 2])):
        spec = copy.deepcopy(BASE)
        spec["criteria"][0]["scale_bounds"] = bounds
        try:
            E.compare(spec)
        except E.SpecError:
            check(f"explicit invalid scale refused: {label}", True)
        except Exception as exc:
            check(f"explicit invalid scale refused: {label}", False, type(exc).__name__)
        else:
            check(f"explicit invalid scale refused: {label}", False, "silently accepted")

    spec = copy.deepcopy(BASE)
    spec["hard_constraints"][0]["value"] = "200 CNY"
    result = E.compare(spec)
    gates = {x["plan_id"]: x for x in result["constraint_results"]}
    check("incomparable threshold is unknown, not failed",
          all(x["gate_status"] == "unknown" for x in gates.values())
          and all(x["constraints"][0]["status"] == "unknown" for x in gates.values()))

    spec = copy.deepcopy(BASE)
    spec["hard_constraints"][0]["metric"] = "resources.equipment_available"
    spec["hard_constraints"][0]["value"] = 1
    result = E.compare(spec)
    check("bool versus numeric equality is unknown, not failed",
          all(x["gate_status"] == "unknown" for x in result["constraint_results"]))

    spec = copy.deepcopy(BASE)
    plan(spec, "P3")["uncertainties"]["total_cost"] = {"lower": 90, "upper": 110, "source": "SRC-QUOTE"}
    spec["hard_constraints"] = [{"id": "HC-NOT-100", "metric": "total_cost", "op": "!=", "value": 100,
                                  "source": "SRC-QUOTE"}]
    result = E.compare(spec)
    gate = next(x for x in result["constraint_results"] if x["plan_id"] == "P3")
    check("!= interval containing excluded value becomes unknown",
          gate["constraints"][0]["status"] == "unknown" and gate["constraints"][0]["uncertainty_gate"]
          and gate["gate_status"] == "unknown")

    spec = copy.deepcopy(BASE)
    plan(spec, "P3")["uncertainties"]["total_cost"] = {"lower": 90, "upper": 99, "source": "SRC-QUOTE"}
    spec["hard_constraints"] = [{"id": "HC-NOT-100", "metric": "total_cost", "op": "!=", "value": 100,
                                  "source": "SRC-QUOTE"}]
    result = E.compare(spec)
    gate = next(x for x in result["constraint_results"] if x["plan_id"] == "P3")
    check("!= interval wholly outside excluded value stays passed",
          gate["constraints"][0]["status"] == "passed" and not gate["constraints"][0]["uncertainty_gate"])

    spec = copy.deepcopy(BASE)
    spec["hard_constraints"][0]["op"] = "approximately"
    result = E.compare(spec)
    check("unsupported operator is visible high finding and unknown gates",
          "constraint.unsupported_op" in rules(result) and result["status"] == "blocked"
          and all(x["gate_status"] == "unknown" for x in result["constraint_results"]))

    spec = copy.deepcopy(BASE)
    plan(spec, "P3")["evidence"]["risk_score"] = ["SRC-RISK"]
    result = E.compare(spec)
    cell = next(x for x in result["evidence_matrix"] if x["plan_id"] == "P3" and x["criterion"] == "risk_score")
    check("source without locator is not complete evidence",
          "evidence.locator_missing" in rules(result) and cell["evidence_status"] == "locator_missing"
          and result["status"] == "blocked")

    spec = copy.deepcopy(BASE)
    plan(spec, "P3")["evidence"]["risk_score"] = [{"source_id": "SRC-RISK", "locator": "   "}]
    result = E.compare(spec)
    check("blank locator is not complete evidence", "evidence.locator_missing" in rules(result))

    spec = copy.deepcopy(BASE)
    spec["fallback_triggers"] = [{"trigger": "P3 unavailable", "action": "try P2", "target_plan_id": "P2", "source": "SRC-BOOKING"}]
    result = E.compare(spec)
    check("ineligible fallback target rejected and removed",
          "fallback.target_ineligible" in rules(result) and result["fallback_plan"]["triggers"] == []
          and result["recommendation"]["selection_status"] == "blocked_by_findings_do_not_execute")

    spec = copy.deepcopy(BASE)
    spec["criteria"] = [{"name": "missing_score", "weight": 1, "direction": "max"}]
    result = E.compare(spec)
    check("no numeric observations cannot resolve an undeclared scale",
          "criterion.scale_unresolved" in rules(result) and "criterion.value_missing" in rules(result)
          and result["ranking"] == [])

    # Envelope metadata must not overwrite actual nested contracts.
    nested = copy.deepcopy(BASE)
    wrapped = {"case_id": "WRONG", "objective": "WRONG", "hard_constraints": [],
               "sensitivity": {"weight_delta": 0.1}, "output_contract": {"WRONG": "outer"},
               "case_note": "outer metadata", "spec": nested}
    unwrapped = C._unwrap(wrapped)
    check("nested comparison fields beat outer envelope defaults",
          unwrapped["case_id"] == BASE["case_id"] and unwrapped["objective"] == BASE["objective"]
          and unwrapped["hard_constraints"] == BASE["hard_constraints"]
          and unwrapped["sensitivity"] == BASE["sensitivity"]
          and unwrapped["output_contract"] == BASE["output_contract"])
    check("unknown outer metadata is retained for contract passthrough",
          unwrapped["case_note"] == "outer metadata")

    result = E.compare(copy.deepcopy(BASE))
    cost = next(x for x in result["evidence_matrix"] if x["plan_id"] == "P3" and x["criterion"] == "total_cost")
    check("generated arithmetic locators still satisfy evidence rule",
          all(str(x.get("locator", "")).startswith("cost_items.") for x in cost["evidence"])
          and cost["evidence_status"] == "present")


def test_cli():
    with tempfile.TemporaryDirectory(prefix="p75-v2-regression-") as folder:
        tmp = Path(folder)
        spec = copy.deepcopy(BASE)
        spec["criteria"][0]["scale_bounds"] = [5, 1]
        path = tmp / "bad-scale.json"
        path.write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")
        proc = subprocess.run([sys.executable, str(HERE / "compare_cli.py"), "--spec", str(path),
                               "--out", str(tmp / "bad-scale-out")], capture_output=True, text=True, timeout=30)
        result = json.loads((tmp / "bad-scale-out" / "result.json").read_text(encoding="utf-8"))
        check("CLI invalid scale is structured exit 5 without traceback",
              proc.returncode == 5 and result["status"] == "undetermined" and "Traceback" not in proc.stderr)

        spec = copy.deepcopy(BASE)
        spec["candidate_plans"][0]["plan"]["evidence"]["risk_score"] = ["SRC-RISK"]
        path = tmp / "unlocated.json"
        path.write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")
        proc = subprocess.run([sys.executable, str(HERE / "compare_cli.py"), "--spec", str(path),
                               "--out", str(tmp / "unlocated-out")], capture_output=True, text=True, timeout=30)
        result = json.loads((tmp / "unlocated-out" / "result.json").read_text(encoding="utf-8"))
        text = (tmp / "unlocated-out" / "recommendation.md").read_text(encoding="utf-8")
        check("CLI unlocated evidence exits 4 and appears in human report",
              proc.returncode == 4 and "evidence.locator_missing" in text and "not a success probability" in text)

        path = ROOT / "examples" / "spec.json"
        proc = subprocess.run([sys.executable, "-I", str(HERE / "compare_cli.py"), "--spec", str(path),
                               "--out", str(tmp / "isolated-out")], cwd=tmp, capture_output=True, text=True, timeout=30)
        isolated = json.loads((tmp / "isolated-out" / "result.json").read_text(encoding="utf-8"))
        check("documented CLI works under isolated Python outside package cwd",
              proc.returncode == 0 and isolated["status"] == "clean" and not proc.stderr, proc.stderr)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--report")
    args = parser.parse_args()
    test_engine()
    test_cli()
    passed = sum(x["passed"] for x in RESULTS)
    report = {"suite": "v2-score-impact-regressions/v1", "engine_schema": E.SCHEMA,
              "total": len(RESULTS), "passed": passed, "failed": len(RESULTS) - passed,
              "checks": RESULTS}
    text = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.report:
        Path(args.report).write_text(text, encoding="utf-8")
    print(json.dumps({"total": len(RESULTS), "passed": passed, "failed": len(RESULTS) - passed}))
    for item in RESULTS:
        if not item["passed"]:
            print("FAIL", item["name"], item["detail"])
    return 0 if passed == len(RESULTS) else 1


if __name__ == "__main__":
    raise SystemExit(main())
