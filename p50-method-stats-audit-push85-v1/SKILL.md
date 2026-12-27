---
name: method-stats-audit
description: >
  研究方法与统计审查 Skill：当任务要求对论文全文/科研材料做研究设计、变量定义、统计方法、
  样本量与检验效能、结果报告（以及事实核验、引用支持、方法设计、统计报告、论证链、学术规范）
  的质量审查并交付逐条定位、分型、严重度、原文依据与修改建议的审查单时使用（/input/case.json
  驱动的 Harbor/正式案例）。一条命令读取 case.json 的 output_contract 与检查面声明，自动读 PDF/文本、
  核验原文引文、确定性重算 Welch/Student t、功效（正态与精确 noncentral-t）、多重比较校正并生成覆盖矩阵与
  result.json + review_report.md；再通过小型 review.jsonl 只补模型判断后重跑一次。严格区分事实错误、
  证据不足、规范问题、建议与待复核，未报告不等于做错、不预设预埋缺陷。不负责文献检索综述、全文翻译、
  语言润色、代写审稿结论或投稿决策。Use for methods and statistical review/audit of full manuscripts.
---

# method-stats-audit（研究方法与统计审查）

三条铁律：**没有预埋缺陷假设，没问题就如实写通过**；**未报告 / 材料缺失 / 未检查 ≠ 做错了**（分别记报告缺口、材料缺失或待复核/未检查，绝不判 `blocked`）；**每条意见必须能落回真实原文位置或显式数值输入**，引文必须逐字可核验。

核心分工：脚本负责精确读 PDF/文本、定位行号节名、核验引文、重算数值与生成契约完整的交付物；Agent 只负责方法学判断。**不要手写庞大的 spec**。

## 快速路径（正式案例 3 步走完）

### 第 1 步：读案例标识，跑一条命令先落盘交付物

读 `/input/case.json` 与 `/input/task.md`（只看任务特殊要求与材料位置，不必通读全部规则），然后运行：

```bash
python -B /skills/weekly-skill/scripts/statsrun.py --case /input/case.json --out /app/output --work /app/work
```

若脚本装在当前 Skill 目录而非默认路径，用实际安装根目录替换 `/skills/weekly-skill`。这条命令自动完成：

- 读取 `case.json` 的 `case_id`（原样保留）与 `output_contract`（宽容支持 dict、list、JSON Schema `properties/required/fields`），自动发现并读取案例指向的稿件（PDF 文字层：PyMuPDF → pypdf → pdftotext；无文字层时若有 tesseract 则限时尝试 OCR，仍不可读则诚实降级）或内联文本；也可用 `--manuscript` 指定一个或多个文件、`--input-dir` 指定材料目录。
- 立即写出 **`/app/output/result.json`** 和 **`/app/output/review_report.md`**（人类可读审查单），并在解析前就先落盘一份诚实 partial `result.json`。即使原稿缺失、扫描件无文字、JSON 畸形或某子步骤出错，也 **exit 0、不抛 traceback**，并在 `limits` 与 `boundaries` 写明。
- 同时在工作目录（`--work`）生成供第 2 步快速定位的辅助文件（不入正式交付目录）：
  - `scan_candidates.json`：确定性扫描发现的**待复核候选**（编号 `C01, C02...`，带原句、行号、节名和理由，**不是**已判定缺陷）及扫描摘要；
  - `facet_excerpts.json`：按十一个标准检查面/审查面索引的原文原句与行号（每面最多 12 条，跨节去重）；
  - `manuscript.txt`：带 `--- FILE: 文件名 ---` 分隔头的全文文本，**其行号与 JSON 里所有 `line` 完全一致**。
- stdout 打印紧凑 JSON 摘要：当前 `status`、`severity_counts`、`facet_counts`、待复核候选数、`contract_null_fields`（契约里还没填上值的键名，若有则第 2 步顺手补掉）。

第 1 步结束就已有一份合法、字段齐全、状态诚实的交付物，可直接作为保底；预算紧张时做完第 2–3 步一轮即可，不要反复通读全文或跑自测。

### 第 2 步：只做模型判断，把结论写进一个小文件

