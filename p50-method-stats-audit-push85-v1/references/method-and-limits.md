# 方法学口径、实算容差、适用边界与失败处理

按需查阅文件。快速路径主流程见根目录 `SKILL.md`；规则 ID 与 review overlay 字段见 `references/rules-and-spec.md`。

## 一、十四个方法学审查维度（内部 method_dimensions 与人工判断框架）

| dimension | 审查任务与不要误报之处 |
|-|-|
| design_question_match | 设计能否回答因果/诊断/预测/描述问题；观察性设计不是自动错误，因果问题也可由观察性设计在识别假设下研究 |
| independent_units | 分配/实验/观察/分析单位是否相同，重复测量与聚类是否被模型承认 |
| randomization_blinding | 序列、隐藏、实施、开放/盲法与主要终点；开放标签（open-label）是合法明确报告，评估者盲法也要分开看 |
| sample_size_power | n 的独立单位、效应来源、α/把握度/失访；功效必须使用同一模型口径；正态近似与 noncentral-t 差异不等于错误 |
| missing_data | 缺失数量、位置、机制假设和处理；“未报告”不证明处理错误 |
| outliers | 检出、保留/剔除依据、是否预设；合格预设处理不报警 |
| distributions_variance | 分布与方差假设的图形/检验和稳健替代；非显著不等于“证明假设为真” |
| model_choice | 结局类型、链接函数、数据结构、函数形式、异方差/共线性匹配；线性模型用于有序量表、logistic 用于二分类/多分类需按具体声明核对，模糊 `categorical` 不硬判 |
| multiplicity | 组族、方法、调整 p、探索/确证界限；探索性多终点不可硬套预设校正确证；确证族未声明校正方法只是报告缺口（medium） |
| effect_size_ci | 效应大小、尺度、CI、自由度、精度；显著性不是效应大小 |
| p_value_interpretation | p 是 H0/模型下尾概率，不是 H0 后验概率；非显著不等于等效 |
| correlation_causation | 线性相关/显著性不提供因果方向；有时间顺序、设计与识别证据时才可谈因果 |
| sensitivity_robustness | 缺失、异常、模型、测量、未测混杂等结论敏感性及不一致解释；未给结构化清单不等于论文没做敏感性分析 |
| reproducibility | 数据/代码/版本/命令/环境/种子/容差与实算差值；无记录不虚构状态 |

给内部十四面写 `not_applicable` 时须带 `rationale`（写入 `dimension_coverage[dimension] = {"status":"not_applicable","rationale":"具体设计与原稿依据"}`）；引擎只在 `dimension_coverage` 有非空 `rationale` 时将其计为已做适用性决定。

## 二、实算公式、舍入区间与容差口径（代码位置与参数）

核心实现在 `scripts/statscore.py`（标准库分布函数）与 `scripts/statsrun.py`（比较与规则），精确功效在可用时调用 `statsmodels` 或 `scipy.stats.nct`。

### 1. 两组独立样本 Welch / Student t（type = welch_t / independent_t / student_t）

- 输入必须给 `ddof=1` 样本标准差 `sd1, sd2` 和整数样本量 `n1, n2 > 1`；`student_t` 或 `equal_var=True` 用合并方差，否则用 Welch–Satterthwaite df。
- 输出 `statistic`（带符号 t）、`df`、`p_value`（按 `alternative` 的单/双侧尾概率）、`mean_difference`、`standard_error`、`mean_difference_ci`、`cohens_d`、`hedges_g`。
- 复算不符判定的三重容差（只有超出全部容差才产生 high `numeric_inconsistency`）：
  1. 报告值自身舍入半单位 `reported_half_ulp`：`"0.050"` 为 0.0005，`"5.2"` 为 0.05，整数写法为 0.5（小数超过 8 位视为全精度输入，半单位取 0，用显式 `p_tolerance` 等参数，默认 1e-4、CI 1e-4、效应量 1e-4、df 0.05）；显式 `*_tolerance` 取给定绝对值。
  2. 输入舍入传播区间 `independent_t_rounding_interval`：把 `mean1, sd1, mean2, sd2` 各自放在自身舍入半单位盒内（`-h, 0, +h` 的 3^4=81 网格点）重算，取 t、p、d、g、CI 上下界的最小/最大范围。这模拟“作者用未舍入原始均值/SD 算出 t、p、CI 后，只把均值和 SD 舍入到 1–2 位小数发表”的真实场景——只拿发表后的舍入均值/SD 做点值复算本来就会有系统偏差，不能据此冤枉作者。区间相交判定为一致时，`calc["reported_within_rounding"] = True`。
  3. 组顺序符号约定豁免：若所有报告统计量/CI/效应量与重算值仅整体符号相反（`t` 与 CI 与 `d` 同时反号，说明作者先算了另一组减这组），判为组顺序约定差异，`group_order_note` 记录，不报数值不符。
