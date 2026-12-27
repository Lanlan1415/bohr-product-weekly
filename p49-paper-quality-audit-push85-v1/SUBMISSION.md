# paper-quality-audit 提交说明（push85-v1）

> 本包基于历史版本 `p49-paper-quality-audit-v2` 的完整副本改进，未改动原包任何文件，未改动 `GITHUB_URL.txt`。
> 文中所有测试数字均来自本机真实运行的单元测试、自带 bench 或明确标注 `EXAMPLE ONLY` 的本地合成稿件；
> 它们不是 Harbor 平台分数，也不冒充正式案例结果。平台端到端 DeepSeek Harness 表现未在本地运行，由平台统一评测记录。

## 一、好任务

### 解决什么真实问题

投稿前、同行评审或项目结题时，作者需要的不是一段“结构完整、论证较充分”的泛泛评语，而是一份能回到原句核对、能直接交办修改的问题清单：
哪一句摘要数值和正文表不一致、哪一处引用不在文后文献表或文献本身不支持该论断、哪个检验的 t 值算不出报告的 p 值、哪个非实验设计的结论写成了因果、哪些声明属于规范缺口。
难点集中在三点：跨章节一致性与统计复算繁琐、论断—被引文献对照容易张冠李戴、审查工具把正确文本或“未报告”误判成硬伤导致误报失控。

### 输入、输出、完成标准与边界

- **输入**：运行时 `/input/case.json`（含 `case_id`、`output_contract`、任务自带的检查项声明）、`task.md` 与随附科研材料（PDF 全文直接读取，无需预置文本层；支持 TXT/MD/TEX/DOCX）。只依据实际输入文件与文献材料判断，不按文件名或领域标签补造研究内容。
- **输出**：`/app/output/result.json`（原样包含 `case_id` 和 `output_contract` 全部字段）与人类可读 `/app/output/review_report.md`。
  单条结论区分 `事实错误`、`证据不足`、`规范问题`、`建议` 四类，严重度分 `high`/`medium`/`low`；状态分 `通过(pass)`、`问题(issue)`、`待复核(pending_review)`、`未检查(not_checked)`（另有附理由的 `不适用(not_applicable)`）。
- **完成标准**：题目声明的每个检查项在 `facet_matrix` 中逐项给出结论、依据和定位；题面六类审查面（事实核验、引用支持、方法设计、统计报告、论证链、学术规范）全部覆盖并在 `six_facets` 汇总；每条确认问题的 `quote` 通过空白归一化逐字子串回查；无法确认的事项进入待复核并写明所需证据，材料缺失、无法判断和运行失败分开说明。
- **适用与不适用边界**：适用于科研全文/学位论文的整体质量、结构完整性、事实一致性、引用支持、方法设计、统计报告、论证链与学术规范审查。
  不做论文润色改写、翻译、查重比对或投稿排版，也不代替期刊给出接收/拒稿决定（`publication_decision` 固定 `null`）。

## 二、好作品

### 架构与关键设计（对应已实测的原包失败点）

1. **一条命令直达交付物，0 手写大 spec**：新主入口 `scripts/audit_case.py` 自动读 `case.json`/`task.md`、发现主稿与文献附件、抽取全文并构建页码—行—句索引、解析声明检查项并运行确定性全文检查，直接写齐 `result.json` 和 `review_report.md`。
   它**先写诚实 partial `result.json` 再算完整结果**，所有阶段单独 try/except 隔离，任何异常或输入损坏都降级为带 `limits` 的部分结果并 **exit 0**，绝不向 Harness 抛 traceback。
2. **证据可核验与反假引文门控**：所有 `quote` 直接取自连续文本切片，保证归一化空白后逐字属于原稿；PDF 分页保留页码，非分页源如实给行号而不伪造页码。
   审查员通过 `--notes` 补充语义判断时只需写小 JSON 数组：引文自动做空白/连字符弹性定位与 `difflib >= 0.88` 对齐；对不上原句的实质论断自动转 `pending_review`（不判缺陷、不把干净稿拖成 `blocked`）；支持带理由 `dismiss` 候选并完整留痕到 `dismissed_candidates` 和 `change_records`。
