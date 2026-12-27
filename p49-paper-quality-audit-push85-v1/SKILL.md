---
name: paper-quality-audit
description: >
  论文质量审查（全文证据化审查）：一条命令直接读取 case.json、task.md 与实际稿件（PDF/TXT/MD/TEX/DOCX），
  产出覆盖 case 声明检查项与六类审查面（事实核验、引用支持、方法设计、统计报告、论证链、学术规范）的
  /app/output/result.json 和中文 review_report.md；每条问题附逐字原文引文、页码/节定位、缺陷类型
  （事实错误/证据不足/规范问题/建议）、相称严重度、判断依据与可执行修改建议；未报告只记缺口不判做错，
  统计量实算复算带舍入容差，引文—文献逐条对照，干净稿不强行判缺陷（no forced defect verdicts）。
  Use when asked for 论文质量审查、稿件质量审查、全文质量/引用支持/事实一致性/方法或统计审查、
  pre-submission paper quality audit；保留 secrun/qualityrun 旧结构化入口。不用于翻译、润色、查重或投稿排版。
---

# paper-quality-audit（论文质量审查）

三条原则贯穿全流程：

1. **交付物优先**：预算 64 次模型请求 / 900 秒，第一次工具调用就跑主命令，先落盘诚实 partial `result.json`，再自动覆盖为完整结果。
2. **证据可回查**：每条确认问题都带原稿逐字引文、页码/节/句定位、判断依据和修改建议；不靠整篇泛评，也不编造文献或数据。
3. **无预埋缺陷意识**：案例明确 `no forced or planted defect verdicts`。核查后没问题就写 `pass`/`clean` 并列出查过什么与正面证据；把“未报告”与“做错了”、把“待复核”与“确认问题”严格分开。

## 主工作流（只做产出交付物的 3 步）

### 第 1 步：一条命令完成全文审查并落盘交付物（不要手写大 spec）

```bash
python -B /skills/weekly-skill/scripts/audit_case.py --case /input/case.json --out /app/output --work /app/work
```

- 如果本 Skill 不在 `/skills/weekly-skill`（例如当前目录就是 Skill 根目录），把脚本路径换成实际的 `scripts/audit_case.py`（如 `python -B scripts/audit_case.py ...`）。
- 该命令自动完成：读取 `case.json` 的 `case_id` 与 `output_contract` → 立即写部分 `result.json` 和 `review_report.md` → 自动定位并抽取稿件全文（PDF 惰性尝试 `pymupdf`→`pypdf`→`pdftotext`，无需预抽文本层）→ 解析 `task.md`/`case.json` 声明的检查项 → 运行确定性全文检查 → 输出完整 `result.json`（含 `output_contract` 全部键与 `case_id`）和 `/app/output/review_report.md`。
- 脚本**始终 exit 0**（降级或部分结果也在 JSON 的 `status`、`result_status` 与 `limits` 中诚实说明），不会因非零退出码诱导你反复重试。
- 可选补充参数（按需加在同一条命令上）：
  - `--manuscript /path/to/paper.pdf`：显式指定主稿路径（可重复；`case.json` 没写路径时脚本本来就会扫描 `/input` 找主稿）。
  - `--reference /path/to/cited_paper.pdf`：指定被引文献原文/附件文本，用于核对“引用是否支持论断”（可重复）。
  - `--task /path/to/task.md`：`task.md` 不在默认搜索位置（`/input/task.md` 或 `case.json` 同目录）时指定。

**不要做的事**：不要手工拼写数百行 `spec.json`，不要逐个改 `result.json` 字段，不要去读 `scripts/sections.py` 或 `scripts/ft_checks.py` 源码——那会直接吃掉你的模型请求和 token 预算。

### 第 2 步（推荐，预算允许时一次完成）：读压缩摘要，补语义判断后合并重跑一次

第 1 步已经在 `/app/work/review_digest.json` 写好了**压缩审查摘要**（识别出的研究设计、章节与页码、参考文献清单、覆盖矩阵 `check_id`、确定性发现及编号、待复核项、notes 格式示例），并在 `/app/work/manuscript_by_page.txt` 写好带 `===== PAGE n =====` 标记的全文文本。

1. 读 `/app/work/review_digest.json`，再按需回读 `manuscript_by_page.txt` 的相关段落（不要整篇反复重读）。针对机械规则难判的语义问题做补充：
   - 被引文献主张与本文论断是否对应（若案例附带被引文献文件，脚本已做自动对照；你也可用上下文判断补充）；
   - 方法选择是否适合研究问题、抽样/独立性/混杂等方法设计缺陷（区分“设计本身不合适”与“报告没写全”）；
   - 论证链断点、循环论证、结论是否回应引言问题、期刊特定规范要求。
2. 把少量条目写进一个小 JSON 数组 `/app/work/review_notes.json`（每条一行短对象，总量控制在 30 条内；完整字段见 `references/output-schema.md`）：

