# 字段、规则与边界参考（按需阅读）

本文件说明 `scripts/coverage_cli.py` 与 `scripts/coverage.py` 的输入识别、证据定位、`output_contract` 解析和状态判定细则。主路径只需要按 `SKILL.md` 第 1 节运行命令，不需要先阅读本文件。

## 1. 输入字段识别（宽容匹配键名）

`scripts/case_intake.py` 在容器链上按顺序查找非空值：顶层 `case.json` 合并 `spec` 后的对象 → 嵌套 `input` / `inputs` / `data` / `payload` / `workflow` / `task` / `search` / `coverage_workflow`（字典）→ `search_protocol` / `protocol` / `retrieval_protocol`。键名比较忽略大小写、下划线、连字符与空格。

### 1.1 参考集键（决定分母）

- 内联列表/字典键：`reference_set`、`known_relevant`、`known_relevant_set`、`known_set`、`gold_references`、`gold_set`、`benchmark_references`、`relevant_references`、`expert_reference_list`、`expert_list`、`reference_list`、`references`、`qrels`、`seed_references`、`review_references`、`guideline_references`。
- 路径键：上述键名加 `_path`（如 `reference_set_path`）。内联键值优先于 `*_path`；`reference_set` 为字符串时，若指向存在的文件按文件读取，若以 `.json/.jsonl/.csv/.txt/.pdf` 结尾而文件不存在则报 `search.material_missing`（退出 5），否则按单条字符串参考标识/题名处理。
- 文本清单 `.txt`：每行一个 DOI / PMID / 带空格分隔的列表序号+标识；去掉 `1. ` 等列表编号时要求编号后有空格，避免把 `10.1200/...` 的 `10.` 误当列表编号。
- `qrels` 支持：
  - `{qid: {doc_id: rel}}` 或 `{doc_id: rel}`（数值 `rel >= 1` 或字符串 `relevant/yes/true/include` 判相关，`rel=0` 排除），按规范化 doc_id/DOI 合并成唯一作品，并记录 `qrel_query_ids`。
  - 三元组列表 `[{query_id, doc_id, relevance}]`：只保留 `relevance >= 1` 的项。
- 参考元数据补全：qrels/纯标识参考若缺 `title/year/author`，仅从候选池中按 DOI/PMID/记录 ID **唯一确定匹配**的候选记录补齐空字段，不覆盖参考自带非空字段，不改变冻结身份键。
- 冻结键优先级：DOI → 显式 `work_id/study_id` → PMID → 规范化题名+年份/第一作者 → 记录 `doc_id`。重复参考合并进主条目的 `alternate_ref_ids` 并记入 `reference_freeze.duplicates_merged`；无法解析且无标识的参考条目记入 `unusable_reference_records`（不进分母，触发 `review`）。

### 1.2 候选与本地材料键

- 内联候选键：`documents`、`candidates`、`corpus`、`candidate_records`、`retrieved_records`、`search_results`、`retrieval_results`、`studies`、`result_records`、`candidate_pool`、`records`、`pool`、`retrieved`。通用键 `records/pool/retrieved` 若过半元素是带 `query + returned_ids` 的查询日志则不当候选。
- 补充候选键：`supplementary_documents`、`supplemental_documents`、`extended_corpus`、`supplement_records`、`expansion_documents`、`added_documents`（未标 `retrieval_round` 时补标 `supplementary`）。
- 响应信封：`crossref_response(s)`、`europepmc_response(s)`、`pubmed_response(s)`、`responses`、`api_responses`、`search_responses`，兼容 Crossref `message.items` 与 Europe PMC `resultList.result` 及 Elasticsearch `hits.hits`。
- 内联查询返回明细：`queries/iterations` 各项里的 `results/hits/documents/records/returned_records` 若含完整题录对象（含 `title`/`DOI`/`abstract`/`pmid` 之一），作为候选记录载入并附 `query_id`；仅有 `returned_ids` 字符串列表而没有题录对象时**不会**把字符串 ID 伪造为题录候选。
- `materials` / `files` / `attachments` / `input_files` / `source_files`：按条目 `role`（或 `kind/type/material_type`）分派为参考集材料、查询日志材料、背景说明材料（不进候选）或候选材料；没有 `role` 时按文件内容结构判断。
- 文件格式：`.json`、`.jsonl`、`.csv`、`.xml`（常见 article/pubmedarticle 节点）、`.txt`、`.md`、`.pdf`。`.pdf` 用本地抽取文本层并生成 `pages` 单元（`locator.page` 真实页码），自动从首页文本提取合法 DOI（`10.` 后 4–9 位注册者编号）。无文本层 PDF 抛内部材料信号 `search.pdf_no_text_layer`，在外层材料循环捕获后记入 `limits` 与 `状态说明.权限或接口异常`。
- 自动发现兜底（仅当上述途径候选仍为空时）：扫描 `case_dir` 及一层常用材料子目录（`materials/data/files/sources/documents/corpus/search_results/inputs`），跳过 `case.json`、`task.md`、`result*`、`report_*`、`coverage_matrix`、输出目录（`out/output/work`）和参考集文件名文件；参考集目录中的文件不作为候选搜索结果。显式 `documents_path` 不存在时直接报 `search.material_missing`（退出 5），不退化为自动发现。

