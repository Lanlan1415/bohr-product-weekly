# SUBMISSION — compliance-audit（学术规范与合规检查）

- 题目：`challenge-de9f0708` 学术规范与合规检查（Harbor 自动评分，`harbor_external_verifier`）
- 包目录：`github_export/p51-compliance-audit-push85-v1`（原包 `github_export/p51-compliance-audit` 只读未改，一个字节未动）
- GitHub 公开链接：见本目录 `GITHUB_URL.txt` 第一行（主代理已填写并在未登录状态下匿名 HTTP 核验为 200）。
- **分数诚实声明**：已知历史平台分数为原包 attempt `139540` = **78** 分、另一更新一代 attempt `154577` = **68** 分。本次改进包**尚未提交平台、未运行 Harbor 评测**，因此平台复测分数**未验证**；下文所有效果数字均为本机真实可复跑的命令与合成测试实测值，不预填、不推测平台分，也不访问隐藏案例、白板或评分日志。

---

## 一、好任务

### 1. 问题真实、高频且痛点明确

投稿、结题、答辩或对外发布前，作者必须核对引用真实性/著录一致、伦理审批与知情同意、利益冲突与基金披露、数据与代码可用性、隐私脱敏、第三方图表许可和目标期刊投稿要求。通用 Agent 做这类审查有两个常见失败极端：

- **只给泛泛提醒**（如“建议核对参考文献格式”），没有条目、原文定位、规范依据与可执行修改建议；
- **大面积误报**，把风格差异、学科惯例、“未报告声明”或研究对象本身（如论文研究 ChatGPT 表现）误判成学术不端。

本题进一步存在两个评测契约带来的特殊陷阱：

- **运行时 `/input/` 同时放着 `case.json`、`task.md` 和案例材料**。`task.md` 是任务说明书，里面也有“必须/应当/检查项/输出要求”等措辞。若自动发现逻辑把 `task.md` 或同目录说明文件误当成被审稿件、或误当成期刊投稿指南去套，就会把干净稿件误判为有问题（本包前序半成品及示例目录正踩过这个坑：`author_guidelines.txt` 被自动挂到干净示例上，使 `clean` 变成 `review`）。
- **新版案例为真实全文、自带具体检查面且无预埋缺陷**：题面明确“no forced or planted defect verdicts”，干净稿就必须如实给通过，同时把 `case.json`/`task.md` 声明的检查项逐项给出结论，且 `result.json` 必须含 `case_id` 与 `output_contract` 全部字段。

### 2. 目标、交付标准与适用边界清晰

- **目标用户与时机**：科研人员、研究生、期刊/会议初审助手、科研诚信与合规自查人员在正式提交前做可复跑的预检。
- **输入**：`/input/case.json`、`task.md`（或用户指定的任意 `case.json`），以及内联文本或文件路径给出的稿件 PDF/TXT/MD、可选指南文件、可选比对文献/注册表。
- **交付物与完成标准**：
  - `/app/output/result.json`：保留 `case_id` 与 `output_contract` 全部字段；含 `summary`、审查报告（`audit_report`，亦同步中文键 `审查报告`）、依据与边界（`evidence_bounds`/`依据与边界`）、结果状态（`result_state`/`结果状态`）、16 面覆盖矩阵 `compliance_matrix` 和逐项检查覆盖表 `checklist_coverage`；
  - `/app/output/review_report.md`（及内容相同的 `audit_report.md`）：人类可读报告，按检查项表、风险面表、四类发现计数与逐条证据/依据/严重度/修改建议展开；
  - 每条问题满足四要素：**原文位置与逐字引文、判定依据与锚点、严重度（high/medium/low）、可执行修改建议**，并区分事实错误、规范问题、证据不足与建议性意见；无法确认的标待复核，不适用的与未检查的分开标注。