- p 不等式（`reported_p_operator` 为 `<`/`<=`/`>`/`>=`）：检查传播区间内是否存在满足该不等式的 p 值（最小上界/最大下界判定），避免区间跨过界值时误报。

### 2. p 与 CI 决策一致性

只在同时给出**稿件报告的** `reported_p` 与 `reported_ci`（不拿我们的重算 CI 替代作者 CI 重复计一条冲突）、双侧 `alternative="two-sided"`、`confidence ≈ 1 - alpha`（容差 1e-12）时比较 `p < alpha` 与 CI 是否排除 `null_value`（默认 0；比值类 OR/HR 请传 `null_value: 1`）。
防误报边界：报告 p 的舍入区间 `[p-h, p+h]` 跨及 α（如 `p = 0.050` 舍入区间跨 0.05），或 CI 端点舍入区间触及 `null_value`，均记 `p_ci_boundary_note` 提示，不判冲突。文本扫描中的 CI/p 冲突（`textscan` 仅在句内有明确 mean/difference 或 OR/RR/HR 词时推定 null 为 0 或 1）同样只进待复核候选，由审查者确认是否同一估计量与检验。

### 3. 样本量与功效（power_analyses 或 check/family 中 type="power"）

- 正态近似：`SC.normal_power`（两组独立正态近似，`solve` 为 `power`/`effect_size`/`nobs1`/`ratio`，`n`/`nobs`/`sample_size` 别名归一为 `nobs1`；`alternative` 的 `larger/less` 自动映射为 `greater/smaller`）。`ratio = n2/n1`；`nobs1` 返回连续值、向上取整、总 N。
- 精确 noncentral-t：`SC.exact_power` 优先用 `statsmodels.stats.power.TTestIndPower.solve_power`，不可导入时回退到 `scipy.stats.nct` 与非中心参数 `ncp = d / sqrt(1/n1 + 1/n2)` 的精确非中心 t 尾概率（二分法解 `effect_size`/`nobs1`/`ratio`，ratio 搜索区间动态扩至覆盖 >1 的不平衡分配）。两者都不可用时返回 `{"computable": false, "reason": ...}`，不编造精确功效。
- 每次 power 计算结果中 `calc["exact"]` 保存精确 noncentral-t 结果（可用时），与顶层正态近似字段并列。因为正态近似与 noncentral-t 本身存在方法差异（小样本时 n1 可差 1–2 人、功效差 0.01–0.03 属常见），比较 `reported_power` 时只要与正态或精确口径之一在报告舍入/容差内吻合即通过；两者都不吻合时也要求绝对差超过近似余量 0.02 才判 high（除非调用方显式声明 `approximation="normal"` 并给出紧 `power_tolerance`）。正常近似与精确值之差写入 `approximation_note` 提示，绝不作为作者错误。

### 4. 多重比较校正（comparison_families / family）

`SC.adjust_pvalues` 支持 `bonferroni`、`holm`、`bh`、`by`（BY 为一般依赖下的保守解释），按原始 p 计算并恢复输入顺序。
报告调整 p 比对使用单调区间传播：因 Bonferroni/Holm/BH/BY 调整 p 对每个输入原始 p 单调不减，分别把所有原始 p 减去/加上各自报告舍入半单位（截断到 [0,1]）算得 `iv_lo`/`iv_hi`，与报告调整 p 的自身舍入区间及显式 `tolerance`（默认 1e-4）求交；区间相交即不误报，不相交才报 high。未声明方法时 `calc["calculation_basis"]` 写明 `hypothetical default only; not attributed to the authors`。

### 5. 整数一致性（GRIM / DEBIT，type="grim"/"debit"/"integer_consistency"）

