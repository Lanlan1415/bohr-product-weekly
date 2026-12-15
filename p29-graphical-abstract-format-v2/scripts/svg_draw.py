#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""svg_draw.py -- deterministic layered SVG writer for scientific figures (stdlib only).

The graphics-lane fact floor: the editable source is the SVG itself (text
layers stay text, groups are named layers), every element carries a
data-source id, and the render/export step is separate.

Primitives (all coordinates in a 1000x750 default canvas, y down):
  box(x, y, w, h, label, layer, fill, shape=rect|round)   -> node
  arrow(x1, y1, x2, y2, label, layer, kind=activ|inhib|bind|flow)  -> edge
  label(x, y, text, layer, size, anchor)
  legend(entries, x, y, layer)                            -> swatches
  panel(x, y, w, h, title, layer)                         -> container

Document:
  doc = SvgDoc(width, height, title)
  doc.box(...); doc.arrow(...); ...
  doc.write(path)                 # pretty SVG, groups named layer_<name>
  doc.inventory()                 # element list for result.json provenance

Every element gets id="el-<n>" and data-layer; arrows reference
marker defs per kind (arrowheads: triangle=activ, bar=inhib, dot=bind,
open=flow). Text is real <text> (never outlined), so the file stays
editable in Inkscape/Illustrator/draw.io.

