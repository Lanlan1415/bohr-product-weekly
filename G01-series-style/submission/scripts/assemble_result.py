#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""assemble_result.py -- build result.json for the series-style deliverable (G01).

Inputs: /app/output (fig_*.svg + fig_mapping.json + style_tokens.json +
asset_map.json + style_audit.json), /input/case.json.
Mirrors every case output_contract field + case_id, embeds the audit verdict,
writes the honest envelope.

Usage:
  python3 assemble_result.py --case /input/case.json --input-root /input \
    --out-dir /app/output --work /app/work --output /app/output/result.json
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path
from typing import Any

ENVELOPE = ("case_id", "status", "status_reason", "sources", "uncertainty",
            "change_records")
LIST_FIELDS = {"figures", "uncertainty", "sources", "change_records", "limits"}


def load(path: Path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write(path: Path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8")


def default_for(spec):
    if isinstance(spec, str):
        low = spec.lower()
        if "list" in low or "array" in low:
            return []
        if "object" in low or "dict" in low:
            return {}
        return ""
    if isinstance(spec, dict):
        return {}
    if isinstance(spec, list):
        return []
    return ""


def mirror(result, case):
    raw = case.get("output_contract")
    mirrored = []

    def ensure(payload, spec, top):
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
                payload[key] = [] if key in LIST_FIELDS else default_for(sub)
                if top:
                    mirrored.append(key)

    if raw is not None:
        ensure(result, raw, True)
    return mirrored


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", required=True)
    ap.add_argument("--input-root", default="/input")
    ap.add_argument("--out-dir", default="/app/output")
    ap.add_argument("--tokens", default="")
    ap.add_argument("--assets", default="")
    ap.add_argument("--work", required=True)
    ap.add_argument("--output", required=True)
    args = ap.parse_args()
    case_path = Path(args.case)
    if not case_path.exists():
        sys.stderr.write("case not found\n")
        return 2
    case = load(case_path)
    out_dir = Path(args.out_dir)

    svgs = sorted(out_dir.glob("fig_*.svg"))
    # deliver the reusable style config + asset map into the output dir
    for arg, name in ((args.tokens, "style_tokens.json"), (args.assets, "asset_map.json")):
        if arg and Path(arg).exists():
            shutil.copyfile(arg, out_dir / name)
    audit_p = out_dir / "style_audit.json"
    audit = load(audit_p) if audit_p.exists() else {"problems": ["audit not run"], "figures": 0}
    tokens_p = out_dir / "style_tokens.json"
    assets_p = out_dir / "asset_map.json"
    mapping_p = out_dir / "fig_mapping.json"

    problems = list(audit.get("problems", []))
    if not svgs:
        status, reason = "partial", "no series figures were generated"
    elif problems:
        status = "partial"
        reason = f"{len(problems)} style/consistency violation(s); first: {problems[0][:120]}"
    else:
        status, reason = "success", ("series delivered; token audit clean; "
                                     "asset ledger and style config are reusable")

    result = {
        "case_id": case.get("case_id", "unknown"),
        "status": status,
        "status_reason": reason,
        "sources": [{"path": "/input/case.json", "locator": "materials"}],
        "uncertainty": [],
        "change_records": [],
        "limits": [],
        "figures": [{"path": str(p), "format": "svg", "editable": True} for p in svgs],
        "style_config": str(tokens_p) if tokens_p.exists() else "",
        "asset_mapping": str(assets_p) if assets_p.exists() else "",
        "element_mapping": str(mapping_p) if mapping_p.exists() else "",
        "style_audit": audit,
        "reusable": {
            "style_tokens": bool(tokens_p.exists()),
            "asset_map": bool(assets_p.exists()),
            "note": "style_tokens.json + asset_map.json re-drive svg_series.py "
                    "for any newly added figure in the same series",
        },
    }
    for p in problems[:15]:
        result["uncertainty"].append({"item": "style_audit", "reason": p,
                                      "needs_human": True})
    if status != "success":
        result["limits"] = [reason]
    result["change_records"].append({
        "id": "g01-1", "action": "trace",
        "before": "series drafts", "after": f"{len(svgs)} figure(s), audit "
        f"{'clean' if not problems else str(len(problems)) + ' violations'}",
        "reason": "series consistency must be machine-checked, not eyeballed",
    })
    mirrored = mirror(result, case)
    if mirrored:
        result["change_records"].append({
            "id": "g01-2", "action": "mirror", "before": "case output_contract",
            "after": "filled: " + ", ".join(mirrored),
            "reason": "result must carry every output_contract field",
        })
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    write(out, result)
    print(f"status={status} figures={len(svgs)} problems={len(problems)} mirrored={len(mirrored)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
