#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pathway_check.py -- bind the pathway figure back to its mechanism ledger
(illustration-03).

Re-derives every claim in the SVG straight from ledger.json + layout.json +
semantics.py + the source text on disk. This is the anti-"画得像但机制不对"
floor:

  P1  quotes_hit_source        every entity/relation quote is a verbatim
                               (whitespace-normalized) substring of its named
                               source file -> a hallucinated interaction is
                               caught here
  P2  ledger_graph_consistent  relation from/to are canonical entity labels;
                               layout rects cover exactly the ledger ids; ids
                               unique
  P3  verbs_semantic           every relation verb is in semantics.SEMANTICS
                               (unknown verb = refuse, never default to activ)
  P4  svg_nodes_match_ledger   every drawn node label is a ledger entity and
                               every ledger entity is drawn exactly once
                               (bidirectional; catches ghost AND undrawn)
  P5  svg_edges_match_ledger   every drawn edge maps to a ledger relation and
                               every relation is drawn exactly once
  P6  arrow_kind_semantics     the drawn arrow kind (data-arrow) equals
                               semantics.kind_of(verb) re-derived here -- an
                               inhibiting verb drawn as an activating arrow is
                               caught (语义反箭头)
  P7  arrow_direction_geometry the line STARTS at the from-box and ENDS at the
                               to-box, re-derived from actual SVG coordinates
                               (上下游画反 / direction flipped is caught)
  P8  compartment_placement    every entity is drawn INSIDE the panel that
                               declares its compartment (跨膜受体画进胞质、
                               区室错位 is caught); entity without compartment
                               or compartment without panel is an error
  P9  canonical_naming         no drawn label is a synonym alias -- the
                               canonical name from ledger.synonyms must be
                               used (同义名漂移 is caught)
  P10 legend_matches_nodes     legend texts enumerate exactly the etypes used;
                               every node fill equals the legend color of its
                               etype; legend colors distinct
  P11 svg_text_editable        every node label exists as a real <text>
                               element; every node/edge carries data-source
  P12 exports_verified         every claimed export exists with correct magic
                               bytes; export_unavailable -> no exports claimed
                               (honest partial)

Exit 0 = all checks pass; 1 = errors found; 2 = usage/unreadable inputs.
Pure stdlib. Never modifies inputs.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from semantics import kind_of

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

MAGIC = {"png": b"\x89PNG", "pdf": b"%PDF", "svg": b"<svg"}
EXT = {".png": "png", ".pdf": "pdf", ".svg": "svg"}
TOL = 10.0  # px tolerance for arrow-endpoint vs box geometry


def norm(s) -> str:
    return " ".join(str(s).split())


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def strip_ns(tag: str) -> str:
    return tag.split("}", 1)[-1]


def verify_export(path_str: str) -> dict:
    rec = {"path": path_str, "exists": False, "bytes": 0, "magic_ok": False,
           "sha256": "", "detail": "", "text_layered": False}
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
        if kind == "svg":
            rec["magic_ok"] = b"<svg" in data[:512]
        else:
            rec["magic_ok"] = data[:len(MAGIC[kind])] == MAGIC[kind]
        if not rec["magic_ok"]:
            rec["detail"] = "magic bytes do not match .%s" % kind
    if kind == "svg":
        rec["text_layered"] = b"<text" in data
        if rec["magic_ok"] and not rec["text_layered"]:
            rec["detail"] = "svg has no <text> layer (text outlined -> not editable)"
    return rec


def parse_svg(svg_path: Path) -> dict:
    """Extract node/edge/legend element facts from the SVG bytes themselves."""
    root = ET.fromstring(svg_path.read_text(encoding="utf-8"))
    nodes, edges, legend_entries = [], [], []
    for g in root.iter():
        if strip_ns(g.tag) != "g" or g.get("data-kind") is None:
            continue
        kind = g.get("data-kind")
        texts = [c for c in g if strip_ns(c.tag) == "text"]
        rects = [c for c in g if strip_ns(c.tag) == "rect"]
        lines = [c for c in g if strip_ns(c.tag) == "line"]
        if kind == "node":
            label = (texts[0].text or "") if texts else (g.get("data-label") or "")
            rect = rects[0].attrib if rects else {}
            nodes.append({"label": label, "entity": g.get("data-entity", ""),
                          "etype": g.get("data-etype", ""),
                          "comp": g.get("data-comp", ""),
                          "source": g.get("data-source", ""),
                          "fill": rect.get("fill", ""),
                          "rect": (float(rect.get("x", 0)), float(rect.get("y", 0)),
                                   float(rect.get("width", 0)), float(rect.get("height", 0)))})
        elif kind == "edge":
            line = lines[0].attrib if lines else {}
            edges.append({"rel": g.get("data-rel", ""),
                          "arrow": g.get("data-arrow", ""),
                          "from": g.get("data-from", ""), "to": g.get("data-to", ""),
                          "verb": g.get("data-verb", ""),
                          "source": g.get("data-source", ""),
                          "x1": float(line.get("x1", "nan")), "y1": float(line.get("y1", "nan")),
                          "x2": float(line.get("x2", "nan")), "y2": float(line.get("y2", "nan"))})
        elif kind == "legend":
            pending_color = None
            for c in g:
                tag = strip_ns(c.tag)
                if tag == "rect":
                    pending_color = c.get("fill", "")
                elif tag == "text" and pending_color is not None:
                    legend_entries.append({"color": pending_color,
                                           "text": (c.text or "").strip()})
                    pending_color = None
    return {"nodes": nodes, "edges": edges, "legend": legend_entries}


