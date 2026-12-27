# 方法、确定性规则口径、依赖降级与适用边界

## 1. 为什么主路径改为直接读全文而不是让 Agent 手写 spec

原包有两套并行入口：

- `qualityrun.py` 要求审查员手写 11 维 `quality_assessments`（每维逐字 `evidence` 引文）、`controls`、`reported_values` 等字段；
  字段漏填会触发审查过程 finding，PDF 连字符或换行导致引文不逐字匹配时还会产生 `pqa.review_evidence_not_in_source`
  并把 `status` 判为 `blocked`。它本身不做引文—文献表自动闭合检查，也不从正文自行抽取主要数值比对与 t–p 复算。
- `secrun.py` 跑 `sections.py` 旧规则（`pd.*` / `struct.*` / `rd.*` 等）。在真实全文上，原默认规则把大量正确句子当成缺陷
  （本地实测详见 `SUBMISSION.md` 与 `references/validation.md`），且 `secrun.py` 原输出把 `audit_report`、
  `evidence_and_boundaries`、`result_status` 置为 `null` 留给 Agent 手工合并。

新主路径 `scripts/audit_case.py` 把“可直接从全文机械判定且低误报”的检查全部内置，直接读取 `/input/case.json`、
`task.md` 和实际稿件文件，一条命令交付完整的 `result.json` 和 `review_report.md`；语义判断通过小巧的 `review_notes.json`
增量合并，审查员永远不需要手写大 JSON 或编辑 `result.json`。

## 2. 输入发现、抽取与定位

### 文件发现顺序

1. 显式 `--manuscript`（可多次传，多个显式文件按部分合并为同一稿件的页序列）。
2. `case.json` 里递归出现的文档路径字符串（`.pdf`、`.docx`、`.txt`、`.md`、`.tex` 等），相对路径相对 `case.json` 目录、`input_dir` 与 `/input` 解析。
3. 输入目录扫描（`--input-dir` 显式目录、`case.json` 所在目录、`/input`，递归深度 ≤4，跳过 `output`/`work`/`skills`/`__pycache__`）：
   按文件名提示词（`manuscript`/`paper`/`main`/`article`/`全文` 加分，`supp`/`rubric`/`response`/`task`/`contract` 等减分）、
   是否在 `task.md` 或 `case.json` 中被点名、格式优先级与文件大小综合排序；跳过 `task.md`、`case.json` 等非正文文件。
4. `case.json` 内联 `manuscript_text` / `full_text` / `paper_text`。

其余可读文本材料（其他候选论文文件或显式 `--reference` 文献原文/文本）作为 `reference_or_supplementary` 文档索引，
用于与被引文献匹配（DOI 精确匹配优先，其次题名内容词包含率与作者—年份核对），不会替代主稿或被当作主稿重复审查。

### 文本提取降级链

- PDF：优先 `pymupdf`（不可用时回退模块名 `fitz`），逐页提取保留真实页码（最多前 400 页防超大异常文件拖死预算）；
  文字层不足 50 个非空白字符时依次尝试 `pypdf`、`pdftotext -layout`（60 秒超时，按 `\f` 切分恢复页码）。
- 低文字层页（每页去空白字符 <40）页码记录在 `limits` 和 `sources.empty_or_low_text_pages`：这是材料/OCR 边界，**绝不作为稿件缺陷报告**。
  整份 PDF 无文字层时结果 `status = undetermined`，各检查项标 `not_checked`，建议用环境 OCR 工具生成文本后以 `--manuscript ocr.txt` 重跑（本引擎不自动跑重型 OCR 以免烧掉 900 秒预算）。
- DOCX：标准库 `zipfile` + `xml.etree.ElementTree` 读取 `word/document.xml` 段落文本（不依赖 `python-docx`），非分页源 `page = null`，定位用行号与节名。
- TXT/MD/TEX：UTF-8-SIG → UTF-16 → GB18030 → Latin-1 回退解码；TEX 去掉未转义 `%` 注释、展开常见粗斜体命令，支持 `\section{}`、`\begin{abstract}`、`\bibitem{}` 与 `\cite{}`。
- JSON 材料文件：提取内联正文长字符串字段。

### 引文可核验不变量

引擎把每行文本只做空白压缩并以 `\n` 连接成 `doc_text`，因此 `_norm_ws(doc_text)` 与原始抽取文本的 `_norm_ws` 完全一致。
所有由引擎直接抽取的 `quote`（正文句、参考文献条目 `raw`、外部文献侧原句）都是 `doc_text` 的连续切片（仅去首尾空白并压平内部空白），
天然满足“对原稿空白归一化后逐字子串匹配”。分页位置通过行到偏移的映射反查，保证 `location.page` 就是引文所在 PDF 页。
测试对每条发布在 `audit_report` 的发现都断言 `quote` 出现在对应页/全文归一化文本中。

