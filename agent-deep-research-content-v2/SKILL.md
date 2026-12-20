---
name: deep-research-evidence
description: >
  围绕固定研究问题完成可复跑的深度研究与文献证据综合：读取实际案例和材料，拆解有依赖关系的子问题，
  规划并执行检索，保留工具参数与返回记录，形成候选集、纳排决定、带逐字定位的证据矩阵和结论回链；
  区分材料事实、合理推断与无法确定项，显式处理冲突、证据边界和研究空白。支持 JSON/JSONL/CSV/RIS/
  TXT/MD 与常见文献导出结构；离线运行，不伪造数据库命中、DOI、摘要或正式案例答案。Use for
  bounded literature evidence synthesis with auditable sources, screening decisions and replayable outputs.
---

# 深度研究与文献证据综合

## 用途与边界

将 `/input/case.json` 中的研究问题、材料与约束转化为一份可复核的研究结果。适用于多来源文献证据综合、
系统筛选、趋势分析和选题评估；不替代单篇精读、方法学审查、全文翻译或实时联网检索。

核心要求：每条关键结论必须回到具体材料位置；没有证据时写“无法确定”，不能用常识、标题或领域标签补造。
本 Skill 不预置组织方三个固定案例的答案，不声称全球文献覆盖或已完成实验。

## 快速开始

平台运行时：

```bash
python -I -X utf8 /skills/weekly-skill/scripts/research_cli.py \
  --case /input/case.json --out /app/output
```

如平台将任务说明放在同目录，可额外指定：

```bash
python -I -X utf8 /skills/weekly-skill/scripts/research_cli.py \
  --case /input/case.json --task /input/task.md --out /app/output
```

本地从包根目录运行：

```bash
python -I -X utf8 scripts/research_cli.py --case examples/case.json --out ./_run_example
```

依赖：Python 3.9+ 标准库；无网络、无随机数、无第三方包。不要在网络检索失败时把计划请求写成已执行。

## 输入

必需：`case_id`（若输入缺失则按文件名生成并注明）、研究问题、至少一份可读材料。

研究问题可来自 `research_question`、`question`、`task` 或 `task.md`。子问题可来自 `subquestions`、
`research_questions` 或 `question_plan.subquestions`，每项支持 `id/question/query/depends_on/required`。

材料可直接位于 `records/documents/corpus/studies/papers/works/candidates`，或通过 `records_path`、
`materials_path` 等路径字段相对 case 文件定位。支持 JSON、JSONL、CSV、RIS、TXT、MD；可识别 Crossref、
DataCite、OpenAlex、Europe PMC 的常见字段。PDF 必须先由平台真实 PDF/OCR 工具抽取，不能把文件名或路径当摘要。

`output_contract` 的所有字段会保留在最终 `result.json`；原样保留输入 `case_id`。材料缺失、字段未知和无法运行
必须分别说明，不得静默丢弃契约字段。

## 执行流程

1. **冻结输入**：读取实际文件，记录 case、任务与材料哈希；先写诚实 partial `result.json`。
2. **问题拆解**：提取研究对象、机制/方法、结局/比较、时间与证据要求；显式子问题优先，否则生成可独立
   检索的 facets。校验重复 ID、未知依赖和依赖环，输出拓扑 ready sets。
3. **检索规划**：每个子问题保存来源范围、字段、时间/语言边界、Boolean 查询与停止规则。优先联合查询；
   未命中才做诊断性分面查询，单面命中不得冒充联合答案。相同查询去重，保留真实本地命中数。
4. **材料整理与纳排**：按 DOI/规范题名去重，保留原始导出行与 `duplicate_of` 关系。依据 case 中明确的
   纳排标准记录 include/exclude/pending 及理由；没有明确标准时只能按研究对象和材料可用性保守判定，
   不得把自创阈值写成组织方要求。
5. **证据抽取**：每条证据包含 `source_id/work_id/field/start/end/quote`。程序逐字校验
   `quote == source_field[start:end]`；没有摘要或正文命中时不生成伪引文。
