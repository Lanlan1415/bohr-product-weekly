---
name: compliance-audit
description: >
  学术规范与合规检查：把论文全文按学术诚信、引用规范、隐私与数据合规、版权许可、伦理审查和投稿要求拆成可定位、
  可核对、可执行的审查清单，而不是泛泛提醒或大面积误报。确定性引擎逐句比对全文与输入声明，给出 16 个风险面与
  case.json/task.md 声明检查项的四态覆盖矩阵（pass/problem/pending/not_checked），每条发现带原文定位与引文、
  四类判定（事实错误/证据不足/规范问题/建议）、依据锚点、严重度和修改建议；支持合入经引文逐字核验的 Agent 语义发现。
  Use when a task asks for 学术规范与合规检查, 论文质量/引用/伦理/利益冲突/隐私/版权审查, 双语合规,
  修订答复信合规, or a journal-author-guidelines conformance check of a manuscript.
---

# compliance-audit（学术规范与合规检查）

把“这份材料哪里不合规”做成可复核清单，靠三条纪律：

1. **规则触发才报，触发条件外保持安静。** 风格差异、学科惯例、作者刻意选择不报为违规；引擎不评文风、不判动机。
2. **“未报告”不等于“违规”，证据不足不升级为问题。** 缺声明只写 `not_reported_not_misconduct`（报告缺口）；
   没有比对语料不判抄袭/重复发表，没有原始图像/数据不判篡改伪造；AI 是研究对象不等于作者用 AI 写作；
   不确定项进 `pending_review` / `not_checked`，不凭空补结论、不编造期刊条款、指南版本或文献元数据。
3. **先落盘诚实交付物，再增量完善。** 预算为 64 次模型请求 / 900 秒；下面的确定性命令秒级写出
   `/app/output/result.json` 和人类可读报告，随后最多 1–2 轮语义补充并覆盖更新同一目录，禁止把自测当作必经步骤。

## 主路径：一条命令走到 result.json 与 review_report.md

评测环境 Skill 安装在 `/skills/weekly-skill`（下文命令统一用绝对路径和 `python -B`，与当前工作目录无关，且不产生 `__pycache__`）。
原始输入为 `/input/case.json` 与同目录的 `task.md` 及案例材料。

### 第 1 步：运行确定性全文审查（必做，立即生成交付物）

```bash
python -B /skills/weekly-skill/scripts/compliancecheck.py --case /input/case.json --out /app/output
```

若你在本地调试或 Skill 安装在其他位置，把 `/skills/weekly-skill` 换成包含 `scripts/compliancecheck.py` 的 Skill 根目录即可。

这一条命令自动完成（无需为读文档或抽文本额外消耗模型请求）：

- 读取 `/input/case.json`：`case_id`、`output_contract`、内联正文或 `materials`/`files`/`manuscript_path` 等指向的 PDF/TXT/MD（相对 `case.json` 的路径）、
  声明检查项（`review_facets`、`check_items`、`checks`、`criteria` 等键下的列表/字典/字符串）、
  结构化 `journal_requirements`、`authors`/`author_contributions`、`images`、`references`、`doi_registry` 等；
- **自动加载同目录 `task.md`**（无需再传 `--task-md`；显式传 `--task-md` 可覆盖）：提取检查项/审查要点标题下的条目
  和领域相关条目，过滤掉“写 result.json / 输出格式 / 保存文件”等流程与格式指令，逐条进入 `checklist_coverage`；
- **自动解析 PDF**：优先 `pdftotext`，回退 PyMuPDF 再回退 pypdf（都不可用或扫描件无文本层时写入明确 `limits` 并诚实降级，
  绝不伪造文本层）。分页符保留页码，使 `p.N` 定位真实可核；