Deterministic: same calls -> same bytes. No network, stdlib only.
"""
from __future__ import annotations

import html
import json
from pathlib import Path

MARKERS = {
    "activ": ("triangle", "#333333"),
    "inhib": ("bar", "#c0392b"),
    "bind": ("dot", "#2471a3"),
    "flow": ("open", "#7d6608"),
}
PALETTE = ["#d6eaf8", "#d5f5e3", "#fcf3cf", "#fadbd8", "#e8daef", "#f2f3f4"]


class SvgDoc:
    def __init__(self, width: int = 1000, height: int = 750, title: str = ""):
        self.width, self.height, self.title = width, height, title
        self.layers: dict[str, list[str]] = {}
        self._n = 0
        self.kinds_used: set[str] = set()
        self.colored_kinds: set[tuple[str, str]] = set()  # (kind, color) pairs

    def _next_id(self) -> str:
        self._n += 1
        return "el-%03d" % self._n

    def _add(self, layer: str, svg: str, meta: dict) -> str:
        eid = self._next_id()
        meta_out = ' data-layer="%s"' % html.escape(layer)
        for k, v in meta.items():
            meta_out += ' data-%s="%s"' % (k, html.escape(str(v)))
        self.layers.setdefault(layer, []).append(
            '<g id="%s"%s>%s</g>' % (eid, meta_out, svg))
        return eid

    def box(self, x, y, w, h, label, layer="main", fill=None,
            shape="rect", font=14, source="", data=None) -> str:
        fill = fill or PALETTE[len(self.layers.get(layer, [])) % len(PALETTE)]
        radius = 10 if shape == "round" else 0
        svg = ('<rect x="%g" y="%g" width="%g" height="%g" rx="%g" '
               'fill="%s" stroke="#555" stroke-width="1.5"/>' % (x, y, w, h, radius, fill))
        ty = y + h / 2 + font * 0.35
        svg += ('<text x="%g" y="%g" font-size="%d" text-anchor="middle" '
                'font-family="Helvetica,Arial,sans-serif">%s</text>'
                % (x + w / 2, ty, font, html.escape(label)))
        meta = {"kind": "node", "label": label}
        if source:
            meta["source"] = source
        if data:
            meta.update(data)
        return self._add(layer, svg, meta)

    def arrow(self, x1, y1, x2, y2, label="", layer="edges",
              kind="activ", dash=False, source="", data=None,
              color="#333") -> str:
        # p3i04 adaptation of p3tool/svg_draw.py: `color` parameter (medium
        # encoding material/energy/info) and `dash` may be a custom pattern
        # string ("2,3" = dotted). Behavior otherwise identical to p3tool.
        kind = kind if kind in MARKERS else "activ"
        if color == "#333":  # p3tool default: marker keeps the kind's own color
            self.kinds_used.add(kind)
            marker_ref = "url(#mk-%s)" % kind
        else:  # medium encoding: arrowhead follows the line color
            self.colored_kinds.add((kind, color))
            marker_ref = "url(#mk-%s-c%s)" % (kind, self._cid(color))
        if isinstance(dash, str):
            dash_attr = ' stroke-dasharray="%s"' % dash if dash else ""
        else:
            dash_attr = ' stroke-dasharray="6,4"' if dash else ""
        svg = ('<line x1="%g" y1="%g" x2="%g" y2="%g" stroke="%s" '
               'stroke-width="2" marker-end="%s"%s/>'
               % (x1, y1, x2, y2, html.escape(color), marker_ref, dash_attr))
        if label:
            mx, my = (x1 + x2) / 2, (y1 + y2) / 2
            svg += ('<text x="%g" y="%g" font-size="12" text-anchor="middle" '
                    'fill="%s">%s</text>' % (mx, my - 4, html.escape(color),
                                             html.escape(label)))
        meta = {"kind": "edge", "arrow": kind, "label": label}
        if source:
            meta["source"] = source
        if data:
            meta.update(data)
        return self._add(layer, svg, meta)

    def label(self, x, y, text, layer="labels", size=13,
              anchor="start", color="#222") -> str:
        svg = ('<text x="%g" y="%g" font-size="%d" text-anchor="%s" '
               'fill="%s" font-family="Helvetica,Arial,sans-serif">%s</text>'
               % (x, y, size, anchor, color, html.escape(text)))
        return self._add(layer, svg, {"kind": "label", "label": text})

    def panel(self, x, y, w, h, title, layer="panels") -> str:
        svg = ('<rect x="%g" y="%g" width="%g" height="%g" fill="none" '
               'stroke="#999" stroke-width="1" stroke-dasharray="3,3"/>' % (x, y, w, h))
        svg += ('<text x="%g" y="%g" font-size="13" font-weight="bold" '
                'fill="#555">%s</text>' % (x + 6, y + 16, html.escape(title)))
        return self._add(layer, svg, {"kind": "panel", "label": title})

    def legend(self, entries, x, y, layer="legend", swatch=18, gap=22) -> str:
        svg = ""
        for i, (color, text) in enumerate(entries):
            yy = y + i * gap
            svg += ('<rect x="%g" y="%g" width="%d" height="%d" fill="%s" '
                    'stroke="#555"/>' % (x, yy, swatch, swatch - 4, color))
            svg += ('<text x="%g" y="%g" font-size="12">%s</text>'
                    % (x + swatch + 6, yy + swatch - 8, html.escape(text)))
        return self._add(layer, svg, {"kind": "legend"})

    @staticmethod
    def _cid(color: str) -> str:
        return "".join(ch for ch in color if ch.isalnum()).lower()

    def to_svg(self) -> str:
        defs = ['<defs>']
        marker_jobs: list[tuple[str, str, str]] = []  # (marker id, shape, color)
        for kind, (shape, color) in MARKERS.items():
            if kind in self.kinds_used:
                marker_jobs.append((kind, shape, color))
        for kind, color in sorted(self.colored_kinds):
            shape = MARKERS[kind][0]
            marker_jobs.append(("%s-c%s" % (kind, self._cid(color)), shape, color))
        for mid, shape, color in marker_jobs:
            if shape == "triangle":
                body = ('<path d="M0,0 L10,4 L0,8 z" fill="%s"/>' % color)
            elif shape == "bar":
                body = ('<path d="M8,0 L8,8" stroke="%s" stroke-width="2"/>' % color)
            elif shape == "dot":
                body = ('<circle cx="4" cy="4" r="3" fill="%s"/>' % color)
            else:
                body = ('<path d="M0,0 L10,4 L0,8" fill="none" stroke="%s" '
                        'stroke-width="1.6"/>' % color)
            defs.append('<marker id="mk-%s" markerWidth="10" markerHeight="8" '
                        'refX="9" refY="4" orient="auto">%s</marker>' % (mid, body))
        defs.append('</defs>')
        title = ('<title>%s</title>' % html.escape(self.title)) if self.title else ""
        body = "\n".join(
            '<g id="layer_%s">\n%s\n</g>' % (html.escape(name), "\n".join(parts))
            for name, parts in self.layers.items())
        return ('<?xml version="1.0" encoding="UTF-8"?>\n'
                '<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" '
                'viewBox="0 0 %d %d">%s%s\n%s\n</svg>\n'
                % (self.width, self.height, self.width, self.height,
                   "".join(defs), title, body))

    def write(self, path) -> str:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        svg = self.to_svg()
        path.write_text(svg, encoding="utf-8")
        return str(path)

    def inventory(self) -> list[dict]:
        out = []
        for name, parts in self.layers.items():
            for part in parts:
                meta = {"layer": name, "id": part.split('"')[1] if '"' in part else ""}
                for key in ("kind", "label", "arrow", "source"):
                    start = part.find('data-%s="' % key)
                    if start >= 0:
                        seg = part[start + len('data-%s="' % key):]
                        meta[key] = seg[:seg.find('"')]
                out.append(meta)
        return out


def build_figure() -> SvgDoc:
    doc = SvgDoc(title="selftest")
    doc.panel(20, 20, 460, 300, "Pathway A")
    doc.box(60, 90, 120, 50, "Receptor", layer="nodes", source="P3")
    doc.box(300, 90, 120, 50, "Kinase", layer="nodes", source="P3")
    doc.arrow(180, 115, 300, 115, "phosphorylates", kind="activ", source="P3")
    doc.arrow(300, 140, 180, 140, "blocks", kind="inhib", source="P4", dash=True)
    doc.label(60, 200, "Cytosol compartment", layer="labels")
    doc.legend([("#d6eaf8", "node type 1"), ("#d5f5e3", "node type 2")], 60, 240)
    return doc


def selftest() -> int:
    doc = build_figure()
    path = doc.write("selftest_out/selftest.svg")
    svg = Path(path).read_text(encoding="utf-8")
    doc2 = build_figure()
    path2 = doc2.write("selftest_out/s2.svg")
    checks = [
        ("single line layer", '<g id="layer_edges">' in svg),
        ("markers defined", 'marker id="mk-activ"' in svg and 'id="mk-inhib"' in svg),
        ("text preserved", ">Receptor</text>" in svg),
        ("provenance", 'data-source="P3"' in svg),
        ("inventory complete", len(doc.inventory()) == 7),
        ("deterministic", Path("selftest_out/selftest.svg").read_bytes()
         == Path(path2).read_bytes()),
    ]
    ok = True
    for name, passed in checks:
        print(("PASS" if passed else "FAIL"), name)
        ok = ok and passed
    print("inventory sample:", json.dumps(doc.inventory()[:2], ensure_ascii=False))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(selftest())