3. **统计量豁免与真实复算**：`scripts/ft_math.py` 用纯标准库不完全贝塔/伽马函数精确计算 Student-t 双侧 p、F、χ² 尾概率（本地与 scipy 交叉核对最大误差约 1e-12 量级）。
   比较时计入统计量、自由度末位的舍入/截断区间与报告 p 的 `±1 ulp` 容差，贴边临界只记 `borderline` 日志不报缺陷。检查覆盖摘要—正文同语境数值一致性（带修饰语和时间点匹配）、样本随机化/分析账目与分组加总、表格列分母百分比—计数复算、点估计是否在 CI 内、显著性声明与 p/CI 冲突、p 写 0 规范提示。
   p/t/df/n/CI/SD/SE/效应量/α 一律豁免单位或图值包含检查。
4. **引用双层核验**：书目层确定性核对引用编号/区间 `[1-3]`/作者—年份与文后条目闭合（识别换行折行、DOI 结尾无句点、`\bibitem`、合并标题），并按参考文献块解析覆盖率（<50% 或列表缺失时只列待复核、绝不批量报假引用）防误报。
   内容层在输入附带文献原文或案例给摘要/主张时做**正文论断句 vs 文献侧逐字句**对照，发现“正文明确宣称文献证实效应、文献可核查文本明确报告无效应且无正向效应句”时给出双侧引文与定位；仅有题名时只把强引述且零重合的疑点列为待复核。`citation_checks` 逐条记录对应关系。
5. **case 声明检查项为一等公民 + 六类审查面覆盖**：从 `case.json`（多种常见键名、字典映射或数组、嵌套 JSON）与 `task.md`（JSON 代码块及审查项小节列表）提取检查项，原样保留其 `id` 与 `name`，并补齐未覆盖的六类审查面行；每行给出 `status`/`status_zh`、依据与已核查正证引文。`result_status` 的 `通过/问题/待复核/未检查` 对检查项做互斥完备划分（测试断言集合不相交且并集等于全部矩阵项）。
6. **主文档精简 + 渐进式披露 + 保留历史能力**：`SKILL.md` 从原包 39,751 字节压缩到 14,846 字节（缩减约 62.7%），主编号步骤只描述交付物生产，测试与 bench 明确隔离在文末 Optional 维护小节。
   字段 schema、方法与限制、旧入口与误报治理说明、完整规则表分别放入 `references/` 按需阅读。历史 `secrun.py`（14 个 section）与 `qualityrun.py` 全部保留可用，且同步受益误报治理与契约字段填充（`audit_report` 等不再为 `null`）。
7. **纯标准库统计与降级链，跨格式鲁棒**：核心规则、统计计算、DOCX 解包（标准库 zip+XML）、引文解析不依赖 numpy/scipy/statsmodels；测试包含 `python -B -S`（禁用全部 site-packages）下的 TXT 全流程端到端验证。PDF 按 pymupdf→pypdf→pdftotext 惰性回退，扫描页无文字层只记边界与 `not_checked` 不判论文缺陷。严格排除自身输出/工作目录与 `review_report.md` 等文件名，防止重复运行时把审查报告当论文再审一遍。

### 误报治理（本次第一优先级，含显式旧 bench 断言更新）

原 `sections.py` 高误报规则已在引擎本体治理（因此即使调用方直接跑 `secrun` 也不会误报刷屏）：

- `rd.value_not_in_figures`、`rd.unitless_number`、`pd.figure_caption_mismatch`（值须在题注内）改为默认关闭、显式参数开启（`check_values_in_figures`、`require_units_for_numbers`、`check_caption_values`）；开启时同样豁免统计量、CI 区间界、SD/SE、`±` 离散度与样本计数。
- `pd.uncited_claim` 与 `pd.materials_missing` 仅在材料锚点模式（正文含 `{M}` 标记或显式给非空 `materials`）启用；`pd.unknown_source` 要求参考文献表可用并支持数字区间展开与正文文献区兜底；`pd.citation_mismatch` 默认只看显式 `topic` 而非标题硬判。
- 声明缺失同时查正文原文；章节顺序只按独立标题行且跳过摘要块计算；摘要—正文检查改为数值容差与英文数词归一。
- `structure_logic` 在未传 `diagnosis` 时不报“没给诊断清单”类 high（`diagnosis` 是输出不是输入）；研究问题、结论、局限支持从正文回退提取。
- `qualityrun.py` 修复“结论只看末句导致漏检因果越界”（实测原包因此漏报）、`results in Table` 假因果词、`legacy_sections` 不支持 `results_discussion` 导致静默漏跑。

两处旧 bench 断言了被证实有害的误报，已**显式修改源码并附注释说明**（未悄悄删除测试，且补充了反向守卫）：

