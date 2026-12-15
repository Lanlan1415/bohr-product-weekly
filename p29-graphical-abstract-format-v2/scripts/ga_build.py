#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ga_build.py -- graphical-abstract workorder -> single-page SVG + PNG/PDF.

The illustration-05 chain (graphical_abstract lane): the agent writes ONE
structured workorder, /app/work/ga_workorder.json (panels bound to narrative
roles, entities bound to panels, color encodings bound to values -- every
entry carrying a verbatim source quote); this script builds the rest
deterministically:

  1. SVG (pure stdlib via svg_draw.py): one page, named layers (title/
     panels/headers/body/entities/encodings/legend/flow), real <text>
     (never outlined), every panel/entity/encoding carries data-panel-id /
     data-entity-id / data-encoding-id / data-source provenance. The SVG IS
     the editable source file.
  2. PNG (300 dpi) + PDF: the same element list re-drawn with matplotlib
     patches. matplotlib is OPTIONAL -- when missing the SVG + workorder +
     manifest are still written and export_unavailable is recorded (honest
     partial, never a fabricated figure).
  3. manifest: every drawn panel/entity/encoding with its quote binding +
     export paths, the input for ga_check.py.

Workorder schema (agent writes; ga_check verifies against the SVG):
  {"title": str, "canvas": {"width": int, "height": int},
   "panels":   [{"id","role","order","title","claim","quote","pos":[x,y,w,h]}],
               # role: problem|method|result|conclusion (each exactly once)
   "entities": [{"id","label","in"(panel id),"quote"}],
   "encodings": [{"panel","target","value","unit","color","quote"}],
   "legend":   [{"color","text"}]}

Usage:
  python3 ga_build.py --workorder /app/work/ga_workorder.json \
      --source /app/work/source.txt --out /app/output/ga
    -> /app/output/ga.svg / .png / .pdf / ga_mapping.json
Exit 0 = SVG + both raster exports; 1 = SVG+manifest only
(export_unavailable); 2 = usage/unreadable workorder. Re-running after a
workorder edit regenerates the page (source-preserving edit).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

from svg_draw import SvgDoc

ROLES = ("problem", "method", "result", "conclusion")
ROLE_ZH = {"problem": "问题", "method": "方法", "result": "结果",
           "conclusion": "结论"}
CJK_FONTS = ["Noto Sans CJK SC", "Noto Sans CJK JP", "Source Han Sans SC",
             "WenQuanYi Zen Hei", "Microsoft YaHei", "SimHei", "PingFang SC",
             "Arial Unicode MS"]
MARGIN = 30
PANEL_FILL = "#f8f9fa"
CHIP_FILL = "#eaf2f8"
TITLE_SIZE, HEADER_SIZE, BODY_SIZE, CHIP_SIZE = 22, 15, 12, 11


def load_workorder(path: Path) -> dict:
    wo = json.loads(path.read_text(encoding="utf-8-sig"))
    for key, typ in (("panels", list), ("entities", list), ("encodings", list)):
        if not isinstance(wo.get(key), typ):
            raise ValueError("workorder.%s must be a list" % key)
    return wo


def cjk_font():
    try:
        from matplotlib import font_manager
        present = {f.name for f in font_manager.fontManager.ttflist}
        for name in CJK_FONTS:
            if name in present:
                return name
    except Exception:
        pass
    return ""


def side_mid(a: tuple, b: tuple) -> tuple[tuple, tuple]:
    """Anchor points between two panel rects: leave right/left border."""
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    acx, acy = ax + aw / 2, ay + ah / 2
    bcx, bcy = bx + bw / 2, by + bh / 2
    if abs(bcx - acx) >= abs(bcy - acy):
        p1 = (ax + aw, acy) if bcx >= acx else (ax, acy)
        p2 = (bx, bcy) if bcx >= acx else (bx + bw, bcy)
    else:
        p1 = (acx, ay + ah) if bcy >= acy else (acx, ay)
        p2 = (bcx, by) if bcy >= acy else (bcx, by + bh)
    return p1, p2


def wrap_cjk(text: str, max_chars: int) -> list[str]:
    out = []
    for para in str(text).split("\n"):
        for i in range(0, len(para), max_chars):
            out.append(para[i:i + max_chars])
    return out or [""]


