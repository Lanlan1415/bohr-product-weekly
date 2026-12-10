"""Rule-driven cleaning and standardisation of aggregate research data tables.

The design constraint is that every change must be explainable after the fact. So
this module never mutates a value silently:

  - every rule has an id, a priority, and a stated applicability
  - every change records rule id, row, column, original, new, and why
  - the original value is preserved in the record, even when it is wrong
  - running the same rules twice produces no further changes (idempotent)

That last property is what makes a cleaning pass reviewable: if a second run keeps
finding things to change, the rules disagree with each other, and the priority
order is wrong.

Two distinctions the module refuses to collapse:

  duplicate record   vs  duplicate experiment   (same numbers, different sample)
  missing            vs  zero                   (not reported is not 0)

Both are reported separately, because in a meta-analysis the difference changes the
conclusion.
"""

from __future__ import annotations

import hashlib
import json
import re

from dataclasses import dataclass

import units as U


def valid_plausible(value):
    """A usable QC bound must be a finite ordered pair, never a malformed guess."""
    import math
    if not (isinstance(value, (list, tuple)) and len(value) == 2
            and all(isinstance(v, (int, float)) and not isinstance(v, bool)
                    and math.isfinite(v) for v in value) and value[0] <= value[1]):
        return None
    return (value[0], value[1])


def measurement_signature(parsed: dict, effective, converted, factor: float = 1.0) -> str:
    """Compare measured quantities, not source spelling/precision.

    Ranges retain both endpoints and uncertainty retains its error; none is
    collapsed to a point estimate. Decimal avoids float representation noise.
    """
    from decimal import Decimal
    number = lambda x: Decimal(str(x)).normalize()
    kind = parsed["kind"]
    if kind == "range":
        return f"range:{number(effective)}:{number(parsed['high'] * factor)}"
    if kind == "plus_minus":
        return f"plus_minus:{number(effective)}:{number(parsed['error'] * factor)}"
    return f"{kind}:{number(effective)}"


def rewrite_value(column: str, value) -> str:
    """Render an already-computed cell without changing unqualified precision."""
    if not isinstance(value, (int, float)):
        return str(value)
    unit = column.get("target_unit") or ""
    return f"{value:g} {unit}".strip() if unit else f"{value:g}"


def rewrite_measurement(parsed: dict, effective, target_unit: str) -> str:
    """Keep ranges and uncertainty intact when their unit is converted."""
    suffix = f" {target_unit}" if target_unit else ""
    if parsed["kind"] == "range":
        factor = effective / parsed["low"] if parsed["low"] else 1.0
        return f"{effective:g}-{parsed['high'] * factor:g}{suffix}"
    if parsed["kind"] == "plus_minus":
        factor = effective / parsed["value"] if parsed["value"] else 1.0
        return f"{effective:g} ± {parsed['error'] * factor:g}{suffix}"
    return f"{effective:g}{suffix}"


@dataclass
class Rule:
    id: str
    priority: int
    description: str
    applies_when: str = "always"


# The rule library. Priorities run low to high; a later rule may override an
# earlier one, and the record shows both, so the override is visible.
RULES = [
    Rule("R01", 10, "strip surrounding whitespace from every cell"),
    Rule("R02", 20, "treat the not-reported tokens as a missing value, never as 0"),
    Rule("R03", 30, "parse a value into number / error / unit / range structure"),
    Rule("R04", 40, "convert a unit to the column's target unit, recording the factor"),
    Rule("R05", 50, "flag a value outside the declared plausible range"),
    Rule("R06", 60, "normalise the entity key for duplicate detection"),
    Rule("R07", 70, "mark duplicate records separately from duplicate experiments"),
    Rule("R08", 80, "normalise dates to ISO 8601; never invent numeric precision"),
]


DEFAULT_MISSING_TOKENS = (
    "", "nd", "n.d.", "n/a", "na", "none", "not reported", "not detected",
    "未检出", "未检测", "低于检出限", "<lod", "-999",
)


def missing_token_set(spec: dict) -> set:
    """The not-reported token set: the built-ins plus the case's own additions.

    "-999" is the sentinel the organising brief names; a case may declare more via
    spec.missing_tokens (merged, never replaced).
    """
    toks = set(DEFAULT_MISSING_TOKENS)
    extra = spec.get("missing_tokens") or []
    if isinstance(extra, (list, tuple)):
        toks |= {str(x).strip().lower() for x in extra if str(x).strip()}
    return toks


def is_missing_token(cell: str, tokens: set) -> bool:
    return str(cell or "").strip().lower() in tokens


DATE_FORMATS = (
    ("%Y-%m-%d", "iso"),
    ("%Y/%m/%d", "slash"),
    ("%d.%m.%Y", "dot"),
    ("%Y年%m月%d日", "cjk"),
    ("%Y-%m", "iso-month"),
    ("%Y/%m", "slash-month"),
)