### 标题识别与正文分句

- 支持 Markdown `#`/`##`、整行加粗 `**Methods**`、LaTeX `\section{...}`/`\subsection{...}`、数字编号 `1`/`2.1`/`2.4`、罗马数字与中文数字编号前缀。
- 精确别名表覆盖 Introduction/Background、Methods/Materials and Methods 等常见变体、Results、Discussion、Conclusion(s)、
  Limitations、References/Bibliography/Literature Cited、Declarations 子项、Acknowledgements、Appendix/Supplementary，中英文均支持。
- 合并标题 `Results and discussion` / `结果与讨论` 同时打上 `results` 和 `discussion` 标签；`discussion and conclusion` 同时覆盖讨论与结论。
- **结构化摘要保护**：进入 `Abstract` 后，摘要内部的独立 `Background`/`Methods`/`Results`/`Conclusions` 标签行不会被误判为正文主节标题；
  遇到正文 `Introduction` 标题或累计足够摘要内容后的明确一级编号标题才退出摘要。
- **连排标题保护**：PDF 常把 `2. Materials and methods Participants were ...` 抽到同一行；识别行首主标题词并把后半句作为 `inline_rest` 纳入正文句子索引（偏移精确落回该行后半段）。
- 分句按 `.!?。！？` 后进行，跳过 `et al.`、`e.g.`、`i.e.`、`Fig.`、`Eq.`、`vs.` 等常见缩写点，表格行和图题独立成单元不并入前后散文句。

## 3. 统计与数值复算的数学与容差（`scripts/ft_math.py`）

全部函数为纯标准库实现，不依赖 scipy / numpy / statsmodels：

- Student-t 双侧尾概率：`p = I_{df/(df+t^2)}(df/2, 1/2)`，其中正则不完全贝塔函数用 Lentz 连分式计算（最大 200 次迭代，精度阈值 3e-14）。
  本地用 `scipy.stats` 随机抽测 300 组 `(t, df)`，最大绝对误差约 `6.2e-13`；`chi2_sf` 与 `f_sf` 同批抽测误差均 `< 3e-15`。
- F 分布上尾概率用不完全贝塔函数；χ² 上尾概率用正则上不完全伽马函数（级数与连分式两分支）；正态分布用 `statistics.NormalDist`。
- **舍入/截断区间**：报告值 `x` 的最后一位单位为 `ulp = 10^(-小数位数)`（科学计数法按有效小数位折算）。未舍入真值区间取
  `[x - 0.6*ulp, x + 1.1*ulp]`，同时兼容四舍五入（±0.5 ulp）和直接截断（0 到 -1 ulp）的惯例。
  在统计量与自由度区间网格上求 p 的最小值与最大值 `[p_min, p_max]`。
- **p 值比对**：
  - `p = v`：报告 p 窗口取 `[v - ulp, v + ulp]`（±1 ulp），当 `[p_min, p_max]` 与之不重叠时判不一致；但若差值落在额外 1 个 ulp 近界余量内则记 `borderline`（只记复算日志、不报 finding）。
  - `p < v`（或 `<=`）：仅当计算下界 `p_min` 明确大于 `v`（留 2% 相对 + 1e-7 绝对余量）且超出 3% 近界带时判不一致；区间跨阈值记 `borderline` 不报 finding。
  - 严重度：复算区间与报告 p 跨越 `alpha`（文中声明的 α，默认 0.05）改变显著性结论时 `high`，否则 `medium`。两类都归 `factual_error`（事实错误 / `numeric_inconsistency`），因为统计量与 p 是同一报告事实的内部冲突。
- **置信区间包含点估计**：只检查普适逻辑 `L <= E <= U`（比值指标如 OR/HR/RR 因单调变换同样成立），**不做对称性假设**（对数尺度区间本来就不对称），容差取估计值 1 ulp。区间上下限颠倒另记 `ft.ci_bounds_reversed`。
- **统计量豁免**：`p`、`t`/`F`/`z`（含括号内 df）、`n`/`N`/`df`、`95% CI` 及区间上下界（支持 `to`、逗号、区间括号与负号）、`SD`/`SE` 后数值、`alpha = ...`、
  效应量与比值（`r`、`R²`/`R2`、`Cohen's d`、`d`、`g`、`OR`、`HR`、`RR`、`IRR`、`ICC`、`AIC`、`BIC`、`VIF`、`AUC`、`SMD`、`MD`）均豁免“必须在图数据/材料里出现”和“无单位”检查；
  取数只从数值捕获组提取（`R2`/`χ2` 标签里的 `2` 不会混进豁免集合）。紧跟 `±` 的离散度数值、百分比和计数名词（samples/participants/events 等）不判 `unitless`。

