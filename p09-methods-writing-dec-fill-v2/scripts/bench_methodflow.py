"""End-to-end method/evidence bench; all scientific fixtures are synthetic examples."""
from __future__ import annotations

import copy
import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import methodflow as M  # noqa: E402

CONFIG = {
    "experiment": {
        "design": "randomized controlled", "variables": {"independent": "coating", "outcome": "uptake"},
        "control": {"name": "uncoated", "version": "v1"},
        "equipment": {"name": "Microscope X", "manufacturer": "Acme"},
        "dataset": {"name": "Cells2025", "version": "v1.2", "split": "80/20", "preprocessing": "filter"},
        "sample_size": 6, "replicates": 3, "randomization": "computer allocation",
        "blinding": "outcome assessors", "statistics": {"test": "t-test", "alpha": 0.05},
        "ethics": {"approval": "IRB-42", "consent": "written"}, "safety": "BSL-1",
        "reproducibility": {"commit": "abc123", "environment": "python 3.11", "seed": 42,
                             "data_version": "v1.2"},
        "parameters": {"learning_rate": 0.001, "batch_size": 32},
        "limitation": "small sample limits generalisation"
    }
}
PROSE = """# Methods
We used a randomized controlled design with coating and uncoated control.
Samples were prepared at 25 °C for 30 min with n = 6 and 3 independent replicates.
We trained with learning_rate 0.001 and batch_size 32 using random seed 42.
Cells2025 v1.2 was split 80/20; outcomes were compared with a t-test.
"""


