# SUBMISSION — method-stats-audit（研究方法与统计审查 Skill）

## 好任务

**解决的真实问题**：论文进入发表流程前的研究方法与统计审查，是高度依赖原文证据与方法学判断的重复性工作。现实审稿与通用 AI Agent 常见三类失效：

1. 意见空泛、无法回查：只说“统计方法不当”“建议补充样本量说明”，指不出第几节、哪张表、哪一句；引用编号或原句凭记忆转述甚至不存在。
2. 混淆“未报告”“未检查”与“做错了”：把报告完整性缺口当成方法学错误；更严重的是反过来——把可接受做法判成硬伤（例如把 p 值、CI 端点、效应量当作“无单位数字”或“图里没有的数值”去改作者的正确文字），把真正的方法硬伤写成无关痛痒的建议。
3. 新版固定案例的任务约束变了：材料从旧版短摘录变成真实论文全文；每个案例在 `case.json` 里声明自己的具体检查面、类型化发现与证据/修改要求，并明确 **no forced or planted defect verdicts**（没有预埋缺陷，没问题就要如实说通过）。同时评测预算为 64 次模型请求、900 秒、每次响应 16384 token（含推理），让 Agent 手写庞大 spec 再逐段回读 PDF 很容易超预算或写坏 JSON。

**为什么值得做**：一份合格的审查单不是读后感，而是能交给作者逐条回复、第三方能独立复跑核对的交付物——每条意见有真实可核验的原文引文与节/行/表定位、按缺陷性质分类型（事实错误 / 证据不足 / 规范问题 / 建议）并给相称的严重度、给出判断依据与可执行修改建议，无法确认的诚实标待复核，材料缺失、无法判断与运行失败分开说明。

**边界清晰**：本 Skill 只做研究设计、变量定义、统计方法、样本量与检验效能、结果报告五个方法检查面，以及事实核验、引用支持、方法设计、统计报告、论证链、学术规范六类审查面；不做文献检索与综述、全文翻译、语言润色、代写审稿结论或投稿接收/拒稿决策（`publication_decision` 固定为 `null`）。

## 好作品

### 怎么用（3 步快速路径，单命令可重复）

Skill 按标准 Agent Skills 结构注册（根目录 `SKILL.md` 含合法 `name`/`description` YAML frontmatter；平台装到 `/skills/weekly-skill` 后按下述命令调用，本地任意路径同样可用）：

1. 读 `/input/case.json` 与 `task.md`，执行一条命令：
   `python -B /skills/weekly-skill/scripts/statsrun.py --case /input/case.json --out /app/output --work /app/work`
   该命令在重解析前先落盘诚实 partial `result.json`，随后覆盖写出完整的 `/app/output/result.json` 和人类可读的 `/app/output/review_report.md`，并在工作目录生成 `manuscript.txt`（行号与 JSON 的 `line` 完全一致）、`scan_candidates.json`（带 `C01` 编号的候选原句）与 `facet_excerpts.json`（按检查面索引的原句摘录）。
2. Agent 只做方法判断，把结论写进小文件 `/app/work/review.jsonl`（每行一个小 JSON；也支持 JSON 数组文件、`{"kind":"contract",...}` 补契约值）。不需要手写大 spec。
3. 重跑同一条命令即可覆盖刷新 `result.json` 与 `review_report.md`（幂等、确定性）。

### 输入、输出与关键设计