## 4. 各确定性检查清单与误报守卫（`ft.*` 规则）

| 规则 ID | 审查面 | 类型 / 严重度 | 判定条件与误报守卫 |
|---|---|---|---|
| `ft.abstract_body_conflict` | 事实核验 | 事实错误 / high 或 medium | 摘要与正文（结果/结论节）同一指标的上下文内容词匹配、单位族一致（`%` 与 `percentage points` 不混比）、修饰语（adjusted/unadjusted、时间点）相容；且正文匹配候选自成一个数值簇而摘要值不在舍入容差内。**若正文有任一匹配值相符则不报**；裸整数（年份、计数）和统计豁免值跳过 |
| `ft.arm_sum_mismatch` | 事实核验 | 事实错误 / high | 同一句随机分组总人数与括号内两组数之和（或 “X to A and Y to B” 两臂加总）不符；整数计数容差 0 |
| `ft.sample_accounting_impossible` | 事实核验 | 事实错误 / high | 分析人数 > 随机分组（或入组）总人数；句中明确说明合并外部队列（pooled/external cohort）时跳过 |
| `ft.sample_total_cross_location` | 事实核验 | 事实错误 / high | 摘要与正文的随机化或分析总数各自唯一明确且互不相等（两侧都非子组/每组未乘值时才比较） |
| `ft.percent_count_mismatch` | 事实核验 | 事实错误 / medium | `count (pct%)` 对管道表格上方唯一列分母 `n=`，或 `X of Y (P%)` 显式分数百分比复算超出末位容差；分母不明确一律不算不报 |
| `ft.citation_not_in_reference_list` | 引用支持 | 事实错误 / high | **仅在参考文献表可靠解析时**（≥3 条且解析字符覆盖参考文献块 ≥50%）报告正文引用编号或作者—年份在列表中不存在；否则整条列入 `pending_review`（不逐条报假引用）。无引用标记或只有题名重合不足不报 high |
| `ft.reference_not_cited_in_text` | 引用支持 | 规范问题 / low | 文后 ≥3 条、正文 ≥3 处引用且样式一致时，汇总为**一条**低严重度规范提示（附未匹配条目原句列表） |
| `ft.citation_support_mismatch` | 引用支持 | 证据不足 / medium | 输入提供了被引文献原文/摘要或案例文献记录，正文以明确效果结论句式（`demonstrated/showed...`）援引，而被引可核查文本含明确无效应/无关联结论且无任何正向显著效应结论句；附正文引文 + 文献侧逐字原句 + 来源定位与不确定性说明 |
| `ft.t_p_inconsistent` / `ft.f_p_inconsistent` / `ft.chi2_p_inconsistent` | 统计报告 | 事实错误 / high 或 medium | 由 `t(df)`/`F(d1,d2)`/`χ²(df)` 实算 p 区间与同句/邻近 p 报告不相容；同一统计参数组合多次出现合并为一条并附 `occurrences` 多位置 |
| `ft.ci_excludes_estimate` / `ft.ci_bounds_reversed` | 统计报告 | 事实错误 / high 或 medium | 点估计落在自身 CI 外（high）或 CI 下限 > 上限（medium）；CI 括号内 `to`/逗号分隔均可 |
| `ft.p_reported_as_zero` | 统计报告 | 规范问题 / low | `p = 0` / `p = 0.000`（后无其他数字或小数点）汇总为一条低严重度规范提示；`p = 0.00023` 绝不触发 |
| `ft.significance_claim_conflict` | 统计报告 | 事实错误 / high 或 medium | 摘要/结果/结论同一句显式声称统计显著（排除 not/no/non- 否定语境）却报告 `p > α`、`p = v`（v 超容差 > α），或在 α=0.05 且唯一 95% CI 跨 0 且无 `p<α` 证据时记冲突（每句最多一条） |
| `ft.significance_cross_section_conflict` | 统计报告（交叉事实核验/论证链） | 事实错误 / high | **跨章节口径夸大**：方法/摘要明确写出 primary outcome（主要结局）名称，结果节该主要结局报告非显著（`p > α` 或 95% CI 明确跨 0 且无 `p<α`），而结论或摘要结论句对同一主要结局使用非否定的 `significantly`/`statistically significant` 宣称（排除 `secondary`/`exploratory` 与显式 `p<α` 句）。合并为一条并附结论引文与结果节对照引文；非显著干净稿用 `associated with` 不触发 |
| `ft.ci_reporting_gap` | 统计报告 | 规范问题 / medium 或 low | Results 有 p 检验但整段（含表格行）完全没有 CI：同时无 SE/SD/± 精度信息时 medium，有 SE/SD 时 low；明确写为报告缺口 |
| `ft.comparative_design_no_comparator` | 方法设计 | 证据不足 / medium | 文中自报 RCT 但 Methods 与 Abstract 全文检索不到 control/comparator/placebo/sham/usual care/对照组 等；`basis` 明确说明可能是以专名描述对照，需人工确认，不直接断言没做对照 |
| `ft.causal_overreach` | 论证链（交叉方法设计） | 证据不足 / high（结论/摘要结论）或 medium（讨论强断言） | 观察性/横断面/病例对照等设计且无因果识别策略（IV/DiD/PSM/自然实验/孟德尔随机化等）时，结论或摘要结论出现无 hedging、非否定、非未来研究展望、非纯引述外部文献的明确因果动词句；附 `design_evidence` 设计原句 |
| `ft.universal_overgeneralization` | 论证链 | 证据不足 / medium | 结论出现 “all patients should receive / should replace standard care” 等明确普遍替代性临床推荐 |
| `ft.ethics_statement_reporting_gap` / `ft.animal_ethics_reporting_gap` | 学术规范 | 规范问题 / medium（动物 low） | 正文显示人类受试者招募/调查/干预且全文无伦理审批/IRB/知情同意表述（公共去标识数据库二次分析且无需人类受试者场景谨慎）；动物实验无动物伦理声明为 `ft.animal_ethics_reporting_gap`（low）。`basis` 明确写“报告缺口，不证明未获批准” |
| `ft.data_availability_missing` / `ft.competing_interests_missing` / `ft.limitations_missing` | 学术规范 | 规范问题 / low | 全文稿检索声明或局限表述未命中；数据可用性识别除 `data are/is available`、`availability of data` 外，还覆盖 `Data availability` 标签、`data/dataset ... available/included/deposited/supplementary`、`included as supplementary files`、`available from/on/upon the corresponding author` 与中文 `数据可用性/数据已公开/数据见补充材料/可向作者申请` 等等价表述；仍缺失时定 `low`，不阻断 `clean` 状态，也不推断数据不可获得 |
| `ft.section_heading_missing` | 学术规范 | 规范问题 / medium 或 low | `source_scope=full_article` 且 Methods/Results 等核心节标题在别名/合并/连排规则下仍缺失；Methods/Results 且长文（≥8000 字符）为 medium，其余 low；`defect_class` 为 `reporting_or_extraction_gap` 提示先查抽取 |
| `ft.sample_size_justification_gap` / `ft.research_question_reporting_gap` | 方法设计 / 论证链 | 规范问题 / low | 仅对 RCT 提示样本量估算检索缺口（排除“未报告=样本不足”误判）；研究问题/目的识别覆盖 we aim/ask/test(ed)(whether)/investigate/examine/hypothesize/evaluate/conducted...to、this study/paper/work aims/tests/investigates...、purpose/objective of this study、Objective/Purpose/Aim 行内标签或独立标题段、标题问句或目的式标题，以及中文 `研究问题/目的/目标`、旨在、本研究拟（排除“拟合”）、探究/探讨/检验/测试/考察 后仍缺失才给 low 提示 |
| `ft.funding_statement_suggestion` / `ft.contributions_suggestion` | 学术规范 | 建议 / low | 资助与作者贡献声明在部分期刊放投稿系统而非正文，因此只进 `suggestions` 建议区，不进 `audit_report` 确认问题 |

