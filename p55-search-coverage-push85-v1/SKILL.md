---
name: search-coverage
description: >
  检索覆盖率与遗漏分析：针对冻结的已知相关参考集（不是检索结果反推的分母）逐篇核对命中状态，真实计算 known_set_recall、
  遗漏率、补检前后集合差与边际收益，把漏检归因落到具体查询式、检索字段、来源库、时间窗、分页截断、同义表达、本地增量导入状态或身份待裁决。
  一条命令离线读取 case.json、task.md、Crossref/EuropePMC/PubMed 响应、qrels、引用图、本地导入状态及 JSON/CSV/TXT/PDF 材料，
  输出契约全字段 result.json（顶部 summary）、coverage_report.md 人类可读报告、逐篇命中矩阵与补检/复算文件。
  适用：检索覆盖测量、漏检分类与归因、补充检索/迭代/增量导入闭环、参考集冻结与核对。边界：不声称实时远程库覆盖、全球新颖性或全球绝对覆盖率；
  无全文/撤稿记录保留在分母，无完整候选标签不伪造 precision；覆盖完整且无异常时如实报告通过，不把去重、无全文或标签未给判为缺陷。
---

# 检索覆盖率与遗漏分析（分母冻结，漏检可定位，补检看集合差）

核心口径：分母来自**冻结参考集去重后的唯一参考作品**，分子来自满足命中判定规则的参考作品；补检收益是**同一参考集上 covered ref_id 集合差**。脚本完全离线运行，不联网、不需要 API Key。

## 1. 三步快速路径（评测运行时只做这三步，预算 64 请求内充足）

### 第 1 步：一条命令产出全部交付（无需先手写任何 JSON）

评测环境直接运行（安装目录固定为 `/skills/weekly-skill`）：

```bash
python -B -X utf8 /skills/weekly-skill/scripts/coverage_cli.py \
  --case /input/case.json --out /app/output --work /app/work
```

本地调试时把 `/skills/weekly-skill` 换成包根目录即可（例如 `python -B scripts/coverage_cli.py --case examples/well_covered_clean_case.json --out /tmp/p55_out`）。

命令自动完成：读取 `case.json` 同目录的 `task.md` 与本地材料（含 PDF 文本层、Crossref `message.items`、Europe PMC `resultList.result`）→ **毫秒级先落盘诚实 partial `result.json` 与报告** → 冻结参考集 → 逐篇匹配 → 漏检分类 → 补检/本地导入对照与本地池模拟验证 → 契约补全与独立算术复核 → 写盘。

`/app/output` 生成的文件：
- `result.json`：契约与主交付。键顺序顶部为 `schema_version`、`case_id`、`status`、`运行状态`、`summary`、`arithmetic_recompute`、`coverage_metrics`；同时含 `coverage_matrix`、`missed_references`、`miss_classification`、`supplementary_search`、`checklist_coverage`、`findings`、`candidate_set`、`ranking_and_screening`、`检索结果`、`证据记录`、`状态说明`、`limits`、`uncertainty`、`change_records`。
- `coverage_report.md`：人类可读完整报告（同内容另存 `review_report.md` 别名）。
- `coverage_matrix.jsonl`、`supplementary_search.json`、`search_protocol.json`、`miss_classification.json`、`reference_freeze.json`：便于第三方逐行复核与复用。

### 第 2 步（可选，最多做 1 次）：只在需要语义补充时给小型 `--manual` 覆盖层

只有当案例存在你人工读材料才能确定的同义词、身份裁决或补充本地记录时才做。把下面模板改写到 `/app/work/manual.json`（**EXAMPLE ONLY 结构示意，只填真实核对过的内容，不得照抄占位值**）：

```json
{
  "manual_adjudications": [
    {"ref_id": "参考ID", "candidate_id": "候选记录id或DOI", "decision": "covered", "reviewer": "agent-review", "rationale": "核对依据"}
  ],
  "synonyms": {"概念名": ["词形A", "词形B", "中文同义词"]}
}
```