- **明确不适用**：论文润色改写、代写代投、数据重新分析、实验方案设计、法务或伦理委员会正式意见；无原始图像/数据时不判图像篡改或数据伪造；无目标期刊指南时不虚构期刊硬性条款。

---

## 二、好作品

### 1. 架构与核心方法

本 Skill 采用**“确定性引擎主路径秒级落盘 + 引文核验护栏下的 Agent 语义增量合并”**双层架构，全部主引擎代码仅用 Python 标准库（Python 3.9+，3.14 实测），无需安装第三方依赖。

- **确定性全文引擎**（`scripts/compliancecheck.py` + 扩展规则模块 `scripts/compliance_extra.py`，配套本包扩展的 `scripts/review_common.py`）：
  - 16 个风险面（文本复用、数据/图像诚信、署名贡献、利益冲突、伦理审批、知情同意、数据可用、代码可用、重复发表、AI 披露、引用诚信、隐私、版权许可、投稿要求、基金、试验注册）；
  - 编号文献表解析与正文数字引用对账（保守处理截断文献表尾号、未引用条目与体例混用）、可选离线 DOI 注册表核验（撤稿/题名不符）、指南文本条款解析与逐条映射（保留指南原句、定位与版本）、声明触发型检查（区分人体/动物受试者、原始数据、自研代码、AI 写作辅助 vs AI 研究对象）；
  - PDF 文本提取链：`pdftotext` → PyMuPDF（`pymupdf`/`fitz`）→ `pypdf` → 平台 OCR/PDF 工具，保留分页符 `\f` 使 `p.N` 页码定位真实可信。
- **增量语义合并（`--manual`）**：Agent 负责确定性规则刻意不判的语义面（引而不证/张冠李戴的内容对应、方法与统计是否恰当、结论是否过度外推、论证逻辑），写入 `manual_findings.json`；引擎做**引文模糊逐字核验**（容忍换行、空白、行尾连字符断词、引号/破折号差异并回填真实页/节/行定位）后再合并，重跑覆盖 `result.json` 与 `review_report.md`，且相同输入逐字节幂等。
- **渐进式披露与预算友好**：Skill 以 `SKILL.md` frontmatter（name + description）触发；`SKILL.md` 主路径只有 3 个面向交付的步骤（运行一条命令 → 可选 1–2 次 `--manual` 合并 → 交付核对），一条命令默认自动加载 `task.md`、解析 PDF、发现合格指南；完整规则索引、字段 schema、规范锚点与 legacy 路由放在 `references/` 按需读取。自测/benchmark 明确隔离在文末 `Optional` 小节，绝不在评测工作流里执行。

### 2. 本轮 push85 的实质性改进（在半成品副本基础上完成并验证）

1. **彻底修好“说明文件误挂被审稿/误污染指南”链路（本轮核心 P0 修复）**
   - 示例隔离完成且无遗留：`examples/case.json` 为干净基线；多硬伤合成示例与其 `author_guidelines.txt`、`task.md`、`manual_findings.example.json` 全部隔离在子文件夹 `issues`（位于 `examples` 目录下，见 `examples/issues/case.json`），`examples` 根目录没有遗留的重复指南或 task 文件；自动发现只检查 `case.json` **直接同级文件**、不递归子目录，根目录干净示例不会被 `issues` 子目录里的指南或 task 污染（有专门 bench 断言）。
   - 双重指令文件过滤：文件名规则（`task*`、`readme*`、`prompt*`、`rubric*`、`grading*`、`任务*`、`说明`等）在读取前直接跳过；其他文件名则按内容识别中英文 Agent/任务说明特征（`you are/must/should`、`你应该/你需要/任务要求/输出格式`、`/app/`、`output_contract`，或 `case.json` 与 `result.json`/`task.md` 共现）。被跳过的文件**只产生一行 `notes`**：不进 `sources`、不作被审稿、不作指南、不进入 `uncertainty`/`limits`。
   - 指南采用双门槛：非指令特征 + 至少解析出 **2 条具体可核对规范要求**（纯页面行号/字体等 `not_checkable_from_text` 项不计入门槛）；case.json 显式 `role: guideline` 或 `--guideline` 指定的文件保持显式信任。
   - 不把小错误/坏兄弟文件变成 clean 污点：与正文/指南无关的不可读或乱码兄弟文件记入 `notes` 跳过；只有名字像稿件或指南且读取失败的文件才记入 `pending`（诚实说明某个可能的材料没读到）。
   - 主稿角色保护（含 `review_common.py` 材料装载保护）：即使 `case.json` 的 `materials` 把指南放在第一位且角色写 `author_guidelines`、稿件角色写 `main_text`，引擎仍正确把稿件放在主位、指南作为指南；目录中只有指南和说明而没有稿件时，诚实返回 `undetermined`（exit 5），绝不把指南当论文审。