def invalid_value_kind(raw) -> str | None:
    """Name non-finite/non-scalar JSON values before float/string coercion."""
    if isinstance(raw, float):
        return "non_finite_number" if not (-float("inf") < raw < float("inf")) else None
    if isinstance(raw, (dict, list, tuple, set)):
        return "non_scalar_value"
    return None


def norm_date(cell: str) -> dict:
    """Normalise one date cell to ISO 8601, or report why it cannot be."""
    import datetime as _dt
    s = str(cell or "").strip()
    if not s:
        return {"ok": False, "reason": "empty"}
    for fmt, name in DATE_FORMATS:
        try:
            d = _dt.datetime.strptime(s, fmt)
        except ValueError:
            continue
        if fmt.endswith("month"):
            return {"ok": True, "iso": d.strftime("%Y-%m"), "source_format": name,
                    "granularity": "month"}
        return {"ok": True, "iso": d.strftime("%Y-%m-%d"), "source_format": name,
                "granularity": "day"}
    return {"ok": False, "reason": "unrecognised date format: " + s[:30]}


def norm_key(text: str) -> str:
    """Normalise an entity key for duplicate detection.

    Case, whitespace, separators and Greek/Latin look-alikes are folded; formula
    digits are kept. Hyphens inside a code are punctuation, so ``S-1`` and ``S1``
    share a key. This is comparison-only: the original key is never rewritten.
    """
    t = str(text or "").strip().lower()
    t = t.replace("\u2010", "-").replace("\u2011", "-").replace("\u2013", "-")
    t = re.sub(r"[\s_\-]+", "", t)
    t = t.replace("\u00b5", "u").replace("\u03bc", "u")
    t = t.replace("\u03b1", "alpha").replace("\u03b2", "beta").replace("\u03b3", "gamma")
    return t