`SC.integer_consistency(value, n, granularity, decimals)`：检查 `value*n/granularity` 是否在 `value` 自身报告位数舍入区间对应的缩放区间内存在整数解。`granularity` 为个体取值步长（单个整数题项均值 granularity=1；k 个整数题项合成均值 granularity=1/k，也可传 `items_per_subject: k` 自动换算）。为避免把分组 n 或加权/插补均值错配成 GRIM 硬错，本包**不**在全文中自动猜测配对 n 做 GRIM 断言，只在显式 `integer_checks` 中运行；不一致默认报 medium `msv.integer_consistency_violation`（可用 `severity` 指定），`basis` 给出缩放区间与实算值，建议核对 n、题项数与精度。

### 6. 原始数据与模型诊断（diagnostics）

| type | 输入与输出与解释边界 |
|-|-|
| `levene` | `groups` 或 `group_column`+`value_column`（CSV/`--data`）；`center` 为 median（默认）/mean/trimmed；输出绝对偏差 ANOVA F、df、p；只有 `model_requires_equal_variance: true` 且 p<alpha 才给 medium 诊断信号 |
| `normality` | `values` 或 `column`；Jarque–Bera、偏度、超额峰度与 χ²(df=2) p（不冒充 Shapiro–Wilk）；只有 `model_assumes_normality: true` 且 p<alpha 才给 medium 信号 |
| `regression` | `y`、`x`（矩阵行）或 CSV `y_column`/`x_columns`；OLS 系数/R²/SSE/RMSE、Durbin–Watson、Breusch–Pagan（平方残差辅助回归 LM/F，取 F p 判信号）、Ramsey RESET（默认 fitted 的 2、3 次幂 F 检验）、逐预测列 VIF；BP/RESET 信号是模型设定诊断提示（medium `diagnostic_signal`），不证明唯一正确模型；只有给出 `vif_threshold` 才按 VIF 提示；秩亏/不可拟合只记 `computable: false` 原因 |
| `correlation` | 成对 `x/y` 或 `x_column/y_column`；Pearson r、t(df=n−2) p 与 Fisher-z CI（线性相关不提供因果方向） |

raw data 可为 CSV（`--data /input/data.csv` 或 `data_path`）：`scripts/statsrun.py` 的 `load_csv` 支持 UTF-8/UTF-16/GB18030 编码并按数值可解析性转换单元格。CSV 缺失或不可读只记 `limits` 与不可计算原因，不中断其余审查。

### 7. 文本确定性扫描（`scripts/textscan.py`）能算什么、不能算什么

