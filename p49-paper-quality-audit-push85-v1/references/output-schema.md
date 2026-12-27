# 输出字段、类型体系与审查员增量输入说明（按需查阅）

本文件是 `scripts/audit_case.py`（内部调用 `scripts/ft_engine.py`、`scripts/ft_checks.py`）产物的完整字段参考。
正式审查主路径只需读 `SKILL.md`；只有在组装 `review_notes.json` 或排查字段含义时再读本文件。

## 1. 输出文件

每次运行 `scripts/audit_case.py` 固定写入 `--out` 目录（默认 `/app/output`）：

- `result.json`：自包含结构化审查结果，含 `case_id`、`output_contract` 全部键、摘要、确认问题清单、
  覆盖矩阵、证据与边界、状态分布、引用对照、复算记录与限制说明。文件内无时间戳，同输入重跑逐字节一致。
- `review_report.md`：面向作者/人工复核者的中文可读报告，分节列出摘要、检查项矩阵、六面覆盖、
  逐条确认问题（含原文引文与对照引文）、待复核项、建议、引用对照表、复算记录与来源哈希。

工作目录 `--work`（默认 `/app/work`，不可写时自动回退）另写辅助阅读文件，不要求交付、也不放进 `--out`：

- `manuscript_text.txt`：引擎索引后的正文全文（行保留原字符，仅规整空白）。
- `manuscript_by_page.txt`：带 `===== PAGE n =====` 分页标记的 PDF 抽取文本（仅对 PDF 生成），便于按页核对。
- `review_digest.json`：压缩后的审查摘要（章节、参考文献、覆盖矩阵 `check_id`、确定性候选发现编号与原文、待复核项、notes 写法示例）。

## 2. `result.json` 顶层字段

| 字段 | 类型 | 含义 |
|---|---|---|
| `case_id` | string/原输入类型 | 原样回填 `case.json` 的 `case_id`（缺失时回退文件名主干并写入 `limits`） |
| `status` | string | `clean` / `review` / `blocked` / `undetermined`；只由稿件层面确认问题与可读性决定 |
| `status_zh` | string | `通过`（`clean`）、`问题`（`review`/`blocked`）、`未完成审查`（`undetermined`） |
| `summary` | object | 顶部自包含摘要：检查项计数、确认问题计数、按类型计数、最严重发现（含 `quote`）、中文一句话结论 |
| `overall_assessment` | object | `grade`（`major_revision`/`minor_revision`/`no_major_defect_detected`/`not_assessable`）、`grade_zh`、`review_complete`、`publication_decision`（固定 `null`，不作期刊录用决定） |
| `audit_report` | array | **确认稿件问题清单**（不含待复核与建议性意见），即 `review_status == "confirmed"` 且非 `suggestion` 的条目 |
| `suggestions` | array | 建议性意见（`finding_type = suggestion`，`finding_type_zh = 建议`），与确认缺陷分开呈现 |
| `pending_review` | array | 待复核条目（编号 `P001…`），每条写明待确认问题、未确认原因、已查范围、确认所需材料 |
| `findings` | array | 全部非驳回发现（确认问题 + 建议性意见），每条带 `review_status` 区分 |
| `facet_matrix` / `review_facets` / `check_coverage` | array | 逐检查项覆盖矩阵：先列 case.json/task.md 声明的检查项（保留其 `id` 与 `name`），再补齐未覆盖的六类审查面行 |
| `six_facets` | array | 固定 6 行题面审查面汇总（事实核验、引用支持、方法设计、统计报告、论证链、学术规范），含各自状态与已执行核查内容 |
| `dimension_reviews` | array | 历史 11 维兼容视图（`problem_importance`…`ethics_compliance`），由同一批发现与正证汇总，便于旧契约直接使用 |
| `severity_counts` | object | 确认稿件问题按 `high`/`medium`/`low` 计数（与 `audit_report` 一致；不把待复核或审查过程问题混入） |
| `review_process_severity_counts` | object | 审查过程严重度计数；新主路径把审查输入问题自动降级或转待复核，通常为全 0 |
| `evidence_and_boundaries` | object | `manuscript_quotes`（逐字核验引文）、`related_source_quotes`（对照引文）、`material_evidence`/`recomputations`（复算）、`positive_evidence`（已定位的正向证据）、`pending_review`、`not_checked`、`dismissed_candidates`（驳回留痕）、`assumptions_and_boundaries` |
| `result_status` | object | 四个桶按 `check_id` 互斥划分：`pass`/`problems`/`pending`/`not_checked`，中文镜像 `通过`/`问题`/`待复核`/`未检查`，另有 `not_applicable`/`不适用`、`problem_items`、`confirmed_finding_ids`、`pending_finding_ids` |
| `citation_checks` | array | 逐条引用—文献对应记录（最多 400 条）：正文原句引文与定位、文后条目引文与定位、闭合状态、支持关系核验状态、有外部文献文本时的文献侧原句与页码 |
| `recomputations` | array | 数值/统计复算日志（一致、不一致、不可直接计算均如实记录，附输入、计算值、容差规则） |
| `sources` | array | 实际使用的原稿与随附文献/材料路径、提取方法、页数、字符数、SHA-256 |
| `limits` | array | 解析限制、未提供的材料、降级处理与字段占位说明（纯事实描述，不含面向评审的措辞） |
| `change_records` | array | 本次审查执行与增量合并记录（先落盘部分交付、确定性检查、notes 合并统计等），用步骤序号不用时间戳 |
| `review_receipt` | object | 引擎版本、`deterministic` 标记、稿件哈希、引文核验方式说明 |

