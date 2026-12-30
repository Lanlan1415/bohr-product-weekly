"""EXAMPLE ONLY regression checks for auto_spec kind separation."""
from __future__ import annotations
import json, sys
from pathlib import Path
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import chartguard


def main():
    table = {"columns": ["group", "value"], "rows": [
        {"group": "A", "value": 1.2}, {"group": "B", "value": 2.3},
        {"group": "A", "value": 1.8}, {"group": "B", "value": 2.9}], "n": 4}
    table = dict(table, field_types=chartguard.infer_field_types(table))
    passed = 0
    for kind in ("bar", "box", "line", "scatter"):
        spec = chartguard.auto_spec(table, "Compare groups", {"kind": kind})
        assert spec["kind"] == kind
        assert "kind" not in spec["encoding"], spec
        plan = chartguard.plan_encoding(spec, table)
        assert not any(p.get("rule") == "encoding.unsupported_channel" for p in plan["problems"]), plan
        passed += 1
    spec = chartguard.auto_spec(table, "Compare groups", {"kind": "bar", "x": "group", "y": "value"})
    assert spec["encoding"]["x"] == "group" and spec["encoding"]["y"] == "value"
    passed += 1
    bad = chartguard.auto_spec(table, "Compare groups", {"kind": "bar", "x": "group", "y": "value", "bogus": "value"})
    plan = chartguard.plan_encoding(bad, table)
    assert any(p.get("rule") == "encoding.unsupported_channel" for p in plan["problems"]), plan
    passed += 1
    print(json.dumps({"suite": "auto_kind_safe", "passed": passed, "total": 6, "example_only": True}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