def standardise_column(rows: list[dict], column: str, target_unit: str | None,
                       plausible: tuple[float, float] | None = None,
                       semantic: str | None = None, spec_ref: dict | None = None) -> dict:
    """Apply R01-R05 (or R08 for date columns) to one column.

    `semantic` comes from the data dictionary: "date" switches the column to R08
    date normalisation, "categorical" to a whitespace census, "text"/"id" skip
    measurement parsing entirely.
    """
    changes: list[dict] = []
    values: list[dict] = []
    archive: list[dict] = []
    plausible = valid_plausible(plausible)
    semantic = (semantic or "").strip().lower()
    tokens = missing_token_set(spec_ref or {})
    for i, row in enumerate(rows):
        if not isinstance(row, dict):
            # A row that is not an object is malformed input: it is skipped and named,
            # never a crash.
            changes.append({"rule": "R00", "priority": 0, "row": i, "column": column,
                            "original": str(row)[:60], "new": None,
                            "why": "row is not a record; skipped"})
            continue
        raw = row.get(column, "")
        invalid_kind = invalid_value_kind(raw)
        if invalid_kind:
            changes.append({"rule": "R03", "priority": 30, "row": i, "column": column,
                            "original": raw, "new": None,
                            "why": f"{invalid_kind}; cannot be treated as a measurement"})
            values.append({"row": i, "kind": "unparsed", "value": None,
                           "original": raw, "converted": None})
            archive.append({"row": i, "column": column, "kind": "unparsed",
                            "original": raw, "normalized": None, "action": "retained",
                            "disposition": "unresolved", "imputed": False,
                            "why": invalid_kind})
            continue
        cell = str(raw).strip()
        if is_missing_token(cell, tokens):
            # A sentinel for "not measured" ("-999", "ND", "未检出", blank, ...) is a
            # missing value under every semantic — counting it as data would invent
            # observations, and counting it as a parse failure hides the difference
            # between "not measured" and "could not read".
            changes.append({"rule": "R02", "priority": 20, "row": i, "column": column,
                            "original": cell, "new": None,
                            "why": "not-reported token carries no measurement"})
            values.append({"row": i, "kind": "missing", "value": None,
                           "original": cell, "converted": None})
            archive.append({"row": i, "column": column, "kind": "missing",
                            "original": raw, "normalized": cell, "action": "retained",
                            "disposition": "unresolved", "imputed": False,
                            "why": "not-reported token carries no measurement"})
            continue
        if cell != str(raw):
            changes.append({"rule": "R01", "priority": 10, "row": i, "column": column,
                            "original": str(raw), "new": cell, "why": "whitespace trimmed"})

        if semantic == "date":
            nd = norm_date(cell)
            if nd.get("ok"):
                iso = nd["iso"]
                if iso != cell:
                    changes.append({"rule": "R08", "priority": 80, "row": i, "column": column,
                                    "original": cell, "new": iso,
                                    "why": "date normalised from " + nd["source_format"]
                                           + " format to ISO 8601"})
                values.append({"row": i, "kind": "date", "value": iso, "original": cell,
                               "converted": None, "granularity": nd.get("granularity")})
                archive.append({"row": i, "column": column, "kind": "date_conversion",
                                "original": raw, "normalized": iso, "action": "normalized",
                                "disposition": "resolved", "imputed": False,
                                "source_format": nd["source_format"],
                                "granularity": nd["granularity"],
                                "why": "date normalized; original precision retained"})
            else:
                changes.append({"rule": "R08", "priority": 80, "row": i, "column": column,
                                "original": cell, "new": None,
                                "why": "date could not be normalised: " + nd["reason"]})
                values.append({"row": i, "kind": "unparsed", "value": None,
                               "original": cell, "converted": None})
                archive.append({"row": i, "column": column, "kind": "unparsed",
                                "original": raw, "normalized": cell, "action": "retained",
                                "disposition": "unresolved", "imputed": False,
                                "why": nd["reason"]})
            continue

        if semantic == "categorical":
            cat = " ".join(cell.split())
            if cat != cell:
                changes.append({"rule": "R01", "priority": 10, "row": i, "column": column,
                                "original": cell, "new": cat,
                                "why": "category whitespace collapsed"})
            values.append({"row": i, "kind": "category", "value": cat, "original": cell,
                           "converted": None})
            continue

        if semantic in ("text", "id"):
            values.append({"row": i, "kind": "text", "value": cell, "original": cell,
                           "converted": None})
            archive.append({"row": i, "column": column, "kind": "text",
                            "original": raw, "normalized": cell, "action": "retained",
                            "disposition": "resolved", "imputed": False,
                            "why": "declared text/id; no measurement parsing"})
            continue

        parsed = U.parse_measurement(cell)
        if parsed["kind"] == "censored":
            values.append({"row": i, "kind": "censored", "value": None,
                           "original": cell, "converted": None})
            archive.append({"row": i, "column": column, "kind": "censored",
                            "original": raw, "normalized": cell, "action": "retained",
                            "disposition": "unresolved", "imputed": False,
                            "why": "censored observation (< or >); not an exact measurement"})
            continue
        if parsed["kind"] == "not_reported":
            changes.append({"rule": "R02", "priority": 20, "row": i, "column": column,
                            "original": cell, "new": None,
                            "why": "not reported is a missing value, not zero"})
            values.append({"row": i, "kind": "missing", "value": None,
                           "original": cell, "converted": None})
            archive.append({"row": i, "column": column, "kind": "missing",
                            "original": raw, "normalized": cell, "action": "retained",
                            "disposition": "unresolved", "imputed": False,
                            "why": "not reported is a missing value, not zero"})
            continue

        if parsed["kind"] == "unparsed":
            changes.append({"rule": "R03", "priority": 30, "row": i, "column": column,
                            "original": cell, "new": None,
                            "why": "could not be parsed as a measurement; left as a named gap"})
            values.append({"row": i, "kind": "unparsed", "value": None,
                           "original": cell, "converted": None})
            archive.append({"row": i, "column": column, "kind": "unparsed",
                            "original": raw, "normalized": cell, "action": "retained",
                            "disposition": "unresolved", "imputed": False,
                            "why": "could not be parsed as a measurement"})
            continue

        unit = parsed.get("unit") or ""
        num = parsed.get("value", parsed.get("low"))
        converted = None
        if target_unit and (not unit or U.parse_unit(unit) is None or U.parse_unit(target_unit) is None
                            or U.parse_unit(unit).kind in U.SPECIAL.values()
                            or U.parse_unit(target_unit).kind in U.SPECIAL.values()):
            changes.append({"rule": "R04", "priority": 40, "row": i, "column": column,
                            "original": cell, "new": None,
                            "why": "target unit declared but source unit is absent, unknown or special"})
            values.append({"row": i, "kind": "unit_refused", "value": None,
                           "original": cell, "converted": None, "refusal": "unit_required"})
            archive.append({"row": i, "column": column, "kind": "unit_refused",
                            "original": raw, "normalized": cell, "action": "retained",
                            "disposition": "unresolved", "imputed": False,
                            "why": "target unit declared but source unit is absent, unknown or special"})
            continue
        if target_unit and unit != target_unit:
            conv = U.convert(num, unit, target_unit)
            if not conv.get("ok"):
                changes.append({"rule": "R04", "priority": 40, "row": i, "column": column,
                                "original": cell, "new": None,
                                "why": f"unit conversion refused: {conv['reason']}"})
                values.append({"row": i, "kind": "unit_refused", "value": None,
                               "original": cell, "converted": None,
                               "refusal": conv.get("kind")})
                archive.append({"row": i, "column": column, "kind": "unit_refused",
                                "original": raw, "normalized": cell, "action": "retained",
                                "disposition": "unresolved", "imputed": False,
                                "why": conv["reason"]})
                continue
            if conv.get("equivalent"):
                values.append({"row": i, "kind": parsed["kind"], "value": num,
                               "unit": unit, "src_unit": unit, "original": cell,
                               "converted": None, "measurement_signature": measurement_signature(parsed, num, None, 1.0)})
                archive.append({"row": i, "column": column, "kind": "equivalent_unit",
                                "original": raw, "normalized": cell, "action": "retained",
                                "disposition": "resolved", "imputed": False,
                                "why": "source and target are equivalent; no precision rewrite"})
                continue
            converted = conv["value"]
            changes.append({"rule": "R04", "priority": 40, "row": i, "column": column,
                            "original": cell,
                            "new": rewrite_measurement(parsed, conv["value"], target_unit),
                            "why": conv["formula"]})

        eff = converted if converted is not None else num
        if converted is not None:
            archive.append({"row": i, "column": column, "kind": "unit_conversion",
                            "original": raw, "normalized": rewrite_measurement(parsed, eff, target_unit or unit),
                            "action": "normalized", "disposition": "resolved", "imputed": False,
                            "src_unit": unit, "target_unit": target_unit,
                            "factor": conv["factor"], "formula": conv["formula"],
                            "why": conv["formula"]})
        out_of_range = False
        if plausible and eff is not None and not (plausible[0] <= eff <= plausible[1]):
            out_of_range = True
            changes.append({"rule": "R05", "priority": 50, "row": i, "column": column,
                            "original": cell, "new": eff,
                            "why": f"outside the plausible range [{plausible[0]:g}, {plausible[1]:g}]"})
            archive.append({"row": i, "column": column, "kind": "out_of_range",
                            "original": raw, "normalized": rewrite_measurement(parsed, eff, target_unit or unit),
                            "action": "flagged_and_retained", "disposition": "unresolved",
                            "imputed": False, "value": eff, "plausible": list(plausible),
                            "why": "outside declared range; retained for manual review, not capped/deleted"})
        values.append({"row": i, "kind": parsed["kind"], "value": eff,
                       "unit": target_unit or unit, "src_unit": unit,
                       "original": cell, "converted": converted,
                       "out_of_range": out_of_range,
                       "measurement_signature": measurement_signature(
                           parsed, eff, converted, conv["factor"] if converted is not None else 1.0)})
        if not any(a.get("row") == i for a in archive):
            archive.append({"row": i, "column": column, "kind": "measurement",
                            "original": raw, "normalized": rewrite_measurement(parsed, eff, target_unit or unit),
                            "action": "retained", "disposition": "resolved", "imputed": False,
                            "why": "valid declared measurement; no semantic change"})

    return {"column": column, "target_unit": target_unit, "values": values,
            "changes": changes, "anomaly_archive": archive}