- **保守自动发现同目录辅助文件**：只在 `case.json` 未给正文时才从未被判为指南/对比集的文件中选被审稿（文件名优先含
  manuscript/paper/article/full text/论文等，其次取正文候选中最长者）；`task.md`、`case.json`、README、`说明.md`、
  `任务说明.md`、`投稿要求说明.md` 或含“You must/你应该/你需要/输出格式/`/app/`/`output_contract`/`case.json`+`result.json`”
  等特征的说明/任务/指令文件一律跳过——**不进入 `sources`、不当作被审稿、不当作期刊指南、也不产生待复核项**，只在 `notes` 留一行跳过记录。
  自动发现的期刊指南还必须能解析出 **≥2 条具体可核对规范要求**才采用（仅名字像 guide/author 或只有 1 条要求的笔记不会被当成指南）。
  子目录不做无差别扫描，避免把示例或无关子目录里的文件挂到当前稿件上；
- **立即写出 4 个文件到 `/app/output`**：`result.json`（机器契约）、`review_report.md`（人类可读审查报告，与
  `audit_report.md` 内容相同，后者为兼容保留）、`run_log.json`。即使拒绝运行（exit 5）也会写出 `result.json` 与 `review_report.md`。

**退出码是审查结论，不是崩溃，绝不要因退出码非 0 而改写或手工伪造结果：**

| exit | status | 含义与动作 |
|-|-|-|
| 0 | `clean` | 适用规则全部跑完且无发现、无待复核字符串；如实交付通过结论（`not_checked` 面保留原因） |
| 3 | `review` | 有 medium/low 发现或待复核项；核对引文后保留或按第 2 步补充，交付 |
| 4 | `blocked` | 有 high 严重度发现（如伦理/同意缺失、直接标识符暴露、撤稿来源、红线级指南要求等）；逐条给定位与修改建议后交付 |
| 5 | `undetermined` | 案例不可读、无可用稿件正文或内部异常；已写 `status=undetermined` 的 `result.json`（含全部契约字段与 `case_id`）、`limits` 与 `review_report.md`；修复输入/OCR 后重跑同一命令即可 |

### 读懂与核对输出（题面三段与评分口径对应）

`result.json` 自包含，顶部依次是 `case_id`、`status`、`summary`（状态中文标签、风险面与声明检查项的
pass/problem/pending/not_checked 计数、四类发现计数、最严重的 5 条发现摘要）。核心结构：

- **审查报告**（`audit_report` / `findings`，亦始终同步到顶层 `审查报告`）：每条发现含 `id`、`rule`、`facet`/`facet_label`、
  `finding_type`/`finding_type_label`、`severity`（high/medium/low）、`location`（页/节/段/句/行号或规则定位）、
  `excerpt`（原文引文）、`basis`（判定依据）、`basis_source`（规范锚点，见 `references/norm-sources.md`，或指南原文引句与定位）、
  `suggestion`（= `fix`，可执行修改建议）、`verdict`、`quote_verified`。`output_contract` 点名 `review_report` 或 `issues` 时也会映射到这里。
- **依据与边界**（`evidence_bounds`，同步到顶层 `依据与边界`）：逐条发现引文与位置、`declarations`（每类声明的检出状态、原文证据、
  检索范围与全文 SHA-256）、文本复用/重复发表双侧证据、`citation_reconciliation`、覆盖矩阵与 `pending_review`。
- **结果状态**（`result_state`，同步到顶层 `结果状态`）：`problems`（仅 `fact_error` + `norm_problem`）、`advisories`（仅 `suggestion`）、
  `pending_review`（待复核）、`not_checked`（未检查及原因）、`not_applicable`（不适用面，其 `verdict` 记 `not_checked` 且 `applicable=false`）、
  `passed`、`checklist`（声明检查项四态分组）与 `status_reason`。材料缺失、无法判断（`insufficient_evidence`/pending）与运行失败
  （`undetermined`）分开表述。
- **两类覆盖矩阵**：
  - `compliance_matrix`：16 个风险面（文本复用、数据/图像诚信、署名贡献、利益冲突、伦理审批、知情同意、数据可用、代码可用、
    重复发表、AI 披露、引用诚信、隐私、版权许可、投稿要求、基金、试验注册），每面 `verdict` ∈ `pass/problem/pending/not_checked`；
  - `checklist_coverage`：case.json 与 task.md 声明的每一个检查项逐项给出 `status` ∈ `pass/problem/pending/not_checked`、
    宽容映射的 `mapped_facets`、`finding_ids`、`engine_support`（`full/partial/none`）和 `reason`。确定性规则的 `problem` 不可被“pass”覆盖。