1. `scripts/bench_sections.py` 原 `rd_unitless`：断言 `"We observed 7 samples with no change."` 必须报 `rd.unitless_number`（把 7 个样本的计数当成缺单位）。现拆为：
   - DEFECTS 中 `rd_unitless_opt_in`（显式 `require_units_for_numbers=True` 时真正无单位测量值仍检出）；
   - FP_CLEAN 中 `fp_rd_samples_count_default`（默认配置下原句必须零发现），并新增作者—年份引用+散文局限性的零发现守卫 `fp_rd_author_year_limits`。
2. `scripts/bench_draft.py` 原 `caption_mismatch`：断言图数据值不在题注里就报错。现保留该规则的正向测试但显式传 `check_caption_values=True`，同时新增 `fp_real_fulltext_prose` 全文零误报守卫（真实论文无 `{M}` 锚点、无 `change_log`、数字引用区间 `[1-2]`、作者—年份引用、摘要块内 `Methods:` 标签、正文内声明，全部必须零发现）。

### 资源与复用

- 目录与脚本地图：`scripts/audit_case.py`（主入口）、`scripts/ft_text.py`（抽取与索引）、`scripts/ft_checks.py`（规则与统计接入）、`scripts/ft_math.py`（纯标准库统计分布与容差）、`scripts/ft_engine.py`（覆盖矩阵、notes 合并与报告渲染）；历史 `sections.py`、`secrun.py`、`qualityrun.py`、`guard.py`、`units.py`、`redline.py` 全部保留。
- 可复用文档与清单：`references/output-schema.md`、`references/methods-and-limits.md`、`references/legacy-routes.md`、`references/legacy-rules.md`、`references/validation.md`。
- 示例：`examples/` 下保留原 6 个示例文件并更新契约示例输出为非空结构，新增 `case-fulltext-example.json`、`manuscript-clean-example.txt`、真实生成的 `result-fulltext-example.json` 与 `review-report-example.md`，统一由 `examples/README.md` 标明 **EXAMPLE ONLY**。无预置正式案例答案、无二进制资源、无凭证。

## 三、好效果

> 以下均为本机（Windows 11、Python 3.14.2、PyMuPDF 1.28.2）真实运行记录；夹具为本地编写的 `EXAMPLE ONLY` 合成稿，非平台正式案例，非平台评分。
> 精确测试项数与 bench 场景数见 `references/validation.md`（与本文件同步核对）。

### 1. 干净全文误报对照（同一篇合成 RCT 全文，约 1.6 万字符，统计自洽、参考文献规范）

| 原包工作流（同一输入实测） | 原包 high+medium 发现数与构成 | 原包 status / 契约字段 | 本改进包同输入输出 |
|---|---|---|---|
| `secrun results_discussion`（自然抽取 Results/Discussion、Table 2 数值、comparisons 等） | **47**（36 high：34 `rd.value_not_in_figures` + 1 `rd.non_significant_claimed_as_effect` + 1 `rd.discussion_uncited`；11 medium：`rd.unitless_number`） | `blocked`，`audit_report`/`evidence_and_boundaries`/`result_status` 全为 `null` | **`clean`，0 条发现**（0 high/0 medium/0 low），三段契约字段均为非 null 结构 |
| `secrun paper_draft`（真实论文自然抽取，无 `{M}` 锚点与修改日志，references 给 title） | **61**（55 high：54 `pd.uncited_claim` + 1 `pd.materials_missing`；6 medium：1 `pd.section_order_wrong` + 4 `pd.declaration_missing` + 1 `pd.change_log_missing`） | `blocked`，三段契约字段为 `null` | **`clean`，0 条发现**，三段契约字段均为非 null 结构 |
| 另一组 `paper_draft` spec（`figures` 带 `values` 但题注未罗列这些数值）下的原包对照记录 | **60**（含额外 2 条 `pd.figure_caption_mismatch` high） | `blocked` | 图值强查题注已改为默认关闭（显式 `check_caption_values=True` 才开启），不误报 |
| `qualityrun` + `legacy_sections=[paper_draft, structure_logic, results_discussion]`（spec 给 `design=experimental` 但未单列 `controls` 字段） | **66**（`pd.uncited_claim` 54、`pd.declaration_missing` 4、`pd.figure_caption_mismatch` 2、`pd.materials_missing`/`pd.section_order_wrong`/`pd.change_log_missing` 各 1、`pqa.comparative_design_no_control` 1——仅因 spec 没填 `controls`，尽管正文有对照组、`struct.no_diagnosis`/`struct.research_question_missing` 各 1） | `blocked`（66 条全为稿件 high/medium），且 `results_discussion` 被列入 `limits` 未运行 | `results_discussion` 纳入 `legacy_sections` 支持；主路径 `audit_case.py` 不依赖手工 `controls`/`diagnosis` 字段，直接读正文，干净稿 0 确认问题 |
| `qualityrun` 精心手工填满 11 维 assessments、controls、声明字段且不跑 legacy | 0（但完全依赖 Agent 手工填满所有字段与逐字引文；引文稍有出入即报 review_process high 并 blocked） | 依赖手工大 spec | 新主路径直接由脚本抽取与复算，无需手工大 spec |