### `output_contract` 键如何被填满

`scripts/ft_engine.py` 的 `apply_output_contract` 处理 dict、list 以及 JSON-schema 风格的 `properties`/`required` 三种契约形式：

1. `case_id` 始终等于输入标识；`status` 保持顶层引擎状态字符串（不被同名对象契约别名覆盖）。
2. 契约中的已知字段名（含中文 `审查报告`/`依据与边界`/`结果状态`、`review_report`、`issues`、`facets`、`checklist` 等）直接映射到对应非空派生结构。
3. 自定义名称的数组/对象型契约键（描述中含 `array`/`list`/`列表` 或 `object`）映射到最匹配的派生集合，不直接给 `null`。
4. 若 `case.json` 顶层本来就有同名非模式描述字段（如 `manuscript_version`、`reviewer_note` 或字符串型 `output_contract` 说明），原样保留调用方给的值。
5. 确实无法推导的额外契约键：按声明类型填 `[]`、`{}` 或 `""`（非数组/对象的数值布尔类型保留 `null`），并在 `limits` 具名说明“未编造数据”，绝不悄悄漏键。

## 3. 单条发现的字段

`audit_report` 与 `findings` 中的发现对象包含：

- 标识与归类：`id`（`F001…`）、`rule`、`category`（六类中文审查面之一）、`category_en`、`related_categories`（可选交叉审查面）。
- 类型：`finding_type`（`factual_error`/`insufficient_evidence`/`norm_issue`/`suggestion`）、`finding_type_zh`（`事实错误`/`证据不足`/`规范问题`/`建议`）、`type`、`type_zh`、`defect_class`（如 `numeric_inconsistency`、`method_conclusion_mismatch`、`reporting_gap`、`citation_mismatch`）。
- 严重度：`severity`（`high`/`medium`/`low`）、`severity_zh`（`高`/`中`/`低`）、`severity_basis`（为什么是这个严重度）。
- 定位：`location`（`section`、`heading`、`page`（仅 PDF 分页源，非分页源为 `null` 而给 `line`/`page_line`）、`char_start`、`char_end`、`locator`）、`locator`（便于阅读的字符串，如 `p.7 · §3.2 Primary outcome · 句 2`）。
- 引文与依据：`quote` / `evidence_quote`（逐字原句；纯报告缺口为 `null` 并给 `searched_scope`）、`related_quote`（对照位置的第二处原句或文献侧原句）、`evidence`、`source_verified`（布尔值，逐字回查结果）。
- 内容：`finding` / `message`（问题陈述）、`basis` / `evidence_basis`（含具体数值差值、复算区间与容差）、`suggestion` / `revision_suggestion`（不编造事实的修改动作）。
- 可选扩展：`recomputation`（本条复算明细）、`reference_evidence`（引用支持类问题附被引文献条目原句、文献来源句与来源文件定位）、`design_evidence`（因果越界问题附研究设计原文句）。

## 4. 审查员增量输入 `--notes` 完整格式

`--notes` 可重复传入多个文件；文件支持：