6. **证据综合**：结论由实际命中的证据生成，并保存 `conclusion_id/text/evidence_ids/subquestion_ids/basis`。
   立场、数值或适用范围冲突按可比较条件列出；不用多数票裁决，不把措辞差异误判为矛盾。
7. **边界与空白**：研究空白只表示“在本次材料、查询与停止规则内未获得支持”，不是全球研究空白。
   分别列出材料事实、合理推断、冲突、偏倚/限制与未知项。
8. **交付与恢复**：写完整产物和哈希；可预期失败写结构化状态与恢复建议，不输出 traceback。只有实际执行
   且成功的步骤才标为完成。

## 输出

| 文件 | 内容 |
|---|---|
| `result.json` | case_id、原 output_contract、状态、问题拆解、检索、候选、纳排、证据、结论、冲突、空白、限制、哈希 |
| `question_plan.json` | 子问题、依赖、ready sets、查询范围、纳排与停止规则 |
| `query_log.json` | 实际查询参数、轮次、目的、命中、边界排除、远程未执行标记 |
| `run_log.json` | 工具步骤、输入参数、返回摘要、失败与恢复记录 |
| `evidence_matrix.json` / `.csv` | 逐条来源定位、逐字 quote、子问题、纳排与结论关联 |
| `screening_decisions.csv` | 每条记录的纳排决定、理由和依据 |
| `research_report.md` | 面向科研人员的综合报告，结论与证据编号对应 |
| `change_records.json` | 输入、产物和运行状态的可追溯记录 |

主要顶层字段：`schema_version/case_id/status/research_question/question_decomposition/query_log/
candidate_set/screening_decisions/evidence_matrix/conclusions/conflicts/research_gaps/uncertainty/
limitations/change_records/artifacts`。

## 状态与退出码

| status | exit | 含义 |
|---|---:|---|
| `clean` | 0 | 冻结范围内所需问题均有直接证据，无未决冲突；不表示全球覆盖 |
| `review` | 3 | 有缺口、仅诊断命中、证据冲突、元数据不足或需人工复核 |
| `blocked` | 4 | 输入结构非法、查询为空、依赖环、无可用子问题 |
| `undetermined` | 5 | 文件不可读、格式不支持、材料缺失或内部异常 |

早期 partial 必须标明尚未完成的步骤；最终状态不能被 case 自报的 `status` 覆盖。

## 异常处理

- 检索为空：保存已执行查询与边界，状态为 review；不得写“没有研究”。
- 工具报错/限流：记录错误类型和可重试步骤；没有实际调用就不生成返回记录。
- PDF/OCR 失败：说明材料不可用，保留其他来源的部分结果。
- 来源元数据缺失：DOI、期刊、年份保持 null，进入 review，不根据标题猜造。
- 证据冲突：并列呈现证据 ID、适用条件和未能裁决的原因。
- 材料变化：以读取时哈希为准；重跑产生新记录，不覆盖旧输入的溯源信息。

## 示例与自查

`examples/case.json` 与 `examples/records.json` 是明确标注的 **EXAMPLE ONLY** 合成接口样例，不是正式案例
或真实论文结果。运行后应看到：问题拆解、检索日志、纳排矩阵、quote 定位、结论回链、冲突与边界说明。
`examples/public_real_records.json` 只是公开元数据/摘要样例，不是本题官方案例或答案，不得复制为正式运行结果。

## 限制

- 自动拆解是确定性规则，不是语义理解器；复杂课题应提供显式子问题和纳排规则。
- 本 Skill 执行给定快照内的检索与综合；实时数据库、网页抓取和 PDF 解析需要平台工具，结果必须真实记录。
- BM25 与规则只表达词面相关性和可追溯性，不评价研究质量或裁定科学真值。
- 不承诺隐藏案例得分；平台基础 Agent/Skill Agent 对照与固定白板由组织方提供。
