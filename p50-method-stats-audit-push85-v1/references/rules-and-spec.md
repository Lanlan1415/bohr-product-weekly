# 规则索引、审查判断格式（review.jsonl）与输出字段说明

本文件是按需查阅的完整接口参考。运行时快速路径（3 步）见根目录 `SKILL.md`；计算与近似容差细节、异常处置表见 `references/method-and-limits.md`。

## 一、缺陷类型、严重度与证据门槛

### 四种类型化发现（题面原词）

| finding_type | finding_type_zh（输出原词） | 定义 | 典型严重度 |
|-|-|-|-|
| `factual_error` | 事实错误 | 可由原文与数学/统计重算或原文内部矛盾证明的错误：p 与检验统计量/CI 不相容、均值/SD/n 抄错导致复算超出舍入容差、缺失人数账目矛盾、引用编号指向不存在的条目 | high（reviewer_typed 或重算矛盾）；严重度须与证据强度相称 |
| `insufficient_evidence` | 证据不足 | 论断超出证据或设计可支持的范围：观察性设计强因果措辞、把非显著当作等效证明、相关当因果、外推过度、混杂未控制却下确证结论 | medium–high |
| `norm_issue` | 规范问题 | 报告规范/完整性问题：确证族未声明多重比较校正方法、缺精确 p 或 CI、声明缺失等 | 自动上限 medium；缺失类标 `reporting_gap: true`（`defect_class="reporting_gap"`） |
| `suggestion` | 建议 | 可选改进意见，不影响主要结论成立性 | 自动限定为 low |

严重度输入别名：`high/medium/low`、`高/中/低`、`critical→high`、`major→high`、`minor→low`。类型别名接受英文 id 或中文原词（`事实错误`、`证据不足`、`规范问题`、`建议`）。

### 证据门槛（硬约束，代码强制）

1. 调用方（评测 Agent）通过 review overlay 提交的 `finding`：
   - 附了 `quote` 但 `quote` 在稿件提取文本中找不到 → **不进入 `findings`**，自动转入 `evidence_and_boundaries.pending_review_items`（待复核），并在 `limits` 写明行号。
   - `type`/`finding_type` 为 `factual_error` 但没有可核验 `quote` → 同样转入待复核，不凭空判作者事实错误。
   - 缺失型/声明缺失型发现（`norm_issue` 或 `insufficient_evidence`）不要求原句引文，但应给出查过的范围（`locator` 或 `basis`），措辞只说“未报告/未见声明”，不说“未做”。
2. 自动文本扫描的断言（不经模型表态也直接成为发现）**限定为两类严格数学矛盾规则**：`msv.test_statistic_p_inconsistent` 与 `msv.p_ci_decision_conflict`（共享同名 v2 规则 id）。
   - `msv.test_statistic_p_inconsistent`：同一逻辑句（跨行自动合并）里按明确标记提取到恰好 1 个可识别检验统计量（`t(df)=`、`t=`/`t：`/`t为`、`Welch t`、`Student t`、`校正 t` 等，不靠整句裸数字计数；以及 `F(df1,df2)`、`χ²(df)`、`z`、`r(df)`）与恰好 1 个未标注 adjusted/校正的 p（支持 `P`/`p`/`P值`/`P value`/`=`/`：`/`为` 与全角符号，NFKC 归一），且 df 可直接在 `t(df)` 或同句显式 df 声明（`df =`、`df=`、`df `、`df：`、`自由度`/`自由度为`/`degrees of freedom`）中唯一解析；报告的检验统计量舍入区间对应的双侧 p 区间**和单侧 p 区间**均与 p 舍入区间不相交才断言（high、事实错误）。若同句缺 df 但邻近 df 声明不能唯一归属，只跳过不判错；只有多统计量/多 p 且按位置互配也不相交时，进 `ambiguous_pairing_stat_p` 候选而不自动断言。
   - `msv.p_ci_decision_conflict`（自动断言门槛）：同句**唯一** CI 区间（支持 `95% CI`、`95%CI`、`置信区间 95%`、`置信区间（95%）`、`95%置信区间`、带上下文置信水平的裸 `CI` 等标签，以及 `至/到/to/~`、逗号、`[]`、`()`、负号与破折号组合分隔）与**唯一**未校正原始 p 且为等号（`=`/`：`/`为`/`是`，排除 `<` 不等式）；端点按各自报告舍入半单位外扩后排除/包含原假设值的判断与 p 舍入区间相对 α 的显著性判断**均明确（不跨边界）**且相反；原假设值由比值/差值词或“对 0 与 1 排除关系一致”唯一确定；全文显式声明了与该 CI 置信水平对应的 α（差值 ≤1e-6）且全文非纯单侧口径。任一条件不满足但有冲突迹象（如 `<` p、α 不符、单侧口径、端点舍入触界、多 CI/多 p 配对歧义）→ 生成 `p_ci_decision_conflict` **候选待复核**（写明冲突理由与未自动判错原因），绝不 0 候选漏掉，也不自动判 high。区间端点因空格+单连字符与负号混淆无法唯一解析时生成 `ci_parse_unresolved` 低优先级候选（不猜端点）。
   - 其余所有信号（单侧检验 p 吻合、`p = 0.000`、百分比与分母可能不配对、引用编号与交叉引用未匹配、未检索到伦理/知情同意/数据/基金/利益冲突声明）一律只进入候选待复核（`C01` 等编号），绝不自动成为稿件缺陷。
   - `test_without_df` 严格限权：凡句内或前后约 260 字符相邻窗口内出现 `df`/`自由度`/`degrees of freedom` 字样（哪怕后面跟的是“见附表”或未能解析的写法），**一律不生成 `test_without_df` 候选**。只有句内、显式 df 声明和邻近窗口都没有任何 df 线索时才给出低优先级报告完整性候选（`severity="low"`，明确标注非方法错误）；即使审查者后续 `confirm` 而未另指定严重度，也只产生 `low` 发现，绝不 `blocked`。
