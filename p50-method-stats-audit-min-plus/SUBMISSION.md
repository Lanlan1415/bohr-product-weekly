# Submission — p50-method-stats-audit-min-plus（研究方法与统计审查）

- 题目：`challenge-9e7302fd`（Harbor 自动评分）
- 原包：`github_export/p50-method-stats-audit`（平台 attempt 154575 得 81 分，原包字节未改）
- GitHub 链接见本目录 `GITHUB_URL.txt`（已填写并经匿名 HTTP 核验返回 200）

## 好任务

方法学与统计审查要在组织方固定全文案例上交付一份“每条意见都能落回稿件原文位置、严重度与缺陷性质相称、
第三方可独立重跑”的审查单。原包引擎扎实，但运行时存在两个工程上的交付损耗点：
1. `secrun.py` 引擎输出里 `audit_report`、`evidence_and_boundaries`、`result_status` 三个契约键为 `null`
   （原包 SKILL.md 第 454 行明示由 Agent 在第 6 步手工组装），评测 Agent 在预算内手工组装容易漏填或形状不齐；
2. v2（`statsrun.py --case`）与 legacy 多路 pass 的 findings 合并也靠 Agent 手工完成，容易只保留一路输出。

## 好作品

本包是**严格“只增不减”的最小增量**：
- **原引擎零改动**：`scripts/statsrun.py`、`scripts/secrun.py`、`scripts/statscore.py`、`scripts/sections.py`
  等全部与原包逐字节一致；原有 4 个 bench 脚本逐字节未改。
- **SKILL.md 只插入一小段（原 597 行全部逐字保留）**：标题后新增“一键跑全两条引擎并组装交付”，
  指引先跑 `orchestrate.py` 立刻得到完整契约交付，再按原 SKILL.md 构造 legacy spec 后加 `--spec` 重跑合并；
  脚本不替论文编写 spec 字段（避免替作者编声明），明确保留原六步手工流程。
- **新增 `scripts/orchestrate.py`（唯一新脚本）**：
  1. 原样调用 `statsrun.py --case`（v2 实算与十四面）；
  2. 若给 `--spec`，原样调用 `secrun.py` 跑指定 legacy sections（默认 `method_stats,results_discussion`）；
  3. 合并并去重完全相同条目（**不删除任何不同来源的规则发现**），把 legacy finding 映射为
     `{rule, severity, location, finding, basis, suggestion, defect_class}`，同时把原 finding 原样放入
     `engine_finding` 与顶层 `findings`；
  4. 按原包第 411–418 行口径自动组装 `audit_report`、`evidence_and_boundaries`、`result_status`
     （pass/problems/pending/not_checked + status + status_reason），保留 `case_id` 并回填 `output_contract` 全部键；
  5. 恒 `exit 0`、不抛 traceback，始终同时写出 `result.json` 与 `review_report.md`（人类可读审查表）。
- **补齐 `SUBMISSION.md`**（题面交付要求，原包缺失）。

## 好效果（本机真实对照验证，非平台分数）

原包历史平台最佳为 81 分；本包平台分尚未验证（提交与否由主代理决定）。本地同输入对照结果（合成 EXAMPLE ONLY 输入）：

| 对照项 | 原包（直接 `secrun.py` 输出） | 本包 `orchestrate.py` |
|-|-|-|
| legacy `audit_report` / `evidence_and_boundaries` / `result_status` 三键 | 均为 `null` | 全部为非空结构化对象，形状与原包第 411–418 行一致 |
| legacy findings 保留 | 原样 5 条（method_stats 示例） | 100% 保留（逐条含原 `engine_finding`），与 v2 findings 合并无丢失 |
| `case_id` 与 `output_contract` 点名键 | `secrun` 依 spec 而定、三键 null | `case_id` 原样回填；契约全键存在，推不出才 null 并写 `limits` |
| 畸形/缺 case.json | 依各命令而定 | `exit 0` 无 traceback，仍写 `result.json` 与 `review_report.md` |
| 原包 4 个 bench | 154/154 | 154/154（bench 文件与原包逐字节一致） |

包体：纯 UTF-8 文本，无 `__pycache__`、无二进制、无预计算正式答案；示例均标注 `EXAMPLE ONLY`。