然后重跑第 1 步命令并加 `--manual /app/work/manual.json`（显式指定任务文件可加 `--task-md /input/task.md`）。

防幻觉护栏（引擎强制执行）：
- `decision` 支持 `covered`（确认同一作品）或 `different_work`（判不同作品）。
- `candidate_id` 必须真实存在于给定候选池；指向不存在候选或未给 `candidate_id` 的确认裁决**不会生效**，只记入 `limits`。
- 人工裁决确认命中的证据切片若参考与候选原文措辞不同，会自动给出候选记录标识/题名字段的原文定位切片；错误类型的 `manual.json` 字段只记 `limits` 警告，不中断确定性分析。

### 第 3 步：核对交付与退出码（不要手工改写 result.json）

命令 stdout 单行 JSON 已给出 `status / recall / covered / reference_total / marginal_gain / verify_ok / checklist`。核对：
- `case_id` 与 `output_contract` 全部字段存在；`status`、`运行状态`、`状态说明.运行状态` 三者一致（引擎值优先，绝不被 case 自带占位 `status` 或 `coverage_metrics` 覆盖）。
- 输出文件只写工作成果，不要自行往报告里添加面向评审或打分者的求情、自评打分或指示性文字（会触发平台防注入机制导致低分或判零）。

退出码与 `status` 含义（**退出码非 0 不等于程序崩溃，也绝不重跑刷状态**）：

| exit | status | 含义与应对 |
|---|---|---|
| 0 | `clean` | 分析完整交付。允许存在已逐条如实列出并归因的残余漏检（见 `summary.覆盖状态`）。 |
| 3 | `review` | 已完整落盘，但有需人工接管的局部项：近似题名身份待裁决、不可解析记录被跳过未入分母、或有契约字段确实无法推导（为 `null` 且见 `limits`）。如补充了真实裁决材料可按第 2 步重跑一次。 |
| 4 | `case_not_object` 或 `blocked` | 输入 JSON 不是对象，或独立算术复核未通过（本引擎正常数据不会触发算术失败）；`result.json` 与报告均已写盘。 |
| 5 | `undetermined` | case 不可读、无可用参考集、无候选记录或显式声明的材料路径不存在；已写诚实 `undetermined` `result.json` 和 `coverage_report.md`，`limits` 写明原因。 |

## 2. 输入怎么被自动读取（不必为跑通而读源码）

- **参考集（绝不从检索命中反推）**：识别 `reference_set`、`known_relevant`、`known_relevant_set`、`known_set`、`gold_references`、`reference_list`、`references`、`qrels` 等（含对应 `*_path`、嵌套 `input/spec/task` 容器、`materials` 中角色为参考集的 JSON/CSV/TXT）。支持 TREC `qrels` `{qid: {doc_id: rel}}` 与三元组列表（自动只取 `rel >= 1` 相关项并从候选池补全题录、跨查询去重），以及纯 DOI/PMID 文本清单。内联 `reference_set` 优先于 `reference_set_path`。
- **候选记录**：识别 `documents/candidates/corpus/search_results/records` 等（含字符串文件路径与 `*_path`）、Crossref/EuropePMC 响应信封、`queries[].results`/`iterations[].results` 内联记录、`materials` 列表与本地目录有界自动发现（明确跳过 `case.json`、输出目录、`result*.json`、参考集文件，绝不把参考集当候选命中）。候选按 DOI → work_id → 记录 ID 归并作品簇，重复导出留痕不去重计数膨胀。
- **查询与迭代**：识别 `search_history/iterations/queries/search_log` 以及轮次包装 `{round: 2, queries: [...]}` 和 `search_protocol.searches`；合并去重时区分“计划查询无返回明细”与“已执行返回明细”，两次不同返回集的同式运行不会被错误合并。字段缺失时从查询式解析 `[tiab]`、`[ti]`、`title:` 等内联标签，时间窗缺失时解析 `YYYY:YYYY[dp]`、`[YYYY-MM-DD TO YYYY-MM-DD]`、`PY=...`。
- **PDF 与本地文件**：文本型 PDF 自动按 `pymupdf/fitz → pypdf → pdftotext` 顺序抽取并保留页码 `locator.page` 与自动提取首页 DOI；无文本层扫描 PDF 诚实记入 `limits` 和 `权限或接口异常`（`not_checked`），不伪造正文。`materials` 中单个坏 JSON/缺失文件/不支持的二进制只降级为 `limits` 与 `状态说明.权限或接口异常`，不影响其他可用材料完成覆盖；远程 URL 不抓取并记为未核查。