### 1.3 查询归一化与去重

- 来源规范化：`EuropePMC / Europe PMC / EPMC` 统一为 `Europe PMC`；`crossref → Crossref`；`pubmed / medline → PubMed`；保留 `source_raw` 与 `platform`。Europe PMC 记录自带的 `source: "MED"` 是记录来源代码（保存在 `metadata.source_code`），不会误判为“未检索 Europe PMC”。
- 布尔标志：Europe PMC `isRetracted: "N"` 解析为 `False`（修复原包 `bool("N")==True` 的问题）；`pubTypeList` 含 `Retracted Publication`（不含撤稿通知本身 `Retraction of Publication`）或 Crossref `update-to` 为 retraction 时标 `retracted: true`。
- 查询轮次包装 `{round: 2, queries: [...]}` 展开为子查询并继承轮次上下文，`round >= 2` 或显式 `supplementary: true` / 阶段含补检/扩展字样标记为补充轮。
- 合并规则：显式 `query_id` 相同且表达式一致，或（规范化表达式 + 规范化来源）相同且返回 ID 未同时冲突（一方未提供或两者一致）时合并；补齐缺失的 `returned_ids/fields/source/date_from/date_to`。同 ID 不同表达式或两次 `returned_ids` 不同的运行保留为不同轮次，`query_id` 加 `_runN` 后缀保证唯一。
- `returned_ids` 未提供时 `has_returned_ids = false`、`sources[].returned_ids = null`（不写成 `[]` 冒充零命中）；`result_count_declared` 大于 `returned_ids` 数量时判定分页/结果截断。

## 2. 证据切片与引用上下文

- 所有 `evidence` 项满足 `quote == unit_text[start:end]`，`locator` 含 `document_id`、`unit`（归一化记录 `units` 下标）、`source_field`、`start`、`end`；PDF 页单元另含 `page`。
- 拉丁词按词边界正则匹配（`cat` 不匹配 `catastrophe`），中文子串直接匹配；偏移量取自原始文本而非 casefold 后字符串。
- 漏检归因中的摘要证据 `abstract_origin` 指明切片来自 `reference_record_field`（参考记录自身摘要字段）还是 `supplied_candidate_pool_record_field`（本地候选池中同一作品的记录字段）。
- 人工裁决把措辞不同的参考与候选判为同一作品时，若找不到参考词在候选中的字面出现，返回 `evidence_kind = candidate_record_locator_slice_for_bridged_identity` 的候选记录原字段切片（`[0, min(len,80))` 精确原文），保证每个覆盖项都可定位到具体候选记录。
- Crossref 候选的 `reference` 数组、显式 `reference_graph.edges/nodes` 解析后写入 `reference_graph_summary` 与矩阵行 `citation_context`（含 `evidence_locator.field` 和 `index`），并在补检方案中生成 `citation_chasing_from_local_reference_evidence` 建议（`remote_expected_gain = not_checked`）。

## 3. 类型化发现字段与状态联动

`findings[]` 通用字段：`finding_id`（按严重度排序后 `F001...`）、`rule`、`finding_type`、`finding_type_zh`、`severity`（`high/medium/low/info`）、`message`、`ref_ids`、`recommendation`、`affects_status`（是否使运行 `status` 进入 `review`），可选 `location`、`evidence`。

| 触发情形 | rule | finding_type | severity | 影响 status |
|---|---|---|---|---|
| 不可解析参考未入分母 | `coverage.reference_records_unusable` | `insufficient_evidence` | medium | review（exit 3） |
| 候选记录被跳过/无权限无元数据 | `coverage.candidate_records_skipped` | `insufficient_evidence` | medium | review（exit 3） |
| 近似候选待身份裁决 | `coverage.match_adjudication_required` | `insufficient_evidence` | medium | review（exit 3） |
| 契约字段不可推导 | `coverage.contract_field_missing` | `insufficient_evidence` | medium | review（exit 3） |
| 补检声明增益与重算不符 | `coverage.supplementary_gain_claim_contradicted` | `fact_error` | high（声明>0而实际0）或 medium | 不改 status（分析已完整揭露） |
| 同 DOI 对应严重不一致标题 | `coverage.same_doi_conflicting_titles` | `fact_error` | medium | 不改 status |
| 残余漏检的已证实协议原因聚合 | `coverage.protocol_window_or_field_limits_miss` | `norm_issue` | medium | 不改 status |
| 查询式括号/引号/布尔语法问题 | `coverage.query_syntax_issue` | `norm_issue` | low | 不改 status |
| 筛选标签互相冲突 | `coverage.screening_label_conflict` | `insufficient_evidence` | medium | 不改 status |
| 参考与匹配候选 DOI 不同（版本可能） | `coverage.reference_candidate_doi_differs` | `insufficient_evidence` | low | 不改 status |
| 确认零新增补检轮次 | `coverage.supplementary_zero_gain_round` | `suggestion` | low | 不改 status |
| 漏检但查询来源/字段/窗口记录不全 | `coverage.attribution_provenance_incomplete` | `insufficient_evidence` | low | 不改 status |
| 候选标签不全未算 precision | `coverage.precision_not_estimable` | `insufficient_evidence` | info | 不改 status（不计入 `finding_type_counts`） |