**四类发现（`finding_type`）口径：**

| finding_type | 中文标签 | 什么时候用（写 manual 时也按此口径） |
|-|-|-|
| `fact_error` | 事实错误 | 可被材料或可核验记录直接证伪：编号文献表内正文引用了不存在的条目号（`compliance.citation_reference_mismatch`）、提供的 DOI 注册表显示 DOI 对应不同题名或来源已撤稿（`reference_metadata_mismatch`、`retracted_source_used`） |
| `norm_problem` | 规范问题 | 有规范或明确指南依据的报告/格式缺口：伦理批件、知情同意、利益冲突、数据/代码可用性、AI 披露等缺项（`not_reported_not_misconduct`）、直接标识符泄露、第三方材料复用未注许可、真实指南的字数/摘要/必备项不符 |
| `insufficient_evidence` | 证据不足 | 材料不足以定罪或核实：未标引的文本重合、前作重合疑似重复发表、同哈希图像、越出文献表末尾的引文号、未匹配的年份-作者引用、引文无法在原文核验的 Agent 条目；进入待复核而非问题清单 |
| `suggestion` | 建议性意见 | 改进建议而非违规：未见基金说明（提示可写“无专项资助”）、文献编号跳号、个别条目未见年份、混用著录体例；进 `advisories` |

### 第 2 步：补充确定性引擎判不了的语义审查（建议做 1 次，最多 2 次）

引擎不判“引而不证/张冠李戴的语义对应、方法与统计设计是否恰当、结论是否超出结果证据、论证逻辑”——这些面/条目
`engine_support` 为 `none` 或映射到 Agent 面（`claims_logic`、`methods_reporting`、`language_format`）。
请读取实际稿件（正文文件在 `sources[].path`；也可在 `/app/work` 保存抽取文本），**只写真实存在的发现**，写入
`/app/work/manual_findings.json`，然后带 `--manual` 重跑同一命令（自动合并并重写 `result.json` 和 `review_report.md`）：

```bash
python -B /skills/weekly-skill/scripts/compliancecheck.py --case /input/case.json \
  --manual /app/work/manual_findings.json --out /app/output
```

`/app/work/manual_findings.json` 最小模板（字段说明与校验细则见 `references/finding-schema.md`，完整合成示例见
`examples/issues/manual_findings.example.json`；以下为 EXAMPLE ONLY 格式模板，不可把示例文字当作案例结论）：

```json
{
  "findings": [
    {"rule": "claims.conclusion_overclaims", "facet": "claims_logic",
     "finding_type": "insufficient_evidence", "severity": "medium", "location": "Conclusions",
     "quote": "逐字摘自被审稿件的英文或中文原句，不少于20个字符或4个词",
     "basis": "判定所依据的原文对照或规范口径：为什么现有证据支撑不了这句结论",
     "suggestion": "作者可直接照做的具体改法（如限定适用条件或改为与前文结果一致的表述）",
     "basis_documents": [{"document": "ICMJE Recommendations", "anchor": "IV.A.3.f Discussion"}]}
  ],
  "checklist_results": [
    {"item_id": "R4", "status": "problem", "summary": "一句话说明该检查项的结论与对应发现",
     "quote": "可选：再附一条稿件原文佐证引文"}
  ],
  "not_checked": [{"item": "image_integrity", "reason": "未提供原始图像文件，仅凭正文无法检查图像篡改"}],
  "limits": ["仅对本次提供的稿件文本版本负责；被引文献全文未提供，引文内容对应仅据题名与正文上下文判断。"]
}
```

**引擎对 manual 的防误报护栏（已由测试钉住，请放心依赖而不是绕过）：**

- `quote` 必须能在被审稿件中逐字找到（容忍换行/空白、连字符断词、引号与破折号差异）；找不到、过短（<20 字符且 <4 词）、
  缺 `basis` 或缺 `suggestion` 的条目一律自动降级为 `insufficient_evidence` + `low`，进入待复核，绝不进 `problems`；
