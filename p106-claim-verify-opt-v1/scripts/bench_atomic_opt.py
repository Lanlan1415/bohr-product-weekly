"""EXAMPLE ONLY synthetic regressions for atomic decomposition and strict support.

No official/hidden case, prepared answer, scientific claim truth, or score is
represented here.  All source paragraphs and claims are fabricated toy data.
"""
from __future__ import annotations

import argparse
import copy
import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
CLI = HERE / "verify_workorder.py"


def analysis(**updates):
    row = {"polarity": "same", "comparator": "not_applicable", "modality": "same",
           "significance": "aligned", "scope": "aligned", "causality": "not_applicable",
           "endpoint": "exact", "rationale": "EXAMPLE ONLY: direct local toy sentence"}
    row.update(updates)
    return row


def sub(sid, statement, verdict, quote, *, kind="fact", a=None, strength="moderate", context=None, **kwargs):
    evidence = [] if not quote else [{"source_document_id": "D1", "paragraph_id": "P1", "quote": quote}]
    if context is not None and evidence:
        evidence[0]["context"] = context
    return {"sub_id": sid, "kind": kind, "statement": statement, "verdict": verdict,
            "evidence": evidence, "support_analysis": a or analysis(), "evidence_strength": strength, **kwargs}


def insufficient(sid, statement):
    return {"sub_id": sid, "kind": "fact", "statement": statement, "verdict": "insufficient_evidence",
            "evidence": [], "support_analysis": analysis(polarity="unknown", comparator="unknown", modality="unknown",
            significance="unknown", scope="unknown", causality="unknown", endpoint="unknown",
            rationale="EXAMPLE ONLY: no toy evidence supplied"), "evidence_strength": "insufficient",
            "search_note": "EXAMPLE ONLY: searched the sole toy source snapshot", "searched_sources": ["D1"]}


def fixture():
    # All names and measurements below are deliberately synthetic.
    claim = "Drug X improves memory and reduces inflammation in mice."
    source = ("Drug X improves memory and reduces inflammation in mice. "
              "Drug X did not improve memory in mice. "
              "Drug X may improve memory in mice. "
              "Drug X improved memory compared with placebo in mice. "
              "Drug X improved memory compared with Drug Y in mice. "
              "Drug X significantly improved memory in mice. "
              "Drug X improved memory but not inflammation in mice. "
              "Drug X was associated with improved memory in mice.")
    work = {"claims": [{"claim_id": "C1", "claim_text": claim}]}
    draft = {"claims": [{"claim_id": "C1", "claim_text": claim, "subclaims": [
        sub("C1.1", "Drug X improves memory in mice.", "supported", "Drug X improves memory",
            context="Drug X improves memory and reduces inflammation in mice."),
        sub("C1.2", "Drug X reduces inflammation in mice.", "supported", "reduces inflammation in mice",
            context="Drug X improves memory and reduces inflammation in mice."),
    ]}]}
    sources = {"documents": [{"document_id": "D1", "publication_type": "journal_article",
                              "paragraphs": [{"paragraph_id": "P1", "page": 1, "section": "Results", "text": source}]}]}
    return {"case_id": "EXAMPLE-ONLY-atomic-guard", "output_contract": ["case_id", "status", "claims", "evidence_cards", "unknown_example_field"]}, work, draft, sources


def run(root, name, *, claim=None, subs=None, source=None, draft=None, work=None, sources=None):
    base_case, base_work, base_draft, base_sources = fixture()
    case = copy.deepcopy(base_case)
    work = copy.deepcopy(base_work if work is None else work)
    draft = copy.deepcopy(base_draft if draft is None else draft)
    sources = copy.deepcopy(base_sources if sources is None else sources)
    if claim is not None:
        work["claims"][0]["claim_text"] = claim
        draft["claims"][0]["claim_text"] = claim
    if subs is not None:
        draft["claims"][0]["subclaims"] = subs
    if source is not None:
        sources["documents"][0]["paragraphs"][0]["text"] = source
    folder = root / name
    folder.mkdir()
    for filename, value in (("case.json", case), ("claims-to-verify.json", work),
                            ("verdicts.json", draft), ("sources.json", sources)):
        (folder / filename).write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    out = folder / "out"
    cmd = [sys.executable, "-I", "-B", str(CLI), "--case", str(folder / "case.json"),
           "--claims-to-verify", str(folder / "claims-to-verify.json"),
           "--verdicts", str(folder / "verdicts.json"), "--sources", str(folder / "sources.json"),
           "--out", str(out)]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", timeout=45)
    result = json.loads((out / "result.json").read_text(encoding="utf-8"))
    return proc, result