3. 引用核验方式（`textscan.Text.verify`）：NFKC 归一化、统一连字符/破折号/弯直引号/不换行空格、合并行尾断词连字符、忽略标点和大小写后逐字子串匹配。因此 PDF 换行、页内折行不会导致真引文误判为伪造；但改写句意或凭空捏造仍无法通过核验。

## 二、review overlay 完整格式（review.jsonl 或 JSON 数组）

默认读取位置（按优先级）：`--review` 指定路径 → `<work>/review.jsonl` → `<work>/review.json` → `/app/work/review.jsonl`（仅当 `<work>` 不是 `/app/work` 且 `/app/work` 存在时）→ `/app/work/review.json` → `<out>/review.jsonl` → `<out>/review.json`（找到第一个存在的文件即读取）。
支持三种写法：
1. JSON Lines：每行一个 JSON 对象，可含空行、`#` 或 `//` 开头注释行；UTF-8 BOM 与 CRLF 自动处理。
2. JSON 数组：`[{"kind": ...}, ...]`（扩展名 `.json` 或 `.jsonl` 均可，按首字符识别）。
3. 单个 JSON 对象：`{"records": [...]}` 或按类分组 `{"findings": [...], "facets": [...], "checks": [...]}` 或单条无 `kind` 的对象（按字段推断 `kind`）。

容错：单行 JSON 语法错误只跳过该行并在 `limits` 记行号；未知 `kind` 同样跳过记行号，不影响其他行。常见字段别名自动识别：`source_quote→quote`、`source_locator`/`location`（字符串或 dict）→`locator`，无 `kind` 时含 `mean1/mean2` 推断为 `check`，含 `finding` 推断为 `finding`，含 `facet`+`status` 推断为 `facet` 等。

### 各 `kind` 字段表

