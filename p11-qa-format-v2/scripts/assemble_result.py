#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""assemble_result.py -- build the complete result.json for paragraph-indexed QA.

Code-over-inference: the agent only writes /app/work/answers.json (the per-
question answers with their claim ledgers); this script does the rest so no
field is hand-assembled:

  1. read the case (case_id, paper_id, material_version, questions[]);
  2. load and normalise the agent's answers.json (field defaults, missing
     question coverage made explicit -- never silently dropped);
  3. run the quote audit (quote_audit.audit) and embed its verdict;
  4. mirror every case output_contract field into the result (recursively,
     filling only missing keys, and recording what was mirrored);
  5. write result.json with the honest envelope: case_id, status,
     status_reason, sources, uncertainty, change_records, limits.

Status semantics (per answer: answered | partial | insufficient_evidence |
input_error):
  refused   the paper text and the question list are both missing/unreadable
  partial   at least one answer is partial / insufficient_evidence / missing,
            or the quote audit is not clean
  success   every question answered, audit clean, coverage stated

Usage:
  python3 assemble_result.py --case /input/case.json --input-root /input \
    --answers /app/work/answers.json --work /app/work --output /app/output/result.json
Exit 0 whenever a result.json was written (an honest partial result is a valid
deliverable); exit 2 only when arguments or the case are unreadable.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from quote_audit import audit as quote_audit_impl, paragraph_index

ENVELOPE = ("case_id", "status", "status_reason", "sources", "uncertainty",
            "change_records")
ANSWER_STATUSES = {"answered", "partial", "insufficient_evidence", "input_error"}
LIST_FIELDS = {"answers", "sources", "uncertainty", "change_records", "limits",
               "conditions", "claims", "evidence", "unanswered_parts", "read",
               "unread"}


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8")


def case_id_of(case: dict[str, Any]) -> str:
    for key in ("case_id", "id", "caseId"):
        if case.get(key):
            return str(case[key])
    return "unknown"


def base_result(case_id: str, status: str, reason: str) -> dict[str, Any]:
    return {
        "case_id": case_id,
        "status": status,
        "status_reason": reason,
        "sources": [],
        "uncertainty": [],
        "change_records": [],
        "limits": [],
    }


def question_ids(case: dict[str, Any]) -> list[str]:
    questions = case.get("questions")
    if not isinstance(questions, list):
        mats = case.get("materials") if isinstance(case.get("materials"), dict) else {}
        questions = mats.get("questions")
    if not isinstance(questions, list):
        return []
    ids: list[str] = []
    for q in questions:
        if isinstance(q, dict):
            ids.append(str(q.get("question_id") or q.get("id") or q.get("question") or q))
        else:
            ids.append(str(q))
    return ids


def normalise_answer(entry: dict[str, Any]) -> dict[str, Any]:
    out = {
        "question_id": str(entry.get("question_id") or ""),
        "answer": str(entry.get("answer") or ""),
        "conditions": entry.get("conditions") if isinstance(entry.get("conditions"), list) else [],
        "status": entry.get("status") if entry.get("status") in ANSWER_STATUSES else "partial",
        "claims": entry.get("claims") if isinstance(entry.get("claims"), list) else [],
        "unanswered_parts": entry.get("unanswered_parts")
                            if isinstance(entry.get("unanswered_parts"), list) else [],
    }
    for claim in out["claims"]:
        if not isinstance(claim, dict):
            continue
        claim.setdefault("claim_id", "")
        claim.setdefault("text", "")
        claim.setdefault("kind", "reported")
        ev = claim.get("evidence")
        claim["evidence"] = ev if isinstance(ev, list) else []
        for item in claim["evidence"]:
            if isinstance(item, dict):
                item.setdefault("paragraph_id", "")
                item.setdefault("quote", "")
    return out


def default_for(spec: Any) -> Any:
    if isinstance(spec, str):
        low = spec.lower()
        if "list" in low or "array" in low:
            return []
        if "object" in low or "dict" in low or "map" in low:
            return {}
        if "number" in low or "int" in low or "float" in low:
            return None
        if "bool" in low:
            return False
        return ""
    if isinstance(spec, dict):
        return {}
    if isinstance(spec, list):
        return []
    return ""


def mirror_contract(result: dict[str, Any], case: dict[str, Any]) -> list[str]:
    """Ensure every case output_contract field exists in the result."""
    raw = case.get("output_contract") if isinstance(case, dict) else None
    mirrored: list[str] = []

    def ensure(payload: dict[str, Any], spec: Any, top: bool) -> None:
        if isinstance(spec, list):
            for item in spec:
                if isinstance(item, str):
                    if item not in payload:
                        payload[item] = [] if item in LIST_FIELDS else default_for("string")
                        if top:
                            mirrored.append(item)
                else:
                    ensure(payload, item, top)
            return
        if not isinstance(spec, dict):
            return
        for key, sub in spec.items():
            if key in ("required", "fields", "lists", "optional", "notes"):
                ensure(payload, sub, top)
                continue
            if isinstance(sub, dict):
                existed = key in payload
                child = payload.setdefault(key, {})
                if isinstance(child, dict):
                    ensure(child, sub, False)
                if top and not existed:
                    mirrored.append(key)
            elif key not in payload:
                payload[key] = [] if key in LIST_FIELDS else (default_for(sub) if sub is not None else "")
                if top:
                    mirrored.append(key)

    if raw is not None:
        ensure(result, raw, True)
    return mirrored


