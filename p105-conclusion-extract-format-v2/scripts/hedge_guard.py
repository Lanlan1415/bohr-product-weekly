#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""hedge_guard.py -- quote-verified extraction with hedge-aware status (reading-05).

The reading-05 fact floor: every extracted field must (a) quote-verify against
the source (note_check.find_quote), (b) carry its conditions as verbatim
quotes, and (c) respect hedging -- a conclusion whose source sentence says
"may/suggests/possibly" may not be delivered as status=reported.

Entry schema (the agent writes /app/work/fields.json):
  {"fields": [{
      "field_id": "F1",
      "topic": "sample_size | metric | conclusion | limitation | ...",
      "value": "short extracted value",
      "status": "reported | hedged | not_reported",
      "value_quote": "verbatim slice <=80 chars from source",
      "conditions": [{"text": "...", "quote": "verbatim slice <=80 chars"}],
      "conditions_note": "why no conditions are quoted (when truly absent)"
  }]}

Checks and exit codes:
  1 quote verification  -- value_quote and every condition.quote must hit the
     source (exact/ws pass; nfc = weak, rework); <=80 chars each.
  2 hedge consistency  -- the source sentence containing value_quote is
     scanned for hedge markers (en+zh). Hedge found + status=reported is an
     ERROR (upgrade to hedged). status=hedged with no marker nearby is a
     WARNING only (markers can sit in a neighbouring sentence).
  3 completeness       -- reported/hedged need non-empty value;
     not_reported needs a note saying where the field was looked for and not
     found; duplicate field_id is an error; empty fields list is an error.

Exit: 0 = clean (warnings allowed), 1 = errors listed, 2 = usage.
Standalone CLI + library use (audit_fields(source, fields) -> report dict).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from note_check import Source, find_quote, read_text

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

MAX_QUOTE = 80
STATUSES = {"reported", "hedged", "not_reported"}
HEDGES = [
    "may", "might", "could", "suggest", "suggests", "suggested", "possibly",
    "likely", "appears", "approximately", "indicates", "hint", "presumably",
    "可能", "或许", "也许", "似乎", "提示", "暗示", "大约", "近似", "有望", "倾向于",
]
SENT_SPLIT = re.compile(r"(?<=[.!?。！？])\s+")


def sentence_of(src_text: str, start: int, end: int) -> str:
    lo = max(src_text.rfind(".", 0, start), src_text.rfind("!", 0, start),
             src_text.rfind("?", 0, start), src_text.rfind("。", 0, start),
             src_text.rfind("！", 0, start), src_text.rfind("？", 0, start))
    hi = len(src_text)
    for ch in (".", "!", "?", "。", "！", "？"):
        pos = src_text.find(ch, end)
        if pos != -1:
            hi = min(hi, pos)
    return src_text[max(0, lo):hi + 1].strip()


def has_hedge(sentence: str) -> str | None:
    low = sentence.lower()
    for marker in HEDGES:
        if marker in low:
            return marker
    return None