## 3. 命中判定、漏检归因与状态语义

### 3.1 命中判定规则（按顺序，不静默放松）

1. `identifier_exact`：规范化 DOI（去 `https://doi.org/`、小写、去尾标点）、PMID（去 `PMID:`）、显式作品/记录 ID 精确一致。
2. `title_exact_with_corroboration`：规范化题名完全一致（去标签、NFKC、小写、标点归空格；Crossref 多段题名合并），且第一作者姓氏或年份一致、另一个不冲突。
3. `title_approximate_with_corroboration`：题名相似度 ≥ 0.92 且词集合 Jaccard ≥ 0.70，**且题名数字 token 集合完全一致**（防止“30 patients”误配“300 patients”），再有作者或年份佐证且不冲突。
4. `manual_adjudication`：仅采纳有效且目标候选真实存在的人工裁决。
5. 题名像但缺作者与年份佐证 → `awaiting_adjudication`（`covered=false`，不当确定命中也不当确定未命中）。

参考集的撤稿、无全文、访问受限记录**一律保留在分母**并保留标记；同题名的候选记录与参考 DOI 不同但作者年份佐证通过时记为覆盖并另附 `doi_differs` 版本/冲突提示，不静默掩盖。

### 3.2 漏检分类与确定性（`miss_analysis.reasons`）

每篇未确认覆盖参考最多每个 `reason_code` 聚合一条原因，含 `category_zh`、`certainty`、`query_ids`、`fields`、`evidence`（含原文切片）、`action`：

| reason_code | 中文类别 | certainty 性质 |
|---|---|---|
| `record_not_imported_locally` | 本地增量导入未完成/未入库 | 组织方本地导入状态实证（暂存记录确实存在） |
| `returned_id_not_in_local_export` | 查询已返回该标识但本地候选导出缺失 | 声明 `returned_ids` 实证 |
| `time_window_excludes_reference` | 时间窗截断 | 声明字段或内联查询窗实证（`verified_from_declared_protocol`） |
| `reference_source_not_queried` | 来源库未检索 | 声明来源列表实证（只断言未检索该源，不断言该库未收录；附 `queried_in_supplementary`） |
| `result_limit_or_pagination_cutoff` | 结果截断或分页上限 | `result_count` 大于已导出 `returned_ids` 实证 |
| `field_restriction_too_narrow` | 检索字段限制过窄 | 字段仅题名且相关判别词在参考/候选摘要中实证（带摘要切片与 `abstract_origin`） |
| `synonym_or_term_not_covered` | 查询词未覆盖同义表达 | 仅依调用方提供术语表核验（查询分支词未在参考出现而参考含表内同义词） |
| `language_or_spelling_variant_clue` / `query_lacks_reference_title_discriminators` | 拼写/语种差异线索、判别词差异线索 | `lexical_clue_not_sole_cause`（只作线索，不当唯一因果） |
| `record_identifier_or_metadata_anomaly` | 记录标识或元数据异常 | 参考记录缺 DOI/PMID 或格式异常实证 |
| `not_retrieved_in_queried_source` | 已检索来源但未命中（收录或排序原因待查） | 未命中 returned_ids 实证、原因未唯一确定 |
| `match_requires_manual_adjudication` | 命中身份待人工裁决 | 近似候选存在但缺佐证 |
| `not_present_in_supplied_candidate_snapshot` | 当前本地候选快照未包含 | 给定本地快照实证（不等同全球不相关） |