- **输入**：`/input/case.json`（取 `case_id` 与 `output_contract`；宽容识别 `review_facets`、`facets`、`checklist`、`review_items`、`checks` 等及中文 `审查面`/`检查清单` 等字段名）、`task.md`、PDF/TXT/MD/TEX 稿件、可选 CSV 数据。PDF 文字层依次尝试 PyMuPDF、pypdf、`pdftotext`；疑似扫描件且系统有 tesseract 时限时 OCR（前 20 页、单页 15s、总 60s 预算），失败诚实降级。
- **输出**：`result.json` 原样保留 `case_id` 并保证 `output_contract` 所有键存在（支持 dict/list/JSON Schema 三种形式、常见中英文别名映射、案例自带同名非大字段原样直通、`contract` 记录补齐；实在推不出的置 `null` 并在 `limits` 说明）。自包含结构把 `summary`、`case_id`、`status`、`overall_assessment` 与契约键放在最前，含：
  - `audit_report` / `findings`：每条带 `severity`、`finding_type`（`factual_error`/`insufficient_evidence`/`norm_issue`/`suggestion`）及中文原词 `finding_type_zh`、`location`（节、行、文件、原句、`quote_verified`）、`basis`、`suggestion`、`defect_class`、`reporting_gap`；
  - 覆盖双矩阵：`facet_coverage`（五方法检查面 + 六审查面 + 案例自定义项，带状态与候选原文摘录）与 `checklist_coverage`（对案例声明的每个检查项原词一一对应状态与发现编号）；
  - `evidence_and_boundaries`：已核验引文、待复核明细、已排除候选及理由、不可计算项，以及 `boundaries` 下分开的 `materials_missing` / `cannot_determine` / `execution_failures`；
  - `result_status`：通过、问题、待复核、未检查分类列表与 `status_reason`；顶层 `status` 为 `clean`/`review`/`blocked`/`undetermined`。`review_report.md` 同步给不解析 JSON 的读者逐条核对。
- **确定性计算与候选裁决分流**（代码位于 `scripts/statscore.py`、`scripts/textscan.py`、`scripts/statsrun.py`、`scripts/fastpath.py`、`scripts/caseflow.py`）：
  - 精确复算 Welch/Student t（t、Satterthwaite df、精确 p、均值差 CI、Cohen's d、Hedges g）、功效（正态近似 + `statsmodels`/`scipy nct` 精确 noncentral-t）、Bonferroni/Holm/BH/BY 调整 p、Levene/JB/OLS 诊断/Pearson，以及显式 GRIM/DEBIT 整数一致性。
  - 舍入保护：把报告均值/SD 的舍入半单位用 3^4 网格传播到 t/p/CI/d，并计入报告值自身舍入与组顺序符号约定；正态近似与 noncentral-t 精确功效差只记提示不作作者错误；多重比较按原始 p 单调区间传播核对调整 p。
  - 自动扫描只把“同句唯一检验统计量+df 与 p，双侧和单侧舍入区间均与报告 p 区间不相交”直接判为数值矛盾（`msv.test_statistic_p_inconsistent`）；单侧吻合、缺 df、`p = 0.000`、CI/p 疑问、声明未检索到、引用/交叉引用疑似悬空一律只作为待复核候选，由 Agent 用 `candidate` 记录确认或排除（排除理由留痕），未裁决的保持待复核。
  - 证据门槛与严重度校准：模型 `finding` 的 `quote` 经 NFKC/连字符/标点/空白容忍逐字核验，核不上或 `事实错误` 缺引文一律转待复核；`建议` 自动限 `low`，`规范问题` 上限 `medium` 并带 `reporting_gap` 区分报告缺口。旧 `rd.value_not_in_figures`/`rd.unitless_number` 做了统计量与舍入豁免的安全收窄，且在自动全文模式默认不启用要求手工结构化数组的旧模板 pass（旧 `scripts/secrun.py` 与 `--spec` 接口完整保留）。
- **容错与稳定性**：快速路径 `--case` 在所有降级路径均 exit 0、无 traceback；review 文件单行坏 JSON 只跳该行记行号；兼容 UTF-8 BOM/CRLF、JSONL/JSON 数组/分组对象、无 `kind` 记录按字段推断、中文/英文严重度与类型、`C1`/`C01` 编号互认；未知候选编号或未识别 `verdict` 在 stdout 与结果中点名提示。命令 stdout 统一 UTF-8 输出。

### 适用条件、依赖与最小示例

- 依赖：Python 3.9+ 标准库即可跑核心；`scipy`、`statsmodels`（精确功效加速）非冷导入依赖，缺失时回退到纯 Python 分布函数或正态近似并在结果说明（本机无 statsmodels，降级路径已实测）。PDF/OCR 工具缺失时降级为不可读/部分交付说明。包内全部为 UTF-8 文本文件，无符号链接、无二进制、无密钥凭证。
- 可复用资源：完整 43 行 v2 规则对照表（原 40 条全保留 + 新增 2 条数值规则与审查者类型化通用 id）、64 条旧规则 ID 与严重度清单、review overlay 字段白名单见 `references/rules-and-spec.md`；公式容差、方法学来源（SciPy、statsmodels、SAMPL/CONSORT、statcheck）与异常处置表见 `references/method-and-limits.md`。
- 最小调用示例（全部合成 EXAMPLE ONLY）：`examples/case-example.json`（引用 `examples/case-manuscript-example.txt`）、`examples/review-example.json`（JSON 数组形式审查 overlay），以及对应真实本地运行输出 `examples/result-fastpath-example.json`（标注 EXAMPLE ONLY）。运行命令与旧版示例 `examples/spec-stats.json`、`examples/spec-contract.json` 说明见 `SKILL.md`。

