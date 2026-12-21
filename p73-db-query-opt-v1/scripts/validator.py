"""Independent post-execution checks for generated scientific analyses."""
from __future__ import annotations

import csv
import hashlib
import json
import math
import statistics
from pathlib import Path


def file_sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        while True:
            block = handle.read(1024 * 1024)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()


def _get_path(data, path):
    current = data
    for part in path.split("."):
        if isinstance(current, dict) and part in current:
            current = current[part]
        elif isinstance(current, list):
            try:
                current = current[int(part)]
            except (ValueError, IndexError):
                return None
        else:
            return None
    return current


def _finite(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _numeric_values(rows, column):
    """Return valid CSV numeric cells and count malformed/non-finite cells."""
    values, invalid = [], 0
    for row in rows:
        raw = row.get(column, "")
        if raw == "":
            continue
        try:
            value = float(raw)
        except (TypeError, ValueError, OverflowError):
            invalid += 1
            continue
        if math.isfinite(value):
            values.append(value)
        else:
            invalid += 1
    return values, invalid


def _summary(values):
    """Independent reference for the generator's inclusive descriptive summary."""
    if not values:
        return {"n": 0, "mean": None, "sample_sd": None, "min": None,
                "median": None, "max": None, "q1": None, "q3": None}
    quantiles = statistics.quantiles(values, n=4, method="inclusive") if len(values) > 1 else [None] * 3
    return {"n": len(values), "mean": statistics.fmean(values),
            "sample_sd": statistics.stdev(values) if len(values) > 1 else None,
            "min": min(values), "median": statistics.median(values), "max": max(values),
            "q1": quantiles[0], "q3": quantiles[2]}


def _same(actual, expected, *, abs_tol=1e-8, rel_tol=1e-8):
    if expected is None:
        return actual is None
    if not _finite(actual) or not _finite(expected):
        return False
    return math.isclose(actual, expected, rel_tol=rel_tol, abs_tol=abs_tol)


def validate_result(analysis, spec, out_dir, code_sha256, input_sha256):
    """Recompute summaries from cleaned.csv and verify hashes, structure and goldens."""
    out_dir = Path(out_dir)
    checks, findings = [], []

    def check(name, passed, details=None, severity="high"):
        item = {"check": name, "passed": bool(passed)}
        if details is not None:
            item["details"] = details
        checks.append(item)
        if not passed:
            findings.append({"rule": f"validation.{name}", "severity": severity,
                             "message": f"post-execution check failed: {name}",
                             "details": details})

    check("analysis_object", isinstance(analysis, dict))
    if not isinstance(analysis, dict):
        return {"status": "failed", "checks": checks,
                "summary": {"passed": 0, "failed": 1}}, findings
    code_path = out_dir / "analysis.py"
    actual_code_sha = file_sha256(code_path) if code_path.is_file() else None
    check("code_sha256", actual_code_sha == code_sha256,
          {"expected": code_sha256, "actual": actual_code_sha})
    check("input_sha256", (analysis.get("input") or {}).get("sha256") == input_sha256,
          {"expected": input_sha256, "actual": (analysis.get("input") or {}).get("sha256")})

    cleaned_path = out_dir / "cleaned.csv"
    # A successful/blocked analysis must supply its cleaned table.  Missing or
    # malformed evidence is a failed check, never a silently skipped validation.
    if analysis.get("status") != "undetermined":
        if not cleaned_path.is_file():
            check("cleaned_artifact", False, "cleaned.csv is missing")
        else:
            try:
                with cleaned_path.open("r", encoding="utf-8", newline="") as handle:
                    reader = csv.DictReader(handle)
                    cleaned_columns = reader.fieldnames or []
                    cleaned = list(reader)
                check("cleaned_artifact", True)
                check("cleaned_row_count", len(cleaned) == (analysis.get("input") or {}).get("rows_analysed"),
                      {"csv": len(cleaned), "analysis": (analysis.get("input") or {}).get("rows_analysed")})
                cleaned_metrics = set()
                for name, reported in (analysis.get("statistics") or {}).items():
                    if name not in cleaned_columns:
                        check(f"cleaned_column.{name}", False, f"metric {name!r} is absent from cleaned.csv")
                        continue
                    values, invalid = _numeric_values(cleaned, name)
                    cleaned_metrics.add(name)
                    reference = _summary(values)
                    check(f"mean_recomputed.{name}", _same(reported.get("mean"), reference["mean"]),
                          {"csv_n": len(values), "csv_invalid": invalid,
                           "csv_mean": reference["mean"], "reported": reported.get("mean")})
                    check(f"count_accounting.{name}",
                          int(reported.get("rows", -1)) == int(reported.get("n", -2)) +
                          int(reported.get("missing", -3)) + int(reported.get("unparsed", -4)),
                          reported)
                    check(f"cleaned_numeric.{name}", invalid == 0 and len(values) == reported.get("n"),
                          {"invalid_numeric_cells": invalid, "reported_n": reported.get("n")})
                    for field in ("sample_sd", "min", "median", "max", "q1", "q3"):
                        check(f"summary_recomputed.{name}.{field}",
                              _same(reported.get(field), reference[field]),
                              {"csv": reference[field], "reported": reported.get(field)})

                groups = analysis.get("groups") or {}
                group_by = groups.get("group_by")
                grouped = groups.get("metrics") or {}
                for name, group_rows in grouped.items():
                    if name not in cleaned_metrics:
                        check(f"grouped_metric.{name}", False, "grouped metric has no independently checked overall summary")
                        continue
                    if not isinstance(group_rows, list):
                        check(f"grouped_records.{name}", False, "group summaries must be a list")
                        continue
                    actual_groups = sorted({row.get(group_by, "<missing>") or "<missing>" for row in cleaned})
                    reported_groups = sorted({str(row.get("group")) for row in group_rows if isinstance(row, dict)})
                    check(f"grouped_names.{name}", reported_groups == actual_groups,
                          {"csv": actual_groups, "reported": reported_groups})
                    for item in group_rows:
                        if not isinstance(item, dict):
                            check(f"grouped_record.{name}", False, "group summary must be an object")
                            continue
                        group = str(item.get("group"))
                        subset = [row for row in cleaned if (row.get(group_by, "<missing>") or "<missing>") == group]
                        values, invalid = _numeric_values(subset, name)
                        reference_group = _summary(values)
                        check(f"grouped_summary.{name}.{group}",
                              invalid == 0 and item.get("rows") == len(subset) and item.get("n") == len(values) and
                              all(_same(item.get(field), reference_group[field])
                                  for field in ("mean", "sample_sd", "min", "median", "max", "q1", "q3")),
                              {"csv": reference_group, "reported": item})

                for index, item in enumerate(analysis.get("correlations") or []):
                    xcol, ycol = item.get("x"), item.get("y")
                    if xcol not in cleaned_metrics or ycol not in cleaned_metrics:
                        check(f"correlation_inputs.{index}", False, "correlation metrics are absent from cleaned summaries")
                        continue
                    pairs = [(float(row[xcol]), float(row[ycol])) for row in cleaned
                             if row.get(xcol, "") != "" and row.get(ycol, "") != ""]
                    reference_r, valid = None, len(pairs) >= 2
                    if valid:
                        xs, ys = [pair[0] for pair in pairs], [pair[1] for pair in pairs]
                        mx, my = statistics.fmean(xs), statistics.fmean(ys)
                        denominator = math.sqrt(sum((x - mx) ** 2 for x in xs) * sum((y - my) ** 2 for y in ys))
                        valid = denominator > 0
                        if valid:
                            reference_r = sum((x - mx) * (y - my) for x, y in pairs) / denominator
                    check(f"correlation_recomputed.{index}",
                          item.get("n") == len(pairs) and _same(item.get("pearson_r"), reference_r),
                          {"csv_n": len(pairs), "csv_r": reference_r,
                           "reported_n": item.get("n"), "reported_r": item.get("pearson_r")})
            except (OSError, csv.Error, UnicodeError, TypeError, ValueError) as exc:
                check("cleaned_recomputation", False, f"{type(exc).__name__}: {str(exc)[:300]}")

    declared = (spec.get("validation") or {})
    if "expected_rows" in declared:
        actual = (analysis.get("input") or {}).get("rows_read")
        check("expected_rows", actual == declared["expected_rows"],
              {"expected": declared["expected_rows"], "actual": actual})
    if "expected_columns" in declared:
        actual = (analysis.get("input") or {}).get("source_columns") or []
        missing = [name for name in declared["expected_columns"] if name not in actual]
        check("expected_columns", not missing, {"missing": missing, "actual": actual})
    if declared.get("expected_input_sha256"):
        check("expected_input_sha256", input_sha256 == declared["expected_input_sha256"],
              {"expected": declared["expected_input_sha256"], "actual": input_sha256})

    for index, golden in enumerate(declared.get("golden") or []):
        actual = _get_path(analysis, golden["path"])
        expected = golden["value"]
        passed = False
        if isinstance(expected, (int, float)) and not isinstance(expected, bool):
            try:
                passed = math.isclose(float(actual), float(expected),
                                      rel_tol=golden["rtol"], abs_tol=golden["atol"])
            except (TypeError, ValueError, OverflowError):
                passed = False
        else:
            passed = actual == expected
        check(f"golden.{index}", passed, {"path": golden["path"], "expected": expected, "actual": actual})

    if analysis.get("chart"):
        figure = out_dir / "figure.svg"
        valid = False
        if figure.is_file():
            try:
                text = figure.read_text(encoding="utf-8")
                valid = "<svg" in text and "</svg>" in text and input_sha256 in text
            except (OSError, UnicodeError):
                valid = False
        check("figure_svg", valid)
    passed = sum(1 for item in checks if item["passed"])
    failed = len(checks) - passed
    return {"status": "passed" if failed == 0 else "failed",
            "summary": {"passed": passed, "failed": failed}, "checks": checks}, findings