def main() -> int:
    rows = []
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)

        def fixture(name, prose=PROSE):
            d = root / name; d.mkdir()
            (d / "config.json").write_text(json.dumps(CONFIG), encoding="utf-8")
            (d / "protocol.md").write_text("1. Prepare samples at 25 °C for 30 min.\n"
                                           "2. Record the outcome for each sample.\n", encoding="utf-8")
            (d / "methods.md").write_text(prose, encoding="utf-8")
            case = {"case_id": f"methods-{name}", "command": "python train.py --config config.json",
                    "materials": {"config": "config.json", "protocol": "protocol.md", "prose": "methods.md"},
                    "output_contract": {"case_id": "id", "status": "engine", "parameter_table": "engine",
                                        "coverage": "engine", "case_value": "case", "unknown": "unknown"},
                    "case_value": {"keep": True}}
            cp = d / "case.json"; cp.write_text(json.dumps(case), encoding="utf-8")
            return d, cp, case

        def run(name, mutator=None, expected_status=None, expected_rc=None, expected_rules=()):
            d, cp, case = fixture(name)
            if mutator:
                mutator(d, cp, case)
            result, rc = M.build(M.load_case(cp, None), cp, d, "", d, d / "out")
            fired = {f["rule"] for f in result["findings"]}
            ok = all(rule in fired for rule in expected_rules)
            if expected_status:
                ok = ok and result["status"] == expected_status
            if expected_rc is not None:
                ok = ok and rc == expected_rc
            rows.append({"scenario": name, "pass": ok, "status": result["status"], "exit": rc,
                         "fired": sorted(fired)})
            return d, cp, case, result, rc

        d, cp, case, r, rc = run("complete_evidence_clean", expected_status="success", expected_rc=0)
        rows[-1]["pass"] = rows[-1]["pass"] and len(r["steps"]) == 2 \
            and all(x["state"] != "missing" for x in r["coverage"]) \
            and r["case_value"] == {"keep": True} and r["unknown"] is None \
            and not r["number_audit"]["unsupported"]

        def unsupported(d, cp, case):
            (d / "methods.md").write_text(PROSE + "The fabricated accuracy was 99.6.\n", encoding="utf-8")
        run("unsupported_number_blocked", unsupported, "partial", 4, ["methods.unsupported_prose_number"])

        def params_only(d, cp, case):
            (d / "protocol.md").unlink()
            case["materials"].pop("protocol")
            # Remove the sentence whose only evidence was the deleted protocol;
            # this isolates the steps-vs-parameters assertion from numeric support.
            (d / "methods.md").write_text(PROSE.replace(
                "Samples were prepared at 25 °C for 30 min with n = 6 and 3 independent replicates.\n",
                "We analysed n = 6 samples with 3 independent replicates.\n"), encoding="utf-8")
            cp.write_text(json.dumps(case), encoding="utf-8")
        d, cp, case, r, rc = run("parameters_are_not_steps", params_only, "partial", 3)
        rows[-1]["pass"] = rows[-1]["pass"] and r["steps"] == [] \
            and any(x["category"] == "steps" and x["state"] == "missing" for x in r["coverage"])

        def seed_not_randomisation(d, cp, case):
            cfg = copy.deepcopy(CONFIG); cfg["experiment"].pop("randomization"); cfg["experiment"].pop("blinding")
            (d / "config.json").write_text(json.dumps(cfg), encoding="utf-8")
        d, cp, case, r, rc = run("rng_seed_not_allocation", seed_not_randomisation, "partial", 3)
        rows[-1]["pass"] = rows[-1]["pass"] and any(
            x["category"] == "randomization_blinding" and x["state"] == "missing" for x in r["coverage"])

        def justified_na(d, cp, case):
            cfg = copy.deepcopy(CONFIG); cfg["experiment"].pop("randomization"); cfg["experiment"].pop("blinding")
            (d / "config.json").write_text(json.dumps(cfg), encoding="utf-8")
            case["coverage_overrides"] = {"randomization_blinding": {
                "status": "not_applicable", "rationale": "computational fixed-split benchmark; no allocation or assessor",
                "source": "task.md fixed dataset protocol"}}
            cp.write_text(json.dumps(case), encoding="utf-8")
        d, cp, case, r, rc = run("not_applicable_requires_source", justified_na, "success", 0)
        rows[-1]["pass"] = rows[-1]["pass"] and any(
            x["category"] == "randomization_blinding" and x["state"] == "not_applicable" for x in r["coverage"])

        def unjustified_na(d, cp, case):
            cfg = copy.deepcopy(CONFIG); cfg["experiment"].pop("randomization"); cfg["experiment"].pop("blinding")
            (d / "config.json").write_text(json.dumps(cfg), encoding="utf-8")
            case["coverage_overrides"] = {"randomization_blinding": {"status": "not_applicable"}}
            cp.write_text(json.dumps(case), encoding="utf-8")
        run("unjustified_na_rejected", unjustified_na, "partial", 3, ["methods.coverage_gap"])

        def conflict(d, cp, case):
            (d / "second.json").write_text('{"experiment":{"reproducibility":{"seed": 43}}}', encoding="utf-8")
            case["materials"]["logs"] = "second.json"; cp.write_text(json.dumps(case), encoding="utf-8")
        run("same_key_conflict", conflict, "partial", 4, ["methods.parameter_conflict"])

        def missing_prose(d, cp, case):
            (d / "methods.md").unlink()
        run("missing_prose_partial", missing_prose, "partial", 3, ["methods.prose_missing"])

        def missing_config(d, cp, case):
            case["materials"]["config"] = "absent.json"; cp.write_text(json.dumps(case), encoding="utf-8")
        run("missing_declared_config_refused", missing_config, "refused", 5, ["methods.input_unreadable"])

        # Nested JSON extraction uses full dotted paths and keeps locators.
        nested = M.extract_json(CONFIG, root / "virtual.json")
        ok = any(x["name"] == "experiment.parameters.learning_rate" and x["value"] == 0.001
                 and x["locator"].startswith("JSON path") for x in nested)
        rows.append({"scenario": "nested_config_with_locator", "pass": ok, "fired": []})

        # CLI malformed case: structured exit 5 and no traceback.
        d, cp, case = fixture("bad_json"); cp.write_text("{broken", encoding="utf-8")
        p = subprocess.run([sys.executable, "-B", "-I", str(HERE / "methodflow.py"), "--case", str(cp),
                            "--input-root", str(d), "--work", str(d), "--out", str(d / "badout")],
                           capture_output=True, text=True, timeout=30)
        try:
            refused = json.loads((d / "badout" / "result.json").read_text(encoding="utf-8"))
            # A malformed case cannot reveal its own contract fields; refusal still
            # includes the top-level id slot and never fabricates those unknown names.
            ok = p.returncode == 5 and refused["status"] == "refused" and "Traceback" not in p.stderr \
                and "case_id" in refused and refused["case_id"] == "unknown"
        except Exception:
            ok = False
        rows.append({"scenario": "malformed_case_structured_refusal", "pass": ok, "fired": []})

        # Idempotency and engine-over-case contract precedence through the actual CLI.
        d, cp, case = fixture("idempotent"); case["status"] = "pretend-success"
        cp.write_text(json.dumps(case), encoding="utf-8")
        cmd = [sys.executable, "-B", "-I", str(HERE / "methodflow.py"), "--case", str(cp),
               "--input-root", str(d), "--work", str(d), "--out", str(d / "out")]
        a = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        first = (d / "out" / "result.json").read_bytes()
        b = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        second = (d / "out" / "result.json").read_bytes()
        payload = json.loads(first)
        ok = (a.returncode == b.returncode == 0 and first == second and payload["status"] == "success"
              and "Traceback" not in a.stderr + b.stderr)
        rows.append({"scenario": "cli_idempotency_engine_precedence", "pass": ok, "fired": []})

        # December recovery: missing prose is still missing, but now produces a deterministic,
        # source-located draft rather than an empty artifact. No values may be invented.
        def no_prose_recovery(d, cp, case):
            (d / "methods.md").unlink()
        d, cp, case, r, rc = run("missing_prose_recovery_draft", no_prose_recovery, "partial", 3,
                                 ["methods.prose_missing"])
        rows[-1]["pass"] = rows[-1]["pass"] and "recovery draft" in r["prose"].lower() \
            and "## Methods" in r["prose"] and "## Experimental settings" in r["prose"] \
            and "config.json" in r["prose"] and "°C" in r["prose"] \
            and not r["number_audit"]["unsupported"] \
            and any(x["recovery_draft_written"] for x in r["findings"]
                    if x["rule"] == "methods.prose_missing") \
            and (d / "out" / "methods.md").read_bytes() == r["prose"].encode("utf-8") \
            and (d / "methods.md").read_bytes() == r["prose"].encode("utf-8")
        again = M.build(M.load_case(cp, None), cp, d, "", d, d / "out")
        rows[-1]["pass"] = rows[-1]["pass"] and again[1] == 3 \
            and again[0]["prose"] == r["prose"] \
            and any(x["rule"] == "methods.prose_missing" for x in again[0]["findings"])
        rows[-1]["pass"] = rows[-1]["pass"] and "°C" in r["prose"]

        # A declared prose path may be an unreadable directory. Persistence falls back to the
        # work directory and retains the unreadable-source gap without a traceback.
        def prose_is_directory(d, cp, case):
            (d / "methods.md").unlink()
            (d / "methods.md").mkdir()
        d, cp, case, r, rc = run("unreadable_prose_work_fallback", prose_is_directory, "partial", 3,
                                 ["methods.prose_missing"])
        rows[-1]["pass"] = rows[-1]["pass"] and (d / "methods-recovery.md").exists() \
            and any("unreadable" in str(x).lower() for x in r["limits"]) \
            and (d / "out" / "methods.md").exists()

        # The fixed documented command omits the optional spec entirely and still runs.
        d, cp, case = fixture("absent_optional_spec")
        p = subprocess.run([sys.executable, "-B", "-I", str(HERE / "methodflow.py"), "--case", str(cp),
                            "--input-root", str(d), "--work", str(d), "--out", str(d / "out")],
                           capture_output=True, text=True, timeout=30)
        ok = p.returncode == 0 and "Traceback" not in p.stderr
        rows.append({"scenario": "minimal_cli_without_optional_spec", "pass": ok, "fired": []})

        # A source read failure must become a named gap, not a fabricated parameter row.
        def source_read_failure(d, cp, case):
            (d / "protocol.md").unlink()
            (d / "protocol.md").mkdir()
            (d / "methods.md").write_text(PROSE.replace(
                "Samples were prepared at 25 °C for 30 min with n = 6 and 3 independent replicates.\n",
                "We analysed n = 6 samples with 3 independent replicates.\n"), encoding="utf-8")
        d, cp, case, r, rc = run("unreadable_source_named_gap", source_read_failure, "partial", 3)
        rows[-1]["pass"] = rows[-1]["pass"] and any(
            x["category"] == "material_readability" for x in r["gap_analysis"]) \
            and any("protocol.md" in str(x) for x in r["limits"])

        # Inject the same broad exception class named in the 139505 receipt. The CLI must
        # contain it, return a structured refusal, and never leak a traceback.
        d, cp, case = fixture("runtime_error_boundary")
        probe = (
            "import sys\n"
            f"sys.path.insert(0,{str(HERE)!r})\n"
            "import methodflow\n"
            "def fail(*a,**k):\n    raise RuntimeError('injected public regression probe')\n"
            "methodflow.build=fail\n"
            "sys.exit(methodflow.main(['--case',sys.argv[1],'--input-root',sys.argv[2],"
            "'--work',sys.argv[3],'--out',sys.argv[4]]))\n"
        )
        p = subprocess.run([sys.executable, "-B", "-I", "-c", probe, str(cp), str(d), str(d),
                            str(d / "out")], capture_output=True, text=True, timeout=30)
        try:
            refused = json.loads((d / "out" / "result.json").read_text(encoding="utf-8"))
            ok = p.returncode == 5 and refused["status"] == "refused" \
                and "RuntimeError" in refused["status_reason"] and "Traceback" not in p.stderr
        except Exception:
            ok = False
        rows.append({"scenario": "runtime_error_contained_without_traceback", "pass": ok, "fired": []})

        # December v2: an unusable output directory must not make refusal handling itself crash.
        d, cp, case = fixture("unusable_output_refusal")
        (d / "blocked-out").write_text("not a directory", encoding="utf-8")
        p = subprocess.run([sys.executable, "-B", "-I", str(HERE / "methodflow.py"), "--case", str(cp),
                            "--input-root", str(d), "--work", str(d), "--out", str(d / "blocked-out")],
                           capture_output=True, text=True, timeout=30)
        ok = p.returncode == 5 and "Traceback" not in p.stderr and '"wrote": false' in p.stdout
        rows.append({"scenario": "unusable_output_refusal_no_traceback", "pass": ok, "fired": []})

        # December v2: a non-object contract is a clean validation error, not an AttributeError.
        d, cp, case = fixture("invalid_contract_shape")
        result = d / "result.json"
        result.write_text(json.dumps({"case_id": "synthetic", "status": "success", "status_reason": "synthetic",
                                      "sources": [], "uncertainty": [], "change_records": [],
                                      "parameter_table": [], "datasets": [], "steps": []}), encoding="utf-8")
        bad_contract = d / "bad-contract.json"
        bad_contract.write_text("[]", encoding="utf-8")
        p = subprocess.run([sys.executable, "-B", "-I", str(HERE / "validate_result.py"), str(result),
                            "--contract", str(bad_contract)], capture_output=True, text=True, timeout=30)
        ok = p.returncode == 1 and "contract must be a JSON object" in p.stdout and "Traceback" not in p.stderr
        rows.append({"scenario": "invalid_contract_shape_clean_error", "pass": ok, "fired": []})

    for row in rows:
        print(("PASS" if row["pass"] else "FAIL") + f"  {row['scenario']:<40} {row.get('fired', [])}")
    passed = sum(bool(x["pass"]) for x in rows)
    report = {"schema_version": "methodflow-bench/v1", "scenarios": rows,
              "totals": {"passed": passed, "of": len(rows)}}
    (HERE / "report_methodflow.json").write_text(json.dumps(report, ensure_ascii=False, indent=2),
                                                  encoding="utf-8")
    print(f"\n{passed}/{len(rows)} pass")
    return 0 if passed == len(rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