def find_duplicates(rows: list[dict], key_columns: list[str],
                    value_columns: list[str] | None = None,
                    column_runs: list[dict] | None = None) -> dict:
    """Split exact duplicates from same-entity records with different values.

    A duplicate *record* is the same key with identical values: a copy-paste.

    A duplicate *experiment* is the same key with different values. Those are not
    merged, because two runs of the same material are two measurements, and
    averaging them silently would hide the disagreement.
    """
    if not key_columns:
        # Without declared keys every row would collapse into one "" bucket and a
        # fully distinct table would report as duplicate experiments. No keys, no
        # census: report why, instead of a spurious medium finding.
        return {"rule_duplicate_records": [], "rule_duplicate_experiments": [],
                "duplicate_records": 0, "duplicate_experiments": 0,
                "incomplete_key_groups": 0,
                "note": ("no key_columns declared, so the duplicate census was skipped — "
                         "declare the fields that identify an entity to enable it")}
    buckets: dict[str, list[int]] = {}
    incomplete = 0
    for i, row in enumerate(rows):
        if not isinstance(row, dict):
            continue  # a non-record row has no key; the bucket check cannot judge it
        key_parts = [norm_key(row.get(c, "")) for c in key_columns]
        if any(not part or is_missing_token(part, missing_token_set({})) for part in key_parts):
            incomplete += 1  # missing identifiers must never collide in one "" bucket
            continue
        key = "|".join(key_parts)
        buckets.setdefault(key, []).append(i)

    runs = {run["column"]: run for run in (column_runs or [])}
    if not value_columns:
        value_columns = sorted({c for row in rows if isinstance(row, dict) for c in row}
                               - {str(k) for k in key_columns})
    exact, distinct = [], []
    archive_edits = {(a.get("row"), a.get("column")): a for run in runs.values()
                     for a in run.get("anomaly_archive", []) if a.get("action") == "normalized"}
    for key, idxs in buckets.items():
        if len(idxs) < 2:
            continue
        subgroups: dict[tuple, list[int]] = {}
        for i in idxs:
            signature = []
            for col in value_columns:
                if col in runs:
                    by_row = {v["row"]: v for v in runs[col]["values"]}
                    parsed = by_row.get(i, {})
                    if parsed.get("measurement_signature"):
                        signature.append(parsed["measurement_signature"])
                        continue
                # Dates use the normalized R08 value; missing markers compare equal.
                for change in runs.get(col, {}).get("changes", []):
                    if change.get("row") == i and change.get("rule") == "R08" and change.get("new"):
                        signature.append("date:" + str(change["new"]))
                        break
                else:
                    edit = archive_edits.get((i, col))
                    signature.append("normalized:" + str(edit.get("normalized"))
                                     if edit else str(rows[i].get(col, "")).strip())
            subgroups.setdefault(tuple(signature), []).append(i)
        for sig, group in subgroups.items():
            if len(group) > 1:
                exact.append({"key": key, "rows": group, "value_set": list(sig),
                              "basis": "normalized declared value columns"})
        if len(subgroups) > 1:
            distinct.append({"key": key, "rows": idxs,
                             "distinct_value_sets": len(subgroups),
                             "groups": [subgroups[k] for k in subgroups]})

    return {
        "rule_duplicate_records": exact,
        "rule_duplicate_experiments": distinct,
        "duplicate_records": len(exact),
        "duplicate_experiments": len(distinct),
        "incomplete_key_groups": incomplete,
        "note": ("duplicate records are safe to drop after review; duplicate experiments are "
                 "separate measurements of the same entity and must not be merged without a "
                 "stated rule; rows with missing keys are excluded"),
    }