根据第 1 步 stdout、`scan_candidates.json`、`facet_excerpts.json` 和 `manuscript.txt`（需要核对具体段落时按节/行只读相关几行），把判断写入 **`/app/work/review.jsonl`**（每行一个 JSON 对象；一行写错只跳过该行并在 `limits` 记行号，不影响其它行）。

**写什么内容**（对照题面五个检查面、六类审查面与 `case.json` 自带检查项）：
- 五个方法检查面与案例声明的每个检查项，尽量各给一句明确结论（`facet` 记录）；六类审查面同步覆盖。
- 扫描候选逐条裁决：核对原句与上下文后确认是问题就 `confirm`，是正常做法/补充材料另有说明就 `dismiss` 并给一句理由；拿不准就**不写它**，保持待复核。
- 确定性脚本不自动判、但方法审稿最值钱的问题，用 `finding` 记录（务必从 `manuscript.txt` 复制逐字 `quote`）：对照设置与设计不匹配、随机/盲法实施偏倚、暴露/结局/协变量定义或编码不一致、切点无依据、样本独立性/伪重复（重复测量或聚类未处理）、模型与结局/分布/数据结构不匹配、确证性多终点未校正却下确证结论、未测混杂下的强因果措辞、图表与正文数值不一致、样本量估算口径不合理或失访处理不当、p 值被解释成原假设概率等。
- 有均值±SD 和 n 时，可用 `check` 让脚本精确复算 Welch/Student t、p、df、CI、效应量（顺便核对报告值）；有多重比较族 p 值时用 `family` 核对校正后 p。

下面是各 kind 的写法示例（**示例 EXAMPLE ONLY**，字段值按你的真实案例替换）：

```json
{"kind":"facet","facet":"研究设计","status":"pass","note":"2.1节声明区组随机、分配隐藏与评估者盲法，主要终点明确"}
{"kind":"facet","item_id":"Q1","status":"pending","note":"补充材料未随附，无法确认该检查项"}
{"kind":"candidate","id":"C01","verdict":"dismiss","reason":"核对上下文为单侧预设检验/表脚注已给df，不构成本质错误"}
{"kind":"candidate","id":"C02","verdict":"confirm","severity":"high","finding":"核对后确认CI包含0但p<0.05描述同一估计量","suggestion":"核对同一估计量的p与CI并更正"}
{"kind":"finding","type":"证据不足","severity":"high","facet":"论证链","quote":"从manuscript.txt逐字复制的原句","finding":"观察性设计却用因果确证措辞，且未控制混杂","basis":"设计为横断面观察，原文无因果识别策略","suggestion":"改为关联表述或补充识别假设与敏感性分析"}
{"kind":"finding","type":"规范问题","severity":"medium","facet":"统计方法","locator":"3 Results 第2段","finding":"全文未见主要分析缺失值处理说明","basis":"已检索2 Methods与3 Results","suggestion":"补充缺失例数、机制假设与处理方式的声明"}
{"kind":"check","type":"welch_t","name":"主要结局组间比较","mean1":24.3,"sd1":3.4,"n1":25,"mean2":26.1,"sd2":3.8,"n2":25,"reported_p":0.08}
{"kind":"family","name":"次要终点族","method":"holm","confirmatory":true,"comparisons":[{"name":"s1","p":0.01,"reported_adjusted_p":0.03},{"name":"s2","p":0.02,"reported_adjusted_p":0.04}]}
{"kind":"field","model":"logistic_regression","outcome_type":"binary"}
{"kind":"contract","key":"reviewer_summary_note","value":"按案例要求补充的总结性字段值"}
{"kind":"pending","facet":"样本量与检验效能","item":"补充材料中的样本量脚本未提供","reason":"材料缺失，无法核对脚本参数"}
```