| kind | 必填/核心字段 | 可选字段与行为 |
|-|-|-|
| `facet` | `facet`（11 个标准 id/中英文名、案例声明的检查项原文或 item id）或 `item_id`；`status`（`pass`/`issue`/`pending`/`not_applicable`/`not_checked`，亦接受中文通过/问题/待复核/不适用/未检查） | `note`/`rationale`/`reason`（依据说明；`pass` 或 `not_applicable` 若无 note/checked 也无已核验 quote 会诚实记为 `not_checked`）、`quote`（须原文存在）、`checked`（字符串数组：查过的具体点列表） |
| `candidate` | `id`（扫描候选编号 `C01`，写 `C1` 也可识别）与 `verdict` | `verdict` 确认类：`confirm`/`confirmed`/`issue`/`yes`/`成立`/`确认`；排除类：`dismiss`/`pass`/`ok`/`false_positive`/`排除`/`不成立`。确认时可加 `type`、`severity`、`finding`、`basis`、`suggestion` 覆盖默认。排除项记入 `evidence_and_boundaries.dismissed_candidates` 留痕。未提及候选保持待复核。 |
| `finding` | `finding`（或 `message`/`issue`）、`facet` 或 `facets`（或 `dimension`；都不给时按措辞推断并在 limits 说明） | `type`/`finding_type`（四类）、`severity`、`quote`/`source_quote`、`locator`/`source_locator`、`basis`、`suggestion`、`review_facets`（六类审查面 id）、`item_id`（关联案例声明条目）。经 `prepare_typed` 证据核验后进入 `findings`/`audit_report`，带 `id`（`S001` 起）、`location`（含 `section`、`line`、`quote`、`quote_verified: true` 及 `file`） |
| `check` | 默认 `type: "welch_t"`（有 `mean1` 时）；`type` 也可为 `independent_t`/`student_t`（Student 或 `equal_var: true` 用合并方差） | 摘要统计量：`mean1, sd1, n1, mean2, sd2, n2`（必须 `ddof=1` 样本 SD、整数 n>1），可选 `alternative`（`two-sided/greater/larger/less/smaller`）、`confidence`（默认 0.95）、`alpha`、`reported_p`、`reported_p_operator`（`< <= = >= >`）、`reported_statistic`、`reported_df`、`reported_ci: [lo, hi]`、`reported_effect_size`、`effect_type`（`cohens_d` 默认或 `hedges_g`）、`null_value`（原假设值，默认 0）。`type: "power"` → 转入 `power_analyses`；`type: "grim"/"debit"/"integer_consistency"` → `integer_checks`；`type` 为 `levene/normality/regression/correlation` 等 → `diagnostics` |
| `family` | `comparisons: [{"p": ..., "reported_adjusted_p": ...(可选), "name": ...(可选)}]` | `method`/`correction`（`bonferroni`/`holm`/`bh`/`by`，缺省按 `bh` 仅作 hypothetical 重算并在 `calculation_basis` 注明不归因于作者）、`confirmatory`（布尔；只有明确为 `true`、未声明方法且比较数>1 才产生 `msv.multiplicity_unaddressed` medium 报告缺口） |
| `field` | 单个研究标量字段 | 白名单键：`design, research_question_type, question_type, model, model_type, outcome_type, sample_size, sample_size_basis, recruited_n, analysed_n, attrition_handling, randomisation, randomization, blinding, controls, inferential, conclusion, causal_claim, computational_study, review_complete, manuscript_version, reviewer_note, source_scope, legacy_sections, multiple_comparisons, p_values_reported, confidence_intervals` |
| `contract` | `key`（须在 `output_contract` 键中）、`value` | 直接写入 `result[key]`；只在值非 null 时清除对应未推导提示 |
| `pending` | `item` 或 `reason` | `facet`、`quote`、`locator`；进入 `pending_review_items`（`kind="reviewer_pending"`） |
| `variable` | `name`、`role`、`type` 等 | `definition`、`quote`；汇总进 `evidence_and_boundaries.variables` 并核验 `quote_verified`；若变量含 `role="outcome"` 且 `type` 非空而 `outcome_type` 未给，自动补 `outcome_type` 供模型匹配核对 |
| `independence` | `allocation_unit`、`analysis_unit`（或 `experimental_unit`/`statistical_unit`） | `model`、`accounts_for_clustering`、`n_observations`、`n_independent_units`、`treats_observations_as_independent`；分配/分析单位不同且模型未处理聚类 → high；实算每独立单位观测数 |
| `missing_data` | `expected_n`/`observed_n` 或 `missing_count` | `handling`、`mechanism_or_assumption`；账目矛盾 `msv.missing_count_inconsistent` high；未说明处理/机制为 medium `reporting_gap` |
| `outliers` | `detected`/`removed` | `prespecified`、`handling`、`sensitivity_analysis`；仅当 `removed is True` 且 `prespecified is False` 且无敏感性说明才判 high `data_driven_outlier_exclusion` |
| `reproducibility` | `data_version` 等 | `code_used`、`code_version`、`randomness_used`、`seed`、`analysis_command`、`reported_values: [{name, reported, recomputed, tolerance}]` |
| `p_statement` | `claim` 或 `interpretation` | `p_value`/`p`、`alpha`（默认 0.05）、`effect_size`、`significant`、`significant_vs_nonsignificant_comparison`；触发 p 解释类规则 |
| `diagnostic` / `sensitivity` | 见下 | `diagnostic` 透传 v2 `diagnostics` 项（`type` 为 `levene/normality/regression/correlation`）；`sensitivity` 的 `result`/`text`/`name` 追加到 `sensitivity_analyses` |

### 十四面内部维度和标准检查面、审查面的关系

- 五个方法检查面（题面“实际效果”明确点名的五个）：`research_design`（研究设计）、`variable_definition`（变量定义）、`statistical_method`（统计方法）、`sample_size_power`（样本量与检验效能）、`result_reporting`（结果报告）。
- 六类审查面（题面“结果完整性”点名）：`fact_check`（事实核验）、`citation_support`（引用支持）、`method_design`（方法设计）、`statistical_reporting`（统计报告）、`argument_chain`（论证链）、`academic_norms`（学术规范）。
- 引擎内部 14 个 `method_dimensions`：design_question_match, independent_units, randomization_blinding, sample_size_power, missing_data, outliers, distributions_variance, model_choice, multiplicity, effect_size_ci, p_value_interpretation, correlation_causation, sensitivity_robustness, reproducibility。`method_dimensions` 完整保留（含 `input_status`、`applicability`、`applicability_rationale`、`status`、`finding_ids`、`applicable_reporting_standard`）。

## 三、`statsrun` v2 规则索引（原 40 条全部保留，另增 2 条数值规则与 1 条审查者类型化发现通用 id，表列 43 行）