def build(case: dict[str, Any], case_path: Path, answers_path: Path
          ) -> tuple[dict[str, Any], str]:
    qids = question_ids(case)
    paper_id = str(case.get("paper_id") or case.get("paperId") or "")
    material_version = str(case.get("material_version") or case.get("version") or "")

    answers_raw: Any = None
    note = ""
    if answers_path and answers_path.exists():
        try:
            answers_raw = load_json(answers_path)
        except (json.JSONDecodeError, OSError) as e:
            note = "answers.json unreadable: %s" % e
    else:
        note = "answers draft not found: %s" % answers_path

    if isinstance(answers_raw, dict):
        answers_raw = answers_raw.get("answers", answers_raw)
    if not isinstance(answers_raw, list):
        answers_raw = []

    seen: dict[str, dict[str, Any]] = {}
    for entry in answers_raw:
        if isinstance(entry, dict):
            normed = normalise_answer(entry)
            if normed["question_id"]:
                seen[normed["question_id"]] = normed
    answers = [seen.get(qid, {"question_id": qid, "answer": "", "conditions": [],
                              "status": "input_error", "claims": [],
                              "unanswered_parts": [{"part": "whole question",
                                                    "reason": "no answer entry was written"}]})
               for qid in qids]
    for qid, entry in seen.items():  # keep answers beyond the declared list
        if qid not in qids:
            answers.append(entry)

    index, where = paragraph_index(case, case_path)
    audit_problems, audit_stats = quote_audit_impl({"answers": answers}, case, case_path)
    hard = [p for p in audit_problems if not p.startswith("WARNING")]
    soft = [p for p in audit_problems if p.startswith("WARNING")]

    answered = [a for a in answers if a["status"] == "answered"]
    weak = [a for a in answers if a["status"] in {"partial", "insufficient_evidence",
                                                  "input_error"}]
    missing = [a for a in answers if a["status"] == "input_error"]

    if not qids and not index:
        status, reason = "refused", "no question list and no paragraph text found in the case"
    elif missing or weak or hard:
        bits = []
        if missing:
            bits.append("%d question(s) without an answer entry" % len(missing))
        if weak:
            bits.append("%d answer(s) partial/insufficient" % len(weak))
        if hard:
            bits.append("%d audit problem(s)" % len(hard))
        status, reason = "partial", "; ".join(bits)
    else:
        status, reason = "success", ("every question answered with audit-clean "
                                     "verbatim evidence")

    result = base_result(case_id_of(case), status, reason)
    result.update({
        "paper_id": paper_id,
        "material_version": material_version,
        "answers": answers,
        "coverage": {
            "read": sorted({str(ev.get("paragraph_id"))
                            for a in answers
                            for c in a["claims"] if isinstance(c, dict)
                            for ev in c.get("evidence", []) if isinstance(ev, dict)
                            if ev.get("paragraph_id")}),
            "unread": [],
            "note": "coverage lists every paragraph cited by claims; unread "
                    "sections belong in unread[] with a reason",
        },
        "quote_audit": {
            "paragraphs_indexed": audit_stats["paragraphs"],
            "index_source": audit_stats["index"],
            "claims": audit_stats["claims"],
            "evidence_checked": audit_stats["evidence"],
            "problems": hard,
            "clean": not hard,
        },
    })
    result["sources"] = [{
        "source_id": paper_id or "paper",
        "path": where or "inline in case.json",
        "locator": "paragraph_id",
        "quote": "",
    }]
    for a in weak:
        result["uncertainty"].append({
            "item": "answer %s" % a["question_id"],
            "reason": a["status"] + (": " + "; ".join(
                p.get("reason", "") for p in a["unanswered_parts"] if isinstance(p, dict))
                if a["unanswered_parts"] else ""),
            "needs_human": a["status"] == "insufficient_evidence",
        })
    for problem in hard:
        result["uncertainty"].append({"item": "quote_audit", "reason": problem,
                                      "needs_human": True})
    for problem in soft:
        result["uncertainty"].append({"item": "quote_audit", "reason": problem,
                                      "needs_human": False})
    if note:
        result["uncertainty"].append({"item": "answers", "reason": note,
                                      "needs_human": True})
    if status != "success":
        result["limits"] = [reason]
    result["change_records"].append({
        "id": "qa-1",
        "action": "trace",
        "before": "per-question answers",
        "after": "%d answered, %d weak, audit %s"
                 % (len(answered), len(weak), "clean" if not hard else "dirty"),
        "reason": "a claim without a locatable verbatim quote cannot be checked",
    })
    return result, status


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Assemble result.json from the case and the answers draft (code over inference).")
    parser.add_argument("--case", required=True)
    parser.add_argument("--input-root", default="/input")
    parser.add_argument("--answers", default="/app/work/answers.json")
    parser.add_argument("--work", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    case_path = Path(args.case)
    if not case_path.exists():
        sys.stderr.write("[assemble_result] case not found: %s\n" % case_path)
        return 2
    try:
        case = load_json(case_path)
    except (json.JSONDecodeError, OSError) as e:
        sys.stderr.write("[assemble_result] case unreadable: %s\n" % e)
        return 2
    result, status = build(case, case_path, Path(args.answers))
    mirrored = mirror_contract(result, case)
    if mirrored:
        result["change_records"].append({
            "id": "qa-2",
            "action": "mirror",
            "before": "case output_contract",
            "after": "filled missing fields: " + ", ".join(mirrored),
            "reason": "the result must carry every output_contract field",
        })
    Path(args.work).mkdir(parents=True, exist_ok=True)
    write_json(Path(args.output), result)
    audit_summary = result["quote_audit"]
    print("status=%s answers=%d audit_claims=%d clean=%s mirrored=%d"
          % (status, len(result["answers"]), audit_summary["claims"],
             audit_summary["clean"], len(mirrored)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