- 分句与跨行合并（`Text.sentences()`）：把空行、标题、表行（含 ` | `、多制表符或 `[1]` 文献条目）之间的连续正文行按 `self.raw` 原始切片合并成段落，再按中文 `。！？` 与英文 `.!?`+空格（排除 `et al.` 等缩写与 `Fig.`/`Dr.` 等）切分句子。因此 PDF 折行（如 `t = -2.43,\ndf = 89.9, P = 0.21`）属于同一逻辑句，CRLF 与 LF 行号计算均一致；中文一段多句也能逐句配对而不是整段混成一个多 p 句。
- 检验统计量与 df 识别：`T_STAT` 只匹配明确 `t` 标记（`t(89.9)`、`t = v`、`t=`、`t：`、`t值=`、`t值为`、`Welch t =`、`Student t`、`校正 t`，支持负号与 NFKC 后的全角符号），因此句中均值/SD/n/CI 等其它数字再多也不会破坏统计量提取；另支持 `F(df1, df2)`、`χ²(df)`、`z =` 和 `r(df)` 换算 t。独立 df 声明由 `DF_DECL` 识别：`df = 89.9`、`df=89.9`、`df 89.9`、`df：89.9`、`df = 90`、`自由度 89.9`、`自由度为89.9`、`自由度=89.9`、`df 值为90`、`degrees of freedom = 42`。同句唯一 df 声明值自动补给本句未在括号里写 df 的 t（记录 `df_source="sentence_df_decl"`）。
- p 值识别：`P_VAL` 支持大小写 `P`/`p`、`P 值`/`P value`、`=`、`<`、`>`、`≤`、`≥`、全角符号（NFKC 后归一）以及 `:`/`：`/`为`/`是`（归一为等号 `=`），支持 `.03`、`0.21`、`0` 与科学计数法；`adjusted`/`adj.`/`校正后`/`调整后` 前缀的 p 标为 adjusted 从原始 p 配对中排除；`pH = 7.0` 与单词内字母由负向后顾排除。
- 置信区间解析（`extract_cis` + `_match_ci_range`）：标签支持 `95% CI`、`95%CI`、`置信区间 95%`、`置信区间（95%）`、`95%置信区间`、`95%可信区间`、英文 `confidence interval` 及带上下文置信水平（句内 ±45 字符内 `95%` 或全文唯一显式 CI 置信水平）的裸 `CI`/`置信区间`。分隔符支持 `至`、`到`、`to`、`~`、逗号、分号、`[lo, hi]`、`(lo, hi)`，并显式区分负号与破折号：NFKC/`clean` 统一 `−`/`–` 等后，对 `lo SEP hi` 依次匹配显式词/逗号/波浪号分隔、两侧带空格的单连字符（` - -0.30` 只吃分隔符 `-`）、紧贴单连字符（`--0.30` 吃第一个 `-` 作分隔符、保留第二个 `-` 给 `hi`）；对“空格 + 单连字符 + 数字”（如 `-3.02 -0.30`）这种负号与分隔符真歧义形式**不猜端点**，记入 `ci_parse_unresolved` 低优先级候选（`confidence_intervals` 不写入该段区间）。
- 尾部概率：t 双侧优先用 `scipy.stats.t.sf`（回退标准库 `t_sf_two`），单侧取 `0.5 * 双侧`（对称分布恒等式，避免 `1 - t_cdf` 在大 |t| 时的浮点相消误差）；z 用 `erfc` 精确计算；F/chi² 用 `scipy`（不可用时 chi2 回退 `statscore.chi2_sf`，F 不可用时标 `not_comparable` 不判错）。
- 自动 t-p 判定与多值候选：只有“同句唯一显式统计量 + 可解析唯一 df + 同句唯一未校正原始 p（或单侧 p 区间核验）”才进入自动 verdict；统计量与 p 舍入区间在双侧和单侧均不相交才产生 `msv.test_statistic_p_inconsistent`（high）。同句多个统计量或多个 p 时标 `ambiguous_pairing`，按字符位置做“互最近邻”配对（距离 ≤60 且双方互最近），若区间不相交只写 `ambiguous_pairing_stat_p` 候选（写明配对歧义，不自动判错）；p 不在同句只给参考计算值不断言。
- 自动 CI/p 判定（`eval_ci_p`）：原假设值先由比值词（OR/RR/HR/比值比等 → 1）或差值词（mean/difference/均数差/均值差/差值/均数等 → 0）确定；无明确词时用“对 0 与 1 的排除关系一致”不变量避免猜尺度。CI 端点按各自小数位半单位计算“对一切可能真值都排除/都包含 null”的内/外界区间，p 也按舍入区间判定相对 `1 - level/100` 的显著性；端点或 p 触及边界（如 `0.00` 端点或 `P=0.050`）只按点估计判断是否给边界待复核候选，不自动判错。自动断言额外要求：单 CI 单 p、等号 p、全文显式 α 与 CI 水平一致（≤1e-6）、非纯单侧口径；否则只要存在冲突迹象就写 `p_ci_decision_conflict` 候选并逐项列出拦截原因（`<` 不等式、α 未声明/不一致、单侧口径、多 CI/多 p 等），一致时不产生任何候选。
- `test_without_df` 严格纪律：仅当 t 没有解析到 df，且句内与前后 ±260 字符窗口内都没有 `df`/`自由度`/`degrees of freedom` 字样（`DF_TOKEN`）时才生成 `test_without_df` 待复核候选，且候选自带 `severity="low"`、`severity_hint="low"`，措辞明确是低优先级报告完整性提示、非方法错误（若被确认且未另指定严重度也只出 low 发现）。只要附近出现 `df` 字样（含“自由度见附表”或“without repeating df”）就抑制该候选并在 `test_statistics` 记录 `df_note`。
- 章节与行号定位：识别 `1 Introduction`、`2.1 Design` 等编号标题、常见英/中节名、Table/Figure 题注（带点、冒号或无点空格形式）；多文件拼接用 `--- FILE: 文件名 ---` 分隔头记录每行所属文件。`line` 与 `--work` 目录下 `manuscript.txt` 的行号一一对应（`text` 内部保留原始换行，`quote` 为原句子串，经规范化核验可命中原文），第三方可直接打开核对。
- 引用与交叉引用：提取 `[1]`、`[1,2]`、`[1–3]`（连字符/区间展开为全部整数，避免区间中间编号被误报未引用）与作者-年份括号引用；与 `[n]` 格式参考文献条目对比。作者-年份制稿件没有 `[n]` 列表时不把“无括号编号”当缺陷（仅在 `citations.note` 说明）。表/图交叉引用对比题注集合；因补充材料或 PDF 提取顺序导致的疑似悬空一律只列候选待复核。

