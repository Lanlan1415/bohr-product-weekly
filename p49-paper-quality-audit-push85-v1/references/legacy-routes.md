# 历史入口兼容、误报治理变更与规则索引（按需查阅）

正式全文质量审查优先使用 `SKILL.md` 的 `scripts/audit_case.py` 主命令。仅当任务明确要求以下历史结构化契约
（例如给定 `paper_draft` / `structure_logic` / `longdoc` 的输入 spec 结构，或调用方直接跑旧入口）时使用本页路径。

## 1. `scripts/secrun.py`（结构化 section 规则）

命令：

```bash
python -B scripts/secrun.py --spec spec.json --out out_dir --section paper_draft
python -B scripts/secrun.py --spec spec.json --out out_dir --section structure_logic
python -B scripts/secrun.py --spec spec.json --out out_dir --section results_discussion
python -B scripts/secrun.py --spec spec.json --out out_dir --section longdoc
```

- 支持的 section 名见 `scripts/sections.py` 的 `SECTIONS`（保留全部 14 个 section 能力，一个未删）。
- 退出码保持兼容：`0` clean、`3` review、`4` blocked（有 high finding）、`5` undetermined（拒绝运行）。
  任何拒绝或异常都写 `status = undetermined` 的 `result.json`，绝不抛 traceback。
- **输出不再留 `null` 占位**：`result.json` 现在自动填充 `audit_report`（含 `id`/`rule`/`category`/`finding_type`/`finding_type_zh`/`severity`/`location`/`locator`/`quote`/`basis`/`suggestion`）、
  `evidence_and_boundaries`（`manuscript_quotes`、`material_evidence`、`pending_review`、`not_checked`）和 `result_status`（含 `pass`/`problems`/`pending`/`not_checked` 及中文镜像键与 `status`/`status_reason`），
  同时写出同目录 `review_report.md`。`case_id` 与 `output_contract` 全键仍然保留（调用方在 `spec` 提供的非大体积契约值如 `reviewer_note` 原样直通）。
- 大体积输入字段（`draft`、`manuscript_text`、`materials`、`references`、`chapters`、`figures` 等）不会被整段回显进 `result.json` 顶层，但发现的 `quote` 会从输入正文中抽取逐字句附上。

## 2. `scripts/qualityrun.py`（十一维评估 + 可选旧规则合并）

命令：

```bash
python -B scripts/qualityrun.py --case /input/case.json --out /app/output
python -B scripts/qualityrun.py --case /input/case.json --manuscript /input/paper.pdf --out /app/output
python -B scripts/qualityrun.py --spec examples/spec-quality.json --out out_quality
```

- 退出码与状态语义保持兼容：`0` clean、`3` review、`4` blocked、`5` undetermined。`Q.audit(spec)` 的返回契约（含
  `dimension_reviews` 11 维、`overall_assessment.grade`、`severity_counts` 与 `review_process_severity_counts` 分离、`result_status`、`_contract` 透传）与旧测试一致。
- 本包对 `qualityrun.py` 的定向增强（均有测试保护）：
  1. `legacy_sections` 新增支持 `"results_discussion"`（原版遇到它会写 `unsupported legacy section was not run` 到 `limits` 并静默漏跑）；支持列表现为 `paper_draft`、`structure_logic`、`longdoc`、`results_discussion`。
  2. 修复因果结论只取结论节**最后一句**的漏检 bug：现在遍历结论节全部句子（同时保留 `in conclusion` 等显式无标题回退），并仍排除假设句与方法段句子；`CAUSAL` 去掉 `results in`（避免 `"results in Table 2"` 被当成因果句）。
  3. `_run_legacy` 为旧规则 finding 回填可从原文核验的 `quote`（按句子序号从 `draft` 恢复逐字句并验证在原文中）、可执行中文建议、`finding_type`/`finding_type_zh` 与更细的 `category`/`dimension` 映射；不把找不到原文的引文塞进证据字段。
  4. 直接读文件支持 `.docx`（标准库 zip/XML）与 `pymupdf` 优先导入名；PDF 导入避免弃用告警刷屏。
  5. 当未给内联文本或路径时，仅在 `/input`（或名为 `input` 的 base 目录）内做兜底文件发现，绝不扫当前工作目录里的说明文档冒充稿件（保留无稿输入拒绝为 `undetermined` 的旧测试语义）。
  6. `_contract` 增加 `结果状态` 等中文别名，不再对已存在的非空字段重复覆盖，未推导出的契约字段给有类型占位并在 `limits` 说明；`_write` 同步写 `review_report.md`。

## 3. `sections.py` 旧规则的误报治理（第一优先级修复）

以下改动都在 `scripts/sections.py` 本体生效——所以无论 Agent 直接跑 `secrun.py` 还是 `qualityrun.py` 传 `legacy_sections`，都不会再被正确全文刷屏。

