"""Fair black-box regression: original p66 package versus this v2 package.

python -B -I -X utf8 scripts/test_improvements_v2.py
Each probe uses the same actual case for both CLIs.  These are author regression
fixtures, not organizer cases, formal scores, or claims of global recall gains.
"""
from __future__ import annotations

import copy
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
PACKAGE = HERE.parent
BASELINE = PACKAGE.parent / "p66-search-academic"
ENV = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1")


def run(package: Path, case: dict, out: Path):
    path = out.parent / (out.name + ".json")
    path.write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
    cli = package / "scripts" / "academic_cli.py"
    proc = subprocess.run([sys.executable, "-B", "-I", "-X", "utf8", str(cli),
                           "--case", str(path), "--out", str(out)],
                          cwd=out.parent, env=ENV, capture_output=True, text=True, timeout=120)
    result_path = out / "result.json"
    result = json.loads(result_path.read_text(encoding="utf-8")) if result_path.exists() else {}
    return proc, result


def record(identifier, title, abstract="", **extra):
    value = {"id": identifier, "title": title, "abstract": abstract,
             "authors": ["Synthetic Regression Author"], "year": 2024,
             "journal": "Synthetic Regression Record", "language": "en"}
    value.update(extra)
    return value


def case(records, **extra):
    value = {"case_id": "improvement-regression", "records": records,
             "output_contract": ["case_id", "检索结果", "证据记录", "状态说明", "candidate_set"]}
    value.update(extra)
    return value


def candidate_ids(result):
    return [x["record_id"] for x in result.get("candidate_set", [])]


def scenarios():
    return [
        ("quoted_query_keeps_unquoted_terms", case(
            [record("q1", "Attention methods", "protein folding methods")],
            queries=[{"query_id": "Q1", "query": 'TITLE_ABS:("attention" OR protein)'}]),
         lambda p, r: candidate_ids(r) == ["q1"] and "protein" in r["query_log"][0]["concepts"][0]["all_terms"]),
        ("latin_term_has_token_boundaries", case(
            [record("substring", "Attention mechanisms", "A study of ionic motion")],
            queries=[{"query_id": "Q1", "query": {"all": ["ion"], "not": []}}]),
         lambda p, r: candidate_ids(r) == [] and r["状态说明"]["空结果"]),
        ("seed_translation_rejects_substring_noise", case(
            [record("noise", "R signaling in normal cells", "normal cellular responses")],
            research_question="R signaling in normal cells"),
         lambda p, r: [c["concept_id"] for c in r["query_plan"]["concepts"]] == ["C01"]),
        ("member_only_abstract_recalls_group", case(
            [record("primary", "Protein folding benchmark", "primary text", doi="10.1234/synthetic-v2-a"),
             record("member", "Protein folding benchmark", "member-only attention benchmark", doi="10.1234/synthetic-v2-a")],
            queries=[{"query_id": "Q1", "query": {"all": ["attention"]}}]),
         lambda p, r: candidate_ids(r) == ["primary"] and len(r["candidate_set"][0]["retrieval_members"]) == 2),
        ("member_only_language_satisfies_scope", case(
            [record("primary", "Protein folding benchmark", "primary text", doi="10.1234/synthetic-v2-b", language="en"),
             record("member", "Protein folding benchmark", "member text", doi="10.1234/synthetic-v2-b", language="zh")],
            queries=[{"query_id": "Q1", "query": {"all": ["protein"]}}], languages=["zh"]),
         lambda p, r: candidate_ids(r) == ["primary"]),
        ("member_evidence_points_to_source_row", case(
            [record("primary", "Protein folding benchmark", "primary text", doi="10.1234/synthetic-v2-c"),
             record("member", "Protein folding benchmark", "member-only attention benchmark", doi="10.1234/synthetic-v2-c")],
            queries=[{"query_id": "Q1", "query": {"all": ["attention"]}}]),
         lambda p, r: any(e["quote"] == "attention" and e["record_id"] == "member" and
                          e["locator"]["dataset_row"] == 1 for e in r["candidate_set"][0]["evidence"])),
        ("member_year_can_satisfy_date_scope", case(
            [record("primary", "Protein folding benchmark", "primary text", doi="10.1234/synthetic-v2-d", year=2020),
             record("member", "Protein folding benchmark", "member text", doi="10.1234/synthetic-v2-d", year=2024)],
            queries=[{"query_id": "Q1", "query": {"all": ["protein"]}}], start_date="2022"),
         lambda p, r: candidate_ids(r) == ["primary"]),
        ("query_filter_cannot_widen_frozen_scope", case(
            [record("old", "Protein folding benchmark", "protein study", year=2020)],
            queries=[{"query_id": "Q1", "query": {"all": ["protein"]}, "start_date": "2019"}],
            start_date="2022"),
         lambda p, r: p.returncode == 4 and r.get("refusal", {}).get("rule") == "academic.scope_widening_refused"),
        ("malformed_query_object_refused", case(
            [record("one", "Protein folding benchmark", "protein study")],
            queries=[{"query_id": "Q1", "query": {"all": "protein", "typo_field": []}}]),
         lambda p, r: p.returncode == 4 and r.get("refusal", {}).get("rule") == "academic.query_structure_invalid"),
        ("reversed_dates_refused", case(
            [record("one", "Protein folding benchmark", "protein study")],
            research_question="protein", start_date="2025", end_date="2024"),
         lambda p, r: p.returncode == 4 and r.get("refusal", {}).get("rule") == "retrieval.invalid_temporal_boundary"),
        ("malformed_language_list_refused", case(
            [record("one", "Protein folding benchmark", "protein study")],
            research_question="protein", languages=["en", 42]),
         lambda p, r: p.returncode == 4 and r.get("refusal", {}).get("rule") == "retrieval.invalid_language_boundary"),
        ("early_partial_contract_status_synchronized", case(
            [record("one", "Protein folding benchmark", "protein study")], research_question="protein",
            output_contract=["status", "status_missing"]),
         lambda p, r: p.returncode == 3 and r["status"] == r["状态说明"]["运行状态"] == "review"
         and r["status_missing"] is None and "academic.run_in_progress" not in {f["rule"] for f in r["findings"]}),
        ("clean_case_remains_clean", case(
            [record("one", "Protein folding benchmark", "protein study",
                    doi="10.1234/synthetic-v2-clean")], research_question="protein",
            output_contract=["检索结果", "证据记录", "状态说明"]),
         lambda p, r: p.returncode == 0 and r["status"] == "clean" and r["findings"] == []),
        ("declared_translation_still_recalls", case(
            [record("translated", "Solid-state electrolyte interfaces", "grain boundary ionic conductivity")],
            research_question="固态电解质晶界", concepts=[
                {"id": "object", "label": "固态电解质", "terms": ["固态电解质"], "translations": {"en": ["solid-state electrolyte"]}},
                {"id": "mechanism", "label": "晶界", "terms": ["晶界"], "synonyms": ["grain boundary"]}]),
         lambda p, r: candidate_ids(r) == ["translated"]),
    ]