2. **检查项一等公民：自动加载 + 宽容映射且不串面**
   - 修复半成品 `--task-md` 默认不传导致 SKILL.md 主命令漏掉 `task.md` 检查项的问题：`--task-md` 缺省时自动读取 `case.json` 同目录的 `task.md`（大小写不敏感兜底）。
   - `task.md` 与 `case.json` 检查项提取过滤流程/输出格式指令（写 result.json、输出格式、逐条给位置依据等元要求），支持 `id`/`key`/`code` 作为 `item_id`，支持常见中英文检查项键（含 `instructions` 列表、`check_item`、`要点` 等）。
   - 修正 `FACET_KEYWORDS` 串面映射：`作者指南` 不再误映射到 `authorship`；版权许可中的 `图片/代码/复用条件` 不再误映射到图像篡改或代码可用性；引用条目中的 `格式不统一/论断` 不再误映射到期刊投稿要求或逻辑面。每个声明检查项给出 `pass/problem/pending/not_checked` 四态、`mapped_facets`、`finding_ids` 与原因。
3. **交付契约与人类可读报告补齐（P1/P2）**
   - 新增 `review_report.md`（含顶部摘要、按类型分组计数、声明检查项表、风险面表、逐条引文/定位/依据锚点/修改建议、待复核/未检查与 limits），所有路径（含 exit 5 拒绝）都同时生成 `result.json` 和 `review_report.md`（及同内容的 `audit_report.md`、`run_log.json`）。
   - `result.json` 顶部新增 `summary`（中文状态标签、面与声明项四态计数、四类发现计数、最严重的 5 条发现摘要）与中文三段顶层键（`审查报告`/`依据与边界`/`结果状态`）。
   - 修正契约填充优先级，使之与文档承诺一致：**引擎值 > 别名 > case 自带非大字段值 > 字段名启发式 > null + limits**（修复半成品中启发式会覆盖 case 显式携带值的问题）；`case_id` 永远取 `case.json` 原值并置顶。
4. **四类发现严格对齐与更强的畸形降级（P2/P4）**
   - `fact_error`（事实错误）、`norm_problem`（规范问题）、`insufficient_evidence`（证据不足）、`suggestion`（建议性意见）在每条发现上带 `finding_type` 与中文标签；`result_state.problems` 只放前两类的 id，建议类进 `advisories`，证据不足类进 `pending_review`。
   - 未核验通过（引文查不到/过短/缺依据/缺建议）的 manual 条目一律降为 `insufficient_evidence` + `low`，不会把编造的高危问题塞进结果；manual 的 `pass` 永远不能覆盖确定性 `problem`。
   - 加固 `validate_manual` 畸形输入处理：非列表的 `findings`/`checklist_results`/`not_checked`/`limits` 转为 `validation.warnings` 并跳过（dict 取 values），错误类型的 `location`/`basis_documents`/`category`/`facet` 自动清洗——单条 manual 畸形字段不再触发整案 `internal_error` 拒绝，确定性审查结果完整保留。
   - 输出文件只写工作成果，内置评审导向措辞正则测试（对齐 Harbor judge prompt-injection guard 要求）。