## 三、方法学参考与开源调研结论（看过什么、采用什么、为什么、不采用什么）

1. **SciPy 官方源码与接口文档**：<https://github.com/scipy/scipy/blob/main/scipy/stats/_stats_py.py>、<https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.ttest_ind_from_stats.html>、<https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.levene.html>。
   - 采用：`ttest_ind_from_stats` 的 Welch/Student SE 与 Welch–Satterthwaite df 定义、Levene（median/mean/trimmed 中心绝对偏差 ANOVA）、Pearson 相关与 `t.sf` 尾部精度。
   - 落地与边界：本包不复制 SciPy 代码；`scripts/statscore.py` 用纯标准库独立实现核心公式并通过 bench 数学锚点（如 `t_sf_two(1,10)=0.3408931323020593`、`t_ppf(0.975,10)≈2.22813885`）验证；`scipy` 可用时文本扫描与精确功效加速/取更宽分布尾（F、nct）。
2. **statsmodels 官方源码与文档**：<https://github.com/statsmodels/statsmodels/blob/main/statsmodels/stats/diagnostic.py>、<https://github.com/statsmodels/statsmodels/blob/main/statsmodels/stats/power.py>、<https://www.statsmodels.org/stable/generated/statsmodels.stats.diagnostic.linear_reset.html>、<https://www.statsmodels.org/stable/generated/statsmodels.stats.diagnostic.het_breuschpagan.html>。
   - 采用：BP 平方残差辅助回归（LM/F 双口径记录）、Ramsey fitted-power RESET F、VIF=1/(1−R_aux²)、`TTestIndPower.solve_power` 参数语义（effect_size/nobs1/ratio/alpha/alternative，Cohen's d 为标准化均值差）。
   - 不采用为硬依赖的原因：开发/评测容器未必预装 statsmodels（本机 Python 3.14.2 即未预装 statsmodels，已实测降级路径）；因此 statsmodels 只在 `try/except ImportError` 内惰性使用，缺失时自动用 `scipy.stats.nct` 精确非中心 t 公式或纯 Python 正态近似，绝不冷导入失败。
3. **EQUATOR Network — SAMPL 与 CONSORT**：<https://www.equator-network.org/reporting-guidelines/sampl/>、<https://www.equator-network.org/reporting-guidelines/consort/>。
   - 本轮实查 SAMPL EQUATOR 页面：页面本身仅给出 SAMPL 适用范围概述（生物医学论文基本统计报告建议）与全文 PDF 链接，明确 SAMPL 针对统计报告而非研究设计质量评价。
   - 采用：把设计类型、样本量、随机/盲法、参与者流/独立单位、统计方法、效应量/CI、精确 p、缺失/异常、敏感性与可复现条目作为**报告完整性清单**（`applicable_reporting_standard` 标注对应 CONSORT 条目或 SAMPL 风格条目）。
   - 不采用/刻意保留的边界：不把“清单某项没勾上”当作设计或方法硬伤证明。这也是本包把报告缺失统一归为 `reporting_gap`（medium 或待复核/未检查）而非 high 方法错误的规范依据。