def build_svg(wo: dict, out_svg: Path) -> dict:
    W = int(wo.get("canvas", {}).get("width", 1400))
    H = int(wo.get("canvas", {}).get("height", 800))
    panels = wo["panels"]
    ids = [p["id"] for p in panels]
    if len(set(ids)) != len(ids):
        raise ValueError("duplicate panel id in workorder")
    rects = {p["id"]: tuple(p["pos"]) for p in panels}

    doc = SvgDoc(W, H, title=str(wo.get("title", "graphical abstract")))
    doc.label(MARGIN, 55, str(wo.get("title", "")), layer="title",
              size=TITLE_SIZE)

    ordered = sorted(panels, key=lambda p: p.get("order", 0))
    for p in ordered:
        x, y, w, h = p["pos"]
        doc.box(x, y, w, h, "", layer="panels", fill=PANEL_FILL,
                source=str(p.get("quote", "")),
                data={"panel-id": p["id"], "role": p.get("role", ""),
                      "order": p.get("order", 0), "claim": p.get("claim", "")})
        doc.label(x + 10, y + 28, "%s. %s" % (p.get("order", 0),
                                              p.get("title", "")),
                  layer="headers", size=HEADER_SIZE)
        max_chars = max(6, int((w - 24) / (BODY_SIZE * 1.05)))
        for i, line in enumerate(wrap_cjk(p.get("claim", ""), max_chars)):
            doc.label(x + 12, y + 58 + i * (BODY_SIZE + 7), line,
                      layer="body", size=BODY_SIZE)

    # encodings: one swatch row inside its panel, under the claim block
    by_panel: dict[str, list[dict]] = {}
    for i, e in enumerate(wo["encodings"]):
        by_panel.setdefault(e["panel"], []).append(e)
    for pid, encs in by_panel.items():
        if pid not in rects:
            raise ValueError("encoding references unknown panel %s" % pid)
        x, y, w, h = rects[pid]
        n = len(encs)
        cw = (w - 24 - (n - 1) * 8) / n
        ey = y + 210
        for i, e in enumerate(encs):
            doc.box(x + 12 + i * (cw + 8), ey, cw, 32,
                    "%s%s" % (e.get("value", ""), e.get("unit", "")),
                    layer="encodings", fill=str(e.get("color", "#cccccc")),
                    source=str(e.get("quote", "")),
                    data={"encoding-id": "E%02d" % (i + 1), "panel": pid,
                          "target": e.get("target", ""),
                          "value": e.get("value", ""),
                          "unit": e.get("unit", "")})

    # entities: chips anchored to each panel's bottom
    ents_by_panel: dict[str, list[dict]] = {}
    for e in wo["entities"]:
        ents_by_panel.setdefault(e["in"], []).append(e)
    for pid, ents in ents_by_panel.items():
        if pid not in rects:
            raise ValueError("entity references unknown panel %s" % pid)
        x, y, w, h = rects[pid]
        for i, e in enumerate(ents):
            label = str(e.get("label", ""))
            cw = min(w - 24, 14 * len(label) + 20)
            cy = y + h - 46 - i * 36
            doc.box(x + 12, cy, cw, 28, label, layer="entities",
                    fill=CHIP_FILL, source=str(e.get("quote", "")),
                    data={"entity-id": e["id"], "in": pid})

    # narrative flow arrows between consecutive reading-order panels
    for a, b in zip(ordered, ordered[1:]):
        (x1, y1), (x2, y2) = side_mid(rects[a["id"]], rects[b["id"]])
        doc.arrow(x1, y1, x2, y2, layer="flow", kind="flow", color="#555",
                  data={"narrative": "%s->%s" % (a["id"], b["id"])})

    if wo.get("legend"):
        doc.legend([(str(l["color"]), str(l["text"])) for l in wo["legend"]],
                   MARGIN, H - 70, layer="legend")

    path = doc.write(out_svg)
    return {"path": path, "elements": len(doc.inventory()),
            "width": W, "height": H,
            "rects": {k: list(v) for k, v in rects.items()},
            "order": [p["id"] for p in ordered]}


