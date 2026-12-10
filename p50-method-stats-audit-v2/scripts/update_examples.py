"""Generate labelled demonstration artifacts; never a formal case answer.

This script runs only the package's synthetic spec-stats.json fixture and writes
examples/result-stats-example.json plus scripts/validation-v3.json. It does not
read the official fixed cases and must not be represented as a score receipt.
"""
from __future__ import annotations

import json
import platform
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"


def main():
    out = ROOT / ".example-output"
    run = subprocess.run([sys.executable, str(SCRIPTS / "statsrun.py"),
                          "--spec", str(ROOT / "examples" / "spec-stats.json"),
                          "--out", str(out)], capture_output=True, text=True, timeout=60)
    result = json.loads((out / "result.json").read_text(encoding="utf-8"))
    if run.returncode != 0 or result["status"] != "clean" or result["findings"]:
        raise SystemExit(f"example must remain clean, got exit={run.returncode}: {run.stdout} {run.stderr}")
    result["_note"] = "示例输出：由 examples/spec-stats.json 的合成稿件实际运行生成，不是正式固定案例结果或评分。"
    (ROOT / "examples" / "result-stats-example.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    suites = []
    for filename in ("bench_statsrun.py", "bench_method.py", "bench_reproduce.py", "bench_sections.py"):
        proc = subprocess.run([sys.executable, str(SCRIPTS / filename)],
                              capture_output=True, text=True, timeout=120)
        report = SCRIPTS / filename.replace("bench_", "report_").replace(".py", ".json")
        payload = json.loads(report.read_text(encoding="utf-8")) if report.exists() else {}
        totals = payload.get("totals", {})
        suites.append({"script": filename, "exit_code": proc.returncode,
                       "passed": totals.get("passed"), "of": totals.get("of"),
                       "report": report.name})
        if proc.returncode != 0:
            print(proc.stdout)
            print(proc.stderr, file=sys.stderr)
            raise SystemExit(f"{filename} failed")
    paired = next(c for c in result["statistical_recalculations"] if c.get("type") == "paired_t")
    validation = {
        "schema_version": "method-statistics-validation/v3",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "python": platform.python_version(),
        "scope": "author-maintained synthetic regression suites and labelled example; not official scoring",
        "example": {"status": result["status"], "findings": len(result["findings"]),
                    "schema_version": result["schema_version"], "paired_t_p": paired["p_value"],
                    "paired_t_ci": paired["mean_difference_ci"]},
        "suites": suites,
        "totals": {"passed": sum(s["passed"] for s in suites), "of": sum(s["of"] for s in suites)},
        "changes": ["paired_t within-pair test", "diagnostic findings require explicit opt-in",
                    "raw regression refuses implicit complete cases", "quotation matching and process-error separation",
                    "p/CI decisions use recomputed values", "legacy suite regression retained"],
        "limits": ["No official fixed cases or base-agent comparison were run.",
                   "No platform score gain is claimed; the personal best remains external information."],
    }
    (SCRIPTS / "validation-v3.json").write_text(json.dumps(validation, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"example": result["status"], "validation": validation["totals"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