5. **保留原包全部既有能力**
   - `scripts/writeaudit.py`、`scripts/writing.py` 等 legacy 引擎文件与原包逐字节一致；原 4 条结构化 spec 路由与 103 条 legacy 规则说明完整保留在 `references/legacy-routes.md` 并在 `SKILL.md` 保留路由表与历史高分口径说明。

### 3. 文档、清单、条款来源与示例资源（可复用性）

- **使用说明与方法**：`SKILL.md`（主路径、参数、异常处置、边界、示例与维护口径）+ `references/finding-schema.md`（字段、类型、严重度、覆盖状态、manual 校验与发现规则）。
- **检查项清单**：`references/checklist.md`（32 类全文检查项的触发条件、可接受表述与不判范围）与 `scripts/compliance_extra.py` 的 `FACET_KEYWORDS` 检查项映射词表，可直接复用为人工核查表。
- **规范依据来源**：`references/norm-sources.md` 收录 ICMJE Recommendations（页面标注 Updated January 2026）、WMA Declaration of Helsinki（2024 revision）与 COPE Principles of Transparency and Best Practice 的已核对锚点与 URL；引擎只给类别级锚点或所供指南原句引文，运行时绝不编造条款原文，目标期刊指南优先。
- **最小调用示例（均标注 EXAMPLE ONLY，合成数据，不冒充正式答案）**：
  - 干净全文：`examples/case.json`；
  - 多硬伤全文 + 指南 + task.md + manual 合并：`examples/issues/case.json`、`examples/issues/author_guidelines.txt`、`examples/issues/task.md`、`examples/issues/manual_findings.example.json`；
  - legacy 最小 spec 与示意输出：`examples/spec-contract.json`、`examples/spec.json`、`examples/spec-cite.json`、`examples/spec-bilingual.json`、`examples/result-example.json`。
- **GitHub 公开分享**：链接写入 `GITHUB_URL.txt`（由主代理统一更新并核验）；仓库内文档、脚本与合成示例全部为 UTF-8 文本，符合 ≤50 文件、单文件 ≤500KB、总计 ≤2MB、无二进制/无 symlink 的提交约束。
- **维护信息**：规则 id、严重度或 `finding_type` 变动须同步 `references/checklist.md`、`references/finding-schema.md` 与 `SKILL.md`；任何引擎改动必须在临时副本中三套测试全过，并为新规则同时提供触发与零误报守卫场景。

### 4. 依赖、版本与降级路径（真实说明）

- **必需依赖**：Python 3.9+ 标准库（本机 Python 3.14 实测）；无安装步骤。
- **可选 PDF 依赖（可用则用，不可用诚实降级）**：`pdftotext`（系统二进制）、PyMuPDF（`pymupdf` 或 `fitz`）、`pypdf`。三者都不可用或 PDF 为无文本层扫描件时，引擎返回结构化 `undetermined`（exit 5）并在 `limits` 指明用平台预装的 `pdf-text-tool` / `ocr-tool` 抽取后通过 `--material` 重跑；绝不伪造 PDF 文本。
- **解释器参数约定**：统一 `python -B`（避免在只读或共享 Skill 目录生成 `__pycache__`）；`python -I` 会屏蔽用户 site-packages 使 PyMuPDF/pypdf 回退不可见，因此包测试一律用 `python -B`（`probe_compliance_case.py` 内部沿用原包敌意探针的 `-I` 隔离测试引擎冷导入与标准库自足性）。
- **不假设 `statsmodels` 等未保证库**：主引擎不依赖任何统计建模库；DOI 核验只离线使用案例自带注册表，不假设外网可用。

---

## 三、好效果

> 全部数字为**本机真实命令实测**。测试均在 `tempfile.mkdtemp()` 临时副本或临时输入/输出目录中执行并清理，包目录内不残留测试输出或 `__pycache__`。Harbor 平台对照分数本轮**未验证**（未提交平台）。