`qualityrun.py` 中的 `pqa.*` 规则全部保留用于旧显式 spec 调用（本包另修复其因果结论只查末句导致漏检的问题，详见 `references/legacy-routes.md`）。
`sections.py` 中的 `pd.*`/`struct.*`/`rd.*` 旧规则也保留入口，其中高误报默认项已收窄或改为显式 opt-in（见 `references/legacy-routes.md`）。

## 5. 引用支持核验的边界与不确定性写法

- **文献表闭合（确定性、可判真伪）**：数字引用 `[1]`、`[1,2]`、`[1-3]`（展开区间，排除数组下标 `A[1]`、数学区间 `[0,1]` 与赋值右侧）和作者—年份引用
  （叙述式 `Smith et al. (2020)`、括号式 `(Smith, 2020; Lee & Kim, 2021)`，排除月份、`(IRB 2024-031)`、`(EC-2022-118)` 等批准号/基金号、非作者大写缩写）映射到文后条目。
  参考文献解析支持 `[1]`、`1.` 编号、无编号作者—年份条目（含跨行折行、标题后折行与末尾 DOI 无句点情形）、`\bibitem`，以及 `References 1. ...` / `References: [1] ...` 标题与首条文献连排的形式。
  完全没有可识别的 `References`/参考文献 标题行时不强行把正文末尾普通段落切成文献条目（避免误切），此时引用闭合检查整体转为一条 `pending_review` 待复核项；条目解析覆盖率不足 50% 时也自动降级到待复核而不是批量报假引用。
