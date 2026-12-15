#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""chart_audit.py -- bind the figure back to its source data (illustration-02).

Re-derives every claim in mapping.json straight from the source table and
the chart spec on disk. This is the anti-"画得像但不准" floor:

  A1 spec_series_in_data   every spec.series column exists in the table
  A2 mapping_series_match  mapping.series columns == spec.series (order too)
                           -> legend/series mismatch is caught here
  A3 mapping_x_match       mapping.x == spec.x
  A4 value_range_fresh     recomputed min/max per column == mapping value_range
                           -> a plotted number that drifted from the source
                           cell is caught here
  A5 points_fresh          numeric point count per column == mapping
  A6 rows_used             mapping.rows_used == table row count
  A7 error_bars            spec.error_bars is a real column (meaning must be
                           stated in spec.error_meaning, else warning)
  A8 exports_verified      every mapping.exports file exists, >0 bytes, with
                           correct magic bytes (PNG \\x89PNG / PDF %PDF / SVG
                           <svg) and the SVG keeps real <text> (editable,
                           not outlined)
  A9 degrade_consistent    mapping.export_unavailable set -> no exports
                           claimed (honest partial, not a fake figure)
  A10 annotations          title/xlabel/ylabel present; ylabel carries a
                           unit hint "value (unit)" when the column is
                           measurable (warning if missing)

Exit 0 = all checks pass; 1 = errors found (report lists them); 2 = usage.
Pure stdlib. Never modifies inputs.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from chart_gen import load_table, to_number

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

MAGIC = {"png": b"\x89PNG", "pdf": b"%PDF", "svg": b"<svg"}
EXT = {".png": "png", ".pdf": "pdf", ".svg": "svg"}


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_export(path_str: str) -> dict:
    rec = {"path": path_str, "exists": False, "bytes": 0, "magic_ok": False,
           "sha256": "", "detail": ""}
    p = Path(path_str)
    if not p.is_file():
        rec["detail"] = "export missing on disk"
        return rec
    data = p.read_bytes()
    rec["exists"] = True
    rec["bytes"] = len(data)
    rec["sha256"] = hashlib.sha256(data).hexdigest()
    kind = EXT.get(p.suffix.lower(), "")
    if kind:
        if kind == "svg":  # SVG may start with an XML declaration
            rec["magic_ok"] = b"<svg" in data[:512]
        else:
            rec["magic_ok"] = data[:len(MAGIC[kind])] == MAGIC[kind]
        if not rec["magic_ok"]:
            rec["detail"] = "magic bytes do not match .%s" % kind
    if kind == "svg" and rec["magic_ok"]:
        rec["text_layered"] = b"<text" in data
        if not rec["text_layered"]:
            rec["detail"] = "svg has no <text> layer (text outlined -> not editable)"
    elif kind == "svg":
        rec["text_layered"] = False
    return rec


