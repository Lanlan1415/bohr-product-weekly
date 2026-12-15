#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""chart_gen.py -- data table -> publication-style chart with per-series provenance.

The illustration-02 chain: source data (CSV/TSV/JSON) + a chart spec (JSON)
-> one figure in three exports (PNG 300dpi / SVG editable / PDF vector),
plus mapping.json so every drawn mark traces back to a source column/cell.
Adapted from p3tool/chart_gen.py (selftest -> tempfile, CJK font fallback,
early mapping flush, error-bar hardening). matplotlib is an OPTIONAL
renderer: everything except savefig is stdlib; if it is missing the data +
mapping are still written and the caller reports export_unavailable (honest
partial), never a fabricated figure.

Chart spec (agent writes chart.json):
  {"kind": "bar|line|scatter|box", "x": "col", "series": ["colA", "colB"],
   "title": "...", "xlabel": "...", "ylabel": "value (unit)", "legend": true,
   "error_bars": "sdCol or null", "ylog": false, "style": "journal|talk"}

Usage:
  python3 chart_gen.py --data data.csv --spec chart.json --out /app/output/fig
    -> /app/output/fig.png /fig.svg /fig.pdf /fig_mapping.json
Exit 0 = all three exports written; 1 = exports missing (mapping records
why; data+mapping still written); 2 = usage. Same command re-run after a
source-data edit regenerates the same-named figure from the new data
(source-preserving edit: the figure is data-driven, never hand-painted).
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
import tempfile
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

sys.dont_write_bytecode = True

STYLES = {
    "journal": {"dpi": 300, "font": 9, "figsize": (6.0, 4.0), "grid": True},
    "talk": {"dpi": 200, "font": 13, "figsize": (8.0, 5.0), "grid": True},
}
COLORS = ["#2e74b5", "#ed7d31", "#70ad47", "#ffc000", "#5b9bd5", "#7030a0"]
# CJK fallback order: first font present wins (fixes Chinese labels -> boxes).
CJK_FONTS = ["Noto Sans CJK SC", "Noto Sans CJK JP", "Source Han Sans SC",
             "WenQuanYi Zen Hei", "Microsoft YaHei", "SimHei", "PingFang SC",
             "Arial Unicode MS"]


def load_table(path: Path) -> tuple[list[str], list[dict]]:
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    if path.suffix.lower() == ".json":
        payload = json.loads(text)
        if isinstance(payload, list) and payload and isinstance(payload[0], dict):
            keys = sorted({k for row in payload for k in row})
            return keys, payload
        raise ValueError("json must be a list of objects")
    sample = text[:2048]
    delimiter = "\t" if path.suffix == ".tsv" else (";" if sample.count(";") > sample.count(",") else ",")
    rows = list(csv.DictReader(text.splitlines(), delimiter=delimiter))
    if not rows:
        raise ValueError("no data rows")
    return list(rows[0].keys()), rows


def to_number(value):
    try:
        text = str(value).strip().replace(",", "")
        return float(text)
    except (TypeError, ValueError):
        return None


def cjk_font_rcparams(plt) -> str:
    """Set the first available CJK-capable font; return its name or ''."""
    try:
        from matplotlib import font_manager
        present = {f.name for f in font_manager.fontManager.ttflist}
        for name in CJK_FONTS:
            if name in present:
                plt.rcParams["font.sans-serif"] = [name, "DejaVu Sans"]
                plt.rcParams["axes.unicode_minus"] = False
                return name
    except Exception:
        pass
    return ""


