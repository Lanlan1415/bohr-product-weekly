"""Deterministic orchestration for staged, read-only scientific data analysis.

The agent owns scientific semantics and supplies a frozen plan.  This module owns
input discovery, dependency scheduling, guarded SQLite execution, per-step evidence,
independent Python recomputation from retained raw rows, and an auditable deliverable.
It never evaluates agent-supplied Python and never opens a network connection.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import re
import shutil
import sqlite3
import statistics
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any

ENGINE = "multistep-data-analysis/v2"
SCHEMA_VERSION = "multistep-data-analysis-result/v2"
EXIT_CODES = {"clean": 0, "review": 3, "blocked": 4, "refused": 5, "undetermined": 5}
READ_ONLY_ACTIONS = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION, sqlite3.SQLITE_RECURSIVE}
DENIED_FUNCTIONS = {"load_extension", "readfile", "writefile", "fts3_tokenizer", "zipfile", "edit"}
ALLOWED_KINDS = {"profile", "quality", "descriptive", "group_summary", "trend", "relationship", "compare", "custom"}
SUPPORTED_CHECKS = {"row_count", "column_names", "not_null", "unique_grain", "numeric_ranges", "value_counts"}
MAX_SQL_CHARS = 200_000
MAX_ROWS_CAP = 100_000
MAX_INPUT_BYTES = 100_000_000
MAX_JSON_BYTES = 2_000_000
MAX_TASK_CHARS = 100_000
MAX_SOURCE_ROWS = 5_000
MAX_PLAN_STEPS = 30


class AnalysisFailure(Exception):
    def __init__(self, status: str, rule: str, message: str, **details: Any):
        super().__init__(message)
        self.status, self.rule, self.message, self.details = status, rule, message, details


def json_value(value: Any) -> Any:
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        if math.isnan(value):
            return {"type": "nonfinite", "value": "NaN"}
        if math.isinf(value):
            return {"type": "nonfinite", "value": "Infinity" if value > 0 else "-Infinity"}
        return value
    if isinstance(value, (bytes, bytearray, memoryview)):
        raw = bytes(value)
        return {"type": "blob", "length": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
    if isinstance(value, dict):
        return {str(k): json_value(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_value(v) for v in value]
    return {"type": type(value).__name__, "repr": repr(value)}


def canonical(value: Any) -> str:
    return json.dumps(json_value(value), ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(json_value(value), ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def hash_value(value: Any) -> str:
    return hashlib.sha256(canonical(value).encode("utf-8")).hexdigest()


def hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def bounded_int(value: Any, default: int, low: int, high: int, name: str) -> int:
    try:
        if isinstance(value, bool):
            raise ValueError
        result = int(value)
    except (TypeError, ValueError):
        raise AnalysisFailure("blocked", "plan.setting_invalid", f"{name} must be an integer", setting=name)
    if not low <= result <= high:
        raise AnalysisFailure("blocked", "plan.setting_invalid", f"{name} must be between {low} and {high}", setting=name, value=result)
    return result


def mask_sql(sql: str) -> str:
    """Mask strings/comments for statement checks; SQLite authorizer is the real boundary."""
    output = list(sql)
    state, index = "normal", 0
    while index < len(sql):
        char = sql[index]
        nxt = sql[index + 1] if index + 1 < len(sql) else ""
        if state == "normal":
            if char == "-" and nxt == "-":
                output[index] = output[index + 1] = " "
                state, index = "line_comment", index + 2
                continue
            if char == "/" and nxt == "*":
                output[index] = output[index + 1] = " "
                state, index = "block_comment", index + 2
                continue
            if char in ("'", '"', "`"):
                state = {"'": "single", '"': "double", "`": "backtick"}[char]
                output[index] = " "
            elif char == "[":
                state, output[index] = "bracket", " "
        elif state == "line_comment":
            if char == "\n":
                state = "normal"
            else:
                output[index] = " "
        elif state == "block_comment":
            if char == "*" and nxt == "/":
                output[index] = output[index + 1] = " "
                state, index = "normal", index + 2
                continue
            if char != "\n":
                output[index] = " "
        else:
            quote = {"single": "'", "double": '"', "backtick": "`", "bracket": "]"}[state]
            if char != "\n":
                output[index] = " "
            if char == quote:
                if nxt == quote and state != "bracket":
                    output[index + 1] = " "
                    index += 2
                    continue
                state = "normal"
        index += 1
    if state not in ("normal", "line_comment"):
        raise AnalysisFailure("refused", "query.unterminated_quote", "SQL has an unterminated quote or comment")
    return "".join(output)


def validate_sql(sql: Any) -> tuple[str, str]:
    if not isinstance(sql, str) or not sql.strip():
        raise AnalysisFailure("refused", "query.sql_missing", "Each analysis step needs one SELECT or WITH...SELECT query")
    if len(sql) > MAX_SQL_CHARS:
        raise AnalysisFailure("refused", "query.too_large", "SQL exceeds the input safety limit")
    masked = mask_sql(sql)
    statements = [part for part in masked.split(";") if part.strip()]
    if len(statements) != 1:
        raise AnalysisFailure("refused", "query.multiple_statements", "Exactly one read-only statement is allowed per step")
    first = re.match(r"\s*([A-Za-z]+)", statements[0])
    keyword = first.group(1).upper() if first else ""
    if keyword not in ("SELECT", "WITH"):
        raise AnalysisFailure("refused", "query.not_read_only", "Only SELECT or WITH ... SELECT is accepted", first_keyword=keyword or None)
    dangerous = re.search(r"\b(load_extension|readfile|writefile|fts3_tokenizer|zipfile)\s*\(", masked, re.I)
    if dangerous:
        raise AnalysisFailure("refused", "security.read_only_violation", "File/extension functions are not authorised", function=dangerous.group(1))
    return sql, masked


def contract_keys(contract: Any) -> tuple[list[str], list[str]]:
    notes: list[str] = []
    if contract is None:
        return [], notes
    if isinstance(contract, str):
        return [contract], notes
    if isinstance(contract, dict):
        fields = contract.get("fields", contract)
        if isinstance(fields, dict):
            return list(fields), notes
        contract = fields
    if not isinstance(contract, list):
        return [], ["output_contract is not a field list or object"]
    keys = []
    for item in contract:
        if isinstance(item, str) and item.strip():
            keys.append(item.strip())
        elif isinstance(item, dict) and isinstance(item.get("name") or item.get("field") or item.get("key"), str):
            keys.append(item.get("name") or item.get("field") or item.get("key"))
        else:
            notes.append(f"Unusable output_contract entry: {item!r}")
    return keys, notes


def load_object(path_value: Any, label: str) -> dict:
    if not path_value:
        return {}
    path = Path(str(path_value)).expanduser()
    try:
        if not path.is_file():
            raise AnalysisFailure("undetermined", f"input.{label}_unreadable", f"{label} file does not exist", path=str(path))
        if path.stat().st_size > MAX_JSON_BYTES:
            raise AnalysisFailure("blocked", f"input.{label}_too_large", f"{label} exceeds the JSON safety limit")
        value = json.loads(path.read_text(encoding="utf-8-sig"))
    except AnalysisFailure:
        raise
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise AnalysisFailure("undetermined", f"input.{label}_unreadable", f"Could not read {label}: {exc}", path=str(path))
    if not isinstance(value, dict):
        raise AnalysisFailure("blocked", f"input.{label}_not_object", f"{label} must be a JSON object")
    return value


def is_within(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except (ValueError, OSError):
        return False


def ensure_readable_input(path_value: Any, roots: list[Path], required: bool = True) -> Path | None:
    if path_value is None:
        if required:
            raise AnalysisFailure("blocked", "input.source_missing", "A data source path is required")
        return None
    text = str(path_value)
    if "://" in text or text.startswith(("postgres:", "mysql:", "mongodb:")):
        raise AnalysisFailure("undetermined", "connection.unsupported_source", "Only local CSV/TSV/JSON/JSONL/SQLite files are executable", source=text)
    path = Path(text).expanduser()
    candidates = [path] if path.is_absolute() else [base / path for base in roots]
    existing = next((candidate for candidate in candidates if candidate.is_file()), None)
    if existing is None:
        raise AnalysisFailure("undetermined", "input.source_missing", "The declared local data source does not exist", source=text)
    if not any(is_within(existing, root) for root in roots):
        raise AnalysisFailure("refused", "security.input_outside_roots", "The source is outside authorised input/work roots", source=str(existing))
    if existing.stat().st_size > MAX_INPUT_BYTES:
        raise AnalysisFailure("blocked", "input.source_too_large", "The source exceeds the 100 MB input safety limit", source=str(existing))
    return existing.resolve()


def open_database(path: Path) -> sqlite3.Connection:
    try:
        connection = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, isolation_level=None, timeout=0.2)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA query_only = ON")
        try:
            connection.execute("PRAGMA trusted_schema = OFF")
        except sqlite3.Error:
            pass
        try:
            connection.enable_load_extension(False)
        except (AttributeError, sqlite3.Error):
            pass
        if hasattr(connection, "setlimit"):
            connection.setlimit(sqlite3.SQLITE_LIMIT_ATTACHED, 0)
        return connection
    except sqlite3.Error as exc:
        raise AnalysisFailure("undetermined", "connection.failed", "Could not open the SQLite snapshot read-only", error=str(exc))


def quote_identifier(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def discover_sqlite(connection: sqlite3.Connection, source: Path) -> dict:
    try:
        objects = {}
        records = connection.execute(
            "SELECT name, type, sql FROM sqlite_master WHERE type IN ('table','view') "
            "AND name NOT LIKE 'sqlite_%' ORDER BY name"
        ).fetchall()
        for record in records:
            name = record["name"]
            columns = [dict(row) for row in connection.execute(f"PRAGMA table_info({quote_identifier(name)})")]
            fks = [{"from": row["from"], "table": row["table"], "to": row["to"]}
                   for row in connection.execute(f"PRAGMA foreign_key_list({quote_identifier(name)})")]
            row_count = connection.execute(f"SELECT COUNT(*) FROM {quote_identifier(name)}").fetchone()[0] if record["type"] == "table" else None
            objects[name] = {"type": record["type"], "sql": record["sql"], "columns": columns,
                             "foreign_keys": fks, "row_count": row_count}
        return {"path": str(source), "sha256": hash_file(source), "objects": objects}
    except sqlite3.Error as exc:
        raise AnalysisFailure("undetermined", "connection.invalid_database", "The source is not a readable SQLite database", error=str(exc))


def discover_tabular(source: Path) -> dict:
    """Discover structure from actual bytes, not from a filename label."""
    suffix = source.suffix.casefold()
    try:
        if suffix in (".csv", ".tsv"):
            delimiter = "\t" if suffix == ".tsv" else ","
            with source.open("r", encoding="utf-8-sig", newline="") as handle:
                reader = csv.reader(handle, delimiter=delimiter)
                header = next(reader)
                if not header or len(set(header)) != len(header) or any(not name for name in header):
                    raise AnalysisFailure("blocked", "input.header_invalid", "Tabular header must contain unique non-empty column names")
                rows = []
                for index, row in enumerate(reader):
                    if len(row) != len(header):
                        raise AnalysisFailure("blocked", "input.column_count_mismatch", "A data row has a different width from the header", line=index + 2)
                    rows.append(dict(zip(header, row)))
                    if len(rows) > MAX_SOURCE_ROWS:
                        raise AnalysisFailure("blocked", "input.source_row_limit", "In-memory analysis source exceeds 5000 rows", max_rows=MAX_SOURCE_ROWS)
            return {"columns": header, "rows": rows, "row_count": len(rows), "format": suffix[1:]}
        if suffix in (".json", ".jsonl"):
            if suffix == ".jsonl":
                rows = [json.loads(line) for line in source.read_text(encoding="utf-8-sig").splitlines() if line.strip()]
            else:
                value = json.loads(source.read_text(encoding="utf-8-sig"))
                if isinstance(value, dict):
                    candidates = [value[key] for key in ("records", "data", "rows", "items") if isinstance(value.get(key), list)]
                    rows = candidates[0] if len(candidates) == 1 else [value]
                elif isinstance(value, list):
                    rows = value
                else:
                    raise AnalysisFailure("blocked", "input.tabular_shape", "JSON source must contain records or an array")
            if not rows or not all(isinstance(row, dict) for row in rows):
                raise AnalysisFailure("blocked", "input.tabular_shape", "JSON rows must be non-empty objects")
            columns = list(dict.fromkeys(key for row in rows for key in row))
            if len(rows) > MAX_SOURCE_ROWS:
                raise AnalysisFailure("blocked", "input.source_row_limit", "In-memory analysis source exceeds 5000 rows", max_rows=MAX_SOURCE_ROWS)
            return {"columns": columns, "rows": rows, "row_count": len(rows), "format": suffix[1:]}
    except AnalysisFailure:
        raise
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, csv.Error) as exc:
        raise AnalysisFailure("undetermined", "input.source_unreadable", f"Could not parse tabular source: {exc}")
    raise AnalysisFailure("undetermined", "input.format_unsupported", "Only CSV/TSV/JSON/JSONL and SQLite sources are supported", source=str(source))


def infer_role(name: str, values: list[Any]) -> str:
    lowered = name.casefold()
    if lowered in ("id", "sample_id", "subject_id", "experiment_id") or lowered.endswith("_id"):
        return "identifier"
    if any(token in lowered for token in ("date", "time", "timestamp")):
        return "temporal"
    non_null = [v for v in values if v is not None and str(v).strip() != ""]
    if non_null and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in non_null):
        return "numeric"
    if non_null and all(re.fullmatch(r"[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?", str(v).strip()) for v in non_null):
        return "numeric"
    if non_null and len({str(v) for v in non_null}) <= max(20, len(non_null) // 2):
        return "categorical"
    return "text"


def profile_data(data: dict, dictionary: dict) -> dict:
    rows, columns = data["rows"], data["columns"]
    profile: dict[str, Any] = {"row_count": len(rows), "column_count": len(columns), "columns": {}}
    for column in columns:
        values = [row.get(column) for row in rows]
        non_null = [value for value in values if value is not None and str(value).strip() != ""]
        declared = dictionary.get(column, {}) if isinstance(dictionary, dict) else {}
        item = {"inferred_role": infer_role(column, values), "declared": declared,
                "null_count": sum(value is None for value in values),
                "blank_count": sum(value is not None and str(value).strip() == "" for value in values),
                "distinct_count": len({canonical(value) for value in non_null}),
                "storage_types": dict(Counter(type(value).__name__ for value in non_null))}
        if item["inferred_role"] == "numeric":
            numeric = [float(value) for value in non_null if isinstance(value, (int, float)) or re.fullmatch(r"[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?", str(value))]
            if numeric:
                item.update({"min": min(numeric), "max": max(numeric), "mean": statistics.fmean(numeric), "median": statistics.median(numeric)})
            text_like = [value for value in non_null if not (isinstance(value, (int, float)) or re.fullmatch(r"[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?", str(value)))]
            if text_like:
                item["non_numeric_values"] = text_like[:10]
                item["non_numeric_count"] = len(text_like)
        profile["columns"][column] = item
    return profile


def normalize_plan(raw: Any) -> tuple[dict, list[str]]:
    notes: list[str] = []
    if isinstance(raw, list):
        raw = {"steps": raw}
    if not isinstance(raw, dict):
        raise AnalysisFailure("blocked", "plan.not_object", "analysis_plan must be an object or a list of steps")
    raw_steps = raw.get("steps", raw.get("analysis_steps", raw.get("stages")))
    if not isinstance(raw_steps, list) or not raw_steps:
        raise AnalysisFailure("blocked", "plan.no_steps", "A frozen analysis plan needs at least one executable step")
    if len(raw_steps) > MAX_PLAN_STEPS:
        raise AnalysisFailure("blocked", "plan.too_many_steps", "The plan exceeds 30 steps")
    steps = []
    for index, value in enumerate(raw_steps, 1):
        if isinstance(value, str):
            value = {"question": value}
        if not isinstance(value, dict):
            raise AnalysisFailure("blocked", "plan.step_invalid", "Every plan step must be an object", index=index)
        step = dict(value)
        step["id"] = str(step.get("id") or f"S{index:02d}")
        step["question"] = str(step.get("question") or step.get("objective") or step["id"])
        dependencies = step.get("depends_on", step.get("dependencies", []))
        if dependencies is None:
            dependencies = []
        if isinstance(dependencies, str):
            dependencies = [dependencies]
        if not isinstance(dependencies, list) or not all(isinstance(dep, str) for dep in dependencies):
            raise AnalysisFailure("blocked", "plan.dependencies_invalid", "depends_on must be an array of step IDs", step=step["id"])
        step["depends_on"] = dependencies
        step["kind"] = str(step.get("kind") or ("custom" if step.get("sql") else "descriptive")).casefold()
        if step["kind"] not in ALLOWED_KINDS:
            raise AnalysisFailure("blocked", "plan.kind_unsupported", "Unsupported analysis step kind", step=step["id"], kind=step["kind"])
        step["required"] = step.get("required", True) is not False
        steps.append(step)
    ids = [step["id"] for step in steps]
    if len(set(ids)) != len(ids):
        raise AnalysisFailure("blocked", "plan.duplicate_id", "Step IDs must be unique")
    for step in steps:
        unknown = set(step["depends_on"]) - set(ids)
        if unknown:
            raise AnalysisFailure("blocked", "plan.unknown_dependency", "A step depends on an unknown step", step=step["id"], unknown=sorted(unknown))
        if step["id"] in step["depends_on"]:
            raise AnalysisFailure("blocked", "plan.dependency_cycle", "A step depends on itself", step=step["id"])
    batches, done = [], set()
    while len(done) < len(steps):
        ready = [step["id"] for step in steps if step["id"] not in done and set(step["depends_on"]) <= done]
        if not ready:
            raise AnalysisFailure("blocked", "plan.dependency_cycle", "The plan dependency graph contains a cycle")
        batches.append(ready)
        done.update(ready)
    return {"plan_id": str(raw.get("plan_id") or "analysis-plan"), "objective": str(raw.get("objective") or ""),
            "stop_conditions": raw.get("stop_conditions") or ["All frozen steps complete", "Stop on any blocked required dependency"],
            "steps": steps, "ready_batches": batches, "notes": notes}


def normalize_parameters(value: Any) -> list | dict:
    if value is None:
        return []
    if isinstance(value, (list, dict)):
        return value
    raise AnalysisFailure("refused", "query.parameters_invalid", "SQL parameters must be an array or object")


def execute_step(connection: sqlite3.Connection, step: dict, timeout: float, max_rows: int) -> dict:
    sql, _ = validate_sql(step.get("sql"))
    parameters = normalize_parameters(step.get("parameters"))
    aborted = {"timeout": False}
    reads: set[tuple[Any, Any]] = set()
    denied: dict | None = None

    def authorize(action, arg1, arg2, database, source):
        nonlocal denied
        if action == sqlite3.SQLITE_READ:
            reads.add((arg1, arg2))
        if action == sqlite3.SQLITE_FUNCTION and str(arg2 or arg1 or "").casefold() in DENIED_FUNCTIONS:
            denied = {"action": "SQLITE_FUNCTION", "function": arg2 or arg1}
            return sqlite3.SQLITE_DENY
        if action not in READ_ONLY_ACTIONS:
            denied = {"action_code": action, "action": f"SQLITE_{action}", "arg1": arg1, "arg2": arg2, "database": database, "source": source}
            return sqlite3.SQLITE_DENY
        return sqlite3.SQLITE_OK

    def progress():
        if time.monotonic() > deadline:
            aborted["timeout"] = True
            return 1
        return 0

    deadline = time.monotonic() + timeout
    log: dict[str, Any] = {"step_id": step["id"], "kind": step["kind"], "depends_on": step["depends_on"],
                           "sql": sql, "parameters": json_value(parameters), "status": "running"}
    failure_holder: dict[str, AnalysisFailure] = {}
    try:
        plan = [dict(row) for row in connection.execute("EXPLAIN QUERY PLAN " + sql, parameters).fetchall()]
        log["query_plan"] = plan
        cursor = connection.execute(sql, parameters)
        names = [item[0] for item in cursor.description or []]
        fetched = cursor.fetchmany(max_rows + 1)
        truncated = len(fetched) > max_rows
        rows = [dict(zip(names, [json_value(value) for value in row])) for row in fetched[:max_rows]]
        reads_serial = [{"table": table, "column": column} for table, column in sorted(reads, key=lambda pair: (str(pair[0]), str(pair[1])))]
        log.update({"status": "completed", "row_count": len(rows), "column_count": len(names),
                    "column_names": names, "truncated": truncated, "referenced_columns": reads_serial,
                    "rows_sha256": hash_value(rows), "query_sha256": hashlib.sha256(sql.encode("utf-8")).hexdigest()})
        return {"rows": rows, "columns": names, "truncated": truncated, "log": log}
    except (sqlite3.Error, TypeError, ValueError) as exc:
        if aborted["timeout"]:
            failure = AnalysisFailure("undetermined", "query.timeout", "The analysis step exceeded its resource budget", step_id=step["id"])
        elif denied:
            failure = AnalysisFailure("refused", "security.read_only_violation", "SQLite authorizer denied a non-read-only operation", step_id=step["id"], **denied)
        else:
            failure = AnalysisFailure("refused", "query.sql_error", "SQLite rejected the analysis query", step_id=step["id"], error=str(exc))
        failure_holder["failure"] = failure
        log.update({"status": failure.status, "failure": {"rule": failure.rule, "message": failure.message, **failure.details}})
        raise failure
    finally:
        connection.set_progress_handler(None, 0)
        connection.set_authorizer(None)


def values_equal(left: Any, right: Any, tolerance: float) -> bool:
    if isinstance(left, (int, float)) and not isinstance(left, bool) and isinstance(right, (int, float)) and not isinstance(right, bool):
        return math.isclose(float(left), float(right), rel_tol=tolerance, abs_tol=tolerance)
    return left == right


def numeric_values(rows: list[dict], column: str) -> tuple[list[float], int]:
    numbers, invalid = [], 0
    for row in rows:
        value = row.get(column)
        if value is None or str(value).strip() == "":
            continue
        if isinstance(value, bool):
            invalid += 1
            continue
        try:
            number = float(value)
            if math.isfinite(number):
                numbers.append(number)
            else:
                invalid += 1
        except (TypeError, ValueError):
            invalid += 1
    return numbers, invalid


def summarize_rows(rows: list[dict], columns: list[str]) -> dict:
    summary: dict[str, Any] = {"row_count": len(rows), "columns": {}}
    for column in columns:
        values = [row.get(column) for row in rows]
        non_null = [value for value in values if value is not None]
        item: dict[str, Any] = {"null_count": len(values) - len(non_null), "distinct_count": len({canonical(value) for value in non_null})}
        numeric, invalid = numeric_values(rows, column)
        if numeric and not invalid:
            item.update({"count": len(numeric), "mean": statistics.fmean(numeric), "median": statistics.median(numeric),
                         "min": min(numeric), "max": max(numeric), "sd": statistics.stdev(numeric) if len(numeric) > 1 else None})
        elif non_null:
            counts = Counter(str(value) for value in non_null)
            item["top_values"] = [{"value": value, "count": count} for value, count in counts.most_common(10)]
        summary["columns"][column] = item
    return summary


def validate_result(step: dict, rows: list[dict], columns: list[str], truncated: bool) -> tuple[list[dict], list[str]]:
    findings: list[dict] = []
    limits: list[str] = []
    checks = step.get("checks")
    if checks is None:
        return findings, limits
    if not isinstance(checks, dict):
        raise AnalysisFailure("blocked", "validation.checks_invalid", "checks must be an object", step_id=step["id"])
    unknown = set(checks) - SUPPORTED_CHECKS
    if unknown:
        raise AnalysisFailure("blocked", "validation.check_unsupported", "Unsupported validation check", step_id=step["id"], checks=sorted(unknown))
    if truncated:
        findings.append({"rule": "query.rows_truncated", "severity": "high", "step_id": step["id"],
                         "message": "The result exceeded max_rows; conclusions over the partial extract are blocked."})
        limits.append(f"{step['id']}: only a bounded extract is available.")
    expected_count = checks.get("row_count")
    if expected_count is not None and (isinstance(expected_count, bool) or not isinstance(expected_count, int) or expected_count < 0):
        raise AnalysisFailure("blocked", "validation.row_count_invalid", "row_count expectation must be a non-negative integer", step_id=step["id"])
    if expected_count is not None and len(rows) != expected_count:
        findings.append({"rule": "validation.row_count_mismatch", "severity": "high", "step_id": step["id"],
                         "message": "Actual row count differs from the independently declared expectation", "expected": expected_count, "actual": len(rows)})
    expected_columns = checks.get("column_names")
    if expected_columns is not None:
        if not isinstance(expected_columns, list) or not all(isinstance(column, str) for column in expected_columns):
            raise AnalysisFailure("blocked", "validation.columns_invalid", "column_names must be an array of strings", step_id=step["id"])
        if columns != expected_columns:
            findings.append({"rule": "validation.columns_mismatch", "severity": "high", "step_id": step["id"],
                             "message": "Actual ordered column names differ from the declaration", "expected": expected_columns, "actual": columns})
    for column in checks.get("not_null", []):
        count = sum(row.get(column) is None for row in rows)
        if column not in columns:
            findings.append({"rule": "validation.not_null_column_missing", "severity": "high", "step_id": step["id"], "column": column,
                             "message": "A not_null constraint names an absent column"})
        elif count:
            findings.append({"rule": "validation.unexpected_null", "severity": "high", "step_id": step["id"], "column": column,
                             "message": "NULL appeared in a required column and was not coerced", "null_count": count})
    grain = checks.get("unique_grain")
    if grain is not None:
        if not isinstance(grain, list) or not grain or not all(isinstance(column, str) for column in grain):
            raise AnalysisFailure("blocked", "validation.grain_invalid", "unique_grain must be a non-empty array of columns", step_id=step["id"])
        missing = [column for column in grain if column not in columns]
        if missing:
            findings.append({"rule": "validation.grain_missing", "severity": "high", "step_id": step["id"], "missing": missing,
                             "message": "Declared grain columns are absent from the result"})
        else:
            counts = Counter(tuple(canonical(row.get(column)) for column in grain) for row in rows)
            duplicates = [list(key) for key, count in counts.items() if count > 1][:20]
            if duplicates:
                findings.append({"rule": "validation.grain_not_unique", "severity": "high", "step_id": step["id"],
                                 "message": "The declared grain is not unique; join/aggregation inflation is possible", "duplicate_groups": duplicates})
    ranges = checks.get("numeric_ranges", {})
    if not isinstance(ranges, dict):
        raise AnalysisFailure("blocked", "validation.ranges_invalid", "numeric_ranges must be an object", step_id=step["id"])
    for column, bounds in ranges.items():
        if column not in columns or not isinstance(bounds, dict):
            findings.append({"rule": "validation.range_column_missing", "severity": "high", "step_id": step["id"], "column": column,
                             "message": "numeric_ranges names an absent column or invalid bounds"})
            continue
        numbers, invalid = numeric_values(rows, column)
        if invalid:
            findings.append({"rule": "validation.non_numeric_value", "severity": "high", "step_id": step["id"], "column": column,
                             "message": "A numeric range check encountered non-numeric or non-finite values", "invalid_count": invalid})
        low, high = bounds.get("min"), bounds.get("max")
        violations = [number for number in numbers if (low is not None and number < low) or (high is not None and number > high)]
        if violations:
            findings.append({"rule": "validation.numeric_range_violation", "severity": "high", "step_id": step["id"], "column": column,
                             "message": "A numeric result lies outside its declared range", "count": len(violations), "examples": violations[:10]})
    value_counts = checks.get("value_counts", {})
    if not isinstance(value_counts, dict):
        raise AnalysisFailure("blocked", "validation.value_counts_invalid", "value_counts must be an object", step_id=step["id"])
    for column, expected in value_counts.items():
        actual = Counter(canonical(row.get(column)) for row in rows)
        if column not in columns:
            findings.append({"rule": "validation.value_count_column_missing", "severity": "high", "step_id": step["id"], "column": column,
                             "message": "value_counts names an absent column"})
        elif actual != Counter({canonical(key): count for key, count in expected.items()}):
            findings.append({"rule": "validation.value_count_mismatch", "severity": "high", "step_id": step["id"], "column": column,
                             "message": "Actual value counts differ from the independently declared counts", "actual": dict(actual), "expected": expected})
    return findings, limits


def analyze_groups(rows: list[dict], step: dict) -> dict:
    group_by = step.get("group_by")
    metrics = step.get("metrics")
    if not isinstance(group_by, list) or not group_by:
        raise AnalysisFailure("blocked", "analysis.group_by_invalid", "group_summary requires a non-empty group_by array", step_id=step["id"])
    if not isinstance(metrics, list) or not metrics:
        raise AnalysisFailure("blocked", "analysis.metrics_invalid", "group_summary requires a metrics array", step_id=step["id"])
    missing = [column for column in group_by + metrics if column not in rows[0]] if rows else []
    if missing:
        raise AnalysisFailure("blocked", "analysis.column_missing", "Grouping columns are absent from the query result", step_id=step["id"], missing=missing)
    grouped: dict[str, list[dict]] = {}
    for row in rows:
        key = canonical([row.get(column) for column in group_by])
        grouped.setdefault(key, []).append(row)
    groups = []
    for key, members in sorted(grouped.items()):
        item: dict[str, Any] = {"group": json.loads(key), "n": len(members), "metrics": {}}
        for metric in metrics:
            numbers, invalid = numeric_values(members, metric)
            item["metrics"][metric] = {"count": len(numbers), "invalid_count": invalid,
                                       "mean": statistics.fmean(numbers) if numbers else None,
                                       "sd": statistics.stdev(numbers) if len(numbers) > 1 else None,
                                       "median": statistics.median(numbers) if numbers else None,
                                       "min": min(numbers) if numbers else None, "max": max(numbers) if numbers else None}
        groups.append(item)
    return {"group_by": group_by, "metrics": metrics, "groups": groups}


def analyze_relationship(rows: list[dict], step: dict) -> dict:
    pair = step.get("pair")
    if not isinstance(pair, list) or len(pair) != 2 or not all(isinstance(column, str) for column in pair):
        raise AnalysisFailure("blocked", "analysis.pair_invalid", "relationship requires pair=[x_column,y_column]", step_id=step["id"])
    pairs = []
    invalid = 0
    for row in rows:
        x_values, _ = numeric_values([row], pair[0])
        y_values, _ = numeric_values([row], pair[1])
        if len(x_values) == 1 and len(y_values) == 1:
            pairs.append((x_values[0], y_values[0]))
        else:
            invalid += 1
    if len(pairs) < 2:
        return {"pair": pair, "n": len(pairs), "invalid_pairs": invalid, "pearson_r": None, "spearman_rho": None,
                "linear_slope": None, "note": "Fewer than two complete numeric pairs; correlation is undetermined."}
    xs, ys = [item[0] for item in pairs], [item[1] for item in pairs]
    mean_x, mean_y = statistics.fmean(xs), statistics.fmean(ys)
    ssx = sum((value - mean_x) ** 2 for value in xs)
    ssy = sum((value - mean_y) ** 2 for value in ys)
    covariance = sum((x - mean_x) * (y - mean_y) for x, y in pairs)
    denominator = math.sqrt(ssx * ssy)
    pearson = covariance / denominator if denominator else None
    def ranks(values):
        order = sorted(range(len(values)), key=values.__getitem__)
        result = [0.0] * len(values)
        index = 0
        while index < len(order):
            end = index + 1
            while end < len(order) and values[order[end]] == values[order[index]]:
                end += 1
            rank = (index + 1 + end) / 2
            for position in order[index:end]:
                result[position] = rank
            index = end
        return result
    rx, ry = ranks(xs), ranks(ys)
    mx, my = statistics.fmean(rx), statistics.fmean(ry)
    dsx = sum((value - mx) ** 2 for value in rx)
    dsy = sum((value - my) ** 2 for value in ry)
    dden = math.sqrt(dsx * dsy)
    spearman = sum((x - mx) * (y - my) for x, y in zip(rx, ry)) / dden if dden else None
    return {"pair": pair, "n": len(pairs), "invalid_pairs": invalid, "pearson_r": pearson,
            "spearman_rho": spearman, "linear_slope": covariance / ssx if ssx else None,
            "linear_intercept": mean_y - (covariance / ssx) * mean_x if ssx else None,
            "note": "Association only; no causal interpretation or p-value is inferred."}


def independent_recompute(step: dict, rows: list[dict]) -> dict:
    """Recompute in Python from retained rows, independently of SQL aggregate expressions."""
    kind = step["kind"]
    evidence_rows = step.get("evidence_rows")
    if not isinstance(evidence_rows, list) or not evidence_rows:
        return {"status": "not_requested", "note": "No raw row evidence was declared; SQL aggregates were not independently recomputed."}
    if not all(isinstance(row, dict) for row in evidence_rows):
        raise AnalysisFailure("blocked", "verification.evidence_invalid", "evidence_rows must be an array of raw objects", step_id=step["id"])
    if len(evidence_rows) > MAX_SOURCE_ROWS:
        raise AnalysisFailure("blocked", "verification.evidence_too_large", "Independent evidence exceeds 5000 rows", step_id=step["id"])
    recomputed: dict[str, Any]
    if kind in ("descriptive", "profile", "quality", "compare", "custom") and isinstance(step.get("evidence_metric"), str):
        metric = step["evidence_metric"]
        numbers, invalid = numeric_values(evidence_rows, metric)
        if invalid or not numbers:
            raise AnalysisFailure("blocked", "verification.non_numeric_evidence", "Independent evidence contains invalid numeric values", step_id=step["id"], metric=metric, invalid_count=invalid)
        actuals = [row.get(metric) for row in rows if row.get(metric) is not None]
        if not actuals:
            raise AnalysisFailure("blocked", "verification.result_metric_missing", "The SQL result lacks the declared evidence metric", step_id=step["id"], metric=metric)
        tolerance = float(step.get("tolerance", 1e-9))
        recomputed = {"metric": metric, "raw_n": len(numbers), "mean": statistics.fmean(numbers),
                      "median": statistics.median(numbers), "sd": statistics.stdev(numbers) if len(numbers) > 1 else None,
                      "min": min(numbers), "max": max(numbers),
                      "checks": [{"result_row": index, "field": metric, "expected": value, "actual": statistics.fmean(numbers),
                                  "passed": values_equal(value, statistics.fmean(numbers), tolerance)}
                                 for index, value in enumerate(actuals)]}
    elif kind == "group_summary":
        columns = step.get("evidence_columns")
        group_by = step.get("group_by")
        metrics = step.get("metrics")
        if not isinstance(columns, list) or not isinstance(group_by, list) or not isinstance(metrics, list):
            raise AnalysisFailure("blocked", "verification.evidence_columns_invalid", "group_summary verification needs evidence_columns, group_by and metrics", step_id=step["id"])
        grouped: dict[str, list[dict]] = {}
        for row in evidence_rows:
            projected = {column: row.get(column) for column in columns}
            grouped.setdefault(canonical([projected.get(column) for column in group_by]), []).append(projected)
        tolerance = float(step.get("tolerance", 1e-9))
        checks = []
        for index, result_row in enumerate(rows):
            key = canonical([result_row.get(column) for column in group_by])
            members = grouped.get(key, [])
            for metric in metrics:
                numbers, invalid = numeric_values(members, metric)
                actual_metric = result_row.get(metric) if isinstance(result_row.get(metric), dict) else result_row.get(metric)
                if metric != "n" and not isinstance(result_row.get(metric), dict):
                    continue
                for field, expected in (("n", len(members)), ("mean", statistics.fmean(numbers) if numbers and not invalid else None)):
                    if field == "n" and not isinstance(result_row.get(metric), dict):
                        actual = result_row.get(metric)
                    elif isinstance(actual_metric, dict):
                        actual = actual_metric.get(field)
                    else:
                        actual = None
                    checks.append({"result_row": index, "group": json.loads(key), "metric": metric, "field": field,
                                   "expected": expected, "actual": actual, "passed": values_equal(expected, actual, tolerance)})
        recomputed = {"raw_n": len(evidence_rows), "groups": len(grouped), "checks": checks}
    elif kind in ("relationship", "trend") and isinstance(step.get("evidence_expectations"), list):
        tolerance = float(step.get("tolerance", 1e-9))
        checks = []
        for index, expectation in enumerate(step["evidence_expectations"]):
            if not isinstance(expectation, dict) or not isinstance(expectation.get("row"), int) or not isinstance(expectation.get("field"), str) or "value" not in expectation:
                raise AnalysisFailure("blocked", "verification.expectation_invalid", "Each evidence expectation needs row, field and value", step_id=step["id"], index=index)
            actual = rows[expectation["row"]].get(expectation["field"]) if 0 <= expectation["row"] < len(rows) else None
            checks.append({"result_row": expectation["row"], "field": expectation["field"], "expected": expectation["value"], "actual": actual,
                           "passed": values_equal(expectation["value"], actual, tolerance)})
        recomputed = {"raw_n": len(evidence_rows), "checks": checks}
    elif kind in ("relationship", "trend") and isinstance(step.get("evidence_pair"), list):
        local = dict(step)
        local["pair"] = step["evidence_pair"]
        recomputed = analyze_relationship(evidence_rows, local)
        tolerance = float(step.get("tolerance", 1e-9))
        recomputed["checks"] = []
        for index, row in enumerate(rows):
            for field in ("pearson_r", "spearman_rho", "linear_slope"):
                if field in row:
                    recomputed["checks"].append({"result_row": index, "field": field, "expected": recomputed.get(field), "actual": row.get(field),
                                                 "passed": values_equal(recomputed.get(field), row.get(field), tolerance)})
    elif kind in ("custom", "compare") and isinstance(step.get("evidence_expectations"), list):
        tolerance = float(step.get("tolerance", 1e-9))
        checks = []
        for index, expectation in enumerate(step["evidence_expectations"]):
            if not isinstance(expectation, dict) or not isinstance(expectation.get("row"), int) or not isinstance(expectation.get("field"), str) or "value" not in expectation:
                raise AnalysisFailure("blocked", "verification.expectation_invalid", "Each evidence expectation needs row, field and value", step_id=step["id"], index=index)
            actual = rows[expectation["row"]].get(expectation["field"]) if 0 <= expectation["row"] < len(rows) else None
            checks.append({"result_row": expectation["row"], "field": expectation["field"], "expected": expectation["value"], "actual": actual,
                           "passed": values_equal(expectation["value"], actual, tolerance)})
        recomputed = {"raw_n": len(evidence_rows), "checks": checks}
    else:
        return {"status": "not_requested", "note": "No independent recomputation method was declared for this step."}
    passed = bool(recomputed.get("checks")) and all(check["passed"] for check in recomputed.get("checks", []))
    recomputed.update({"status": "passed" if passed else "failed", "method": "python_standard_library_from_declared_raw_evidence_rows",
                       "independent_of_sql_aggregation": True})
    return recomputed


def step_finding(verification: dict) -> list[dict]:
    if verification.get("status") != "failed":
        return []
    return [{"rule": "verification.independent_recompute_failed", "severity": "high",
             "message": "Python recomputation from declared raw evidence disagrees with SQL-derived results",
             "step_id": verification.get("step_id"), "failed_checks": [check for check in verification.get("checks", []) if not check.get("passed")][:20]}]


def status_findings(findings: list[dict]) -> str:
    if any(item.get("severity") == "high" for item in findings):
        return "blocked"
    if findings:
        return "review"
    return "clean"


def evidence_matrix(results: list[dict], plan: dict) -> list[dict]:
    matrix = []
    for step in plan["steps"]:
        result = results[step["id"]]
        dependencies = [{"step_id": dependency, "status": results[dependency]["status"],
                         "rows_sha256": results[dependency].get("rows_sha256")}
                        for dependency in step["depends_on"]]
        matrix.append({"step_id": step["id"], "question": step["question"], "kind": step["kind"],
                       "status": result["status"], "depends_on": [item["step_id"] for item in dependencies],
                       "dependency_evidence": dependencies,
                       "source": result.get("source"), "query_sha256": result.get("query_sha256"),
                       "rows_sha256": result.get("rows_sha256"), "row_count": result.get("row_count"),
                       "summary": result.get("summary"), "analysis": result.get("analysis"),
                       "verification": result.get("verification"),
                       "claims_allowed": result["status"] == "completed" and not result.get("truncated", False)})
    return matrix


def build_report(result: dict) -> str:
    lines = ["# 多步骤科研数据分析报告（示例）", "", f"- 案例：`{result.get('case_id')}`", f"- 状态：**{result['status']}**",
             f"- 计划：{result['analysis_plan']['plan_id']}；{len(result['analysis_plan']['steps'])} 步", "",
             "## 真实输入发现", "```json", json.dumps(result["input_discovery"], ensure_ascii=False, indent=2), "```", "",
             "## 声明计划与分阶段执行", "| 步骤 | 问题 | 依赖 | 状态 | 行数 | 独立复算 |", "|---|---|---|---|---:|---|"]
    for step in result["evidence_matrix"]:
        verification = step["verification"] or {}
        lines.append(f"| {step['step_id']} | {step['question']} | {', '.join(step['depends_on']) or '无'} | {step['status']} | {step['row_count']} | {verification.get('status', 'not_requested')} |")
    lines += ["", "## 汇总与限制", "```json", json.dumps(result["synthesis"], ensure_ascii=False, indent=2), "```", "",
              "本报告是合成示例，不是官方案例答案。相关性不等于因果；SQL 成功不证明科学解释成立。"]
    return "\n".join(lines) + "\n"


def write_csv(path: Path, rows: list[dict], columns: list[str]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def echo_contract(spec: dict, result: dict) -> None:
    keys, notes = contract_keys(spec.get("output_contract"))
    result["case_id"] = spec.get("case_id")
    result["output_contract"] = spec.get("output_contract")
    result["limits"].extend(notes)
    missing_contract_fields = []
    bulky = {"output_contract", "rows", "documents", "raw_data", "spec"}
    for key in keys:
        if key in result:
            continue
        if key in spec and key not in bulky:
            result[key] = json_value(spec[key])
        else:
            result[key] = None
            missing_contract_fields.append(key)
            result["limits"].append(f"output_contract field '{key}' was not derivable by this execution")
    if missing_contract_fields and result.get("status") == "clean":
        result["status"] = "review"
        result["findings"].append({"rule": "contract.field_missing", "severity": "medium",
                                   "message": "Required output fields could not be derived", "fields": missing_contract_fields})
        counts = result.setdefault("severity_counts", {})
        counts.update({"high": counts.get("high", 0), "medium": counts.get("medium", 0) + 1, "low": counts.get("low", 0)})
        if isinstance(result.get("synthesis"), dict):
            result["synthesis"]["deliverable_status"] = "review"


def failure_result(out_dir: Path, failure: AnalysisFailure, spec: dict, discovery: dict | None = None,
                   plan: dict | None = None, logs: list[dict] | None = None) -> dict:
    result = {"schema_version": SCHEMA_VERSION, "status": failure.status, "case_id": spec.get("case_id"),
              "findings": [{"rule": failure.rule, "severity": "high", "message": failure.message, **failure.details}],
              "severity_counts": {"high": 1, "medium": 0, "low": 0}, "input_discovery": discovery or {},
              "analysis_plan": plan or {"steps": [], "ready_batches": []}, "stage_results": {}, "evidence_matrix": [],
              "stage_logs": logs or [], "execution": {"status": "not_completed", "result_verified": False},
              "synthesis": {"deliverable_status": failure.status, "usable": False,
                            "reason": failure.message, "next_action": "Correct the declared input/plan and rerun; no successful result is claimed."},
              "limits": ["No successful multi-step result is claimed for this failure."]}
    echo_contract(spec, result)
    write_json(out_dir / "result.json", result)
    return result


def run_analysis(spec: dict, out_dir: Path, case_path: Path | None = None, task_path: Path | None = None) -> dict:
    started = time.monotonic()
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    # Never reuse a previous result after a failed rerun.
    for name in ("result.json", "analysis_plan.json", "execution_log.json", "analysis_report.md", "evidence_matrix.json", "rows.json"):
        stale = out_dir / name
        if stale.exists():
            stale.unlink()
    discovery: dict = {}
    plan: dict | None = None
    logs: list[dict] = []
    connection = None
    source = None
    try:
        if not isinstance(spec, dict):
            raise AnalysisFailure("blocked", "input.spec_not_object", "The analysis spec must be a JSON object")
        input_roots = [Path(value).expanduser().resolve() for value in spec.get("input_roots", [])]
        if not input_roots:
            input_roots = [Path("/input").resolve(), Path("/app/work").resolve()]
        if case_path:
            input_roots.insert(0, case_path.resolve().parent)
        if task_path:
            input_roots.insert(0, task_path.resolve().parent)
        max_rows = bounded_int(spec.get("max_rows", 10_000), 10_000, 1, MAX_ROWS_CAP, "max_rows")
        try:
            timeout = min(60.0, max(0.1, float(spec.get("timeout_seconds", 20))))
        except (TypeError, ValueError):
            raise AnalysisFailure("blocked", "plan.setting_invalid", "timeout_seconds must be numeric")
        if spec.get("driver", "sqlite") not in ("sqlite", "sqlite3"):
            raise AnalysisFailure("undetermined", "connection.unsupported_driver", "Only local SQLite is executable as a database source")
        source_value = spec.get("db_path") or spec.get("database") or spec.get("input_path") or spec.get("source")
        source = ensure_readable_input(source_value, input_roots)
        original_hash = hash_file(source)
        suffix = source.suffix.casefold()
        dictionary = spec.get("data_dictionary", {})
        if not isinstance(dictionary, dict):
            raise AnalysisFailure("blocked", "input.dictionary_invalid", "data_dictionary must be an object keyed by column")
        if suffix in (".sqlite", ".sqlite3", ".db"):
            connection = open_database(source)
            schema = discover_sqlite(connection, source)
            discovery = {"source_path": str(source), "source_format": "sqlite", "sha256": original_hash,
                         "size_bytes": source.stat().st_size, "tables": list(schema["objects"]), "schema": schema,
                         "dictionary_coverage": {"declared_columns": len(dictionary), "inferred_from": "actual sqlite_master/table_info"}}
            if spec.get("snapshot_copy", True):
                if source.stat().st_size <= bounded_int(spec.get("snapshot_max_bytes", 5_000_000), 5_000_000, 1, MAX_INPUT_BYTES, "snapshot_max_bytes"):
                    snapshot = out_dir / "database_snapshot.sqlite"
                    if source.resolve() != snapshot.resolve():
                        shutil.copyfile(source, snapshot)
                    discovery["snapshot_artifact"] = str(snapshot)
                else:
                    discovery["snapshot_artifact"] = None
        else:
            data = discover_tabular(source)
            discovery = {"source_path": str(source), "source_format": data["format"], "sha256": original_hash,
                         "size_bytes": source.stat().st_size, "row_count": data["row_count"], "columns": data["columns"],
                         "profile": profile_data(data, dictionary), "dictionary_coverage": {"declared_columns": len(dictionary),
                         "profile_basis": "actual rows; roles are heuristics and require semantic review"}}
            write_json(out_dir / "normalized_rows.json", data["rows"])
        discovery["task_sha256"] = hash_file(task_path) if task_path and task_path.is_file() else None
        discovery["case_sha256"] = hash_file(case_path) if case_path and case_path.is_file() else None
        write_json(out_dir / "input_discovery.json", discovery)
        raw_plan = spec.get("analysis_plan")
        if isinstance(raw_plan, list):
            raw_plan = {"steps": raw_plan}
        if raw_plan is None:
            # A deterministic multi-phase fallback; scientific grouping is never guessed.
            raw_plan = {"plan_id": "default-staged-analysis", "objective": str(spec.get("objective") or spec.get("research_question") or ""),
                        "steps": [{"id": "S01", "question": "Profile the actual input structure and missingness", "kind": "profile"},
                                  {"id": "S02", "question": "Extract bounded observations for scientific inspection", "kind": "descriptive", "sql": spec.get("sql"),
                                   "checks": spec.get("checks", {})},
                                  {"id": "S03", "question": "Summarise retained rows and declare limits", "kind": "descriptive", "depends_on": ["S01", "S02"]}]}
        plan = normalize_plan(raw_plan)
        write_json(out_dir / "analysis_plan.json", plan)
        findings: list[dict] = []
        limits: list[str] = []
        results: dict[str, dict] = {}
        retained_step_rows: dict[str, list[dict]] = {}
        all_evidence_rows: list[dict] = []
        evidence_columns = list(data["columns"]) if connection is None else []
        for batch in plan["ready_batches"]:
            for step_id in batch:
                step = next(item for item in plan["steps"] if item["id"] == step_id)
                failed_dependencies = [dependency for dependency in step["depends_on"]
                                       if results[dependency]["status"] != "completed" or any(f.get("step_id") == dependency and f.get("severity") == "high" for f in findings)]
                if failed_dependencies:
                    message = "A required upstream step did not complete cleanly; downstream execution was skipped"
                    logs.append({"step_id": step_id, "status": "skipped", "depends_on": step["depends_on"], "failed_dependencies": failed_dependencies, "message": message})
                    findings.append({"rule": "plan.dependency_failed", "severity": "high" if step["required"] else "medium", "step_id": step_id, "message": message})
                    results[step_id] = {"status": "skipped", "row_count": None, "summary": None, "verification": None}
                    if step["required"]:
                        limits.append(f"{step_id}: skipped because {', '.join(failed_dependencies)} did not complete cleanly.")
                    continue
                sql = step.get("sql")
                if not sql and step["kind"] == "profile" and connection is None:
                    rows = data["rows"]
                    columns = data["columns"]
                    log = {"step_id": step_id, "kind": step["kind"], "depends_on": step["depends_on"], "status": "completed",
                           "row_count": len(rows), "column_count": len(columns), "column_names": columns,
                           "source_sha256": original_hash, "rows_sha256": hash_value(rows), "execution_method": "parsed_actual_file_rows"}
                    logs.append(log)
                    executed = {"rows": rows, "columns": columns, "truncated": False, "log": log}
                else:
                    if not sql:
                        raise AnalysisFailure("blocked", "query.sql_missing", f"Step {step_id} needs an explicit SQL query; scientific semantics are not guessed", step_id=step_id)
                    if connection is None:
                        raise AnalysisFailure("blocked", "analysis.sql_requires_sqlite", "SQL steps require a SQLite source; tabular profile steps do not execute SQL", step_id=step_id)
                    try:
                        executed = execute_step(connection, step, timeout, max_rows)
                    except AnalysisFailure as failure:
                        logs.append(getattr(failure, "log", None) or {"step_id": step_id, "status": failure.status, "failure": {"rule": failure.rule, "message": failure.message}})
                        raise
                    logs.append(executed["log"])
                rows, columns = executed["rows"], executed["columns"]
                retained_step_rows[step_id] = rows
                all_evidence_rows.extend({"step_id": step_id, **row} for row in rows)
                evidence_columns = list(dict.fromkeys(["step_id"] + evidence_columns + columns))
                step_dir = out_dir / "steps"
                step_dir.mkdir(parents=True, exist_ok=True)
                write_json(step_dir / f"{step_id}-rows.json", rows)
                write_csv(step_dir / f"{step_id}-rows.csv", rows, columns)
                step_findings, step_limits = validate_result(step, rows, columns, executed["truncated"])
                findings.extend(step_findings)
                limits.extend(step_limits)
                summary = summarize_rows(rows, columns)
                analysis = None
                if step["kind"] == "profile":
                    analysis = profile_data({"rows": rows, "columns": columns}, dictionary)
                elif step["kind"] == "group_summary":
                    analysis = analyze_groups(rows, step)
                elif step["kind"] in ("relationship", "trend"):
                    analysis = analyze_relationship(rows, step)
                verification = independent_recompute(step, rows)
                verification["step_id"] = step_id
                findings.extend(step_finding(verification))
                if verification.get("status") == "failed":
                    limits.append(f"{step_id}: independent Python recomputation failed; derived claims are blocked.")
                elif verification.get("status") == "passed":
                    limits.append(f"{step_id}: recomputation validates declared metrics only; it does not prove causal or global scientific claims.")
                else:
                    limits.append(f"{step_id}: independent recomputation was not requested; SQL-derived analysis is not independently verified.")
                status = "completed"
                if any(f.get("step_id") == step_id and f.get("severity") == "high" for f in findings):
                    status = "completed_with_findings"
                results[step_id] = {"status": status, "row_count": len(rows), "column_count": len(columns),
                                    "columns": columns, "source": str(source), "query_sha256": executed["log"].get("query_sha256"),
                                    "rows_sha256": hash_value(rows), "summary": summary, "analysis": analysis,
                                    "verification": verification, "truncated": executed["truncated"],
                                    "rows_artifact": str(out_dir / "steps" / f"{step_id}-rows.json")}
        write_json(out_dir / "rows.json", all_evidence_rows)
        write_csv(out_dir / "rows.csv", all_evidence_rows, evidence_columns)
        write_json(out_dir / "execution_log.json", {"engine": ENGINE, "stages": logs, "elapsed_seconds": round(time.monotonic() - started, 6),
                                                     "read_only": True, "result_verified": all((item.get("verification") or {}).get("status") == "passed" for item in results.values())})
        post_hash = hash_file(source)
        if post_hash != original_hash:
            findings.append({"rule": "connection.snapshot_changed", "severity": "high", "message": "The source bytes changed during the run; results are not a single stable snapshot"})
            limits.append("The source changed during execution; results are not a stable snapshot.")
        status = status_findings(findings)
        matrix = evidence_matrix(results, plan)
        write_json(out_dir / "evidence_matrix.json", matrix)
        synthesis = {"deliverable_status": status, "usable": status in ("clean", "review"),
                     "completed_steps": [key for key, value in results.items() if value["status"].startswith("completed")],
                     "skipped_or_failed_steps": [key for key, value in results.items() if not value["status"].startswith("completed")],
                     "verified_steps": [key for key, value in results.items() if (value.get("verification") or {}).get("status") == "passed"],
                     "unverified_steps": [key for key, value in results.items() if (value.get("verification") or {}).get("status") != "passed"],
                     "high_severity_findings": [item for item in findings if item.get("severity") == "high"],
                     "scientific_claims": "Only claims explicitly supported by completed, non-truncated steps and declared verification are usable.",
                     "causal_claim": "Not inferred from observational queries or correlations."}
        result = {"schema_version": SCHEMA_VERSION, "status": status, "case_id": spec.get("case_id"),
                  "input_discovery": discovery, "analysis_plan": plan, "stage_results": results,
                  "evidence_matrix": matrix, "stage_logs": logs,
                  "findings": findings, "severity_counts": dict(Counter(item["severity"] for item in findings)),
                  "execution": {"status": "completed", "result_verified": synthesis["deliverable_status"] in ("clean", "review") and not synthesis["unverified_steps"],
                                "read_only": True, "source_sha256_before": original_hash, "source_sha256_after": post_hash,
                                "snapshot_stable": original_hash == post_hash, "stage_count": len(logs),
                                "completed_stage_count": len(synthesis["completed_steps"]), "max_rows_per_step": max_rows,
                                "timeout_seconds_per_step": timeout, "elapsed_seconds": round(time.monotonic() - started, 6)},
                  "synthesis": synthesis, "limits": limits,
                  "provenance": {"engine": ENGINE, "python": sys.version.split()[0], "sqlite_runtime": sqlite3.sqlite_version,
                                 "source": str(source), "task_file": str(task_path) if task_path else None,
                                 "case_file": str(case_path) if case_path else None}}
        echo_contract(spec, result)
        write_json(out_dir / "result.json", result)
        (out_dir / "analysis_report.md").write_text(build_report(result), encoding="utf-8")
        return result
    except AnalysisFailure as failure:
        return failure_result(out_dir, failure, spec if isinstance(spec, dict) else {}, discovery, plan, logs)
    except Exception as exc:
        failure = AnalysisFailure("undetermined", "runtime.failed", f"Analysis orchestration failed: {type(exc).__name__}: {exc}")
        return failure_result(out_dir, failure, spec if isinstance(spec, dict) else {}, discovery, plan, logs)
    finally:
        if connection is not None:
            connection.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="multistep-analysis", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--case")
    parser.add_argument("--spec")
    parser.add_argument("--task")
    parser.add_argument("--plan", help="Optional external analysis_plan JSON; overrides the case/spec plan")
    parser.add_argument("--db")
    parser.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    spec: dict = {}
    case_path = Path(args.case).expanduser() if args.case else None
    task_path = Path(args.task).expanduser() if args.task else None
    try:
        spec = load_object(case_path, "case")
        overrides = load_object(args.spec, "spec")
        spec.update(overrides)
        if args.db:
            spec["db_path"] = args.db
        if args.plan:
            plan_path = Path(args.plan).expanduser()
            plan_value = load_object(plan_path, "plan")
            raw_plan = plan_value.get("analysis_plan", plan_value)
            spec["analysis_plan"] = raw_plan
        result = run_analysis(spec, Path(args.out), case_path, task_path)
    except AnalysisFailure as failure:
        result = failure_result(Path(args.out), failure, spec)
    except Exception as exc:
        failure = AnalysisFailure("undetermined", "runtime.failed", f"Request preparation failed: {type(exc).__name__}: {exc}")
        result = failure_result(Path(args.out), failure, spec)
    print(json.dumps({"status": result["status"], "case_id": result.get("case_id"),
                      "findings": [item["rule"] for item in result.get("findings", [])],
                      "stages": len(result.get("stage_logs", [])), "result": str(Path(args.out) / "result.json")}, ensure_ascii=False))
    return EXIT_CODES.get(result["status"], 1)


if __name__ == "__main__":
    raise SystemExit(main())
