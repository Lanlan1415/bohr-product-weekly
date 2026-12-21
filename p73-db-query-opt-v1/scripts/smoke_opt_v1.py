"""EXAMPLE ONLY: targeted statistic-tamper and stale-artifact smoke tests."""
from pathlib import Path
import hashlib
import json
import subprocess
import sys
import tempfile

ROOT = Path(r"C:\Users\lanlan\.zcode\workspace\1af5c7ed-669c-418e-b4a0-ea894ffa677f")
BASELINE = ROOT / "github_export" / "p73-db-query-content-v2"
OPT = ROOT / "p3work" / "stage" / "p73-db-query-opt-v1"
REPORT = OPT / "examples" / "opt-v1-smoke-report.json"


def main():
    sys.dont_write_bytecode = True
    report = {
        "schema_version": "scicode-opt-v1-smoke/v1",
        "synthetic_inputs": True,
        "example_only": True,
        "baseline": "github_export/p73-db-query-content-v2",
        "candidate": "p3work/stage/p73-db-query-opt-v1",
        "checks": {},
        "notes": [],
    }
    checks = report["checks"]
    with tempfile.TemporaryDirectory(prefix="p73-targeted-smoke-") as temporary:
        root = Path(temporary)
        case = root / "case.json"
        spec = root / "spec.json"
        case.write_text(json.dumps({
            "case_id": "example-only",
            "case_payload": "preserved",
            "output_contract": ["case_id", "status", "analysis_result",
                                "execution_result", "case_payload", "missing"],
        }), encoding="utf-8")
        data = root / "data.csv"
        data.write_text("x,y,g\n1,4,a\n3,6,a\n", encoding="utf-8")
        good = {
            "case_id": "example-only", "section": "scicode",
            "input": {"path": "data.csv", "format": "csv"},
            "columns": [{"name": "x", "type": "numeric"},
                        {"name": "y", "type": "numeric"},
                        {"name": "g", "type": "categorical"}],
            "metrics": ["x", "y"], "group_by": "g",
            "correlations": [["x", "y"]],
        }

        def invoke(package, out, mode="execute"):
            process = subprocess.run([
                sys.executable, "-I", "-B", str(package / "scripts" / "scicode.py"),
                "--case", str(case), "--spec", str(spec),
                "--out", str(out), "--mode", mode,
            ], capture_output=True, text=True, encoding="utf-8", timeout=30)
            result = json.loads((out / "result.json").read_text(encoding="utf-8"))
            return process, result

        spec.write_text(json.dumps(good), encoding="utf-8")
        process, result = invoke(BASELINE, root / "out")
        assert process.returncode == 0, process.stdout
        sys.path.insert(0, str(BASELINE / "scripts"))
        import validator

        analysis = json.loads(json.dumps(result["analysis_result"]))
        analysis["statistics"]["x"]["mean"] = 999.0
        validation, findings = validator.validate_result(
            analysis, good, root / "out", result["environment"]["code_sha256"],
            hashlib.sha256(data.read_bytes()).hexdigest())
        rules = {item["rule"] for item in findings}
        assert "validation.mean_recomputed.x" in rules, rules
        checks["tampered_mean_rejected"] = True
        report["notes"].append(
            "Tampered in-memory analysis statistics.x.mean=999.0 while cleaned.csv "
            "remained valid; validator emitted validation.mean_recomputed.x.")

        (root / "out" / "cleaned.csv").write_text(
            "x,y,g\n1,999,a\n3,999,a\n", encoding="utf-8")
        validation, _ = validator.validate_result(
            result["analysis_result"], good, root / "out",
            result["environment"]["code_sha256"], hashlib.sha256(data.read_bytes()).hexdigest())
        assert validation["status"] == "failed"
        checks["tampered_cleaned_csv_rejected"] = True

        spec.write_text(json.dumps(good), encoding="utf-8")
        process, result = invoke(OPT, root / "out")
        assert process.returncode == 0, process.stdout
        (root / "out" / "keep.txt").write_text("keep me", encoding="utf-8")
        spec.write_text("{bad", encoding="utf-8")
        _, result = invoke(OPT, root / "out")
        fixed = ["analysis.json", "extracted_rows.csv", "cleaned.csv",
                 "figure.svg", "execution-log.json"]
        checks["refusal_clears_fixed_artifacts"] = all(
            not (root / "out" / name).exists() for name in fixed)
        checks["refusal_no_old_analysis_promoted"] = (
            result["analysis_result"] is None and
            not result["execution_result"]["executed"])
        checks["unrelated_file_preserved"] = (
            (root / "out" / "keep.txt").read_text(encoding="utf-8") == "keep me")
        checks["case_contract_preserved"] = (
            result["case_id"] == "example-only" and
            result["case_payload"] == "preserved" and
            "missing" in result and result["missing"] is None)

        spec.write_text(json.dumps(good), encoding="utf-8")
        process, result = invoke(OPT, root / "out")
        assert process.returncode == 0, process.stdout
        _, result = invoke(OPT, root / "out", mode="generate")
        checks["generate_only_clears_fixed_artifacts"] = all(
            not (root / "out" / name).exists() for name in fixed)
        checks["generate_only_honest"] = (
            result["status"] == "generated" and
            not result["execution_result"]["executed"])

    report["passed"] = all(checks.values())
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
