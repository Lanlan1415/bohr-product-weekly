#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""assemble_result.py -- build result.json for illustration-05 (GA lane).

Code-over-inference: the agent writes ga_workorder.json (the source-bound
panel map) and runs ga_build.py; this script re-runs the FULL ga_check
against the shipped SVG + source text, embeds the audit, records export
hashes, mirrors every case output_contract field and writes the honest
envelope. The agent never writes result fields by hand.

Status semantics:
  refused   workorder missing/unreadable (no panel map, nothing to audit)
  partial   audit errors, mapping missing, or export_unavailable (raster
            renderer missing) -- honest gaps ride in uncertainty
  success   all audit checks green with SVG+PNG+PDF all verified

Usage:
  python3 assemble_result.py --case /input/case.json --input-root /input \
    --workorder /app/work/ga_workorder.json --source /app/work/source.txt \
    --svg /app/output/fig.svg --mapping /app/output/fig_mapping.json \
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

from ga_check import audit, sha256_of, read_text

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


def resolve_in(p: Path, case_path: Path, input_root: str) -> Path | None:
    if p.exists():
        return p
    for root in (case_path.parent, Path("/input"),
                 Path(input_root) if input_root else None):
        if root is None:
            continue
        cand = root / str(p)
        if cand.exists():
            return cand
    return None