### `results_discussion`（`rd.*`）

| 规则 | 原行为（实测误报原因） | 本包默认行为 | 需要旧口径时怎么显式开启 |
|---|---|---|---|
| `rd.value_not_in_figures` | 只要正文中某个数不在所给 `figures[].values` 里就报 **high**；把 CI 上下界、多重插补估计、基线值、相关系数、SD 等当成图文不符（干净稿单测实测 34 条 high） | **默认关闭**；开启后也只对非统计、非 `±` 离散度、非裸整数的测量值做容差数值比对，豁免 `t`/`p`/`n`/`CI`/效应量/SD/SE | `spec["check_values_in_figures"] = True` |
| `rd.unitless_number` | 所有无单位非豁免数字报 **medium**，把 `7 samples` 这类计数和 Cohen's d 等都当缺陷（干净稿实测 11 条 medium） | **默认关闭**；开启后仍豁免统计量、`±` 后离散度、百分比/倍数与样本计数名词 | `spec["require_units_for_numbers"] = True` |
| `rd.discussion_uncited` | 只认 `[key]` 方括号引用，作者—年份 `(Chen et al., 2022)` 一律当没引用报 **high**，且 `suggest` 动词触发面过宽 | 识别方括号数字/键引用与作者—年份引用；只对含外部文献指向词（prior studies/literature/according to 等）且无任何引用与数据锚点的句子报 **medium** 报告缺口 | 无（新默认即精确口径） |
| `rd.non_significant_claimed_as_effect` | 只要在含该名称的整句任意位置出现 `lower`/`increase` 等词就报 **high**（把“次要指标更低，且无严重不良事件”误判成不良事件增加） | 方向词必须紧跟在该比较名称之后的**同一子句**内（50 字符窗、遇 `and`/`but`/逗号/分号截断）且非 `no/not/without` 否定修饰 | 无（有正向单测验证真缺陷仍检出） |
| `rd.causal_overreach` | `CAUSAL_WORDS` 含 `because`/`therefore`/`due to`，讨论里解释局限（“due to residual confounding”）被判因果越界 | 只用明确因果动词（causes/caused/leads to/drives/proves 等），排除 `because`/`therefore` 与否定/hedged 句；`design` 增加 `cross-sectional` 别名，finding 附 `text` 与 `quote` | 保持 `design` 声明为 observational/cross-sectional 时生效 |
| `rd.interpretation_in_results` / `rd.mechanism_as_fact` | 把结果段解释句和讨论机制句一律判 `high`；讨论只要全段任意位置有一个 `may` 就完全豁免机制句 | 严重度降为 `medium`（规范/证据强度问题而非事实造假），讨论机制检查改为**逐句**判定未 hedged 且无引用归属的机制断言 | 无 |
| `rd.limitations_missing` | 只要 `limitations` 列表没传/为空就报 **high**，完全不看讨论正文有没有写局限性 | 同时检索讨论正文的 limitation/generalizability/residual confounding/局限 等线索；确实未找到才报 `medium` 报告缺口 | 无 |
| `rd.limitation_level_unknown` / `rd.limitation_level_narrow` | 强制要求局限性打上 `method/sample/measurement/statistics` 四级标签且至少两类，否则报 low/medium | **默认关闭**（真实局限性不是这四类枚举标签）；开启后才检查 `level` 字段 | `spec["enforce_limitation_levels"] = True` |
| `rd.errorbar_meaning_undeclared` / `rd.comparison_no_verdict` / `rd.statistic_missing` / `rd.negative_result_omitted` / `rd.conflicting_literature_ignored` | 一律 `high`（误差线含义/未写检验方法属于报告缺口） | 误差线若正文已写 `error bars ... SD/CI` 不重复报；报告缺口类降为 `medium` | 无 |
| `rd.overclaim` | `clearly`/`must` 触发 `ABSOLUTE` 且 `comparisons` 无 strength 标签时报 medium | 仅在严格绝对词（always/never/guarantee/universally）且已提供 comparisons 却未标强度时提示 | 无 |
| `rd.results_missing` / `rd.discussion_missing` | 只看 `results_text`/`discussion_text` 字段 | 若未传但给了 `manuscript_text`/`draft`，先从全文中按标题自动切出 Results 与 Discussion 再判断 | 无 |

### `paper_draft`（`pd.*`）

