#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""target_guard.py -- deterministic target coverage and status-consistency audit.

Adds one narrow gate to the quote/hedge chain.  It never interprets a value:
it checks target IDs, state/value/evidence consistency, legacy condition
bindings, and two-sided source-conflict locations.  A passed audit proves
only these structural facts, not that an extraction is scientifically right.

Library: audit_targets(source_text, fields, targets=None, source_documents=None)
CLI: --source TEXT --fields FILE [--targets FILE] [--source-documents FILE]
     [--json FILE]
Exit 0 = no structural errors (warnings allowed), 1 = errors, 2 = usage.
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

STATUSES = {"reported", "hedged", "not_reported", "source_conflict",
            "extraction_failed"}
LEGACY_STATUSES = {"reported", "hedged", "not_reported"}
CONDITION_KEYS = ("experimental_condition", "experimental_conditions")
LOCATOR_KEYS = ("page", "paragraph_id", "paragraph", "section", "table_id",
                "row", "column", "figure_id", "bbox", "charspan", "locator",
                "line")


def _records(value):
    if isinstance(value, dict):
        for key in ("fields", "target_fields", "targets", "extractions", "items"):
            if isinstance(value.get(key), list):
                return value[key]
        return []
    return value if isinstance(value, list) else []


def target_ids(targets) -> list[str]:
    """Return declared IDs in order, accepting the public target-fields shapes."""
    out = []
    for pos, row in enumerate(_records(targets)):
        if isinstance(row, str) and row.strip():
            fid = row.strip()
        elif isinstance(row, dict):
            fid = str(row.get("field_id") or row.get("id") or row.get("name") or "").strip()
        else:
            continue
        if fid:
            out.append(fid)
    return out


def _field_id(entry, pos):
    return str(entry.get("field_id") or entry.get("id") or "").strip()


def _evidence(owner, keys=("evidence", "conflicts")):
    if keys == ("evidence", "conflicts") and any(
            str(owner.get(key) or "").strip() for key in ("value_quote", "verbatim", "quote")):
        return [{"quote": owner.get("value_quote") or owner.get("verbatim") or owner.get("quote")}]
    out = []
    for key in keys:
        raw = owner.get(key)
        if isinstance(raw, list):
            out.extend(x for x in raw if isinstance(x, dict))
        elif isinstance(raw, dict):
            out.append(raw)
        elif isinstance(raw, str) and raw.strip():
            out.append({"quote": raw})
    # Preserve the baseline's optional flat legacy primary-evidence form.
    if not out and (owner.get("verbatim") is not None or owner.get("quote") is not None):
        out.append(owner)
    return out


def _quote_of(anchor):
    return str(anchor.get("quote") or anchor.get("verbatim") or "").strip()


def _locators(anchor):
    return {key: anchor[key] for key in LOCATOR_KEYS
            if anchor.get(key) not in (None, "", [], {})}


def _document_id(anchor, index):
    return str(anchor.get("source_document_id") or anchor.get("document_id")
               or anchor.get("source_id") or index)


def _source_docs(raw):
    """Normalize a minimal source snapshot without inventing document content."""
    docs = []
    for index, doc in enumerate(_records(raw.get("documents", [])) if isinstance(raw, dict) else _records(raw)):
        if not isinstance(doc, dict):
            continue
        text = str(doc.get("text") or doc.get("content") or "")
        paras = doc.get("paragraphs")
        if isinstance(paras, list):
            for p in paras:
                if isinstance(p, dict) and str(p.get("text") or "").strip():
                    text += ("\n" if text else "") + str(p.get("text") or "")
        docs.append({"id": _document_id(doc, str(index + 1)), "text": text})
    return docs


def _condition_items(entry):
    raw = entry.get("conditions")
    if raw is None:
        return []
    if not isinstance(raw, list):
        return None
    return raw