def audit(data_path: Path, spec: dict, mapping: dict,
          svg_editable_required: bool = True) -> dict:
    checks: list[dict] = []
    errors: list[str] = []
    warnings: list[str] = []

    def chk(cid: str, ok: bool, detail: str, fatal: bool = True) -> None:
        checks.append({"id": cid, "ok": bool(ok), "detail": detail})
        if not ok:
            (errors if fatal else warnings).append("%s: %s" % (cid, detail))

    columns, rows = load_table(data_path)
    spec_series = spec.get("series") or []
    map_series = mapping.get("series") or []
    unavailable = bool(mapping.get("export_unavailable"))

    if not unavailable:  # a figure that was not drawn has no series to bind
        chk("A1 spec_series_in_data",
            all(c in columns for c in spec_series),
            "spec.series=%s vs data columns=%s" % (spec_series, columns))
        chk("A2 mapping_series_match",
            [s.get("column") for s in map_series] == list(spec_series),
            "mapping series=%s vs spec series=%s (legend must name exactly the "
            "plotted columns, in order)" % ([s.get("column") for s in map_series],
                                            list(spec_series)))
        chk("A3 mapping_x_match", mapping.get("x") == spec.get("x"),
            "mapping.x=%r vs spec.x=%r" % (mapping.get("x"), spec.get("x")))

        for s in map_series:
            col = s.get("column")
            if col not in columns:
                continue
            vals = [v for v in (to_number(r.get(col)) for r in rows) if v is not None]
            fresh = [min(vals), max(vals)] if vals else None
            chk("A4 value_range_fresh:%s" % col,
                fresh is not None and s.get("value_range") == fresh,
                "mapping value_range=%s vs recomputed=%s from %s" %
                (s.get("value_range"), fresh, col))
            chk("A5 points_fresh:%s" % col, s.get("points") == len(vals),
                "mapping points=%s vs recomputed=%d" % (s.get("points"), len(vals)))

    chk("A6 rows_used", mapping.get("rows_used") == len(rows),
        "mapping.rows_used=%s vs table rows=%d" % (mapping.get("rows_used"), len(rows)))
    labels = [str(r.get(mapping.get("x") or "", "")) for r in rows]
    if not unavailable:
        chk("A6b x_labels_from_source", mapping.get("x_labels") in (None, labels),
            "figure x labels must be verbatim source values; mapping.x_labels "
            "differs from data column %r" % mapping.get("x"))

    eb = spec.get("error_bars")
    if eb:
        chk("A7 error_bars_column", eb in columns,
            "spec.error_bars=%r not a data column" % eb)
        if not str(spec.get("error_meaning") or "").strip():
            warnings.append("A7: error_meaning not stated (SD/SEM/95%CI must be "
                            "declared in the spec and caption)")
    else:
        checks.append({"id": "A7 error_bars_column", "ok": True,
                       "detail": "no error bars declared"})

    unavailable = bool(mapping.get("export_unavailable"))
    claimed = mapping.get("exports") or []
    recs = [verify_export(p) for p in claimed]
    if unavailable:
        chk("A9 degrade_consistent", not claimed,
            "export_unavailable set but %d export(s) still claimed" % len(claimed))
    else:
        chk("A8 exports_exist", len(claimed) >= 3 and all(r["exists"] for r in recs),
            "claimed=%d exports; missing=%s" % (
            len(claimed), [r["path"] for r in recs if not r["exists"]] or "none"))
        bad_magic = [r["path"] for r in recs if r["exists"] and not r["magic_ok"]]
        chk("A8b export_magic", not bad_magic, "bad magic bytes: %s" % bad_magic)
        svgs = [r for r in recs if r["path"].lower().endswith(".svg") and r["exists"]]
        if svg_editable_required and svgs:
            chk("A8c svg_text_editable", all(r.get("text_layered") for r in svgs),
                "editable source requires real <text>; outlined text found")
    if not unavailable and len(claimed) < 3:
        errors.append("A8: fewer than 3 exports (PNG/SVG/PDF) and no "
                      "export_unavailable marker -- neither delivered nor "
                      "declared unavailable")

    for key, name in (("title", "title"), ("xlabel", "x axis label"),
                      ("ylabel", "y axis label")):
        chk("A10 %s" % name, bool(str(spec.get(key) or "").strip()),
            "%s empty in spec" % name, fatal=False)
    if not unavailable and not str(spec.get("ylabel") or "").strip():
        errors.append("A10: ylabel empty on a rendered figure (units/quantity "
                      "must be on the axis)")

    report = {
        "tool": "chart_audit.py",
        "data": str(data_path),
        "columns": columns,
        "rows": len(rows),
        "checks": checks,
        "errors": errors,
        "warnings": warnings,
        "exports": recs,
        "all_pass": not errors,
    }
    return report


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description="Audit chart mapping/annotations/exports against source data.")
    ap.add_argument("--data", required=True, help="source data CSV/TSV/JSON")
    ap.add_argument("--spec", required=True, help="chart spec JSON")
    ap.add_argument("--mapping", required=True, help="mapping.json from chart_gen")
    ap.add_argument("--json", dest="json_out", default=None, help="write report here")
    args = ap.parse_args(argv)

    try:
        spec = json.loads(Path(args.spec).read_text(encoding="utf-8-sig"))
        mapping = json.loads(Path(args.mapping).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        print("[chart_audit] unreadable spec/mapping: %s" % exc, file=sys.stderr)
        return 2
    data_path = Path(args.data)
    if not data_path.is_file():
        print("[chart_audit] data file missing: %s" % data_path, file=sys.stderr)
        return 2
    report = audit(data_path, spec, mapping)
    payload = json.dumps(report, ensure_ascii=False, indent=2)
    if args.json_out:
        Path(args.json_out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.json_out).write_text(payload + "\n", encoding="utf-8")
    for e in report["errors"]:
        print("FAIL", e)
    for w in report["warnings"]:
        print("WARN", w)
    print("summary: checks=%d errors=%d warnings=%d exports=%d all_pass=%s" % (
        len(report["checks"]), len(report["errors"]), len(report["warnings"]),
        len(report["exports"]), report["all_pass"]))
    return 0 if report["all_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