| 规则 | 原误报原因 | 本包默认行为与兼容方式 |
|---|---|---|
| `pd.uncited_claim`（干净稿实测 54 条 high） | 任何断言句没有引用和 `{M}` 材料锚点就报 high——但真实论文方法段、结果段、讨论自有数据句本来就没有文献引用，也没有 `{M1}` 标记 | 只在**材料锚点模式**（draft 含 `{...}` 标记、或显式传了非空 `materials`、或 `require_material_index=True`）下启用。bench 原 `uncited_claim` 场景因含 `{M2}` 仍原样通过 |
| `pd.materials_missing` / `material_*` | 没有材料索引就报 `materials_missing` high | `materials_missing` 只在材料锚点模式下报；显式提供 `materials` 时 `material_no_locator`/`material_unknown`/`material_unused` 照常检查 |
| `pd.unknown_source` | ① 没提供 `references` 时把所有引用判 unknown；② `[1-3]` 数字区间当成单个键名 `1-3`；③ 括号内 `(March, 2020)`、`(EC-2022-118)` 被当成作者—年份 | 仅在 `references` 非空、或 draft 内有 References 文献区（可直接查行匹配）、或显式 `require_reference_check=True` 时检查；`_cite_keys` 展开 `[1-3]`；数字键匹配 `reference.number`；月份与图表/卷号标签词排除出作者姓氏；支持在 draft 文后列表文本兜底查找 |
| `pd.citation_mismatch` | 用 `title` 做 15% 词汇重合硬判 medium（同义改写极易低于 15%） | 默认只在调用方显式提供 `ref["topic"]` 时检查；想用 `title` 判需显式 `check_title_overlap=True`（bench 的 `topic` 测试原样通过） |
| `pd.declaration_missing` | 只看 `spec["declarations"]` 字典字段，不看正文已经写好的声明 | 同时用正则检索 `draft` 全文里的 data availability、authors' contributions/CRediT、competing interests/funding/grant 等原文；bench 只删 `declarations.funding` 且 draft 无 funding 字样的场景仍照常触发 |
| `pd.figure_caption_mismatch` | 要求图的 `values` 数据点全部出现在题注文字里（真实图题注不需要罗列曲线点值） | **默认关闭** `values in caption` 比对；题注为空 `pd.figure_caption_missing` 等其余图规则照常 | 显式 `check_caption_values=True`（`bench_draft.py` 对应断言已显式更新为带此开关） |
| `pd.section_order_wrong` | `present.find("methods")` 子串搜索会匹配摘要里的 `Methods:` 标签或引言里的单词 `methods`，造成假顺序颠倒 | 只用独立标题行（剥离编号/Markdown/LaTeX 后的精确节名）且跳过 Abstract 区到 Introduction 之前的行来算顺序位置；找不到独立标题时不判顺序错误 |
| `pd.abstract_result_conflict` | 用字符串 `token in draft` 判断摘要数字是否在正文出现，`9-fold` 对正文单词 `three-fold` 之外也会把舍入值当冲突 | 改为数值集合 + 1 ulp 舍入容差比对，正文中的 `three-fold` 等英文数词折算成数值；裸整数（无单位非 fold/%）跳过；`9-fold` vs `three-fold` 正确定位冲突并附摘要逐字引文 `quote` |
| `pd.change_log_missing` | 只要没传 `change_log` 就报 medium（首次投稿根本没有修改记录） | 只在显式传了 `"change_log"` 键且为空、或显式 `require_change_log=True` 时触发（bench `d(change_log=[])` 原样通过） |

### `structure_logic`（`struct.*`）

- `research_question`、`conclusion`、`limitations` 未在 spec 单独传值时，从 `manuscript_text` 用句式与节标题提取回退；稿件本身写了 Conclusion 节/局限句就不会因字段没传而误报 `conclusion_missing`/`limitations_missing`。
  bench 的 `sl_concl` 稿件没有 Conclusion 节且 `conclusion=""`，仍原样报 `struct.conclusion_missing`。
- `struct.no_diagnosis` / `struct.dimension_missing`（以及 diagnosis 条目检查）：`diagnosis` 是对外的诊断交付物，审查一篇论文时不该要求输入里先有诊断清单。
  现在只有 `spec` 显式包含 `"diagnosis"` 键或 `audit_diagnosis_deliverable=True` 时才跑诊断交付完整性检查；直接审正文时跑研究问题、结论口径、局限、段落支持等规则。
- `struct.conclusion_exceeds_scope` 的因果词收紧为明确因果动词（去掉 `because`/`demonstrates`），未显式给 `design` 时若正文自报 observational/cross-sectional 也会识别。

## 4. 完整规则索引（`pd.*` / `struct.*` / `long.*` 全部保留）

下表摘自原包 `SKILL.md` 并保持可检索性；其中与上文默认变更相交的条目以本节上文说明的新默认口径为准。

（完整 `pd.*` 23 条、`struct.*` 25 条、`long.*` 32 条与 `pqa.*` 20 条规则表见同目录 `legacy-rules.md`；本文件只说明变更与调用方式，避免重复维护两份口径。）