## 好效果

### 本地验证（全部为本机真实运行结果，非平台分数）

以下验证均在 Windows 本机 Python 3.14.2、使用 `python -B` 运行，测试临时文件写入系统临时目录（`tempfile.mkdtemp()`），原包 `github_export/p50-method-stats-audit` 未改动一个字节。

1. **原有 bench 全部原断言通过（未删改任何一条旧断言，四个 `bench_*.py` 与原包字节一致）**：
   - `python -B scripts/bench_statsrun.py` → **48/48 pass**（约 5.67s）
   - `python -B scripts/bench_method.py` → **27/27 pass**（约 0.11s）
   - `python -B scripts/bench_reproduce.py` → **25/25 pass**（约 0.12s）
   - `python -B scripts/bench_sections.py` → **54/54 pass**（约 0.13s）
   - 合计 **154/154**。因此 `rd.unitless_number` 收窄是“保留对真无单位数字报警、豁免统计量与交叉引用编号”，不是删规则。
2. **新增快速路径与可靠性 bench**：`python -B scripts/bench_fastpath.py` → **105/105 pass**（约 89.94s，含约百次真实 CLI 子进程端到端调用，产物全部写入系统临时目录）。覆盖：
   - 3 个不同学科构造的合成干净全文（心理学随机双盲 RCT 含 `[1–3]` 区间引用与 Holm 校正、流行病学中文观察性队列、非人体材料科学实验无伦理声明）：第 1 步无 overlay 与第 2 步模型 overlay 后均 **0 条 high、0 条 medium、0 条 findings**，`status=clean`（非 blocked），第 2 步检查面与 `checklist_coverage` 全部通过；
   - 主代理独立抽查句式回归（与代码常量不共用模板的真实写法 A–E 及自洽对照）：A/C/E 的 `Welch t = -2.43，自由度 89.9` 与 `t = -2.43, df = 89.9` 正确解析 df 并自动判 `msv.test_statistic_p_inconsistent`，不再有 `test_without_df` 误报；D 的中文 `95% CI -3.02 至 -0.30，P = 0.21` 自动判 `msv.p_ci_decision_conflict`；B 仍 `blocked`；同数值真值 `P = 0.017` 自洽对照与英文 `(t(28)=2.10, p=0.045)` 均 0 findings、0 候选；另覆盖换行/CRLF、`df=`/`df `/`自由度为`/`df：` 全角、`P值`/`P为`、真单侧 `t=2.10, df=38, P=0.021`（只进候选）与单侧错误 p（仍检出）；
   - CI 写法矩阵 11 种（`至`/`到`/括号/方括号/`–`/U+2212 减号/`~`/`置信区间 95%`/`95%置信区间`/上下文裸 `CI`/OR 比值 CI）在错误 p 下全部自动判冲突并在真一致 p 下全部 0 findings 0 候选；歧义连字符写法只进候选不猜端点；单侧口径、α 不一致、`<` 边界、多 p 配对等豁免只进候选不自动判 high；
   - `test_without_df` 低权限纪律：附近有 `df`/`自由度` 字样（表注或“见附表”）一律不报；真无 df 时只是 `low` 候选，确认后也仅产生 `low` 发现；`status="undetermined"`（畸形 `case.json`、稿件缺失）时 `findings`/`audit_report` 为空数组，顶层与 `summary` 的 `severity_counts.high=0`、`most_severe=null`，原因进 `limits` 与 `boundaries.execution_failures`；
   - 同输入重复运行逐字节一致（确定性、不累积 findings）；舍入与近似守卫（报告均值/SD 舍入引起点值 p 差 > 2e-4 时豁免、整数 df 舍入豁免、精确 noncentral-t 功效不被正态近似误判、非人体论文不报伦理缺口）；
   - 植入缺陷检出（超过 8 类）：除上述数值与 CI/p 矛盾外，还包括 `reported_p` 复算不符、多重比较确证族未校正（medium 报告缺口非 blocked）、伪重复（2 规则）、模型-结局类型不匹配、调整 p 重算不符、缺失人数账目矛盾、GRIM 整数不一致、数据驱动异常值剔除、p 后验概率误读与非显著当等效、观察性因果措辞越界、审查者虚构引文被拦截进待复核；
   - 契约与降级端到端：中文契约键、JSON Schema 契约、list 契约、别名与 `contract` 补值、`case_id` 原样保留；真实 PDF 文字层提取、无文字层扫描 PDF、稿件文件不存在、畸形 `case.json`、`case.json` 文件缺失、CSV 不存在、overlay 垃圾行/坏类型/未知 kind 等，全部 exit 0 且写出非空 `result.json` 与 `review_report.md`；
   - judge guard 与结构全局扫描：对单次 bench 运行产生的全部端到端 `result.json`（109 份）及同名 `review_report.md`（109 份）扫描，0 条面向评审的打分请求措辞（`guard_hits=[]`、`schema_gaps=[]`），所有稿件发现均带非空 `basis`、`suggestion` 与合法 `location`（`unverified_bad=[]`），已核验引文均带行号。