- 核验通过的条目按你给的 `finding_type` 与 `severity` 收录（`fact_error`/`norm_problem` 会带可回查定位与引文；务必只在真有把握时用这两类）；
  `quote_verified` 与定位页码/节名由引擎回填；
- `checklist_results` 用 `item_id`（或原文 `text`）关联 `checklist_coverage`；`status` 只能是 `pass/problem/pending/not_checked`；
  `pass` 必须写非空 `summary`；附了 `quote` 但查不到原文则该 override 作废；**确定性 `problem` 永不接受 manual 的 `pass` 覆盖**；
- 非对象 manual、非法 JSON 或错误的列表字段类型只产生 `notes`/`validation.warnings` 并降级忽略，不抛 traceback、不毁掉已完成的确定性结果。
  相同输入重复运行逐字节幂等。

常用可选参数（都接在同一条 `compliancecheck.py` 命令后，不要拆开写多套报告）：

| 参数 | 何时用 |
|-|-|
| `--material /app/work/paper.txt` | 扫描 PDF 无文本层时先用平台 `pdf-text-tool`/`ocr-tool` 把真实文本存到 `/app/work/paper.txt` 再传入；第一个参数为主稿件，后续 `--material` 为补充材料 |
| `--guideline /app/work/guide.txt` | 目标期刊指南是 PDF 或需显式指定文件时（PDF 先抽成文本更稳；可重复传多个），逐条引用指南原句核对 |
| `--task-md /path/task.md` | 仅在 `task.md` 不在 `case.json` 同目录或需指定其他任务说明时（默认同目录 `task.md` 已自动加载） |
| `--registry /path/registry.json` | 案例提供外部 DOI 元数据列表或 `{doi: {...}}` 文件而未内嵌在 `case.json` 时，离线核对题名与撤稿标记（引擎本身不联网） |

### 第 3 步：交付前核对（最后一公里的正确性检查）

1. `/app/output/result.json` 与 `/app/output/review_report.md` 都存在，且是**最后一次 `--manual` 合并后同一次运行**生成的（保持一致）；
2. `case_id` 与 `/input/case.json` 原值一致；`output_contract` 点名的每个字段都在顶层（优先级：**引擎值 > 别名映射 > case 自带非大字段值 >
   字段名启发式 > null 并在 `limits` 写明**）；引擎确实推不出的字段保持 `null` + `limits` 说明，绝不填假值；
3. 复核报出的 high/medium 条目：确认 `excerpt` 真在原文、`basis` 没把风格差异当违规、`finding_type` 与“未报告≠违规”口径一致；
   不要为了显得干净删掉真实发现，也不要为了显得多报而虚构条目；
4. `result.json` 与 `review_report.md` **只写审查工作成果**（问题、位置、依据、严重度、修改建议、通过/待复核/未检查项与限制）。
   不得出现写给评分者/评测者的话（如要求给分、宣称已满足评分标准或自我宣传段落），否则可能触发评测防注入判 0；
5. 如果因材料缺失无法完成全部面：保留已完成的 `result.json` 与 `review_report.md`，在 `not_checked`/`limits` 写清缺什么、为什么没查、
   已检查多少面，这就是合格的诚实部分交付。中间工作文件留在 `/app/work`，最终交付物放 `/app/output`。

## 输入与输出最小示例（全部为合成示例 EXAMPLE ONLY，不冒充正式案例答案）

### 示例 A：干净全文示例（必须零误报）

`examples/case.json` 是一份合成人体研究全文（伦理批件与编号、知情同意豁免/获取、利益冲突、数据可用性、代码可用性、署名贡献与基金齐全）。
对包目录运行快速路径命令（输出到临时目录，不要污染示例目录）：

```bash
python -B /skills/weekly-skill/scripts/compliancecheck.py --case examples/case.json --out /tmp/cc_clean_out
```

本机实测：`exit 0`、`status = "clean"`、`audit_report` 为 `[]`、无 high/medium 发现、`uncertainty` 为空；
16 个风险面 `verdict` 计数为 `pass: 10, problem: 0, pending: 0, not_checked: 6`（未提供的语料/指南面如实标 `not_checked` 或 `not_applicable`）。
即使同目录另有 `task.md`、说明文件和 `issues` 子文件夹（内含 `examples/issues/case.json` 等文件），它们也不会挂到这份干净稿上。

