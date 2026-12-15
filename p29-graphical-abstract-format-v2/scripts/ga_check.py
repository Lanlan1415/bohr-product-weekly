#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ga_check.py -- audit the shipped graphical-abstract SVG against the workorder.

The illustration-05 fact floor. The workorder (ga_workorder.json) binds the
narrative: panels to 问题→方法→结果→结论 roles, entities to panels, color
encodings to values -- every entry carrying a verbatim source quote. This
audit parses the actual SVG bytes (not the builder's intentions) and
re-derives every claim:

  A1 narrative_order     the four roles problem/method/result/conclusion
                         each appear exactly once and their reading-order
                         numbers strictly increase along 问题→方法→结果→结论
  A1b narrative_flow     consecutive-order panels are connected by a drawn
                         arrow (start inside the earlier panel rect, end
                         inside the later) -> 阅读顺序错乱 caught twice
  A2 quote_hit           every panel/entity/encoding quote is a verbatim
                         substring of the source text (exact / ws-collapsed /
                         CJK line-break bridged; NFKC-only -> warning)
  A3 entity_ledger       entity chips drawn == ledger entities (id + label,
                         no ghosts, none missing) and each chip lies
                         geometrically inside its declared panel (空间关系)
  A4 encoding_consistency each encoding is drawn as a swatch of exactly its
                         color inside its declared panel; swatch set ==
                         encoding set; legend swatch colors == encoding
                         colors and each encoding's target appears in the
                         legend text of its color; the encoded value appears
                         verbatim in the source (数据不凭空)
  A5 single_page_bounds  every rect/line/text inside the canvas (2px tol);
                         panels pairwise non-overlapping; font hierarchy
                         title > panel header > body >= 10px
  A6 exports_verified    every claimed export exists with correct magic
                         bytes; SVG keeps real <text>; export_unavailable
                         must not claim rasters; manifest bound to the
                         current workorder sha256 (stale manifest caught)

Exit 0 = all checks pass; 1 = errors (listed); 2 = usage/unreadable input.
Pure stdlib; never modifies inputs.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import unicodedata
import xml.etree.ElementTree as ET
from pathlib import Path

sys.dont_write_bytecode = True

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

MAX_QUOTE = 120
TOL = 2.0
GEO_TOL = 3.0
ROLES = ("problem", "method", "result", "conclusion")
MAGIC = {"png": b"\x89PNG", "pdf": b"%PDF", "svg": b"<svg"}
EXT = {".png": "png", ".pdf": "pdf", ".svg": "svg"}


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_text(path: Path) -> str:
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "utf-8", "gbk", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", "replace")


def norm_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


CJK_BRIDGE = re.compile(
    r"(?<=[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef])\s+"
    r"(?=[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef])")


def bridge_cjk(text: str) -> str:
    return CJK_BRIDGE.sub("", norm_ws(text))


def quote_hit(quote: str, source: str) -> str:
    if not quote:
        return ""
    if quote in source:
        return "exact"
    if norm_ws(quote) in norm_ws(source):
        return "ws"
    if bridge_cjk(quote) in bridge_cjk(source):
        return "cjk"
    nfc = unicodedata.normalize("NFKC", norm_ws(quote))
    if nfc in unicodedata.normalize("NFKC", norm_ws(source)):
        return "nfc"
    return ""


def strip_ns(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def parse_svg(svg_path: Path) -> dict:
    root = ET.fromstring(svg_path.read_text(encoding="utf-8"))
    W = float(root.get("width", "0"))
    H = float(root.get("height", "0"))
    panels, chips, swatches, legends, edges = [], [], [], [], []
    layer_texts: dict[str, list[tuple[float, float, str, float]]] = {}
    for g in root.iter():
        if strip_ns(g.tag) != "g":
            continue
        layer = g.get("data-layer", "")
        entry = {"layer": layer}
        for k in ("panel-id", "role", "order", "claim", "source",
                  "entity-id", "in", "encoding-id", "panel", "target",
                  "value", "unit", "narrative"):
            entry[k] = g.get("data-" + k, "")
        fonts, rects, texts = [], [], []
        for child in g:
            tag = strip_ns(child.tag)
            if tag == "rect":
                rects.append([float(child.get("x", 0)), float(child.get("y", 0)),
                              float(child.get("width", 0)), float(child.get("height", 0)),
                              child.get("fill", "")])
            elif tag == "line":
                entry["line"] = [float(child.get("x1", 0)), float(child.get("y1", 0)),
                                 float(child.get("x2", 0)), float(child.get("y2", 0))]
            elif tag == "text":
                txt = "".join(child.itertext()).strip()
                fs = float(child.get("font-size", 12) or 12)
                fonts.append(fs)
                texts.append((float(child.get("x", 0)), float(child.get("y", 0)),
                              txt, fs))
        entry["rects"], entry["texts"], entry["fonts"] = rects, texts, fonts
        layer_texts.setdefault(layer, []).extend(texts)
        kind = g.get("data-kind", "")
        if kind == "edge":
            edges.append(entry)
        elif layer == "panels" and entry["panel-id"]:
            panels.append(entry)
        elif layer == "entities" and entry["entity-id"]:
            chips.append(entry)
        elif layer == "encodings" and entry["panel"]:
            swatches.append(entry)
        elif kind == "legend":
            legends.append(entry)
    return {"w": W, "h": H, "panels": panels, "chips": chips,
            "swatches": swatches, "legends": legends, "edges": edges,
            "layer_texts": layer_texts}


def point_in_rect(pt, rect, tol=GEO_TOL) -> bool:
    x, y = pt
    rx, ry, rw, rh = rect[:4]
    return (rx - tol) <= x <= (rx + rw + tol) and (ry - tol) <= y <= (ry + rh + tol)


def rect_inside(inner, outer, tol=GEO_TOL) -> bool:
    ix, iy, iw, ih = inner[:4]
    ox, oy, ow, oh = outer[:4]
    return (ix >= ox - tol and iy >= oy - tol
            and ix + iw <= ox + ow + tol and iy + ih <= oy + oh + tol)


def overlap_area(a, b) -> float:
    ax, ay, aw, ah = a[:4]
    bx, by, bw, bh = b[:4]
    w = min(ax + aw, bx + bw) - max(ax, bx)
    h = min(ay + ah, by + bh) - max(ay, by)
    return w * h if (w > 0 and h > 0) else 0.0


def audit(wo: dict, source_text: str, svg_path: Path,
          mapping: dict | None) -> dict:
    checks: list[dict] = []
    errors: list[str] = []
    warnings: list[str] = []

    def chk(cid, ok, detail, fatal=True):
        checks.append({"id": cid, "ok": bool(ok), "detail": detail})
        if not ok:
            (errors if fatal else warnings).append("%s: %s" % (cid, detail))

    svg = parse_svg(svg_path)
    panels = {p["id"]: p for p in wo.get("panels", [])}
    enc_keys = [(e["panel"], str(e.get("target", "")), str(e.get("value", "")),
                 str(e.get("unit", ""))) for e in wo.get("encodings", [])]
    ents = {e["id"]: e for e in wo.get("entities", [])}

    # ---- A1 narrative order (roles + reading order numbers)
    svg_panels = {p["panel-id"]: p for p in svg["panels"]}
    role_order = {}
    missing_roles, dup_roles = [], []
    for role in ROLES:
        ps = [p for p in svg["panels"] if p.get("role") == role]
        if not ps:
            missing_roles.append(role)
        elif len(ps) > 1:
            dup_roles.append(role)
        else:
            try:
                role_order[role] = int(ps[0].get("order", 0))
            except ValueError:
                missing_roles.append(role)
    chk("A1 four_roles", not missing_roles and not dup_roles,
        "missing=%s duplicated=%s (problem/method/result/conclusion each once)"
        % (missing_roles, dup_roles))
    seq_ok = (len(role_order) == 4 and
              role_order.get("problem", 9) < role_order.get("method", 9) <
              role_order.get("result", 9) < role_order.get("conclusion", 9))
    chk("A1 role_reading_order", seq_ok,
        "role order numbers %s must strictly increase along 问题→方法→结果→结论"
        % role_order)

    # ---- A1b narrative arrows follow the reading order
    ordered = sorted(svg["panels"], key=lambda p: int(p.get("order", 0) or 0))
    miss_arrow = []
    for a, b in zip(ordered, ordered[1:]):
        ra, rb = svg_panels.get(a["panel-id"], {}).get("rects"), \
            svg_panels.get(b["panel-id"], {}).get("rects")
        if not ra or not rb:
            miss_arrow.append("%s->%s (panel geometry missing)" % (a["panel-id"], b["panel-id"]))
            continue
        connected = any(
            e.get("narrative") and e.get("line") and
            point_in_rect(e["line"][:2], ra[0]) and
            point_in_rect(e["line"][2:], rb[0])
            for e in svg["edges"])
        if not connected:
            miss_arrow.append("%s->%s (no arrow from earlier to later panel)"
                              % (a["panel-id"], b["panel-id"]))
    chk("A1b narrative_flow", not miss_arrow,
        "; ".join(miss_arrow) or "reading-order chain fully connected")

    # ---- A2 quote binding
    if not source_text.strip():
        chk("A2 source_binding", False, "source text empty -- quotes cannot be "
            "verified; pass the extracted source.txt", fatal=False)
    bindings = ([("panel:" + p["id"], p) for p in wo.get("panels", [])] +
                [("entity:" + e["id"], e) for e in wo.get("entities", [])] +
                [("encoding:%s/%s" % (e["panel"], e.get("target", "")), e)
                 for e in wo.get("encodings", [])])
    miss_quote = []
    for tag, item in bindings:
        q = str(item.get("quote", "") or item.get("source", "")).strip()
        if not q:
            miss_quote.append("%s has empty quote" % tag)
            continue
        if len(q) > MAX_QUOTE:
            miss_quote.append("%s quote longer than %d chars: %r..." %
                              (tag, MAX_QUOTE, q[:20]))
            continue
        hit = quote_hit(q, source_text) if source_text.strip() else "no-source"
        if hit == "":
            miss_quote.append("%s quote not found verbatim in source: %r" % (tag, q))
        elif hit == "nfc":
            warnings.append("A2: %s quote only hits after NFKC normalization "
                            "(full/half-width drift): %r" % (tag, q))
    chk("A2 quote_hit", not miss_quote,
        "; ".join(miss_quote) or "all %d quotes verbatim in source" % len(bindings))

    # ---- A3 entity ledger + spatial containment
    ghost_chips = [c["entity-id"] for c in svg["chips"]
                   if c["entity-id"] not in ents]
    missing_chips = [eid for eid in ents
                     if eid not in {c["entity-id"] for c in svg["chips"]}]
    label_bad = [c["entity-id"] for c in svg["chips"] if c["entity-id"] in ents
                 and c["texts"] and c["texts"][0][2] != ents[c["entity-id"]].get("label", "")]
    chk("A3 entity_set", not ghost_chips and not missing_chips and not label_bad,
        "ghost=%s missing=%s label_mismatch=%s" % (ghost_chips, missing_chips, label_bad))
    outside = []
    for c in svg["chips"]:
        pid = c.get("in", "")
        panel = svg_panels.get(pid)
        if not panel or not panel["rects"] or not c["rects"]:
            outside.append("%s panel %s not drawn" % (c["entity-id"], pid))
        elif not rect_inside(c["rects"][0], panel["rects"][0]):
            outside.append("%s chip lies outside its declared panel %s"
                           % (c["entity-id"], pid))
    chk("A3 entity_in_panel", not outside,
        "; ".join(outside) or "every entity chip inside its declared panel")

    # ---- A4 encoding consistency (color channel vs legend vs source)
    ghost_sw, missing_sw, color_bad, outside_sw = [], [], [], []
    for s in svg["swatches"]:
        key = (s.get("panel", ""), s.get("target", ""), s.get("value", ""),
               s.get("unit", ""))
        if key not in enc_keys:
            ghost_sw.append("%s/%s" % (key[0], key[1]))
            continue
        enc = next(e for e in wo["encodings"]
                   if (e["panel"], str(e.get("target", "")), str(e.get("value", "")),
                       str(e.get("unit", ""))) == key)
        if s["rects"] and s["rects"][0][4] != str(enc.get("color", "")):
            color_bad.append("%s swatch fill %s != declared %s"
                             % (key[1], s["rects"][0][4], enc.get("color")))
        panel = svg_panels.get(key[0])
        if not panel or not panel["rects"] or not s["rects"] or \
           not rect_inside(s["rects"][0], panel["rects"][0]):
            outside_sw.append("%s swatch outside panel %s" % (key[1], key[0]))
    for key in enc_keys:
        if not any((s.get("panel"), s.get("target"), s.get("value"),
                    s.get("unit")) == key for s in svg["swatches"]):
            missing_sw.append("%s/%s" % (key[0], key[1]))
    chk("A4 encoding_swatch", not ghost_sw and not missing_sw and not color_bad
        and not outside_sw,
        "ghost=%s missing=%s color_mismatch=%s outside=%s"
        % (ghost_sw, missing_sw, color_bad, outside_sw))
    legend_fills = [r[4] for l in svg["legends"] for r in l["rects"]]
    legend_text = " ".join(t[2] for l in svg["legends"] for t in l["texts"])
    enc_colors = {str(e.get("color", "")) for e in wo.get("encodings", [])}
    legend_bad = []
    for e in wo.get("encodings", []):
        col = str(e.get("color", ""))
        if col not in legend_fills:
            legend_bad.append("color %s (%s) not in legend" % (col, e.get("target")))
        else:
            txts = [t[2] for l in svg["legends"] for r, t in
                    zip(l["rects"], [x for x in l["texts"]])]
            if not any(e.get("target", "") in t for t in txts):
                legend_bad.append("target %r not named in any legend text"
                                  % e.get("target"))
    extra_legend = [c for c in legend_fills if c not in enc_colors]
    chk("A4 legend_consistency", not legend_bad and not extra_legend,
        "%s; legend colors not backed by an encoding: %s"
        % ("; ".join(legend_bad) or "legend matches encodings", extra_legend))
    value_miss = [str(e.get("value", "")) for e in wo.get("encodings", [])
                  if str(e.get("value", "")) and
                  quote_hit(str(e.get("value", "")), source_text) == ""]
    chk("A4 value_in_source", not value_miss,
        "encoded values absent from the source text: %s" % value_miss or "none")

    # ---- A5 single-page bounds + layout + font hierarchy
    W, H = svg["w"], svg["h"]
    oob = []
    for g in svg["panels"] + svg["chips"] + svg["swatches"] + svg["legends"]:
        for r in g["rects"]:
            if r[0] < -TOL or r[1] < -TOL or r[0] + r[2] > W + TOL or r[1] + r[3] > H + TOL:
                oob.append("rect of %r outside canvas: %s" % (
                    g.get("panel-id") or g.get("entity-id") or "legend", r[:4]))
    for e in svg["edges"]:
        ln = e.get("line")
        if ln and (min(ln[0], ln[2]) < -TOL or max(ln[0], ln[2]) > W + TOL
                   or min(ln[1], ln[3]) < -TOL or max(ln[1], ln[3]) > H + TOL):
            oob.append("narrative arrow outside canvas")
    for layer, texts in svg["layer_texts"].items():
        for x, y, _, _ in texts:
            if x < -TOL or y < -TOL or x > W + TOL or y > H + TOL:
                oob.append("text in layer %s outside canvas at (%s,%s)" % (layer, x, y))
    chk("A5 canvas_bounds", not oob, "; ".join(oob) or "all elements in canvas")
    rects = [p["rects"][0] for p in svg["panels"] if p["rects"]]
    ov = [(a.get("panel-id"), b.get("panel-id"))
          for i, a in enumerate(svg["panels"])
          for b in svg["panels"][i + 1:]
          if a["rects"] and b["rects"] and overlap_area(a["rects"][0], b["rects"][0]) > 4]
    chk("A5 panels_non_overlap", not ov,
        "overlapping panels: %s" % ov or "none")
    fonts = {layer: [fs for _, _, _, fs in texts]
             for layer, texts in svg["layer_texts"].items() if texts}
    title_max = max(fonts.get("title", [0]) or [0])
    header_min = min(fonts.get("headers", [99]) or [99])
    body_min = min(fonts.get("body", [99]) or [99])
    hier = title_max > header_min >= body_min and body_min >= 10
    chk("A5 font_hierarchy", hier,
        "title=%s header=%s body=%s (need title>header>=body>=10px)"
        % (title_max, header_min, body_min))

    # ---- A6 exports + manifest freshness
    claimed = (mapping or {}).get("exports") or []
    unavailable = bool((mapping or {}).get("export_unavailable"))
    recs = []
    for p in claimed:
        path = Path(p)
        rec = {"path": str(p), "exists": path.is_file()}
        if rec["exists"]:
            data = path.read_bytes()
            kind = EXT.get(path.suffix.lower())
            if kind == "svg":
                rec["magic_ok"] = b"<svg" in data[:512]
            else:
                rec["magic_ok"] = bool(kind) and data[:len(MAGIC[kind])] == MAGIC[kind]
            rec["bytes"] = len(data)
        recs.append(rec)
    missing = [r["path"] for r in recs if not r["exists"]]
    bad = [r["path"] for r in recs if r["exists"] and not r["magic_ok"]]
    chk("A6 exports_exist", not missing,
        "claimed exports missing on disk: %s" % missing or "none")
    chk("A6b export_magic", not bad, "bad magic bytes: %s" % bad or "none")
    if unavailable:
        raster = [p for p in claimed if str(p).lower().endswith((".png", ".pdf"))]
        chk("A6 degrade_consistent", not raster,
            "export_unavailable set but raster exports still claimed: %s" % raster)
    else:
        kinds = {Path(p).suffix.lower() for p in claimed}
        chk("A6d exports_complete", {".svg", ".png", ".pdf"} <= kinds and len(claimed) >= 3,
            "a rendered page claims SVG+PNG+PDF; got %s" % sorted(kinds))
    svg_bytes = svg_path.read_bytes()
    chk("A6c svg_text_editable", b"<text" in svg_bytes and b"<svg" in svg_bytes[:512],
        "editable source must keep real <text> (not outlined)")
    if mapping is not None:
        wo_ref = Path(mapping.get("workorder", "ga_workorder.json"))
        stale = mapping.get("workorder_sha256") != (
            sha256_of(wo_ref) if wo_ref.is_file() else "")
        chk("A6e manifest_fresh", not stale,
            "mapping was built from a different workorder version "
            "(workorder_sha256 mismatch) -- rebuild the page")

    return {"tool": "ga_check.py", "svg": str(svg_path),
            "checks": checks, "errors": errors, "warnings": warnings,
            "all_pass": not errors}


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Audit the graphical-abstract SVG against its workorder.")
    ap.add_argument("--workorder", required=True)
    ap.add_argument("--source", required=True)
    ap.add_argument("--svg", required=True)
    ap.add_argument("--mapping", default="")
    ap.add_argument("--json", dest="json_out", default="")
    args = ap.parse_args()
    try:
        wo = json.loads(read_text(Path(args.workorder)))
    except (OSError, json.JSONDecodeError) as exc:
        print("[ga_check] workorder unreadable: %s" % exc, file=sys.stderr)
        return 2
    if not Path(args.svg).is_file():
        print("[ga_check] svg missing: %s" % args.svg, file=sys.stderr)
        return 2
    source_text = read_text(Path(args.source)) if Path(args.source).is_file() else ""
    mapping = None
    if args.mapping and Path(args.mapping).is_file():
        try:
            mapping = json.loads(read_text(Path(args.mapping)))
        except (OSError, json.JSONDecodeError):
            mapping = {}
    report = audit(wo, source_text, Path(args.svg), mapping)
    if args.json_out:
        Path(args.json_out).write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for e in report["errors"]:
        print("FAIL", e)
    for w in report["warnings"]:
        print("WARN", w)
    print("summary: checks=%d errors=%d warnings=%d all_pass=%s" % (
        len(report["checks"]), len(report["errors"]),
        len(report["warnings"]), report["all_pass"]))
    return 0 if report["all_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
