"""Public synthetic regression for the December stable cross-language package.

No official case, answer, score, network or translation service is used.
    python -I -X utf8 scripts/bench_dec_fill.py
"""
from __future__ import annotations

import copy
import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
CLI = HERE / "crosslang_cli.py"
BASE = json.loads((ROOT / "examples" / "case.json").read_text(encoding="utf-8"))


def invoke(tmp: Path, case=None, raw=None, name="case"):
    path = tmp / f"{name}.json"
    path.write_text(raw if raw is not None else json.dumps(case, ensure_ascii=False), encoding="utf-8")
    out = tmp / f"{name}-out"
    proc = subprocess.run([sys.executable, "-I", "-X", "utf8", str(CLI), "--case", str(path), "--out", str(out)],
                          capture_output=True, text=True, timeout=90)
    result = json.loads((out / "result.json").read_text(encoding="utf-8")) if (out / "result.json").exists() else {}
    return proc, result, out


def evidence_valid(result):
    docs = {doc["id"]: doc for doc in BASE["documents"]}
    for row in result["evidence_ledger"]:
        loc = row["locator"]
        text = docs[loc["document_id"]][loc["source_field"]]
        if text[loc["start"]:loc["end"]] != row["quote"]:
            return False
    return True


def example_and_quotes(tmp):
    proc, result, out = invoke(tmp, copy.deepcopy(BASE))
    recall = result["crosslingual_recall_gain"]
    return proc.returncode == 0 and result["status"] == "clean" \
        and result["deduplication"]["input_views"] == 6 \
        and result["deduplication"]["unique_views"] == 5 \
        and result["deduplication"]["exact_duplicates_removed"] == 1 \
        and result["deduplication"]["candidate_works"] == 3 \
        and recall["before"]["known_set_recall"] == 2 / 3 and recall["after"]["known_set_recall"] == 1 \
        and recall["marginal_gain"] == 1 and evidence_valid(result) \
        and all(result.get(field) is not None for field in result["output_contract"]) \
        and result["case_id"] == BASE["case_id"] \
        and sorted(p.name for p in out.iterdir()) == ["concept_alignment.json", "result.json"]


def determinism(tmp):
    _, _, out1 = invoke(tmp, copy.deepcopy(BASE), name="determinism-a")
    _, _, out2 = invoke(tmp, copy.deepcopy(BASE), name="determinism-b")
    return (out1 / "result.json").read_bytes() == (out2 / "result.json").read_bytes() \
        and (out1 / "concept_alignment.json").read_bytes() == (out2 / "concept_alignment.json").read_bytes()


def empty_language_query_is_review(tmp):
    case = copy.deepcopy(BASE)
    case["target_languages"] = ["pt", "en", "ja"]
    proc, result, _ = invoke(tmp, case)
    ja = [q for q in result["multilingual_queries"] if q["language"] == "ja"]
    return proc.returncode == 3 and any(g["rule"] == "crosslang.term_translation_missing" for g in result["findings"]) \
        and not ja and result["language_summary"]["ja"]["query_count"] == 0


def version_conflict_keeps_views(tmp):
    case = copy.deepcopy(BASE)
    case["documents"][2]["full_text"] = "Unrelated and conflicting publisher version text."
    proc, result, _ = invoke(tmp, case)
    return proc.returncode == 3 and result["deduplication"]["unique_views"] == 6 \
        and any(g["rule"] == "crosslang.version_conflict" for g in result["findings"])


def service_failure_keeps_controlled_terms(tmp):
    case = copy.deepcopy(BASE)
    case["translation_service_status"] = "failed: quota exhausted"
    proc, result, _ = invoke(tmp, case)
    return proc.returncode == 3 and any(g["rule"] == "crosslang.translation_service_unavailable" for g in result["findings"]) \
        and all(q["expression"] for q in result["multilingual_queries"]) \
        and result["deduplication"]["candidate_works"] == 3


def abstract_only_is_not_fulltext(tmp):
    _, result, _ = invoke(tmp, copy.deepcopy(BASE))
    work = next(w for w in result["candidate_set"] if w["work_id"] == "w2")
    views = work["views"]
    return any(v["view_id"] == "w2-en-abstract-only" for v in views) \
        and "w2-en-abstract-only" not in {e["doc_id"] for e in result["evidence_ledger"]
                                         if e["locator"]["source_field"] == "full_text"}


def translation_quote_role(tmp):
    _, result, _ = invoke(tmp, copy.deepcopy(BASE))
    rows = [e for e in result["evidence_ledger"] if e["doc_id"] == "w1-en-publisher-translation"]
    return bool(rows) and all(e["quotation_role"] == "translation_version_evidence_not_original_quotation" for e in rows)


