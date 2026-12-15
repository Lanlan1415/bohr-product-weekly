#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""make_figure.py -- pathway ledger+layout -> layered SVG + PNG/PDF exports.

The illustration-03 chain, step "you only write ledger.json+layout.json; the
script builds the rest". Inputs:

  ledger.json  entities[{id,label,etype,compartment,source,quote}]
               relations[{id,from,to,verb,source,quote}]   (VERB, not kind!)
               synonyms{alias: canonical}                  (optional naming floor)
               The arrow kind is DERIVED from the verb via semantics.py --
               an unknown verb is a build error (refuse to guess).
  layout.json  entities{id:{x,y,w,h}}, panels[{x,y,w,h,title,compartment}],
               legend[{color,text=etype}], legend:{x,y}, canvas:{width,height}
               Every entity compartment must have a matching panel (receptor
               on the membrane, transcription factor in the nucleus, ...).

Outputs (under --out base):
  <base>.svg            editable layered source (svg_draw.py: named groups,
                        real <text>, data-source + data-entity/data-rel/
                        data-verb provenance on every element)
  <base>.png/.pdf       preview exports rendered from the SAME ledger+layout
                        via matplotlib (OPTIONAL renderer; 300 dpi PNG + vector
                        PDF). Missing renderer -> export_unavailable recorded,
                        SVG + ledger remain the honest deliverable (partial).
  <base>_inventory.json element list + export paths for result.json provenance

Exit codes: 0 = SVG + exports written; 1 = exports unavailable (SVG+inventory
still written); 2 = build error (unreadable / unknown ids / unknown verb /
entity without compartment / compartment without panel / etype without legend
entry / relation endpoints not in ledger -- refuse to draw ghosts).
Same command re-run after a ledger/layout edit regenerates the figure
(source-preserving edit; never hand-paint the SVG).

Pure stdlib except the optional matplotlib render. No network.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from svg_draw import SvgDoc
from semantics import kind_of

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

CJK_FONTS = ["Noto Sans CJK SC", "Noto Sans CJK JP", "Source Han Sans SC",
             "WenQuanYi Zen Hei", "Microsoft YaHei", "SimHei", "PingFang SC",
             "Arial Unicode MS"]


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def cjk_font_rcparams(plt) -> str:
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


def clip_to_rect(cx: float, cy: float, tx: float, ty: float,
                 x: float, y: float, w: float, h: float, pad: float = 3.0):
    """Anchor point on the rect boundary (padded) on the segment center->target."""
    dx, dy = tx - cx, ty - cy
    if dx == 0 and dy == 0:
        return cx, cy
    lo, hi = x - pad, x + w + pad
    bo, bo2 = y - pad, y + h + pad
    ts = []
    if dx != 0:
        ts.append(max((lo - cx) / dx, (hi - cx) / dx))
    if dy != 0:
        ts.append(max((bo - cy) / dy, (bo2 - cy) / dy))
    t = min(t for t in ts if t > 0)
    return cx + dx * t, cy + dy * t