- `.json`：顶层是对象数组 `[...]`，或含 `notes` / `findings` / `items` / `facets` 数组的对象；也可带顶层 `fields` / `overrides` 字典。
- 其他后缀（如 `.jsonl`、`.txt`）：每行一个 JSON 对象（空行和 `#` 开头行跳过）；某行解析失败只跳过该行并写入 `limits`，不中断整体运行。

四种对象（`kind` 优先，兼容 `type`）：

### (a) `finding`：补充一个语义问题

```json
{
  "kind": "finding",
  "check_id": "F02",
  "finding_type": "insufficient_evidence",
  "severity": "medium",
  "category": "引用支持",
  "quote": "原稿逐字句子",
  "finding": "该句把仅在动物模型观察到的效应直接外推到人类患者",
  "basis": "原句使用明确人类疗效表述，而对应实验段仅报告动物模型数据",
  "suggestion": "限定该表述为动物模型发现，或补充人体临床证据引用",
  "reference_quote": "可选：被引文献原句（若提供，引擎会在随附文献文件中逐字回查）",
  "reference_file": "可选：被引文献文件名"
}
```

处理规则（全部写入 `change_records` 与 `limits`）：

- `finding_type` 接受英文代码或中文（`事实错误`/`证据不足`/`规范问题`/`建议`）。省略时按 `defect_class` 推断（`reporting_gap` → `norm_issue`，`numeric_inconsistency` → `factual_error`，其余 → `insufficient_evidence`）。
- 引文定位三步：① 按单词间空白弹性、连字符弹性精确正则搜索原稿，命中后**替换为 `doc_text` 精确切片**（保证 `quote` 与原稿逐字一致）；② 若精确搜索失败，在共享足够内容词的句子中做 `difflib` 相似度匹配，最高相似度 `>= 0.88` 时自动对齐到该句并记 `quote_alignment: "aligned"`；③ 仍未命中时：
  - 若属于报告缺口（`norm_issue` + `reporting_gap`）或 `suggestion`：允许以 `searched_scope`（检索范围）替代单句引文保留，`quote` 为 `null`。
  - 否则（实质事实/证据论断却无原句）：**不计入确认问题、不影响 `clean` 状态**，自动转入 `pending_review`（待复核）并写明原因。
- 与确定性发现引文区间和类型重叠的新增条目会合并进已有发现（把补充理由并入 `basis`），不重复占位。
- 验证通过的审查员发现标记 `origin: "reviewer_verified"`，编号接在确定性编号之后（确定性编号在两次运行之间保持稳定）。

### (b) `facet`：对覆盖矩阵中某个检查项给结论或适用性理由

```json
{"kind": "facet", "id": "F01", "status": "pass", "rationale": "已核对摘要与表2主结局数值与置信区间，均一致。"}
```

- `id` 可填覆盖矩阵的 `check_id`、检查项名称或六类中文审查面名；也可用 `dimension`（十一维英文名）给 `dimension_reviews` 提供理由。
- `status` 接受 `pass`/`通过`、`pending_review`/`待复核`、`not_checked`/`未检查`、`not_applicable`/`不适用`。
- 保护约束：`not_applicable` 必须带非空 `rationale` 且该检查项无确认的中/高问题才会生效；审查员写的 `pass` 不会覆盖确定性或已验证的确认问题（有确认问题时状态仍为 `issue`）。没有附审查员语义说明的 `pass` 由脚本用具体已执行核查项与正证引文给出有界依据。

### (c) `dismiss`：复核后排除一个确定性候选发现（留痕，不静默删除）

```json
{"kind": "dismiss", "id": "F003", "reason": "回原文核对后确认该引用在参考文献第 4 页末尾，解析器漏抽了跨页部分；已人工核实存在。"}
```

- 需给出非空 `reason`；目标从 `audit_report` 移入 `evidence_and_boundaries.dismissed_candidates`（保留原 `rule`、原 `quote`、原定位与排除理由），并写入 `change_records`。
- 若仍有其他真实缺陷引用未被排除，覆盖矩阵对应项仍按剩余确认问题计算。

### (d) `field`：覆盖少量抽取字段（用于明确设计或样本数）

```json
{"kind": "field", "key": "design", "value": "cross-sectional"}
```

- 当前支持的键：`design`（影响设计标签与因果越界判断）、`source_scope`（`full_article` 或 `excerpt`），也可写在 `.json` 顶层 `fields` 或 `overrides` 中。
- 不接受的数值（如字符串型 `design` 以外的非法结构）会被忽略或按文本处理，绝不抛出异常。
