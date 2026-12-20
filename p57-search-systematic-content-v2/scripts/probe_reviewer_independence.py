"""Regression probes for reviewer-slot ownership and arbitration independence.

Synthetic fixtures only. Every probe checks both CLI output and the durable
review audit; no official fixed case, hidden test or precomputed answer is used.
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
import systematic as E  # noqa: E402

ROOT = HERE.parent
BASE = json.loads((ROOT / "examples" / "case.json").read_text(encoding="utf-8"))
CLI = HERE / "systematic_cli.py"
VERSION = "proto-2026-01"


def invoke(tmp, case, outname):
    path = tmp / (outname + ".json")
    path.write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
    out = tmp / outname
    proc = subprocess.run([sys.executable, "-I", "-X", "utf8", str(CLI),
                           "--case", str(path), "--out", str(out)],
                          capture_output=True, text=True, timeout=90)
    result = json.loads((out / "result.json").read_text(encoding="utf-8"))
    audit = json.loads((out / "review_audit.json").read_text(encoding="utf-8"))
    return proc, result, audit


def row_for(result, record="rec-001"):
    return next(r for r in result["screening_decisions"] if record in r["record_ids"])


def work_case():
    case = copy.deepcopy(BASE)
    case["documents"] = [d for d in case["documents"] if d["id"] == "rec-001"]
    case["reviewer_decisions"] = [v for v in case["reviewer_decisions"]
                                  if v["record_id"] == "rec-001"]
    case["screening_protocol"]["searches"][0]["returned_ids"] = ["rec-001"]
    case["screening_protocol"]["searches"][0]["hit_count"] = 1
    case["screening_protocol"]["searches"][1]["returned_ids"] = []
    case["screening_protocol"]["searches"][1]["hit_count"] = 0
    case["adjudications"] = []
    return case


def conflict_case():
    case = copy.deepcopy(BASE)
    case["documents"] = [d for d in case["documents"] if d["id"] == "rec-003"]
    case["reviewer_decisions"] = [v for v in case["reviewer_decisions"]
                                  if v["record_id"] == "rec-003"]
    case["screening_protocol"]["searches"][0]["returned_ids"] = ["rec-003"]
    case["screening_protocol"]["searches"][0]["hit_count"] = 1
    case["screening_protocol"]["searches"][1]["returned_ids"] = []
    case["screening_protocol"]["searches"][1]["hit_count"] = 0
    return case


def invalid_attempt(reviewer, *, decision="include"):
    return {"record_id": "rec-003", "stage": "title_abstract", "reviewer": reviewer,
            "criteria_version": VERSION, "decision": decision,
            "reason_code": "EX-DESIGN" if decision == "exclude" else "IN-RCT-T2D",
            "evidence": ["a synthetic quote absent from every supplied source"]}


def invalid_attempt(reviewer, *, decision="include"):
    return {"record_id": "rec-003", "stage": "title_abstract", "reviewer": reviewer,
            "criteria_version": VERSION, "decision": decision,
            "reason_code": "EX-DESIGN" if decision == "exclude" else "IN-RCT-T2D",
            "evidence": ["a synthetic quote absent from every supplied source"]}


def valid_vote(reviewer, *, decision="include", stage="title_abstract"):
    quote = "Random allocation was used" if stage == "full_text" else "randomized controlled trial"
    return {"record_id": "rec-001", "stage": stage, "reviewer": reviewer,
            "criteria_version": VERSION, "decision": decision,
            "reason_code": "EX-DESIGN" if decision == "exclude" else "IN-RCT-T2D",
            "evidence": [quote]}


def assert_clean_process(proc, result):
    return proc.returncode == 0 and result["status"] == "clean" \
        and result["flow_counts"]["overall"]["process_complete"] is True \
        and result["prisma_counts_closed"] is True


def invalid_vote_then_valid_correction_completes(tmp, name):
    case = work_case()
    invalid = valid_vote("reviewer-A")
    invalid["evidence"] = ["a synthetic quote absent from every supplied source"]
    case["reviewer_decisions"].insert(0, invalid)
    proc, result, audit = invoke(tmp, case, name)
    row = row_for(result)
    return proc.returncode == 3 and result["status"] == "review" \
        and row["final_decision"] == "include" \
        and [v["reviewer"] for v in row["title_abstract"]["votes"]] == ["reviewer-A", "reviewer-B"] \
        and [v["reviewer"] for v in row["title_abstract"]["invalid_votes"]] == ["reviewer-A"] \
        and row["title_abstract"]["invalid_votes"][0]["invalid"] == "reviewer_evidence_unverified" \
        and row["title_abstract"]["invalid_votes"][0]["original"] == invalid \
        and audit["invalid_vote_count"] == 1


def exclusion_without_reason_then_valid_correction_completes(tmp, name):
    case = work_case()
    invalid = valid_vote("reviewer-A", decision="exclude")
    invalid.pop("reason_code")
    case["reviewer_decisions"].insert(0, invalid)
    proc, result, audit = invoke(tmp, case, name)
    row = row_for(result)
    audit = result["review_audit"]
    return proc.returncode == 3 and result["status"] == "review" \
        and row["final_decision"] == "include" \
        and row["title_abstract"]["invalid_votes"][0]["invalid"] == "exclusion_reason_missing" \
        and row["title_abstract"]["invalid_votes"][0]["original"] == invalid \
        and audit["invalid_vote_count"] == 1


def conflicting_valid_votes_are_never_silently_overwritten(tmp, name):
    case = work_case()
    duplicate = copy.deepcopy(case["reviewer_decisions"][0])
    duplicate["reviewer"] = " REVIEWER-a "
    duplicate["decision"] = "exclude"
    duplicate["reason_code"] = "EX-DESIGN"
    case["reviewer_decisions"].append(duplicate)
    proc, result, audit = invoke(tmp, case, name)
    row = row_for(result)
    audit = result["review_audit"]
    return proc.returncode == 3 and result["status"] == "review" \
        and row["title_abstract"]["decision"] == "include" \
        and [v["decision"] for v in row["title_abstract"]["votes"]] == ["include", "include"] \
        and len(row["title_abstract"]["invalid_votes"]) == 1 \
        and row["title_abstract"]["invalid_votes"][0]["decision"] == "exclude" \
        and row["title_abstract"]["invalid_votes"][0]["invalid"] == "duplicate_reviewer_vote" \
        and audit["invalid_vote_count"] == 1 \
        and any(f["rule"] == "systematic.duplicate_reviewer_vote" for f in result["findings"])


def invalid_voter_cannot_adjudicate_same_cluster_stage(tmp, name):
    case = conflict_case()
    case["reviewer_decisions"].append(invalid_attempt(" ReviewEr-C "))
    case["adjudications"][0]["reviewer"] = "reviewer-c"
    proc, result, audit = invoke(tmp, case, name)
    row = row_for(result, "rec-003")
    return proc.returncode == 3 and row["title_abstract"]["decision"] == "pending" \
        and row["title_abstract"]["adjudication"] is None \
        and len(row["title_abstract"]["invalid_votes"]) == 1 \
        and result["review_audit"]["adjudications"] == [] \
        and any(f["rule"] == "systematic.adjudicator_independence_invalid" for f in result["findings"]) \
        and result["prisma_counts_closed"] is True


def invalid_fulltext_voter_cannot_adjudicate_fulltext(tmp, name):
    case = conflict_case()
    doc = next(d for d in case["documents"] if d["id"] == "rec-003")
    doc["full_text"] = "Full text fixture: hypertension without diabetes."
    case["reviewer_decisions"].append({"record_id": "rec-003", "stage": "full_text", "reviewer": "Reviewer-C",
                                      "criteria_version": VERSION, "decision": "include",
                                      "evidence": ["randomized controlled trial"]})  # abstract-only quote
    case["adjudications"][0]["stage"] = "full_text"
    case["adjudications"][0]["reviewer"] = "reviewer-c"
    case["adjudications"][0]["evidence"] = ["hypertension without diabetes"]
    proc, result, audit = invoke(tmp, case, name)
    row = row_for(result, "rec-003")
    return proc.returncode == 3 and row["full_text"]["adjudication"] is None \
        and any(v["reviewer"] == "Reviewer-C" and v["invalid"] == "reviewer_evidence_unverified"
                for v in row["full_text"]["invalid_votes"]) \
        and any(f["rule"] == "systematic.adjudicator_independence_invalid" for f in result["findings"])


def truly_independent_adjudicator_still_completes(tmp, name):
    case = conflict_case()
    proc, result, audit = invoke(tmp, case, name)
    row = row_for(result, "rec-003")
    return assert_clean_process(proc, result) and row["final_decision"] == "exclude" \
        and row["title_abstract"]["resolution"] == "third_party_adjudication" \
        and row["title_abstract"]["adjudication"]["reviewer"] == "reviewer-C" \
        and not any(f["rule"] == "systematic.adjudicator_independence_invalid" for f in result["findings"])


SCENARIOS = [
    ("invalid_vote_then_valid_correction_completes", invalid_vote_then_valid_correction_completes),
    ("exclusion_without_reason_then_valid_correction_completes", exclusion_without_reason_then_valid_correction_completes),
    ("conflicting_valid_votes_are_never_silently_overwritten", conflicting_valid_votes_are_never_silently_overwritten),
    ("invalid_voter_cannot_adjudicate_same_cluster_stage", invalid_voter_cannot_adjudicate_same_cluster_stage),
    ("invalid_fulltext_voter_cannot_adjudicate_fulltext", invalid_fulltext_voter_cannot_adjudicate_fulltext),
    ("truly_independent_adjudicator_still_completes", truly_independent_adjudicator_still_completes),
]


def main():
    rows = []
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        for name, fn in SCENARIOS:
            try:
                ok, why = bool(fn(tmp, name)), ""
            except Exception as exc:
                ok, why = False, f"raised {type(exc).__name__}: {exc}"
            rows.append({"scenario": name, "pass": ok, "why": why})
            print(("PASS" if ok else "FAIL") + f"  {name:<62}{why}")
    passed = sum(r["pass"] for r in rows)
    C.write_json(HERE / "report_reviewer_independence.json", {
        "schema_version": "systematic-reviewer-independence/v1", "fixture": "synthetic_not_official",
        "scenarios": rows, "totals": {"passed": passed, "of": len(rows)}})
    print(f"\n{passed}/{len(rows)} reviewer-independence probes pass")
    return 0 if passed == len(rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
