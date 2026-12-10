"""Positive and tamper-detection tests for the independent artifact reconciler."""
from __future__ import annotations

import copy
import csv
import json
import shutil
import sys
import tempfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
PKG = SCRIPTS.parent
sys.path.insert(0, str(SCRIPTS))
import trend_reconcile as R  # noqa: E402


def main() -> int:
    root = Path(tempfile.mkdtemp(prefix="p69_reconcile_"))
    fixture_out = root / "fixture"
    fixture_out.mkdir()
    # Minimal independent fixture; expected counts are hand-calculated.
    records = [
        {"record_id": "A", "year_used": "2018", "included_in_trends": "true", "topics": '["x","y"]', "locators": '["p.1"]'},
        {"record_id": "B", "year_used": "2018", "included_in_trends": "true", "topics": '["x"]', "locators": '["p.2"]'},
        {"record_id": "C", "year_used": "2020", "included_in_trends": "true", "topics": '["y"]', "locators": '["p.3"]'},
        {"record_id": "D", "year_used": "2021", "included_in_trends": "false", "topics": '["z"]', "locators": '["p.4"]'},
    ]
    fields = list(records[0])
    with (fixture_out / "evidence_matrix.csv").open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields); writer.writeheader(); writer.writerows(records)
    annual = [
        {"year": 2018, "count": 2, "absolute_change": "", "growth_rate": "", "moving_average_3": 2, "corpus_share": 2 / 3},
        {"year": 2019, "count": 0, "absolute_change": -2, "growth_rate": -1, "moving_average_3": 1, "corpus_share": 0},
        {"year": 2020, "count": 1, "absolute_change": 1, "growth_rate": "", "moving_average_3": 1, "corpus_share": 1 / 3},
    ]
    with (fixture_out / "annual_counts.csv").open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(annual[0])); writer.writeheader(); writer.writerows(annual)
    topic = []
    for name, counts in {"x": [2, 0, 0], "y": [1, 0, 1]}.items():
        for row, count in zip(annual, counts):
            topic.append({"topic": name, "year": row["year"], "count": count,
                          "annual_included_count": row["count"], "share": count / row["count"] if row["count"] else ""})
    with (fixture_out / "topic_year_matrix.csv").open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(topic[0])); writer.writeheader(); writer.writerows(topic)
    result = {"evidence_matrix": records, "topic_evolution": {"events": [{"event_id": "E", "evidence": [
        {"record_id": "A", "quote": "source text", "locator": "p.1"}]}]}, "research_gaps": []}
    (fixture_out / "result.json").write_text(json.dumps(result), encoding="utf-8")

    checks = []
    def run_case(name, mutate=None):
        out = root / name
        shutil.copytree(fixture_out, out)
        if mutate:
            mutate(out)
        report = R.reconcile(out / "evidence_matrix.csv", out / "annual_counts.csv", out / "topic_year_matrix.csv")
        checks.append({"case": name, "pass": report["status"] == ("fail" if mutate else "pass"),
                       "errors": [e["check"] for e in report["errors"][:5]]})

    def edit_csv(out, name, key, value):
        path = out / name
        with path.open(encoding="utf-8-sig", newline="") as fh:
            rows = list(csv.DictReader(fh)); fields = list(rows[0])
        rows[0][key] = value
        with path.open("w", encoding="utf-8-sig", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=fields); writer.writeheader(); writer.writerows(rows)

    run_case("01_valid_multi_label")
    run_case("02_tampered_annual_count", lambda o: edit_csv(o, "annual_counts.csv", "count", "9"))
    run_case("03_tampered_growth", lambda o: edit_csv(o, "annual_counts.csv", "growth_rate", "0"))
    run_case("04_tampered_topic_share", lambda o: edit_csv(o, "topic_year_matrix.csv", "annual_included_count", "99"))
    run_case("05_tampered_locator", lambda o: edit_csv(o, "evidence_matrix.csv", "locators", '["p.999"]'))
    passed = sum(x["pass"] for x in checks)
    report = {"schema_version": "trend-reconcile-bench/v2", "cases": checks,
              "totals": {"passed": passed, "of": len(checks)},
              "note": "Tampered artifacts must fail; no official benchmark score implied."}
    (SCRIPTS / "report_reconcile.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    for row in checks:
        print(f"{'PASS' if row['pass'] else 'FAIL'}  {row['case']:<32} errors={row['errors']}")
    print(f"\n{passed}/{len(checks)} reconciliation cases pass")
    return 0 if passed == len(checks) else 1


if __name__ == "__main__":
    raise SystemExit(main())
