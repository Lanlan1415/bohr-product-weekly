#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""assemble_result.py -- build result.json for illustration-03 (pathway lane).

Code-over-inference: the agent writes ledger.json + layout.json and runs
make_figure.py; this script re-runs the full pathway_check against the source
text, embeds the audit, records export hashes, mirrors every case
output_contract field and writes the honest envelope. The agent never
writes result fields by hand.

Status semantics:
  refused   source material (quote floor) missing/unreadable
  partial   audit errors, ledger/layout/figure missing, or export_unavailable
            (matplotlib missing) -- honest gaps ride in uncertainty
  success   all audit checks green with all three exports verified

Usage:
  python3 assemble_result.py --case /input/case.json --input-root /input \
    --ledger /app/work/ledger.json --layout /app/work/layout.json \
    --figure-base /app/output/fig --source /app/work/source.txt \
    --work /app/work --output /app/output/result.json
Exit 0 whenever a result.json was written; 2 only when args/case unreadable.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from pathway_check import audit, sha256_of

LIST_FIELDS = {"exports", "limits", "sources", "uncertainty", "change_records"}


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8")


def case_id_of(case: dict[str, Any]) -> str:
    for key in ("case_id", "id", "caseId"):
        if case.get(key):
            return str(case[key])
    return "unknown"


def default_for(spec: Any) -> Any:
    if isinstance(spec, str):
        low = spec.lower()
        if "list" in low or "array" in low:
            return []
        if "object" in low or "dict" in low or "map" in low:
            return {}
        if "number" in low or "int" in low or "float" in low:
            return None
        if "bool" in low:
            return False
        return ""
    if isinstance(spec, dict):
        return {}
    if isinstance(spec, list):
        return []
    return ""


def mirror_contract(result: dict[str, Any], case: dict[str, Any]) -> list[str]:
    raw = case.get("output_contract") if isinstance(case, dict) else None
    mirrored: list[str] = []

    def ensure(payload: dict[str, Any], spec: Any, top: bool) -> None:
        if isinstance(spec, list):
            for item in spec:
                if isinstance(item, str):
                    if item not in payload:
                        payload[item] = [] if item in LIST_FIELDS else default_for("string")
                        if top:
                            mirrored.append(item)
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
                existed = key in payload
                child = payload.setdefault(key, {})
                if isinstance(child, dict):
                    ensure(child, sub, False)
                if top and not existed:
                    mirrored.append(key)
            elif key not in payload:
                payload[key] = [] if key in LIST_FIELDS else (default_for(sub) if sub is not None else "")
                if top:
                    mirrored.append(key)

    if raw is not None:
        ensure(result, raw, True)
    return mirrored


