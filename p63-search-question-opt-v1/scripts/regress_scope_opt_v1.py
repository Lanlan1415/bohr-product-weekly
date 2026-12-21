"""EXAMPLE ONLY regressions for v2.3 scope inheritance; no official cases/scores.

Run: python -B -I -X utf8 scripts/regress_scope_opt_v1.py
All records below are explicitly synthetic fixtures, not expected answers.
"""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import question_engine as E  # noqa: E402
import retrieval_common as C  # noqa: E402

ROOT = HERE.parent


def record(identifier: str, title: str, abstract: str) -> dict:
    return {"id": identifier, "source": "EXAMPLE ONLY synthetic scope regression fixture",
            "title": title, "abstract": abstract, "year": 2024, "language": "en",
            "journal": "EXAMPLE ONLY", "note": "Not a real paper, organizer case, or answer."}


def case(records: list[dict], **updates) -> dict:
    value = {"case_id": "example-scope-opt-v1", "research_question": "synthetic scope question",
             "records": records, "output_contract": ["case_id", "检索结果", "证据记录", "状态说明"]}
    value.update(updates)
    return value


def build(value: dict) -> dict:
    return E.build_result(value, ROOT / "examples")


def concepts_by_id(sub: dict) -> dict:
    return {c["concept_id"]: c for c in sub["concepts"]}


def test_empty_local_list_keeps_population_gate() -> bool:
    value = case([
        record("in-scope", "adult synthetic treatment outcome", "adult treatment outcome"),
        record("out-of-scope", "pediatric synthetic treatment outcome", "pediatric treatment outcome"),
    ], concepts=[
        {"id": "population", "label": "adults", "role": "population", "terms": ["adult"], "required": True},
        {"id": "intervention", "label": "treatment", "role": "intervention", "terms": ["treatment"]},
    ], subquestions=[{"id": "S1", "question": "treatment outcome", "required": True, "concepts": []}])
    result = build(value)
    sub = result["subquestion_results"][0]
    concepts = concepts_by_id(sub)
    return (sub["status"] == "answered" and set(concepts) == {"population"}
            and concepts["population"]["role"] == "population"
            and [e["record_id"] for e in sub["direct_evidence"]] == ["in-scope"]
            and sub["scope_inheritance"]["inherited_concept_ids"] == ["population"]
            and len(result["query_log"]) == 1
            and result["query_log"][0]["boolean_logic"]["between_concepts"] == "AND")


def test_facet_dict_container_inherits_population() -> bool:
    value = case([record("joint", "adult treatment outcome", "adult treatment outcome")],
                 concept_groups={
                     "population": {"id": "population", "label": "adults", "terms": ["adult"], "required": True},
                     "intervention": {"id": "intervention", "label": "treatment", "terms": ["treatment"]},
                 }, subquestions=[{"id": "S1", "question": "outcome", "facets": {
                     "outcome": {"id": "outcome", "label": "outcome", "terms": ["outcome"], "required": True}
                 }}])
    result = build(value)
    sub = result["subquestion_results"][0]
    concepts = concepts_by_id(sub)
    return (sub["status"] == "answered" and concepts["population"]["role"] == "population"
            and concepts["population"]["required"] is True
            and concepts["outcome"]["required"] is True
            and result["query_log"][0]["joint_gate"]["required_concept_ids"] == ["population", "outcome"])


def test_optional_facet_not_required_gate() -> bool:
    value = case([
        record("required-only", "adult treatment", "adult treatment"),
        record("with-optional", "adult treatment outcome", "adult treatment outcome"),
    ], concepts=[{"id": "population", "label": "adults", "role": "population", "terms": ["adult"], "required": True}],
        subquestions=[{"id": "S1", "question": "treatment", "concepts": [
            {"id": "treatment", "label": "treatment", "role": "intervention", "terms": ["treatment"], "required": True},
            {"id": "outcome", "label": "outcome", "role": "outcome", "terms": ["outcome"], "required": False},
        ]}])
    result = build(value)
    sub = result["subquestion_results"][0]
    log = result["query_log"][0]
    selected_records = {e["record_id"] for e in sub["direct_evidence"]}
    return (sub["status"] == "answered" and selected_records == {"required-only", "with-optional"}
            and log["boolean_logic"]["between_concepts"] == "AND"
            and log["optional_concept_ids"] == ["outcome"]
            and log["joint_gate"]["required_concept_ids"] == ["population", "treatment"]
            and sub["scope_inheritance"]["declared_optional_concept_ids"] == ["outcome"])


