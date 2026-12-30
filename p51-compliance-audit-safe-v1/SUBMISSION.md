# SUBMISSION — p51-compliance-audit-safe-v1

- 题目：`challenge-de9f0708`；原包最佳平台分：78。
- 本包：`github_export/p51-compliance-audit-safe-v1`；原包只读。
- 本轮尚未提交平台，平台复测分数未验证；以下仅写本机实测。

## 好任务

运行时输入目录同时包含 `case.json`、`task.md` 和稿件材料。自动发现必须区分任务说明与科学材料，避免把 Agent/输出格式说明当成稿件或指南，同时保持显式输入和既有审计结果可信。

## 好作品

唯一运行时代码改动为 `scripts/review_common.py` 的自动材料发现：

- 优先保留显式 `materials`/`documents`/`artifacts` 与 `manuscript_path`；`manuscript` 为文件名字符串时读取文件。
- 跳过 task、README、Agent、说明及输出格式文件，不进入 sources、manuscript、guideline、finding 或 uncertainty。
- 指南在前不抢主稿；仅显式指南且含结构化要求，或明确指南且能解析出要求时才保留指南材料。
- 未新增审计规则，未修改状态、findings 语义、引擎、SKILL 或旧测试/示例。
- 新增 `scripts/bench_material_discovery_safe.py`，覆盖正反向场景。

## 好效果

- 新发现回归：20/20 通过。
- 原 `bench_compliance_case.py`：23/23 通过；`probe_compliance_case.py`：13/13 通过；`bench_writing.py`：29/29 通过。
- 三个 A/B 场景（干净稿、植入伦理/隐私缺陷、显式结构化指南）中，原包显式主稿与新包自动发现的 status、findings 规则/严重度/定位集合及 uncertainty 全部一致；自动发现的 sources 仅含 `manuscript.txt`。
- 植入的伦理、知情同意和直接标识符缺陷仍被检出，未删除或降级原发现。

复现命令：`python -B scripts/bench_material_discovery_safe.py`；原测试同样使用 `python -B`。`bench_writing.py` 会改写同目录报告，因此在系统临时副本中执行以保持包内旧产物字节不变。所有合成输入均为 EXAMPLE ONLY。
