"""Regression tests for v2.1 cross-language alignment, recall and failure fixes.

All inputs are synthetic fixtures. No official answers, network or MT service.
"""
from __future__ import annotations

import copy
import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import case_common as C  # noqa: E402
import crosslang as E  # noqa: E402

ROOT = HERE.parent
BASE = json.loads((ROOT / "examples" / "case.json").read_text(encoding="utf-8"))
CLI = HERE / "crosslang_cli.py"


def run(case):
    return E.analyze(C.merged_spec(copy.deepcopy(case)), ROOT / "examples")


def invoke(tmp, case, name="case"):
    path = tmp / f"{name}.json"
    path.write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
    out = tmp / f"{name}-out"
    proc = subprocess.run([sys.executable, "-I", "-X", "utf8", str(CLI), "--case", str(path), "--out", str(out)],
                          capture_output=True, text=True, timeout=90)
    result = json.loads((out / "result.json").read_text(encoding="utf-8"))
    return proc, result, out


def test_opt_in_inflections_and_accent_folding(tmp, name):
    case = copy.deepcopy(BASE)
    case["concepts"] = [{"id": "cell-death", "terms": {"pt": [{"term": "piroptose", "kind": "preferred"}],
                                                        "en": ["pyroptosis"]},
                         "matching": {"accent_insensitive": True, "inflections": True}}]
    case["documents"] = [{"id": "v1", "language": "pt", "work_id": "w1", "text": "Piroptoses foram medidas."},
                         {"id": "v2", "language": "en", "work_id": "w2", "text": "Pyroptotic cells were measured."}]
    case["reference_set"] = [{"ref_id": "r1", "work_id": "w1"}, {"ref_id": "r2", "work_id": "w2"}]
    r = run(case)
    strict = copy.deepcopy(case)
    strict["concepts"][0].pop("matching")
    assert not [h for q in run(strict)["query_results"] if q["query_id"] == "pt-combined" for h in q["hits"]]
    hits = [h for q in r["query_results"] if q["query_id"] == "pt-combined" for h in q["hits"]]
    assert [h["doc_id"] for h in hits] == ["v1"]
    quote = hits[0]["evidence"][0]
    assert quote["quote"] == "Piroptoses" and quote["locator"]["start"] == 0
    assert quote["match_mode"]["inflections"] is True
    assert r["known_set_evaluation"]["after"]["known_set_recall"] == 0.5  # unmatched English reference remains missed
    assert not [h for q in r["query_results"] if q["query_id"] == "en-combined" for h in q["hits"]]


def test_accent_fold_offsets_are_original(tmp, name):
    text = "Piroptose, piroptose."
    spans = C.term_occurrences(text, "PIRÓPTOSE", accent_insensitive=True)
    assert [text[s:e] for s, e in spans] == ["Piroptose", "piroptose"]
    assert C.term_occurrences(text, "piroptose", accent_insensitive=True, inflections=True)
    assert not C.term_occurrences("pyroptosisx", "pyroptosis", inflections=True)


def test_frequent_concept_cannot_hide_other_evidence(tmp, name):
    case = copy.deepcopy(BASE)
    case["documents"] = [{"id": "v1", "language": "pt", "work_id": "w1", "abstract_only": True,
                          "abstract": "piroptose " * 30 + "gasdermina"}]
    case["reference_set"] = [{"ref_id": "r1", "work_id": "w1"}]
    r = run(case)
    hit = next(h for q in r["query_results"] if q["query_id"] == "pt-combined" for h in q["hits"])
    terms = {ev["term"] for ev in hit["evidence"]}
    assert "piroptose" in terms and "gasdermina" in terms


def test_source_not_in_targets_keeps_baseline_ranked(tmp, name):
    case = copy.deepcopy(BASE)
    case["target_languages"] = ["en"]
    r = run(case)
    ranked_ids = {row["work_id"] for row in r["ranked_results"]}
    assert ranked_ids == {"work:w1", "work:w2", "work:w3"}
    assert r["language_summary"][0]["language"] == "en"
    assert r["baseline_queries"] and r["status"] == "clean"


def test_ambiguous_term_not_silently_collapsed(tmp, name):
    case = copy.deepcopy(BASE)
    case["concepts"] = [{"id": "ambiguous", "terms": {"en": [
        {"term": "PCD", "kind": "ambiguous_abbreviation", "expansion": "programmed cell death"},
        {"term": "PCD", "kind": "ambiguous_abbreviation", "expansion": "primary ciliary dyskinesia"}]}}]
    r = run(case)
    terms = next(row["terms"] for row in r["concept_alignment"] if row["language"] == "en")
    assert len(terms) == 2 and {x["kind"] for x in terms} == {"ambiguous_abbreviation"}
    assert any(x["rule"] == "crosslang.ambiguous_abbreviation" for x in r["findings"])


def test_malformed_matching_policy_refuses(tmp, name):
    case = copy.deepcopy(BASE)
    case["concepts"][0]["matching"] = "yes"
    proc, result, _ = invoke(tmp, case, "bad-matching")
    assert proc.returncode == 5 and result["refusal"]["rule"] == "crosslang.matching_policy_invalid"
    assert "Traceback" not in proc.stderr


def test_refusal_status_block_mirrors_undetermined(tmp, name):
    case = copy.deepcopy(BASE)
    case["documents"] = []
    proc, result, _ = invoke(tmp, case, "refusal")
    assert proc.returncode == 5 and result["状态说明"]["运行状态"] == "undetermined"
    assert result["状态说明"]["权限或接口异常"][0]["rule"] == "crosslang.no_documents"


def test_contract_upgrade_status_block(tmp, name):
    case = copy.deepcopy(BASE)
    case["output_contract"] = ["case_id", "ranked_results", "状态说明", "unavailable_extra"]
    proc, result, _ = invoke(tmp, case, "contract")
    assert proc.returncode == 3 and result["运行状态"] == result["status"] == "review"
    assert result["状态说明"]["运行状态"] == "review"
    assert result["unavailable_extra"] is None


SCENARIOS = [
    ("opt_in_inflections_and_accent_folding", test_opt_in_inflections_and_accent_folding),
    ("accent_fold_offsets_are_original", test_accent_fold_offsets_are_original),
    ("frequent_concept_cannot_hide_other_evidence", test_frequent_concept_cannot_hide_other_evidence),
    ("source_not_in_targets_keeps_baseline_ranked", test_source_not_in_targets_keeps_baseline_ranked),
    ("ambiguous_term_not_silently_collapsed", test_ambiguous_term_not_silently_collapsed),
    ("malformed_matching_policy_refuses", test_malformed_matching_policy_refuses),
    ("refusal_status_block_mirrors_undetermined", test_refusal_status_block_mirrors_undetermined),
    ("contract_upgrade_status_block", test_contract_upgrade_status_block),
]


def main():
    rows = []
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        for scenario, fn in SCENARIOS:
            try:
                ok = fn(tmp, scenario) is not False
                why = "" if ok else "scenario returned False"
            except Exception as exc:
                ok, why = False, f"raised {type(exc).__name__}: {exc}"
            rows.append({"scenario": scenario, "pass": ok, "why": why})
            print(("PASS" if ok else "FAIL") + f"  {scenario:<58}{why}")
    passed = sum(row["pass"] for row in rows)
    C.write_json(HERE / "report_crosslang_improvements.json", {
        "schema_version": "crosslang-improvements-bench/v1", "fixture": "synthetic_not_official",
        "scenarios": rows, "totals": {"passed": passed, "of": len(rows)}})
    print(f"\n{passed}/{len(rows)} improvement scenarios pass")
    return 0 if passed == len(rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
