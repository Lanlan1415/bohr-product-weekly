"""Regression bench for source-bound gaps addressed in p115-structure-v2.

Run with: python -I -X utf8 scripts/bench_logic_v2.py
All inputs are synthetic; no official case answers or benchmark scores are used.
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import logiccheck as E  # noqa: E402
import review_common as C  # noqa: E402

EXAMPLE = HERE.parent / "examples" / "case.json"
RESULTS = []


def record(name, passed, detail=""):
    RESULTS.append({"scenario": name, "passed": bool(passed), "detail": detail})
    if not passed:
        print("FAIL", name, json.dumps(detail, ensure_ascii=False, default=str)[:4000])


def run(case):
    with tempfile.TemporaryDirectory(prefix="logic-v2-bench-") as tmp:
        root = Path(tmp)
        path = root / "case.json"
        path.write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
        result = E.run(path, root / "out")
        artifacts = {name: (root / "out" / name).is_file()
                     for name in ("result.json", "audit_report.md", "run_log.json")}
        return result, artifacts


def base():
    return json.loads(EXAMPLE.read_text(encoding="utf-8"))


def rules(result):
    return {x.get("rule") for x in result.get("findings", [])}


def main():
    case = base()
    case["output_contract"] = {"required": ["case_id", "status", "argument_map"],
                               "optional": ["custom_missing"]}
    result, artifacts = run(case)
    record("declarative_output_contract", result.get("output_contract_fields") ==
           ["case_id", "status", "argument_map", "custom_missing"] and
           result.get("custom_missing") is None and any("custom_missing" in x for x in result["limits"]), result)

    case = base()
    case.pop("case_id")
    result, _ = run(case)
    record("missing_case_id_is_explicit", result.get("case_id") is None and
           any("case_id is missing" in x for x in result["limits"]), result.get("limits"))

    source = ("Title\nAbstract\nThe coating increased uptake in this experiment.\n\n"
              "1 Introduction\nWe aim to compare uptake between coating A and coating B.\n\n"
              "2 Study Design: A Prospective Cohort\nWe observed adults using coating A or B.\n\n"
              "3 Findings\nCoating A uptake was higher than coating B uptake.\n\n"
              "4 Concluding Remarks\nThe coating increased uptake in this cohort.\n")
    case = {"case_id": "alias-sections", "design": "observational cohort",
            "manuscript_text": source, "output_contract": ["argument_map", "research_chains"]}
    result, _ = run(case)
    chain_ok = bool(result.get("research_chains")) and all(
        step["status"] == "linked_candidate"
        for chain in result["research_chains"] for role, step in chain["steps"].items() if role != "problem")
    record("source_section_aliases_cover_chain", chain_ok and
           result.get("checked", {}).get("design") == "observational", result.get("research_chains"))
    record("alias_results_supply_evidence", "logic.evidence_link_missing" not in rules(result), result.get("findings"))

    doc = C.Document("Abstract\nFirst result is reported.\nCoating A increased uptake.\n\n"
                     "2 Study Design\nThis was an observational cohort.\n")
    record("soft_wrapped_pdf_sentence_offsets", len(doc.spans) == 5 and
           all(doc.text[s["start"]:s["end"]] == s["text"] for s in doc.spans), doc.spans)
    doc = C.Document("Smith et al. (2020) demonstrated that coaching caused weight loss. "
                     "We measured uptake. e.g. This example is illustrative. We then compared groups.")
    record("abbreviation_aware_sentence_split", len(doc.spans) == 4 and
           doc.spans[0]["text"].startswith("Smith et al. (2020)") and
           doc.spans[2]["text"].startswith("e.g.") and
           all(doc.text[s["start"]:s["end"]] == s["text"] for s in doc.spans), doc.spans)

    case = base()
    case["completeness"] = "truncated"
    result, _ = run(case)
    record("explicit_truncation_is_review_not_clean", result["status"] == "review" and
           result["checked"]["source_complete"] is False and
           any("truncated/partial" in x for x in result["uncertainty"]), result.get("uncertainty"))
    case = base()
    case["manuscript_text"] += "\n[TRUNCATED]\n"
    result, _ = run(case)
    record("source_truncation_marker_is_review", result["status"] == "review" and
           result["input_validation"]["explicit_or_detected_truncation"] is True, result.get("input_validation"))

    claim = "We demonstrate that coaching increases daily step counts."
    evidence = "There was no significant increase in daily step counts between the groups."
    case = base()
    case["manuscript_text"] = case["manuscript_text"].replace(
        "In this sample, coached walking was associated with 8,200 rather than 7,900 daily steps over seven days.", claim)
    case["manuscript_text"] = case["manuscript_text"].replace(
        "The coached group recorded 8,200 steps per day compared with 7,900 in the self-directed group. Table 1", evidence + " Table 1")
    case["paragraphs"] = [{"id": "p-conclusion", "text": claim,
                           "claims": [{"claim": claim, "strength": "strong",
                                       "support": evidence, "support_strength": "weak"}]}]
    result, _ = run(case)
    record("structured_claim_consumed", result["input_validation"]["structured_claims_verified"] == 1 and
           any(c.get("source_origin") == "paragraph" and c["text"] == claim for c in result["argument_map"]), result.get("input_validation"))
    record("negated_effect_is_not_significant_finding", "logic.non_significant_result_claimed_as_effect" in rules(result), result.get("findings"))
    record("weak_support_against_strong_claim", "logic.support_weaker_than_claim" in rules(result), result.get("findings"))

    case = base()
    case["claims"] = [{"claim": "A fabricated claim that is not in the manuscript.",
                       "support": "invented reference", "strength": "strong"}]
    result, _ = run(case)
    record("fabricated_structured_claim_stays_pending", result["input_validation"]["structured_claims_verified"] == 0 and
           any("could not be located verbatim" in x for x in result["uncertainty"]) and
           not any(c.get("text") == case["claims"][0]["claim"] for c in result["argument_map"]), result.get("input_validation"))

    case = base()
    case["manuscript_text"] = case["manuscript_text"].replace(
        "The estimate is limited to this sample and measurement period.",
        "We compared adherence between groups in the Discussion. The estimate is limited to this sample and measurement period.")
    case["manuscript_text"] = case["manuscript_text"].replace(
        "We aim to compare daily step counts between coached and self-directed walking.",
        "We aim to compare daily step counts between coached and self-directed walking and to evaluate adherence.")
    result, _ = run(case)
    record("discussion_delivers_promise", "logic.promise_not_delivered" not in rules(result)
           and all(x["status"] == "delivered" for x in result["promise_checks"]), result.get("promise_checks"))

    case = base()
    case["manuscript_text"] = case["manuscript_text"].replace(
        "The coached group recorded 8,200 steps per day compared with 7,900 in the self-directed group. Table 1",
        "The coached group recorded 9,100 steps per day compared with 7,900 in the self-directed group. Table 1")
    case["manuscript_text"] = case["manuscript_text"].replace(
        "4 Discussion\nThe step-count estimate is consistent with a modest short-term difference, but it may reflect adherence and the limited observation window.",
        "4 Discussion\nThe coached group recorded 9,100 steps per day compared with 7,900 in the self-directed group.")
    result, _ = run(case)
    record("discussion_numeric_contradiction_checked", "logic.cross_section_contradiction" in rules(result)
           and any(x["status"] == "contradiction" and "Discussion" in x["body_locator"]
                   for x in result["contradiction_checks"]), result.get("contradiction_checks"))

    case = base()
    orphan = "Prior studies motivate controlled measurement, but the appropriate population and follow-up window remain uncertain."
    case["paragraphs"] = [{"id": "p-orphan", "text": orphan, "claims": []}]
    result, _ = run(case)
    record("orphan_structured_paragraph_reported", "logic.orphan_paragraph" in rules(result), result.get("findings"))
    case["paragraphs"] = [{"id": "p-missing", "text": orphan}]
    result, _ = run(case)
    record("missing_paragraph_metadata_is_not_defect", "logic.orphan_paragraph" not in rules(result), result.get("findings"))

    case = base()
    stale = "The coached group recorded 9,100 steps per day compared with 7,900 in the self-directed group. Table 1"
    case = base()
    case["manuscript_text"] = case["manuscript_text"].replace(
        "In this sample, coached walking was associated with 8,200 rather than 7,900 daily steps over seven days.", claim)
    case["paragraphs"] = [{"id": "p-stale", "text": claim,
                           "claims": [{"claim": claim, "strength": "strong",
                                       "support": stale, "support_strength": "weak"}]}]
    result, _ = run(case)
    stale_claim = next(c for c in result["argument_map"] if c.get("source_origin") == "paragraph")
    stale_finding = next(f for f in result["findings"] if f["rule"] == "logic.support_weaker_than_claim")
    record("stale_support_prose_not_linked", not stale_claim["evidence"]
           and "support" not in stale_claim["result_pointers"]
           and any("not a recognised citation/result pointer" in x for x in result["uncertainty"]), result.get("input_validation"))
    record("stale_support_has_no_fabricated_quote", stale_finding["evidence_locator"] is None
           and stale_finding["verdict"] == "logic_problem", stale_finding)

    case = base()
    case["manuscript_text"] = case["manuscript_text"].replace(
        "In this sample, coached walking was associated with 8,200 rather than 7,900 daily steps over seven days.", claim)
    case["paragraphs"] = [{"id": "p-pointer", "text": claim,
                           "claims": [{"claim": claim, "strength": "strong",
                                       "support": "Table 1", "support_strength": "weak"}]}]
    result, _ = run(case)
    pointer_claim = next(c for c in result["argument_map"] if c.get("source_origin") == "paragraph")
    record("opaque_table_pointer_remains_metadata", not any(
        e.get("relation") == "case_declared_evidence_verified_verbatim" for e in pointer_claim["evidence"])
        and pointer_claim["result_pointers"].get("support") == "Table 1", pointer_claim.get("result_pointers"))

    case = base()
    case["manuscript_text"] = case["manuscript_text"].replace(
        "In this sample, coached walking was associated with 8,200 rather than 7,900 daily steps over seven days.", claim)
    case["paragraphs"] = [{"id": "p-pointer-weak", "text": claim,
                           "claims": [{"claim": claim, "strength": "strong",
                                       "support": "Table 1", "support_strength": "weak"}]}]
    result, _ = run(case)
    pointer_finding = next(f for f in result["findings"] if f["rule"] == "logic.support_weaker_than_claim")
    record("pointer_only_strength_mismatch_is_pending", pointer_finding["evidence_locator"] is None
           and pointer_finding["verdict"] == "declared_strength_mismatch_pending_verification"
           and pointer_finding["severity"] == "medium", pointer_finding)

    case = base()
    case["manuscript_text"] = case["manuscript_text"].replace(
        "The coached group recorded 8,200 steps per day compared with 7,900 in the self-directed group. Table 1",
        "There was a significant increase in daily step counts with coaching. Table 1")
    case["manuscript_text"] = case["manuscript_text"].replace(
        "In this sample, coached walking was associated with 8,200 rather than 7,900 daily steps over seven days.",
        "Coaching increased daily step counts.")
    result, _ = run(case)
    record("significant_increase_not_false_non_significant", "logic.non_significant_result_claimed_as_effect" not in rules(result) and
           "logic.cross_section_contradiction" not in rules(result), result.get("findings"))

    case = base()
    case["design"] = "observational randomized trial"
    case["manuscript_text"] = case["manuscript_text"].replace(
        "This was a randomized controlled trial.", "This was an observational cohort.")
    result, _ = run(case)
    record("conflicting_design_is_undetermined_for_design_rules", result["checked"]["design"] == "conflicting" and
           "logic.causal_overreach" not in rules(result) and
           any("both experimental and observational" in x for x in result["uncertainty"]), result.get("uncertainty"))

    case = base()
    result, artifacts = run(case)
    record("clean_case_artifacts_and_contract", result["status"] == "clean" and all(artifacts.values()), artifacts)
    with tempfile.TemporaryDirectory(prefix="logic-v2-idem-") as tmp:
        path = Path(tmp) / "case.json"
        path.write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
        out = Path(tmp) / "out"
        first = subprocess.run([sys.executable, "-I", "-X", "utf8", str(HERE / "logiccheck.py"),
                                "--case", str(path), "--out", str(out)], capture_output=True, text=True)
        payload = {name: (out / name).read_bytes() for name in ("result.json", "audit_report.md", "run_log.json")}
        second = subprocess.run([sys.executable, "-I", "-X", "utf8", str(HERE / "logiccheck.py"),
                                 "--case", str(path), "--out", str(out)], capture_output=True, text=True)
        record("cli_deterministic_byte_exact", first.returncode == second.returncode == 0 and
               payload == {name: (out / name).read_bytes() for name in payload})

    passed = sum(x["passed"] for x in RESULTS)
    print(json.dumps({"suite": "logic_v2", "passed": passed, "total": len(RESULTS),
                      "failed": len(RESULTS) - passed}, ensure_ascii=False))
    print(f"{passed}/{len(RESULTS)} pass")
    return 0 if passed == len(RESULTS) else 1


if __name__ == "__main__":
    raise SystemExit(main())