所有报告缺口类 `finding` 都带 `defect_class="reporting_gap"` 与 `reporting_gap: true`。在快速路径（`fastpath_mode`）下，总体 `status` 只由稿件发现的严重度决定（high→blocked、medium→review、其余→clean；原稿不可读→undetermined），审查过程备注不污染稿件 `severity_counts`。

| rule | severity / defect_class | 触发条件与收窄后的边界 |
|-|-|-|
| `msv.design_question_mismatch` | high / method_defect | 明确研究问题类型与声明设计不匹配（causal_effect 允许观察性/队列等设计，不因观察性设计本身报错；diagnostic_accuracy 配纯 RCT 等仍报） |
| `msv.pseudoreplication_independence_conflict` | high / method_defect | 分配/实验单位与分析单位不同且模型未含混合/聚类/GEE/配对等处理 |
| `msv.pseudoreplication_count_confirmed` | high / method_defect | n_observations/n_independent_units > 1 且明确按独立行分析、无依赖处理 |
| `msv.independent_unit_count_impossible` | high / numeric_inconsistency | 独立单位数 > 总观测数 |
| `msv.model_outcome_mismatch` | high / method_defect | 声明模型与结局类型不相容（linear 允许 continuous/ordinal；logistic 允许 binary/categorical；cox 允许 time_to_event/survival；模糊的 `categorical` 对 linear 不直接判冲突） |
| `msv.reported_p_recompute_mismatch` | high / numeric_inconsistency | 重算 p 超出报告位数舍入 + 输入舍入传播区间容差（含不等式方向） |
| `msv.reported_statistic_recompute_mismatch` | high / numeric_inconsistency | 检验统计量超出上述区间；支持组顺序符号约定豁免（t/CI/d 全部仅差符号时判组顺序约定并记 note） |
| `msv.reported_df_recompute_mismatch` | high / numeric_inconsistency | df 超出报告位数半单位与容差（整数 df=60 对 Satterthwaite 59.61 属正常舍入） |
| `msv.reported_ci_recompute_mismatch` | high / numeric_inconsistency | CI 两端点超出各自报告舍入与输入传播区间（支持整体组顺序符号约定） |
| `msv.reported_effect_recompute_mismatch` | high / numeric_inconsistency | Cohen d / Hedges g 超出报告舍入与输入传播区间 |
| `msv.p_ci_decision_conflict` | high / numeric_inconsistency | 两路来源共用同一规则 id：①显式 `check` 同时给 `reported_p` 与 `reported_ci` 且 alpha 与 CI 水平一致、双侧（p 跨 α 或 CI 端点触 null 舍入边界豁免）；②全文扫描严格自动判定（同句唯一 CI+唯一等号原始 p、舍入后区间决策明确相反、全文 α 声明与 CI 水平一致且非纯单侧），其余冲突迹象进同名候选待复核而不自动判 high |
| `msv.power_recompute_mismatch` | high / numeric_inconsistency | 报告功效与正态近似和精确 noncentral-t 重算都相差超过舍入容差和近似余量（默认 0.02；显式声明 `approximation="normal"` 且给紧 `power_tolerance` 时按该口径严判） |
| `msv.adjusted_p_recompute_mismatch` | high / numeric_inconsistency | 报告调整 p 超出原始 p 逐分量舍入传播区间（Bonferroni/Holm/BH/BY 单调性给出区间上下界）与报告调整 p 自身舍入 |
| `msv.regression_coefficient_recompute_mismatch` | high / numeric_inconsistency | 声明 `reported_coefficients` 与按列顺序 OLS 重算差超容差 |
| `msv.diagnostic_p_recompute_mismatch` | high / numeric_inconsistency | 声明的 BP/RESET p 与同输入诊断重算不符 |
| `msv.missing_count_inconsistent` | high / numeric_inconsistency | `missing_count` 与 `expected_n - observed_n` 不一致或为负 |
| `msv.data_driven_outlier_exclusion` | high / method_defect | 明确 `removed=True`、`prespecified=False` 且无敏感性分析说明 |
| `msv.correlation_causal_overreach` | high / method_defect | 声明 observational/correlational/cross_sectional 设计与明确因果词（causes/caused/drives/leads to/proves/导致/证明/引起）的 `conclusion` 同现 |
| `msv.p_probability_of_null_misread` | high / interpretation_error | p 被表述为原假设为真的后验概率 |
| `msv.nonsignificant_as_no_effect` | high / interpretation_error | `p >= alpha` 被当作无效/等效证明 |
| `msv.significance_difference_without_direct_test` | high / interpretation_error | 明确以“一个显著一个不显著”代替直接差异检验 |
| `msv.significance_equated_with_importance` | medium / interpretation_error | 只凭显著称重大/临床重要且无效应量 |
| `msv.effect_size_missing_for_claim` | medium / reporting_gap | `significant=True` 的 `p_statement` 无效应估计字段 |
| `msv.multiplicity_unaddressed` | medium / reporting_gap | `confirmatory=True` 的多比较族未声明校正方法 |
| `msv.missing_handling_missing` | medium / reporting_gap | 有缺失计数但无 `handling` |
| `msv.missing_assumption_unreported` | medium / reporting_gap | 给了缺失处理名但无机制/假设说明 |
| `msv.outlier_handling_missing` | medium / reporting_gap | `detected=True` 但无处理说明 |
| `msv.sensitivity_analysis_missing` | medium / reporting_gap | 非 fastpath 显式 spec 模式按原触发器；fastpath 下仅在显式传空 `sensitivity_analyses: []` 时判 |
| `msv.reanalysis_fields_missing` | medium / reporting_gap | 声明重算/代码/随机种子场景下缺对应版本、命令或种子 |
| `msv.reanalysis_value_mismatch` | high / numeric_inconsistency | `reproducibility.reported_values` 已声明 reported/recomputed/tolerance 且超容差 |
| `msv.equal_variance_assumption_signal` | medium / diagnostic_signal | 显式 `model_requires_equal_variance=True` 且 Levene p<alpha |
| `msv.residual_normality_signal` | medium / diagnostic_signal | 显式 `model_assumes_normality=True` 且 JB p<alpha |
| `msv.model_specification_signal` | medium / diagnostic_signal | 显式运行 OLS `regression` 诊断且 RESET p<alpha（诊断提示，不是唯一正确模型证明） |
| `msv.heteroskedasticity_signal` | medium / diagnostic_signal | 显式运行 OLS `regression` 诊断且 BP F p<alpha |
| `msv.collinearity_signal` | medium / diagnostic_signal | 调用方显式给 `vif_threshold` 且某列 VIF 超阈 |
| `msv.integer_consistency_violation`（新增） | 默认 medium（可用 `severity` 指定）/ numeric_inconsistency | 显式 `integer_checks`（GRIM/DEBIT）：`value*n/granularity` 在报告位数舍入区间内无整数解（只做显式检查，不在全文自动猜测配对 n 后强判） |
| `msv.test_statistic_p_inconsistent`（新增） | high / numeric_inconsistency（fact 类型） | 自动扫描同句唯一明确标记 t/F/chi2/z 统计量、可解析 df（括号内或同句 `df`/自由度 声明）与原始 p，双侧与单侧舍入区间均与报告 p 区间不相交；`basis` 写明区间、重算 p 与 df 来源 |
| `msv.reviewer_typed_finding`（review overlay 通用） | 按核验后 severity / 按 finding_type 映射 defect_class | 通过原文引文核验与证据门槛的模型审查发现，`finding_type` 为四类原词之一 |
| `msv.reviewer_substantiated_issue` | 给定 severity / 指定 defect_class | 显式 spec 的 `review_findings[]`（非 fastpath 模式）带 source_locator 或合规 reporting_gap |
| `msv.evidence_not_in_source` | high / review_evidence_error（`scope="review_process"`） | 非 fastpath 显式 spec 中 `source_quote` 不在原稿；fastpath 下改为容忍核验+移除/待复核，不产生该误报 |
| `msv.reviewer_issue_unverified` | high / review_evidence_error（`scope="review_process"`） | 非 fastpath 显式 spec 中 `review_findings` 无来源定位；fastpath 下走 `prepare_typed` 待复核路径 |
| `msv.legacy_audit_failed` | high / execution_failure（`scope="review_process"`） | 显式请求的旧 pass 执行抛错 |
| `msv.input_not_readable` | 不作为稿件 finding 写入（id 仅保留在规则说明中） | 原稿不可读且无可审结构化输入时进入 refusal（`status="undetermined"`）：`findings`/`audit_report` 为空数组、`finding_ids` 为空，原因写入 `limits`、`boundaries.execution_failures` 与 `boundaries.materials_missing`，并放一条 `severity="low"` 的 `pending_review_items` 项；顶层与 `summary` 的 `severity_counts.high` 均为 0、`most_severe` 为 null |