def build(ledger: dict, layout: dict, out_base: str) -> tuple:
    ents = {e["id"]: e for e in ledger.get("entities", [])}
    if len(ents) != len(ledger.get("entities", [])):
        raise ValueError("duplicate entity id in ledger")
    rects = layout.get("entities", {})
    missing = sorted(set(ents) - set(rects))
    unknown = sorted(set(rects) - set(ents))
    if missing:
        raise ValueError("layout missing rect for entities: %s" % ", ".join(missing))
    if unknown:
        raise ValueError("layout has rects for unknown entity ids: %s" % ", ".join(unknown))

    panels = layout.get("panels", [])
    compartments = {p.get("compartment") for p in panels}
    if any(not c for c in compartments):
        raise ValueError("every panel needs a compartment field")
    for e in ledger.get("entities", []):
        if not e.get("compartment"):
            raise ValueError("entity %s (%s) has no compartment -- pathway "
                             "location is part of the mechanism statement"
                             % (e.get("id"), e.get("label")))
        if e["compartment"] not in compartments:
            raise ValueError("entity %s compartment %r has no matching panel "
                             "(panels declare: %s)"
                             % (e.get("id"), e["compartment"], sorted(compartments)))
    legend = layout.get("legend", [])
    colors = {e.get("text"): e.get("color") for e in legend}
    for e in ledger.get("entities", []):
        if e.get("etype") not in colors:
            raise ValueError("etype %r has no legend entry (legend.text must "
                             "enumerate every entity etype)" % e.get("etype"))
    by_label = {e["label"]: e for e in ledger.get("entities", [])}

    W = int(layout.get("canvas", {}).get("width", 1000))
    H = int(layout.get("canvas", {}).get("height", 750))
    doc = SvgDoc(W, H, title=str(ledger.get("figure", "pathway")))
    if ledger.get("figure"):
        doc.label(20, 24, str(ledger["figure"]), layer="title", size=15)

    for p in panels:
        doc.panel(p["x"], p["y"], p["w"], p["h"],
                  str(p.get("title", p.get("compartment", ""))), layer="panels")

    for e in ledger.get("entities", []):
        r = rects[e["id"]]
        eid = doc.box(r["x"], r["y"], r["w"], r["h"], e["label"], layer="nodes",
                      fill=colors[e.get("etype")], source=e.get("source", ""),
                      data={"entity": e["id"], "etype": e.get("etype", ""),
                            "comp": e.get("compartment", "")})
        _ = eid

    drawn = []
    for rel in ledger.get("relations", []):
        kind = kind_of(rel.get("verb"))
        if kind is None:
            raise ValueError("relation %s verb %r is not in semantics.SEMANTICS "
                             "-- map it explicitly, never guess the arrow kind"
                             % (rel.get("id"), rel.get("verb")))
        src = by_label.get(rel.get("from"))
        dst = by_label.get(rel.get("to"))
        if src is None or dst is None:
            raise ValueError("relation %s endpoints not in ledger entities: %r->%r"
                             % (rel.get("id"), rel.get("from"), rel.get("to")))
        rs, rd = rects[src["id"]], rects[dst["id"]]
        scx, scy = rs["x"] + rs["w"] / 2, rs["y"] + rs["h"] / 2
        dcx, dcy = rd["x"] + rd["w"] / 2, rd["y"] + rd["h"] / 2
        x1, y1 = clip_to_rect(scx, scy, dcx, dcy, rs["x"], rs["y"], rs["w"], rs["h"])
        x2, y2 = clip_to_rect(dcx, dcy, scx, scy, rd["x"], rd["y"], rd["w"], rd["h"])
        doc.arrow(x1, y1, x2, y2, label=str(rel.get("verb", "")), layer="edges",
                  kind=kind, source=rel.get("source", ""),
                  data={"rel": rel["id"], "from": rel["from"], "to": rel["to"],
                        "verb": rel.get("verb", "")})
        drawn.append({"rel": rel["id"], "from": rel["from"], "to": rel["to"],
                      "verb": rel.get("verb", ""), "kind": kind,
                      "x1": round(x1, 1), "y1": round(y1, 1),
                      "x2": round(x2, 1), "y2": round(y2, 1)})

    lp = layout.get("legend_pos", {"x": W - 260, "y": 24})
    doc.legend([(c["color"], str(c["text"])) for c in legend],
               lp.get("x", W - 260), lp.get("y", 24), layer="legend")

    svg_path = Path(out_base + ".svg")
    doc.write(str(svg_path))

    nodes_inv = [{"id": e["id"], "label": e["label"], "etype": e.get("etype", ""),
                  "compartment": e.get("compartment", ""),
                  "rect": rects[e["id"]]} for e in ledger.get("entities", [])]
    inventory = {"svg": str(svg_path), "canvas": {"width": W, "height": H},
                 "legend": legend, "nodes": nodes_inv, "edges": drawn,
                 "exports": [], "export_unavailable": "", "cjk_font": ""}
    produced = render_previews(ledger, layout, out_base, inventory)
    inventory["exports"] = produced
    inv_path = Path(out_base + "_inventory.json")
    inv_path.parent.mkdir(parents=True, exist_ok=True)
    inv_path.write_text(json.dumps(inventory, ensure_ascii=False, indent=2) + "\n",
                        encoding="utf-8")
    return inventory, produced