写小文件的硬性细节（都在代码里强制）：
- `facet` 可写标准 id（`research_design`、`variable_definition`、`statistical_method`、`sample_size_power`、`result_reporting`、`fact_check`、`citation_support`、`method_design`、`statistical_reporting`、`argument_chain`、`academic_norms`）、中文/英文标签（如 `研究设计`、`Research design`、`样本量`）、或 `case.json` 声明的检查项原文/`item_id`。`status` 取 `pass`（通过）/`issue`（问题）/`pending`（待复核）/`not_applicable`（不适用）/`not_checked`（未检查），也接受中文。`pass` 与 `not_applicable` 必须带一句 `note`（或 `checked` 列表、可核验 `quote`）说明依据，否则记为 `not_checked`。
- `type` 四选一：`事实错误`（`factual_error`）、`证据不足`（`insufficient_evidence`）、`规范问题`（`norm_issue`）、`建议`（`suggestion`）。`事实错误` **必须带逐字可核验的 `quote`**；写了 `quote` 但原文找不到，或 `事实错误` 没给 `quote`，该条自动转入待复核而不是冤枉作者。缺失型问题不要编 quote，写 `locator`（查过的范围）与 `basis`。
- 严重度 `high/medium/low`（或 `高/中/低`）须与缺陷性质相称：脚本自动把 `建议` 限为 `low`、`规范问题` 上限 `medium`；真正的数值矛盾、模型-结局冲突、伪重复、观察性强因果等硬伤才用 `high`。
- 数值复算容差已内置：报告位数舍入 + 均值/SD 舍入传播区间 + 组顺序符号约定豁免 + 正态近似与精确 noncentral-t 双口径。只有超出合理舍入与近似容差才判数值不符，正常四舍五入不会误报。
- 也可把 JSON 数组直接写到 `/app/work/review.json`（同样自动读取），或用 `--review 路径` 指定任意 `.json`/`.jsonl` 文件。`check` 中 `type` 用 `"power"` 可算功效（`effect_size`、`nobs1`、`alpha`、`solve` 等），用 `"grim"`（`value, n`）可做整数一致性检查。完整字段见 `references/rules-and-spec.md`。

### 第 3 步：重跑同一条命令，刷新最终交付

```bash
python -B /skills/weekly-skill/scripts/statsrun.py --case /input/case.json --out /app/output --work /app/work
```

默认自动读取 `/app/work/review.jsonl`，覆盖更新 `/app/output/result.json` 与 `/app/output/review_report.md`（幂等，不累积旧 findings）。看一眼 stdout：若 `unknown_candidate_ids`、`unrecognised_candidate_verdicts` 非空或 `contract_null_fields` 有能补的键，改一两行 `review.jsonl` 再重跑一次同一命令即可（最多再一轮，不要陷入调参循环）。输出文件只写工作成果，不写任何面向评审的打分请求或评分承诺文字。

## 输出与任务要求的对应关系（result.json 自包含）

| 题面要求 | `result.json` 位置与内容 |
|-|-|
| 结果总览 | 顶部 `summary`：`status`/`status_zh`、`headline_zh`、`facet_counts`（通过/问题/待复核/未检查/不适用各几个面）、`severity_counts`、`type_counts`（四类发现各几条）、`most_severe`（最严重一条及位置）、`contract_fields` |
| 检查面与声明项覆盖 | `facet_coverage`（五面 + 六面 + 案例自定义检查项，各带 `label_zh`、`status`/`status_zh`、`finding_ids`、`evidence` 与原文摘录 `candidate_excerpts`）；`checklist_coverage`（对 `case.json` 声明的每个检查项原词 `item_text` 一一对应状态与 `finding_ids`）；`method_dimensions[14]`（内部十四面状态） |
| 审查报告 | `audit_report`（与 `findings` 同步）：每条含 `id`、`rule`、`severity`/`severity_zh`、`finding_type`/`finding_type_zh`（事实错误/证据不足/规范问题/建议）、`location`（`file`、`section`、`line`、`reported`、`quote`、`quote_verified`）、`source_quote`、`basis`、`suggestion`、`defect_class`、`reporting_gap`、`facets`、`review_facets` |
| 依据与边界 | `evidence_and_boundaries`：`manuscript_quotes`（已核验引文及行号）、`facet_evidence`、`variables`、`pending_review_items`（待复核明细）、`dismissed_candidates`（已排除候选及理由）、`not_computable`、`boundaries`（`materials_missing` 材料缺失、`cannot_determine` 无法判断、`execution_failures` 运行失败三类分开） |
| 结果状态 | `result_status`：`pass`/`problems`/`pending`/`not_checked` 及对应可读标签与 `status_reason`；顶层 `status` 与 `overall_assessment`（`publication_decision` 固定 `null`） |
| 输入与契约保留 | `case_id` 原样回填；`output_contract` 声明的全部键都在顶层（别名/映射/原值直通/review `contract` 补齐；实在推不出的置 `null` 并在 `limits` 说明，不留缺键） |