```json
[
  {"kind": "finding", "finding_type": "insufficient_evidence", "severity": "medium", "category": "引用支持", "quote": "原稿逐字原句", "finding": "具体问题一句话", "basis": "判断依据", "suggestion": "不编造事实的修改建议"},
  {"kind": "facet", "id": "覆盖矩阵的 check_id", "status": "pass", "rationale": "已核对哪些原文位置、结论为何通过"},
  {"kind": "dismiss", "id": "要排除的确定性候选编号如 F003", "reason": "回原文核实后不构成缺陷的具体理由"}
]
```

- `finding_type` 四选一：`factual_error`（事实错误，如数值前后矛盾、引用文献不存在）、`insufficient_evidence`（证据不足，如夸大因果、文献不支持论断）、`norm_issue`（规范问题/报告缺口，如缺伦理或数据可用性声明）、`suggestion`（建议性意见，自动归入建议区，不算确认缺陷）。
- 纯报告缺口（`finding_type: "norm_issue"` 且不带单句引文）建议加 `"defect_class": "reporting_gap"` 和 `"searched_scope": "已检索的章节范围"`，即可不写 `quote`。
- `quote` 尽量复制原稿逐字句。即使多了空格或轻微出入，引擎会自动定位并对齐；对不上原文的实质论断**不会**被当成稿件缺陷，而是自动转入 `pending_review`（待复核），不会把干净稿误判为 `blocked`。
- 然后重跑第 1 步的同一条命令，末尾加 `--notes /app/work/review_notes.json`（本地实测约 0.1–0.4 秒）。引擎自动去重、逐字回查、更新覆盖矩阵与 `result.json` 和 `review_report.md`。**切勿手工编辑 `/app/output/result.json`。**

### 第 3 步：一次验收即交付（不循环打磨）

确认 `/app/output/result.json` 存在、`case_id` 与 `case.json` 一致、`output_contract` 点名的每个键都在其中。预算用到一半或剩余请求少于 10 次时**立刻停止**补写 notes——当前 `result.json` 与 `review_report.md` 早已完整落盘，直接结束即可。

## 输出结构与题面口径对应

字段完整说明见 `references/output-schema.md`（按需查阅，主流程不读也能跑通）。核心键：

| 题面要求 | `result.json` 键 | 内容 |
|---|---|---|
| 审查报告 | `audit_report[]`（另存于 `output_contract` 同义键） | 只放**确认**的稿件问题：每条含 `id`、`category`（六类审查面）、`finding_type_zh`（`事实错误`/`证据不足`/`规范问题`）、`severity`（`high`/`medium`/`low`）、`location`/`locator`（页码+节+句）、`quote`（逐字引文）、`basis`（依据与复算）、`suggestion`（修改建议） |
| 依据与边界 | `evidence_and_boundaries` | 逐字引文集、正面对照证据 `positive_evidence`、复算记录 `material_evidence`、待复核明细 `pending_review`、未检查说明、驳回留痕与适用边界 |
| 结果状态 | `result_status` | `pass`/`problems`/`pending`/`not_checked` 及中文键 `通过`/`问题`/`待复核`/`未检查`（按 `check_id` 互斥划分），另有 `confirmed_finding_ids` 与 `status`/`status_reason` |
| 检查项逐项结论 | `facet_matrix`（同内容别名 `review_facets`、`check_coverage`） | 先逐项列出 `case.json`/`task.md` 声明的检查项（保留其原 `id` 和 `name`），再补齐未覆盖的审查面；每行有 `status`（`pass`/`issue`/`pending_review`/`not_checked`/`not_applicable`）、`status_zh`、`basis` 和正证引文 |
| 六类审查面覆盖 | `six_facets` | 固定六行：事实核验、引用支持、方法设计、统计报告、论证链、学术规范 |
| 顶层摘要与状态 | `summary`、`status`、`overall_assessment` | 顶部直接给出检查面计数、确认/待复核/建议数量、最严重发现（含引文）和一句话结论；`status` 取 `clean`/`review`/`blocked`/`undetermined` |
| 引用逐条对照 | `citation_checks` | 每条正文引用对应哪条文后条目（含条目原句与定位）及支持核验状态；外部文献未给原文时只记边界，不臆断不支持 |

## 严重度与类型口径（与缺陷性质相称）

- `high`：动摇主结论或核心事实/引用真实性（如摘要与正文核心数值冲突、样本账目不可能、确认的假引用/不在文后列表的引用、非实验设计结论明确因果越界、统计量与 p 冲突且改变显著性）。对应 `status = blocked`、`grade = major_revision`。
- `medium`：影响结果解释或重要规范完整性（如不改变显著性的 t–p 不一致、百分比—计数不符、人类研究缺伦理声明、`citation_support_mismatch` 等）。对应 `status = review`、`grade = minor_revision`。
- `low` 规范问题与 `suggestion` 建议：单独列出并给出依据；仅有 low 或建议时 `status` 仍为 `clean`（`通过`），不会把预印本/期刊格式差异或轻微提示拔高成需要大修。
- **未报告 ≠ 做错**：所有“没检索到声明/统计细节”的条目 `defect_class` 均为 `reporting_gap`、类型为 `规范问题`，`basis` 写明检索过的范围，绝不写成“作者未做该实验/未获批准”。
- **统计量豁免与舍入容差**：p、t、df、n、CI 上下界、SD/SE、效应量（r/R²/Cohen's d/OR/HR 等）与 α 不做单位或图值包含检查；复算比较计入末位舍入/截断区间。
- **引用防误报闸**：参考文献表解析覆盖率 <50% 或列表未定位时，不逐条报“假引用”，只列待复核；仅有文献题名而缺原文时，语义支持疑点只列 `pending_review`。