本改进包主命令 `audit_case.py` 在上述干净全文及变体上的实测（且每个 `case.json` 故意不写稿件路径，纯目录发现）：

- 英文作者—年份干净 RCT（TXT）：`status = clean`、`audit_report = []`（确认 high/medium/low 全 0）、建议 0、待复核 0；
- 数字编号 `[1]` 引用干净 RCT（TXT）：`clean`、确认 0、建议 0、待复核 0；
- 干净横断面观察性研究（TXT）：`clean`、确认 0、建议 **1** 条（单独放 `suggestions`，不算缺陷）、待复核 0；
- 多页 PDF 干净 RCT：`clean`、确认 0、待复核 0，引文页码回查全部命中。
- 四者六类审查面全部 `pass`（`status_zh: 通过`），覆盖矩阵每行带具体已查内容与正证引文；旧入口 `secrun` 同 spec 也是 0 发现且契约字段非 `null`。

### 2. 植入真实缺陷的检出能力（不靠预埋结论，同输入只有目标句改动）

原包 `qualityrun.py` 主路径（精心构造其余干净字段的 spec）在 6 个真实植入缺陷上实测**检出 0/6**（6 次全部返回 `status=clean`）：
摘要 8.7 vs 正文 4.1 数值冲突、作者—年份假引用 `(Williams et al., 2024)`、数字假引用 `[9]`、`t(115.2)=3.80, p=0.081` 不相容、横断面结论写 `causes`（后面紧跟未来研究句，触发只看末句 bug）、非显著结果在结论写 `significantly increased`。
原包 `secrun paper_draft` 只在人工提供完全匹配的 `references[].key` 时能检出 `[9]` 的 `pd.unknown_source`，同时额外冒出 `pd.citation_mismatch`、`pd.material_unused`、`pd.section_order_wrong`、`pd.uncited_claim` 4 类附带误报。

本改进包在**完全相同的 6 个植入字符串**上用 `audit_case.py` 端到端 CLI 复跑：**6/6 全部检出**（全部 `status = blocked` 且有 high 确认发现进入 `audit_report`，`quote` 100% 逐字通过回查）：

| 植入缺陷（与原包测试同一字符串） | 原包 `qualityrun` 主路径 | 本包 `audit_case.py` 检出规则（类型/严重度） |
|---|---|---|
| 摘要 MD 8.7 (CI 6.2–11.2) vs 正文 4.1 (CI 2.0–6.2) | 漏检（`clean`，0 稿件发现） | `ft.abstract_body_conflict`（事实错误 / high） |
| 作者—年份假引用 `(Williams et al., 2024)` 不在文献表 | 漏检（`clean`） | `ft.citation_not_in_reference_list`（事实错误 / high；另附逻辑相关的被置换文献未引用 low 提示） |
| 数字假引用 `[9]` 超出 5 条文献表 | 漏检（`clean`） | `ft.citation_not_in_reference_list`（事实错误 / high） |
| `t(115.2)=3.80` 却报 `p=0.081` | 漏检（`clean`） | `ft.t_p_inconsistent`（事实错误 / high，复算 p≈0.00022–0.00024） |
| 横断面结论写 `causes`（后紧跟未来研究句） | 漏检（`clean`，末句取值 bug） | `ft.causal_overreach`（证据不足 / high，附设计原句） |
| 主要结局改为 `p=0.24`、CI 跨 0，摘要与结论却写 `significantly increased` | 漏检（`clean`，只查同句 p/CI 抓不到跨章夸大） | 新增跨章检查 `ft.significance_cross_section_conflict`（事实错误 / high，附结论引文 + 结果节非显著原句） |

除上述与基线一一对应的 6/6 外，端到端与单元测试还额外验证以下植入缺陷/场景全部命中预期规则（合计 11 类端到端用例在 `tests/test_audit_case_push85.py` 中逐一断言通过）：