`case.json` 检查项宽容匹配字段名：`review_facets`、`facets`、`checklist`、`review_checklist`、`review_items`、`review_aspects`、`checks`、`review_criteria` 等（含一层嵌套 `task/spec/review/audit/requirements/input` 与中文 `审查面/检查面/检查项/审查清单/检查清单/审查要求`）。

### 状态与防误报口径（为什么干净稿不会 blocked）

- `status` 四值：`clean`（无 high/medium 稿件发现；低危建议、待复核与未检查面仍在 `result_status` 如实列出）、`review`（有 medium 稿件发现，如报告缺口）、`blocked`（有 high 稿件发现，须有数值矛盾或原文证据支撑）、`undetermined`（原稿不可读且无足够输入，部分可算结构化结果保留在 `statistical_recalculations`）。
- **自动全文模式默认 `legacy_sections: []`**：旧 `method_stats`/`results_discussion` 模板规则要求手工填齐 `figures[].values`、`limitations[]` 等数组，直接套全文会把“没填数组”误报成“论文没写局限性/图表不一致”。快速路径改用 v2 实算 + 引文核验发现覆盖。需要旧模板时加 `--legacy` 或显式设 `legacy_sections`；旧 `scripts/secrun.py` 与 `--spec` 模式原样保留。
- `rd.value_not_in_figures` 与 `rd.unitless_number` 已在 `results_discussion` 内安全收窄（豁免 p/t/F/df/CI/R²/n/d/g/β/OR/HR/效应量、`.03` 小数写法、CI 紧邻点估计、图表交叉引用编号，图值支持舍入匹配，保留对真正凭空捏造测量值的检出）。
- 自动扫描只在两类严格数学矛盾下直接判 high 事实错误（均附原文引文与行号）：①同句有明确检验统计量（`t(df)=`、`t=`、`Welch t` 等）与可解析 df（`t(df)`、`df =`/`df=`/`df `、`自由度`/`自由度为`、`degrees of freedom` 均识别），计入舍入且双侧与单侧 p 区间均与报告 p（支持 `P`/`p`/`P值`/`P=`/`P：`/`P为`/全角符号）不相交 → `msv.test_statistic_p_inconsistent`；②同句唯一 CI（支持 `至/到/~`、方括号/圆括号、负号连接、中英文标签与上下文置信水平）与唯一 `=` p，区间决策明确不受舍入影响、全文显式声明 α 与 CI 置信水平对应且非纯单侧口径 → `msv.p_ci_decision_conflict`。其余冲突/疑问（`<` 边界、多 CI/多 p 配对、α 未声明或不一致、纯单侧口径、端点舍入触界、区间负号歧义解析失败）一律进候选待复核而不自动判错。缺 df 提示仅在句内与相邻段落/表注都检索不到 `df`/`自由度` 字样时才给**低优先级（low）**候选，确认后也只有 low 严重度；凡可能是“已报 df 但格式未识别”绝不生成 `test_without_df` 误报。`undetermined`/输入不可读不往 `findings`/`audit_report` 塞 high 项（两者为空数组），原因写入 `limits` 与 `boundaries.execution_failures`。
- 正态近似功效与精确 noncentral-t 功效差异只记 `approximation_note` 提示，不作作者错误；观察性设计本身不触发敏感性缺口或问题-设计冲突；logistic+binary、linear+ordinal、线性+模糊 categorical 等可接受搭配不误判模型不匹配。

## 命令参数、旧版接口与最小示例