def anomaly_report(rows: list[dict], spec: dict) -> dict:
    """Missing, unparsed, refused and out-of-range counts per column."""
    columns = spec.get("columns") or []
    report = {"per_column": {}, "total_rows": len(rows), "issues": []}
    for col in columns:
        if not isinstance(col, dict):
            continue
        name = col["name"]
        target = col.get("target_unit")
        std = standardise_column(rows, name, target, col.get("plausible"),
                                 col.get("semantic"), spec)
        kinds: dict[str, int] = {}
        for v in std["values"]:
            kinds[v["kind"]] = kinds.get(v["kind"], 0) + 1
            if v.get("out_of_range") and not any(a.get("row") == v["row"]
                                                 for a in std["anomaly_archive"]):
                report["issues"].append({"row": v["row"], "column": name,
                                         "kind": "out_of_range", "value": v["value"],
                                         "plausible": list(valid_plausible(col.get("plausible")))})
        report["issues"].extend({**issue, "column": name}
                                for issue in std["anomaly_archive"])
        report["per_column"][name] = {
            "target_unit": target,
            "kinds": kinds,
            "missing": kinds.get("missing", 0),
            "unparsed": kinds.get("unparsed", 0),
            "unit_refused": kinds.get("unit_refused", 0),
            "censored": kinds.get("censored", 0),
            "out_of_range": sum(1 for issue in report["issues"]
                                if issue["column"] == name and issue["kind"] == "out_of_range"),
            "changes": len(std["changes"]),
        }
    report["columns_with_missing"] = [c for c, v in report["per_column"].items() if v["missing"]]
    report["columns_with_unparsed"] = [c for c, v in report["per_column"].items() if v["unparsed"]]
    report["columns_with_censored"] = [c for c, v in report["per_column"].items() if v["censored"]]
    report["columns_with_out_of_range"] = [c for c, v in report["per_column"].items() if v["out_of_range"]]
    report["issue_count"] = len(report["issues"])
    return report


def unreported_fields(spec: dict) -> list[str]:
    """Fields the schema declares that no row actually carries."""
    declared = [c["name"] for c in (spec.get("columns") or [])]
    rows = spec.get("rows") or []
    present = {k for row in rows for k, v in row.items() if str(v).strip()}
    return [c for c in declared if c not in present]


def quality_report(rows: list[dict], spec: dict, column_runs: list[dict],
                   dupes: dict) -> dict:
    """A structured quality report computed from the table itself.

    Every number is derived from the data, so a hand-written report that disagrees
    with the table is detectable (R09) — the report becomes machine-checkable
    instead of prose.
    """
    per_column = []
    for run in column_runs:
        vals = run["values"]
        n = len(vals)
        missing = sum(1 for v in vals if v["kind"] == "missing")
        unparsed = sum(1 for v in vals if v["kind"] == "unparsed")
        unit_refused = sum(1 for v in vals if v["kind"] == "unit_refused")
        censored = sum(1 for v in vals if v["kind"] == "censored")
        out_of_range = sum(1 for v in vals if v.get("out_of_range"))
        valid = sum(1 for v in vals if v["kind"] in ("single", "range", "plus_minus", "date", "category", "text"))
        rewritten = len({c["row"] for c in run["changes"]
                         if c["rule"] in VALUE_RULES and c.get("new") is not None})
        per_column.append({
            "column": run["column"],
            "semantic": run.get("semantic"),
            "target_unit": run.get("target_unit"),
            "cells": n,
            "missing": missing,
            "unparsed": unparsed,
            "unit_refused": unit_refused,
            "censored": censored,
            "out_of_range": out_of_range,
            "rewritten": rewritten,
            "parse_rate": round(valid / n, 4) if n else None,
            "completeness": round((n - missing) / n, 4) if n else None,
        })
    return {
        "rows": len([r for r in rows if isinstance(r, dict)]),
        "columns": len(per_column),
        "cells": sum(c["cells"] for c in per_column),
        "missing_cells": sum(c["missing"] for c in per_column),
        "unparsed_cells": sum(c["unparsed"] for c in per_column),
        "unit_refused_cells": sum(c["unit_refused"] for c in per_column),
        "censored_cells": sum(c["censored"] for c in per_column),
        "out_of_range_cells": sum(c["out_of_range"] for c in per_column),
        "rewritten_cells": sum(c["rewritten"] for c in per_column),
        "duplicate_records": dupes.get("duplicate_records", 0),
        "duplicate_experiments": dupes.get("duplicate_experiments", 0),
        "per_column": per_column,
    }