3. **干净稿误报的直接本地对照**（同一合成干净稿，模拟只给原文字段而不手工编齐 `figures[]`/`limitations[]` 数组的旧 `results_discussion` 模板 pass vs 本包快速路径）：
   - 旧模板 pass 在三篇合成干净全文上分别产出 3 条（1 high + 2 medium）、9 条（2 high + 7 medium）、2 条（1 high + 1 medium），合计 **14 条（4 high + 10 medium）**，三篇 `status` 全部 `blocked`（典型规则如 `rd.limitations_missing`、`rd.unitless_number`、`rd.discussion_uncited`、`rd.overclaim`）。前序诊断记录还显示，用原包较完整 “careful” spec 跑合成干净全文曾产生 **63 high + 11 medium**（57 条 `rd.value_not_in_figures`、11 条 `rd.unitless_number`、6 条舍入/正态近似复算差）并整体 `blocked`。
   - 本包快速路径在同样三篇干净稿上：**0 high + 0 medium（总发现 0 条），`status=clean`**。这直接对应题面“把可接受的做法判成硬伤”和“区分未报告与做错”的典型失败点。
4. **效率与主路径精简**：
   - 评测 Agent 无需手写含几十个字段的 spec：第 1 步 1 条命令即产出契约完整的 `result.json` 与 `review_report.md`（示例单次本地墙钟约 1.2s，含解释器启动），第 2 步只写十余行短 JSON（可直接引用预索引好的原句），第 3 步重跑同一命令；第 1 步产物本身已满足诚实部分交付要求。
   - `SKILL.md` 从原包 **597 行 / 44,904 字节** 精简到 **142 行 / 20,261 字节**（减少约 55% 字节量），三条快速路径排在正文最前，完整规则表、旧字段表与方法细节下沉到 `references/` 按需读取，减少读取文档消耗的模型请求与上下文预算。
5. **对比边界与未验证项说明（诚实声明）**：
   - 原包历史平台分数为 81（提交 154575）与 80.6667（同一原包重投 182049，来自主代理提供的历史记录），反映同包重投存在约 0.33 的微小波动，且新版案例说明已改为真实全文、无预埋缺陷——旧规则在真实全文上的误报洪水是掉分主因。
   - 本包本轮**未提交 Harbor 平台、未在正式 3 个固定案例上运行**；基础 Agent 白板输出不在我们手中，因此“相对基础 Agent 的平台涨分幅度/新包 Harbor 具体分数”为**未验证**，这里不作数值承诺。可核验的公平对照方法与指标定义写在 `references/method-and-limits.md` 第四节（定位可核验率、干净稿误报率与严重度恰当率、检查面与案例项覆盖率、复算可复核率与请求轮次），供拿到平台轨迹后按统一口径复核。
   - 脚本/文档一致性已用静态脚本核验（frontmatter、文档中声明路径存在、无凭证样式字符串、无 `__pycache__`），详见交付报告 `playground/push85/p50-method-stats-audit-report.md`（该报告在开发工作区中，不在提交包内）。
