"""Render and audit a traceable scientific chart, with no network dependency.

The engine has three layers inspired by declarative grammar tools (Vega-Lite and
seaborn): infer field types, bind explicit encoding channels, then reconcile the
rendered artists with source rows.  A chart is not accepted merely because a
file exists: labels, uncertainty, sample size, accessible redundant encodings,
and the actual drawn geometry are checked.

Explicit mode:
  python chartguard.py --spec spec.json --data table.csv --out output
Automatic, question-aware mode:
  python chartguard.py --auto --data table.csv --question "compare groups" --out output
Either mode accepts --case case.json and --task task.md for contract passthrough.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import shutil
import struct
import textwrap
import warnings
from datetime import datetime, timezone
from pathlib import Path
from xml.sax.saxutils import escape

try:  # Import failure becomes a structured undetermined result in the CLI.
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np
    _IMPORT_ERROR = None
except Exception as exc:  # pragma: no cover - exercised on minimal Python images
    matplotlib = None
    plt = None
    np = None
    _IMPORT_ERROR = f"{type(exc).__name__}: {exc}"

import fontsel as FS

ENGINE = "chartguard/v3"
SCHEMA = "data-viz/v3"
CHART_KINDS = {"bar", "line", "scatter", "box", "heatmap", "histogram"}
REQUIRED = {
    "bar": {"x", "y"},
    "line": {"x", "y"},
    "scatter": {"x", "y"},
    "box": {"x", "y"},
    "heatmap": {"x", "y", "value"},
    "histogram": {"x"},
}
SUPPORTED_CHANNELS = {"x", "y", "value", "group", "x_err", "y_err"}
# Okabe-Ito, including black as the eighth colour.  Shape, dash and hatch are
# redundant channels so colour is never the sole series identifier.
OKABE_ITO = ["#E69F00", "#56B4E9", "#009E73", "#0072B2", "#D55E00", "#CC79A7", "#F0E442", "#000000"]
MARKERS = ["o", "s", "^", "D", "v", "P", "X", "<"]
DASHES = ["-", "--", "-.", ":", (0, (5, 2)), (0, (2, 1)), (0, (7, 2)), (0, (1, 1))]
HATCHES = ["", "//", "\\\\", "xx", "..", "++", "--", "oo"]
NULL_TOKENS = {"", "null", "none", "na", "n/a", "nan", "not reported", "未报告", "缺失"}


# ---------------------------------------------------------------------------
# Data and field types
# ---------------------------------------------------------------------------

def _missing(value) -> bool:
    return value is None or str(value).strip().casefold() in NULL_TOKENS


def load_table(path: Path) -> dict:
    """Read UTF-8 CSV/TSV/JSON without silently dropping headers or row shape errors."""
    path = Path(path)
    raw = path.read_text(encoding="utf-8-sig")
    if path.suffix.lower() == ".json":
        data = json.loads(raw)
        rows = data if isinstance(data, list) else data.get("rows", []) if isinstance(data, dict) else None
        if not isinstance(rows, list) or any(not isinstance(r, dict) for r in rows):
            raise ValueError("JSON table must be a list of row objects or an object with rows[]")
        columns = []
        for row in rows:
            for key in row:
                if key not in columns:
                    columns.append(key)
    else:
        lines = raw.splitlines()
        delim = "\t" if lines and lines[0].count("\t") > lines[0].count(",") else ","
        reader = csv.DictReader(io.StringIO(raw), delimiter=delim)
        columns = list(reader.fieldnames or [])
        if len(columns) != len(set(columns)):
            raise ValueError("duplicate column names would make the data-to-mark mapping ambiguous")
        rows = list(reader)
        if any(None in row for row in rows):
            raise ValueError("a row has more cells than the header")
    return {"columns": columns, "rows": rows, "n": len(rows)}


def _as_float(value):
    if _missing(value):
        return None
    try:
        number = float(str(value).strip())
        return number if number == number and abs(number) != float("inf") else None
    except (TypeError, ValueError):
        return None


def numeric_column(table: dict, name: str) -> list[float | None]:
    return [_as_float(row.get(name)) for row in table["rows"]]


def is_numeric(table: dict, name: str, *, ignore_nonpositive: bool = False) -> bool:
    values = numeric_column(table, name)
    present = [v for v in values if v is not None]
    declared = sum(1 for row in table["rows"] if not _missing(row.get(name)))
    if ignore_nonpositive:
        present = [v for v in present if v > 0]
        declared = sum(1 for row in table["rows"] if _as_float(row.get(name)) is not None
                       and (not ignore_nonpositive or _as_float(row.get(name)) > 0))
    return bool(present) and len(present) == declared


_DATE_SUFFIXES = {"/%Y", "/%y", "/%m", "/%d", "/%H", "/%M", "/%S", "/%j", "/%U", "/%W"}
_DATE_TOKENS = ("date", "time", "timestamp", "datetime", "日期", "时间", "年份", "年", "月", "日")


def _parse_datetime(value) -> datetime | None:
    """Parse ISO dates and common journal date formats without treating bare years as dates."""
    if _missing(value) or isinstance(value, bool):
        return None
    if isinstance(value, datetime):
        return value
    text = str(value).strip()
    if re.fullmatch(r"[+-]?\d{4}(?:\.0+)?", text):
        return None  # A bare year is a quantitative/ordinal field, not an ISO datetime.
    iso = text[:-1] + "+00:00" if text.endswith(("Z", "z")) else text
    try:
        return datetime.fromisoformat(iso)
    except ValueError:
        pass
    for fmt in ("%Y/%m/%d", "%Y/%m/%d %H:%M:%S", "%Y/%m/%d %H:%M",
                "%Y-%m-%d %H:%M:%S", "%d/%m/%Y", "%m/%d/%Y", "%d-%b-%Y", "%Y%m%d"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def _temporal_column(table: dict, name: str) -> bool:
    present = [row.get(name) for row in table["rows"] if not _missing(row.get(name))]
    if not present or not (_temporal_column_uncached(table, name)):
        return False
    if all(_parse_datetime(value) is not None for value in present):
        return True
    # A time-like *name* alone is not proof. Year/month numbers remain numeric and
    # can be plotted honestly on a numerical trend axis.
    return any(token in name.casefold() for token in _DATE_TOKENS) and not is_numeric(table, name)


def _temporal_column_uncached(table: dict, name: str) -> bool:
    values = [str(row.get(name, "")).strip() for row in table["rows"] if not _missing(row.get(name))]
    if not values:
        return False
    if any(token in name.casefold() for token in _DATE_TOKENS):
        return True
    sample = values[:100]
    parsed = sum(_parse_datetime(value) is not None for value in sample)
    return parsed >= max(1, int(0.8 * len(sample)))


def _datetime_value(value) -> float | None:
    parsed = _parse_datetime(value)
    if parsed is None:
        return None
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
    return matplotlib.dates.date2num(parsed)


def is_temporal_value_column(table: dict, name: str) -> bool:
    present = [row.get(name) for row in table["rows"] if not _missing(row.get(name))]
    return bool(present) and all(_parse_datetime(value) is not None for value in present)


def temporal_column(table: dict, name: str) -> list[float | None]:
    return [_datetime_value(row.get(name)) for row in table["rows"]]


def infer_field_types(table: dict) -> dict:
    """Return Vega-Lite-like nominal/ordinal/quantitative/temporal types with evidence."""
    result = {}
    for column in table.get("columns", []):
        raw = [row.get(column) for row in table["rows"] if not _missing(row.get(column))]
        distinct = {str(value) for value in raw}
        if _temporal_column(table, column):
            kind, reason = "temporal", "all present values parse as calendar datetimes (bare years remain numeric)"
        elif is_numeric(table, column):
            name = column.casefold()
            categorical_hint = any(token in name for token in ("id", "index", "code", "class", "category", "group", "type", "label", "species", "编号", "标识", "编码", "类别", "分组", "处理"))
            if categorical_hint and len(distinct) <= 20:
                kind, reason = "ordinal", "numeric codes with a categorical field name"
            else:
                kind, reason = "quantitative", "all non-missing values parse as finite numbers"
        elif len(distinct) <= 2:
            kind, reason = "nominal", "two-level categorical values"
        else:
            kind, reason = "nominal", "non-numeric categorical values"
        result[column] = {
            "type": kind,
            "reason": reason,
            "non_null": len(raw),
            "missing": table["n"] - len(raw),
            "distinct": len(distinct),
        }
    return result


def recommend_encoding(table: dict, question: str = "") -> dict:
    """Choose a chart from field types and the analytical purpose, never from values alone."""
    fields = infer_field_types(table)
    quantitative = [c for c, meta in fields.items() if meta["type"] == "quantitative"]
    temporal = [c for c, meta in fields.items() if meta["type"] == "temporal"]
    categorical = [c for c, meta in fields.items() if meta["type"] in ("nominal", "ordinal")]
    identifier_names = {"id", "index", "code", "编号", "标识", "编码"}
    identifiers = {c for c in categorical if any(token in c.casefold() for token in identifier_names)}
    semantic_categories = [c for c in categorical if c not in identifiers] or categorical
    q = (question or "").casefold()
    wants = lambda *words: any(word in q for word in words)

    nontemporal_question = wants("correl", "relationship", "scatter", "相关", "关系", "散点") and not wants(
        "over time", "trend", "时间", "趋势")
    if temporal and quantitative and not nontemporal_question:
        kind, x, y = "line", temporal[0], quantitative[0]
        reason = "a temporal field and a quantitative measure require an ordered trend"
    elif wants("heatmap", "matrix", "热图", "矩阵") and len(categorical) >= 2 and quantitative:
        # Prefer axes that actually form a grid. An auxiliary category with one
        # observation per row would fragment the matrix into singleton cells.
        counts = {c: {str(row.get(c)) for row in table["rows"]} for c in categorical}
        pairs = [(a, b) for a in semantic_categories for b in semantic_categories if a != b
                 and len(counts[a]) <= 12 and len(counts[b]) <= 12]
        if pairs:
            x, y = min(pairs, key=lambda pair: len(counts[pair[0]]) * len(counts[pair[1]]))
            kind = "heatmap"
        else:
            kind, x, y = "box", semantic_categories[0], quantitative[0]
        reason = "two categorical grid fields and one quantitative value support a matrix; auxiliary identifiers are not grid axes"
    elif categorical and quantitative and wants("distribut", "box", "分布", "箱线"):
        kind, x, y = "box", semantic_categories[0], quantitative[0]
        reason = "grouped raw observations should show their distribution, not only means"
    elif wants("distribut", "histogram", "分布", "直方") and quantitative:
        kind, x, y = "histogram", quantitative[0], None
        reason = "the question asks for the distribution of a quantitative field"
    elif wants("correl", "relationship", "scatter", "相关", "关系", "散点") and len(quantitative) >= 2:
        x, y = quantitative[0], quantitative[1]
        if temporal and (wants("over time", "trend", "趋势") or
                         x == temporal[0] or y == temporal[0]):
            kind, x, y = "line", temporal[0], next((c for c in quantitative if c not in temporal), quantitative[0])
            reason = "the question is temporal; an ordered line preserves trend instead of pairing two unrelated measures"
        else:
            kind = "scatter"
            reason = "two quantitative fields preserve paired observations in a scatter plot"
    elif categorical and quantitative:
        # Repeated observations are distributions; one value per category is a comparison.
        counts = {}
        for row in table["rows"]:
            counts[row.get(semantic_categories[0])] = counts.get(row.get(semantic_categories[0]), 0) + 1
        kind = "box" if counts and max(counts.values()) > 1 else "bar"
        x, y = semantic_categories[0], quantitative[0]
        reason = ("repeated observations per category favour a box plot" if kind == "box"
                  else "one quantitative value per category supports a length-encoded comparison")
    elif len(quantitative) >= 2:
        if wants("trend", "over time", "时间", "趋势"):
            time_quant = [c for c in quantitative if any(t in c.casefold() for t in ("year", "day", "month", "time", "年", "天", "月"))]
            if time_quant:
                kind, x, y = "line", time_quant[0], next((c for c in quantitative if c != time_quant[0]), quantitative[0])
                reason = "a time-like numeric x field and an explicit trend question require an ordered line"
            else:
                kind, x, y = "scatter", quantitative[0], quantitative[1]
                reason = "no temporal field can be identified; retain two measures rather than inventing time order"
        else:
            kind, x, y = "scatter", quantitative[0], quantitative[1]
            reason = "with no categorical axis, two quantitative fields retain the most information"
    elif quantitative:
        kind, x, y = "histogram", quantitative[0], None
        reason = "a single quantitative field is best summarised by an explicit-bin distribution"
    else:
        raise ValueError("no quantitative field is available for a supported scientific chart")

    encoding = {"x": x}
    if y is not None:
        encoding["y"] = y
    if kind == "heatmap":
        encoding["value"] = quantitative[0]
    group = None
    if kind in ("bar", "box", "histogram") and len(categorical) > 1:
        candidate = next((c for c in semantic_categories if c != x), None)
        if candidate and fields[candidate]["distinct"] <= 8:
            group = candidate
    elif kind in ("line", "scatter") and categorical:
        # Auxiliary IDs, visit numbers or labels are not series. Prefer an actual
        # treatment/group field and require repeated observations per series.
        candidates = sorted([c for c in categorical if c not in identifiers], key=lambda c: (
            any(t in c.casefold() for t in ("visit", "编号", "标识", "编码")),
            not any(t in c.casefold() for t in ("group", "treatment", "condition", "species", "genotype", "分组", "处理")),
            fields[c]["distinct"]))
        if not candidates:
            candidates = categorical
        candidate = next((c for c in candidates if fields[c]["distinct"] <= 8 and c != x
                          and len({str(row.get(c)) for row in table["rows"]}) > 1), None)
        if candidate:
            counts = {}
            for row in table["rows"]:
                counts[str(row.get(candidate))] = counts.get(str(row.get(candidate)), 0) + 1
            if max(counts.values()) > 1:
                group = candidate
    if group:
        encoding["group"] = group
    return {
        "kind": kind,
        "encoding": encoding,
        "field_types": fields,
        "selection_reason": reason,
        "rejected_alternatives": {
            "pie": "angle and area impede accurate comparison",
            "dual_axis": "separate scales invite spurious magnitude comparisons; facet or normalise explicitly",
            "bar_for_repeated_observations": "raw distributions would be hidden",
        },
    }


def auto_spec(table: dict, question: str = "", overrides: dict | None = None, units: dict | None = None) -> dict:
    recommendation = recommend_encoding(table, question)
    recommendation["encoding"].update({k: v for k, v in (overrides or {}).items() if v})
    kind = (overrides or {}).get("kind") or recommendation["kind"]
    enc = recommendation["encoding"]
    if kind == "histogram":
        enc.pop("y", None)
        enc.pop("value", None)
    elif kind != "heatmap":
        enc.pop("value", None)
    units = units or {}
    spec = {
        "kind": kind,
        "title": (question or "Scientific data visualization").strip()[:180],
        "caption": "Generated from the declared source table; missing values are not coerced to zero.",
        "x_label": enc.get("x"),
        "y_label": enc.get("y") or ("Count" if kind == "histogram" else enc.get("y")),
        "x_unit": units.get(enc.get("x")),
        "y_unit": units.get(enc.get("y")),
        "value_label": enc.get("value"),
        "value_unit": units.get(enc.get("value")),
        "legend": bool(enc.get("group")),
        "panel": "a",
        "encoding": enc,
        "field_types": recommendation["field_types"],
        "_recommendation": {
            "question": question,
            "reason": recommendation["selection_reason"],
            "rejected_alternatives": recommendation["rejected_alternatives"],
            "automatic": True,
        },
    }
    if kind == "histogram":
        spec["bins"] = 10
    return {k: v for k, v in spec.items() if v is not None}


def chart_label_text(spec: dict, table: dict, plan: dict | None) -> str:
    enc = (plan or {}).get("encoding") or {}
    parts = [str(spec.get(k) or "") for k in
             ("title", "caption", "x_label", "y_label", "x_unit", "y_unit", "value_label", "value_unit", "errorbar_meaning", "legend_title")]
    cols = [enc.get("x"), enc.get("group")]
    if (plan or {}).get("kind") == "heatmap":
        cols.append(enc.get("y"))
    seen = []
    for col in cols:
        if not col or col not in table.get("columns", []):
            continue
        for row in table.get("rows", []):
            value = str(row.get(col, ""))
            if value not in seen:
                seen.append(value)
    return "".join(parts) + "".join(seen)


# ---------------------------------------------------------------------------
# Encoding validation
# ---------------------------------------------------------------------------

def plan_encoding(spec: dict, table: dict) -> dict:
    problems = []
    kind = spec.get("kind")
    if kind not in CHART_KINDS:
        return {"ok": False, "plan": None, "problems": [{
            "rule": "encoding.unknown_chart_kind", "kind": kind, "allowed": sorted(CHART_KINDS)}]}
    if not table.get("rows"):
        return {"ok": False, "plan": None, "problems": [{
            "rule": "data.no_rows", "message": "the table has no data rows, so there is nothing to draw"}]}

    enc = spec.get("encoding") if "encoding" in spec else {}
    if not isinstance(enc, dict):
        return {"ok": False, "plan": None, "problems": [{
            "rule": "input.encoding_not_object", "message": "encoding must be an object of channel-to-column mappings"}]}
    if any(key in spec for key in ("y2", "secondary_y", "right_y", "twinx")) or any(key in enc for key in ("y2", "secondary_y")):
        problems.append({"rule": "encoding.dual_axis_unsupported",
                         "message": "a second quantitative axis can imply spurious magnitudes; facet or explicitly normalise instead"})
    for channel in enc:
        if channel not in SUPPORTED_CHANNELS:
            problems.append({"rule": "encoding.unsupported_channel", "channel": channel,
                             "supported": sorted(SUPPORTED_CHANNELS)})
    for channel in REQUIRED[kind]:
        if not enc.get(channel):
            problems.append({"rule": "encoding.required_channel_unmapped", "channel": channel,
                             "chart_kind": kind, "message": f"a {kind} chart must map '{channel}'"})

    numeric_channels = {"value", "x_err", "y_err"}
    if kind == "histogram":
        numeric_channels.add("x")
    elif kind != "heatmap":
        numeric_channels.add("y")
    if kind in ("line", "scatter"):
        if not (kind == "line" and enc.get("x") and is_temporal_value_column(table, enc["x"])):
            numeric_channels.add("x")
        else:
            spec.setdefault("_x_type", "temporal")
    for channel, column in enc.items():
        if not column or channel not in SUPPORTED_CHANNELS:
            continue
        if not isinstance(column, str) or column not in table["columns"]:
            problems.append({"rule": "encoding.column_missing", "channel": channel, "column": column,
                             "available": table["columns"]})
        elif channel in numeric_channels and not is_numeric(table, column):
            problems.append({"rule": "encoding.not_numeric", "channel": channel, "column": column,
                             "message": f"'{column}' has non-numeric, non-missing values"})
    if kind == "heatmap" and enc.get("group"):
        problems.append({"rule": "encoding.unsupported_channel_for_kind", "channel": "group", "chart_kind": kind})
    if kind != "heatmap" and enc.get("value"):
        problems.append({"rule": "encoding.unsupported_channel_for_kind", "channel": "value", "chart_kind": kind})
    if kind == "histogram" and enc.get("y"):
        problems.append({"rule": "encoding.unsupported_channel_for_kind", "channel": "y", "chart_kind": kind})
    for channel in ("x_err", "y_err"):
        column = enc.get(channel)
        if column in table["columns"]:
            invalid = [i for i, row in enumerate(table["rows"])
                       if _as_float(row.get(column)) is not None and _as_float(row.get(column)) < 0]
            if invalid:
                problems.append({"rule": "encoding.invalid_errorbar", "channel": channel, "column": column,
                                 "message": "uncertainty lengths must be non-negative", "rows": invalid[:50]})
    if kind == "line" and enc.get("x") and is_temporal_value_column(table, enc["x"]):
        spec.setdefault("_x_type", "temporal")
    if kind in ("line", "scatter", "bar") and not str(spec.get("y_scale") or "").strip():
        # Large positive values commonly denote copies/abundance. Do not impose
        # a transformation silently: expose it in the resolved spec and audit.
        for channel in (("y",) if kind == "bar" else ("x", "y")):
            column = enc.get(channel)
            if column and channel in numeric_channels and column in table["columns"]:
                vals = [v for v in numeric_column(table, column) if v is not None and v > 0]
                if len(vals) >= 3 and max(vals) / min(vals) >= 100:
                    spec.setdefault("y_scale", "log")
                    spec["_log_auto"] = True
                    break
    if kind not in ("line", "scatter") and enc.get("x_err"):
        problems.append({"rule": "encoding.unsupported_channel_for_kind", "channel": "x_err", "chart_kind": kind})
    if kind in ("box", "heatmap", "histogram") and enc.get("y_err"):
        problems.append({"rule": "encoding.unsupported_channel_for_kind", "channel": "y_err", "chart_kind": kind})

    # Ambiguous duplicate cells/bars would otherwise be overplotted and silently lost.
    if kind in ("bar", "heatmap") and not problems:
        keys = []
        for index, row in enumerate(table["rows"]):
            key = [str(row.get(enc.get("x")))]
            if kind == "heatmap":
                key.append(str(row.get(enc.get("y"))))
            if enc.get("group"):
                key.append(str(row.get(enc.get("group"))))
            keys.append((tuple(key), index))
        seen = {}
        for key, index in keys:
            seen.setdefault(key, []).append(index)
        duplicates = {key: rows for key, rows in seen.items() if len(rows) > 1}
        if duplicates:
            problems.append({"rule": "data.duplicate_marks", "chart_kind": kind,
                             "message": "duplicate category/series keys would overlap; aggregate explicitly or choose box/scatter",
                             "examples": [{"key": key, "rows": rows}
                                          for key, rows in list(duplicates.items())[:10]]})
    return {"ok": not problems, "problems": problems,
            "plan": None if problems else {"kind": kind, "encoding": enc,
                                           "n": table["n"], "columns": table["columns"]}}


# ---------------------------------------------------------------------------
# Render
# ---------------------------------------------------------------------------

def _geometry(spec: dict) -> tuple[tuple[float, float], int]:
    figsize = (4.2, 3.2)
    value = spec.get("figsize")
    if isinstance(value, (list, tuple)) and len(value) == 2:
        try:
            candidate = (float(value[0]), float(value[1]))
            if all(1.5 <= v <= 30 for v in candidate):
                figsize = candidate
        except (TypeError, ValueError):
            pass
    export = spec.get("export") or {}
    if isinstance(export, dict) and export.get("width_mm") is not None:
        try:
            width_in = float(export["width_mm"]) / 25.4
            if 1.5 <= width_in <= 30:
                figsize = (width_in, figsize[1])
        except (TypeError, ValueError):
            pass
    try:
        dpi = int(spec.get("dpi", 300))
        if dpi <= 0 or dpi > 1200:
            dpi = 300
    except (TypeError, ValueError):
        dpi = 300
    return figsize, dpi


def _caption(spec: dict, table: dict) -> str:
    parts = []
    if str(spec.get("caption") or "").strip():
        parts.append(str(spec["caption"]).strip())
    if spec.get("caption_n") is not None:
        parts.append(f"Declared sample size n = {spec['caption_n']}")
    else:
        parts.append(f"Source rows = {table['n']} (not assumed to be independent n)")
    if (spec.get("encoding") or {}).get("y_err") or (spec.get("encoding") or {}).get("x_err"):
        parts.append(f"Uncertainty = {spec.get('errorbar_meaning') or 'UNDEFINED'}")
    return " | ".join(parts)


def _svg_description(path: Path, title: str, description: str) -> None:
    """Embed a real SVG title/description and ARIA label, not just a JSON claim."""
    text = path.read_text(encoding="utf-8")
    match = re.search(r"<svg\b[^>]*>", text, flags=re.S)
    if not match:
        return
    opening = match.group(0)
    if "role=" not in opening:
        opening = opening[:-1] + ' role="img">'
    accessible = f"<title>{escape(title)}</title><desc>{escape(description)}</desc>"
    text = text[:match.start()] + opening + accessible + text[match.end():]
    path.write_text(text, encoding="utf-8")


def _apply_value_axis(ax, scale: str) -> None:
    if scale in ("log", "symlog", "logit"):
        ax.set_yscale(scale)
    elif scale in ("linear", ""):
        ax.set_yscale("linear")


def render_chart(spec: dict, table: dict, plan: dict, out_stem: Path,
                 dpi: int = 300, fonttype: str = "none") -> dict:
    matplotlib.rcParams["svg.fonttype"] = fonttype
    matplotlib.rcParams["svg.hashsalt"] = "chartguard-v2"
    enc, kind, rows = plan["encoding"], plan["kind"], table["rows"]
    temporal_x = spec.get("_x_type") == "temporal"
    field_types = spec.get("field_types") or infer_field_types(table)
    font = FS.resolve(chart_label_text(spec, table, plan))
    if font.family and font.family != "<none>":
        matplotlib.rcParams["font.family"] = "sans-serif"
        matplotlib.rcParams["font.sans-serif"] = [font.family, "DejaVu Sans"]
    figsize, dpi = _geometry(spec)
    fig, ax = plt.subplots(figsize=figsize)
    mark_rows = []
    aggregates = []
    histogram_evidence = None

    groups = [None]
    if enc.get("group"):
        groups = []
        for row in rows:
            value = row.get(enc["group"])
            if value not in groups:
                groups.append(value)
    categories = []
    if kind in ("bar", "box"):
        for row in rows:
            value = str(row.get(enc["x"]))
            if value not in categories:
                categories.append(value)

    if kind in ("bar", "box"):
        lookup = {}
        for index, row in enumerate(rows):
            group = row.get(enc["group"]) if enc.get("group") else None
            lookup[(group, str(row.get(enc["x"])))] = index
        # A constant group is redundant. Drawing it creates a one-entry legend and
        # can falsely imply multiple series; omit it without changing any values.
        group_n = len(groups)
        width = 0.82 / max(1, group_n)
        labelled = set()
        for gi, group in enumerate(groups):
            colour = OKABE_ITO[gi % len(OKABE_ITO)]
            for ci, category in enumerate(categories):
                if kind == "bar":
                    index = lookup.get((group, category))
                    if index is None:
                        continue
                    row = rows[index]
                    y = _as_float(row.get(enc["y"]))
                    error = _as_float(row.get(enc["y_err"])) if enc.get("y_err") else None
                    position = ci + (gi - (group_n - 1) / 2) * width
                    series_label = str(group) if group is not None and group not in labelled else None
                    container = ax.bar([position], [np.nan if y is None else y], width=width * 0.94,
                                       color=colour, edgecolor="#222222", linewidth=0.45,
                                       hatch=HATCHES[gi % len(HATCHES)] if group_n > 1 else "",
                                       label=series_label,
                                       yerr=[np.nan if error is None else error] if enc.get("y_err") else None,
                                       capsize=3 if enc.get("y_err") else 0)
                    if series_label is not None:
                        labelled.add(group)
                    patch = container.patches[0]
                    rendered = {"x": float(patch.get_x() + patch.get_width() / 2),
                                "y": float(patch.get_height()), "width": float(patch.get_width())}
                    if enc.get("y_err") and error is not None and np.isfinite(error):
                        if ax.get_yscale() in ("linear", "log"):
                            expected = (y + error) if y is not None else None
                            actual = None
                            for candidate in ax.containers:
                                collections = getattr(candidate, "lines", ())
                                for item in collections:
                                    collection = item[0] if isinstance(item, tuple) and item and hasattr(item[0], "get_segments") else item
                                    if not hasattr(collection, "get_segments"):
                                        continue
                                    for segment in collection.get_segments():
                                        if np.asarray(segment).size and abs(float(np.mean(segment[:, 0])) - rendered["x"]) < 1e-8:
                                            actual = float(segment[-1, 1])
                                            break
                                if actual is not None:
                                    break
                        else:
                            expected = patch.get_height() * 10 ** error if y is not None and error is not None else None
                            actual = None  # Artist transforms are pixel space on log axes; the data interval is audited.
                        rendered["y_err_upper_data"] = expected
                        rendered["y_err_upper_artist"] = actual
                        rendered["y_err_artist"] = "read" if actual is not None else "data_interval"
                    mark_rows.append({
                        "mark": f"bar{len(mark_rows)}", "row": index, "x": category, "y": y,
                        "series": None if group is None else str(group), "y_err": error,
                        "rendered": rendered})
                else:
                    indices = [i for i, row in enumerate(rows)
                               if str(row.get(enc["x"])) == category
                               and (not enc.get("group") or row.get(enc["group"]) == group)]
                    values = [(i, _as_float(rows[i].get(enc["y"]))) for i in indices]
                    valid = [(i, value) for i, value in values if value is not None]
                    if not valid:
                        continue
                    position = ci + (gi - (group_n - 1) / 2) * width
                    ax.boxplot([value for _, value in valid], positions=[position], widths=width * 0.72,
                               patch_artist=True, showfliers=True,
                               boxprops=dict(facecolor=colour, edgecolor="#222222", alpha=0.55,
                                             hatch=HATCHES[gi % len(HATCHES)] if group_n > 1 else ""),
                               medianprops=dict(color="#111111", linewidth=1.3),
                               whiskerprops=dict(color="#444444"), capprops=dict(color="#444444"))
                    offsets = np.linspace(-width * 0.22, width * 0.22, len(valid)) if len(valid) > 1 else [0.0]
                    series_label = str(group) if group is not None and group not in labelled else None
                    collection = ax.scatter([position + offset for offset in offsets], [value for _, value in valid],
                                            s=12, marker=MARKERS[gi % len(MARKERS)], color=colour,
                                            edgecolors="#222222", linewidths=0.3, zorder=3,
                                            label=series_label)
                    if series_label is not None:
                        labelled.add(group)
                    for (index, value), offset, xy in zip(valid, offsets, collection.get_offsets()):
                        mark_rows.append({"mark": f"obs{len(mark_rows)}", "row": index, "x": category,
                                          "y": value, "series": None if group is None else str(group),
                                          "y_err": None,
                                          "rendered": {"x": float(position + offset), "y": float(xy[1])}})
        ax.set_xticks(range(len(categories)))
        ax.set_xticklabels(categories)

    elif kind in ("line", "scatter"):
        temporal_x = kind == "line" and is_temporal_value_column(table, enc.get("x") or "")
        for gi, group in enumerate(groups):
            indices = [i for i, row in enumerate(rows)
                       if not enc.get("group") or row.get(enc["group"]) == group]
            xvalues = (temporal_column(table, enc["x"]) if temporal_x
                       else numeric_column(table, enc["x"]))
            if kind == "line":
                indices.sort(key=lambda i: (xvalues[i] is None,
                                            xvalues[i] if xvalues[i] is not None else 0, i))
            xs = [xvalues[i] for i in indices]
            ys = [_as_float(rows[i].get(enc["y"])) for i in indices]
            xe = [_as_float(rows[i].get(enc["x_err"])) for i in indices] if enc.get("x_err") else None
            ye = [_as_float(rows[i].get(enc["y_err"])) for i in indices] if enc.get("y_err") else None
            xplot = [np.nan if value is None else value for value in xs]
            yplot = [np.nan if value is None else value for value in ys]
            colour = OKABE_ITO[gi % len(OKABE_ITO)]
            label = None if group is None else str(group)
            if kind == "line":
                artist = ax.plot(xplot, yplot, color=colour, label=label, linewidth=1.4,
                                 linestyle=DASHES[gi % len(DASHES)], marker=MARKERS[gi % len(MARKERS)],
                                 markersize=3.5, markeredgecolor="#222222", markeredgewidth=0.3)[0]
                xydata = artist.get_xydata()
                rendered = {i: {"x": float(xy[0]), "y": float(xy[1])}
                            for i, xy in zip(indices, xydata) if np.isfinite(xy[0]) and np.isfinite(xy[1])}
            else:
                valid_positions = [j for j, (x, y) in enumerate(zip(xs, ys)) if x is not None and y is not None]
                collection = ax.scatter([xs[j] for j in valid_positions], [ys[j] for j in valid_positions],
                                        color=colour, s=25, label=label, zorder=3,
                                        marker=MARKERS[gi % len(MARKERS)], edgecolors="#222222", linewidths=0.35)
                rendered = {indices[j]: {"x": float(xy[0]), "y": float(xy[1])}
                            for j, xy in zip(valid_positions, collection.get_offsets())}
            error_artists = None
            if xe or ye:
                error_artists = ax.errorbar(xplot, yplot,
                                           xerr=[np.nan if v is None else v for v in xe] if xe else None,
                                           yerr=[np.nan if v is None else v for v in ye] if ye else None,
                                           fmt="none", ecolor=colour, capsize=3, elinewidth=0.8)
            for j, (i, x, y) in enumerate(zip(indices, xs, ys)):
                item = {"mark": f"pt{i}", "row": i, "x": x, "y": y,
                        "series": label, "x_err": xe[j] if xe else None,
                        "y_err": ye[j] if ye else None,
                        "rendered": rendered.get(i)}
                if temporal_x:
                    item["source_x"] = rows[i].get(enc["x"])
                    item["x_unit"] = "matplotlib date" if spec.get("x_unit") else None
                if error_artists is not None and np.isfinite(xplot[j]) and np.isfinite(yplot[j]):
                    # ErrorbarContainer stores separate x and y LineCollections.
                    # Joining one collection would collapse y intervals to a point.
                    uncertainty = {}
                    if ax.get_yscale() in ("linear", "log"):
                        for axis_name, source_value, error_value, coordinate in (
                                ("y", y, ye[j] if ye else None, 1),
                                ("x", x, xe[j] if xe else None, 0)):
                            if source_value is None or error_value is None:
                                continue
                            def error_collections():
                                for error_item in error_artists[2]:
                                    collection = error_item[0] if isinstance(error_item, tuple) and error_item and hasattr(error_item[0], "get_segments") else error_item
                                    if hasattr(collection, "get_segments") and collection.get_segments():
                                        yield collection
                            candidates = list(error_collections())
                            if axis_name == "y":
                                candidates.reverse()  # matplotlib orders x-errors before y-errors
                            collection = candidates[0] if candidates else None
                            if collection is None:
                                continue
                            segments = collection.get_segments()
                            segment = next((segment for segment in segments
                                            if abs(float(np.mean(segment[:, coordinate])) - float(source_value)) < 1e-8), None)
                            if segment is None:
                                continue
                            lower, upper = float(np.min(segment[:, coordinate])), float(np.max(segment[:, coordinate]))
                            uncertainty.update({f"{axis_name}_lower_artist": lower, f"{axis_name}_upper_artist": upper,
                                                f"{axis_name}_lower_data": source_value - error_value,
                                                f"{axis_name}_upper_data": source_value + error_value,
                                                f"{axis_name}_artist": "data_readback"})
                    else:
                        collections = [item for item in error_artists[2] if hasattr(item, "get_segments")]
                        segments = collections[-1].get_segments() if collections else []
                        if j < len(segments):
                            uncertainty.update(y_lower_artist=float(np.min(segments[j][:, 1])),
                                               y_upper_artist=float(np.max(segments[j][:, 1])))
                        uncertainty.update(
                            y_lower_data=y - ye[j] if ye and ye[j] is not None else None,
                            y_upper_data=y + ye[j] if ye and ye[j] is not None else None,
                            y_artist="data_interval")
                    item["rendered_uncertainty"] = uncertainty
                mark_rows.append(item)

    elif kind == "heatmap":
        grid, indices = {}, {}
        for index, row in enumerate(rows):
            gx, gy = str(row.get(enc["x"])), str(row.get(enc["y"]))
            grid[(gy, gx)] = _as_float(row.get(enc["value"]))
            indices[(gy, gx)] = index
        xs_axis = list(dict.fromkeys(str(row.get(enc["x"])) for row in rows))
        ys_axis = list(dict.fromkeys(str(row.get(enc["y"])) for row in rows))
        matrix = np.array([[grid.get((y, x), np.nan) for x in xs_axis] for y in ys_axis], dtype=float)
        color_range = spec.get("color_range")
        vmin = vmax = None
        if isinstance(color_range, (list, tuple)) and len(color_range) == 2:
            try:
                vmin, vmax = float(color_range[0]), float(color_range[1])
            except (TypeError, ValueError):
                pass
        image = ax.imshow(matrix, aspect="auto", cmap="viridis", vmin=vmin, vmax=vmax)
        ax.set_xticks(range(len(xs_axis)))
        ax.set_xticklabels(xs_axis)
        ax.set_yticks(range(len(ys_axis)))
        ax.set_yticklabels(ys_axis)
        value_label = spec.get("value_label") or enc.get("value")
        if spec.get("value_unit"):
            value_label = f"{value_label} ({spec['value_unit']})"
        fig.colorbar(image, ax=ax, label=value_label)
        for yi, y in enumerate(ys_axis):
            for xi, x in enumerate(xs_axis):
                index = indices.get((y, x))
                if index is None:
                    continue
                value = grid[(y, x)]
                mark_rows.append({"mark": f"cell{index}", "row": index, "x": x, "y": y,
                                  "value": value, "series": None, "y_err": None,
                                  "rendered": {"grid_x": xi, "grid_y": yi,
                                               "value": float(image.get_array()[yi, xi])}})

    elif kind == "histogram":
        all_values = [_as_float(row.get(enc["x"])) for row in rows]
        finite = [value for value in all_values if value is not None]
        declared_edges = spec.get("bin_edges")
        if isinstance(declared_edges, list) and len(declared_edges) >= 2:
            edges = np.array([float(value) for value in declared_edges], dtype=float)
            if not np.all(np.isfinite(edges)) or not np.all(np.diff(edges) > 0):
                raise ValueError("bin_edges must be finite and strictly increasing")
        else:
            try:
                bins = int(spec.get("bins", 10))
                bins = min(100, max(1, bins))
            except (TypeError, ValueError):
                bins = 10
            edges = np.histogram_bin_edges(finite, bins=bins)
        histogram_artists = []
        histogram_series = []
        for gi, group in enumerate(groups):
            idx = [i for i, row in enumerate(rows) if not enc.get("group") or row.get(enc["group"]) == group]
            values = [all_values[i] for i in idx if all_values[i] is not None]
            counts, actual_edges = np.histogram(values, bins=edges)
            colour = OKABE_ITO[gi % len(OKABE_ITO)]
            label = None if group is None else str(group)
            counts_artist, edges_artist, patches = ax.hist(values, bins=actual_edges, histtype="step", linewidth=1.5,
                                    linestyle=DASHES[gi % len(DASHES)], color=colour, label=label)
            # The histogram Line2D carries the real drawn counts. Retain it so the
            # audit can compare source counts with artist vertices, not just JSON.
            histogram_artists.append(counts_artist)
            histogram_series.append(label)
            for bin_index, count in enumerate(counts):
                member_rows = [i for i in idx if all_values[i] is not None
                               and actual_edges[bin_index] <= all_values[i] < actual_edges[bin_index + 1]
                               or (bin_index == len(counts) - 1 and all_values[i] == actual_edges[-1])]
                aggregates.append({"series": label, "bin": bin_index,
                                   "left": float(actual_edges[bin_index]), "right": float(actual_edges[bin_index + 1]),
                                   "count": int(count), "rows": member_rows})
            for i in idx:
                value = all_values[i]
                bin_index = None
                if value is not None and actual_edges[0] <= value <= actual_edges[-1]:
                    bin_index = min(len(counts) - 1, int(np.searchsorted(actual_edges, value, side="right") - 1))
                mark_rows.append({"mark": f"obs{i}", "row": i, "x": value, "series": label,
                                  "bin": bin_index,
                                  "bin_left": None if bin_index is None else float(actual_edges[bin_index]),
                                  "bin_right": None if bin_index is None else float(actual_edges[bin_index + 1]),
                                  "rendered": None,
                                  "out_of_range": value is not None and bin_index is None})
        histogram_evidence = {"edges": [float(v) for v in actual_edges],
                              "artists": histogram_artists, "series": histogram_series}

    xlabel = spec.get("x_label") or enc.get("x") or ""
    ylabel = spec.get("y_label") or enc.get("y") or ("Count" if kind == "histogram" else "")
    ax.set_xlabel(xlabel + (f" ({spec['x_unit']})" if spec.get("x_unit") else ""))
    ax.set_ylabel(ylabel + (f" ({spec['y_unit']})" if spec.get("y_unit") else ""))
    if spec.get("title"):
        ax.set_title(str(spec["title"]), fontsize=10, wrap=True)
    legend_handles, legend_labels = ax.get_legend_handles_labels()
    if (len(groups) > 1 or spec.get("legend")) and legend_handles:
        ax.legend(frameon=False, fontsize=7, title=spec.get("legend_title") or enc.get("group"))
    if kind in ("line", "scatter", "box"):
        ax.grid(axis="y", color="#DDDDDD", linewidth=0.5, zorder=0)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)

    # Apply transformations before drawing captions, so error-bar artist readback
    # and clipping checks see the same scale as the final exported figure.
    ylim = spec.get("ylim")
    if isinstance(ylim, (list, tuple)) and len(ylim) == 2:
        try:
            ax.set_ylim(float(ylim[0]), float(ylim[1]))
        except (TypeError, ValueError):
            pass
    yscale = str(spec.get("y_scale") or "").strip().lower()
    if yscale in ("log", "symlog", "logit"):
        try:
            ax.set_yscale(yscale)
        except (ValueError, TypeError):
            pass
    if temporal_x:
        locator = matplotlib.dates.AutoDateLocator(minticks=3, maxticks=8)
        ax.xaxis.set_major_locator(locator)
        ax.xaxis.set_major_formatter(matplotlib.dates.ConciseDateFormatter(locator))

    caption = _caption(spec, table)
    wrap_chars = max(24, int(figsize[0] * 72 / (7 * 0.56)))
    caption_artist = None
    for _ in range(4):
        wrapped = textwrap.fill(caption, width=wrap_chars, break_long_words=True,
                                break_on_hyphens=False) if caption else ""
        lines = wrapped.count("\n") + 1 if wrapped else 0
        if wrapped and caption_artist is None:
            caption_artist = fig.text(0.01, 0.01, wrapped, fontsize=7, va="bottom", ha="left")
        elif caption_artist is not None:
            caption_artist.set_text(wrapped)
        fig.tight_layout(rect=(0, min(0.35, 0.045 * lines + 0.02) if lines else 0, 1, 1))
        fig.canvas.draw()
        if caption_artist is None:
            break
        caption_box = caption_artist.get_window_extent(fig.canvas.get_renderer())
        if caption_box.x1 <= fig.bbox.width - 2:
            break
        wrap_chars = max(16, int(wrap_chars * 0.72))
    overflow = []
    for name, artist in (("title", ax.title), ("xlabel", ax.xaxis.label),
                         ("ylabel", ax.yaxis.label), ("caption", caption_artist)):
        if artist is None or not artist.get_text():
            continue
        box = artist.get_window_extent(fig.canvas.get_renderer())
        if box.x0 < -1 or box.y0 < -1 or box.x1 > fig.bbox.width + 1 or box.y1 > fig.bbox.height + 1:
            overflow.append(name)

    out_stem = Path(out_stem)
    out_stem.parent.mkdir(parents=True, exist_ok=True)
    svg, png, pdf = out_stem.with_suffix(".svg"), out_stem.with_suffix(".png"), out_stem.with_suffix(".pdf")
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        fig.savefig(svg, format="svg", metadata={"Date": None})
        fig.savefig(png, format="png", dpi=dpi, metadata={"Software": None})
        fig.savefig(pdf, format="pdf", metadata={"CreationDate": None})
    export_warnings = sorted({str(item.message) for item in caught})
    font_warnings = [message for message in export_warnings if "glyph" in message.casefold()]
    description = str(spec.get("accessibility_description") or
                      f"{kind} chart; x={xlabel}; y={ylabel}; series={enc.get('group') or 'none'}; "
                      f"source rows={table['n']}; uncertainty={spec.get('errorbar_meaning') or 'none'}. {caption}")
    _svg_description(svg, str(spec.get("title") or f"{kind} chart"), description)
    (out_stem.parent / "caption.txt").write_text(caption + "\n", encoding="utf-8")
    return {"fig": fig, "ax": ax, "kind": kind, "mark_rows": mark_rows,
            "aggregates": aggregates, "groups": groups, "dpi": dpi,
            "svg": svg, "png": png, "pdf": pdf,
            "font": {"family": font.family, "path": font.path, "missing": list(font.missing)},
            "xlim": ax.get_xlim(), "ylim": ax.get_ylim(), "description": description,
            "layout_overflow": overflow, "export_warnings": export_warnings,
            "font_warnings": font_warnings, "temporal_x": temporal_x,
            "transforms": {"x": "matplotlib_date" if temporal_x else "linear", "y": ax.get_yscale()},
            "histogram_evidence": histogram_evidence}


# ---------------------------------------------------------------------------
# Audit actual artefacts and drawn geometry
# ---------------------------------------------------------------------------

def _png_dpi(path: Path):
    try:
        data = path.read_bytes()
        if not data.startswith(b"\x89PNG\r\n\x1a\n"):
            return None
        offset = 8
        while offset + 12 <= len(data):
            length = struct.unpack(">I", data[offset:offset + 4])[0]
            kind = data[offset + 4:offset + 8]
            if kind == b"pHYs" and length == 9:
                x, y, unit = struct.unpack(">IIB", data[offset + 8:offset + 17])
                if unit == 1:
                    return x * 0.0254, y * 0.0254
            offset += 12 + length
    except (OSError, struct.error):
        pass
    return None


def audit_chart(spec: dict, table: dict, plan: dict, built: dict) -> dict:
    findings = []

    def add(rule, severity, message, **extra):
        findings.append({"rule": rule, "severity": severity, "message": message, **extra})

    enc, kind, rows = plan["encoding"], plan["kind"], table["rows"]
    axes = (("x", "x_label", "x_unit"),) if kind == "histogram" else (("x", "x_label", "x_unit"), ("y", "y_label", "y_unit"))
    temporal_x = built.get("temporal_x", False)
    for axis_name, label_key, unit_key in axes:
        if not (spec.get(label_key) or enc.get(axis_name)):
            add("axis.x_label_missing" if axis_name == "x" else "axis.y_label_missing", "high",
                f"the {axis_name} axis carries no label")
        numeric_axis = is_numeric(table, enc[axis_name]) if enc.get(axis_name) else False
        if axis_name == "x" and temporal_x:
            numeric_axis = False  # Calendar dates use a date formatter, not a fabricated measurement unit.
        if enc.get(axis_name) and numeric_axis and not spec.get(unit_key):
            add("axis.x_unit_missing" if axis_name == "x" else "axis.y_unit_missing", "medium",
                f"the {axis_name} axis is numeric but declares no unit")
    if not str(spec.get("title") or "").strip():
        add("annotation.title_missing", "medium", "the chart has no rendered title")
    if kind == "heatmap" and enc.get("value") and not spec.get("value_unit"):
        add("color.unit_missing", "medium", "the numeric colour scale declares no unit")
    if table["n"] < 3:
        add("data.small_sample", "low", "fewer than three source rows limits distribution and uncertainty interpretation",
            rows=table["n"])

    if kind == "histogram":
        out_of_range = [m["row"] for m in built["mark_rows"] if m.get("out_of_range")]
        if out_of_range:
            add("histogram.out_of_range", "high",
                "observations outside declared bin_edges were excluded from every bin; counts do not cover the source",
                rows=out_of_range[:50], count=len(out_of_range),
                edges=(built.get("histogram_evidence") or {}).get("edges"))
        # Every source row belongs to at most one bin; missing and out-of-range
        # rows are accounted for separately rather than clamped at an edge.
        expected_rows = sorted(m["row"] for m in built["mark_rows"] if m.get("bin") is not None)
        counted_rows = sorted(i for a in built.get("aggregates", []) for i in a["rows"])
        if expected_rows != counted_rows:
            add("histogram.member_mismatch", "high", "histogram member rows disagree with the per-observation bin assignment",
                expected=expected_rows[:50], counted=counted_rows[:50])

    # Required numeric missingness is named; optional blank error cells remain legal.
    for channel in sorted(REQUIRED[kind]):
        column = enc.get(channel)
        if not column or column not in table["columns"]:
            continue
        numeric_required = (channel in ("x", "y") and kind in ("line", "scatter", "histogram")) or channel in ("y", "value")
        if numeric_required:
            missing = [i for i, row in enumerate(rows) if _missing(row.get(column))]
            if missing:
                add("data.missing_numeric", "medium",
                    "missing cells in a required numeric channel are left undrawn, never coerced to zero",
                    channel=channel, column=column, count=len(missing), rows=missing[:50])
    duplicates = len(rows) - len({json.dumps(row, ensure_ascii=False, sort_keys=True, default=str) for row in rows})
    if duplicates:
        add("data.duplicate_rows", "low", "identical source rows are retained and counted, not silently deduplicated",
            count=duplicates)

    if kind != "histogram" and kind != "heatmap":
        for index, row in enumerate(rows):
            y = _as_float(row.get(enc.get("y") or ""))
            if y is None:
                continue
            lo, hi = built["ylim"]
            check_lo = min(lo, 0.0) if kind == "bar" else lo
            if not (min(check_lo, hi) - 1e-9 <= y <= max(check_lo, hi) + 1e-9):
                add("axis.value_clipped", "high", "a data value falls outside the drawn axis range",
                    row=index, value=y, axis="y", axis_range=[check_lo, hi])
                break
    if kind in ("line", "scatter") and not temporal_x:
        for index, row in enumerate(rows):
            x = _as_float(row.get(enc.get("x") or ""))
            if x is None:
                continue
            lo, hi = built["xlim"]
            if not (min(lo, hi) - 1e-9 <= x <= max(lo, hi) + 1e-9):
                add("axis.value_clipped", "high", "an x value falls outside the drawn axis range",
                    row=index, value=x, axis="x", axis_range=[lo, hi])
                break

    if enc.get("group"):
        data_groups = {str(row.get(enc["group"])) for row in rows}
        drawn = {str(group) for group in built["groups"] if group is not None}
        if data_groups - drawn:
            add("series.missing_from_chart", "high", "groups present in the data were not drawn",
                missing=sorted(data_groups - drawn))
        legend = built["ax"].get_legend()
        if legend is None:
            add("legend.absent", "medium", "the chart has multiple groups but no legend")
        else:
            texts = [text.get_text() for text in legend.get_texts()]
            expected = [str(group) for group in built["groups"] if group is not None]
            if sorted(texts) != sorted(expected):
                add("legend.series_mismatch", "medium", "legend labels do not match the drawn series",
                    legend=texts, drawn=expected)
    if kind == "line" and not temporal_x:
        xgroups = {}
        for row in rows:
            xgroups.setdefault(str(row.get(enc.get("x"))), []).append(row)
        for xvalue, group_rows in xgroups.items():
            if len(group_rows) > 1:
                ys = {_as_float(r.get(enc["y"])) for r in group_rows}
                if len(ys) > 1:
                    add("encoding.ambiguous_line_x", "high",
                        "multiple values share one numeric x within a series; aggregate explicitly or use scatter",
                        x=xvalue, rows=len(group_rows), distinct_y=len(ys))
                    break
    for channel in ("x_err", "y_err"):
        if enc.get(channel) and not any(mark.get(channel) is not None for mark in built["mark_rows"]):
            add("error.column_not_drawn", "high", f"the {channel} channel has no rendered uncertainty", channel=channel)
        if enc.get(channel) and not str(spec.get("errorbar_meaning") or "").strip():
            add("annotation.errorbar_meaning_missing", "medium", "uncertainty is drawn without SD/SEM/CI/range semantics",
                channel=channel)

    untraced = [mark for mark in built["mark_rows"] if "row" not in mark]
    if untraced:
        add("traceability.missing", "high", "marks exist without a source row index", count=len(untraced))
    if len(built["mark_rows"]) < len(rows):
        add("traceability.row_coverage", "medium", "fewer mark records than source rows",
            rows=len(rows), marks=len(built["mark_rows"]))

    # Reconcile actual artist geometry, including dodged bar centres and values.
    for mark in built["mark_rows"]:
        if kind == "histogram":
            continue
        if kind in ("line", "scatter") and mark.get("rendered_uncertainty"):
            uncertainty = mark["rendered_uncertainty"]
            if uncertainty.get("y_artist") == "data_readback" and mark.get("y") is not None:
                for key, expected_key in (("y_lower_artist", "y_lower_data"), ("y_upper_artist", "y_upper_data")):
                    expected = uncertainty.get(expected_key)
                    actual = uncertainty.get(key)
                    if expected is not None and actual is not None and abs(float(expected) - float(actual)) > 1e-8 * max(1, abs(float(expected))):
                        add("encoding.errorbar_mismatch", "high", "rendered uncertainty geometry disagrees with the source error column",
                            row=mark.get("row"), channel="y_err", expected=expected, drawn=actual)
            if uncertainty.get("x_artist") == "data_readback" and mark.get("x") is not None:
                for key, expected_key in (("x_lower_artist", "x_lower_data"), ("x_upper_artist", "x_upper_data")):
                    expected = uncertainty.get(expected_key)
                    actual = uncertainty.get(key)
                    if expected is not None and actual is not None and abs(float(expected) - float(actual)) > 1e-8 * max(1, abs(float(expected))):
                        add("encoding.errorbar_mismatch", "high", "rendered uncertainty geometry disagrees with the source error column",
                            row=mark.get("row"), channel="x_err", expected=expected, drawn=actual)
        if kind == "bar" and (mark.get("rendered") or {}).get("y_err_artist") == "read":
            actual = (mark.get("rendered") or {}).get("y_err_upper_artist")
            expected = (mark.get("rendered") or {}).get("y_err_upper_data")
            if actual is not None and expected is not None and abs(float(actual) - float(expected)) > 1e-8 * max(1, abs(float(expected))):
                add("encoding.errorbar_mismatch", "high", "rendered bar uncertainty disagrees with the source error column",
                    row=mark.get("row"), channel="y_err", expected=expected, drawn=actual)
        rendered = mark.get("rendered")
        if rendered is None:
            if mark.get("y") is not None or (kind == "heatmap" and mark.get("value") is not None):
                add("encoding.drawn_value_mismatch", "high", "a non-missing source value has no rendered geometry",
                    row=mark.get("row"), mark=mark.get("mark"))
            continue
        comparisons = [("y", "y")]
        if kind == "heatmap":
            comparisons = [("value", "value")]
        elif kind in ("line", "scatter") and mark.get("x") is not None:
            comparisons.append(("x", "x"))
        for source_key, rendered_key in comparisons:
            source_value = mark.get(source_key)
            drawn_value = rendered.get(rendered_key)
            if source_value is None or drawn_value is None:
                continue
            try:
                if abs(float(source_value) - float(drawn_value)) > 1e-8 * max(1.0, abs(float(source_value))):
                    add("encoding.drawn_value_mismatch", "high", "rendered geometry disagrees with the source value",
                        row=mark.get("row"), mark=mark.get("mark"), channel=source_key,
                        expected=source_value, drawn=drawn_value)
                    break
            except (TypeError, ValueError):
                pass

    cap_n = spec.get("caption_n")
    if cap_n is not None:
        n_col = next((c for c in table["columns"] if c.strip().lower() in ("n", "sample_size", "samples", "n_obs")), None)
        try:
            cap_i = int(cap_n)
        except (TypeError, ValueError):
            cap_i = None
        if cap_i is None:
            add("caption.n_mismatch", "high", "the declared sample size is not numeric", caption_n=repr(cap_n))
        else:
            if n_col:
                values = [v for v in numeric_column(table, n_col) if v is not None]
                ok = cap_i in {int(v) for v in values} or cap_i == int(sum(values))
                detail = {"caption_n": cap_i, "n_column": n_col,
                          "distinct_n": sorted({int(v) for v in values}), "n_total": int(sum(values))}
            else:
                ok = cap_i == table["n"]
                detail = {"caption_n": cap_i, "table_rows": table["n"]}
            if not ok:
                add("caption.n_mismatch", "high", "the caption sample size is unsupported by the source", **detail)

    for annotation in spec.get("significance") or []:
        if not isinstance(annotation, dict):
            continue
        a, b = (annotation.get("between") or [None, None])[:2]
        present = {str(row.get(enc.get("group"))) for row in rows} if enc.get("group") else set()
        if enc.get("group") and not {str(a), str(b)} <= present:
            add("annotation.unknown_comparison", "high", "a significance comparison names absent groups",
                between=[a, b], groups=sorted(present))

    for artifact, minimum in ((built["svg"], 500), (built["png"], 1000), (built["pdf"], 500)):
        try:
            if artifact.stat().st_size < minimum:
                add("export.empty_artifact", "high", "an exported artefact is absent or unexpectedly empty",
                    path=str(artifact), minimum_bytes=minimum)
        except OSError:
            add("export.empty_artifact", "high", "an exported artefact cannot be read", path=str(artifact))
    svg_text = built["svg"].read_text(encoding="utf-8", errors="replace")
    if "<text" not in svg_text:
        add("export.no_live_text", "high", "the SVG labels are outlines rather than editable text")
    if "<desc>" not in svg_text or "<title>" not in svg_text:
        add("export.accessibility_description_missing", "medium", "the SVG lacks an embedded title/description")
    if not built["pdf"].read_bytes().startswith(b"%PDF"):
        add("export.pdf_invalid", "high", "the PDF export is invalid")
    if built["dpi"] < 300:
        add("export.low_dpi", "medium", f"raster preview at {built['dpi']} dpi; 300+ expected")
    physical = _png_dpi(built["png"])
    if physical and min(physical) < 299:
        add("export.png_dpi_mismatch", "medium", "the PNG pHYs chunk declares less than 300 dpi",
            png_dpi=[round(value, 2) for value in physical])
    export = spec.get("export") or {}
    if isinstance(export, dict) and export.get("width_mm") is not None:
        try:
            expected_width = float(export["width_mm"])
            tolerance = float(export.get("tolerance_mm", 2.0))
            actual_width = float(built["fig"].get_size_inches()[0]) * 25.4
            if abs(actual_width - expected_width) > tolerance:
                add("export.width_out_of_band", "medium", "the actual canvas misses the declared column width",
                    declared_mm=expected_width, actual_mm=round(actual_width, 2), tolerance_mm=tolerance)
        except (TypeError, ValueError):
            add("export.width_invalid", "medium", "the declared export width is not numeric")

    if built.get("layout_overflow"):
        add("layout.text_overflow", "high", "rendered title/axis/caption text extends beyond the canvas",
            elements=built["layout_overflow"])

    font_info = built.get("font") or {}
    if font_info.get("path") is None:
        add("font.unresolved", "medium", "no readable font file was found")
    elif font_info.get("missing"):
        add("font.glyph_missing", "medium", "a drawn label contains unsupported glyphs",
            family=font_info.get("family"), missing=font_info.get("missing"))
    if built.get("font_warnings"):
        add("font.render_warning", "medium", "the renderer reported missing glyphs during export",
            warnings=built["font_warnings"])
    if built.get("export_warnings") and not built.get("font_warnings"):
        add("export.render_warning", "low", "the renderer reported non-fatal export warnings",
            warnings=built["export_warnings"])
    if spec.get("_log_auto"):
        values = [v for v in numeric_column(table, enc.get("y") or "") if v is not None]
        add("axis.auto_log", "low", "a log y-scale was inferred from a positive range spanning at least 100-fold; confirm the scientific interpretation",
            y_range=[min(values), max(values)] if values else None)
    if temporal_x:
        axis_type = built.get("transforms", {}).get("x")
        if axis_type != "matplotlib_date":
            add("encoding.temporal_transform_mismatch", "high", "temporal values did not reach the date renderer", applied=axis_type)
    if kind in ("bar", "box") and enc.get("group"):
        declared_groups = {str(row.get(enc["group"])) for row in rows}
        if len(declared_groups) == 1:
            add("encoding.constant_group", "low", "a declared group has only one level; it is not evidence for a series comparison")

    if kind == "bar":
        xcol = enc.get("x")
        if xcol in table["columns"] and is_numeric(table, xcol):
            values = [v for v in numeric_column(table, xcol) if v is not None]
            name = str(xcol).strip().lower()
            timelike = any(token in name for token in ("year", "month", "date", "day", "time", "week", "quarter", "年", "月", "日", "时间", "季度"))
            yearlike = len(values) >= 4 and all(float(v).is_integer() and 1500 <= v <= 2999 for v in values)
            if timelike or yearlike:
                add("encoding.time_as_bars", "medium", "a time-like x field is drawn as disconnected bars", x=xcol)
        if xcol in table["columns"] and not is_numeric(table, xcol):
            distinct = len({str(row.get(xcol)) for row in rows})
            if distinct > 12:
                add("read.too_many_categories", "medium", "more than twelve categories share one axis", categories=distinct)
    if len(built.get("groups") or []) > 8:
        add("read.too_many_categories", "medium", "more than eight series force palette reuse", series=len(built["groups"]))

    ylim = spec.get("ylim")
    if kind == "bar" and isinstance(ylim, (list, tuple)) and len(ylim) == 2:
        try:
            baseline = float(ylim[0])
            if baseline > 0:
                add("axis.truncated_baseline", "high", "bar lengths start above zero and exaggerate differences", baseline=baseline)
        except (TypeError, ValueError):
            pass
    if str(spec.get("y_scale") or "").strip().lower() in ("log", "symlog", "logit"):
        values = [v for v in numeric_column(table, enc.get("y") or "") if v is not None]
        bad = [v for v in values if v <= 0]
        if bad:
            add("axis.log_nonpositive", "medium", "a log scale cannot show non-positive values", nonpositive=len(bad))
    if kind == "heatmap":
        values = [v for v in numeric_column(table, enc.get("value") or "") if v is not None]
        color_range = spec.get("color_range")
        if not color_range:
            add("color.range_undeclared", "medium", "the heatmap declares no colour range")
        elif isinstance(color_range, (list, tuple)) and len(color_range) == 2:
            try:
                lo, hi = float(color_range[0]), float(color_range[1])
                outside = [v for v in values if v < lo or v > hi]
                if outside:
                    add("color.range_clipped", "high", "data values fall outside the colour range", outside=len(outside))
            except (TypeError, ValueError):
                add("color.range_invalid", "medium", "the declared colour range is not numeric")
    if not str(spec.get("panel") or "").strip():
        add("layout.panel_missing", "low", "no panel letter is declared; composites need one")

    counts = {}
    for finding in findings:
        counts[finding["severity"]] = counts.get(finding["severity"], 0) + 1
    mapping_json = json.dumps(built["mark_rows"], ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return {
        "schema_version": SCHEMA,
        "status": "clean" if not findings else "blocked" if counts.get("high") else "review",
        "findings": findings,
        "severity_counts": counts,
        "encoding": {
            "chart_kind": kind, "channels": enc, "rows_in_source": table["n"],
            "marks_drawn": len(built["mark_rows"]),
            "field_types": spec.get("field_types") or infer_field_types(table),
            "selection": spec.get("_recommendation"),
            "group_layout": "dodged with stable category order" if kind in ("bar", "box") else "per-series",
        },
        "artifacts": {"svg": str(built["svg"]), "pdf": str(built["pdf"]), "png": str(built["png"]),
                      "caption": str(built["svg"].parent / "caption.txt")},
        "mark_to_row": built["mark_rows"],
        "mark_to_row_sha256": hashlib.sha256(mapping_json.encode("utf-8")).hexdigest(),
        "aggregates": built.get("aggregates") or [],
        "layout": {"text_overflow": built.get("layout_overflow") or [],
                   "caption_dynamically_wrapped": True},
        "accessibility": {
            "palette": "Okabe-Ito",
            "redundant_series_encoding": "colour + shape/dash/hatch + legend text",
            "svg_title_description": True,
            "description": built.get("description"),
            "note": "programmatic encoding checks are not a claim of human visual inspection",
        },
        "limits": [
            "Programmatic geometry and artefact checks do not constitute human visual inspection or validate the scientific hypothesis.",
            "Significance declarations are checked for valid groups but are not drawn as brackets.",
        ] if spec.get("significance") else [
            "Programmatic geometry and artefact checks do not constitute human visual inspection or validate the scientific hypothesis."
        ],
    }


# ---------------------------------------------------------------------------
# Contract, provenance and public API
# ---------------------------------------------------------------------------

_BULKY = ("output_contract", "rows", "data", "documents", "text", "manuscript_text", "spec")


def _contract_keys(contract) -> tuple[list[str], list[str]]:
    limits = []
    if contract is None:
        return [], limits
    if isinstance(contract, str):
        return [contract], limits
    if isinstance(contract, dict):
        fields = contract.get("fields")
        if fields is None:
            return list(contract), limits
        contract = fields
    if isinstance(contract, dict):
        return list(contract), limits
    if not isinstance(contract, (list, tuple)):
        return [], ["output_contract is not a field list"]
    keys = []
    for item in contract:
        if isinstance(item, str) and item.strip():
            keys.append(item)
        elif isinstance(item, dict):
            key = item.get("name") or item.get("field") or item.get("key")
            if isinstance(key, str) and key.strip():
                keys.append(key)
            else:
                limits.append(f"output_contract entry has no usable name: {item!r}")
        else:
            limits.append(f"output_contract contains a non-string field: {item!r}")
    return keys, limits


def _echo_contract(spec: dict, result: dict, limits: list) -> None:
    if spec.get("case_id") is not None:
        result["case_id"] = spec["case_id"]
    keys, notes = _contract_keys(spec.get("output_contract"))
    limits.extend(notes)
    for key in keys:
        if key in result:
            continue
        if key in spec and key not in _BULKY:
            result[key] = spec[key]
        else:
            result[key] = None
            limits.append(f"output_contract field '{key}' was not derivable by this audit")


def _undetermined(out_dir: Path, rule: str, message: str, spec: dict | None = None, **extra) -> dict:
    result = {"schema_version": SCHEMA, "status": "undetermined",
              "findings": [{"rule": rule, "severity": "high", "message": message, **extra}],
              "limits": [], "artifacts": {}}
    if isinstance(spec, dict):
        _echo_contract(spec, result, result["limits"])
    else:
        result["case_id"] = None
        result["limits"].append("no readable spec was available for contract passthrough")
    result["limits"].append("the case could not be run as declared; nothing trustworthy was rendered")
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result


_MAX_LABEL = 240


def clip_spec_labels(spec: dict) -> list[str]:
    clipped = []
    for key, value in list(spec.items()):
        if isinstance(value, str) and len(value) > _MAX_LABEL:
            spec[key] = value[:_MAX_LABEL]
            clipped.append(key)
    return clipped


def _sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _provenance(spec_path: Path, data_path: Path, out_dir: Path, built: dict | None, table: dict) -> dict:
    provenance = {"engine": ENGINE, "matplotlib": matplotlib.__version__ if matplotlib else None,
                  "spec_file": str(spec_path), "spec_sha256": _sha256(spec_path),
                  "data_file": str(data_path), "data_sha256": _sha256(data_path),
                  "rows_in_source": table["n"]}
    if built:
        provenance["font"] = {"family": (built.get("font") or {}).get("family"),
                              "path": (built.get("font") or {}).get("path")}
        provenance["dpi"] = built.get("dpi")
    try:
        if Path(data_path).stat().st_size <= 1_000_000:
            snapshot = out_dir / ("source_snapshot" + Path(data_path).suffix.lower())
            if Path(data_path).resolve() != snapshot.resolve():
                shutil.copyfile(data_path, snapshot)
            provenance["source_snapshot"] = str(snapshot)
        else:
            provenance["source_snapshot"] = None
            provenance["source_snapshot_note"] = "source exceeds 1MB; identified by sha256 only"
    except OSError:
        provenance["source_snapshot"] = None
    return provenance


def _build_and_audit(spec_path: Path, data_path: Path, out_dir: Path) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    try:
        spec = json.loads(spec_path.read_text(encoding="utf-8-sig"))
    except (json.JSONDecodeError, UnicodeDecodeError, OSError, ValueError) as exc:
        return _undetermined(out_dir, "input.spec_unreadable", f"the spec is not readable JSON: {exc}")
    if not isinstance(spec, dict):
        return _undetermined(out_dir, "input.spec_not_object", "the spec is not a JSON object")
    try:
        table = load_table(data_path)
    except (json.JSONDecodeError, UnicodeDecodeError, OSError, ValueError, TypeError, AttributeError) as exc:
        return _undetermined(out_dir, "input.data_unreadable", f"the data table could not be read: {exc}", spec)

    pre_findings = []
    clipped = clip_spec_labels(spec)
    if clipped:
        pre_findings.append({"rule": "input.label_truncated", "severity": "medium",
                             "message": "oversized presentation fields were clipped before rendering",
                             "fields": clipped, "limit": _MAX_LABEL})
    planned = plan_encoding(spec, table)
    if isinstance(spec, dict) and (spec.get("_x_type") == "temporal" or spec.get("_log_auto")):
        out_dir.mkdir(parents=True, exist_ok=True)
        resolved_path = out_dir / "resolved_spec.json"
        if Path(spec_path).resolve() != resolved_path.resolve():
            resolved_path.write_text(json.dumps(spec, ensure_ascii=False, indent=2), encoding="utf-8")
    if not planned["ok"]:
        result = {"schema_version": SCHEMA, "status": "refused",
                  "findings": [{"severity": "high", **problem} for problem in planned["problems"]],
                  "note": "the encoding was refused rather than approximated",
                  "limits": [], "artifacts": {}}
        _echo_contract(spec, result, result["limits"])
        result["limits"].append("the encoding plan was rejected before rendering")
        (out_dir / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        return result
    if _IMPORT_ERROR is not None:
        return _undetermined(out_dir, "dependency.unavailable",
                             f"scientific rendering dependencies are unavailable: {_IMPORT_ERROR}", spec)
    try:
        built = render_chart(spec, table, planned["plan"], out_dir / "figure",
                             dpi=spec.get("dpi", 300), fonttype=spec.get("_fonttype", "none"))
    except Exception as exc:
        return _undetermined(out_dir, "render.failed", f"rendering failed: {type(exc).__name__}: {exc}", spec)

    result = audit_chart(spec, table, planned["plan"], built)
    result["findings"] = pre_findings + result["findings"]
    counts = result.get("severity_counts") or {}
    for finding in pre_findings:
        counts[finding["severity"]] = counts.get(finding["severity"], 0) + 1
    result["severity_counts"] = counts
    if any(finding["severity"] == "high" for finding in pre_findings):
        result["status"] = "blocked"
    result["spec"] = spec
    result["provenance"] = _provenance(spec_path, data_path, out_dir, built, table)
    if result["provenance"].get("source_snapshot"):
        result["artifacts"]["source_snapshot"] = result["provenance"]["source_snapshot"]
    mapping_path = out_dir / "mark_to_row.json"
    mapping_path.write_text(json.dumps({"encoding": result["encoding"], "marks": result["mark_to_row"],
                                       "aggregates": result["aggregates"]}, ensure_ascii=False, indent=2), encoding="utf-8")
    result["artifacts"]["mark_to_row"] = str(mapping_path)
    result["artifacts"]["resolved_spec"] = str(spec_path)
    _echo_contract(spec, result, result["limits"])
    (out_dir / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    plt.close(built["fig"])
    return result


def build_and_audit(spec_path: Path, data_path: Path, out_dir: Path) -> dict:
    spec_path, data_path, out_dir = Path(spec_path), Path(data_path), Path(out_dir)
    try:
        return _build_and_audit(spec_path, data_path, out_dir)
    except Exception as exc:  # last-resort structured failure, never a user traceback
        spec = None
        try:
            candidate = json.loads(spec_path.read_text(encoding="utf-8-sig"))
            spec = candidate if isinstance(candidate, dict) else None
        except Exception:
            pass
        return _undetermined(out_dir, "runtime.failed", f"unexpected engine failure: {type(exc).__name__}: {exc}", spec)


EXIT_CODES = {"clean": 0, "review": 3, "blocked": 4, "refused": 5, "undetermined": 5}


def _read_object(path: str | None, label: str) -> dict:
    if not path:
        return {}
    value = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if not isinstance(value, dict):
        raise ValueError(f"{label} must be a JSON object")
    return value


def main(argv: list[str] | None = None) -> int:
    import argparse
    parser = argparse.ArgumentParser(prog="chartguard", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--spec")
    parser.add_argument("--data", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--case")
    parser.add_argument("--task")
    parser.add_argument("--auto", action="store_true")
    parser.add_argument("--question")
    parser.add_argument("--kind", choices=sorted(CHART_KINDS))
    parser.add_argument("--x")
    parser.add_argument("--y")
    parser.add_argument("--group")
    parser.add_argument("--y-err")
    parser.add_argument("--x-err")
    parser.add_argument("--units", help="JSON object mapping column names to declared units")
    args = parser.parse_args(argv)
    out_dir = Path(args.out)
    case = {}
    try:
        case = _read_object(args.case, "case")
        if not args.spec and not args.auto:
            raise ValueError("provide --spec, or use --auto to infer an explicit encoding")
        if args.spec:
            spec = _read_object(args.spec, "spec")
        else:
            table = load_table(Path(args.data))
            question = args.question or ""
            if args.task:
                question = Path(args.task).read_text(encoding="utf-8-sig")
            question = question or str(case.get("question") or case.get("task") or case.get("prompt") or "")
            units = json.loads(args.units) if args.units else case.get("column_units") or case.get("units") or {}
            if not isinstance(units, dict):
                raise ValueError("units must be a JSON object")
            overrides = {"kind": args.kind, "x": args.x, "y": args.y,
                         "group": args.group, "y_err": args.y_err, "x_err": args.x_err}
            spec = auto_spec(table, question, overrides, units)
        for key in ("case_id", "output_contract"):
            if key in case and key not in spec:
                spec[key] = case[key]
        out_dir.mkdir(parents=True, exist_ok=True)
        resolved = out_dir / "resolved_spec.json"
        resolved.write_text(json.dumps(spec, ensure_ascii=False, indent=2), encoding="utf-8")
        result = build_and_audit(resolved, Path(args.data), out_dir)
    except Exception as exc:
        spec = dict(case) if case else None
        result = _undetermined(out_dir, "input.request_invalid",
                               f"the request could not be prepared: {type(exc).__name__}: {exc}", spec)
    print(json.dumps({"status": result["status"], "case_id": result.get("case_id"),
                      "findings": [finding["rule"] for finding in result.get("findings", [])],
                      "marks": len(result.get("mark_to_row") or []),
                      "selection": (result.get("encoding") or {}).get("selection"),
                      "wrote": str(out_dir / "result.json")}, ensure_ascii=False))
    return EXIT_CODES.get(result["status"], 1)


if __name__ == "__main__":
    raise SystemExit(main())
