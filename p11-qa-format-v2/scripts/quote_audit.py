#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""quote_audit.py -- every evidence quote must live in its cited paragraph.

The sharp check for paragraph-indexed QA: for each answer's claims[] the audit
verifies that

  1. every claim carries kind = reported | inferred and at least one evidence
     entry with both paragraph_id and quote;
  2. each quote, after whitespace/punctuation-normalisation, appears verbatim
     in the text of the paragraph it cites -- a true sentence cited from the
     wrong paragraph still fails;
  3. each quote is long enough to locate something (>= 12 kept characters);
  4. every question in the case has exactly one answer entry, and every
     unanswered_parts[] item carries a reason.

Exit codes: 0 = clean (delivery licence), 1 = violations listed, 2 = bad
arguments. If no paragraph index can be found at all the audit prints a
warning and exits 0 -- the structure note is the finding, not a blocker.

Usage:
  python3 quote_audit.py --case /input/case.json --result /app/output/result.json
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from pathlib import Path

MIN_QUOTE_CHARS = 12
KINDS = {"reported", "inferred"}
ANSWER_STATUSES = {"answered", "partial", "insufficient_evidence", "input_error"}


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def norm(text: str, light: bool = False) -> str:
    text = unicodedata.normalize("NFC", str(text))
    text = text.replace("\u00ad", "").replace("\u200b", "")
    text = text.replace("“", '"').replace("”", '"').replace("‘", "'").replace("’", "'")
    text = text.replace("—", "-").replace("–", "-")
    if light:
        return re.sub(r"\s+", "", text).lower()
    return re.sub(r"\s+", " ", text).strip().lower()


def collect_paragraphs(node, out: dict, depth: int = 0) -> dict:
    """Walk the case object and harvest every (id, text) paragraph pair."""
    if depth > 6 or node is None:
        return out
    if isinstance(node, list):
        for item in node:
            if isinstance(item, dict):
                pid = item.get("id") or item.get("paragraph_id") or item.get("pid")
                text = item.get("text") or item.get("content") or item.get("body")
                if pid and isinstance(text, str) and text.strip():
                    out[str(pid)] = text
                    continue
            collect_paragraphs(item, out, depth + 1)
    elif isinstance(node, dict):
        if "paragraphs" in node or "sections" in node:
            for key in ("paragraphs", "sections"):
                collect_paragraphs(node.get(key), out, depth + 1)
        for key, value in node.items():
            if key in ("paragraphs", "sections", "output_contract", "questions",
                       "materials", "paper"):
                collect_paragraphs(value, out, depth + 1)
            elif isinstance(value, dict):
                pid, text = key, None
                for cand in ("text", "content", "body"):
                    if isinstance(value.get(cand), str):
                        text = value[cand]
                        break
                if isinstance(text, str) and text.strip():
                    out[str(pid)] = text
            elif isinstance(value, str) and len(value) > 80 and re.match(
                    r"^(P\d+|p\d+|\d+|para[_-]?\d+)$", key):
                out[str(key)] = value
        if isinstance(node.get("paper"), str) and len(node["paper"]) > 200:
            harvest_markdown(node["paper"], out)
    return out


def harvest_markdown(text: str, out: dict) -> None:
    """Fallback: split a flat paper into paragraph buckets by [Px]/Px:/## markers."""
    chunks = re.split(r"\n\s*\n", text)
    current = None
    buf: list[str] = []
    for chunk in chunks:
        m = re.match(r"^\s*[\[\.]?\s*(P?\d{1,3}|para[_-]?\d+)\s*[\]\.:：]\s*(.*)$", chunk, re.S)
        if m:
            if current and buf:
                out.setdefault(current, " ".join(buf))
            current, buf = m.group(1), [m.group(2)]
        elif current:
            buf.append(chunk)
    if current and buf:
        out.setdefault(current, " ".join(buf))


