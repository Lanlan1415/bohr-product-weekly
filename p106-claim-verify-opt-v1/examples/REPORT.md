# p106-claim-verify-v2 改进报告

## 范围与输入核对

- 从 `../p106-claim-verify` 完整复制为 `p106-claim-verify-v2`，原包未修改。
- 用户指定路径 `p4all_full/challenge-cbe96f01/` 不存在。实际读取了
  `p4all_full/challenge-cbe96f01.json`、`p4all_full/challenge-e5e3be30/task.md` 和
  `p3work/av_accept/rubrics/challenge-cbe96f01.md`。前者确认 challenge ID、标题和公开元数据；
  后两者用于理解“论断→证据片段→原文定位→支持度→理由”的可复核链与执行约束。
- 读取了原包 `SKILL.md`、v2 CLI、来源索引、测试套件及历史 JSON 报告。
  个人最佳 68.6667、公开约 240 submissions 是用户提供的信息，本次没有重新测评或提交。

## 实质改进

1. **原文定位可靠性**：重复 quote 不再静默取第一次；输出全部 `match_occurrences`，未消歧时给
   `evidence.ambiguous_quote`。新增段内 `charspan` 选中与合法性校验，并记录 `locator_note`。
2. **证据完整性**：context 仍必须与 quote 同段且逐字存在，阻止跨段/跨页伪造连续引文；
   非 insufficient verdict 若无可解析证据，新增 `verify.evidence_unresolved`。
3. **来源强度约束**：`full_text_available=false` 的摘要、节选或不完整快照不能算作 strong 证据，
   即使它们包含 text/paragraphs。来源质量新增 `quote_capable`。
4. **执行可靠性**：每条 claim 新增保守的 `aggregate_verdict`、聚合策略和 verification_status；
   `checked.claim_verdict_counts` 与原子 subclaim 计数分开。case 携带的旧 `evidence_cards` 移到
   `legacy_evidence_cards`，不能覆盖本次实际核验卡。
5. **可解释性**：每条证据卡新增 `evidence_basis`，明确当前是 document scope 的定位元数据；
   科学 scope 仍由七维独立判断，不能把段定位误读为全文证明。

## 测试结果

- 原包基线：16/16 通过。
- v2 完整套件：24/24 通过。
  - functional 2/2
  - hostile 12/12
  - regression 8/8
  - smoke 2/2
- 新增回归覆盖重复引文、charspan、跨段伪造 context、不可解析证据、摘要来源 strong、
  claim 聚合、旧 contract 值隔离。
- 新增 synthetic 示例实际运行成功：`status=success`，1 个 supported subclaim。
- 包体 29 个文本文件、约 475 KB（排除 `__pycache__`），低于 50 文件/2 MB 限制。

## 预期收益

- 降低“引用存在但定位含糊”和“摘要被当成全文强证据”的可核验性风险。
- 提升长论文、重复句、图表重复文本和旧 contract 输入下的稳定性。
- claim 级状态让调用方不必手工汇总子判断，同时保留原子证据链。
- 对引用支持判定的核心四态和七维规则没有改变，主要减少定位、汇总和来源强度上的误报/漏报。

## 风险与限制

- 新增重复 quote medium finding 会让部分原本 success 的输入变为 review，需要更长 quote 或 charspan。
- claim 聚合采用保守优先级，单个未决子判断可能把整条 claim 标为 undetermined。
- `full_text_available` 依赖调用方如实声明，CLI 不联网验证。
- 所有测试是 synthetic 回归，不证明平台固定案例或科学 NLI 准确率提升；未运行官方评测。
