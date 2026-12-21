"""Minimal-optimization regression bench for finding actions and front-back checks.

Run with: python -I -X utf8 scripts/bench_opt_v1.py
All inputs are synthetic EXAMPLE ONLY; no official answers or scores are used.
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
        print("FAIL", name, json.dumps(detail, ensure_ascii=False, default=str)[:5000])


def base():
    return json.loads(EXAMPLE.read_text(encoding="utf-8"))


def run(case):
    with tempfile.TemporaryDirectory(prefix="logic-opt-bench-") as tmp:
        root = Path(tmp)
        path = root / "case.json"
        path.write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
        return E.run(path, root / "out")


def main():
    case = base()
    case["output_contract"] = ["finding_actions", "front_back_consistency", "发现修改动作"]
    result = run(case)
    record("clean_contract_and_chain_receipts", result["status"] == "clean" and
           result["finding_actions"]["actions_total"] == 0 and
           result["front_back_consistency"]["status"] == "consistent_narrow_check" and
           result["发现修改动作"] == result["finding_actions"], result.get("finding_actions"))

    quote = "The coating increased uptake in this experiment."
    doc = C.Document(case["manuscript_text"] + "\n" + quote + "\n")
    paragraphs = E.build_editorial_plan(doc, E.build_research_chains(doc))[0]
    findings = [
        {"id": "F001", "excerpt": quote, "location": doc.locator(doc.spans[0]),
         "facet": "causal", "fix": "Rewrite the causal verb as an association.", "evidence_quote": None},
        {"id": "F002", "excerpt": "A fabricated sentence that is absent.", "location": "nowhere",
         "facet": "evidence", "fix": "Add evidence.", "evidence_quote": None},
        {"id": "F003", "excerpt": quote, "location": doc.locator(doc.spans[0]),
         "facet": "contradiction", "fix": "Rewrite the inconsistent value.",
         "evidence_quote": "An invented evidence sentence."},
        {"id": "F004", "excerpt": quote, "location": doc.locator(doc.spans[0]),
         "facet": "reorder", "fix": "Move this block before Results.", "evidence_quote": None},
        {"id": "F005", "excerpt": quote, "location": doc.locator(doc.spans[0]),
         "facet": "duplicate", "fix": "Merge the repeated wording.", "evidence_quote": None},
        {"id": "F006", "excerpt": quote, "location": doc.locator(doc.spans[0]),
         "facet": "logic_jump", "fix": "Add a source-grounded bridge.", "evidence_quote": None},
        {"id": "F007", "excerpt": quote, "location": doc.locator(doc.spans[0]),
         "facet": "cross_section_gap", "fix": "Add the missing method step.", "evidence_quote": None},
    ]
    plan, receipt = E.finding_actions(findings, doc, paragraphs)
    record("every_finding_has_typed_action", len(plan["actions"]) == 5 and
           {a["edit_type"] for a in plan["actions"]} == {"rewrite", "move", "merge", "bridge"} and
           all(a["source_quote"] in doc.text and a["auto_applied"] is False and
               a["requires_author_review"] is True for a in plan["actions"]), plan)
    record("no_evidence_blocks_action", receipt["blocked_total"] == 2 and
           receipt["blocked_finding_ids"] == ["F002", "F003"] and
           all(r["action_status"] == "blocked_no_verbatim_evidence"
               for r in receipt["receipts"] if r["finding_id"] in receipt["blocked_finding_ids"]), receipt)
    record("finding_action_ids_cover_ready_findings", receipt["actions_total"] == 5 and
           {r["finding_id"] for r in receipt["receipts"] if r["action_status"] == "ready_for_author_review"} ==
           {a["finding_id"] for a in plan["actions"]}, receipt)

    # Exercise the same gate through the public audit output with a real finding.
    case = base()
    case["manuscript_text"] = case["manuscript_text"].replace(
        "The estimate is limited to this sample and does not establish longer-term or clinical effects.",
        "We demonstrate that coaching cures chronic disease.")
    result = run(case)
    record("audit_findings_bind_to_actions", bool(result["findings"]) and
           result["finding_actions"]["actions_total"] == len(result["findings"]) and
           {f["id"] for f in result["findings"]} ==
           {a["finding_id"] for a in result["finding_actions"]["actions"]}, result.get("finding_actions"))

    consistent = ("Abstract\nCoaching increased daily step counts in adults.\n\n"
                  "1 Introduction\nWe aim to compare daily step counts.\n\n"
                  "2 Methods\nWe measured adults in a randomized trial.\n\n"
                  "3 Results\nDaily step counts increased with coaching.\n\n"
                  "4 Conclusion\nCoaching increased daily step counts in adults.\n")
    doc = C.Document(consistent)
    check = E.front_back_consistency(doc, {"design": "experimental"})
    record("front_back_consistent_direction_scope", check["status"] == "consistent_narrow_check" and
           check["review_items"] == 0 and all(c["entailment_checked"] is False for c in check["checks"]), check)

    conflict = consistent.replace("Coaching increased daily step counts in adults.\n\n"
                                  "1 Introduction", "Coaching decreased daily step counts in adults.\n\n"
                                  "1 Introduction")
    check = E.front_back_consistency(C.Document(conflict), {"design": "experimental"})
    record("front_back_direction_conflict_reproducible", check["status"] == "review" and
           any("opposite_effect_direction" in c.get("reasons", []) for c in check["checks"]), check)

    species = consistent.replace("Coaching increased daily step counts in adults.\n\n"
                                 "1 Introduction", "Coaching increased step counts in mice.\n\n"
                                 "1 Introduction")
    check = E.front_back_consistency(C.Document(species), {"design": "experimental"})
    record("front_back_scope_conflict_reproducible", check["status"] == "review" and
           any("disjoint_population_or_species_scope" in c.get("reasons", []) for c in check["checks"]), check)

    for name, text in (("missing_abstract", "1 Introduction\nWe aim to compare step counts.\n"),
                       ("missing_conclusion", "Abstract\nCoaching increased step counts.\n")):
        check = E.front_back_consistency(C.Document(text), {})
        record(name + "_unavailable_not_pass", check["status"] == "unavailable" and
               any(c["status"] == "unavailable" for c in check["checks"]), check)

    case = base()
    case["output_contract"] = ["finding_actions", "front_back_consistency"]
    with tempfile.TemporaryDirectory(prefix="logic-opt-idem-") as tmp:
        root = Path(tmp)
        path = root / "case.json"
        path.write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
        out = root / "out"
        args = [sys.executable, "-I", "-X", "utf8", str(HERE / "logiccheck.py"),
                "--case", str(path), "--out", str(out)]
        first = subprocess.run(args, capture_output=True, text=True)
        payload = {name: (out / name).read_bytes() for name in ("result.json", "audit_report.md", "run_log.json")}
        second = subprocess.run(args, capture_output=True, text=True)
        record("new_receipts_byte_exact_rerun", first.returncode == second.returncode == 0 and
               payload == {name: (out / name).read_bytes() for name in payload}, first.stderr + second.stderr)
        record("new_receipts_no_traceback", "Traceback" not in first.stderr + second.stderr,
               first.stderr + second.stderr)

    passed = sum(x["passed"] for x in RESULTS)
    print(json.dumps({"suite": "logic_opt_v1", "passed": passed, "total": len(RESULTS),
                      "failed": len(RESULTS) - passed}, ensure_ascii=False))
    print(f"{passed}/{len(RESULTS)} pass")
    return 0 if passed == len(RESULTS) else 1


if __name__ == "__main__":
    raise SystemExit(main())