## 最小调用示例（EXAMPLE ONLY，合成数据）

包内 `examples/` 提供一套完整合成干净案例（全部标注 `EXAMPLE ONLY`，非正式案例、无预制正式答案），说明见 `examples/README.md`：

```bash
python -B scripts/audit_case.py --case examples/case-fulltext-example.json --manuscript examples/manuscript-clean-example.txt --out out_example --work work_example
```

本机实测该命令约 0.1 秒完成，输出 `status = clean`，`audit_report = []`，覆盖矩阵 6 行（5 个声明检查项全在，另补齐论证面）状态全为 `pass`；完整真实输出已原样保存为 `examples/result-fulltext-example.json` 与 `examples/review-report-example.md`。

## 常见异常与降级（脚本已内置，按表理解结果即可）

| 情况 | 脚本行为（不抛 traceback） |
|---|---|
| PDF 无文字层或部分页无文字层 | 依次尝试 pymupdf/fitz、pypdf、pdftotext；仍缺文字的页码写入 `limits` 与 `sources`，相关检查不伪造结论。整份不可读时 `status = undetermined`、检查项标 `not_checked`。可用环境 OCR 工具先产出文本再 `--manuscript /app/work/ocr.txt` 重跑 |
| 图片像素/图表曲线不可直接读取 | 题注与正文数值交叉核对照常执行；像素读数不在自动判错范围，`limits` 如实声明该边界（不把图读不出写成论文缺陷） |
| 参考文献列表抽不出或格式太碎 | 引用不逐条报 `unknown_source`/假引用；合并写一条待复核项说明检索范围与覆盖率，避免抽取缺口淹没报告 |
| 稿件很长或分多个附件 | 引擎本地一次性索引全文（毫秒级），`--manuscript` 多次传入会按顺序合并主稿部分；其他候选 PDF 自动作为文献原文候选池 |
| `case.json` 损坏/缺字段或无 `output_contract` | 记录 `limits`，用文件路径发现稿件继续审查，输出默认三段字段（`audit_report`/`evidence_and_boundaries`/`result_status`）与可识别的 `case_id` |
| 缺第三方库 | 统计函数、DOCX 解包、引文解析均为纯标准库；PDF 库全无时若存在文本稿仍照常审查，否则给诚实的 `undetermined` 结果并 exit 0 |

## 历史结构化入口（仅在任务明确要求旧 spec 契约时使用）

- `python -B scripts/secrun.py --spec spec.json --out out_dir --section paper_draft`（同样支持 `structure_logic`、`longdoc`、`results_discussion` 等 `sections.py` 原有 14 个 section）。
  现在直接输出非 `null` 的 `audit_report`、`evidence_and_boundaries`、`result_status` 和 `review_report.md`；退出码保持 `0/3/4/5`。
- `python -B scripts/qualityrun.py --case /input/case.json --manuscript paper.pdf --out out_dir`（十一维 `quality_assessments` 输入模式）。
  `legacy_sections` 现也支持 `results_discussion`；修复了因果结论只看末句漏检的问题；退出码保持 `0/3/4/5`。

这些旧入口已经同步做了误报治理，但正式全文审查仍优先用 `audit_case.py`（省请求、自动读全文与契约）。旧规则默认开关的逐项变化（`value_not_in_figures`、`unitless_number`、`figure_caption_mismatch` 改为显式 opt-in 等）与旧规则索引见 `references/legacy-routes.md` 和 `references/legacy-rules.md`。

## 依赖与适用边界

- 仅假设环境提供 Python 3.9+ 标准库和题面列出的 PDF 工具链（本地以 Python 3.14.2、PyMuPDF 1.28.2 实测）。核心统计与规则不依赖 numpy/scipy/statsmodels。无需安装任何包。
- 适用范围：单篇论文/学位论文/科研全文的整体结构、事实一致性、引用支持、方法设计、统计报告、论证链与学术规范审查。
- 不适用：润色改写、语言翻译、查重比对、投稿排版或代替期刊作出接收/拒稿决定（`publication_decision` 固定为 `null`）。作者可以照报告回查原句和复算过程后自行修订。

## Optional（维护者自测用，正式案例运行时禁止执行本节的测试/bench）

以下命令只供开发维护者验证包质量，**绝不是审查工作流的必经步骤**。评测 Agent 在正式案例中不要运行它们（它们只验证本地合成夹具，不审查 `/input` 的稿件）。详情见 `references/validation.md`：

```bash
python -B -m unittest discover -s tests -v
python -B scripts/bench_quality.py
python -B scripts/bench_draft.py
python -B scripts/bench_sections.py
```
