# p57-search-systematic-v2 改进报告

## 范围与身份

- 对应挑战：`challenge-51977f9b`（系统性文献综述）。
- 本目录由 `p57-search-systematic` 原样复制而来；原包保留，未修改。
- 结果模式：`search-systematic/v3`。
- 本报告及包内测试均为作者自测，不是平台官方分数、固定案例答案或真实人工筛选记录。
- 个人最佳 66、公开约 220 submissions 仅作为任务背景，未据此声称名次或增益。

## 实质改动

### 1. 全文证据与题录证据隔离

- 新增实际全文单元识别，覆盖 `full_text/fullText/body/content/text/sections/paragraphs/pages`。
- `full_text` 票只接受实际全文文本；摘要、题名、design/population/publication_status 元数据不能支持全文判断。
- 无实际全文的研究簇触发 `systematic.full_text_evidence_unavailable`。
- 全文票引用摘要/元数据触发 `systematic.reviewer_evidence_unverified`。
- 无效票仍保留原输入、声明证据和无效原因，但不进入 consensus、agreement 或最终纳入。

### 2. 独立评审与仲裁身份约束

- reviewer 身份按去除首尾空格、忽略大小写规范化。
- 同一研究簇、同一阶段、同一 reviewer 只允许第一票参与决策；重复票触发 `systematic.duplicate_reviewer_vote`。
- 仲裁人不得是该簇该阶段任一有效投票人；同一阶段只接受一条仲裁。
- 违反独立性触发 `systematic.adjudicator_independence_invalid`，相关决定保持 pending。
- 仲裁缺排除理由或 rationale 时不定稿。

### 3. 检索声明与本地快照核对

- 新增 `search_protocol.query_reconciliation`。
- 将每轮 `returned_ids` 按 record ID、work ID、DOI、PMID 和别名解析为快照记录；同一记录不重复计数。
- 快照缺失 ID 触发 `systematic.query_returned_ids_missing`。
- 历史 `hit_count` 原样保存；与 returned_ids 声明数量不符触发 `systematic.query_hit_count_mismatch`。
- 历史 hit_count 不替代实际扫描、去重或研究簇计数，也不证明执行过实时数据库检索。

### 4. 无效票与失败留档

- `result.json.review_audit` 与 `review_audit.json` 保存所有收到的票、无效票和可参与仲裁的记录。
- 每个阶段输出 `votes`、`invalid_votes`、`reviewer_names` 和 `requires_second_reviewer`。
- 启动时先写回填 `case_id` 和全部 output_contract 字段的 partial，再写 running 检查点。
- 预期失败输出 `failure_log.json`，检查点转为 failed 并保留前一检查点。
- 修复输入后可用同一输出目录重跑；旧失败日志仍保留供审计。
- 新增 `无效票与仲裁留档` 到中文 `证据记录` 契约。

## 兼容性与测试

原有 result 字段、中文 rubric 三段、output_contract 支持形式和退出码约定保持兼容。新增字段为增量；schema 从 v2 升为 v3。

| 测试 | 结果 | 新增重点 |
|---|---|---|
| `scripts/bench_systematic.py` | 8/8 | 原通用布尔回归全部保持通过 |
| `scripts/bench_systematic_analysis.py` | 23/23 | 全文证据范围、无全文记录、重复投票人、仲裁独立性、查询核对、无效票留档 |
| `scripts/probe_systematic.py` | 21/21 | 失败日志、检查点链、失败后重跑、partial/拒绝路径契约完整性 |

端到端示例：

```bash
python -I -X utf8 scripts/systematic_cli.py \
  --case examples/case.json --out ./_run_example
```

两次冷输出运行均退出 0，状态 clean，纳入 1、排除 2、待定 0，3 个工作簇计数闭合。7 个产物逐字节一致：

- `result.json`
- `search_protocol.json`
- `screening_decisions.jsonl`
- `flow_audit.json`
- `adjudication_and_agreement.json`
- `review_audit.json`
- `run_checkpoint.json`

示例的 `output_contract_fields` 全部存在，`review_audit.invalid_vote_count=0`，两轮查询均生成 reconciliation 记录，检查点 phase 为 completed。

## 收益

- 降低“摘要证据冒充全文证据”导致错误纳入的风险。
- 降低同一人重复投票冒充双人独立判断、投票人自行仲裁的风险。
- 将检索日志中缺失 ID 与 hit_count 不一致变为可定位的 review 原因。
- 让任务中断、材料失败、版本冲突和无效票留下可恢复、可审计的记录。
- 保持确定性复跑和原输出契约，便于已有 Agent 调用流程迁移。

## 风险与边界

- reviewer 字符串规范化不能验证真实人员身份；只能约束输入记录的结构与一致性。
- 全文证据检查只验证文本确实来自所供全文，不验证 PDF/OCR 是否完整，也不验证科学判断正确。
- 查询核对只检查本地快照与声明是否一致；不执行实时检索，不能证明全球召回或数据库最新状态。
- 更严格的全文证据与身份规则可能使过去被错误定稿的输入转为 review/pending，这是预期的保守行为，不是回归。
- 词面规则、保守去重和双人 agreement/kappa 的原有科学解释边界不变。
- 尚未在组织方三个固定案例上运行，不能声称平台分数、排名或相对基础 Agent 的实证增益。

## 交付结论

本地实现与作者测试已完成，可作为 v2 候选包提交评审。未执行提交、git 或任何平台上传；正式提交前仍应运行组织方固定案例验证。