def check_report_consistency(report: dict, supplied: dict) -> list[dict]:
    """R09: a hand-supplied quality report must agree with the computed one.

    Only whole finite non-negative integers are accepted. A claim like "12 rows"
    is not a comparable count and is reported, never partially parsed as 12.
    Nested per-column claims are checked by column name when they are objects.
    """
    problems: list[dict] = []

    def compare(field, claimed, computed):
        if isinstance(claimed, bool) or not isinstance(claimed, int) or claimed < 0:
            problems.append({"rule": "clean.report_inconsistent", "severity": "medium",
                             "field": field, "claimed": claimed, "computed": computed,
                             "why": "the supplied count is not a non-negative integer"})
        elif claimed != computed:
            problems.append({"rule": "clean.report_inconsistent", "severity": "medium",
                             "field": field, "claimed": claimed, "computed": computed,
                             "why": "the supplied quality report disagrees with the table"})

    for key in ("rows", "columns", "cells", "missing_cells", "unparsed_cells",
                "unit_refused_cells", "censored_cells", "out_of_range_cells",
                "duplicate_records", "duplicate_experiments"):
        if key in supplied:
            compare(key, supplied[key], report.get(key))
    per_column = supplied.get("per_column")
    if per_column is not None:
        actual = {rec["column"]: rec for rec in report["per_column"]}
        if isinstance(per_column, dict):
            per_column = [{"column": key, **value} if isinstance(value, dict)
                          else {"column": key, "invalid": value} for key, value in per_column.items()]
        if not isinstance(per_column, list):
            problems.append({"rule": "clean.report_inconsistent", "severity": "medium",
                             "field": "per_column", "claimed": per_column,
                             "computed": list(actual), "why": "per_column must be a list or object"})
        else:
            seen = set()
            for rec in per_column:
                if not isinstance(rec, dict) or rec.get("column") not in actual:
                    problems.append({"rule": "clean.report_inconsistent", "severity": "medium",
                                     "field": "per_column", "claimed": rec,
                                     "computed": None, "why": "unknown or malformed per-column claim"})
                    continue
                name = rec["column"]
                seen.add(name)
                for key in ("cells", "missing", "unparsed", "unit_refused", "censored",
                            "out_of_range", "rewritten"):
                    if key in rec:
                        compare(f"per_column.{name}.{key}", rec[key], actual[name].get(key))
            for name in sorted(set(actual) - seen):
                compare(f"per_column.{name}", None, actual[name])
    return problems


def _norm_unit(text: str) -> str:
    """Fold case and the three micro signs, so mg/l and mg/L are one written unit."""
    t = str(text or "").strip().lower()
    return t.replace("\u00b5", "u").replace("\u03bc", "u")


