#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""make_skeleton.py -- auto-generate ready-to-edit skeletons from /input (G01).

Reduces the eval agent's failure surface: instead of authoring four JSON files
from scratch, the agent runs this ONCE and gets

  /app/work/source_inventory.json  -- entities harvested from case materials
  /app/work/style_tokens.json      -- default academic tokens (edit colors only)
  /app/work/asset_map.json         -- asset ledger harvested from the case
  /app/work/figures.json           -- one minimal figure per source figure
  /app/output/result.json          -- honest skeleton (status=partial) NOW
  /app/output/style_tokens.json, asset_map.json (copies, kept in sync)

Harvest rules (conservative, from case.json/task.md text):
  - entities: objects named in case materials (object/对象/element keys, and
    labelled items inside asset lists); dedupe by label;
  - assets: every entry under any asset-like key with an id/path/name;
  - figures: one stub per source figure found (svg/figure keys) or per
    "图N/figureN" mention, else two generic panels;
  - result.json: mirrors case output_contract fields with status=partial.

Usage:
  python3 -I make_skeleton.py --case /input/case.json [--task /input/task.md] \
      --work /app/work --output /app/output
Exit 0 = skeletons written (files always written, even for thin cases).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

DEFAULT_TOKENS = {
    "palette": {"primary": "#2e74b5", "secondary": "#ed7d31",
                "neutral": "#d5f5e3", "alert": "#c0392b",
                "ink": "#555555", "text": "#222222", "muted": "#7f8c8d"},
    "font": {"family": "Helvetica,Arial,sans-serif",
             "size_label": 14, "size_annotation": 12},
    "stroke": {"width": 1.5, "color": "ink", "relation_color": "ink"},
    "icons": {
        "receptor": {"shape": "round", "fill": "primary"},
        "enzyme": {"shape": "round", "fill": "secondary"},
        "molecule": {"shape": "rect", "fill": "neutral"},
        "product": {"shape": "rect", "fill": "neutral"},
        "default": {"shape": "round", "fill": "primary"},
    },
}
ICON_KEYS = list(DEFAULT_TOKENS["icons"].keys())
ASSET_KEYS = ("asset", "素材", "icon", "图标", "element", "素材")
ENTITY_KEYS = ("object", "对象", "entity", "要素", "item")
FIG_KEYS = ("figure", "图", "fig")
COLOR_RE = re.compile(r"#[0-9a-fA-F]{6}\b")


def norm(s: str) -> str:
    return unicodedata.normalize("NFC", str(s)).strip()