def expect(rows, name, condition, detail=""):
    rows.append({"name": name, "pass": bool(condition), "detail": detail})
    if not condition:
        print("FAIL", name, detail)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--suite", choices=("all", "decomposition", "support"), default="all")
    args = ap.parse_args()
    rows = []
    with tempfile.TemporaryDirectory(prefix="EXAMPLE-ONLY-atomic-bench-") as tmp:
        root = Path(tmp)
        if args.suite in {"all", "decomposition"}:
            # Old rule catches one-subclaim compounds; the new rule catches two
            # subclaims that still omit the second proposition.
            proc, result = run(root, "one_subclaim", subs=[sub("C1.1", "Drug X improves memory and reduces inflammation in mice.",
                "supported", "Drug X improves memory")])
            rules = {f["rule"] for f in result["findings"]}
            expect(rows, "old compound_not_split retained", proc.returncode == 4 and "verify.compound_not_split" in rules, str(rules))

            proc, result = run(root, "two_but_missing_clause", subs=[
                sub("C1.1", "Drug X improves memory.", "supported", "Drug X improves memory",
                    context="Drug X improves memory and reduces inflammation in mice."),
                sub("C1.2", "Drug X improves memory in mice.", "supported", "Drug X improves memory in mice.",
                    context="Drug X improves memory and reduces inflammation in mice."),
            ])
            rules = {f["rule"] for f in result["findings"]}
            expect(rows, "compound_atomic_coverage_gap_caught", proc.returncode == 4 and
                   "verify.compound_atomic_coverage_gap" in rules and "verify.compound_not_split" not in rules, str(rules))

            proc, result = run(root, "complete_decomposition")
            rules = {f["rule"] for f in result["findings"]}
            expect(rows, "complete_decomposition_stays_clean", proc.returncode == 0 and not rules, str(rules))

            proc, result = run(root, "single_comparison_not_over_split", claim="Drug X improved memory compared with placebo in mice.",
                subs=[sub("C1.1", "Drug X improved memory compared with placebo in mice.", "supported",
                          "Drug X improved memory compared with placebo in mice.", kind="comparison",
                          a=analysis(comparator="aligned"),
                          context="Drug X improved memory compared with placebo in mice.")],
                source="Drug X improved memory compared with placebo in mice.")
            expect(rows, "single_comparison_not_over_split", proc.returncode == 0 and
                   result["claims"][0]["atomic_decomposition_audit"]["required"] is False, proc.stderr)

            proc, result = run(root, "because_requires_two", claim="Memory improved because Drug X was administered.",
                subs=[insufficient("C1.1", "Memory improved because Drug X was administered."),
                      insufficient("C1.2", "Drug X was not administered."),
                      insufficient("C1.3", "The intervention details remain unknown.")],
                source="Memory improved because Drug X was administered.")
            expect(rows, "because_requires_atomic_coverage", proc.returncode == 4 and
                   "verify.compound_atomic_coverage_gap" in {f["rule"] for f in result["findings"]} and
                   "verify.compound_not_split" not in {f["rule"] for f in result["findings"]},
                   proc.stderr + str(result.get("findings")))

        if args.suite in {"all", "support"}:
            scenarios = [
                ("negative_not_supported", "Drug X improves memory in mice.", "Drug X did not improve memory in mice.",
                 "Drug X did not improve memory in mice.", analysis(), "verify.atomic_polarity_mismatch"),
                ("comparison_object_mismatch", "Drug X improved memory compared with Drug Y in mice.",
                 "Drug X improved memory compared with placebo in mice.",
                 "Drug X improved memory compared with placebo in mice.",
                 analysis(comparator="aligned"), "verify.atomic_comparator_mismatch"),
                ("significance_mismatch", "Drug X significantly improved memory in mice.",
                 "Drug X improved memory in mice.", "Drug X improved memory in mice.", analysis(), "verify.atomic_significance_missing"),
                ("causal_strength_mismatch", "Drug X causes memory improvement in mice.",
                 "Drug X was associated with improved memory in mice.",
                 "Drug X was associated with improved memory in mice.",
                 analysis(causality="causal"), "verify.atomic_association_not_causal"),
                ("scope_mismatch", "Drug X improves memory in humans.", "Drug X improves memory in mice.",
                 "Drug X improves memory in mice.", analysis(), "verify.atomic_scope_mismatch"),
                ("endpoint_mismatch", "Drug X improves survival in mice.", "Drug X improves memory in mice.",
                 "Drug X improves memory in mice.", analysis(), "verify.atomic_endpoint_mismatch"),
            ]
            for name, statement, quote, context, a, expected_rule in scenarios:
                proc, result = run(root, name, claim=statement,
                    subs=[sub("C1.1", statement, "supported", quote, a=a, context=context)], source=context)
                rules = {f["rule"] for f in result["findings"]}
                expect(rows, name, proc.returncode == 4 and expected_rule in rules, f"rc={proc.returncode} rules={rules}")

            subrow = {"sub_id": "C1.1", "kind": "fact", "statement": "Drug X improves memory in mice.",
                      "verdict": "insufficient_evidence", "evidence": [],
                      "support_analysis": analysis(polarity="unknown", comparator="unknown", modality="unknown",
                          significance="unknown", scope="unknown", causality="unknown", endpoint="unknown",
                          rationale="EXAMPLE ONLY: no toy evidence supplied"),
                      "evidence_strength": "insufficient", "search_note": "EXAMPLE ONLY: searched toy source",
                      "searched_sources": ["D1"]}
            proc, result = run(root, "unknown_does_not_grant_support_valid", claim="Drug X improves memory in mice.", subs=[subrow])
            expect(rows, "unknown_does_not_grant_support", proc.returncode == 0 and
                   result["claims"][0]["subclaims"][0]["verdict"] == "insufficient_evidence" and
                   result["claims"][0]["aggregate_verdict"] == "insufficient_evidence", proc.stderr)

    passed = sum(x["pass"] for x in rows)
    print(json.dumps({"suite": args.suite, "example_only": True, "passed": passed,
                      "total": len(rows), "failed": len(rows) - passed}, ensure_ascii=False))
    return 0 if passed == len(rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