def missing_known_set_is_null(tmp):
    case = copy.deepcopy(BASE)
    case.pop("reference_set")
    _, result, _ = invoke(tmp, case)
    recall = result["crosslingual_recall_gain"]
    return recall["denominator"] is None and recall["after"]["known_set_recall"] is None \
        and recall["absolute_crosslingual_recall"] is None \
        and any(g["rule"] == "crosslang.known_set_missing" for g in result["findings"])


def bad_json_refusal(tmp):
    proc, result, _ = invoke(tmp, raw="{bad")
    return proc.returncode == 5 and result["refusal"]["rule"] == "crosslang.case_unreadable" \
        and "Traceback" not in proc.stderr and result["case_id"] is None


def array_case_refusal(tmp):
    proc, result, _ = invoke(tmp, case=[])
    return proc.returncode == 4 and result["refusal"]["rule"] == "crosslang.case_not_object"


def no_documents_refusal(tmp):
    case = copy.deepcopy(BASE)
    case.pop("documents")
    proc, result, _ = invoke(tmp, case)
    return proc.returncode == 5 and result["refusal"]["rule"] == "crosslang.no_documents"


def no_concepts_refusal(tmp):
    case = copy.deepcopy(BASE)
    case.pop("concepts")
    proc, result, _ = invoke(tmp, case)
    return proc.returncode == 5 and result["refusal"]["rule"] == "crosslang.no_concepts"


def chinese_contract_and_quotes(tmp):
    case = copy.deepcopy(BASE)
    case["documents"] = [
        {"id": "zh-1", "language": "zh", "title": "细胞焦亡与gasdermin",
         "abstract": "细胞焦亡由炎性小体驱动，gasdermin参与孔隙形成。"},
        {"id": "en-1", "language": "en", "title": "Pyroptosis and gasdermin",
         "abstract": "Pyroptosis is driven by inflammasome activation and gasdermin pores."},
    ]
    case["reference_set"] = [{"ref_id": "r1", "work_id": "zh-1"}, {"ref_id": "r2", "work_id": "en-1"}]
    case["source_language"] = "zh"
    case["target_languages"] = ["zh", "en"]
    proc, result, _ = invoke(tmp, case)
    quotes = [e for e in result["evidence_ledger"] if e["doc_id"] == "zh-1"]
    valid = all(e["quote"] == case["documents"][0][e["locator"]["source_field"]][e["locator"]["start"]:e["locator"]["end"]]
                for e in quotes)
    return proc.returncode == 3 and result["deduplication"]["candidate_works"] == 2 \
        and "细胞焦亡" in {e["quote"] for e in quotes} and valid \
        and result["状态说明"]["运行状态"] == "review"


SCENARIOS = [
    ("example_contract_dedup_and_quotes", example_and_quotes),
    ("cold_directory_byte_determinism", determinism),
    ("empty_language_query_is_review", empty_language_query_is_review),
    ("version_conflict_keeps_views", version_conflict_keeps_views),
    ("service_failure_keeps_controlled_terms", service_failure_keeps_controlled_terms),
    ("abstract_only_not_promoted", abstract_only_is_not_fulltext),
    ("translation_quote_role", translation_quote_role),
    ("missing_known_set_recall_null", missing_known_set_is_null),
    ("bad_json_exit5", bad_json_refusal),
    ("array_case_exit4", array_case_refusal),
    ("no_documents_exit5", no_documents_refusal),
    ("no_concepts_exit5", no_concepts_refusal),
    ("chinese_contract_and_quotes", chinese_contract_and_quotes),
]


def main():
    rows = []
    with tempfile.TemporaryDirectory() as td:
        for index, (name, fn) in enumerate(SCENARIOS):
            tmp = Path(td) / str(index)
            tmp.mkdir()
            try:
                ok, why = bool(fn(tmp)), ""
            except Exception as exc:
                ok, why = False, f"{type(exc).__name__}: {exc}"
            rows.append({"scenario": name, "pass": ok, "why": why})
            print(("PASS" if ok else "FAIL") + f"  {name}" + (f"  {why}" if why else ""))
    passed = sum(row["pass"] for row in rows)
    report = {"schema_version": "crosslang-dec-fill-bench/v1", "fixture": "synthetic_not_official",
              "scenarios": rows, "totals": {"passed": passed, "of": len(rows)}}
    (HERE / "report_dec_fill.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"\n{passed}/{len(rows)} scenarios pass")
    return 0 if passed == len(rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