- 引用不支持论断：随附被引文献 PDF 摘要明确写“无效应/无显著差异”而正文援引其证实显著效果时，检出 `ft.citation_support_mismatch`（`证据不足` / medium），文献来源侧引文在被引 PDF 原页逐字核验通过（`reference_sources_matched=1`）；同一文献内容支持论断时不报。
- 样本账目与数值细节：分组加总≠总人数（`ft.arm_sum_mismatch` high）、分析人数>随机化人数（`ft.sample_accounting_impossible` high）、点估计落在 CI 外（`ft.ci_excludes_estimate` high）、百分比与计数不符（`ft.percent_count_mismatch` medium）、同句显著性声称与 p/CI 冲突（`ft.significance_claim_conflict`）。
- 不误报对照：数字区间 `[1-3]` 正常展开、参考文献列表缺失时不批量报假引用（列待复核）、`p = 0.00023` 不触发“p=0”规范提示。

### 测试、benches 与资源审计数字（最终本机实测）

- 单元测试：`python -B -m unittest discover -s tests` 共 **37 项，37/37 通过（OK）**，其中原包 `tests/test_qualityrun_v21.py` 19 项未改断言全过，新增 `tests/test_audit_case_push85.py` 18 项全过（含低级别缺口等价表述正负向守卫、DOCX/LaTeX 输入与 list/JSON-schema 形式 `output_contract` 测试）。
- 自带 benches：`bench_quality.py` **21/21**，`bench_draft.py` **36/36**（原 35，净增 1 个全文零误报守卫），`bench_sections.py` **57/57**（原 55，净增 2 个守卫；两条有害误报断言已显式更新并附测试），合计 **114/114**（基线 111/111，数量更多且全过），三套 bench 的 clean baseline 均 0 发现。
- 纯标准库运行：`python -B -S`（完全禁用 site-packages）跑 TXT 干净全文端到端，退出码 0、`status=clean`、0 确认发现。
- 包资源限制审计：`python -I playground/audit_skill_package.py` 通过（`valid: true`）；UTF-8 文本文件 **39 个**（≤50），总计约 **1.02 MB**（≤2 MB），最大单文件 `scripts/sections.py` **182,980 字节**（≤500KB），无 symlink、无二进制、无 `__pycache__`。
- 原包完整性与链接：原包 22 个文件 SHA-256 与开工前快照逐一相同（未改一字节）；`GITHUB_URL.txt` 字节级一致。

### 3. 效率、稳定性与公平性说明

- **时间开销**：一条主命令即可产出完整交付。4 个干净全文案例多轮实测进程内审查耗时约 `0.11–0.22 秒`，CLI 子进程含解释器启动墙钟耗时约 `0.30–0.45 秒/次`；增量 `--notes` 合并在同一量级。
- **请求预算对比**：相比要求 Agent 手写 11 维 assessments 或大 `paper_draft` spec 再手工把几十个 finding 合并成 `result.json`（单次响应 16384 token 极易截断并反复重试），本流程第 1 步用 1 次工具调用即得到完整契约产物；第 2 步只需写一个 30 条以内的短 `review_notes.json`（约数百到一两千 token）再跑 1 次命令合并。是否实际减少评测 Harness 的模型请求次数以平台记录为准（本地未模拟 Harness 请求计费）。
- **确定性与契约**：同输入两次 CLI 运行的 `result.json` 字节完全一致（测试断言）；`case_id` 与 `output_contract` 全部键在 clean、缺陷、坏 JSON、空文字层 PDF、缺 case 文件等路径下均存在且核心结构非 `null`。
- **公平对照与增益可验证方式**：本包不在运行时声称平台对比分数，也不生成虚假 benchmark 数字；平台比较由评测器在相同案例与预算下对基础 Agent 与 Skill Agent 分别记录。本地可复核的增益证据全部固化在 `tests/` 与 `scripts/bench_*.py` 中，任何第三方可重跑。

### 未验证事项（如实声明）

- **未在 Harbor 平台 DeepSeek Harness 上运行**：3 个隐藏案例、白板、真实平台得分均未接触也未验证；最终能否达到 85 分以上未验证。
- 外部文献原文未提供时，引用语义支持只能核对到书目闭合与题名线索（按要求标边界或待复核，不强判），不能替代阅读被引文献原文。
- 扫描图像型 PDF 需要先用环境 OCR 工具获得文本层；本包会自动指出无文字层页码而不伪造 OCR 内容。