def render_raster(wo: dict, meta: dict, out_base: Path) -> list[str]:
    produced = []
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from matplotlib.patches import FancyArrowPatch, Rectangle
    except ImportError:
        return produced
    fname = cjk_font()
    if fname:
        plt.rcParams["font.sans-serif"] = [fname, "DejaVu Sans"]
        plt.rcParams["axes.unicode_minus"] = False
    W, H = meta["width"], meta["height"]
    fig, ax = plt.subplots(figsize=(W / 100, H / 100))
    ax.set_xlim(0, W)
    ax.set_ylim(H, 0)
    ax.axis("off")
    ax.set_title(str(wo.get("title", "")), fontsize=13)
    rects = {k: tuple(v) for k, v in meta["rects"].items()}

    def rtext(x, y, s, size, color="#222", ha="left", weight="normal"):
        ax.text(x, y, s, fontsize=size, color=color, ha=ha, va="center",
                fontweight=weight)

    for p in sorted(wo["panels"], key=lambda q: q.get("order", 0)):
        x, y, w, h = p["pos"]
        ax.add_patch(Rectangle((x, y), w, h, facecolor=PANEL_FILL,
                               edgecolor="#555", linewidth=1.5))
        rtext(x + 10, y + 24, "%s. %s" % (p.get("order", 0),
                                          p.get("title", "")),
              11.5, weight="bold")
        max_chars = max(6, int((w - 24) / (BODY_SIZE * 1.05)))
        for i, line in enumerate(wrap_cjk(p.get("claim", ""), max_chars)):
            rtext(x + 12, y + 54 + i * 19, line, 9.2)
    for pid, encs in _group(wo["encodings"], "panel"):
        x, y, w, h = rects[pid]
        n = len(encs)
        cw = (w - 24 - (n - 1) * 8) / n
        for i, e in enumerate(encs):
            ax.add_patch(Rectangle((x + 12 + i * (cw + 8), y + 210), cw, 32,
                                   facecolor=str(e.get("color", "#ccc")),
                                   edgecolor="#555"))
            rtext(x + 12 + i * (cw + 8) + cw / 2, y + 226,
                  "%s%s" % (e.get("value", ""), e.get("unit", "")),
                  9.5, ha="center", weight="bold")
    for pid, ents in _group(wo["entities"], "in"):
        x, y, w, h = rects[pid]
        for i, e in enumerate(ents):
            label = str(e.get("label", ""))
            cw = min(w - 24, 14 * len(label) + 20)
            cy = y + h - 46 - i * 36
            ax.add_patch(Rectangle((x + 12, cy), cw, 28, facecolor=CHIP_FILL,
                                   edgecolor="#555"))
            rtext(x + 12 + cw / 2, cy + 14, label, 8.5, ha="center")
    ordered = sorted(wo["panels"], key=lambda q: q.get("order", 0))
    for a, b in zip(ordered, ordered[1:]):
        (x1, y1), (x2, y2) = side_mid(rects[a["id"]], rects[b["id"]])
        ax.add_patch(FancyArrowPatch((x1, y1), (x2, y2), arrowstyle="-|>",
                                     mutation_scale=16, color="#555",
                                     linewidth=2, shrinkA=0, shrinkB=0))
    if wo.get("legend"):
        for i, l in enumerate(wo["legend"]):
            yy = H - 70 + i * 22
            ax.add_patch(Rectangle((MARGIN, yy), 18, 14,
                                   facecolor=str(l["color"]), edgecolor="#555"))
            rtext(MARGIN + 24, yy + 8, str(l["text"]), 9)
    fig.tight_layout()
    for ext, dpi in (("png", 300), ("pdf", None)):
        out = Path(str(out_base) + "." + ext)
        try:
            fig.savefig(out, dpi=dpi) if dpi else fig.savefig(out)
            produced.append(str(out))
        except Exception:
            pass
    plt.close(fig)
    return produced


def _group(items: list[dict], key: str) -> list[tuple[str, list[dict]]]:
    out: dict[str, list[dict]] = {}
    for e in items:
        out.setdefault(e.get(key, ""), []).append(e)
    return list(out.items())


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Build the single-page graphical abstract from a workorder.")
    ap.add_argument("--workorder", required=True)
    ap.add_argument("--source", default="")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    wo_path = Path(args.workorder)
    if not wo_path.is_file():
        print("[ga_build] workorder missing: %s" % wo_path, file=sys.stderr)
        return 2
    try:
        wo = load_workorder(wo_path)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print("[ga_build] workorder unreadable/invalid: %s" % exc, file=sys.stderr)
        return 2
    out_base = Path(args.out)
    out_base.parent.mkdir(parents=True, exist_ok=True)

    manifest_path = Path(str(out_base) + "_mapping.json")
    manifest = {
        "tool": "ga_build.py",
        "source": args.source,
        "workorder": str(wo_path),
        "workorder_sha256": sha256_of(wo_path),
        "title": wo.get("title", ""),
        "panels": [{"id": p["id"], "role": p.get("role", ""),
                    "order": p.get("order", 0), "title": p.get("title", ""),
                    "claim": p.get("claim", ""), "quote": p.get("quote", "")}
                   for p in wo["panels"]],
        "entities": wo["entities"],
        "encodings": wo["encodings"],
        "legend": wo.get("legend", []),
        "svg_path": str(out_base) + ".svg",
        "exports": [],
        "export_unavailable": None,
        "text_layered": True,
    }

    def flush():
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2),
                                 encoding="utf-8")

    try:
        meta = build_svg(wo, Path(manifest["svg_path"]))
    except ValueError as exc:
        print("[ga_build] %s" % exc, file=sys.stderr)
        return 2
    manifest.update({"elements": meta["elements"],
                     "canvas": {"width": meta["width"], "height": meta["height"]},
                     "order": meta["order"], "text_layered": True})
    flush()
    produced = render_raster(wo, meta, out_base)
    # the editable SVG is always claimed; PNG/PDF only when the renderer ran
    manifest["exports"] = [manifest["svg_path"]] + produced
    if len(produced) < 2:
        manifest["export_unavailable"] = (
            "matplotlib missing or raster export failed; SVG + workorder + "
            "manifest preserved -- install matplotlib and rerun the same command")
    flush()
    if not Path(manifest["svg_path"]).is_file():
        print("[ga_build] SVG not written", file=sys.stderr)
        return 1
    if manifest["export_unavailable"]:
        print("status=partial exports=%d (export_unavailable: raster renderer "
              "missing); SVG/workorder/manifest preserved" % len(produced))
        return 1
    print("status=ok exports=%d (%s) elements=%d" % (
        len(produced) + 1, ", ".join(Path(p).name for p in produced),
        meta["elements"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