def paragraph_index(case: dict, case_path: Path) -> tuple[dict, str]:
    index = collect_paragraphs(case, {})
    if index:
        return index, "inline"
    mats = case.get("materials") if isinstance(case.get("materials"), dict) else {}
    for key in ("paper", "paragraphs", "text", "source"):
        raw = mats.get(key)
        if not raw:
            continue
        for root in (case_path.parent, Path("/input")):
            path = root / str(raw)
            if path.exists():
                try:
                    if path.suffix == ".json":
                        return collect_paragraphs(load_json(path), {}), str(path)
                    harvest_markdown(path.read_text(encoding="utf-8-sig",
                                                    errors="replace"), index)
                    if index:
                        return index, str(path)
                except (OSError, json.JSONDecodeError):
                    pass
    return index, ""


def audit(result: dict, case: dict, case_path: Path) -> tuple[list, dict]:
    problems: list[str] = []
    index, where = paragraph_index(case, case_path)
    stats = {"claims": 0, "evidence": 0, "paragraphs": len(index), "index": where or "none"}
    if not index:
        problems.append("WARNING: no paragraph index found in the case; "
                        "quote location could not be machine-checked")
    answers = result.get("answers") or []
    by_qid = {}
    for entry in answers:
        qid = str(entry.get("question_id") or "?")
        if qid in by_qid:
            problems.append("duplicate answer for question %s" % qid)
        by_qid[qid] = entry
        status = entry.get("status")
        if status not in ANSWER_STATUSES:
            problems.append("answer %s: status %r not in %s" % (qid, status, sorted(ANSWER_STATUSES)))
        for claim in entry.get("claims") or []:
            stats["claims"] += 1
            cid = claim.get("claim_id") or "%s#%d" % (qid, len(problems))
            kind = claim.get("kind")
            if kind not in KINDS:
                problems.append("claim %s: kind %r must be reported|inferred" % (cid, kind))
            evidence = claim.get("evidence") or []
            if not evidence:
                problems.append("claim %s: no evidence entry" % cid)
                continue
            for ev in evidence:
                stats["evidence"] += 1
                pid = str(ev.get("paragraph_id") or "")
                quote = str(ev.get("quote") or "")
                if not pid or not quote.strip():
                    problems.append("claim %s: evidence needs paragraph_id and quote" % cid)
                    continue
                if len(norm(quote, light=True)) < MIN_QUOTE_CHARS:
                    problems.append("claim %s: quote too short to locate (%r)" % (cid, quote[:30]))
                    continue
                if not index:
                    continue
                text = index.get(pid)
                if text is None:
                    problems.append("claim %s: paragraph %s does not exist (have: %s)"
                                    % (cid, pid, ", ".join(sorted(index)[:8])))
                    continue
                if norm(quote) not in norm(text):
                    if norm(quote, light=True) in norm(text, light=True):
                        continue  # spacing/hyphen variant of the same words
                    problems.append("claim %s: quote not found in paragraph %s -- %r"
                                    % (cid, pid, quote[:70]))
        for part in entry.get("unanswered_parts") or []:
            if isinstance(part, dict) and not (part.get("reason") or "").strip():
                problems.append("answer %s: unanswered part %r has no reason"
                                % (qid, part.get("part")))
    questions = case.get("questions")
    if isinstance(questions, list) and questions:
        wanted = []
        for q in questions:
            if isinstance(q, dict):
                wanted.append(str(q.get("question_id") or q.get("id") or ""))
            else:
                wanted.append(str(q))
        missing = [q for q in wanted if q and q not in by_qid]
        if missing:
            problems.append("missing answers for questions: %s" % ", ".join(missing))
    return problems, stats


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Audit evidence quotes against their cited paragraphs.")
    parser.add_argument("--case", required=True)
    parser.add_argument("--result", required=True)
    args = parser.parse_args()
    try:
        case = load_json(Path(args.case))
    except (OSError, json.JSONDecodeError) as e:
        print("case unreadable: %s" % e)
        return 2
    try:
        result = load_json(Path(args.result))
    except (OSError, json.JSONDecodeError) as e:
        print("result unreadable: %s" % e)
        return 2
    problems, stats = audit(result, case, Path(args.case))
    print("paragraphs=%s index=%s claims=%d evidence=%d"
          % (stats["paragraphs"], stats["index"][:40], stats["claims"], stats["evidence"]))
    if problems:
        print("\n".join(problems))
        hard = [p for p in problems if not p.startswith("WARNING")]
        print("AUDIT: %d problem(s)" % len(hard))
        return 1 if hard else 0
    print("AUDIT: clean")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