def test_single_facet_diagnostic_never_promoted() -> bool:
    value = case([record("single", "adult treatment", "adult treatment")],
                 concepts=[{"id": "population", "label": "adults", "role": "population", "terms": ["adult"], "required": True}],
                 subquestions=[{"id": "S1", "question": "missing outcome", "concepts": [
                     {"id": "outcome", "label": "outcome", "role": "outcome", "terms": ["outcome"], "required": True}
                 ]}])
    result = build(value)
    sub = result["subquestion_results"][0]
    joint = [q for q in result["query_log"] if q["round"] == "R01"][0]
    diagnostics = [q for q in result["query_log"] if q["round"] == "R02"]
    return (sub["status"] == "bounded_gap_partial_facets_only"
            and sub["direct_answer_work_ids"] == [] and sub["partial_diagnostic_work_ids"]
            and result["candidate_set"] == [] and joint["local_snapshot_hit_count"] == 0
            and diagnostics and any(q["hits"] for q in diagnostics)
            and all(q["diagnostic_partial_only"] for q in diagnostics)
            and all(hit["diagnostic_partial_only"] for q in diagnostics for hit in q["hits"])
            and result["stop_decision"]["status"] == "bounded_local_stop_review_required"
            and result["证据记录"]["停止理由"] == result["stop_decision"])


def test_optional_only_concepts_cannot_answer() -> bool:
    value = case([record("optional", "adult treatment", "adult treatment")],
                 concepts=[{"id": "population", "label": "adults", "role": "population", "terms": ["adult"], "required": False}],
                 subquestions=[{"id": "S1", "question": "treatment", "concepts": [
                     {"id": "treatment", "label": "treatment", "role": "intervention", "terms": ["treatment"], "required": False}
                 ]}])
    result = build(value)
    sub = result["subquestion_results"][0]
    return (sub["status"].startswith("bounded_gap") and sub["direct_answer_work_ids"] == []
            and result["candidate_set"] == [] and result["query_log"][0]["hits"]
            and result["query_log"][0]["joint_gate"]["can_supply_direct_answer"] is False
            and result["query_log"][0]["optional_concept_ids"] == ["population", "treatment"])


def test_frozen_query_is_not_broadened() -> bool:
    value = case([record("frozen", "adult treatment", "adult treatment")],
                 concepts=[{"id": "population", "label": "adults", "role": "population", "terms": ["adult"], "required": True}],
                 subquestions=[{"id": "S1", "question": "frozen", "concepts": [],
                                "query": {"all": ["treatment"]}}])
    result = build(value)
    sub = result["subquestion_results"][0]
    return (sub["status"] == "answered" and sub["concepts"] == []
            and result["query_log"][0]["original_query"] == {"all": ["treatment"]}
            and result["query_log"][0]["required_concept_ids"] == [result["query_log"][0]["concepts"][0]["concept_id"]]
            and sub["scope_inheritance"]["mode"] == "frozen_query_not_broadened")


def test_quotes_dedup_and_contract_preserved() -> bool:
    base = record("duplicate", "adult treatment outcome", "adult treatment outcome")
    duplicate = copy.deepcopy(base)
    duplicate["id"] = "duplicate-export"
    value = case([base, duplicate], concepts=[
        {"id": "population", "label": "adults", "role": "population", "terms": ["adult"], "required": True},
    ], subquestions=[{"id": "S1", "question": "treatment outcome", "concepts": [
        {"id": "treatment", "label": "treatment", "role": "intervention", "terms": ["treatment"], "required": True},
        {"id": "outcome", "label": "outcome", "role": "outcome", "terms": ["outcome"], "required": True},
    ]}], output_contract={"case_id": {}, "检索结果": {}, "证据记录": {}, "状态说明": {}, "caller_field": {}},
        caller_field="preserved")
    result = build(value)
    works, _, _ = C.deduplicate(C.load_records(C.merged_spec(value), ROOT / "examples"))
    by_id = {w["work_id"]: w for w in works}
    checks = []
    for sub in result["subquestion_results"]:
        for hit in sub["direct_evidence"]:
            for ev in hit["evidence"]:
                text = by_id[hit["work_id"]]["fields"][ev["field"]]
                loc = ev["locator"]
                checks.append(ev["status"] == "verbatim" and text[loc["start"]:loc["end"]] == ev["quote"])
    return (result["case_id"] == "example-scope-opt-v1" and result["caller_field"] == "preserved"
            and result["evidence_summary"]["source_export_records"] == 2
            and result["evidence_summary"]["deduplicated_works"] == 1
            and len(result["candidate_set"]) == 1 and checks and all(checks)
            and all(q["remote_hit_count"] is None for q in result["query_log"])
            and all(plan["execution_status"] == "planned_not_executed" for q in result["query_log"] for plan in q["source_queries"]))


def main() -> int:
    tests = [value for name, value in sorted(globals().items()) if name.startswith("test_") and callable(value)]
    rows = []
    for fn in tests:
        try:
            ok, why = bool(fn()), ""
        except Exception as exc:
            ok, why = False, f"{type(exc).__name__}: {exc}"
        rows.append({"scenario": fn.__name__, "pass": ok, "why": why})
        print(("PASS" if ok else "FAIL") + f"  {fn.__name__}" + (f"  {why}" if why else ""))
    passed = sum(row["pass"] for row in rows)
    report = {"schema_version": "question-search-scope-opt-v1-regression/v1", "example_only": True,
              "official_score": False, "scenarios": rows, "totals": {"passed": passed, "of": len(rows)}}
    (HERE / "report_scope_opt_v1.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"\n{passed}/{len(rows)} EXAMPLE ONLY scenarios pass")
    return 0 if passed == len(rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