`scripts/statsrun.py` 常用参数：
- `--case PATH`（别名 `--input PATH`，指向目录时自动取其 `case.json`）：走上述快速路径，**恒 exit 0**。
- `--out DIR`（别名 `--output`，默认 `/app/output` 若存在 `/app` 否则 `out_stats`）：写 `result.json` 与 `review_report.md`。
- `--work DIR`：工作目录（默认 `/app/work` 若存在 `/app` 否则 `<out>/work`），存 `manuscript.txt`、`scan_candidates.json`、`facet_excerpts.json`。
- `--manuscript PATH`（可多次）：额外/指定稿件文件（PDF/TXT/MD/TEX）；`--data CSV`：原始数据诊断 CSV；`--input-dir DIR`：材料搜索目录；`--review FILE`：指定 review overlay；`--legacy`：在 `--case` 下开启旧模板自动 pass。
- `--spec FILE`：原 v2 结构化 spec 接口（保留原 `audit` 语义与退出码 0 clean / 3 review / 4 blocked / 5 undetermined，同时额外写 `review_report.md`）。示例输入 `examples/spec-stats.json`。
- 旧六步分段接口：`python -B scripts/secrun.py --spec examples/spec-contract.json --out /tmp/sec_legacy --section method_stats`（退出码同 0/3/4/5；示例输出形状见 `examples/result-example.json`；`examples/spec.json` 为旧 reproduce 示例）。旧 spec 字段表与旧路由见 `references/rules-and-spec.md` 和 `references/method-and-limits.md`。

最小快速路径示例（**全部为合成 EXAMPLE ONLY 文件**）：

```bash
# 第 1 步（只看确定性扫描与实算）：0 条稿件发现，1 个待复核候选 C01，status=clean
python -B scripts/statsrun.py --case examples/case-example.json --out /tmp/msa_ex1 --work /tmp/msa_exw1
# 第 2+3 步（带审查判断 overlay，JSON 数组形式；也可自行写成 /tmp/msa_exw2/review.jsonl 后不加 --review）
python -B scripts/statsrun.py --case examples/case-example.json --out /tmp/msa_ex2 --work /tmp/msa_exw2 --review examples/review-example.json
```

输入文件：`examples/case-example.json`（指向同目录 `examples/case-manuscript-example.txt` 并声明 `review_facets`、`checklist` 与 `output_contract`）、`examples/review-example.json`（12 个检查面 `pass` 依据 + `C01` 候选排除理由 + 一组 Welch `check` 复算 + `contract` 补值）。本机实测第 2 步结果 `status=clean`、`findings=[]`、12 个覆盖行全 `pass`、`reported_within_rounding=true`、`output_contract` 无 null 字段，真实输出保存在 `examples/result-fastpath-example.json`（标注 `EXAMPLE ONLY`，不冒充正式案例结果）。

## 适用范围、依赖与边界

- 适用：研究设计、变量定义、统计方法、样本量与检验效能、结果报告五个检查面，以及事实核验、引用支持、方法设计、统计报告、论证链、学术规范六类审查面的逐项证据审查。
- 不适用：文献检索与综述、全文翻译、语言润色、代写审稿意见结论、投稿接收/拒稿决策。遇到这几类任务要求时说明边界，不硬套审查单。
- 依赖：Python 3.9+ 标准库即可运行核心重算与规则；`scipy` 可用则加速 F/t 尾概率与精确 noncentral-t 功效，`statsmodels` 可用则优先 `TTestIndPower`（**都非必需**，不可用时诚实降级并写明原因；本机未预装 statsmodels，降级路径已测）。PDF 文字层惰性尝试 PyMuPDF/pypdf/pdftotext；OCR 仅在 `tesseract` 存在时启用。无第三方强制安装步骤。
- 完整规则 ID、review 字段白名单与旧 spec 表：`references/rules-and-spec.md`；数学公式、舍入传播与精确功效口径、方法学参考（SciPy、statsmodels、SAMPL/CONSORT、statcheck）与异常处置表：`references/method-and-limits.md`。

## Optional — 作者本地回归自检（非正式审查步骤，评测运行时请勿执行）

以下 bench 仅用于作者维护验证，绝不放进正式案例编号工作流当必经步骤。运行请用 `python -B`；前四个原 bench 只重写 `scripts/` 下已有的 `report_*.json` 文本报告，新增 bench 的全部产物写入系统临时目录：

```bash
python -B scripts/bench_statsrun.py    # 原 v2 回归：48/48（未改断言）
python -B scripts/bench_method.py      # 原 method_stats 回归：27/27（未改断言）
python -B scripts/bench_reproduce.py   # 原 reproduce 回归：25/25（未改断言）
python -B scripts/bench_sections.py    # 原 sections 回归：54/54（未改断言）
python -B scripts/bench_fastpath.py    # 本轮新增快速路径/零误报/植入缺陷/契约/降级测试（产物全在系统临时目录）
```
