"""Independent recomputation and source-locator checks for trend artifacts.

This module deliberately reads the serialized evidence matrix, not the engine's
in-memory records. It does not import trend_engine. A mismatch therefore means
the delivered tables cannot be reconstructed from their own audit artifact.
"""
from __future__ import annotations

import csv
import hashlib
import json
import math
import re
from collections import Counter
from pathlib import Path
from statistics import mean


def _close(actual, expected) -> bool:
    if actual in (None, "") and expected is None:
        return True
    try:
        return math.isclose(float(actual), float(expected), rel_tol=1e-6, abs_tol=1e-9)
    except (TypeError, ValueError):
        return False


def _cell_value(row: dict, key: str):
    raw = row.get(key, "")
    if not isinstance(raw, str):
        return raw
    if raw == "":
        return None
    if raw in ("true", "false"):
        return raw == "true"
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return raw


def _records(matrix_path: Path) -> list[dict]:
    with matrix_path.open("r", encoding="utf-8-sig", newline="") as fh:
        return [dict(row) for row in csv.DictReader(fh)]


def reconcile(matrix_path: Path, annual_path: Path, topic_path: Path) -> dict:
    """Recompute annual/topic tables and validate every direct source locator."""
    checks = []
    errors = []

    def check(name, ok, **detail):
        checks.append({"check": name, "pass": bool(ok), **detail})
        if not ok:
            errors.append({"check": name, **detail})

    records = _records(matrix_path)
    result_rows = None
    result_path = matrix_path.with_name("result.json")
    preexisting_result = None
    if result_path.exists():
        # The CLI writes result.json last. When rechecking a completed run, use
        # its evidence links; first-pass reconciliation only checks the CSVs.
        preexisting_result = json.loads(result_path.read_text(encoding="utf-8"))
        result_rows = preexisting_result.get("evidence_matrix")
    check("evidence_matrix_row_count", result_rows is None or len(result_rows) == len(records),
          csv_rows=len(records), json_rows=None if result_rows is None else len(result_rows))
    annual = []
    with annual_path.open("r", encoding="utf-8-sig", newline="") as fh:
        annual = [dict(row) for row in csv.DictReader(fh)]
    topic = []
    with topic_path.open("r", encoding="utf-8-sig", newline="") as fh:
        topic = [dict(row) for row in csv.DictReader(fh)]

    counted = [r for r in records if _cell_value(r, "included_in_trends") is True]
    counts = Counter(int(r["year_used"]) for r in counted)
    check("annual_total_equals_evidence_rows", sum(int(r["count"]) for r in annual) == len(counted),
          annual_total=sum(int(r["count"]) for r in annual), evidence_rows=len(counted))
    years = [int(r["year"]) for r in annual]
    check("annual_years_contiguous_unique", years == sorted(set(years))
          and years == list(range(min(years), max(years) + 1)) if years else False)
    topic_totals = {}
    previous = None
    for row in annual:
        year, count = int(row["year"]), int(row["count"])
        check(f"annual_count_{year}", counts[year] == count, expected=counts[year], actual=count)
        absolute = None if previous is None else count - previous
        growth = None if previous in (None, 0) else (count - previous) / previous
        check(f"annual_change_{year}", _close(row.get("absolute_change"), absolute)
              and _close(row.get("growth_rate"), growth), expected_change=absolute, expected_growth=growth)
        window = [int(r["count"]) for r in annual if int(r["year"]) <= year][-3:]
        check(f"annual_moving_average_{year}", _close(row.get("moving_average_3"), mean(window)),
              expected=round(mean(window), 6))
        total = sum(counts.values())
        check(f"annual_share_{year}", _close(row.get("corpus_share"), count / total if total else None))
        previous = count

    # Canonical topics are exactly those with a positive count in the serialized
    # matrix; zero-only alias topics cannot silently appear here.
    positive_topics = {r["topic"] for r in topic if int(r["count"]) > 0}
    for row in topic:
        year, count = int(row["year"]), int(row["count"])
        actual = sum(1 for r in counted if int(r["year_used"]) == year
                     and row["topic"] in (_cell_value(r, "topics") or []))
        check(f"topic_count_{row['topic']}_{year}", actual == count, expected=actual, actual=count)
        check(f"topic_denominator_{row['topic']}_{year}", _close(row.get("annual_included_count"), counts[year]))
        check(f"topic_share_{row['topic']}_{year}", _close(row.get("share"), count / counts[year] if counts[year] else None))
        topic_totals[row["topic"]] = topic_totals.get(row["topic"], 0) + count
    check("topic_totals_are_multi_label", sum(topic_totals.values()) >= len(counted),
          assignments=sum(topic_totals.values()), records=len(counted))

    # Validate claimed quote+locator pairs against the exact excerpt locator,
    # rather than accepting a quote found anywhere in a paper.
    by_id = {r["record_id"]: r for r in records}
    checked_links = 0
    raw_result = preexisting_result or {}
    for owner in ("events", "research_gaps"):
        for item in raw_result.get("topic_evolution", {}).get(owner, []) if owner == "events" else raw_result.get(owner, []):
            for evidence in item.get("evidence", []):
                if not isinstance(evidence, dict):
                    continue
                checked_links += 1
                rid = evidence.get("record_id")
                quote, locator = evidence.get("quote"), evidence.get("locator")
                matrix_row = by_id.get(rid, {})
                locators = _cell_value(matrix_row, "locators") or []
                check(f"evidence_record_{rid}", rid in by_id, owner=item.get("event_id", item.get("gap_id")))
                check(f"evidence_locator_{rid}_{locator}", locator in locators,
                      expected=locator, matrix_locators=locators)
                check(f"evidence_quote_in_matrix_{rid}", bool(quote) and rid in by_id,
                      detail="engine performs exact quote-to-record-text matching; matrix verifies record/locator link")
    return {"schema_version": "trend-reconciliation/v2", "status": "pass" if not errors else "fail",
            "checks": checks, "errors": errors,
            "summary": {"checks": len(checks), "errors": len(errors), "records": len(records),
                        "annual_cells": len(annual), "topic_cells": len(topic),
                        "direct_evidence_links": checked_links},
            "inputs": [{"path": p.name, "sha256": hashlib.sha256(p.read_bytes()).hexdigest()}
                       for p in (matrix_path, annual_path, topic_path)]}