def audit_targets(source_text: str, fields: list, targets=None,
                  source_documents=None) -> dict:
    """Structural target/status gate; quote matching remains delegated to note_check.

    targets=None deliberately retains the legacy hedge_guard behaviour.
    source_documents is optional; when absent only supplied source_text is
    quote-checked, so two distinct locators are required for source_conflict.
    """
    src = Source("source", source_text)
    docs = _source_docs(source_documents) if source_documents is not None else []
    errors, warnings = [], []
    coverage = {"targets": target_ids(targets) if targets is not None else [],
                "entries": 0, "statuses": {}}

    def error(message):
        errors.append(message)

    if not isinstance(fields, list) or not fields:
        error("fields is empty -- emit one classified row per requested field")
        return {"errors": errors, "warnings": warnings, "coverage": coverage}

    entries = [entry for entry in fields if isinstance(entry, dict)]
    coverage["entries"] = len(entries)
    if len(entries) != len(fields):
        error("fields contains a non-object entry")
    seen = {}
    for pos, entry in enumerate(entries):
        fid = _field_id(entry, pos)
        label = fid or "fields[%d]" % pos
        if not fid:
            error("%s: missing field_id" % label)
        elif fid in seen:
            error("%s: duplicate field_id" % fid)
        else:
            seen[fid] = entry
        status = entry.get("status")
        coverage["statuses"][label] = status
        if status not in STATUSES:
            error("%s: status %r must be reported|hedged|not_reported|"
                  "source_conflict|extraction_failed" % (label, status))
            continue

        value = entry.get("scalar", entry.get("value"))
        has_value = value is not None and (not isinstance(value, str) or bool(value.strip()))
        note = entry.get("search_note") or entry.get("conditions_note") or ""
        if status in {"reported", "hedged"}:
            if not has_value:
                error("%s: %s needs a non-empty value" % (label, status))
            if not _evidence(entry):
                error("%s: %s needs value_quote or evidence" % (label, status))
        elif status == "not_reported":
            if has_value:
                error("%s: not_reported cannot carry a value/scalar" % label)
            if not str(note).strip():
                error("%s: not_reported needs search_note/conditions_note" % label)
        elif status == "extraction_failed":
            if not str(entry.get("failure_note") or "").strip():
                error("%s: extraction_failed needs failure_note" % label)
        elif status == "source_conflict":
            if not str(entry.get("conflict_note") or "").strip():
                error("%s: source_conflict needs conflict_note" % label)
            anchors = _evidence(entry, ("conflicts", "evidence"))
            locations = set()
            found = 0
            for index, anchor in enumerate(anchors):
                quote = _quote_of(anchor)
                if not quote:
                    error("%s: conflict side %d has no quote" % (label, index + 1))
                    continue
                hit = find_quote(src, quote)
                if hit is None and docs:
                    for doc in docs:
                        doc_hit = find_quote(Source(doc["id"], doc["text"]), quote)
                        if doc_hit is not None:
                            hit = doc_hit
                            break
                if hit is None:
                    error("%s: conflict side %d quote not found in source" % (label, index + 1))
                    continue
                found += 1
                loc = _locators(anchor)
                # Character offsets are only an identity when they differ; they
                # do not replace the paragraph/page/table locator requirement.
                loc.pop("charspan", None)
                doc_id = _document_id(anchor, index)
                paragraph = anchor.get("paragraph_id") or anchor.get("paragraph")
                key = (doc_id, paragraph or "", json.dumps(loc, sort_keys=True,
                                                           ensure_ascii=False, default=str))
                locations.add(key)
            if len(anchors) < 2:
                error("%s: source_conflict needs quotes from both sides" % label)
            if found >= 2 and len(locations) < 2:
                error("%s: source_conflict needs two distinct source locations" % label)
            elif found >= 2 and not any(_locators(anchor) for anchor in anchors):
                error("%s: source_conflict needs paragraph/page/table locators" % label)

        conditions = _condition_items(entry)
        if conditions is None:
            error("%s: conditions must be a list" % label)
        elif status in {"reported", "hedged"} and not conditions:
            if not str(entry.get("conditions_note") or "").strip():
                error("%s: no conditions quoted and no conditions_note" % label)
        # Target-fields v2 uses structured condition components; legacy
        # reported/hedged drafts keep their conditions_note escape hatch.
        has_v2_condition = any(isinstance(entry.get(key), dict)
                               for key in CONDITION_KEYS)
        if status in {"reported", "hedged"} and not conditions and has_v2_condition \
                and not str(entry.get("conditions_note") or "").strip():
            error("%s: target condition component is not bound to conditions/conditions_note" % label)

        # Legacy condition binding is checked here as well as in hedge_guard so
        # this standalone gate is useful; assemble_result runs both gates.
        if isinstance(conditions, list):
            for index, cond in enumerate(conditions):
                if not isinstance(cond, dict):
                    error("%s: conditions[%d] must be an object" % (label, index))
                    continue
                quote = str(cond.get("quote") or "").strip()
                if not quote:
                    error("%s: conditions[%d] missing quote" % (label, index))
                elif find_quote(src, quote) is None:
                    error("%s: conditions[%d].quote not found in source" % (label, index))

        # New target-fields v2 components use the same state vocabulary.  A
        # missing component is left to the existing component contract; this
        # gate only catches an explicitly contradictory component state.
        for key in CONDITION_KEYS:
            component = entry.get(key)
            if not isinstance(component, dict):
                continue
            cstatus = component.get("status")
            cvalue = component.get("value", component.get("summary"))
            has_cvalue = cvalue is not None and (not isinstance(cvalue, str) or bool(cvalue.strip()))
            if cstatus == "reported" and not has_cvalue:
                error("%s: %s=reported but has no value/summary" % (label, key))
            elif cstatus == "not_reported":
                if has_cvalue:
                    error("%s: %s=not_reported but carries a value/summary" % (label, key))
                if not str(component.get("search_note") or "").strip():
                    error("%s: %s=not_reported needs search_note" % (label, key))
            elif cstatus == "not_applicable" and not str(component.get("reason") or "").strip():
                error("%s: %s=not_applicable needs reason" % (label, key))

    if targets is not None:
        required = target_ids(targets)
        if len(required) != len(set(required)):
            error("target-fields contains duplicate field_id values")
        for fid in required:
            if fid not in seen:
                error("%s: requested field is missing -- emit a classified gap" % fid)
        for fid in seen:
            if fid and fid not in set(required):
                error("%s: unrequested field in extraction" % fid)

    # Keep the old warning channel and a stable report shape for callers.
    if any(status == "hedged" for status in coverage["statuses"].values()):
        warnings.append("hedged status still requires the hedge_guard quote/sentence audit")
    return {"errors": errors, "warnings": warnings, "coverage": coverage}


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True)
    parser.add_argument("--fields", required=True)
    parser.add_argument("--targets", default="")
    parser.add_argument("--source-documents", default="")
    parser.add_argument("--json", dest="out", default="")
    args = parser.parse_args()
    try:
        source_text = read_text(Path(args.source))[0]
        raw_fields = load_json(Path(args.fields))
    except (OSError, json.JSONDecodeError) as exc:
        print("inputs unreadable: %s" % exc)
        return 2
    fields = _records(raw_fields)
    targets = load_json(Path(args.targets)) if args.targets else None
    docs = load_json(Path(args.source_documents)) if args.source_documents else None
    report = audit_targets(source_text, fields, targets, docs)
    print("entries=%d targets=%d errors=%d warnings=%d"
          % (report["coverage"]["entries"], len(report["coverage"]["targets"]),
             len(report["errors"]), len(report["warnings"])))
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