def in_rect(x, y, rect, tol=TOL) -> bool:
    rx, ry, rw, rh = rect
    return (rx - tol) <= x <= (rx + rw + tol) and (ry - tol) <= y <= (ry + rh + tol)


def center_inside(x, y, rect) -> bool:
    rx, ry, rw, rh = rect
    return rx <= x <= rx + rw and ry <= y <= ry + rh


def audit(ledger_path: Path, layout_path: Path, svg_path: Path,
          source_texts: dict, exports: list, degrade: bool) -> dict:
    checks = []
    errors = []
    warnings = []

    def chk(cid, ok, detail, fatal=True):
        checks.append({"id": cid, "ok": bool(ok), "detail": detail})
        if not ok:
            (errors if fatal else warnings).append("%s: %s" % (cid, detail))

    ledger = json.loads(ledger_path.read_text(encoding="utf-8-sig"))
    layout = json.loads(layout_path.read_text(encoding="utf-8-sig"))
    ents = ledger.get("entities", [])
    rels = ledger.get("relations", [])
    synonyms = {str(k): str(v) for k, v in (ledger.get("synonyms") or {}).items()}
    labels = [e.get("label", "") for e in ents]
    lay = layout.get("entities") or {}
    rect_of_label = {}
    for e in ents:
        r = lay.get(e["id"])
        if r:
            rect_of_label[e["label"]] = (r["x"], r["y"], r["w"], r["h"])
    panel_of_comp = {p.get("compartment"): (p["x"], p["y"], p["w"], p["h"])
                     for p in layout.get("panels", [])}

    # P1 quotes
    for e in ents:
        src = str(e.get("source") or "")
        q = norm(e.get("quote") or "")
        text = source_texts.get(src)
        if text is None:
            chk("P1 quote_hit:%s" % e.get("id"), False,
                "entity source file %r not among provided sources" % src)
        elif not q:
            chk("P1 quote_hit:%s" % e.get("id"), False, "entity has empty quote")
        else:
            chk("P1 quote_hit:%s" % e.get("id"), q in norm(text),
                "quote not found verbatim in %s: %r" % (src, q[:60]))
    for r in rels:
        src = str(r.get("source") or "")
        q = norm(r.get("quote") or "")
        text = source_texts.get(src)
        if text is None:
            chk("P1 quote_hit:%s" % r.get("id"), False,
                "relation source file %r not among provided sources" % src)
        elif not q:
            chk("P1 quote_hit:%s" % r.get("id"), False, "relation has empty quote")
        else:
            chk("P1 quote_hit:%s" % r.get("id"), q in norm(text),
                "quote not found verbatim in %s: %r" % (src, q[:60]))

    # P2 ledger graph
    chk("P2 unique_entity_ids", len(labels) == len(set(labels)),
        "duplicate entity labels/ids in ledger")
    rel_ids = [r.get("id", "") for r in rels]
    chk("P2 unique_relation_ids", len(rel_ids) == len(set(rel_ids)),
        "duplicate relation ids in ledger")
    bad = [r.get("id") for r in rels
           if r.get("from") not in labels or r.get("to") not in labels]
    chk("P2 relation_endpoints_canonical", not bad,
        "relations with endpoints not in canonical entity labels: %s "
        "(use the canonical name, not a synonym)" % bad)
    lay_ids = set(lay)
    ent_ids = {e.get("id") for e in ents}
    chk("P2 layout_covers_ledger", lay_ids == ent_ids,
        "layout entity ids must equal ledger ids; missing=%s unknown=%s"
        % (sorted(ent_ids - lay_ids), sorted(lay_ids - ent_ids)))

    # P3 verbs all known
    unknown_verbs = sorted({str(r.get("verb", "")).strip() for r in rels
                            if kind_of(r.get("verb")) is None})
    chk("P3 verbs_semantic", not unknown_verbs,
        "verbs not in semantics.SEMANTICS (refuse to guess; extend the table "
        "explicitly): %s" % unknown_verbs)

    svg = parse_svg(svg_path)
    nodes, edges, legend = svg["nodes"], svg["edges"], svg["legend"]

    # P4 nodes <-> ledger
    svg_counts = {}
    for n in nodes:
        svg_counts[n["label"]] = svg_counts.get(n["label"], 0) + 1
    led_counts = {}
    for lb in labels:
        led_counts[lb] = led_counts.get(lb, 0) + 1
    ghosts = sorted(set(svg_counts) - set(led_counts))
    undrawn = sorted(set(led_counts) - set(svg_counts))
    dup = sorted(k for k in led_counts if svg_counts.get(k, 0) > 1)
    chk("P4 svg_nodes_match_ledger", not ghosts and not undrawn and not dup,
        "ghost entities=%s undrawn=%s duplicated=%s" % (ghosts, undrawn, dup))

    # P5 edges <-> relations
    by_rel = {r.get("id"): r for r in rels}
    edge_counts = {}
    for e in edges:
        edge_counts[e["rel"]] = edge_counts.get(e["rel"], 0) + 1
    unmapped = sorted(set(edge_counts) - set(by_rel))
    undrawn_r = sorted(set(by_rel) - set(edge_counts))
    chk("P5 svg_edges_match_ledger", not unmapped and not undrawn_r
        and all(v == 1 for v in edge_counts.values()),
        "edges not in ledger=%s relations not drawn=%s duplicated=%s"
        % (unmapped, undrawn_r,
           sorted(k for k, v in edge_counts.items() if v > 1)))

    # P6 arrow kind semantics (kind re-derived from verb, not stored)
    kind_bad = []
    for e in edges:
        r = by_rel.get(e["rel"])
        if not r:
            continue
        want = kind_of(r.get("verb"))
        if want is not None and e["arrow"] != want:
            kind_bad.append("%s verb=%s drawn=%s expected=%s"
                            % (r["id"], r.get("verb"), e["arrow"], want))
    chk("P6 arrow_kind_semantics", not kind_bad,
        "arrow kind must equal semantics of the source verb: %s" % kind_bad)

    # P7 direction geometry
    geom_bad = []
    for e in edges:
        r = by_rel.get(e["rel"])
        if not r:
            continue
        frect, trect = rect_of_label.get(r.get("from")), rect_of_label.get(r.get("to"))
        if frect is None or trect is None:
            continue
        if not in_rect(e["x1"], e["y1"], frect):
            geom_bad.append("%s: arrow start (%g,%g) is not at the from-box %s "
                            "(upstream drawn as downstream?)"
                            % (r["id"], e["x1"], e["y1"], r.get("from")))
        if not in_rect(e["x2"], e["y2"], trect):
            geom_bad.append("%s: arrow END (%g,%g) is not at the to-box %s "
                            "(direction drawn reversed?)"
                            % (r["id"], e["x2"], e["y2"], r.get("to")))
    chk("P7 arrow_direction_geometry", not geom_bad, "; ".join(geom_bad) or "ok")

    # P8 compartment placement
    comp_missing = [e.get("id") for e in ents if not e.get("compartment")]
    chk("P8 entity_has_compartment", not comp_missing,
        "entities without compartment: %s" % comp_missing)
    panel_missing = sorted({e["compartment"] for e in ents
                            if e.get("compartment")
                            and e["compartment"] not in panel_of_comp})
    chk("P8 compartment_has_panel", not panel_missing,
        "compartments without a declaring panel: %s" % panel_missing)
    misplaced = []
    for n in nodes:
        ent = next((x for x in ents if x.get("label") == n["label"]), None)
        if not ent or not ent.get("compartment"):
            continue
        panel = panel_of_comp.get(ent["compartment"])
        if panel and not center_inside(n["rect"][0] + n["rect"][2] / 2,
                                       n["rect"][1] + n["rect"][3] / 2, panel):
            misplaced.append("%s(%s) drawn at (%g,%g) but compartment %s panel "
                             "is at %s" % (n["label"], ent["compartment"],
                                           n["rect"][0] + n["rect"][2] / 2,
                                           n["rect"][1] + n["rect"][3] / 2,
                                           ent["compartment"], panel))
    chk("P8 node_inside_compartment_panel", not misplaced,
        "跨膜/区室位置画错: %s" % misplaced)

    # P9 canonical naming
    alias_drawn = [n["label"] for n in nodes if n["label"] in synonyms]
    chk("P9 canonical_naming", not alias_drawn,
        "drawn labels that are synonym aliases (use the canonical name): %s -> %s"
        % (alias_drawn, {a: synonyms[a] for a in alias_drawn}))

    # P10 legend <-> etypes/fills
    legend_map = {e["text"]: e["color"] for e in legend}
    etypes_used = {e.get("etype", "") for e in ents}
    chk("P10 legend_covers_etypes", set(legend_map) == etypes_used,
        "legend texts=%s vs ledger etypes=%s (must enumerate exactly)"
        % (sorted(legend_map), sorted(etypes_used)))
    fill_bad = []
    for n in nodes:
        want = legend_map.get(n["etype"])
        if want is not None and n["fill"] != want:
            fill_bad.append("%s(etype=%s) fill=%s legend=%s"
                            % (n["label"], n["etype"], n["fill"], want))
    chk("P10 node_fill_matches_legend", not fill_bad,
        "node fill must equal the legend color of its etype: %s" % fill_bad)
    colors_l = [e["color"] for e in legend]
    chk("P10 legend_colors_distinct", len(colors_l) == len(set(colors_l)),
        "legend colors must be distinct per category: %s" % colors_l)

    # P11 editable text + provenance
    svg_text = svg_path.read_text(encoding="utf-8")
    missing_text = [lb for lb in labels if (">%s<" % lb) not in svg_text]
    no_source = [n["label"] for n in nodes if not n["source"]] + \
                [e["rel"] for e in edges if not e["source"]]
    chk("P11 svg_text_editable_and_provenanced",
        (b"<text" in svg_path.read_bytes()) and not missing_text and not no_source,
        "labels missing as real <text>: %s; elements without data-source: %s"
        % (missing_text, no_source))

    # P12 exports
    recs = [verify_export(p) for p in exports]
    if degrade:
        chk("P12 degrade_consistent", not exports,
            "export_unavailable set but %d export(s) still claimed" % len(exports))
    else:
        chk("P12 exports_exist", len(exports) >= 3 and all(r["exists"] for r in recs),
            "claimed=%d exports; missing=%s" % (len(exports),
            [r["path"] for r in recs if not r["exists"]] or "none"))
        chk("P12 export_magic", all(r["magic_ok"] for r in recs if r["exists"]),
            "bad magic bytes: %s" % [r["path"] for r in recs
                                     if r["exists"] and not r["magic_ok"]])
        svgs = [r for r in recs if r["path"].lower().endswith(".svg") and r["exists"]]
        if svgs:
            chk("P12 svg_text_editable", all(r["text_layered"] for r in svgs),
                "editable source requires real <text>")

    report = {
        "tool": "pathway_check.py", "svg": str(svg_path),
        "nodes": len(nodes), "edges": len(edges),
        "checks": checks, "errors": errors, "warnings": warnings,
        "exports": recs, "all_pass": not errors,
    }
    return report


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description="Audit the pathway SVG against ledger/layout/semantics/source.")
    ap.add_argument("--ledger", required=True)
    ap.add_argument("--layout", required=True)
    ap.add_argument("--svg", required=True)
    ap.add_argument("--source", required=True,
                    help="comma-separated source text files (quote floor)")
    ap.add_argument("--exports", default="",
                    help="comma-separated claimed export files")
    ap.add_argument("--degrade", action="store_true",
                    help="export_unavailable mode: no exports may be claimed")
    ap.add_argument("--json", dest="json_out", default=None)
    args = ap.parse_args(argv)
    exports = [p for p in args.exports.split(",") if p.strip()]
    sources = {}
    for s in args.source.split(","):
        s = s.strip()
        if not s:
            continue
        p = Path(s)
        if not p.is_file():
            print("[pathway_check] source file missing: %s" % p, file=sys.stderr)
            return 2
        sources[p.name] = p.read_text(encoding="utf-8-sig", errors="replace")
    try:
        report = audit(Path(args.ledger), Path(args.layout), Path(args.svg),
                       sources, exports, args.degrade)
    except (OSError, ValueError, ET.ParseError) as exc:
        print("[pathway_check] unreadable input: %s" % exc, file=sys.stderr)
        return 2
    if args.json_out:
        Path(args.json_out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.json_out).write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for e in report["errors"]:
        print("FAIL", e)
    for w in report["warnings"]:
        print("WARN", w)
    print("summary: nodes=%d edges=%d checks=%d errors=%d all_pass=%s" % (
        report["nodes"], report["edges"], len(report["checks"]),
        len(report["errors"]), report["all_pass"]))
    return 0 if report["all_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