### 示例 B：带多处硬伤的全文与指南、manual 合并示例

合成问题稿在子文件夹 `issues`（位于 `examples/` 下）自包含：`examples/issues/case.json`（显式引用同目录 `author_guidelines.txt`）、
`examples/issues/author_guidelines.txt`（含版本 Version 3.2）、`examples/issues/task.md`（含检查项与应被过滤的交付指令）、
`examples/issues/manual_findings.example.json`（2 条带原文逐字引文的语义发现 + 检查项结果 + 未查原因 + 限制）。调用：

```bash
python -B /skills/weekly-skill/scripts/compliancecheck.py \
  --case examples/issues/case.json \
  --manual examples/issues/manual_findings.example.json \
  --out /tmp/cc_issues_out
```

本机实测（EXAMPLE ONLY）：`exit 4`、`status = "blocked"`，共 12 条发现（`high: 2, medium: 7, low: 3`；四类分布
`fact_error: 1, norm_problem: 7, insufficient_evidence: 1, suggestion: 3`），命中知情同意缺失（high）、利益冲突缺失
（由指南必填声明项 `journal.required_declaration_missing` 合并报告并通过 `supersedes` 记录 `compliance.coi_not_reported`）、
AI 润色未披露（medium 报告缺口）、第三方图许可未说明、患者直接标识符（high）、正文 `[9]` 指向不存在文献（`fact_error`）、
重复文献条目（`norm_problem`）、指南图数上限超出、结论超出单中心回顾性证据（`insufficient_evidence` 待复核）与文献体例/编号建议等；
`guideline_checks` 8 项均带指南原句与定位；`validation.quote_verified = 2`（2/2 manual 引文核验通过）；声明检查项 10 项中
`pass: 1, problem: 9`；`case_id = "example-issues-01"` 与 `output_contract` 四个键（`review_report`、`evidence`、`result_status`、`coverage`）
全部非空保留。

## 补充路径：Legacy 结构化 spec 路由（仅在材料本身接近结构化 spec 时用）

原包的 4 条结构化 spec 路由完整保留，引擎 `scripts/writeaudit.py` 未改动。它们**审计你抽取的 spec**、不直接读 PDF；
只有在案例本来就是修订答复信+版本对照、论断-证据表、双语逐段对或模板导出记录，或主路径已跑完需补做某专项时使用。
**全文合规审查永远优先走上面的主路径。** 完整 103 条规则索引、spec 字段表、Limits 与异常处置表已移至
`references/legacy-routes.md`（按需读取，不要预先全文载入）。

| 材料形态 | 命令（`scripts/writeaudit.py`） | 核心规则口径（节选） |
|-|-|-|
| 修订说明 / 答复信 / 利益冲突与伦理意见处理 | `python -B /skills/weekly-skill/scripts/writeaudit.py --spec spec.json --section review_response --out /app/work/wa_rr` | 未答意见 `resp.comment_unanswered`；伦理意见拒绝无伦理依据 `resp.ethics_decline_without_basis`；声称新增文本逐字不在稿中 `resp.change_not_verifiable`、定位不在稿中 `resp.locator_not_in_manuscript`、版本错位 `resp.version_mismatch`、基线未改 `resp.manuscript_unrevised`；模板复用答复 `resp.response_duplicated`；必备声明缺失 `resp.declaration_missing`；第三方许可与受限数据授权 `resp.third_party_unlicensed` / `resp.restricted_data_unauthorized` |
| 引用纪律 / 论断-证据对账（有结构化证据表） | `python -B /skills/weekly-skill/scripts/writeaudit.py --spec spec.json --section evidence_writing --out /app/work/wa_ew` | 引文逐字不在来源原文 `ew.quote_not_in_source`（张冠李戴信号）、撤稿来源 `ew.retracted_source_used`、论断无来源/引文/定位 `ew.claim_no_support`/`ew.link_no_quote`/`ew.link_no_locator`、强度无依据或未写不确定性、预印本支撑 strong 论断 `ew.preprint_as_strong`、文献元数据不全 |
| 双语交付 / 翻译保真 | `python -B /skills/weekly-skill/scripts/writeaudit.py --spec spec.json --section translation --out /app/work/wa_xl` | 数字/单位/引文守恒 `xlate.invariant_broken`/`invariant_added`（单位同典化、留痕换算豁免）、否定翻转 `xlate.negation_changed`、限定语强度改变 `xlate.hedge_strength_changed`、术语锁 `xlate.term_variant`、长度带启发式只作 medium 提示 |
| 投稿模板 / 格式与导出留痕（结构化记录） | `python -B /skills/weekly-skill/scripts/writeaudit.py --spec spec.json --section format_template --out /app/work/wa_ft` | 必需章节缺失 `fmt.section_missing`、字数超限 `fmt.word_limit_exceeded`、指南未记版本/日期 `fmt.guide_version_missing`、正文引用不在文献表 `fmt.citation_not_in_reference_list`、交叉引用悬空 `fmt.crossref_dangling`、标题样式/导出验证/字体嵌入等导出项 |

