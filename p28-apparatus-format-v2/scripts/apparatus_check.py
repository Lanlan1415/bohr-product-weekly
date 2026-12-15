#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""apparatus_check.py -- audit the shipped SVG against the apparatus ledger.

The illustration-04 fact floor ("画得像但不准" killer). The ledger.json is
the source-bound workorder (parts / flows / steps, each carrying a verbatim
source quote); the SVG on disk is the deliverable. This audit parses the
actual SVG bytes with ElementTree -- not the builder's intentions -- and
re-derives every claim:

  A1 ghost_parts          every drawn part node has a ledger id + matching
                          label -> invented equipment is caught
  A2 ledger_parts_drawn   every ledger part drawn exactly once -> missing
                          units are caught
  A3 flow_direction       drawn edge (data-from,data-to,medium) must be a
                          ledger flow AND its line must start inside the
                          from-box and end inside the to-box -> a reversed
                          arrow is caught twice (attributes + geometry)
  A4 flow_complete        every ledger flow drawn; every drawn edge's
                          endpoints reference drawn nodes (no dangling
                          arrows); drawn edges must be ledger flows; drawn
                          parts must have an incident edge unless the
                          ledger marks them isolated (no orphans)
  A5 step_order           ledger steps numbered 1..N contiguous; the step
                          strip on the figure carries exactly that sequence
                          (numbers + labels, ordered left to right)
  A6 source_binding       every ledger part/flow/step source quote is a
                          verbatim substring of the source text (exact /
                          whitespace-collapsed; NFKC-only hit -> warning)
                          and the same quote rides on the SVG element
                          (data-source) -> hallucinated provenance caught
  A7 exports_verified     every claimed export exists with correct magic
                          bytes; SVG keeps real <text>; export_unavailable
                          must not claim exports; mapping must be bound to
                          the current ledger sha256 (stale manifest caught)
  A8 canvas_bounds        every rect / line / text coordinate inside the
                          canvas (tolerance 2 px); legend must name every
                          medium actually drawn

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
TOL = 2.0        # canvas bounds tolerance, px
GEO_TOL = 3.0    # edge-endpoint-in-box tolerance, px
MEDIA_ZH = {"material": "物料流", "energy": "能量流", "info": "信息流"}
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
    """Remove whitespace that only exists because of CJK line wrapping
    (typography artifact of PDF text extraction, not content)."""
    return CJK_BRIDGE.sub("", norm_ws(text))


def quote_hit(quote: str, source: str) -> str:
    """exact / ws-collapsed / CJK line-break bridged / NFKC hit.
    Returns 'exact' | 'ws' | 'cjk' | 'nfc' | ''."""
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
    """Extract drawable facts from the SVG bytes itself (namespace-safe)."""
    root = ET.fromstring(svg_path.read_text(encoding="utf-8"))
    W = float(root.get("width", "0"))
    H = float(root.get("height", "0"))
    nodes, edges, steps, legends = [], [], [], []
    for g in root.iter():
        if strip_ns(g.tag) != "g":
            continue
        kind = g.get("data-kind", "")
        layer = g.get("data-layer", "")
        entry = {k: g.get("data-" + k, "") for k in
                 ("label", "node-id", "source", "from", "to", "medium",
                  "step", "step-edge", "arrow")}
        entry["layer"] = layer
        for child in g:
            tag = strip_ns(child.tag)
            if tag == "rect":
                entry["rect"] = [float(child.get("x", 0)), float(child.get("y", 0)),
                                 float(child.get("width", 0)), float(child.get("height", 0))]
            elif tag == "line":
                entry["line"] = [float(child.get("x1", 0)), float(child.get("y1", 0)),
                                 float(child.get("x2", 0)), float(child.get("y2", 0))]
            elif tag == "text":
                entry.setdefault("texts", []).append(
                    (float(child.get("x", 0)), float(child.get("y", 0)),
                     "".join(child.itertext()).strip()))
        if kind == "node":
            (steps if entry.get("step") else nodes).append(entry)
        elif kind == "edge":
            edges.append(entry)
        elif kind == "legend":
            legends.append(entry)
    texts_all = []
    for t in root.iter():
        if strip_ns(t.tag) == "text":
            texts_all.append("".join(t.itertext()).strip())
    return {"w": W, "h": H, "nodes": nodes, "edges": edges, "steps": steps,
            "legends": legends, "texts": texts_all}


