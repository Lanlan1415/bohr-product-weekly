#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""run_example.py -- 对照矩阵全链自检 + 负向测试（EXAMPLE ONLY）。

正向：examples/minimal（2 篇玩具论文+工作单+矩阵草稿）assemble（内嵌
matrix_check 审计）→ validate 必须全绿，status=success。

负向（幻觉必须被抓）：
  1. 虚构 value_quote（不在原文）→ CAUGHT（逐字命中失败）；
  2. 同字段不同值但删掉归因条目 → CAUGHT（同号不同值=冲突必须带归因）；
  3. 数值格删掉 unit（口径不随值）→ CAUGHT（口径缺失）。

用法：python3 -I run_example.py；退出码 0 = 全绿。
非正式案例结果，仅证明链路与审计器有效。
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
PKG = HERE.parent
EX = PKG / "examples" / "minimal"
PY = sys.executable or "python3"


def run(args: list[str]) -> tuple[int, str]:
    proc = subprocess.run([PY, "-I"] + args, capture_output=True, text=True,
                          encoding="utf-8", errors="replace")
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def assemble(matrix_obj: dict, out: Path, work: Path) -> tuple[int, str]:
    matrix_file = work / "matrix_tmp.json"
    matrix_file.write_text(json.dumps(matrix_obj, ensure_ascii=False), encoding="utf-8")
    return run([str(HERE / "assemble_result.py"),
                "--case", str(EX / "case.json"),
                "--input-root", str(EX),
                "--workorder", str(EX / "workorder.json"),
                "--sources", str(EX),
                "--matrix", str(matrix_file),
                "--work", str(work / "w"),
                "--output", str(out)])


def main() -> int:
    failures: list[str] = []
    base = json.loads((EX / "matrix.json").read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        result = work / "result.json"

        code, out = assemble(base, result, work)
        print("[assemble]", out.strip().splitlines()[-1] if out.strip() else "(no output)")
        if code != 0:
            failures.append("assemble exit %d" % code)

        code, out = run([str(HERE / "validate_result.py"), str(result),
                         "--contract", str(PKG / "resources" / "output_contract.json"),
                         "--case", str(EX / "case.json")])
        print("[validate]", out.strip().splitlines()[-1] if out.strip() else "(no output)")
        if code != 0:
            failures.append("validate exit %d" % code)

        payload = json.loads(result.read_text(encoding="utf-8"))
        if payload.get("status") != "success":
            failures.append("toy case should be success, got %s (%s)"
                            % (payload.get("status"), payload.get("status_reason")))
        if payload.get("matrix_audit", {}).get("errors"):
            failures.append("clean example must have zero audit errors")

        def reasons_of(path: Path) -> list[str]:
            d = json.loads(path.read_text(encoding="utf-8"))
            return [str(u.get("reason") or "") for u in d.get("uncertainty", [])]

        # Negative 1: invented value_quote must be caught.
        dirty = json.loads(json.dumps(base))
        dirty["cells"][4]["value_quote"] = "the removal efficiency of 92.4 percent"
        assemble(dirty, work / "r_quote.json", work)
        caught = any("逐字命中" in r for r in reasons_of(work / "r_quote.json"))
        print("[negative] invented quote", "CAUGHT" if caught else "MISSED")
        if not caught:
            failures.append("invented quote not caught")

        # Negative 2: divergent values without a conflict attribution entry.
        dirty = json.loads(json.dumps(base))
        dirty["conflicts"] = [c for c in dirty["conflicts"] if c["conflict_id"] == "X3"]
        assemble(dirty, work / "r_attr.json", work)
        caught = any("无归因条目" in r for r in reasons_of(work / "r_attr.json"))
        print("[negative] conflict without attribution", "CAUGHT" if caught else "MISSED")
        if not caught:
            failures.append("conflict-without-attribution not caught")

        # Negative 3: numeric cell without unit (口径 must ride with the value).
        dirty = json.loads(json.dumps(base))
        dirty["cells"][4]["unit"] = ""
        assemble(dirty, work / "r_unit.json", work)
        caught = any("口径缺失" in r for r in reasons_of(work / "r_unit.json"))
        print("[negative] numeric cell without unit", "CAUGHT" if caught else "MISSED")
        if not caught:
            failures.append("missing-unit not caught")

    if failures:
        print("FAIL:", "; ".join(failures))
        return 1
    print("ALL PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
