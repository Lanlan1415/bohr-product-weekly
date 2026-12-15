#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""figure_build.py -- apparatus ledger -> layered SVG + PNG/PDF exports.

The illustration-04 chain (apparatus_and_technical_route lane): the agent
writes ONE structured workorder, /app/work/ledger.json (parts / flows /
steps, every entry bound to a verbatim source quote); this script builds
the rest deterministically:

  1. SVG (pure stdlib via svg_draw.py): named layers parts/flows/steps/
     legend, real <text> (never outlined), every element carries
     data-node-id / data-from / data-to / data-medium / data-source
     provenance. The SVG IS the editable source file.
  2. PNG (300 dpi) + PDF: the same element list re-drawn with matplotlib
     patches (savefig path). matplotlib is OPTIONAL -- when missing the SVG
     and mapping are still written and export_unavailable is recorded
     (honest partial, never a fabricated figure).
  3. mapping manifest: every drawn part/flow/step with its quote binding +
     export paths, the input for apparatus_check.py.

Ledger schema (agent writes; unknown fields rejected by the audit):
  {"title": str, "canvas": {"width": int, "height": int},
   "parts":  [{"id","label","source", "pos":[x,y,w,h] optional, "isolated": bool optional}],
   "flows":  [{"from","to","medium","source", "label" optional}],
   "steps":  [{"no","label","source"}]}        # medium: material|energy|info

Usage:
  python3 figure_build.py --ledger /app/work/ledger.json \
      --source /app/work/source.txt --out /app/output/apparatus
    -> /app/output/apparatus.svg / .png / .pdf / apparatus_mapping.json
Exit 0 = SVG + both raster exports written; 1 = SVG+mapping only
(export_unavailable recorded); 2 = usage / unreadable ledger.
Re-running the same command after a ledger edit regenerates the figure from
the new ledger (source-preserving edit; never hand-paint the SVG).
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

MEDIA = {
    "material": {"color": "#7d6608", "dash": "", "zh": "物料流（实线）"},
    "energy": {"color": "#b9770e", "dash": "6,4", "zh": "能量流（虚线）"},
    "info": {"color": "#2471a3", "dash": "2,3", "zh": "信息流（点线）"},
}
CJK_FONTS = ["Noto Sans CJK SC", "Noto Sans CJK JP", "Source Han Sans SC",
             "WenQuanYi Zen Hei", "Microsoft YaHei", "SimHei", "PingFang SC",
             "Arial Unicode MS"]
MARGIN = 30


def load_ledger(path: Path) -> dict:
    ledger = json.loads(path.read_text(encoding="utf-8-sig"))
    for key, typ in (("parts", list), ("flows", list), ("steps", list)):
        if not isinstance(ledger.get(key), typ):
            raise ValueError("ledger.%s must be a list" % key)
    return ledger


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