## 四、旧版 `sections.py` / `secrun.py` 规则与 spec 字段（完整保留）

旧入口 `scripts/secrun.py` 与 `scripts/sections.py` 供需要手工/半手工结构化 spec 的用户使用。`statsrun.py --case` 快速路径默认 `legacy_sections: []`（不自动运行 `method_stats`/`results_discussion`/`reproduce`），原因见下节。

### 为什么自动全文模式默认不启用旧模板 pass（但旧入口原样保留）

旧 `method_stats` 与 `results_discussion` 的输入假设是“作者已经把图数据、比较强度、局限层级、变量角色等整理成结构化数组”。真实全文 PDF 没有这些数组：
- 直接把全文 `results_text`/`discussion_text` 喂给旧 `results_discussion` 而不填 `limitations[]`，会报 high `rd.limitations_missing`（哪怕正文 Discussion 写了局限性）；没填 `figures[].values` 之外的结构会把效应量、CI 端点当成“不在图里的数”；讨论句含 “consistent/show/提示/一致” 而无 `[key]` 字面标记会被 `rd.discussion_uncited` 误判。
- 因此快速路径默认关闭旧模板自动触发（v2 数值复算 + `textscan` 精确断言 + 引文核验的模型判断足以覆盖且不误伤）。如案例本身明确需要旧模板输出，可加 `--legacy` 或显式 `"legacy_sections": ["method_stats"]`（会按旧规则运行，结果一并进入 `audit_report`）。`--spec` 与 `scripts/secrun.py` 保持原默认行为，原有 bench 未删改断言。