def point_in_rect(pt, rect, tol=GEO_TOL) -> bool:
    x, y = pt
    rx, ry, rw, rh = rect
    return (rx - tol) <= x <= (rx + rw + tol) and (ry - tol) <= y <= (ry + rh + tol)


def audit(ledger: dict, source_text: str, svg_path: Path,
          mapping: dict | None) -> dict:
    checks: list[dict] = []
    errors: list[str] = []
    warnings: list[str] = []

    def chk(cid, ok, detail, fatal=True):
        checks.append({"id": cid, "ok": bool(ok), "detail": detail})
        if not ok:
            (errors if fatal else warnings).append("%s: %s" % (cid, detail))

    svg = parse_svg(svg_path)
    parts = {p["id"]: p for p in ledger.get("parts", [])}
    flows = [(f["from"], f["to"], f.get("medium", "material")) for f in ledger.get("flows", [])]
    steps = sorted(ledger.get("steps", []), key=lambda s: s.get("no", 0))

    drawn_parts = [n for n in svg["nodes"] if n.get("node-id", "").startswith("STEP-") is False]
    drawn_by_id: dict[str, list[dict]] = {}
    for n in drawn_parts:
        drawn_by_id.setdefault(n.get("node-id", ""), []).append(n)

    # A1 ghost parts (invented equipment)
    ghosts = [nid for nid in drawn_by_id if nid not in parts]
    chk("A1 ghost_parts", not ghosts,
        "drawn parts not in ledger: %s" % ghosts or "none")

    # A2 every ledger part drawn exactly once, label verbatim
    missing = [pid for pid in parts if pid not in drawn_by_id]
    dup = [pid for pid, lst in drawn_by_id.items() if pid in parts and len(lst) > 1]
    label_bad = [pid for pid, lst in drawn_by_id.items() if pid in parts
                 and lst[0].get("label", "") != parts[pid].get("label", "")]
    chk("A2 ledger_parts_drawn", not missing and not dup and not label_bad,
        "missing=%s duplicated=%s label_mismatch=%s" % (missing, dup, label_bad))

    # A3 flow direction: attribute level + geometry level
    drawn_flow_edges = [e for e in svg["edges"]
                        if e.get("from") or e.get("to")]  # flows layer edges
    route_edges = [e for e in svg["edges"] if e.get("step-edge")]
    attr_rev = []
    for e in drawn_flow_edges:
        key = (e.get("from", ""), e.get("to", ""), e.get("medium", "material"))
        if key not in flows:
            rev = (key[1], key[0], key[2])
            attr_rev.append("%s->%s(%s)%s" % (key[0], key[1], key[2],
                                              " [reversed of ledger]" if rev in flows else ""))
    chk("A3 flow_direction_attrs", not attr_rev,
        "edges not matching any ledger flow: %s" % attr_rev or "none")
    geo_bad = []
    for e in drawn_flow_edges:
        line = e.get("line")
        src = drawn_by_id.get(e.get("from", ""))
        dst = drawn_by_id.get(e.get("to", ""))
        if not line or not src or not dst or "rect" not in src[0] or "rect" not in dst[0]:
            geo_bad.append("%s->%s (missing geometry/box)" % (e.get("from"), e.get("to")))
            continue
        if not point_in_rect(line[:2], src[0]["rect"]) or \
           not point_in_rect(line[2:], dst[0]["rect"]):
            geo_bad.append("%s->%s line starts/ends outside its box (arrow drawn "
                           "backwards?)" % (e.get("from"), e.get("to")))
    chk("A3b flow_direction_geometry", not geo_bad,
        "geometry mismatches: %s" % geo_bad or "none")

    # A4 completeness: missing ledger flows, dangling arrows, orphans
    drawn_keys = {(e.get("from", ""), e.get("to", ""), e.get("medium", "material"))
                  for e in drawn_flow_edges}
    miss_flow = [k for k in flows if k not in drawn_keys]
    chk("A4 ledger_flows_drawn", not miss_flow,
        "ledger flows with no drawn edge (broken connection): %s" % miss_flow or "none")
    node_ids = set(drawn_by_id) | {("STEP-" + str(s.get("no"))) for s in steps}
    dangling = []
    for e in svg["edges"]:
        for endk in ("from", "to"):
            ref = e.get(endk, "")
            if not ref:
                continue
            pool = node_ids if e.get("step-edge") else set(drawn_by_id)
            if ref not in pool:
                dangling.append("edge %s->%s references undrawn node %s"
                                % (e.get("from"), e.get("to"), ref))
    chk("A4b no_dangling_arrows", not dangling,
        "; ".join(dangling) or "none")
    ghost_edges = [k for k in drawn_keys if k not in flows]
    chk("A4c no_ghost_edges", not ghost_edges,
        "drawn edges absent from ledger: %s" % ghost_edges or "none")
    incident = set()
    for e in drawn_flow_edges:
        incident.add(e.get("from", ""))
        incident.add(e.get("to", ""))
    orphans = [pid for pid in drawn_by_id
               if pid in parts and pid not in incident
               and not bool(parts[pid].get("isolated"))]
    chk("A4d no_orphan_parts", not orphans,
        "drawn parts with no connected flow (mark isolated:true in the ledger "
        "if truly standalone): %s" % orphans or "none")

    # A5 step order: figure strip vs ledger numbering
    nos = [s.get("no", 0) for s in steps]
    contiguous = nos == list(range(1, len(steps) + 1))
    chk("A5 ledger_step_numbering", contiguous or not steps,
        "ledger step numbers %s not contiguous 1..N" % nos if steps else "no steps")
    fig_steps = sorted(svg["steps"], key=lambda n: (n.get("rect") or [9e9])[0])
    fig_seq = [(int(n["step"]), n.get("label", "")) for n in fig_steps]
    want_seq = [(int(s.get("no")), "%s. %s" % (s.get("no"), s.get("label", "")))
                for s in steps]
    chk("A5b figure_step_sequence", fig_seq == want_seq,
        "figure step strip %s vs ledger %s" % (fig_seq, want_seq))

    # A6 source binding: ledger quotes verbatim in source + riding on the SVG
    if not source_text.strip():
        chk("A6 source_binding", False, "source text empty -- quotes cannot be "
            "verified; pass the extracted source.txt", fatal=False)
    bindings = ([("part:" + p["id"], p) for p in ledger.get("parts", [])] +
                [("flow:%s->%s" % (f["from"], f["to"]), f) for f in ledger.get("flows", [])] +
                [("step:%s" % s.get("no"), s) for s in steps])
    miss_quote, svg_quote_bad = [], []
    svg_all = svg["nodes"] + svg["edges"] + svg["steps"]
    for tag, item in bindings:
        q = str(item.get("source", "")).strip()
        if not q:
            miss_quote.append("%s has empty source quote" % tag)
            continue
        if len(q) > MAX_QUOTE:
            miss_quote.append("%s quote longer than %d chars (trim to a verbatim "
                              "slice): %r..." % (tag, MAX_QUOTE, q[:20]))
            continue
        hit = quote_hit(q, source_text) if source_text.strip() else "no-source"
        if hit in ("",):
            miss_quote.append("%s quote not found verbatim in source: %r" % (tag, q))
        elif hit == "nfc":
            warnings.append("A6: %s quote only hits after NFKC normalization "
                            "(full/half-width drift): %r" % (tag, q))
        riders = [n for n in svg_all if n.get("source") == q]
        if not riders:
            svg_quote_bad.append("%s quote rides on no SVG element (data-source "
                                 "missing or altered): %r" % (tag, q))
    chk("A6 source_quote_hit", not miss_quote,
        "; ".join(miss_quote) or "all %d quotes verbatim in source" % len(bindings))
    chk("A6b svg_provenance", not svg_quote_bad,
        "; ".join(svg_quote_bad) or "every quote carried on the figure")

    # A7 exports + manifest freshness (the editable SVG is always claimed;
    # export_unavailable means the PNG/PDF rasters could not be produced)
    claimed = (mapping or {}).get("exports") or []
    unavailable = bool((mapping or {}).get("export_unavailable"))
    recs = []
    for p in claimed:
        path = Path(p)
        rec = {"path": str(p), "exists": path.is_file()}
        if rec["exists"]:
            data = path.read_bytes()
            kind = EXT.get(path.suffix.lower())
            if kind == "svg":  # SVG may start with an XML declaration
                rec["magic_ok"] = b"<svg" in data[:512]
            else:
                rec["magic_ok"] = bool(kind) and data[:len(MAGIC[kind])] == MAGIC[kind]
            rec["bytes"] = len(data)
        recs.append(rec)
    missing = [r["path"] for r in recs if not r["exists"]]
    bad = [r["path"] for r in recs if r["exists"] and not r["magic_ok"]]
    chk("A7 exports_exist", not missing,
        "claimed exports missing on disk: %s" % missing or "none")
    chk("A7b export_magic", not bad, "bad magic bytes: %s" % bad or "none")
    if unavailable:
        raster = [p for p in claimed if str(p).lower().endswith((".png", ".pdf"))]
        chk("A7 degrade_consistent", not raster,
            "export_unavailable set but raster exports still claimed: %s" % raster)
    else:
        kinds = {Path(p).suffix.lower() for p in claimed}
        chk("A7d exports_complete", {".svg", ".png", ".pdf"} <= kinds and len(claimed) >= 3,
            "a rendered figure claims SVG+PNG+PDF; got %s" % sorted(kinds))
    svg_bytes = svg_path.read_bytes()
    chk("A7c svg_text_editable", b"<text" in svg_bytes and b"<svg" in svg_bytes[:512],
        "editable source must keep real <text> (not outlined)")
    if mapping is not None:
        stale = mapping.get("ledger_sha256") != sha256_of(
            Path(mapping.get("ledger", "ledger.json"))
            if Path(mapping.get("ledger", "ledger.json")).is_file()
            else svg_path)
        chk("A7d manifest_fresh", not stale,
            "mapping was built from a different ledger version (ledger_sha256 "
            "mismatch) -- rebuild the figure from the current ledger")

    # A8 canvas bounds + legend coverage
    W, H = svg["w"], svg["h"]
    oob = []
    for n in svg["nodes"] + svg["steps"]:
        r = n.get("rect")
        if r and (r[0] < -TOL or r[1] < -TOL or r[0] + r[2] > W + TOL or r[1] + r[3] > H + TOL):
            oob.append("node %r outside canvas: %s" % (n.get("label"), r))
    for e in svg["edges"]:
        ln = e.get("line")
        if ln and any(v < -TOL for v in ln[::2]) or (ln and (ln[0] > W + TOL or ln[2] > W + TOL
                                                  or ln[1] > H + TOL or ln[3] > H + TOL)):
            oob.append("edge %s->%s outside canvas" % (e.get("from"), e.get("to")))
    for x, y, _ in [t for n in svg["nodes"] + svg["steps"] for t in n.get("texts", [])]:
        if x < -TOL or y < -TOL or x > W + TOL or y > H + TOL:
            oob.append("text (%s,%s) outside canvas" % (x, y))
    chk("A8 canvas_bounds", not oob, "; ".join(oob) or "all elements in canvas")
    media_used = {e.get("medium", "material") for e in drawn_flow_edges}
    legend_text = " ".join(" ".join(t[2] for t in n.get("texts", []))
                           for n in svg["legends"])
    legend_missing = [MEDIA_ZH[m] for m in media_used if MEDIA_ZH[m] not in legend_text]
    chk("A8b legend_covers_media", not legend_missing,
        "media drawn but absent from the legend: %s" % legend_missing or "none")

    return {"tool": "apparatus_check.py", "svg": str(svg_path),
            "checks": checks, "errors": errors, "warnings": warnings,
            "all_pass": not errors}


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Audit the apparatus SVG against its source-bound ledger.")
    ap.add_argument("--ledger", required=True)
    ap.add_argument("--source", required=True, help="source.txt for quote checks")
    ap.add_argument("--svg", required=True)
    ap.add_argument("--mapping", default="", help="figure_build mapping manifest")
    ap.add_argument("--json", dest="json_out", default="")
    args = ap.parse_args()
    try:
        ledger = json.loads(read_text(Path(args.ledger)))
    except (OSError, json.JSONDecodeError) as exc:
        print("[apparatus_check] ledger unreadable: %s" % exc, file=sys.stderr)
        return 2
    if not Path(args.svg).is_file():
        print("[apparatus_check] svg missing: %s" % args.svg, file=sys.stderr)
        return 2
    source_text = read_text(Path(args.source)) if Path(args.source).is_file() else ""
    mapping = None
    if args.mapping and Path(args.mapping).is_file():
        try:
            mapping = json.loads(read_text(Path(args.mapping)))
        except (OSError, json.JSONDecodeError):
            mapping = {}
    report = audit(ledger, source_text, Path(args.svg), mapping)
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