4. **statcheck（MicheleNuijten/statcheck）官方 README**：<https://raw.githubusercontent.com/MicheleNuijten/statcheck/master/README.md>（本轮 WebFetch 实查）。
   - 页面要点：statcheck 从论文抽取 APA 格式 NHST 结果（t、F、相关、z、χ² 及 meta Q），由报告的统计量与 df 重算 p 并与报告 p 比对，区分不一致（mismatch）与显著性决策反转（decision error）；考虑检验统计量正确舍入，并可考虑单尾检验；自述局限是依赖完整 APA 格式报告、转换后 PDF/HTML 纯文本质量，以及舍入与单尾设置会影响比对。
   - 采用：统计量+df → p 的确定性重算（LLM 心算逆 t 分布极易错，确定性重算是基础 Agent 难以稳定给出的增量能力）；同时计入统计量与报告 p 两者的舍入区间；单侧检验兼容判断；把“p 决策冲突”和“数值不符”分开处理。
   - 不采用：不把“未匹配到标准 APA 格式”当异常（只在没有匹配时跳过该项，记未检查/待复核）；不把只符合单侧 p 的结果直接判错（`one_sided_consistent` 仅进待复核确认预设单尾）；不在自动断言层把 `p = 0.000` 判为高严重度事实错误（很多作者把 p<0.001 四舍五入成 0.000，自动判错会制造大量误报；本包将其作为规范提示候选 `p_reported_as_zero` 交审查者决定）。

## 四、创新点与可核验增益（相对基础 Agent 的增量）

1. **“机器证明显而易见的数值矛盾”与“模型裁决科学问题”分流**：确定性引擎只断言数学上无歧义的不一致（同句单统计量+p 双侧与单侧舍入区间均不相交、显式声明数值的复算矛盾、独立单位账目不可能等），把语境相关信号全部转成带编号（`C01`…）、原句、节名、行号的候选供模型 `confirm`/`dismiss`。这既避免了基础 Agent 手工心算 p 值的不可靠，也避免了纯规则审计对干净稿的误报洪水。候选处置结果（确认/排除理由）全部留痕，第三方可复跑核对。
2. **舍入传播区间与精确功效双口径**：把报告的均值/SD 舍入盒用 3^4 网格传播到 t/p/CI/d，把正态近似与 noncentral-t 精确功效并列，直接回答审稿中最常见也最伤正确性的两类假阳性（四舍五入后的表观复算差、近似公式差）。
3. **原文引文硬核验 + 四类分型 + 严重度上限**：模型提出的每条 `finding` 经标点/换行/连字符容忍的逐字核验，核不上不冤枉作者（转待复核）；`事实错误/证据不足/规范问题/建议` 四类与题面原词对齐，`建议` 限 low、`规范问题` 限 medium，杜绝“把建议写成重大缺陷”。
4. **五检查面 + 六审查面 + 案例声明项双矩阵覆盖**：`facet_coverage` 给标准五面六面与自定义检查项逐面状态，`checklist_coverage` 对 `case.json` 声明的每个具体检查项原词保留、一一对应给结论；未检查、待复核、材料缺失与运行失败分栏，审稿负责人一眼能看到边界。

### 公平对照方法（供外部复核增益，非运行时步骤）

在相同稿件版本、相同输入材料、相同模型与预算条件下，比较不加载 Skill 的基础 Agent 与加载本 Skill 的 Agent 各独立运行产出的审查单，按可数的四项指标比较：
- 条目可定位率：每条意见是否带真实可核验的原文引文（第三方用 `quote_verified` 方法复验）与节/行/表定位；
- 误报率与严重度恰当率：干净稿件上被判为 high/medium 的误报条数、报告缺口是否带 `reporting_gap` 且未误升为 high、`建议` 是否落在 low；
- 检查面与案例声明项覆盖数：五个方法检查面、六类审查面以及 `case.json` 自带检查项中有明确状态结论（pass/issue/pending/not_applicable）而非空泛套话的比例；
- 重算可复核率与工作量：可数值重算项中给出精确复算值与容差区间的比例、人工回查原文与补写依据的轮次/模型请求数。

本包不预置任何正式案例答案，也不声称未经平台实测的具体涨分幅度；本地可验证的是下方 bench 的真实通过数与确定性输出。

## 五、异常处置与降级表（全部经测试或代码强制，exit 0 不抛 traceback）