### `results_discussion` 的两处安全收窄（旧 bench 54/54 原断言全过，无需改断言）

1. `rd.value_not_in_figures`（high）：原规则已豁免 `_STAT_EXPR` 内数值，但漏了 `p = .03`（小数点前无 0）、小数自由度 `t(59.6)`、`95% CI [lo, hi]`（`95%` 在 CI 前面导致原 `\bCI\d*%?` 匹配失败）、`95% CI lo to hi` 无括号形式、`d = / g = / beta = / β = / η² =` 效应量、`F(df1, df2)` 带 p 形式。本包仅在 `results_discussion` 内部新增 `_RESULT_STAT_EXPR`（不动 `qa`/`paper_draft`/`dissemination` 共用的 `_stat_values`）豁免上述统计量与 CI 紧邻点估计；并新增 `_in_fig_values`：除原字符串包含外，允许图值在报告位数舍入后与正文数值相等（例如正文 `0.42` 对图数据 `0.418`）；表/图/章节交叉引用编号（`Table 1` 的 `1`）不算待核对测量值。**真正**的带单位测量值（如正文 `87 mg/L` 而图数据只有 `12.5`）仍然报 `rd.value_not_in_figures`（有测试验证）。
2. `rd.unitless_number`（medium）：同样使用 `_result_stat_values` 豁免统计量、CI 端点、效应量与交叉引用编号；真正无单位无语境的测量数字（如旧 bench 的 `"We observed 7 samples with no change."` 中的 7）**仍然报**（旧 `bench_sections.py` 的 `rd_unitless` 原断言原样通过）。

### 旧 `method_stats` spec 字段与消费者（`secrun.py --section method_stats`）

| 字段 | 消费者规则 |
|-|-|
| `design` | 设计类型（experimental / observational / rct / single_arm 等）；COMPARATIVE 集合（experimental/quasi_experimental/rct/randomised/randomized/controlled_trial 及中文随机对照等）门控对照/随机化/盲法检查 |
| `controls`, `randomisation`, `blinding` | 对照、分配方式、盲法声明（比较型 `design` 下缺 controls→high control_missing；缺 randomisation→medium；`blinding` 键缺席→medium） |
| `endpoints[]` | `{name, primary, timepoint}`——列了终点无 `primary: true` 报 medium |
| `variables[]` | `{name, role, type, definition, missing_handling, cutpoint, cutpoint_basis}`——`role` 属 exposure/outcome/covariate/grouping/mediator/moderator；`type` 属 continuous/categorical/binary/count/time_to_event/ordinal |
| `model`, `inferential` | `inferential: true` 且 model 空→high model_unstated；模型与 outcome 变量类型按 MODEL_OUTCOME 核对 |
| `comparisons[]` | 条数 ≥3 且未声明 `multiple_comparisons`→medium reporting_gap |
| `p_values_reported`, `confidence_intervals` | `p_values_reported is True` 且 `confidence_intervals` 空→medium ci_missing reporting_gap |
| `sample_size`, `sample_size_basis` | 无 sample_size 且全 JSON 无 `n = 数字`→high reporting_gap；有 n 无 basis→medium |
| `recruited_n`, `analysed_n`, `attrition_handling` | recruited>analysed 且无 attrition_handling→medium reporting_gap |

### 旧 `results_discussion` spec 字段

| 字段 | 消费者 |
|-|-|
| `design` | `observational`/`correlational` 门控 `rd.causal_overreach`（讨论含 CAUSAL_WORDS） |
| `results_text`, `discussion_text` | 两半文本非空检查（缺→high）及分句规则 |
| `figures[]` | `{id, values, has_errorbar, errorbar}`——has_errorbar=True 且 errorbar 空→high |
| `comparisons[]` | `{name, significant, strength}`——`significant` 为 None→high comparison_no_verdict；True 且无 p/t/ANOVA 等标记→high statistic_missing；False 而同名句含升高/降低词→high non_significant_claimed_as_effect；False 未在讨论出现→high negative_result_omitted |
| `literature[]` | `{key, agrees, finding}`——`agrees=False` 未在讨论回应→high |
| `limitations[]` | `{level, text}`——空→high limitations_missing；level 属 method/sample/measurement/statistics，覆盖少于 2 级→medium limitation_level_narrow |

### 旧 `reproduce` spec 字段（checklist 内或顶层兼容）

