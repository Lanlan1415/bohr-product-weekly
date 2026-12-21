# output-contract — latex-build-doctor 的 result.json 与交付物

版本 `2026.12-dec-fill-v1`。推荐由 `scripts/texcase.py` 统一生成，避免手工合并遗漏字段。

## 1. 不可违反的契约规则

- `case_id` 从实际 case 的 `case_id/id/caseId` 读取，读不到为 null 并说明。
- 实际 case 中递归找到的 `output_contract`：
  - dict：每个顶层字段名逐字出现在 result.json 顶层，同时汇总到 `output_contract`；
  - list：每个字符串字段名逐字成为 result.json 顶层键；
  - 缺失/非法：明确记入 limits，不虚构契约。
- case 自带的同名字段原样直通（`status/case_id` 等保留技能诚实状态）。
- 嵌套对象保留全部嵌套键；未知标量置 null、未知数组置 []，并在 limits 说明路径。
- 不得填造科学数据、官方案例答案、软件状态、PDF 或平台分数。

## 2. 统一入口生成的主要字段

```json
{
  "case_id": "<actual case identifier>",
  "skill": "latex-build-doctor",
  "skill_version": "2026.12-dec-fill-v1",
  "status": "success | partial | refused",
  "status_notes": "partial/refused 的原因与人工接管位置",
  "compilation_attempted": true,
  "pdf_generated": true,
  "deliverable": {
    "main_tex": "main.tex",
    "source_dir": "src/",
    "pdf": "main.pdf 或 null",
    "preview": ["实际 PNG 文件名"],
    "source_file_count": 0
  },
  "build": {
    "driver": "manual | latexmk | tectonic | null",
    "engine": "pdflatex | xelatex | lualatex | null",
    "rounds": 0,
    "converged": true,
    "convergence_rule": "<build_report 原文>",
    "status": "<build_report 原文>",
    "fls_present": false,
    "log_blockers": null
  },
  "source_manifest": [{"path": "main.tex", "sha256": "<actual hash>", "bytes": 0}],
  "changes": [],
  "evidence_map": [],
  "static_summary": {},
  "errors": [],
  "warnings": [],
  "findings": [],
  "limits": [],
  "uncertainty": [],
  "boundary": {"limits": [], "uncertainty": [], "changes": [], "human_review": []},
  "output_contract": {}
}
```

兼容信封 `result` 内还提供 `build`（含真实 passes 和预算）、`error_table`、
`source_changes`、`repro_record` 路径和 `static_check`；`evidence` 与 `evidence_map` 同源。
最终 `build_report.json` 才是命令/退出码/哈希/停止原因的权威记录。

## 3. 状态与退出码

| texcase exit | status | 条件 |
|---|---|---|
| 0 | success | 本轮真实编译严格收敛、PDF 实际交付、静态/log 错误为 0、源码未漂移 |
| 3 | partial | 静态模式、无 TeX、证据不足或仅弱收敛 |
| 4 | partial | 源码或编译错误，结构化 findings 已落盘 |
| 5 | refused | 坏 JSON、工程/主文件缺失或越界、参数非法等 |

`compilation_attempted`、`pdf_generated`、`build.converged` 是独立事实。
没有 TeX/显式静态模式时不得声称编译或交付 PDF。严格未收敛使用 finding
`texcase.not_converged`；拒绝使用 `texcase.refused`。

## 4. 交付物

| 文件 | 说明 |
|---|---|
| `/app/output/result.json` | 契约与真实状态主交付物 |
| `/app/output/main.tex`, `src/` | 可编辑主源码与依赖 |
| `build_report.json`, `round_logs/` | 真实命令、轮次、日志快照与收敛证据 |
| `environment.json` | 实际工具探测，network_install=false |
| `static_report.json`, `log_report.json` | 源文件级与最终日志级定位 |
| `repro_record.json` | 工具/包/字体/命令/输入与 PDF 哈希 |
| `main.pdf` | 仅本轮实际生成时复制 |
| `preview/*.png` | 仅真实栅格化生成；无工具则空并在 limits 说明 |

## 5. 校验

```bash
python -I -B "$SKILL/scripts/selftest.py"
python -I -B "$SKILL/scripts/bench_texcase.py"
python -I -B "$SKILL/scripts/bench_texcase.py" --real  # 有 TeX 时
```

回归只使用合成夹具；`report_texcase.json` 不是平台评分。运行期还需核对
`result.build.*` 与 `build_report.json` 一致，错误表来自最终真实日志，改动与源码 diff 对应。