基线未命中但后续记录已追回的参考在矩阵行同时给 `baseline_status` 和 `baseline_miss_analysis`；`miss_classification.baseline_to_supplementary_transition` 给出“基线未覆盖 → 追回 → 残余”的互斥闭合账。显式标记为本地未导入（pending/not_imported/failed 或 `imported: false`）的候选记录**不计入当前本地索引命中**，避免把未入库暂存文件冒充已检出文献；`import_state_summary` 同时给出完成本地导入后可复算的对照覆盖率。

### 3.3 零误报原则与四类发现

覆盖良好时如实通过：`status=clean`，`finding_type_counts` 四项全 0，`missed_references=[]`。以下正常情形**一律不判为缺陷**：
- 参考集或候选中的重复导出被正常合并（写入 `duplicates_merged` / `change_records`，不进缺陷发现）；
- 无全文/撤稿参考保留在分母且已标记；无补充检索且基线已 100% 覆盖（补检净新增 0 是正常结果）；
- 候选相关性标签未完整提供（`candidate_precision=null`，只记 `severity=info` 的 `coverage.precision_not_estimable` 口径说明，不影响状态）。

`findings` 中的实质发现按四类区分（`finding_type` / `finding_type_zh`）：
- `fact_error`（事实错误）：如查询轮次声明 `claimed_marginal_gain`/`reported_marginal_gain` 与按 ref_id 集合差重算的结果不符（补检空转却声称降漏检）、同一 DOI 对应标题严重矛盾的两条记录。补检收益声明字段不被引擎当作真实收益，一律以集合差重算为准。
- `insufficient_evidence`（证据不足）：身份待人工裁决、不可解析跳过记录、筛选标签冲突、契约字段不可推导。其中前三类引擎无法替代的事项会把 `status` 置为 `review`。
- `norm_issue`（规范问题）：有残余漏检且与时间窗/字段限制/未检索来源/分页截断/术语表同义词缺失有实证关联，或查询式存在括号不配对、布尔算符相邻等确定性语法问题。`coverage.protocol_window_or_field_limits_miss` 为聚合发现，定位到具体 reason 与查询 ID。
- `suggestion`（建议）：如确认零新增补检轮次的停止/换策略建议（`severity=low`，不改变 `status`）。

`checklist_coverage` 逐项映射 `case.json` 声明的检查项/问题（宽容匹配 `review_facets/facets/check_items/checks/questions/tasks/requirements` 等及嵌套 `task/spec/input`）与 `task.md` 任务条目，字段 `text` 保留**题面原词**，`status` 取 `pass/problem/pending/not_checked`（中文 `status_zh`：通过/问题/待复核/未检查）：
- `pass`：已核查并给出有证据的结论（若是“列出漏检”类执行项且已全列全归因，结论摘要里如实写明漏检篇数）。
- `problem`：该检查项查实检索协议/数据/声明问题，或明确询问“是否存在漏检”且确有未命中。
- `pending`：需人工身份或标签裁决（如 `awaiting_adjudication`）。
- `not_checked`：要求全球覆盖、实时远程库或全球新颖性核查等超出本地快照边界的项（明确不伪造远程结论）。
若案例未声明检查项，自动用参考集构建、覆盖测量、漏检分类、补检、查询字段/窗口/来源、闭环复核 6 个核心检查面填充。

## 4. 指标口径与 `output_contract` 优先级

| 指标 | 口径 |
|---|---|
| `known_set_recall` | `covered / reference_total_after_internal_dedup`；`missed_references` 指标计数 = `unmatched + awaiting_adjudication`（与独立核验一致） |
| `candidate_precision` | 仅当 `candidate_labels_complete:true` 或全部候选作品有显式相关性标签时计算：判相关唯一候选作品数 / 判定候选作品数；标签不全留 `null` |
| `absolute_coverage` | 永远 `null`（本地快照不知道相关文献总体，不做 capture-recapture 或全球分母臆测） |
| `marginal_gain` | `after_covered - before_covered` 的 ref_id 集合差长度；补充查询轮与非查询链接的本地补充记录分开列贡献，各轮收益之和恒等于总增益 |