- `commit`, `data_version`, `commands`：仓库版本、数据版本、可重复命令（缺→high）。
- `materials[]`：`{name, source, version, state, kind, license}`——kind 为 code/repository/weights/model 需 license；state 为 present/missing/partial。
- `environment`：`{dependencies, hardware, seed}` 与 `dependencies_detail[]`（`{paper_version, actual_version, conflict}`，版本冲突未标 conflict 报 high）。
- `parameters[]`：`{name, source, locator, justification}`——`source` 为 paper/code/assumed；paper/code 需 locator，assumed 需 justification。
- `run`：`{logs, exit_status}`。
- `results`：`{tolerance, comparison_basis, statistic, metrics[]}`，metric 为 `{name, paper, reproduced, within_tolerance, delta_class, explanation}`（delta_class 为 numeric_noise/methodological）。
- `verdict`, `verdict_basis`：三级 `reproducible / partially_reproducible / not_reproducible` 及依据；六阶段 checklist `stages` 闭环按原规则检查。

### 旧规则完整 ID 与严重度对照

- `method_stats`（19）：`msa.no_study`(high)、`msa.design_unstated`(high, gap)、`msa.control_missing`(high)、`msa.randomisation_unstated`(medium, gap)、`msa.blinding_unstated`(medium, gap)、`msa.endpoint_not_primary`(medium)、`msa.variable_undefined`(medium, gap)、`msa.variable_role_missing`(medium, gap)、`msa.variable_type_missing`(medium, gap)、`msa.variable_type_unknown`(low)、`msa.cutpoint_unjustified`(medium, gap)、`msa.missing_handling_undeclared`(medium, gap)、`msa.model_unstated`(high)、`msa.model_type_mismatch`(high)、`msa.multiple_comparisons_unaddressed`(medium, gap)、`msa.ci_missing`(medium, gap)、`msa.sample_size_missing`(high, gap)、`msa.sample_size_basis_missing`(medium, gap)、`msa.attrition_unaccounted`(medium, gap)。
- `results_discussion`（19）：`rd.results_missing`(high)、`rd.discussion_missing`(high)、`rd.value_not_in_figures`(high)、`rd.errorbar_meaning_undeclared`(high)、`rd.comparison_no_verdict`(high)、`rd.statistic_missing`(high)、`rd.non_significant_claimed_as_effect`(high)、`rd.interpretation_in_results`(high)、`rd.mechanism_as_fact`(high)、`rd.discussion_uncited`(high)、`rd.causal_overreach`(high)、`rd.negative_result_omitted`(high)、`rd.conflicting_literature_ignored`(high)、`rd.limitations_missing`(high)、`rd.limitation_vague`(medium)、`rd.limitation_level_unknown`(low)、`rd.limitation_level_narrow`(medium)、`rd.unitless_number`(medium)、`rd.overclaim`(medium)。
- `reproduce`（25）：`repro.stage_missing`(high)、`repro.stage_unknown`(low)、`repro.no_stages`(medium)、`repro.no_commit`(high)、`repro.no_data_version`(high)、`repro.no_command`(high)、`repro.material_without_source`(high)、`repro.material_without_version`(medium)、`repro.material_state_undeclared`(medium)、`repro.material_no_license`(medium)、`repro.environment_incomplete`(medium)、`repro.env_conflict_unflagged`(high)、`repro.parameter_source_undeclared`(high)、`repro.assumed_without_justification`(high)、`repro.parameter_no_locator`(medium)、`repro.no_tolerance`(high)、`repro.no_comparison_basis`(medium)、`repro.no_statistic`(low)、`repro.metric_no_verdict`(high)、`repro.difference_unclassified`(high)、`repro.difference_unexplained`(medium)、`repro.verdict_unclassified`(high)、`repro.verdict_without_basis`(high)、`repro.no_logs`(medium)、`repro.no_exit_status`(medium)。
- 旧 `secrun.py` 拒绝运行：`audit.no_section`（exit 5，写 `status: "undetermined"` 的 `result.json`：spec 缺失/不可读/非对象、未声明 section 或 section 未知）。

## 五、`result.json` 字段与输出契约映射

顶层顺序固定把 `summary`、`case_id`、`status`、`overall_assessment` 和全部 `output_contract` 键放在最前，其后依次为 `audit_report`、`evidence_and_boundaries`、`result_status`、`facet_coverage`、`checklist_coverage`、`method_dimensions`、`statistical_recalculations`、`findings`、`sources`、`checked`、`severity_counts`、`review_process_severity_counts` 等。不写 `_` 开头的内部调试键。