| 形态 / 故障 | 快速路径（`statsrun.py --case`）处置 |
|-|-|
| `case.json` 不存在 / 不可读 / 为空 | 落盘 `status="undetermined"` 的 `result.json`（含 `summary`、`result_status`、`evidence_and_boundaries` 与已有契约键）和 `review_report.md`；`findings`/`audit_report` 为空数组，不塞 high 的 `input_not_readable`；原因写入 `limits` 与 `boundaries.execution_failures`，材料缺失写入 `boundaries.materials_missing`，并放一条 low 的待复核项；顶层与 `summary` 的 `severity_counts.high=0`、`most_severe=null`；exit 0 |
| `case.json` 畸形 JSON / 顶层非对象 | 同上（`findings`/`audit_report` 为空，无 high 稿件项）；若原文含 `"case_id": "..."` 字符串字面量，用正则恢复 `case_id` 原样回填；`severity_counts.high=0`；exit 0 |
| `case.json` 引用的 PDF/TXT 不存在 | 记入 `materials_missing`；继续尝试在输入目录（默认 `case.json` 所在目录或 `--input-dir`）找到的其他真实稿件/内联 `manuscript_text`；都找不到则 `undetermined`（`findings` 为空，`execution_failures` 与 `materials_missing` 与 `limits` 说明原因）；exit 0 |
| PDF 有文字层 | 依次尝试 PyMuPDF（`fitz`）→ pypdf → `pdftotext -layout`（60s 子进程超时），取第一个非空文本；单解析器失败只记原因不中断 |
| PDF 扫描件 / 文字层 <80 字符 | 若系统有 `tesseract` 且有 PyMuPDF：在临时目录渲染前最多 20 页（140 dpi），每页 15s 超时、总预算 60s OCR；成功则采用并加“OCR 文本需核对小数字”limit；OCR 不可用或结果为空则记入 `materials_missing`，状态 `undetermined`（`findings` 为空），各检查面列未检查；绝不伪造原稿文字 |
| 图表无法解析 / 只有 PDF 文本 | 不假装读了图内像素数值；图内未入文本的数值不强行比对；相关不确定性列入待复核或 `cannot_determine` |
| 统计输出缺失（无 p、无 CI、无 df） | 没有报告的数值不进入 `reported_*` 比对；缺 df 且邻近无 df 字样时才给低优先级 `test_without_df` 候选（`severity="low"`），附近有 df 字样一律不报；非可计算重算只进 `not_computable` 与 `cannot_determine`，不判方法错误 |
| CSV `--data` 路径不存在 / 编码或格式错误 | 写入 `limits`（含 `CSV` 说明）与 `materials_missing`；原始数据诊断不可算，其余稿件与数值审查照常；`status` 不因 CSV 缺失变成 blocked |
| review overlay 不存在（默认位置没有） | 正常第 1 步流程：不是错误，直接交付确定性扫描与数值重算结果，`checked.review_overlay` 为 `null` |
| 显式 `--review` 文件不存在 | 写入 `limits`（含 `--review` 与路径），仍正常输出其余审查结果并 exit 0 |
| review overlay 单行坏 JSON / 非对象 / 未知 kind / 非 JSON 文本行 | 跳过坏行，其余行正常合并；每行在 `limits` 写行号与原因；exit 0 |
| review 中 `quote` 不在原文 | 该条 `finding` 转 `pending_review_items` 并写 `limits`；`facet` note 附了假 quote 则忽略该引文并记 pending，若 `status` 为 `pass` 且无其它依据则降为待复核/未检查；不产生 high 审查错误阻断交付 |
| 未知候选编号 `candidate.id` / 未识别 `verdict` | 在 `limits`、`checked.unknown_candidate_ids` / `checked.unrecognised_candidate_verdicts` 与 stdout 字段列出，候选保持待复核，不误判也不崩溃 |
| review `field` 传了非字符串（如 list）给 `design` | fastpath 下转字符串或忽略非白名单键并在 `limits` 说明，不触发错误研究设计判定 |
| `output_contract` 某键引擎推不出 | 该键保留在 `result.json` 且值为 `null`，`limits` 写说明，`summary.contract_fields.null` 与 stdout `contract_null_fields` 点名提示；Agent 可用 `{"kind":"contract","key":...,"value":...}` 补齐后重跑 |
| 某计算/诊断/规范子阶段内部异常 | 每个阶段独立 `try/except`：跳过出错阶段、其余阶段继续产出部分结果，写入 `limits` 与 `evidence_and_boundaries.boundaries.execution_failures`；另设最外层兜底保证仍落盘 `undetermined` 部分 `result.json` 并 exit 0 |
| 原稿不可读但 review 给了 `check` 等可算输入 | 仍运行这些结构化计算（`statistical_recalculations` 保留），但总体 `status` 保持 `undetermined`（`grade="partial_only_manuscript_unreadable"`），明确说明只是部分交付 |
| 重复运行同一命令 / 同输入重跑 | 覆盖写同一 `result.json` 与 `review_report.md`，不累积 findings；同一输入与同一 review 文件下结果确定性一致（有测试验证） |