def main():
    rows = []
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        for index, (name, value, predicate) in enumerate(scenarios()):
            row = {"scenario": name}
            for label, package in (("original", BASELINE), ("v2", PACKAGE)):
                proc, result = run(package, copy.deepcopy(value), tmp / f"{index}-{label}")
                try:
                    passed = bool(predicate(proc, result))
                    why = "" if passed else f"exit={proc.returncode}, candidates={candidate_ids(result)}"
                except Exception as exc:
                    passed, why = False, f"{type(exc).__name__}: {exc}"
                row[label] = {"pass": passed, "why": why, "exit_code": proc.returncode}
            print(f"{name:<46} original={'PASS' if row['original']['pass'] else 'FAIL'} "
                  f"v2={'PASS' if row['v2']['pass'] else 'FAIL'}")
            if row["original"]["pass"] and row["v2"]["pass"]:
                row["effect"] = "guard_no_regression"
            elif not row["original"]["pass"] and row["v2"]["pass"]:
                row["effect"] = "fixed_in_v2"
            else:
                row["effect"] = "unexpected"
            rows.append(row)

        # A success followed by a refusal in the SAME output directory must not
        # expose previous candidates/query logs as if they belonged to this run.
        output = tmp / "reused-output"
        value = case([record("one", "Protein folding benchmark", "protein study")],
                     research_question="protein", queries=[{"query_id": "Q1", "query": {"all": ["protein"]}}])
        run(PACKAGE, value, output)
        failed = case([record("one", "Protein folding benchmark", "protein study")],
                      queries=[{"query_id": "Q1", "query": {"all": "protein", "unexpected": []}}])
        proc, result = run(PACKAGE, failed, output)
        stale_free = (proc.returncode == 4 and result.get("candidate_set") == [] and
                      json.loads((output / "candidate_set.json").read_text(encoding="utf-8")) == [] and
                      json.loads((output / "query_log.json").read_text(encoding="utf-8")) == [])
        original_proc, _ = run(BASELINE, value, tmp / "original-reused")
        run(BASELINE, failed, tmp / "original-reused")
        original_stale_free = (original_proc.returncode == 0 and
                               json.loads((tmp / "original-reused" / "candidate_set.json").read_text(encoding="utf-8")) == [])
        rows.append({"scenario": "refusal_replaces_prior_run_artifacts", "effect": "fixed_in_v2" if stale_free else "unexpected",
                     "original": {"pass": original_stale_free, "exit_code": 0},
                     "v2": {"pass": stale_free, "exit_code": proc.returncode}})
        print(f"{'refusal_replaces_prior_run_artifacts':<46} "
              f"original={'PASS' if original_stale_free else 'FAIL'} v2={'PASS' if stale_free else 'FAIL'}")

    for label in ("original", "v2"):
        print(f"{label}: {sum(r[label]['pass'] for r in rows)}/{len(rows)}")
    report = {"schema_version": "academic-search-v2-improvements/v1", "official_score": False,
              "comparison": "identical cases through original p66-search-academic and copied v2 CLIs",
              "baseline_package": str(BASELINE), "v2_package": str(PACKAGE),
              "scenarios": rows,
              "totals": {"original_passed": sum(r["original"]["pass"] for r in rows),
                         "v2_passed": sum(r["v2"]["pass"] for r in rows), "of": len(rows),
                         "fixed_in_v2": sum(r["effect"] == "fixed_in_v2" for r in rows),
                         "guards_no_regression": sum(r["effect"] == "guard_no_regression" for r in rows)}}
    (HERE / "report_improvements_v2.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0 if all(r["v2"]["pass"] for r in rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