def load(path: Path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def walk(node, depth=0):
    if depth > 6:
        return
    if isinstance(node, dict):
        for k, v in node.items():
            yield k, v
            yield from walk(v, depth + 1)
    elif isinstance(node, list):
        for v in node:
            yield None, v
            yield from walk(v, depth + 1)


def harvest(case: dict, task_text: str) -> dict:
    entities: list[dict] = []
    assets: list[dict] = []
    figures: list[str] = []
    colors: list[str] = []
    seen_e, seen_a, seen_f = set(), set(), set()

    def add_entity(label, meaning=""):
        label = norm(label)
        if not label or len(label) > 60 or label.lower() in seen_e:
            return
        seen_e.add(label.lower())
        entities.append({"id": "e_%d" % (len(entities) + 1),
                         "label": label, "meaning": norm(meaning)[:120]})

    def add_asset(label, source=""):
        label = norm(label)
        if not label or label.lower() in seen_a:
            return
        seen_a.add(label.lower())
        assets.append({"asset_id": "A%d" % (len(assets) + 1),
                       "label": label[:60], "source": norm(source)[:80],
                       "count_required": 1})

    for k, v in walk(case):
        kl = str(k).lower() if k is not None else ""
        if isinstance(v, str):
            for c in COLOR_RE.findall(v):
                if c.lower() not in [x.lower() for x in colors]:
                    colors.append(c)
        if any(key in kl for key in ENTITY_KEYS) and isinstance(v, (str, dict, list)):
            items = v if isinstance(v, list) else ([v] if isinstance(v, dict) else [v])
            for item in items[:40]:
                if isinstance(item, dict):
                    lab = item.get("label") or item.get("name") or item.get("text")
                    if lab:
                        add_entity(lab, str(item.get("meaning") or item.get("description") or ""))
                elif isinstance(item, str):
                    add_entity(item)
        if any(key in kl for key in ASSET_KEYS) and isinstance(v, (str, dict, list)):
            items = v if isinstance(v, list) else ([v] if isinstance(v, dict) else [v])
            for item in items[:40]:
                if isinstance(item, dict):
                    lab = (item.get("asset_id") or item.get("label")
                           or item.get("name") or item.get("path"))
                    if lab:
                        add_asset(lab, str(item.get("path") or item.get("source") or ""))
                elif isinstance(item, str):
                    add_asset(item)
        if any(key in kl for key in FIG_KEYS) and isinstance(v, (str, dict, list)):
            items = v if isinstance(v, list) else ([v] if isinstance(v, dict) else [v])
            for item in items[:20]:
                lab = ""
                if isinstance(item, dict):
                    lab = item.get("fig_id") or item.get("id") or item.get("name") or ""
                elif isinstance(item, str):
                    lab = item
                lab = norm(lab)
                if lab and lab.lower() not in seen_f:
                    seen_f.add(lab.lower())
                    figures.append(lab)

    for m in re.finditer(r"(?:图|Figure|Fig\.?)\s*([0-9]+[A-Za-z]?)", task_text):
        lab = "fig" + m.group(1)
        if lab.lower() not in seen_f:
            seen_f.add(lab.lower())
            figures.append(lab)
    if not entities:
        add_entity("对象A（按案例对象说明补全）")
    if not figures:
        figures = ["fig1", "fig2"]
    return {"entities": entities, "assets": assets, "figures": figures,
            "colors_in_case": colors[:12]}


def build_figures_spec(fig_ids: list[str], entities: list[dict]) -> dict:
    figs = []
    for i, fid in enumerate(fig_ids):
        ents = []
        for j, e in enumerate(entities[:6]):
            ents.append({"id": "e%d_%d" % (i + 1, j + 1),
                         "token": "default",
                         "label": e["label"],
                         "x": 80 + (j % 3) * 240, "y": 100 + (j // 3) * 110,
                         "w": 140, "h": 54})
        figs.append({"fig_id": fid, "title": "%s（风格统一稿）" % fid,
                     "width": 900, "height": 500,
                     "panels": [{"x": 20, "y": 20, "w": 700, "h": 300,
                                 "title": "%s" % fid}],
                     "entities": ents,
                     "relations": [],
                     "asset_placements": [],
                     "labels": [{"x": 40, "y": 460,
                                 "text": "TODO-edit: 补全 %s 的对象与关系" % fid}]})
    return {"figures": figs}


def skeleton_result(case: dict, note: str) -> dict:
    raw = case.get("output_contract")
    result = {"case_id": case.get("case_id", "unknown"), "status": "partial",
              "status_reason": "skeleton delivery: " + note,
              "sources": [], "uncertainty": [{"item": "skeleton",
              "reason": note, "needs_human": True}],
              "change_records": [], "limits": [note],
              "figures": [], "style_config": "/app/output/style_tokens.json",
              "asset_mapping": "/app/output/asset_map.json", "style_audit": {}}

    def ensure(payload, spec, top):
        if isinstance(spec, list):
            for item in spec:
                if isinstance(item, str):
                    if item not in payload:
                        payload[item] = []
                else:
                    ensure(payload, item, top)
            return
        if not isinstance(spec, dict):
            return
        for key, sub in spec.items():
            if key in ("required", "fields", "lists", "optional", "notes"):
                ensure(payload, sub, top)
                continue
            if isinstance(sub, dict):
                child = payload.setdefault(key, {})
                if isinstance(child, dict):
                    ensure(child, sub, False)
            elif key not in payload:
                payload[key] = [] if isinstance(sub, list) else ""
    ensure(result, raw, True)
    return result


def main() -> int:
    ap = argparse.ArgumentParser(description="Auto-generate G01 skeletons from /input.")
    ap.add_argument("--case", required=True)
    ap.add_argument("--task", default="/input/task.md")
    ap.add_argument("--work", required=True)
    ap.add_argument("--output", default="/app/output")
    args = ap.parse_args()
    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=True)
    work = Path(args.work)
    work.mkdir(parents=True, exist_ok=True)
    case_path = Path(args.case)
    case = load(case_path) if case_path.exists() else {}
    task_text = ""
    tp = Path(args.task)
    if tp.exists():
        task_text = tp.read_text(encoding="utf-8-sig", errors="replace")
    harvest_result = harvest(case, task_text)
    note = ("skeleton from make_skeleton.py: edit style_tokens.json (colors), "
            "figures.json (对象布局与关系), asset_map.json (数量)；然后重跑 "
            "svg_series.py + style_audit.py + assemble_result.py")

    tokens_path = work / "style_tokens.json"
    if not tokens_path.exists():
        tokens_path.write_text(json.dumps(DEFAULT_TOKENS, ensure_ascii=False, indent=2) + "\n",
                               encoding="utf-8")
    (work / "source_inventory.json").write_text(
        json.dumps({"entities": harvest_result["entities"]}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    (work / "asset_map.json").write_text(
        json.dumps({"assets": harvest_result["assets"]} if harvest_result["assets"]
                   else {"assets": [{"asset_id": "A1", "label": "TODO-edit: 素材1",
                                     "entity": None, "count_required": 1}]},
                   ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (work / "figures.json").write_text(
        json.dumps(build_figures_spec(harvest_result["figures"],
                                      harvest_result["entities"]),
                   ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    shutilish = [("style_tokens.json", tokens_path), ("asset_map.json", work / "asset_map.json")]
    for name, src in shutilish:
        (out / name).write_text(src.read_text(encoding="utf-8"), encoding="utf-8")
    (out / "result.json").write_text(
        json.dumps(skeleton_result(case, note), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    if harvest_result["colors_in_case"]:
        (work / "colors_found_in_case.txt").write_text(
            "\n".join(harvest_result["colors_in_case"]) + "\n", encoding="utf-8")
    print("skeleton written: entities=%d assets=%d figures=%s"
          % (len(harvest_result["entities"]), len(harvest_result["assets"]),
             harvest_result["figures"]))
    print("next: edit /app/work/{style_tokens,asset_map,figures}.json -> "
          "svg_series -> style_audit -> assemble")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