- 退出码同为 `0 clean / 3 review / 4 blocked / 5 undetermined`；确定性幂等。`writeaudit.py` 直接写出的 `result.json` 只含引擎级字段，
  其中 `output_contract` 的三段键若引擎无法直接推导会置 `null` 并写 `limits`——如把该引擎作为主输出，交付前须按 `references/legacy-routes.md`
  的三段映射把 `findings` 组装进 `审查报告`/`audit_report`、`依据与边界`/`evidence_and_boundaries`、`结果状态`/`result_status` 并同步人工可读报告。
- 历史高分设计要点（保留，未删改规则语义）：闭合词表外取值只报 `advisory` 级词表项而非不端；`basis`/`fix`/`kind` 随每条发现下发
  （`norm_problem` 规范问题、`fact_mismatch` 事实不符、`missing_input` 证据不足、`advisory` 建议性）；修改落地四层逐字检验；
  伦理拒绝需写明伦理依据词元；翻译只报可证伪的数字/单位/引文/否定/限定语变化；引擎审计 spec 不直接读 PDF。

最小 legacy 用例（EXAMPLE ONLY）：`examples/spec-contract.json`（含 `case_id = challenge-de9f0708-case-01` 与 `output_contract`，故意植入
`data_availability` 声明缺失和意见 C2 未答复两处问题）。运行
`python -B /skills/weekly-skill/scripts/writeaudit.py --spec examples/spec-contract.json --out /tmp/wa_example`
实测 `exit 4`、`status = "blocked"`，报 `resp.declaration_missing`（medium）与 `resp.comment_unanswered`（high）两条，契约键为 `null` 并附
`limits` 说明；组装后的完整示意形状见 `examples/result-example.json`（已标注示例）。其余路由最小输入见 `examples/spec.json`、
`examples/spec-cite.json`、`examples/spec-bilingual.json`。

## 风险边界与异常处置速查

- **适用范围**：投稿前/结题前/发布前的引用规范、伦理与知情同意、隐私脱敏、第三方版权许可、利益冲突与基金披露、数据/代码/AI 披露、
  目标期刊指南符合性、修订答复落实与双语保真检查。**不适用**：论文润色改写、代写代投、数据重新分析、实验方案设计、法务或伦理委员会正式意见
  （遇到这类要求时在报告中说明不在本 Skill 范围，不产出虚假审查单）。
- **材料缺页 / 扫描件 OCR 噪声**：缺页与无法确认的部分写进 `not_checked` / `pending_review` 与 `limits`，不补写原文；
  扫描 PDF 无文本层时引擎写 `limits` 并返回 `undetermined`，用平台 OCR 工具抽取后 `--material` 重跑。
- **引用信息不全 / 外部元数据拿不到**：缺年份、缺来源类型只按既定规则报 suggestion 或写 pending；无 `--registry`/`doi_registry`
  时不联网猜 DOI 真伪，未在提供的注册表中的 DOI 标未核验，不编元数据。