### 1. 原包基线（未改动的原包在临时副本中实测）

命令：对 `github_export/p51-compliance-audit` 的临时复制件以 `python -B` 运行三套原包测试脚本。

| 套件 | 基线结果 | 退出码 |
|-|-|-|
| `scripts/bench_compliance_case.py` | 23/23 通过 | 0 |
| `scripts/probe_compliance_case.py` | 13/13 通过 | 0 |
| `scripts/bench_writing.py` | 29/29 通过 | 0 |

### 2. 新包回归与新增正负向测试

在最终收尾后（清理缓存前、测试运行于独立临时副本中），三套套件结果为：

| 套件 | 新包结果 | 与原包关系 | 退出码 |
|-|-|-|-|
| `scripts/bench_compliance_case.py` | **133/133 通过** | 原 23 个场景的 `record(...)` **断言谓词逐字未改、0 条误报预期放宽**；新增 110 条检查记录 | 0 |
| `scripts/probe_compliance_case.py` | **23/23 通过** | 原 13 个探针的 `record(...)` **断言谓词逐字未改**；共新增 10 条探针记录（前序 5 条 + 本轮 5 条） | 0 |
| `scripts/bench_writing.py` | **29/29 通过** | 原 legacy 路由脚本与 29 个场景原样未改（文件与原包逐字节一致） | 0 |

关于原套件中输入/调用行的非断言差异（逐条如实列出，均来自前序代理副本，非放宽误报预期；本轮未改动任何原 `record` 断言）：
1. `bench_compliance_case.py` 原第 23 场景子进程参数由 `python -I <str(Path(E.__file__))>` 改为 `python -B -I <SCRIPT>`（`SCRIPT` 即 `Path(E.__file__)`，仅增加 `-B` 防止在包内写 `__pycache__`），断言 `proc.returncode == 0 and not proc.stderr and 三件产物存在` 未改；
2. `probe_compliance_case.py` 原 `refusal_contract` 输入的 `output_contract` 列表多传了 1 个 `"结果状态"` 键（输入扩充，断言未改）；`wrong_nested_shapes` 额外向 5 个嵌套键塞入错误类型 `7` 及异常 `checklist`/`doi_registry`/`reference_metadata`（敌意输入更强，断言 `proc.returncode in (0,3,4,5)` 未改）；子进程调用统一加 `-B` 和 `encoding="utf-8"`，冷导入 `code` 仅换行折行（字符串内容相同），断言均未改。

新增测试覆盖的关键断言：

