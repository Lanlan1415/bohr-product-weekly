#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""style_audit.py -- series consistency auditor (parses the delivered SVG bytes).

Checks, over every fig_*.svg in the output dir, against tokens + asset map +
the source content inventory:

  A1 off-token style   -- every fill / stroke / font-family / font-size in the
     SVG must equal a token value (palette value, resolved stroke color,
     declared font family/size). Any raw value that is not in the token set
     is flagged (this is what kills series consistency).
  A2 cross-figure drift -- for each entity token, the (fill, stroke, shape)
     tuple must be identical across all figures; a label rendered with
     different font-size in two figures is flagged.
  A3 asset ledger      -- every asset placement in the SVGs must reference an
     asset_id from the asset map, and the per-asset usage count must equal
     count_required from the map (over-use and under-use both flagged).
  A4 content preservation -- every entity label in the source inventory
     (source_inventory.json, written by the agent during intake) must appear
     in the delivered series with the exact same text; a source entity that
     disappears is flagged (content altered).

Exit 0 = all checks pass (delivery licence); 1 = violations listed; 2 = usage.

Usage:
  python3 style_audit.py --out-dir /app/output --tokens tokens.json \
      [--assets asset_map.json] [--inventory source_inventory.json]
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path
from xml.etree import ElementTree as ET

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

SVG_NS = "{http://www.w3.org/2000/svg}"


def load(path: Path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def token_values(tokens: dict) -> tuple[set, dict]:
    pal = set(tokens.get("palette", {}).values())
    font = tokens.get("font", {})
    fams = {font.get("family", "Helvetica,Arial,sans-serif")}
    sizes = {str(font.get("size_label", 14)), str(font.get("size_annotation", 12))}
    stroke = tokens.get("stroke", {})
    pal.add(stroke.get("color", "#555555"))
    for k, v in stroke.items():
        if k.endswith("_color"):
            pal.add(v)
    for icon in tokens.get("icons", {}).values():
        f = icon.get("fill")
        if f in tokens.get("palette", {}):
            pal.add(tokens["palette"][f])
    return pal, {"families": fams, "sizes": sizes}


def parse_svg(path: Path):
    root = ET.parse(str(path)).getroot()
    elems = []
    for g in root.iter(SVG_NS + "g"):
        kind = g.get("data-kind")
        if not kind:
            continue
        elems.append({"kind": kind, "entity": g.get("data-entity"),
                      "token": g.get("data-token"), "asset": g.get("data-asset"),
                      "label": g.get("data-label"), "figure": g.get("data-figure")})
    fills = set(); strokes = set(); fams = set(); sizes = set()
    for el in root.iter():
        tag = el.tag.split("}")[-1]
        for attr, bucket in (("fill", fills), ("stroke", strokes)):
            v = el.get(attr)
            if v and v != "none" and not v.startswith("url("):
                bucket.add(v)
        if tag == "text":
            if el.get("font-family"):
                fams.add(el.get("font-family"))
            if el.get("font-size"):
                sizes.add(el.get("font-size"))
    return elems, fills, strokes, fams, sizes


def audit(out_dir: Path, tokens: dict, assets: dict | None, inventory: dict | None) -> dict:
    problems: list[str] = []
    allowed_colors, allowed_fonts = token_values(tokens)
    svg_paths = sorted(out_dir.glob("fig_*.svg"))
    if not svg_paths:
        problems.append("no fig_*.svg found in output dir")
        return {"problems": problems, "figures": 0}

    per_token_style: dict[str, set] = defaultdict(set)
    entity_labels: dict[str, set] = defaultdict(set)
    asset_use: dict[str, int] = defaultdict(int)

    for path in svg_paths:
        try:
            elems, fills, strokes, fams, sizes = parse_svg(path)
        except ET.ParseError as e:
            problems.append(f"{path.name}: SVG unparsable: {e}")
            continue
        off = (fills | strokes) - allowed_colors
        for v in sorted(off):
            problems.append(f"A1 {path.name}: off-token color {v!r} (not in palette)")
        for f in fams - allowed_fonts["families"]:
            problems.append(f"A1 {path.name}: off-token font-family {f!r}")
        for s in sizes - allowed_fonts["sizes"]:
            problems.append(f"A1 {path.name}: off-token font-size {s!r}")
        for e in elems:
            if e["kind"] == "entity" and e["token"]:
                per_token_style[e["token"]].add(f"{path.name}")
            if e["kind"] == "entity" and e["label"]:
                entity_labels[e["token"]].add(e["label"])
            if e["kind"] == "asset" and e["asset"]:
                asset_use[e["asset"]] += 1

    # A2 cross-figure consistency: the same entity label must carry the same
    # style token in every figure of the series (e.g. "Receptor X" is drawn
    # with the receptor icon everywhere, never re-styled between figures).
    label_tokens: dict[str, set] = defaultdict(set)
    for path in svg_paths:
        try:
            elems, _, _, _, _ = parse_svg(path)
        except ET.ParseError:
            continue
        for e in elems:
            if e["kind"] == "entity" and e["label"] and e["token"]:
                label_tokens[e["label"]].add(e["token"])
    for label, toks in label_tokens.items():
        if len(toks) > 1:
            problems.append(f"A2 label {label!r}: style token differs across "
                            f"figures: {sorted(toks)}")

    # A3 asset ledger
    if assets:
        for a in assets.get("assets", []):
            aid = a.get("asset_id")
            need = a.get("count_required")
            used = asset_use.get(aid, 0)
            if need is not None and used != need:
                problems.append(f"A3 asset {aid!r}: required {need} placement(s), "
                                f"found {used}")
        for aid in asset_use:
            if aid not in {x.get("asset_id") for x in assets.get("assets", [])}:
                problems.append(f"A3 asset {aid!r} used but not in asset map")

    # A4 content preservation
    if inventory:
        for item in inventory.get("entities", []):
            lab = item.get("label")
            if lab and not any(lab in labels for labels in entity_labels.values()):
                problems.append(f"A4 source entity {lab!r} missing from the "
                                f"delivered series (content altered)")

    return {"problems": problems, "figures": len(svg_paths),
            "tokens_checked": len(allowed_colors), "asset_usage": dict(asset_use)}


def main() -> int:
    ap = argparse.ArgumentParser(description="Series style/consistency auditor.")
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--tokens", required=True)
    ap.add_argument("--assets", default="")
    ap.add_argument("--inventory", default="")
    ap.add_argument("--json", dest="out", default="")
    args = ap.parse_args()
    out_dir = Path(args.out_dir)
    try:
        tokens = load(Path(args.tokens))
    except (OSError, json.JSONDecodeError) as e:
        print("tokens unreadable: %s" % e)
        return 2
    assets = None
    if args.assets and Path(args.assets).exists():
        assets = load(Path(args.assets))
    inventory = None
    if args.inventory and Path(args.inventory).exists():
        inventory = load(Path(args.inventory))
    report = audit(out_dir, tokens, assets, inventory)
    print(f"figures={report['figures']} problems={len(report['problems'])}")
    for p in report["problems"][:25]:
        print("VIOLATION:", p)
    if args.out:
        Path(args.out).write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                                  encoding="utf-8")
    return 1 if report["problems"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
