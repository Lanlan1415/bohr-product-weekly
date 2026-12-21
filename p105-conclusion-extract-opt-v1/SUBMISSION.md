# 文献结论与数据提取：目标完整性与状态一致性最小优化

## 交付边界

仅新增 `p3work/stage/p105-conclusion-extract-opt-v1`，以
`p3work/stage/p105-conclusion-extract-format-v2` 的 hedge_guard / 引文校验链为基线。
不修改原包，不提交平台，不执行 Git。`GITHUB_URL.txt` 已填候选目录链接；本次未发布、
未匿名验证 GitHub 可达性，不能把候选链接当作已确认的公开作品链接。

## 本次只补的确定性缺口

1. **目标完整性**：读取 `/input/target-fields.json`（或 case 内嵌 targets），检查缺失、
   重复、未请求 field_id；缺项必须写成 classified gap，不能静默少行。
2. **状态一致性**：检查 reported/hedged 的值与证据、not_reported 不得带值且必须有检索
   说明、extraction_failed 必须有 failure_note、source_conflict 必须有 conflict_note。
   结构化 condition 的 reported/not_reported/not_applicable 声明与值/说明互相矛盾时报错；
   reported/hedged 必须通过 conditions 或 conditions_note 绑定条件。
3. **冲突双侧定位**：source_conflict 至少两侧 quote 均在源文中命中，且来自不同的
   source document + paragraph/page/table 位置；同一位置重复引用、单侧冲突、错误 quote
   都会被拒绝。冲突双方都保留，程序不判断哪一侧科学上正确。
4. **旧契约保持**：旧 `hedge_guard.py` 与 `note_check.py` 未改；legacy
   reported/hedged/not_reported 的 quote 数、hedge 规则和示例输出保持。新审计嵌入
   `extraction_audit.target_audit` 与 uncertainty；有结构错误时 assembled status=partial。
   validator 只扩展接受 target-v2 状态与 scalar/evidence 形式，旧结果仍可校验。

## 真实执行记录（2026-12-21）

解释器：`C:\Python314\python.exe`，Python 3.14.2；脚本均以 `-I` 运行。

| 验证 | 实际结果 |
|---|---|
| 原 format-v2 `run_example.py` | exit 0；success、4 quotes、0 errors；hedge 升级与 invented quote 均 CAUGHT |
| opt-v1 `run_example.py` | exit 0；与基线同样 success、4 quotes、0 errors；两个旧负例均 CAUGHT |
| opt-v1 `regression_opt.py` | exit 0；13/13 EXAMPLE ONLY 检查通过 |
| opt-v1 `smoke_chain.py` | exit 0；3/3 EXAMPLE ONLY 集成检查通过 |
| opt-v1 `target_guard.py` CLI | exit 0；3 targets/3 entries/0 errors，写出 JSON 报告 |
| 旧 target-fields v2 `bench_v2.py --suite all` | exit 0；17/17 通过 |
| 旧 `bench_extract.py` | exit 0；29/29 通过 |
| 旧 `bench_sections.py` | exit 0；51/51 通过 |

新增回归全部是临时合成材料，明确 **EXAMPLE ONLY**。记录文件为
`examples/EXAMPLE-ONLY-regression-report.json`。未访问隐藏案例、白板、官方案例答案，
未预计算答案，未伪造或推断 12 月分数。66.6667、68.6667、公开 72 仅作为用户提供的背景，
本次没有复现这些分数，也不宣称优化会提升它们。

## 风险与限制

- **quote 通过不等于科学正确**：本包只核验结构、逐字引用和位置一致性；数值是否回答目标、
  单位/终点/因果/统计解释是否科学正确，仍须 Agent 或人工阅读原文。
- 冲突“两个位置”是结构要求，不证明两条陈述确实矛盾，也不证明来源优先级；需保留双方并人工判断。
- target-v2 的 `evidence` 可含 source_document_id/paragraph_id/page/table 等定位；本包不解析 PDF、
  不 OCR、不重建表格，只检查实际供入 source 文本和 draft 锚点。
- 新门槛可能在 draft 省略 conditions_note 或冲突定位时产生 partial；这是防止静默漏项/单侧冲突的
  预期行为，不应通过删掉目标或伪造定位来消除。
- 未做真实论文三案例运行，因此没有真实任务效果、效率或评分结论；EXAMPLE ONLY 回归只证明这些
  确定性检查按设计执行。