- **干净稿 + 干扰说明文件零误报**：同目录有 `case.json`、`task.md`（真实任务文本形态）、`说明.md`、`投稿要求说明.md`（中文“你必须检查利益冲突/伦理审批”多条命令式句子）、`guide_notes.md`、`author_notes.md`、`README.md` 时，不带 `--task-md` 跑 SKILL.md 第 1 步命令：退出码 0、`status=clean`、0 findings、0 high/medium、`uncertainty` 为空、`sources` 中只有真实稿件；`task.md` 被自动加载并提取出 3 条真实检查项（流程/输出格式条目与任务元要求均未混入）；`result.json` 与 `review_report.md` 均不命中评审导向措辞正则。
- **长中文任务说明压过短稿长度竞争**：`case.json` 不含正文时，目录里有一份长度远超稿件的中文 `任务说明.md` 和含多条模态句的英文指令 `description.md`，引擎仍选中真实 `paper.txt` 为被审稿并保持 `clean`。
- **自动指南门槛**：`notes.md` 类单要求笔记不会被当作指南；只有指南与 `task.md` 而无稿件时拒绝运行（exit 5）且绝不把指南提升为被审稿；反过来，真正的宽松指南（≥2 项可核对要求、含版本）自动发现后正常执行 12–16 项核对且在满足时 `clean`，真正的严格指南缺项/摘要超限仍被报为 `journal.required_declaration_missing` / `journal.abstract_word_limit_exceeded`（medium `norm_problem`，带指南版本与引文）。
- **真正硬伤保持检出**：人体研究缺伦理批件与知情同意（high `norm_problem`）、缺数据可用声明（medium）、暴露 `Patient ID`（high）、指南显式要求缺失、`[n]` 指向编号表内不存在条目（medium `fact_error`）、DOI 注册表标记撤稿（high `fact_error`）、DOI 对应不同题名（medium `fact_error`）、重复文献条目（medium `norm_problem`）、同哈希图像复用信号（high `insufficient_evidence`）均准确检出；四类型在一案中同时出现时与 `result_state.problems` / `pending_review` / `advisories` 严格对应，引文 `quote_verified` 全部通过。
- **未报告 ≠ 违规 / 无证据不判**：缺声明条目带 `kind=reporting_gap` 与 `verdict=not_reported_not_misconduct`；无对比语料时 `text_reuse` 为 `not_checked` 且不报抄袭；AI 作为研究对象不报 AI 披露缺失。
- **畸形与缺文件降级**：坏 JSON、数组型 case.json、不存在 case.json、缺失 PDF 路径、目录仅有指南无正文均返回 exit 5 + `undetermined`，同时写出含 `case_id` 键与全部 `output_contract` 字段的 `result.json` 和 `review_report.md`，无任何 Traceback；畸形 `manual.json`（非列表分区、错误 `location`/`basis_documents` 类型、非 UTF-8 文件）只写 `notes`/`warnings` 降级，不毁掉干净的确定性结果。

### 3. 冷启动端到端模拟评测（合成 PDF，仅按 SKILL.md 主路径命令）

构造两个合成 PDF 案例（EXAMPLE ONLY），模拟 Harbor `/input/` 布局：`case.json` + 真实长度 `task.md`（题面 `challenge-de9f0708-task.md` 全文，约 12 KB）+ 材料 PDF，另放干扰 `说明.md`、`投稿须知.md` 等文件。仅执行 `SKILL.md` 中的第 1 步命令（不传 `--task-md`、不传 `--material`）：

1. **干净合成合规 PDF 稿（`manuscript.pdf`，抽取正文 2,831 字符）+ 宽松且全部可文本核对的英文指南（Version 3.2）+ 干扰说明文件**：
   - 第 1 步结果：**exit 0，`status = clean`**，0 条 finding、0 high/medium、`uncertainty = []`；`sources` 仅含 `manuscript.pdf`（角色 `manuscript`）与 `author_guidelines.txt`（角色 `guideline`），两个中文说明文件与 `task.md` 均未进入被审范围；指南实际执行了 12 项核对（全部通过），证明不是“把指南丢掉换 clean”；
   - `case_id = cold-clean-pdf-01` 原样保留，`output_contract` 的 5 个键（含中文三段与 `coverage_matrix`、`findings_summary`）全部存在且非空，`review_report.md` 生成（6,230 字节）；
   - 5 次独立子进程冷启动运行（含 Python 启动与 PDF 解析）耗时：336.0、326.4、319.0、310.7、316.1 ms，中位数约 **319 ms/次**（相对 900 秒预算可忽略）；
   - 第 2 步合入 Agent 写的 `manual_findings.json`（1 条引文真实的低危方法学建议 + 1 条故意编造引文的 `high` `fact_error` + 1 条带引文佐证的 `checklist_results`）：重跑后编造条目被自动降级为 **`insufficient_evidence` + `low`**（未进 `problems`，未造成 `blocked`）；`R3` 检查项按核验通过的 override 变为 `pass`；连续两次相同输入重跑 4 个输出文件**逐字节一致**。
   - 附带对照：当指南额外包含“必须提交 STROBE 清单”这类纯文本外事项时，干净稿同样保持 **0 条 finding、0 high/medium**，仅产生 1 条明确来自该指南条款的 `pending_review`（说明清单可能在单独提交文件中），来源清晰可解释。