def structure_findings(rows: list[dict], spec: dict) -> list[dict]:
    """Dictionary-to-table alignment, checked before any value rule runs.

    The first act of a cleaning pass is reading the data dictionary; these rules
    make the alignment between that dictionary and the actual table checkable:

      clean.key_column_missing    a declared key column exists in no row, so the
                                  duplicate census cannot identify entities (high)
      clean.column_missing        a dictionary column exists in no row — the work
                                  order names a field the table does not carry (medium)
      clean.ragged_rows           a dictionary column exists in some rows only —
                                  column drift inside the table (medium)
      clean.column_undeclared     a column the table carries that the dictionary
                                  does not declare — outside the agreed schema (low)
      clean.empty_rows            every cell of every row is blank — nothing to clean (medium)
    """
    findings: list[dict] = []
    dicts = spec.get("columns") if isinstance(spec.get("columns"), list) else []
    declared = []
    for col in dicts:
        if isinstance(col, dict) and str(col.get("name") or "").strip():
            declared.append(str(col["name"]).strip())
    present: dict[str, int] = {}
    row_key_sets: list[set] = []
    for r in rows:
        keys = set(r.keys()) if isinstance(r, dict) else set()
        row_key_sets.append(keys)
        for k in keys:
            present[k] = present.get(k, 0) + 1
    all_keys = set(present)

    missing_cols = [c for c in declared if c not in all_keys]
    if missing_cols:
        findings.append({"rule": "clean.column_missing", "severity": "medium",
                         "message": "the data dictionary declares columns the table does not "
                                    "carry, so the work order and the table disagree",
                         "columns": missing_cols})
    keys_declared = [str(k).strip() for k in (spec.get("key_columns") or [])
                     if str(k).strip()]
    missing_keys = [k for k in keys_declared if k not in all_keys]
    if missing_keys:
        findings.append({"rule": "clean.key_column_missing", "severity": "high",
                         "message": "a declared key column exists in no row, so the duplicate "
                                    "census cannot identify entities at all",
                         "columns": missing_keys})
    ragged = []
    for c in declared:
        if c in all_keys and present[c] < len(row_key_sets):
            ragged.append({"column": c, "rows_with_it": present[c], "rows_total": len(row_key_sets)})
    if ragged:
        findings.append({"rule": "clean.ragged_rows", "severity": "medium",
                         "message": "some rows are missing columns other rows carry, so the "
                                    "table's shape drifts from row to row",
                         "detail": ragged[:20]})
    undeclared = sorted(all_keys - set(declared))
    if declared and undeclared:
        findings.append({"rule": "clean.column_undeclared", "severity": "low",
                         "message": "the table carries columns the data dictionary does not "
                                    "declare; they are passed through untouched",
                         "columns": undeclared[:20]})
    if rows and all(not str(v or "").strip()
                    for r in rows if isinstance(r, dict)
                    for v in (r.values() if isinstance(r, dict) else [])):
        findings.append({"rule": "clean.empty_rows", "severity": "medium",
                         "message": "every cell of every row is blank, so there is no data "
                                    "to clean despite a well-formed table"})
    return findings


def mixed_unit_findings(column_runs: list[dict]) -> list[dict]:
    """One column, several written units, no target declared — an averaging hazard.

    When the dictionary declares a target unit, R04 converts every value and the
    mix is the declared plan. When it does not, distinct written units in one
    column mean a downstream average would add millivolts to volts, so the mix is
    named before it can be averaged.
    """
    findings: list[dict] = []
    for run in column_runs:
        if run.get("target_unit"):
            continue
        if (run.get("semantic") or "").strip().lower() in ("date", "text", "id",
                                                           "categorical"):
            continue
        units = sorted({_norm_unit(v.get("src_unit") or "")
                        for v in run["values"]
                        if v.get("kind") in ("single", "range", "plus_minus")
                        and str(v.get("src_unit") or "").strip()})
        if len(units) > 1:
            findings.append({"rule": "clean.mixed_units", "severity": "medium",
                             "message": "one column carries more than one written unit and the "
                                        "dictionary declares no target unit, so a downstream "
                                        "average would add incompatible quantities",
                             "column": run["column"], "units": units})
    return findings


