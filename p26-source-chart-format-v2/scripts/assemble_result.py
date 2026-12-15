#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""assemble_result.py -- build result.json for illustration-02 (chart lane).

Code-over-inference: the agent writes data.csv + chart.json and runs
chart_gen.py; this script re-runs the full chart_audit against the source
table, embeds the audit, records export hashes, mirrors every case
output_contract field and writes the honest envelope. The agent never
writes result fields by hand.

Status semantics:
  refused   source data missing/unreadable
  partial   audit errors, mapping missing, or export_unavailable (matplotlib
            missing) -- honest gaps ride in uncertainty
  success   all audit checks green with all three exports verified

Usage:
  python3 assemble_result.py --case /input/case.json --input-root /input \
    --data /app/work/data.csv --spec /app/work/chart.json \
    --mapping /app/output/fig_mapping.json --work /app/work \
    --output /app/output/result.json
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

from chart_audit import audit, sha256_of

ENVELOPE = ("case_id", "status", "status_reason", "sources", "uncertainty",
            "change_records")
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


def base_result(case_id: str) -> dict[str, Any]:
    return {"case_id": case_id, "status": "partial", "status_reason": "",
            "sources": [], "uncertainty": [], "change_records": [], "limits": []}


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
          data_path: Path, spec_path: Path, mapping_path: Path) -> tuple[dict[str, Any], str]:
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

    result = base_result(case_id_of(case))
    data_r, spec_r = resolve(data_path), resolve(spec_path)
    if data_r is None:
        result["status"] = "refused"
        result["status_reason"] = "source data missing or unreadable"
        result["limits"] = ["source data missing: %s" % data_path]
        return result, "refused"
    if spec_r is None:
        result["status"] = "refused"
        result["status_reason"] = "chart spec missing or unreadable"
        result["limits"] = ["chart spec missing: %s" % spec_path]
        return result, "refused"
    try:
        spec = load_json(spec_r)
    except (OSError, ValueError) as exc:
        result["status"] = "refused"
        result["status_reason"] = "chart spec unreadable: %s" % exc
        result["limits"] = ["spec unreadable"]
        return result, "refused"

    mapping: dict[str, Any] = {}
    mapping_r = resolve(mapping_path)
    if mapping_r is not None:
        try:
            mapping = load_json(mapping_r)
        except (OSError, ValueError):
            mapping = {}

    audit_report = audit(data_r, spec, mapping)
    unavailable = bool(mapping.get("export_unavailable"))
    exports = audit_report["exports"]

    editable = {}
    svg_recs = [r for r in exports if r["path"].lower().endswith(".svg")]
    if svg_recs and svg_recs[0].get("exists"):
        svg = svg_recs[0]
        editable = {"path": svg["path"], "format": "svg",
                    "text_layered": bool(svg.get("text_layered")),
                    "bytes": svg["bytes"], "sha256": svg["sha256"]}
    export_out = [{"path": r["path"], "format": Path(r["path"]).suffix.lstrip("."),
                   "bytes": r["bytes"], "magic_ok": r["magic_ok"],
                   "sha256": r["sha256"]} for r in exports]

    result.update({
        "editable_source": editable,
        "exports": export_out,
        "mapping": mapping,
        "annotation_audit": {
            "title": spec.get("title", ""),
            "xlabel": spec.get("xlabel", ""),
            "ylabel": spec.get("ylabel", ""),
            "legend_series": [s.get("column") for s in mapping.get("series", [])],
            "error_bars": spec.get("error_bars", ""),
            "error_meaning": spec.get("error_meaning", ""),
        },
        "chart_audit": {
            "all_pass": audit_report["all_pass"],
            "checks": audit_report["checks"],
            "errors": audit_report["errors"],
            "warnings": audit_report["warnings"],
            "rows": audit_report["rows"],
            "columns": audit_report["columns"],
        },
        "limits": [],
    })
    result["sources"] = [
        {"source_id": "data", "path": str(data_r), "role": "chart source data",
         "version_sha256": sha256_of(data_r)},
        {"source_id": "spec", "path": str(spec_r), "role": "chart spec",
         "version_sha256": sha256_of(spec_r)},
    ]

    if not mapping:
        status = "partial"
        reason = "mapping.json missing: run chart_gen.py first"
        result["uncertainty"].append({"item": "chart", "reason": reason,
                                      "needs_human": False})
    elif audit_report["errors"]:
        status = "partial"
        reason = "%d audit error(s): %s" % (len(audit_report["errors"]),
                                            "; ".join(audit_report["errors"][:3]))
    elif unavailable:
        status = "partial"
        reason = "export_unavailable: %s (data + mapping + spec preserved)" % (
            mapping.get("export_unavailable"))
    else:
        status = "success"
        reason = ("all %d audit checks green; %d exports verified (PNG/SVG/PDF), "
                  "every series bound to its source column"
                  % (len(audit_report["checks"]), len(export_out)))
    result["status"] = status
    result["status_reason"] = reason
    for e in audit_report["errors"]:
        result["uncertainty"].append({"item": "chart-audit", "reason": e,
                                      "needs_human": True})
    for w in audit_report["warnings"]:
        result["uncertainty"].append({"item": "chart-audit", "reason": w,
                                      "needs_human": False})
    if status != "success":
        result["limits"] = [reason]
    result["change_records"].append({
        "id": "i02-1", "action": "audit",
        "before": "chart_gen mapping + exports",
        "after": "%d checks, %d errors, %d exports verified"
                 % (len(audit_report["checks"]), len(audit_report["errors"]),
                    len(export_out)),
        "reason": "a figure whose marks cannot be re-derived from the source "
                  "table must not ship as success",
    })
    result["change_records"].append({
        "id": "i02-2", "action": "edit-policy",
        "before": "source data version %s" % result["sources"][0]["version_sha256"][:12],
        "after": "rerun chart_gen.py with the same --data/--spec/--out after any "
                 "source-data edit; the same command regenerates the figure and "
                 "this audit re-binds it",
        "reason": "source-preserving edit: figures are regenerated from data, "
                  "never hand-painted over",
    })
    return result, status


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Assemble result.json for the illustration-02 chart deliverable.")
    parser.add_argument("--case", required=True)
    parser.add_argument("--input-root", default="/input")
    parser.add_argument("--data", required=True)
    parser.add_argument("--spec", required=True)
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
    result, status = build(case, case_path, args.input_root, Path(args.data),
                           Path(args.spec), Path(args.mapping))
    mirrored = mirror_contract(result, case)
    if mirrored:
        result["change_records"].append({
            "id": "i02-3", "action": "mirror", "before": "case output_contract",
            "after": "filled missing fields: " + ", ".join(mirrored),
            "reason": "the result must carry every output_contract field",
        })
    Path(args.work).mkdir(parents=True, exist_ok=True)
    write_json(Path(args.output), result)
    print("status=%s checks=%d errors=%d exports=%d mirrored=%d" % (
        status, len(result.get("chart_audit", {}).get("checks", [])),
        len(result.get("chart_audit", {}).get("errors", [])),
        len(result.get("exports", [])), len(mirrored)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