2. **植入硬伤合成 PDF 稿（`article.pdf`：删去人体伦理与同意声明、删去文献表第 2 条但正文仍引用 `[2,3]`、末尾出现患者标识符）**：
   - 结果：**exit 4，`status = blocked`**；`high: 3, medium: 1, low: 1`（`norm_problem: 3, fact_error: 1, suggestion: 1`）；
   - 命中规则：`compliance.ethics_approval_not_reported`（high）、`compliance.informed_consent_not_reported`（high）、`privacy.direct_identifier_exposed`（high）、`compliance.citation_reference_mismatch`（medium 事实错误）、`compliance.reference_numbering_gap`（low 建议）；
   - 定位真实回查 PDF 页码与节名（示例：`compliance.citation_reference_mismatch` → `p.1; INTRODUCTION; para 5; sentence 14; lines 15-16`），所有可逐字核验的引擎引文 `quote_verified` 均为 True；`case_id` 与契约三段字段齐全。
3. **畸形/缺文件端到端降级（4 个 CLI 场景）**：`case.json` 为损坏 JSON、`case.json` 为数组、目录只有 `task.md` 与指南无正文、`materials` 指向不存在的 `missing.pdf` —— 四个场景全部 **exit 5、`status=undetermined`**，均生成 `result.json`（含 `case_id` 键与全部契约字段）与 `review_report.md`，stderr/stdout 均无 Traceback。

### 4. 包内文档示例与静态合规检查（实测）

- 干净示例 `examples/case.json` 直接运行：`exit 0`、`clean`、0 发现、风险面 `verdict` 分布 `pass: 10, problem: 0, pending: 0, not_checked: 6`。
- 问题示例 `examples/issues/case.json` 加 `--manual examples/issues/manual_findings.example.json` 运行：`exit 4`、`blocked`、12 条发现（`high: 2, medium: 7, low: 3`；`fact_error: 1, norm_problem: 7, insufficient_evidence: 1, suggestion: 3`），manual 引文核验 `2/2` 通过，`case_id` 与 4 个契约键全部非空。
- Legacy 示例 `examples/spec-contract.json`：`exit 4`，准确报 `resp.declaration_missing` 与 `resp.comment_unanswered`（与 `SKILL.md` 引用一致）。
- 静态检查：`python -B playground/push85_static_checks.py github_export/p51-compliance-audit-push85-v1` 与 `python -B playground/audit_skill_package.py github_export/p51-compliance-audit-push85-v1` 在清理 `__pycache__` 后均通过（0 problems、`valid: true`，UTF-8 纯文本，≤50 文件，单文件 ≤500KB，总计 ≤2MB，无 symlink；`GITHUB_URL.txt` 未改动）。

### 5. 开源调研与取舍结论（看过什么、采用什么、不采用什么）

- **ICMJE Recommendations 官网**（`https://www.icmje.org/recommendations/`，本轮 WebFetch 复核成功，页面标注 Updated January 2026；确认 `V.A Use of AI by Authors`、`II.B` 利益冲突、`II.E` 研究参与者保护、`III.C` Copyright、`III.D` Overlapping Publications、`III.L` Clinical Trials 等栏目存在）：
  - **采用**：类别级规范锚点（栏目编号/标题 + URL）绑定到对应 `basis_source`，并在 `references/norm-sources.md` 标明哪些是已核标题、哪些引用了页面短句。
  - **不采用**：运行时不联网抓取条款、不把类别锚点伪装成目标期刊硬性投稿条款、不虚构具体条文编号原文——避免题面明确扣分的“编造条款、期刊要求或文献元数据”以及网络失败拖垮 900 秒预算。