def render_previews(ledger: dict, layout: dict, out_base: str,
                    inventory: dict) -> list:
    """Render PNG(300dpi)+PDF from the SAME ledger+layout via matplotlib.
    Optional renderer: on absence/failure record export_unavailable, keep SVG."""
    produced = []
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from matplotlib.patches import Rectangle
    except Exception as exc:
        inventory["export_unavailable"] = "matplotlib missing (%s); SVG+ledger kept" % exc.__class__.__name__
        return produced
    try:
        inventory["cjk_font"] = cjk_font_rcparams(plt)
        W, H = inventory["canvas"]["width"], inventory["canvas"]["height"]
        fig = plt.figure(figsize=(W / 100.0, H / 100.0), dpi=300)
        ax = fig.add_axes([0, 0, 1, 1])
        ax.set_xlim(0, W)
        ax.set_ylim(H, 0)  # SVG y-down coordinates map 1:1
        ax.axis("off")
        K = 72.0 / 100.0  # svg px -> points at figsize W/100

        for p in layout.get("panels", []):
            ax.add_patch(Rectangle((p["x"], p["y"]), p["w"], p["h"], fill=False,
                                   edgecolor="#999999", linewidth=1,
                                   linestyle=(0, (3, 3))))
            ttl = str(p.get("title") or p.get("compartment") or "")
            if ttl:
                ax.text(p["x"] + 6, p["y"] + 16, ttl, fontsize=13 * K,
                        color="#555555", fontweight="bold", va="center")
        legend = layout.get("legend", [])
        lp = layout.get("legend_pos", {"x": W - 260, "y": 24})
        for i, ent in enumerate(legend):
            yy = lp["y"] + i * 22
            ax.add_patch(Rectangle((lp["x"], yy), 18, 14, facecolor=ent["color"],
                                   edgecolor="#555555", linewidth=0.8))
            ax.text(lp["x"] + 24, yy + 7, str(ent["text"]), fontsize=12 * K,
                    va="center")
        rects = layout.get("entities", {})
        colors = {e.get("text"): e.get("color") for e in legend}
        for e in ledger.get("entities", []):
            r = rects[e["id"]]
            ax.add_patch(Rectangle((r["x"], r["y"]), r["w"], r["h"],
                                   facecolor=colors[e.get("etype")],
                                   edgecolor="#555555", linewidth=1.5))
            ax.text(r["x"] + r["w"] / 2, r["y"] + r["h"] / 2, e["label"],
                    fontsize=14 * K, ha="center", va="center", color="#111111")

        def head(kind, x1, y1, x2, y2):
            if kind == "activ":
                ax.annotate("", xy=(x2, y2), xytext=(x1, y1),
                            arrowprops=dict(arrowstyle="-|>", color="#333333",
                                            lw=2, shrinkA=0, shrinkB=0,
                                            mutation_scale=16))
            elif kind == "flow":
                ax.annotate("", xy=(x2, y2), xytext=(x1, y1),
                            arrowprops=dict(arrowstyle="->", color="#7d6608",
                                            lw=2, shrinkA=0, shrinkB=0,
                                            mutation_scale=16))
            elif kind == "inhib":
                ax.add_line(plt.Line2D([x1, x2], [y1, y2], color="#333333", lw=2))
                dx, dy = x2 - x1, y2 - y1
                n = (dx * dx + dy * dy) ** 0.5 or 1.0
                px, py = -dy / n, dx / n
                ax.add_line(plt.Line2D([x2 - 6 * px, x2 + 6 * px],
                                       [y2 - 6 * py, y2 + 6 * py],
                                       color="#c0392b", lw=2.4))
            else:  # bind
                ax.add_line(plt.Line2D([x1, x2], [y1, y2], color="#333333", lw=2))
                ax.plot([x2], [y2], marker="o", ms=6, color="#2471a3")

        for rel in ledger.get("relations", []):
            d = next(e for e in inventory["edges"] if e["rel"] == rel["id"])
            head(d["kind"], d["x1"], d["y1"], d["x2"], d["y2"])
            if rel.get("verb"):
                ax.text((d["x1"] + d["x2"]) / 2, (d["y1"] + d["y2"]) / 2 - 6,
                        str(rel["verb"]), fontsize=12 * K, ha="center",
                        va="center", color="#555555")
        png, pdf = Path(out_base + ".png"), Path(out_base + ".pdf")
        png.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(str(png), dpi=300)
        fig.savefig(str(pdf))
        plt.close(fig)
        produced = [str(png), str(pdf), str(Path(out_base + ".svg"))]
    except Exception as exc:  # render failure must never fake success
        inventory["export_unavailable"] = "render failed: %s" % exc
        produced = []
    return produced


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Build layered SVG + PNG/PDF exports from pathway ledger+layout.")
    ap.add_argument("--ledger", required=True)
    ap.add_argument("--layout", required=True)
    ap.add_argument("--out", required=True, help="output base path, e.g. /app/output/fig")
    args = ap.parse_args()
    try:
        ledger = load_json(Path(args.ledger))
    except (OSError, ValueError) as exc:
        print("[make_figure] ledger unreadable: %s" % exc, file=sys.stderr)
        return 2
    try:
        layout = load_json(Path(args.layout))
    except (OSError, ValueError) as exc:
        print("[make_figure] layout unreadable: %s" % exc, file=sys.stderr)
        return 2
    try:
        inventory, produced = build(ledger, layout, args.out)
    except ValueError as exc:
        print("[make_figure] build error: %s" % exc, file=sys.stderr)
        return 2
    if inventory["export_unavailable"]:
        print("svg=%s exports=0 (%s)" % (inventory["svg"],
                                         inventory["export_unavailable"]))
        return 1
    print("svg=%s exports=%d" % (inventory["svg"], len(produced)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
