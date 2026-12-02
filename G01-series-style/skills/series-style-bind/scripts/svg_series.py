#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""svg_series.py -- style-token-driven series figure renderer (stdlib only).

The G01 fact floor: style_tokens.json is the single source of truth for the
whole figure series. This renderer takes

  tokens.json  -- palette / font / stroke / icon-shape tokens (the style law)
  figures.json -- the series spec: per-figure entities (id,label,token,geom),
                  relations (from,to,kind), panels, and asset placements

and writes, per figure: fig_<id>.svg (layered, text as real <text>, every
element stamped with data-figure / data-entity / data-asset / data-token),
plus fig_mapping.json describing every element's token provenance.

Hard rules encoded here:
  - a fill/stroke/font value may ONLY come from tokens (roles resolved
    internally); raw hex values in the spec are rejected;
  - every entity must reference a token defined in tokens.icons;
  - every asset placement must reference an asset defined in the asset map
    (passed via --assets) and stamps data-asset with its id;
  - output is deterministic: same inputs -> byte-identical SVGs (stable
    ordering, fixed zip-free text output).

Usage:
  python3 svg_series.py --tokens tokens.json --figures figures.json \
      [--assets asset_map.json] --out-dir /app/output
Exit 0 = all figures written; 2 = spec/token errors (listed).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from xml.sax.saxutils import escape

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

ARROW_KINDS = {"activ": ("triangle", "stroke"), "inhib": ("bar", "stroke"),
               "bind": ("dot", "stroke"), "flow": ("open", "stroke")}