def build(case: dict[str, Any], case_path: Path, input_root: str,
          wo_path: Path, source_path: Path, svg_path: Path,
          mapping_path: Path) -> tuple[dict[str, Any], str]:
    result: dict[str, Any] = {
        "case_id": case_id_of(case), "status": "partial", "status_reason": "",
        "sources": [], "uncertainty": [], "change_records": [], "limits": [],
    }

    wo_r = resolve_in(wo_path, case_path, input_root)
    if wo_r is None:
        result["status"] = "refused"
        result["status_reason"] = "ga_workorder.json missing or unreadable"
        result["limits"] = ["workorder missing: %s" % wo_path]
        return result, "refused"
    try:
        wo = load_json(wo_r)
    except (OSError, ValueError) as exc:
        result["status"] = "refused"
        result["status_reason"] = "workorder unreadable: %s" % exc
        result["limits"] = ["workorder unreadable"]
        return result, "refused"
    svg_r = resolve_in(svg_path, case_path, input_root)
    if svg_r is None:
        result["status"] = "refused"
        result["status_reason"] = "figure SVG missing: run ga_build.py first"
        result["limits"] = ["svg missing: %s" % svg_path]
        return result, "refused"

    source_r = resolve_in(source_path, case_path, input_root)
    source_text = read_text(source_r) if source_r else ""
    if not source_text.strip():
        result["uncertainty"].append({
            "item": "source", "needs_human": True,
            "reason": "source text empty/unavailable: quote binding A2 cannot "
                      "be verified against the material"})
    mapping_r = resolve_in(mapping_path, case_path, input_root)
    mapping: dict[str, Any] = {}
    if mapping_r is not None:
        try:
            mapping = load_json(mapping_r)
        except (OSError, ValueError):
            mapping = {}

    report = audit(wo, source_text, svg_r, mapping or None)
    unavailable = bool(mapping.get("export_unavailable"))
    exports_out = []
    for p in mapping.get("exports", []) or []:
        path = Path(p)
        rec = {"path": str(p), "format": path.suffix.lstrip("."),
               "exists": path.is_file(), "bytes": path.stat().st_size if path.is_file() else 0,
               "sha256": sha256_of(path) if path.is_file() else ""}
        exports_out.append(rec)
    svg_bytes = svg_r.read_bytes()
    result.update({
        "editable_source": {
            "path": str(svg_r), "format": "svg",
            "text_layered": b"<text" in svg_bytes,
            "bytes": len(svg_bytes), "sha256": sha256_of(svg_r),
        },
        "exports": exports_out,
        "panel_map": {
            "title": wo.get("title", ""),
            "panels": [{"id": p["id"], "role": p.get("role", ""),
                        "order": p.get("order", 0), "title": p.get("title", ""),
                        "claim": p.get("claim", "")} for p in wo.get("panels", [])],
            "entities": len(wo.get("entities", [])),
            "encodings": len(wo.get("encodings", [])),
            "legend_entries": len(wo.get("legend", [])),
            "workorder_sha256": sha256_of(wo_r),
        },
        "ga_audit": {
            "all_pass": report["all_pass"], "checks": report["checks"],
            "errors": report["errors"], "warnings": report["warnings"],
        },
        "limits": [],
    })
    result["sources"] = [
        {"source_id": "workorder", "path": str(wo_r),
         "role": "source-bound panel map", "version_sha256": sha256_of(wo_r)},
        {"source_id": "source_text", "path": str(source_r) if source_r else "",
         "role": "research summary for quote binding",
         "version_sha256": sha256_of(source_r) if source_r else ""},
        {"source_id": "figure_svg", "path": str(svg_r), "role": "editable deliverable",
         "version_sha256": sha256_of(svg_r)},
    ]

    if not mapping:
        status, reason = "partial", "figure manifest missing: run ga_build.py first"
    elif report["errors"]:
        status = "partial"
        reason = "%d audit error(s): %s" % (len(report["errors"]),
                                            "; ".join(report["errors"][:3]))
    elif unavailable:
        status = "partial"
        reason = "export_unavailable: %s (SVG + workorder + manifest preserved)" % (
            mapping.get("export_unavailable"))
    elif not exports_out:
        status = "partial"
        reason = "no exports recorded in manifest"
    else:
        n_quotes = (len(wo.get("panels", [])) + len(wo.get("entities", []))
                    + len(wo.get("encodings", [])))
        status = "success"
        reason = ("all %d audit checks green (panels/entities/encodings bound "
                  "to %d verbatim quotes); %d exports verified"
                  % (len(report["checks"]), n_quotes, len(exports_out)))
    result["status"] = status
    result["status_reason"] = reason
    for e in report["errors"]:
        result["uncertainty"].append({"item": "ga-audit", "reason": e,
                                      "needs_human": True})
    for w in report["warnings"]:
        result["uncertainty"].append({"item": "ga-audit", "reason": w,
                                      "needs_human": False})
    if status != "success":
        result["limits"] = [reason]
    result["change_records"].append({
        "id": "i05-1", "action": "audit",
        "before": "ga_build SVG + manifest",
        "after": "%d checks, %d errors, %d exports verified"
                 % (len(report["checks"]), len(report["errors"]), len(exports_out)),
        "reason": "a page whose panels/encodings cannot be re-derived from the "
                  "workorder must not ship as success",
    })
    result["change_records"].append({
        "id": "i05-2", "action": "edit-policy",
        "before": "workorder version %s" % result["sources"][0]["version_sha256"][:12],
        "after": "rerun ga_build.py with the same --workorder/--source/--out "
                 "after any workorder edit; never hand-paint the SVG (stale "
                 "manifest is caught by A6e)",
        "reason": "source-preserving edit: the page is regenerated from the "
                  "workorder, never painted over",
    })
    return result, status


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Assemble result.json for the illustration-05 GA deliverable.")
    parser.add_argument("--case", required=True)
    parser.add_argument("--input-root", default="/input")
    parser.add_argument("--workorder", required=True)
    parser.add_argument("--source", required=True)
    parser.add_argument("--svg", required=True)
    parser.add_argument("--mapping", required=True)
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
    result, status = build(case, case_path, args.input_root, Path(args.workorder),
                           Path(args.source), Path(args.svg), Path(args.mapping))
    mirrored = mirror_contract(result, case)
    if mirrored:
        result["change_records"].append({
            "id": "i05-3", "action": "mirror", "before": "case output_contract",
            "after": "filled missing fields: " + ", ".join(mirrored),
            "reason": "the result must carry every output_contract field",
        })
    Path(args.work).mkdir(parents=True, exist_ok=True)
    write_json(Path(args.output), result)
    print("status=%s checks=%d errors=%d exports=%d mirrored=%d" % (
        status, len(result.get("ga_audit", {}).get("checks", [])),
        len(result.get("ga_audit", {}).get("errors", [])),
        len(result.get("exports", [])), len(mirrored)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