def draw(table_path: Path, spec: dict, out_base: str) -> dict:
    columns, rows = load_table(table_path)
    kinds = spec.get("kind", "bar")
    xcol = spec.get("x") or columns[0]
    series = spec.get("series") or [c for c in columns if c != xcol][:4]
    mapping = {"source": str(table_path), "x": xcol, "series": [],
               "rows_used": len(rows), "warnings": []}
    labels = [str(r.get(xcol, "")) for r in rows]
    mapping["x_labels"] = labels
    flush = Path(out_base + "_mapping.json")
    flush.parent.mkdir(parents=True, exist_ok=True)

    def save_mapping():
        flush.write_text(json.dumps(mapping, ensure_ascii=False, indent=2),
                         encoding="utf-8")

    save_mapping()  # mapping exists even if rendering dies below
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        mapping["export_unavailable"] = "matplotlib missing; data+mapping only"
        save_mapping()
        return mapping
    font_used = cjk_font_rcparams(plt)
    if font_used:
        mapping["cjk_font"] = font_used
    style = STYLES.get(spec.get("style", "journal"), STYLES["journal"])
    # svg.fonttype=none keeps <text> as real text (never outlined): the SVG
    # stays an editable source -- the default 'path' converts text to curves.
    plt.rcParams.update({"font.size": style["font"], "svg.fonttype": "none"})
    fig, ax = plt.subplots(figsize=style["figsize"])
    xs = range(len(rows))
    for i, col in enumerate(series):
        values = [to_number(r.get(col)) for r in rows]
        pairs = [(j, v) for j, v in enumerate(values) if v is not None]
        if not pairs:
            mapping["warnings"].append("series %s has no numeric values; skipped" % col)
            continue
        idx, vals = zip(*pairs)
        color = COLORS[i % len(COLORS)]
        errs = None
        if spec.get("error_bars") in columns:
            errs = [to_number(rows[j].get(spec["error_bars"])) for j in idx]
            if any(e is None for e in errs):
                mapping["warnings"].append(
                    "error column %s has non-numeric values; error bars skipped"
                    % spec["error_bars"])
                errs = None
        if kinds == "bar":
            ax.bar([labels[j] for j in idx], vals, yerr=errs, color=color,
                   label=col, capsize=3)
        elif kinds == "line":
            ax.plot([labels[j] for j in idx], vals, marker="o", color=color,
                    label=col)
            if errs:
                ax.errorbar([labels[j] for j in idx], vals, yerr=errs,
                            fmt="none", ecolor="#666", capsize=3)
        elif kinds == "scatter":
            ax.scatter([labels[j] for j in idx], vals, color=color, label=col)
        elif kinds == "box":
            ax.boxplot([[v for v in vals]], positions=[i], patch_artist=True,
                       boxprops=dict(facecolor=color), labels=[col])
        mapping["series"].append({"column": col, "points": len(vals),
                                  "value_range": [min(vals), max(vals)],
                                  "color": color})
    ax.set_title(spec.get("title") or "", fontsize=style["font"] + 2)
    ax.set_xlabel(spec.get("xlabel") or xcol)
    ax.set_ylabel(spec.get("ylabel") or "")
    if spec.get("ylog"):
        ax.set_yscale("log")
    if style["grid"]:
        ax.grid(axis="y", alpha=0.3)
    if spec.get("legend", True) and len(series) > 1:
        ax.legend(frameon=False)
    fig.tight_layout()
    out = Path(out_base)
    written = []
    save_mapping()
    try:
        fig.savefig(str(out) + ".png", dpi=style["dpi"])
        written.append(str(out) + ".png")
        fig.savefig(str(out) + ".svg")
        written.append(str(out) + ".svg")
        fig.savefig(str(out) + ".pdf")
        written.append(str(out) + ".pdf")
        plt.close(fig)
    except Exception as exc:  # keep whatever exported; record the failure
        mapping["export_error"] = str(exc)
    mapping["exports"] = written
    save_mapping()
    return mapping


def selftest() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        data = tmp / "toy.csv"
        data.write_text("model,acc,f1\nbaseline,81.4,0.756\nproposed,87.9,0.823\n",
                        encoding="utf-8")
        spec = {"kind": "bar", "x": "model", "series": ["acc"],
                "title": "Toy accuracy", "ylabel": "accuracy (%)"}
        mapping = draw(data, spec, str(tmp / "fig"))
        svg = (tmp / "fig.svg")
        checks = [
            ("png", (tmp / "fig.png").exists()),
            ("svg editable text", svg.exists() and b"proposed" in svg.read_bytes()),
            ("pdf", (tmp / "fig.pdf").exists()),
            ("mapping rows", mapping["series"][0]["points"] == 2),
        ]
    ok = True
    for name, passed in checks:
        print(("PASS" if passed else "FAIL"), name)
        ok = ok and passed
    return 0 if ok else 1


if __name__ == "__main__":
    if len(sys.argv) == 2 and sys.argv[1] == "selftest":
        raise SystemExit(selftest())
    parser = argparse.ArgumentParser(description="Data table -> styled chart exports.")
    parser.add_argument("--data", required=True)
    parser.add_argument("--spec", required=True)
    parser.add_argument("--out", required=True, help="output base path without extension")
    args = parser.parse_args()
    spec = json.loads(Path(args.spec).read_text(encoding="utf-8-sig"))
    mapping = draw(Path(args.data), spec, args.out)
    print("exports:", mapping.get("exports") or mapping.get("export_unavailable"))
    print("series:", [(s["column"], s["points"]) for s in mapping["series"]])
    if mapping.get("warnings"):
        print("warnings:", "; ".join(mapping["warnings"]))
    raise SystemExit(0 if mapping.get("exports") else 1)