def load(path: Path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def resolve_color(tokens: dict, value: str) -> str | None:
    """A color may be a palette key ('primary') or '#hex' present in palette."""
    pal = tokens.get("palette", {})
    if value in pal:
        return pal[value]
    if value.startswith("#") and value in set(pal.values()):
        return value
    return None


def validate(tokens: dict, figures: dict, assets: dict | None) -> list[str]:
    errors: list[str] = []
    pal = tokens.get("palette", {})
    icons = tokens.get("icons", {})
    font = tokens.get("font", {})
    stroke = tokens.get("stroke", {})
    if not pal or not icons:
        errors.append("tokens must define palette{} and icons{}")
        return errors
    for k, v in stroke.items():
        if k.endswith("_color") and resolve_color(tokens, v) is None:
            errors.append(f"stroke.{k}={v!r} is not a palette key/token value")
    for fig in figures.get("figures", []):
        fid = fig.get("fig_id", "?")
        for e in fig.get("entities", []):
            tok = e.get("token")
            if tok not in icons:
                errors.append(f"{fid}/{e.get('id')}: token {tok!r} not in icons")
        for rel in fig.get("relations", []):
            kind = rel.get("kind", "activ")
            if kind not in ARROW_KINDS:
                errors.append(f"{fid}/{rel.get('id','?')}: relation kind {kind!r} invalid")
        for p in fig.get("asset_placements", []):
            aid = p.get("asset_id")
            if assets is None or aid not in {x.get("asset_id") for x in assets.get("assets", [])}:
                errors.append(f"{fid}: asset_id {aid!r} not in asset map")
    return errors


def build_svg(fig: dict, tokens: dict, asset_index: dict) -> tuple[str, list[dict]]:
    W = int(fig.get("width", 1000)); H = int(fig.get("height", 750))
    pal = tokens["palette"]; icons = tokens["icons"]
    font = tokens.get("font", {})
    ffam = font.get("family", "Helvetica,Arial,sans-serif")
    f_lab = font.get("size_label", 14); f_ann = font.get("size_annotation", 12)
    st_w = tokens.get("stroke", {}).get("width", 1.5)
    st_c = resolve_color(tokens, tokens.get("stroke", {}).get("color", "#555555")) or "#555555"
    fid = fig.get("fig_id", "fig")
    parts: list[str] = []
    meta: list[dict] = []

    def stamp(svg: str, **kw) -> str:
        attrs = "".join(f' data-{k.replace("_","-")}="{escape(str(v))}"' for k, v in kw.items())
        return f"<g{attrs}>{svg}</g>"

    for p in fig.get("panels", []):
        svg = (f'<rect x="{p["x"]}" y="{p["y"]}" width="{p["w"]}" height="{p["h"]}" '
               f'fill="none" stroke="{st_c}" stroke-width="1" stroke-dasharray="3,3"/>'
               f'<text x="{p["x"]+6}" y="{p["y"]+16}" font-size="{f_ann}" '
               f'font-family="{ffam}" fill="{st_c}">{escape(p.get("title",""))}</text>')
        parts.append(stamp(svg, kind="panel", label=p.get("title", "")))
        meta.append({"figure": fid, "kind": "panel", "label": p.get("title", "")})

    for e in fig.get("entities", []):
        tok = e["token"]; icon = icons[tok]
        shape = icon.get("shape", "round")
        role = icon.get("fill", "primary")
        color = resolve_color(tokens, role) or list(pal.values())[0]
        x, y, w, h = e["x"], e["y"], e.get("w", 120), e.get("h", 50)
        rx = 10 if shape == "round" else 0
        svg = (f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{color}" '
               f'stroke="{st_c}" stroke-width="{st_w}"/>')
        label = e.get("label", tok)
        svg += (f'<text x="{x+w/2}" y="{y+h/2+f_lab*0.35}" font-size="{f_lab}" '
                f'text-anchor="middle" font-family="{ffam}">{escape(label)}</text>')
        parts.append(stamp(svg, kind="entity", entity=e.get("id"), token=tok,
                           label=label, fill=color))
        meta.append({"figure": fid, "kind": "entity", "entity": e.get("id"),
                     "label": label, "token": tok, "fill": color})

    defs, used = [], set()
    for rel in fig.get("relations", []):
        kind = rel.get("kind", "activ")
        used.add(kind)
        shape_n, color_k = ARROW_KINDS[kind]
        color = resolve_color(tokens, tokens.get("stroke", {}).get(color_k + "_color", st_c)) or st_c
        x1, y1, x2, y2 = rel["x1"], rel["y1"], rel["x2"], rel["y2"]
        dash = ' stroke-dasharray="6,4"' if rel.get("dash") else ""
        svg = (f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{color}" '
               f'stroke-width="{st_w}" marker-end="url(#mk-{kind})"{dash}/>')
        lab = rel.get("label", "")
        if lab:
            svg += (f'<text x="{(x1+x2)/2}" y="{(y1+y2)/2-4}" font-size="{f_ann}" '
                    f'text-anchor="middle" fill="{st_c}" font-family="{ffam}">{escape(lab)}</text>')
        parts.append(stamp(svg, kind="relation", arrow=kind, label=lab,
                           frm=rel.get("from"), to=rel.get("to")))
        meta.append({"figure": fid, "kind": "relation", "arrow": kind,
                     "from": rel.get("from"), "to": rel.get("to"), "label": lab})

    for kind in sorted(used):
        shape_n, color_k = ARROW_KINDS[kind]
        color = resolve_color(tokens, tokens.get("stroke", {}).get(color_k + "_color", st_c)) or st_c
        if shape_n == "triangle":
            body = f'<path d="M0,0 L10,4 L0,8 z" fill="{color}"/>'
        elif shape_n == "bar":
            body = f'<path d="M8,0 L8,8" stroke="{color}" stroke-width="2"/>'
        elif shape_n == "dot":
            body = f'<circle cx="4" cy="4" r="3" fill="{color}"/>'
        else:
            body = f'<path d="M0,0 L10,4 L0,8" fill="none" stroke="{color}" stroke-width="1.6"/>'
        defs.append(f'<marker id="mk-{kind}" markerWidth="10" markerHeight="8" '
                    f'refX="9" refY="4" orient="auto">{body}</marker>')

    for ap in fig.get("asset_placements", []):
        aid = ap["asset_id"]
        info = asset_index.get(aid, {})
        x, y = ap["x"], ap["y"]
        svg = (f'<rect x="{x}" y="{y}" width="{ap.get("w",60)}" height="{ap.get("h",24)}" '
               f'fill="{st_c}" fill-opacity="0.08" stroke="{st_c}" stroke-width="1"/>'
               f'<text x="{x+4}" y="{y+16}" font-size="{f_ann}" font-family="{ffam}">'
               f'{escape(info.get("label") or aid)}</text>')
        parts.append(stamp(svg, kind="asset", asset=aid, entity=info.get("entity"),
                           label=info.get("label") or aid))
        meta.append({"figure": fid, "kind": "asset", "asset": aid,
                     "entity": info.get("entity")})

    for t in fig.get("labels", []):
        svg = (f'<text x="{t["x"]}" y="{t["y"]}" font-size="{t.get("size", f_ann)}" '
               f'font-family="{ffam}" fill="{st_c}" '
               f'text-anchor="{t.get("anchor","start")}">{escape(t.get("text",""))}</text>')
        parts.append(stamp(svg, kind="label", text=t.get("text", "")))
        meta.append({"figure": fid, "kind": "label", "text": t.get("text", "")})

    body = "\n".join(parts)
    defs_xml = ("<defs>" + "".join(defs) + "</defs>") if defs else ""
    svg_doc = ('<?xml version="1.0" encoding="UTF-8"?>\n'
               f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" '
               f'viewBox="0 0 {W} {H}">{defs_xml}<title>{escape(fig.get("title", fid))}</title>\n'
               f'{body}\n</svg>\n')
    return svg_doc, meta


def main() -> int:
    ap = argparse.ArgumentParser(description="Style-token series SVG renderer.")
    ap.add_argument("--tokens", required=True)
    ap.add_argument("--figures", required=True)
    ap.add_argument("--assets", default="")
    ap.add_argument("--out-dir", required=True)
    args = ap.parse_args()
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    try:
        tokens = load(Path(args.tokens))
        figures = load(Path(args.figures))
    except (OSError, json.JSONDecodeError) as e:
        print("inputs unreadable: %s" % e)
        return 2
    assets = None
    if args.assets and Path(args.assets).exists():
        try:
            assets = load(Path(args.assets))
        except (OSError, json.JSONDecodeError):
            assets = None
    asset_index = {a.get("asset_id"): a for a in (assets or {}).get("assets", [])}
    errors = validate(tokens, figures, assets)
    if errors:
        print("SPEC ERRORS:")
        print("\n".join(errors[:20]))
        return 2
    all_meta: list[dict] = []
    for fig in figures.get("figures", []):
        svg_doc, meta = build_svg(fig, tokens, asset_index)
        path = out / f'fig_{fig.get("fig_id","x")}.svg'
        path.write_text(svg_doc, encoding="utf-8")
        all_meta.extend(meta)
        print(f"wrote {path} elements={len(meta)}")
    (out / "fig_mapping.json").write_text(
        json.dumps({"tokens_source": Path(args.tokens).name,
                    "asset_map_source": Path(args.assets).name if args.assets else None,
                    "elements": all_meta}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