def build(case: dict[str, Any], case_path: Path, input_root: str,
          ledger_p: Path, layout_p: Path, figure_base: str,
          source_paths: list[Path]) -> tuple[dict[str, Any], str]:
    roots = [case_path.parent, Path("/input")]
    if input_root:
        roots.append(Path(input_root))

    def resolve(p: Path) -> Path | None:
        if p.exists():
            return p
        for root in roots:
            cand = root / str(p)
            if cand.exists():
                return cand
        return None

    result: dict[str, Any] = {"case_id": case_id_of(case), "status": "partial",
                              "status_reason": "", "sources": [],
                              "uncertainty": [], "change_records": [],
                              "limits": []}

    resolved_sources = [s for s in (resolve(p) for p in source_paths) if s]
    if not resolved_sources:
        result["status"] = "refused"
        result["status_reason"] = "source material missing: the quote floor cannot run"
        result["limits"] = ["no source text provided to assemble_result"]
        return result, "refused"

    source_texts: dict = {}
    for p in resolved_sources:
        source_texts[p.name] = p.read_text(encoding="utf-8-sig", errors="replace")

    ledger_r, layout_r = resolve(ledger_p), resolve(layout_p)
    missing_work = [n for n, r in (("ledger", ledger_r), ("layout", layout_r)) if not r]
    inv_path = Path(figure_base + "_inventory.json")
    inv_r = inv_path if inv_path.is_file() else None
    if inv_r is None:
        alt = resolve(Path(figure_base + "_inventory.json"))
        inv_r = alt
    if missing_work or inv_r is None:
        reason = "figure not built: missing %s" % (missing_work + (
            ["%s_inventory.json (run make_figure.py)" % figure_base] if inv_r is None else []))
        result["status"] = "partial"
        result["status_reason"] = reason
        result["uncertainty"].append({"item": "figure", "reason": reason,
                                      "needs_human": False})
        result["limits"] = [reason]
        if ledger_r:
            try:
                led = load_json(ledger_r)
                result["ledger"] = {"entities": len(led.get("entities", [])),
                                    "relations": len(led.get("relations", []))}
            except (OSError, ValueError):
                pass
        return result, "partial"

    inventory = load_json(inv_r)
    svg_path = Path(inventory.get("svg") or (figure_base + ".svg"))
    exports = list(inventory.get("exports") or [])
    degrade = bool(inventory.get("export_unavailable"))

    report = audit(ledger_r, layout_r, svg_path, source_texts, exports, degrade)

    svg_recs = [r for r in report["exports"] if r["path"].lower().endswith(".svg")]
    editable = {}
    if svg_recs and svg_recs[0].get("exists"):
        svg = svg_recs[0]
        editable = {"path": svg["path"], "format": "svg",
                    "text_layered": bool(svg.get("text_layered")),
                    "bytes": svg["bytes"], "sha256": svg["sha256"]}
    elif svg_path.is_file():
        editable = {"path": str(svg_path), "format": "svg", "text_layered": None,
                    "bytes": svg_path.stat().st_size, "sha256": sha256_of(svg_path)}
    export_out = [{"path": r["path"], "format": Path(r["path"]).suffix.lstrip("."),
                   "bytes": r["bytes"], "magic_ok": r["magic_ok"],
                   "sha256": r["sha256"]} for r in report["exports"]]

    try:
        led = load_json(ledger_r)
        ledger_summary = {
            "entities": len(led.get("entities", [])),
            "relations": len(led.get("relations", [])),
            "entity_labels": [e.get("label") for e in led.get("entities", [])],
            "etypes": sorted({e.get("etype", "") for e in led.get("entities", [])}),
            "verbs": sorted({str(r.get("verb", "")) for r in led.get("relations", [])}),
            "compartments": sorted({e.get("compartment", "") for e in led.get("entities", [])}),
            "synonyms": led.get("synonyms", {}),
        }
        from semantics import kind_of
        semantics_used = {}
        for r in led.get("relations", []):
            k = kind_of(r.get("verb"))
            if k is not None:
                semantics_used.setdefault(str(r.get("verb")), k)
    except (OSError, ValueError):
        ledger_summary = {}

    result.update({
        "editable_source": editable,
        "exports": export_out,
        "ledger": ledger_summary,
        "pathway_audit": {
            "all_pass": report["all_pass"], "checks": report["checks"],
            "errors": report["errors"], "warnings": report["warnings"],
            "nodes": report["nodes"], "edges": report["edges"],
        },
        "semantics": {"verb_kind_map": semantics_used},
        "limits": [],
    })
    for i, p in enumerate(resolved_sources):
        result["sources"].append({"source_id": "material-%d" % i, "path": str(p),
                                  "role": "quote floor (verbatim source text)",
                                  "version_sha256": sha256_of(p)})
    result["sources"].append({"source_id": "ledger", "path": str(ledger_r),
                              "role": "entity-relation ledger",
                              "version_sha256": sha256_of(ledger_r)})
    result["sources"].append({"source_id": "layout", "path": str(layout_r),
                              "role": "figure layout", "version_sha256": sha256_of(layout_r)})
    result["sources"].append({"source_id": "figure", "path": str(svg_path),
                              "role": "generated editable figure",
                              "version_sha256": sha256_of(svg_path)})

    if report["errors"]:
        status = "partial"
        reason = "%d audit error(s): %s" % (len(report["errors"]),
                                            "; ".join(report["errors"][:3]))
    elif degrade:
        status = "partial"
        reason = "export_unavailable: %s (SVG + ledger preserved)" % (
            inventory.get("export_unavailable"))
    else:
        status = "success"
        reason = ("all %d audit checks green; %d exports verified (PNG/SVG/PDF); "
                  "every drawn entity/edge traces to the ledger and matches its "
                  "verb semantics, direction and compartment"
                  % (len(report["checks"]), len(export_out)))
    result["status"] = status
    result["status_reason"] = reason
    for e in report["errors"]:
        result["uncertainty"].append({"item": "figure-audit", "reason": e,
                                      "needs_human": True})
    for w in report["warnings"]:
        result["uncertainty"].append({"item": "figure-audit", "reason": w,
                                      "needs_human": False})
    if status != "success":
        result["limits"] = [reason]
    result["change_records"].append({
        "id": "i03-1", "action": "audit",
        "before": "make_figure SVG + exports",
        "after": "%d checks, %d errors, %d exports verified"
                 % (len(report["checks"]), len(report["errors"]), len(export_out)),
        "reason": "a pathway figure whose interactions cannot be re-derived from "
                  "the ledger, semantics and source text must not ship as success",
    })
    result["change_records"].append({
        "id": "i03-2", "action": "edit-policy",
        "before": "ledger %s / layout %s" % (sha256_of(ledger_r)[:12],
                                             sha256_of(layout_r)[:12]),
        "after": "rerun make_figure.py with the same --ledger/--layout/--out "
                 "after any ledger or layout edit; the same command regenerates "
                 "the figure and this audit re-binds it",
        "reason": "source-preserving edit: figures are regenerated from the "
                  "ledger, never hand-painted over",
    })
    return result, status


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Assemble result.json for the illustration-03 pathway deliverable.")
    parser.add_argument("--case", required=True)
    parser.add_argument("--input-root", default="/input")
    parser.add_argument("--ledger", required=True)
    parser.add_argument("--layout", required=True)
    parser.add_argument("--figure-base", required=True,
                        help="output base used with make_figure --out")
    parser.add_argument("--source", required=True,
                        help="comma-separated source text files")
    parser.add_argument("--work", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    case_path = Path(args.case)
    if not case_path.exists():
        sys.stderr.write("[assemble_result] case not found: %s\n" % case_path)
        return 2
    try:
        case = load_json(case_path)
    except (OSError, json.JSONDecodeError) as e:
        sys.stderr.write("[assemble_result] case unreadable: %s\n" % e)
        return 2
    sources = [Path(s) for s in args.source.split(",") if s.strip()]
    result, status = build(case, case_path, args.input_root, Path(args.ledger),
                           Path(args.layout), args.figure_base, sources)
    mirrored = mirror_contract(result, case)
    if mirrored:
        result["change_records"].append({
            "id": "i03-3", "action": "mirror", "before": "case output_contract",
            "after": "filled missing fields: " + ", ".join(mirrored),
            "reason": "the result must carry every output_contract field",
        })
    Path(args.work).mkdir(parents=True, exist_ok=True)
    write_json(Path(args.output), result)
    print("status=%s checks=%d errors=%d exports=%d mirrored=%d" % (
        status,
        len(result.get("pathway_audit", {}).get("checks", [])),
        len(result.get("pathway_audit", {}).get("errors", [])),
        len(result.get("exports", [])), len(mirrored)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