- **期刊指南缺失**：`journal_requirements` 标 `not_checked`（reason 写明无目标指南、未虚构条款）；绝不拿通用 ICMJE/COPE 类别锚点冒充目标期刊硬性字数/格式要求。
- **受限数据或不可读材料**：不读取、不转述受限内容，写进 `not_checked` 与 `limits`；单个坏文件不会使整案 traceback。
- **超长全文**：引擎直接对整篇分句处理，命令一次跑完通常数秒内；把模型 token 预算用于语义核对和写精炼 `manual_findings.json`，
  不必为切块把全文分几十次塞进上下文。`checklist_coverage` 条目极多时 `review_report.md` 表格展示前 60 条并指向 `result.json` 完整清单。

## 复用资源、依赖与维护信息

- **依赖**：主引擎与 `scripts/compliance_extra.py` 只用 Python 3.9+ 标准库（3.14 实测），无必装第三方包、无安装步骤。
  PDF 回退解析使用环境已有的 PyMuPDF（`pymupdf`/`fitz`）或 `pypdf`，不可用则诚实降级到平台 PDF/OCR 工具（题面预装资源名：
  `pdf-text-tool`、`pdf-render-tool`、`ocr-tool`）。运行请统一加 `-B`；`python -I` 会屏蔽用户 site-packages 导致 PDF 回退库不可见。
  `scripts/review_common.py` 是在三 review 包共享定位/契约模块基础上为本包扩展的副本（PDF 回退、更多真实标题词表、模糊引文定位、
  防指南抢占主稿保护、拒绝路径同样输出 `review_report.md` 与 `summary`），仅本包使用，不改动其他包副本。
- **可复用资源**：`references/checklist.md`（32 类全文检查项与触发/豁免条件清单）、`references/finding-schema.md`
  （输出字段、四类判定、三级严重度、四态覆盖与 manual 校验规则、JSON 模板）、`references/norm-sources.md`
  （ICMJE Recommendations 2026 年 1 月版、WMA 赫尔辛基宣言 2024 修订版、COPE 透明度与最佳实践原则的可核对锚点与链接；
  引擎按类别给锚点、运行时绝不编造条款原文，目标期刊自身指南优先）、`references/legacy-routes.md`（103 条 legacy 规则索引与 spec 规范）、
  `references/checklist.md` 与 `scripts/compliance_extra.py` 中的 `FACET_KEYWORDS` 检查项映射词表可直接复用为人工核查表。
- **示例与合成数据声明**：`examples/` 下所有案例与问题稿均为合成数据并标注 `EXAMPLE ONLY`，不含任何正式测试案例或预埋平台答案；
  示意输出文件只用于说明字段形状。详细变更与本地验证记录见包根目录 `SUBMISSION.md`。
- **维护口径**：新增或修改规则须同时给出“触发”和“干净样本零误报”两组测试；规则 id、严重度或 `finding_type` 变更须同步
  `references/checklist.md`、`references/finding-schema.md` 与本文件；改动引擎后 `scripts/bench_compliance_case.py`、
  `scripts/probe_compliance_case.py`、`scripts/bench_writing.py` 三套测试必须全过。

## Optional: 离线自测与回归（仅供验收复现，评测运行时禁止执行）

以下命令用于作者或第三方验证本包行为，**不是交付工作流的一步**。评测 Agent 在 64 次请求预算内不要运行它们；工作流终点是
`/app/output/result.json` 与 `/app/output/review_report.md`。测试会把临时产物写入系统临时目录（`bench_writing.py` 会在所在副本的
`scripts/` 下重写 `report_writing.json`，因此请在临时可写副本中运行）：

```bash
python -B scripts/bench_compliance_case.py    # 133 场景（原包 23 场景保留 + 110 个误报守卫/硬伤检出/隔离/契约场景）
python -B scripts/probe_compliance_case.py    # 23 个敌意输入/降级/幂等/冷导入/部分落盘探针（原包 13 个场景保留）
python -B scripts/bench_writing.py            # 29 个 legacy 路由场景（clean 基线零 high/medium）
```

本机实测（`python -B`，在临时副本中运行）：`133/133`、`23/23`、`29/29` 通过，退出码均为 0；原包未改动副本上三套基线为
`23/23`、`13/13`、`29/29` 通过。