- **WMA Declaration of Helsinki（2024 revision）与 COPE Principles of Transparency and Best Practice**：前序实现已核对页面栏目并记录于 `references/norm-sources.md`（本轮未重复请求网页）；采用其作为伦理审批/知情同意/隐私与版权许可的类别锚点，不把合规检查报告写成伦理委员会裁决。
- **Harbor 官方 Skills 文档**（`https://docs.harborframework.com/tasks/skills`，本轮 WebFetch 成功）：确认 Skill 以含 `SKILL.md` 的目录形式部署到 agent 环境；该页未展开 system prompt 披露细节。结合 `BRIEF.md` 主代理查证的 RewardKit judge 文档要点（judge 读取 `/app/output` 文件打分并带 prompt-injection guard）：**采用**渐进式披露（短主路径 + `references/` 按需读取）、自包含的 `result.json`（顶部 `summary`）与配套 `review_report.md`、输出零评审导向文字并配正则测试；**不采用**任何在输出中向评审“自证满分”的写法。
- **`anthropics/skills` 仓库 `skill-creator/SKILL.md`**：尝试通过 WebFetch 拉取 `raw.githubusercontent.com` 原文失败（`ECONNRESET`），未读到原文，因此**不声称**引用其具体条文；渐进式披露设计依据上述 BRIEF 事实与 Harbor 通用机制落地。
- **未采用重型外部规则库/新依赖**（如动辄数千条文体检查或需联网/编译的规则引擎）：当前环境只保证题面列出的工具资源，重型依赖违反“异常时降级、900 秒内稳定交付”的硬约束；现有纯标准库规则 + 引文核验 + 声明/指南触发条件更符合本题“少误报、每条可回查”的目标。

### 6. 预期收益判断与剩余风险（诚实评估）

- **最可能带来相对基础 Agent 增益的三点**：
  1. 干净案例不被 `task.md`/说明文件/同目录示例指南误伤（原包与本题另一代低分包均可能在此掉分），且无真实问题时如实给 `clean`/`pass`（契合“no forced or planted defect verdicts”）；
  2. 一条命令 0.3 秒左右生成契约齐全、含逐项四态覆盖矩阵与中文/英文定位引文的 `result.json` 和 `review_report.md`，大幅降低 Agent 手写复杂 JSON 出错与格式不合约的风险（对齐任务完成度与结果完整性）；
  3. 类型化发现（事实错误/规范问题/证据不足/建议）+ 可回查定位 + 规范/指南锚点 + “未报告≠违规”与 `--manual` 引文降级护栏，直接对应题面 40 分“实际效果”与 15 分“质量增益”的评分口径。
- **剩余风险**：
  - 3 个隐藏固定案例的真实学科与材料格式未见过：若案例主要是纯语义审查面（如复杂统计设计错误、跨段论证漏洞、被引文献全文级张冠李戴且案例未提供来源全文），确定性规则只能覆盖其合规声明/引用结构面，语义面依赖评测 Agent 是否按第 2 步写出高质量 `manual_findings.json`——SKILL.md 已给出明确模板与简短指引，但模型实际执行质量属平台运行变量；
  - PDF 抽取若遇到复杂双栏/扫描件且 pdftotext/PyMuPDF 文本顺序混乱，部分章节归属或引文跨行匹配可能受影响（已有空白/断词容忍定位与 OCR 降级路径，但真实复杂版面效果未在平台材料上验证）；
  - 自动发现指南要求 ≥2 条可核对项：若案例真实期刊指南极度简短（只有 1 条特殊要求）且未在 `case.json` 显式声明 `role: guideline`，该文件会被当作普通材料而不启用指南检查（这是为防止说明文件污染而主动选择的保守取舍，可通过 `--guideline` 由 Agent 显式补救）；
  - 平台分数与基础 Agent 的具体分差**未验证**（尚未提交平台）。GitHub 公开链接由主代理更新到 `GITHUB_URL.txt`，匿名访问已核验返回 200。