def audit_fields(source_text: str, fields: list) -> dict:
    # note_check.Source(path, text); r10's read_text returns (text, encoding).
    src = Source("source", source_text)
    errors: list[str] = []
    warnings: list[str] = []
    hedge_hits: list[dict] = []
    seen_ids: set[str] = set()
    if not isinstance(fields, list) or not fields:
        errors.append("fields is empty -- extract at least the case-required topics")
        return {"errors": errors, "warnings": warnings, "hedges": hedge_hits,
                "checked": 0}
    checked = 0
    for entry in fields:
        if not isinstance(entry, dict):
            errors.append("entry is not an object")
            continue
        fid = str(entry.get("field_id") or f"#${len(errors)}")
        if fid in seen_ids:
            errors.append("%s: duplicate field_id" % fid)
        seen_ids.add(fid)
        status = entry.get("status")
        if status not in STATUSES:
            errors.append("%s: status %r must be reported|hedged|not_reported"
                          % (fid, status))
            continue
        if status == "not_reported":
            if not str(entry.get("conditions_note") or entry.get("value") or "").strip():
                errors.append("%s: not_reported needs a note where it was "
                              "searched and absent" % fid)
            continue
        value = str(entry.get("value") or "").strip()
        if not value:
            errors.append("%s: %s needs a non-empty value" % (fid, status))
        quote = str(entry.get("value_quote") or "").strip()
        if not quote:
            errors.append("%s: missing value_quote" % fid)
            continue
        if len(quote) > MAX_QUOTE:
            errors.append("%s: value_quote %d chars > %d -- cut to a complete "
                          "short sentence" % (fid, len(quote), MAX_QUOTE))
            continue
        hit = find_quote(src, quote)
        if hit is None:
            errors.append("%s: value_quote not found in source -- copy, never "
                          "type; suggestion follows in note_check" % fid)
            continue
        checked += 1
        if hit["level"] == "nfc":
            warnings.append("%s: value_quote only NFC-matches (full-width/"
                            "half-width drift) -- rework" % fid)
        sentence = sentence_of(source_text, hit["start"], hit["end"])
        marker = has_hedge(sentence)
        if marker and status == "reported":
            errors.append("%s: source sentence hedges (%r) but status=reported "
                          "-- set status=hedged" % (fid, marker))
            hedge_hits.append({"field_id": fid, "marker": marker})
        elif marker and status == "hedged":
            hedge_hits.append({"field_id": fid, "marker": marker})
        elif not marker and status == "hedged":
            warnings.append("%s: status=hedged but no hedge marker in the "
                            "quote sentence -- verify the marker sits in a "
                            "neighbouring sentence" % fid)
        for j, cond in enumerate(entry.get("conditions") or []):
            cquote = str((cond or {}).get("quote") or "").strip()
            if not cquote:
                errors.append("%s: conditions[%d] missing quote" % (fid, j))
                continue
            if len(cquote) > MAX_QUOTE:
                errors.append("%s: conditions[%d].quote > %d chars"
                              % (fid, j, MAX_QUOTE))
                continue
            chit = find_quote(src, cquote)
            if chit is None:
                errors.append("%s: conditions[%d].quote not found in source"
                              % (fid, j))
            else:
                checked += 1
                if chit["level"] == "nfc":
                    warnings.append("%s: conditions[%d].quote only NFC-matches"
                                    % (fid, j))
        if not entry.get("conditions") \
                and not str(entry.get("conditions_note") or "").strip():
            errors.append("%s: no conditions quoted and no conditions_note -- "
                          "every value must carry its conditions or state "
                          "they are absent from the source" % fid)
    return {"errors": errors, "warnings": warnings, "hedges": hedge_hits,
            "checked": checked, "entries": len(fields)}


def load_fields(path: Path) -> list:
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if isinstance(data, dict):
        for key in ("fields", "extractions", "items"):
            if isinstance(data.get(key), list):
                return data[key]
        return []
    if isinstance(data, list):
        return data
    return []


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Quote-verified extraction audit with hedge-aware status.")
    parser.add_argument("--source", required=True)
    parser.add_argument("--fields", required=True)
    parser.add_argument("--json", dest="out", default="")
    args = parser.parse_args()
    try:
        # r10 read_text returns (text, encoding)
        source_text = read_text(Path(args.source))[0]
    except OSError as e:
        print("source unreadable: %s" % e)
        return 2
    try:
        fields = load_fields(Path(args.fields))
    except (OSError, json.JSONDecodeError) as e:
        print("fields unreadable: %s" % e)
        return 2
    report = audit_fields(source_text, fields)
    print("entries=%s quotes_checked=%s errors=%d warnings=%d"
          % (report.get("entries"), report["checked"], len(report["errors"]),
             len(report["warnings"])))
    for problem in report["errors"]:
        print("ERROR:", problem)
    for problem in report["warnings"]:
        print("WARN:", problem)
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                       encoding="utf-8")
    return 1 if report["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