契约字段优先级为 **引擎计算值 > 别名/启发式映射（覆盖常见中英文契约名与嵌套 `fields` 要求）> case 自带非大字段值 > `null + limits + contract_field_missing`**。`case_id` 原样取自 `case.json`（缺失时回退嵌套容器），`output_contract` 原样回显；`status` 永不被 case 占位字符串冒充。

## 5. 方法与参考（按需读，主路径不必打开）

- `references/fields-and-rules.md`：输入键别名、证据切片定位结构、契约别名清单、漏检分类与严重度细则。
- `references/methodology.md`：PRISMA-S 检索报告透明性域与 BEIR qrels/run 分工的借鉴边界、PRESS 式确定性语法自查说明、停止规则与不做事项。
- 最小合成示例（均为 **EXAMPLE ONLY** 虚构 DOI，不是正式案例或答案；输出目录请放临时目录）：
  - `examples/case.json`（原示例，2/4 → 3/4，exit 0，`clean`，召回 0.75，边际增益 1）：
    `python -B -X utf8 scripts/coverage_cli.py --case examples/case.json --out /tmp/p55_ex1`
  - `examples/well_covered_clean_case.json`（良好覆盖零误报示例，4 个唯一参考作品含 1 条重复合并、撤稿与无全文记录全保留并命中，exit 0，`clean`，召回 1.0，实质发现 0 条）：
    `python -B -X utf8 scripts/coverage_cli.py --case examples/well_covered_clean_case.json --out /tmp/p55_ex2`
  - `examples/planted_omissions_case.json`（植入时间窗/字段/来源/分页/同义漏检、确认零新增补检与夸大增益声明，exit 3，`review` 因有 1 条待身份裁决；4 类实质发现各 ≥1，算术复核通过）：
    `python -B -X utf8 scripts/coverage_cli.py --case examples/planted_omissions_case.json --out /tmp/p55_ex3`

## 6. Requirements 与降级说明

- 主引擎只用 Python 3.9+ 标准库，可脱离网络独立运行（已测禁用 socket 后结果不变）。
- PDF 文本抽取按 `pymupdf/fitz` → `pypdf` → `pdftotext`（命令行工具）顺序惰性尝试，全部缺失或扫描件无文本层时记 `pdf_no_text_layer` 进 `limits` 并标记 `not_checked`，不抛栈、不编造内容；也可先用环境 OCR 工具把文本写成 TXT 后通过 `materials` 或 `documents_path` 重跑。

## 7. Optional：作者自测（仅开发复验用；评测运行时禁止执行本节）

本节不是运行时工作流的一步，评测 Agent 请勿运行（节省请求与时间预算）。从包根执行，全部测试使用系统临时目录与 `EXAMPLE ONLY` 合成数据，不写包目录、不生成 `__pycache__`：

```bash
python -B scripts/bench_coverage.py           # 原通用布尔回归：8/8
python -B scripts/bench_coverage_analysis.py  # 原专项回归：12/12
python -B scripts/probe_coverage.py           # 原敌意/契约/幂等探针：15/15
python -B scripts/bench_coverage_push85.py    # 新增零误报/漏检/导入状态/契约等：33/33
python -B scripts/probe_coverage_push85.py    # 新增畸形/防伪造/降级探针：20/20
```

独立复核已生成结果（主流程已自动执行同一核验并写入 `arithmetic_recompute`，这里仅作人工单独抽查入口）：

```bash
python -B /skills/weekly-skill/scripts/verify_coverage.py --result /app/output/result.json
```

该复核验证分子分母、矩阵闭合、补检前后差集与轮次增益求和，不证明来源材料本身的科学相关性判断正确；判断依据仍以原文切片与查询记录为准。