## 六、Legacy Limits（旧 secrun/模板规则的边界，保留原口径）

- 引擎审计结构化 spec，不直接替作者补写声明：抽不到的字段留空会触发旧报告缺口规则（因此自动全文快速路径默认不跑旧模板 pass，改用 v2 数值重算、文本精确断言与审查者核验发现）。
- “报告不全”与“方法缺陷”在旧规则里按 `reporting_gap: true` 标记区分；旧 `msa.control_missing` 和 `rd.*` 多条默认 high 是旧 spec 场景语义，只在显式请求旧 pass 时出现。
- 旧 `method_stats` 模型-结局匹配按 `variables` 首个 outcome 类型与 `MODEL_OUTCOME` 核对（线性允许 continuous/ordinal）；`statsrun` v2 `msv.model_outcome_mismatch` 用独立的 v2 映射并在 `case.json` 模式下单独报告。
- 旧 `results_discussion` 的局限覆盖级别只按 `limitations[]` 声明的 level 核对，不会从自由文本推断级别——这也是全文自动模式不直接套用它的原因。
- `delta_class`（numeric_noise / methodological）与容差声明在旧 `reproduce` 规则中检查“存在且被解释”，不替代人工判断分类正确性。
- 因果与机制词汇检查是词汇级（`causes/导致/证明` 等），不解析复杂否定或引述他人观点的嵌套语境；`statsrun` v2 的 `conclusion` 与 review `finding` 均建议只把作者自己的核心结论句传入并人工确认措辞归属。

## 七、可选的旧六步兼容流程（仅在明确需要旧 `secrun.py` 分段产物时使用）

正式 Harbor 案例请走 `SKILL.md` 顶部三步快速路径。若用户明确要求旧 `secrun.py` 分段结构化审查单，可按下面旧六步执行（中间产物写 `/app/work`，最终写 `/app/output`）：

1. 读 `/input/case.json` 取 `case_id` 与 `output_contract`，按 `task.md` 读实际稿件与方法材料，不按文件名/领域标签猜设计。
2. 按任务措辞路由选 `--section`：完整方法学审查 `method_stats` + `results_discussion`；研究设计/变量/样本量专项 `method_stats`；结果报告专项 `results_discussion`；复现方案或复现指标容差比较 `reproduce`。文献检索综述、全文翻译、语言润色、投稿决策不属于本 Skill，明确说明边界。
3. 先把已知审查单草稿写进 `/app/work`（诚实部分交付）。
4. 按 `references/rules-and-spec.md` 第四节字段表抽取 `spec`（论文没写就留空，对应缺口规则会如实报“未声明”，不许替论文编声明去安静规则）。
5. 运行 `python -B /skills/weekly-skill/scripts/secrun.py --spec spec.json --out /app/work/sec_method --section method_stats`（其他 section 同理；旧 `secrun.py` 退出码：0 clean、3 review、4 blocked、5 undetermined）。逐条回原文复核，修正抽取错误后重跑。
6. 合并成 `/app/output/result.json`：保留 `case_id` 与 `output_contract` 全键，把 findings 组装成 `audit_report`（`{rule, severity, location, finding, basis, suggestion, defect_class}`）、`evidence_and_boundaries`（`{manuscript_quotes, field_evidence, pending_review}`）与 `result_status`（`{pass, problems, pending, not_checked, status, status_reason}`）。形状见标注为示例的 `examples/result-example.json`（输入 `examples/spec-contract.json`、旧结构化数值示例 `examples/spec-stats.json` 和 `examples/spec.json` 分别对应 `statsrun --spec` 与 `secrun --section reproduce`）。