说明：补检 `supplementary_zero_gain_round` 只对 `zero_gain_confirmed_in_local_pool = true` 的轮次发出；若某补充查询的 `returned_ids` 有记录未出现在本地候选导出中（`unresolved_returned_ids_count > 0`），本地新增覆盖虽为 0，也不会被断言为“真实补检空转”。

## 4. `output_contract` 解析规则

`scripts/case_common.py` 的 `contract_fields` 支持字符串、字典键集合、字符串列表、`{field|name|key|id: ...}` 对象列表；空字符串键忽略并记入 `limits` 警告，非法类型给出 `output_contract has unsupported type ...` 警告。

填充顺序（`complete_contract` 幂等）：
1. 引擎已有同名键且值非 `None`：保留引擎值（包括空列表 `[]`——如干净案例真实的 `missed_references: []`）。
2. `scripts/coverage.py` 的 `contract_aliases` 与规范化键匹配（忽略 `_ -` 和大小写），例如：`recall / coverage_rate → known_set_recall`；`hit_matrix → coverage_matrix`；`misses / omission 类 → missed_references 或 miss_classification`；`supplement / iteration_results → supplementary_search`；`candidates / search_results → candidate_set`；`ranking / screening_results → ranking_and_screening`；`query_log / queries → sources`；`reference_set / known_set → frozen_reference_set`；`result_status / status_info → status` 或 `状态说明`；`依据与边界 → {limits, uncertainty, scope_note, denominator_rule}`；`审查报告 / 分析报告 → 自包含摘要与三段结果字典`。
3. 仍未命中时按保守关键词回退（只映射到真实计算出的章节对象，不编造数字）。
4. `case` 自带非 `BULKY` 非空值（如调用方自定义 `delivery_note`）；`BULKY` 输入大字段不会原样充当分析结果。
5. 全部不可得才置 `null` 并记 `limits` + `coverage.contract_field_missing`，把 `status` 从 `clean` 升为 `review`（不会覆盖 `blocked` 或 `undetermined`）。

若 `output_contract` 值为字典且内层含 `fields` / `required_fields` / `properties` 等子字段列表（如 `{"检索结果": {"fields": ["候选文献"]}}`），引擎保证对应嵌套键存在（已计算的不覆盖，缺失的子键补 `null`）。

`case_id` 取 `case["case_id"]`（顶层缺失时回退 `case.input / case.spec / case.task / case.metadata` 中的 `case_id`），不受 `output_contract` 值影响；`output_contract` 原样深拷贝回显。

## 5. 与历史行为保持一致的拒绝契约

为兼容原包 `scripts/probe_coverage.py` 与 `scripts/bench_coverage_analysis.py`：
- `case.json` 不存在/坏 JSON/编码错误 → exit 5，`refusal.rule = coverage.case_unreadable`。
- `case.json` 为数组等非对象 → exit 4，`refusal.rule = coverage.case_not_object`。
- `section` 非空且既非精确允许值也不含 `coverage/search/retriev/literature/覆盖/检索/漏检/文献检索` 标记（或以 `non-`/`other`/`unknown` 开头）→ exit 5，`coverage.unknown_section`。
- 无可用参考集（`reference_set: []` 或无参考来源且无本地参考文件）→ exit 5，`coverage.no_reference_set`（绝不以检索命中当参考分母）。
- 无任何候选题录记录 → exit 5，`coverage.no_candidates`；`documents = 42` 等显式标量非法形状 → exit 5，`search.material_shape`；显式 `documents_path` 缺失 → exit 5，`search.material_missing`。
- 所有拒绝路径同时写 `result.json`（含 `case_id` 与契约全字段，能映射的三段键填诚实空结构，不可推导字段按规则补 `null` 但保持 `undetermined`）与 `coverage_report.md`（及 `review_report.md`）。
