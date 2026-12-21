"""On-demand bounded reader for retained material path+sha256 locators.

Only prints the requested structural summary or one record.  It never sends
material to a network service and never prints an entire raw response.

    python -B -I -X utf8 scripts/material_probe.py --case /input/case.json \
        --path materials/crossref.json --sha256 EXPECTED [--record 0]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import material_adapter as adapter


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True)
    parser.add_argument("--path", required=True)
    parser.add_argument("--sha256", default="")
    parser.add_argument("--record", type=int, default=None)
    parser.add_argument("--max-chars", type=int, default=12000)
    args = parser.parse_args(argv)
    max_chars = min(max(args.max_chars, 1000), 32000)
    try:
        case_path = Path(args.case).resolve()
        case = json.loads(case_path.read_text(encoding="utf-8-sig"))
        materials = adapter.MaterialAdapter(case, case_path, compact_mode=True)
        path, error = materials._resolve(args.path)
        if error:
            raise ValueError(error)
        digest = adapter.sha256_file(path)
        if args.sha256 and digest != args.sha256.lower():
            raise ValueError("sha256 mismatch; refusing to show changed material")
        record = {"path": materials._relative(path), "sha256": digest,
                  "bytes": path.stat().st_size, "format": path.suffix.lower()}
        if path.stat().st_size > adapter.MAX_FILE_BYTES:
            raise ValueError("material exceeds the 64 MiB streaming bound")
        rows = materials._parse_file(record)
        if args.record is not None:
            if args.record < 0 or args.record >= len(rows):
                raise ValueError("record index is outside the retained material")
            payload = adapter.compact(rows[args.record], max_items=100, max_string=max_chars)
            payload = {"material": record, "record_index": args.record, "record": payload}
        else:
            payload = {"material": record, "record_count": len(rows),
                       "summary": adapter.summary(rows), "records_are_not_answers": True}
        blob = json.dumps(payload, ensure_ascii=False, indent=2)
        if len(blob) > max_chars:
            blob = blob[:max_chars] + "\n[TRUNCATED: use --record N and --max-chars <= 32000]"
        print(blob)
        return 0
    except (OSError, UnicodeError, ValueError, json.JSONDecodeError) as exc:
        print(json.dumps({"status": "error", "error": str(exc)[:500]}, ensure_ascii=False))
        return 5


if __name__ == "__main__":
    raise SystemExit(main())