def auto_pos(parts: list[dict], width: int, height: int) -> None:
    """Grid layout for parts without explicit pos (top-left to bottom-right)."""
    free = [p for p in parts if not p.get("pos")]
    if not free:
        return
    cols = max(1, min(3, (len(free) + 1) // 2))
    rows = (len(free) + cols - 1) // cols
    zone_h = height - 2 * MARGIN - (110 if _has_steps_hint(parts) else 0)
    cw = (width - 2 * MARGIN) / cols
    ch = zone_h / max(1, rows)
    w, h = min(cw - 40, 200), min(ch - 40, 80)
    for i, p in enumerate(free):
        r, c = divmod(i, cols)
        p["pos"] = [round(MARGIN + c * cw + (cw - w) / 2, 1),
                    round(MARGIN + r * ch + (ch - h) / 2, 1), round(w, 1), round(h, 1)]


def _has_steps_hint(parts: list[dict]) -> bool:
    return False  # step strip sizing is decided by the caller via canvas height


def edge_anchor(a: tuple, b: tuple) -> tuple[tuple, tuple]:
    """Border intersection points of the center-to-center line for two rects."""
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    acx, acy = ax + aw / 2, ay + ah / 2
    bcx, bcy = bx + bw / 2, by + bh / 2
    dx, dy = bcx - acx, bcy - acy
    if abs(dx) >= abs(dy) and dx != 0:
        x1 = ax + aw if dx > 0 else ax           # leave the source border
        y1 = acy + (dy / abs(dx)) * (abs(x1 - acx))
        x2 = bx if dx > 0 else bx + bw           # enter the target border
        y2 = bcy - (dy / abs(dx)) * (abs(x2 - bcx))
    elif dx == 0 and dy == 0:
        return (acx, acy), (bcx, bcy)
    else:
        y1 = ay + ah if dy > 0 else ay
        x1 = acx + (dx / abs(dy)) * (abs(y1 - acy))
        y2 = by if dy > 0 else by + bh
        x2 = bcx - (dx / abs(dy)) * (abs(y2 - bcy))
    return (x1, y1), (x2, y2)


def build_svg(ledger: dict, out_svg: Path) -> dict:
    W = int(ledger.get("canvas", {}).get("width", 1000))
    H = int(ledger.get("canvas", {}).get("height", 750))
    parts, flows, steps = ledger["parts"], ledger["flows"], ledger["steps"]
    auto_pos(parts, W, H)
    ids = [p["id"] for p in parts]
    if len(set(ids)) != len(ids):
        raise ValueError("duplicate part id in ledger")
    rects = {p["id"]: tuple(p["pos"]) for p in parts}

    doc = SvgDoc(W, H, title=str(ledger.get("title", "apparatus")))

    # parts layer
    for p in parts:
        x, y, w, h = p["pos"]
        doc.box(x, y, w, h, str(p["label"]), layer="parts",
                source=str(p.get("source", "")),
                data={"node-id": p["id"]})

    # flows layer
    used_media = []
    for f in flows:
        if f["from"] not in rects or f["to"] not in rects:
            raise ValueError("flow references unknown part: %s->%s"
                             % (f["from"], f["to"]))
        medium = f["medium"] if f["medium"] in MEDIA else "material"
        if medium not in used_media:
            used_media.append(medium)
        (x1, y1), (x2, y2) = edge_anchor(rects[f["from"]], rects[f["to"]])
        doc.arrow(x1, y1, x2, y2, label=str(f.get("label", "")), layer="flows",
                  kind="flow", dash=MEDIA[medium]["dash"],
                  color=MEDIA[medium]["color"],
                  source=str(f.get("source", "")),
                  data={"from": f["from"], "to": f["to"], "medium": medium})

    # steps strip (technical route): numbered boxes along the bottom margin
    if steps:
        strip_y = H - 78
        n = len(steps)
        gap = 18
        bw = (W - 2 * MARGIN - (n - 1) * gap) / n
        for i, s in enumerate(sorted(enumerate(steps, 1),
                                     key=lambda t: t[1].get("no", t[0]))):
            no = s[1].get("no", i + 1)
            s = s[1]
            x = MARGIN + i * (bw + gap)
            doc.box(x, strip_y, bw, 52, "%s. %s" % (no, s["label"]),
                    layer="steps", font=12, source=str(s.get("source", "")),
                    data={"node-id": "STEP-%s" % no, "step": no})
            if i:
                doc.arrow(x - gap, strip_y + 26, x, strip_y + 26, layer="steps",
                          kind="flow", color="#555",
                          data={"step-edge": "route"})
    used_media = [m for m in ("material", "energy", "info") if m in used_media]
    if used_media:
        doc.legend([(MEDIA[m]["color"], MEDIA[m]["zh"]) for m in used_media],
                   W - 240, MARGIN + 8, layer="legend")

    path = doc.write(out_svg)
    return {"path": path, "elements": len(doc.inventory()),
            "text_layered": True, "media_used": used_media,
            "rects": {k: list(v) for k, v in rects.items()},
            "width": W, "height": H}


def render_raster(ledger: dict, meta: dict, out_base: Path) -> list[str]:
    """Re-draw the same element list with matplotlib patches -> PNG + PDF."""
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

    def draw_box(x, y, w, h, label, fc="#d6eaf8", fs=14):
        ax.add_patch(Rectangle((x, y), w, h, facecolor=fc, edgecolor="#555",
                               linewidth=1.5))
        ax.text(x + w / 2, y + h / 2, label, ha="center", va="center",
                fontsize=fs * 0.72)

    for p in ledger["parts"]:
        x, y, w, h = p["pos"]
        draw_box(x, y, w, h, str(p["label"]))
    for f in ledger["flows"]:
        medium = f["medium"] if f["medium"] in MEDIA else "material"
        (x1, y1), (x2, y2) = edge_anchor(tuple(meta["rects"][f["from"]]),
                                         tuple(meta["rects"][f["to"]]))
        ax.add_patch(FancyArrowPatch(
            (x1, y1), (x2, y2), arrowstyle="-|>", mutation_scale=14,
            color=MEDIA[medium]["color"],
            linestyle=("--" if medium == "energy" else
                       ":" if medium == "info" else "-"),
            linewidth=2, shrinkA=0, shrinkB=0))
        if f.get("label"):
            ax.text((x1 + x2) / 2, (y1 + y2) / 2 - 6, str(f["label"]),
                    ha="center", va="bottom", fontsize=8.5,
                    color=MEDIA[medium]["color"])
    if ledger["steps"]:
        strip_y = H - 78
        n = len(ledger["steps"])
        gap = 18
        bw = (W - 2 * MARGIN - (n - 1) * gap) / n
        for i, s in enumerate(sorted(enumerate(ledger["steps"], 1),
                                     key=lambda t: t[1].get("no", t[0]))):
            no = s[1].get("no", i + 1)
            s = s[1]
            x = MARGIN + i * (bw + gap)
            draw_box(x, strip_y, bw, 52, "%s. %s" % (no, s["label"]),
                     fc="#fcf3cf", fs=12)
            if i:
                ax.add_patch(FancyArrowPatch((x - gap, strip_y + 26), (x, strip_y + 26),
                                             arrowstyle="-|>", mutation_scale=12,
                                             color="#555", linewidth=1.6,
                                             shrinkA=0, shrinkB=0))
    m0 = MARGIN + 8
    for j, m in enumerate(meta["media_used"]):
        yy = m0 + j * 22
        ax.add_patch(Rectangle((W - 240, yy), 18, 14,
                               facecolor=MEDIA[m]["color"], edgecolor="#555"))
        ax.text(W - 216, yy + 12, MEDIA[m]["zh"], fontsize=9)
    ax.set_title(str(ledger.get("title", "")), fontsize=12)
    fig.tight_layout()
    for ext, dpi in (("png", 300), ("pdf", None)):
        out = Path(str(out_base) + "." + ext)
        try:
            if dpi:
                fig.savefig(out, dpi=dpi)
            else:
                fig.savefig(out)
            produced.append(str(out))
        except Exception:
            pass
    plt.close(fig)
    return produced


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Build the apparatus/route figure from a source-bound ledger.")
    ap.add_argument("--ledger", required=True, help="ledger.json workorder")
    ap.add_argument("--source", default="", help="source.txt (quote provenance)")
    ap.add_argument("--out", required=True, help="output base path, e.g. /app/output/apparatus")
    args = ap.parse_args()

    ledger_path = Path(args.ledger)
    if not ledger_path.is_file():
        print("[figure_build] ledger missing: %s" % ledger_path, file=sys.stderr)
        return 2
    try:
        ledger = load_ledger(ledger_path)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print("[figure_build] ledger unreadable/invalid: %s" % exc, file=sys.stderr)
        return 2
    out_base = Path(args.out)
    out_base.parent.mkdir(parents=True, exist_ok=True)

    # early flush: the manifest exists before any rendering attempt
    manifest_path = Path(str(out_base) + "_mapping.json")
    manifest = {
        "tool": "figure_build.py",
        "source": args.source,
        "ledger": str(ledger_path),
        "ledger_sha256": sha256_of(ledger_path),
        "title": ledger.get("title", ""),
        "parts": [{"id": p["id"], "label": p["label"], "source": p.get("source", ""),
                   "isolated": bool(p.get("isolated"))} for p in ledger["parts"]],
        "flows": [{"from": f["from"], "to": f["to"], "medium": f["medium"],
                   "label": f.get("label", ""), "source": f.get("source", "")}
                  for f in ledger["flows"]],
        "steps": [{"no": s.get("no", i + 1), "label": s["label"],
                   "source": s.get("source", "")}
                  for i, s in enumerate(ledger["steps"])],
        "svg_path": str(out_base) + ".svg",
        "exports": [],
        "export_unavailable": None,
        "text_layered": True,
    }

    def flush():
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2),
                                 encoding="utf-8")

    try:
        meta = build_svg(ledger, Path(manifest["svg_path"]))
    except ValueError as exc:
        print("[figure_build] %s" % exc, file=sys.stderr)
        return 2
    manifest.update({"elements": meta["elements"], "media_used": meta["media_used"],
                     "canvas": {"width": meta["width"], "height": meta["height"]},
                     "text_layered": True})
    flush()
    produced = render_raster(ledger, meta, out_base)
    # the editable SVG is always claimed; PNG/PDF only when the renderer ran
    manifest["exports"] = [manifest["svg_path"]] + produced
    if len(produced) < 2:
        manifest["export_unavailable"] = (
            "matplotlib missing or raster export failed; SVG + ledger + mapping "
            "preserved -- install matplotlib and rerun the same command")
    flush()
    if not Path(manifest["svg_path"]).is_file():
        print("[figure_build] SVG not written", file=sys.stderr)
        return 1
    if manifest["export_unavailable"]:
        print("status=partial exports=%d (export_unavailable: raster renderer "
              "missing); SVG/ledger/mapping preserved" % len(produced))
        return 1
    print("status=ok exports=%d (%s) elements=%d" % (
        len(produced) + 1, ", ".join(Path(p).name for p in produced),
        meta["elements"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