def clean(rows: list[dict], spec: dict) -> dict:
    """Full pass: standardise every column, find duplicates, report anomalies."""
    column_runs = []
    for col in spec.get("columns") or []:
        if not isinstance(col, dict) or not str(col.get("name") or "").strip():
            continue  # a column entry that is not an object cannot name a column
        plausible = valid_plausible(col.get("plausible"))
        run = standardise_column(rows, col["name"], col.get("target_unit"),
                                 plausible, col.get("semantic"), spec)
        run["semantic"] = col.get("semantic")
        column_runs.append(run)

    # Duplicate equality is evaluated after unit/date normalization, not on raw
    # spellings, so 3.20 eV and 3200 meV are the same measurement.
    dupes = find_duplicates(rows, spec.get("key_columns") or [],
                            spec.get("value_columns") or [], column_runs)
    anomalies = anomaly_report(rows, spec)
    report = quality_report(rows, spec, column_runs, dupes)

    changes = [c for run in column_runs for c in run["changes"]]
    by_rule: dict[str, int] = {}
    for c in changes:
        by_rule[c["rule"]] = by_rule.get(c["rule"], 0) + 1

    # Idempotence check: the rules must not keep finding work after one pass.
    cleaned_rows = [dict(r) for r in rows if isinstance(r, dict)]
    for run in column_runs:
        # Apply the last actual edit per coordinate; R01 whitespace followed by
        # R04/R08 conversion is one net edit, not two competing final values.
        final_edits = {}
        for change in run["changes"]:
            if change["rule"] in VALUE_RULES and change.get("new") is not None:
                final_edits[change["row"]] = change
        for row_index, change in final_edits.items():
            cleaned_rows[row_index][run["column"]] = change["new"]
        # R04 rewrites a numeric even when only the unit spelling changes. No
        # other rewrite is inferred from diagnostics or from value parsing.
        rewritten_rows = set(final_edits)
        archive_by_row = {a["row"]: a for a in run["anomaly_archive"]}
        for v in run["values"]:
            if v["row"] not in rewritten_rows and v["row"] in archive_by_row:
                archive = archive_by_row[v["row"]]
                if archive["kind"] == "unit_conversion":
                    cleaned_rows[v["row"]][run["column"]] = archive["normalized"]
    second = clean_count(cleaned_rows, spec)

    findings = []
    # Dictionary-to-table alignment comes first: a work order naming columns the
    # table does not carry changes what every later number means.
    findings.extend(structure_findings(rows, spec))
    if anomalies["columns_with_missing"]:
        findings.append({"rule": "clean.missing_values", "severity": "medium",
                         "message": "some values are not reported; they are missing, not zero",
                         "columns": anomalies["columns_with_missing"]})
    if anomalies["columns_with_unparsed"]:
        findings.append({"rule": "clean.unparsed_values", "severity": "medium",
                         "message": "some cells could not be parsed and are kept as named gaps",
                         "columns": anomalies["columns_with_unparsed"]})
    if anomalies["columns_with_out_of_range"]:
        findings.append({"rule": "clean.out_of_range", "severity": "medium",
                         "message": "values outside dictionary ranges were retained for review",
                         "columns": anomalies["columns_with_out_of_range"],
                         "count": sum(c["out_of_range"] for c in report["per_column"]),
                         "action": "flagged_and_retained"})
    if anomalies["columns_with_censored"]:
        findings.append({"rule": "clean.censored_values", "severity": "medium",
                         "message": "censored observations were retained; they are not exact numbers",
                         "columns": anomalies["columns_with_censored"]})
    if dupes["incomplete_key_groups"]:
        findings.append({"rule": "clean.missing_keys", "severity": "medium",
                         "message": "rows with missing declared keys were excluded from duplicate grouping",
                         "count": dupes["incomplete_key_groups"]})
    if dupes["duplicate_records"]:
        findings.append({"rule": "clean.duplicate_records", "severity": "low",
                         "message": "identical normalized records found; safe to drop after review",
                         "count": dupes["duplicate_records"]})
    if dupes["duplicate_experiments"]:
        findings.append({"rule": "clean.duplicate_experiments", "severity": "medium",
                         "message": "the same entity appears with different values; these are "
                                    "separate measurements and must not be averaged silently",
                         "count": dupes["duplicate_experiments"]})
    if second > 0:
        findings.append({"rule": "clean.not_idempotent", "severity": "high",
                         "message": "a second pass still changes cells, so the rule priorities "
                                    "disagree with each other", "second_pass_changes": second})
    findings.extend(mixed_unit_findings(column_runs))
    supplied_report = spec.get("quality_report")
    if isinstance(supplied_report, dict):
        findings.extend(check_report_consistency(report, supplied_report))
    elif supplied_report not in (None, []):
        findings.append({"rule": "clean.report_inconsistent", "severity": "medium",
                         "why": "the supplied quality_report is not an object, so it cannot be "
                                "checked against the table"})

    counts: dict[str, int] = {}
    for f in findings:
        counts[f["severity"]] = counts.get(f["severity"], 0) + 1

    return {
        "schema_version": "clean/v2",
        "status": ("clean" if not findings else "blocked" if counts.get("high") else "review"),
        "findings": findings,
        "severity_counts": counts,
        "rows": len(rows),
        "rules_applied": [{"id": r.id, "priority": r.priority, "description": r.description}
                          for r in RULES],
        "changes_by_rule": by_rule,
        "changes_truncated": len(changes) > 2000,
        "changes_total": len(changes),
        "changes": changes[:2000],
        "duplicates": dupes,
        "anomalies": anomalies,
        "anomaly_archive": anomalies["issues"],
        "anomaly_archive_complete": len(anomalies["issues"]) == len(rows) * len(column_runs),
        "anomaly_archive_scope": "all declared cells, independent of the 2000-entry diagnostic cap",
        "cleaned_table": cleaned_rows,
        "idempotent": second == 0,
        "quality_report": report,
        "original_sha256": hashlib.sha256(
            json.dumps(rows, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:16],
    }


# Rules that rewrite a cell. R02/R03/R05 are diagnostics about the data and
# legitimately recur on every pass, so counting them would report a rule conflict
# where there is only an unfixed gap. R08 is a genuine rewrite and idempotent:
# once a date is ISO 8601, the second pass finds nothing to change.
VALUE_RULES = {"R01", "R04", "R08"}


def clean_count(rows: list[dict], spec: dict) -> int:
    """How many cells a further pass would still *rewrite*.

    Idempotence is about value changes, not about diagnostics: a column with three
    unreported values will report them again on every run, and that is correct.
    """
    total = 0
    for col in spec.get("columns") or []:
        if not isinstance(col, dict) or not str(col.get("name") or "").strip():
            continue
        plausible = valid_plausible(col.get("plausible"))
        run = standardise_column(rows, col["name"], col.get("target_unit"), plausible,
                                 col.get("semantic"), spec)
        total += sum(1 for c in run["changes"]
                     if c["rule"] in VALUE_RULES and c.get("new") is not None)
    return total