- `case_id`：取自 `case.json` 的 `case_id`（兼容 `id`、`caseId`），原值原样回填；JSON 解析失败的畸形文件尝试用正则恢复 `"case_id"` 字符串。
- `output_contract`：支持 dict（字段→类型/说明）、list（字符串或含 name/field/key 的对象）、JSON Schema 风格（`properties` + `required` + `fields`）。每个键都出现在 `result.json`：
  - 结果已有的标准键（`audit_report`、`findings`、`summary`、`facet_coverage`、`method_dimensions`、`statistical_recalculations`、`evidence_and_boundaries`、`result_status`、`case_id`）直接使用；
  - 别名键（`review_report`/`审查报告`/`review_sheet` → `audit_report`；`依据与边界`/`evidence` → `evidence_and_boundaries`；`结果状态` → `result_status`；`coverage_matrix`/`覆盖矩阵`/`review_facets` → `facet_coverage`；`checklist` → `checklist_coverage` 等，完整映射见 `scripts/fastpath.py` 的 `CONTRACT_ALIASES`）映射到对应结构；
  - `case.json` 顶层的同名非大体积输入字段（如 `manuscript_version`）原样拷入；
  - review overlay 中 `{"kind":"contract","key":...,"value":...}` 指定的值原样写入；
  - 仍无法推导的键置 `null`，并在 `limits` 写一条说明，同时在 `summary.contract_fields.null` 列出（stdout 的 `contract_null_fields` 也实时提示 Agent 哪些契约字段仍待补值）。
- `summary`：`status`、`status_zh`、`grade`、`headline_zh`、`facet_counts`、`facet_status`、`severity_counts`（稿件发现高/中/低）、`type_counts`（事实错误/证据不足/规范问题/建议各自条数）、`most_severe`、`pending_review`、`not_checked_facets`、`contract_fields`、`statistical_recalculations` 计数等。
- `audit_report` 与 `findings`：稿件发现列表（审查过程记录 `scope="review_process"` 仅在显式旧模式异常时出现并单独统计，不与稿件缺陷混淆）。每条含 `id, rule, severity, severity_zh, finding_type, finding_type_zh, location{section, line, quote, quote_verified, reported, file}, source_locator, source_quote, basis, suggestion, defect_class, reporting_gap, facets, review_facets`。
- `facet_coverage`：五个方法检查面 + 六类审查面 + 案例声明的非标准条目（`case_item:<id>`）各一行，含 `label_zh`、`label_en`、`status`（`pass/issue/pending_review/not_checked/not_applicable`）、`status_zh`、`finding_ids`、`highest_severity`、`evidence`、`candidate_excerpts`（该面最相关的原文句、行号、节名，方便 Agent 不回读 PDF 就能核对）。
- `checklist_coverage`：对 `case.json` 中发现的每个声明检查项一一对应一行：`item_id, item_text（原声明原词）, source_key（从 case.json 哪个键解析来）, mapped_facet, mapped_facet_label, status, status_zh, finding_ids, note`。宽容识别的字段名包括 `review_facets, facets, checklist, review_checklist, review_items, review_aspects, checks, review_criteria` 等（及嵌套在 `task/spec/review/audit/requirements/input` 下的一层，以及中文 `审查面/检查面/检查项/审查清单/检查清单/审查要求`）。
- `evidence_and_boundaries`：`manuscript_quotes`（已核验引文及行号）、`field_evidence`、`variables`（变量定义与引文核验）、`facet_evidence`（每面代表性摘录）、`pending_review`（待复核编号列表）、`pending_review_items`（待复核完整明细）、`dismissed_candidates`（已排除候选与理由）、`not_checked` / `not_checked_labels` / `not_checked_facets`、`not_computable`、`boundaries{materials_missing, cannot_determine, execution_failures}`（材料缺失、无法判断、运行失败三类分开说明）。
- `result_status`：`status`、`status_reason`（含高/中/低发现数、待复核数、未检查面数、材料缺失数与“未报告不等于做错”口径）、`pass`（通过面中文标签）/`pass_ids`、`problems`（发现编号）/`problem_labels`（带严重度与类型的摘要）、`pending`/`pending_labels`、`not_checked`/`not_checked_labels`。
- `overall_assessment.publication_decision`：固定 `null`（本 Skill 不做投稿接收/拒稿决策）。`overall_assessment.grade` 为方法修订参考分级（`no_major_defect_detected` / `minor_methods_revision` / `major_methods_revision` / `not_assessable` 等），不是投稿结论。

### 旧 `secrun.py` 的三段映射兼容

`scripts/secrun.py` 直接运行时仍写引擎级 `schema_version="secrun/v1"`、`section`、`status`（`clean/review/blocked/undetermined`）、`findings`（带 `field`/`variable`/`sentence` 等定位字段与 `reporting_gap`）、`severity_counts`、`checked`、`case_id` 与 `output_contract` 键（推导不出的三段键置 `null` 并在 `limits` 说明）。组装方式见原包示例 `examples/result-example.json`（对应 `examples/spec-contract.json` 实跑：2 high + 3 medium，5 条规则为 `msa.control_missing`、`msa.model_type_mismatch`、`msa.cutpoint_unjustified`、`msa.sample_size_basis_missing`、`msa.attrition_unaccounted`）。