- **文献内容支持（证据分级）**：
  - 有文献原文/摘要（随附文件匹配或 case.json 附 `abstract`/`claim`/`text`）：抽取文献侧逐字原句，与正文论断句做主题实体词重合与“明确效果断言 vs 摘要明确无效应且无正向效应句”对照，保留双侧引文。
  - 无文献原文/摘要：**引用在文献表中找到只证明书目闭合**，`citation_checks.support_status` 标为 `bibliographic_match_confirmed_external_source_not_supplied`，不判支持也不判不支持。
    只有当句子是明确引述结论句式（如 `According to...` 或 `X et al. (2020) showed/demonstrated...`）且论断内容词与文献题名完全无重合时，才生成少量（最多 5 条）`pending_review` 待复核项，给出论断原句与文献条目原句供人工核对。

## 6. 依赖、版本与降级承诺

- Python ≥3.9（本地测试 Python 3.14.2）。核心规则、引文解析、覆盖矩阵与全部统计重算 **只用标准库**（`math`、`statistics`、`re`、`json`、`zipfile`、`xml.etree.ElementTree` 等），无第三方安装步骤。
- PDF 文字提取按环境资源说明惰性尝试 `pymupdf`/`fitz` → `pypdf` → `pdftotext`（本地 PyMuPDF 1.28.2 实测）。三者都不可用时：若 `case.json` 内联文本或同目录 `.txt`/`.md` 可用则照常审查，否则写 `undetermined` 部分交付与 `not_checked` 说明并 **exit 0**。
- 本包代码不 import `statsmodels`；scipy 只在维护者验证脚本/测试中用于交叉核对（可选，不存在时跳过交叉核对测试）。
- 所有入口不抛 traceback 给调用方：
  - `audit_case.py` 先写部分交付再算完整结果；单阶段异常隔离到 `limits` 与 `checked.stages_failed`，进程 exit 0。
  - 旧 `secrun.py` / `qualityrun.py` 保留原退出码约定（`0/3/4/5`），供旧测试与显式调用使用。

## 7. 外部公开规范来源（维护时在线查阅，非运行时依赖）

本包不联网运行、不在审查时请求外部网页；以下公开资料仅在设计与文档撰写时查阅，作为口径依据：

- **Harbor RewardKit Judge Criteria**（https://docs.harborframework.com/rewardkit/judge-criteria）：文档确认 judge 按配置读取 `files` 中的文件评分（binary/likert/numeric/rubric 归一化），并提供注入防护 `guard`（`"penalize"` 模式下被判注入的文件可得 0 分）。据此本包所有交付物只写审查工作成果，不写面向评审的指令性语言，并用测试断言 `result.json` 与 `review_report.md` 不含 `judge`/`grader`/`评分点`/`满分`/`请给` 等字样。
- **EQUATOR / CONSORT 报告规范说明**（https://www.equator-network.org/reporting-guidelines/consort/）：EQUATOR 明确报告指南衡量的是报告完整性（“well reported”）而非研究设计与实施质量（“well designed”）；CONSORT 面向随机试验的报告（样本量、随机化、盲法、受试者流程、效应估计与精度如 CI、危害、局限与外推性）。这直接支持本包“未报告 ≠ 方法做错”的类型与严重度分离（`reporting_gap`/`norm_issue` 与 `method_defect` 分开，缺精度 CI 定为规范报告问题而非统计方法无效）。
- **STROBE 观察性研究报告清单页**（https://www.strobe-statement.org/checklists/）：确认 STROBE 为队列、病例对照与横断面研究提供报告清单且属于报告指南而非研究质量打分工具（具体条目在 PDF 附件中，本次未下载 PDF 故不声称逐条引用其编号）。据此观察性研究与 RCT 的适用性分开判断（如样本量功效提示只对 RCT 默认提示，伦理与因果检查按设计适用性触发）。
