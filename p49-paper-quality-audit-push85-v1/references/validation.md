# 本地验证方法与可复跑命令（维护者参考）

> 本页所有验证均针对本地 `EXAMPLE ONLY` 合成夹具与规则单元测试/bench，不是平台正式案例或平台得分。
> 正式审查时评测 Agent 不应运行本页测试命令；正式工作流只跑 `SKILL.md` 的 `audit_case.py` 命令。

## 1. 一键复跑命令（全部使用 `python -B`，不留 `__pycache__`）

在包根目录执行：

```bash
python -B -m unittest discover -s tests -v
python -B scripts/bench_quality.py
python -B scripts/bench_draft.py
python -B scripts/bench_sections.py
```

注意：不要在包内用 `python -I` 跑测试（`-I` 会屏蔽用户 site-packages，导致可选 PDF/科学库不可见，干扰降级路径验证）。
包审计使用 `python -I playground/audit_skill_package.py <包路径>`（该审计脚本不导入包代码）。

测试中的所有临时案例目录、PDF 夹具、输出目录均通过 `tempfile.mkdtemp()` 建在系统临时目录并在用例结束时清理，不写入包目录。

## 2. 测试与 bench 组成

### 单元测试（`tests/` 两个文件）

- `tests/test_qualityrun_v21.py`（原包 19 项，未改动断言）：
  LaTeX/Markdown 标题识别、`Results continuation` 不误判为标题、非法 rating/severity/defect_class 拒绝且不静默降级、
  非数值/负容差拒绝、负样本量/小数样本量拒绝、假设句与方法段 therefore 不误判因果结论、真实讨论因果越界检出、
  无标题显式因果结论检出（本包修复后仍通过）、拒绝路径保留 `case_id`/`output_contract`/receipt、CLI 参数错误 exit 5 写结果、`secrun` 拒绝保留契约字段。
- `tests/test_audit_case_push85.py`（新增 15 项，全部 `EXAMPLE ONLY` 本地合成夹具）：
  1. 纯标准库 Student-t / χ² / F 分布与精确临界值核对（有 scipy 时追加随机交叉核对，无 scipy 跳过交叉核对不影响通过）；
  2. 舍入/截断区间容差（`t(24)=2.064, p=0.05` 一致，`t=3.80, p=0.00023` 一致而 `p=0.081` 不一致且改变显著性）；
  3. 统计量豁免（CI 负上下界、Cohen's d、r、n、SD、α 等）与 `R2` 标签数字 `2` 不误入豁免集合守卫；
  4. `sections.py` `results_discussion` 干净全文 0 high/medium，非显著被夸大、观察性因果越界等真缺陷仍报，混杂解释（due to）不误报；
  5. `structure_logic` 直接给全文无 `diagnosis` 时不报诊断缺失/结论缺失/研究问题缺失；
  6. `qualityrun` 结论末句为未来研究句时仍检出前句因果越界、`results in Table` 不触发因果、`legacy_sections` 支持 `results_discussion`、`_write` 同步写 Markdown；
  7. 干净全文端到端（TXT 作者—年份、多页 PDF、TXT 横断面观察）零确认发现、零待复核、六面全 pass、`output_contract` 全键与中文别名非空、`result_status` 桶互斥完备、引文在原稿对应 PDF 页逐字可找、JSON 与 Markdown 无面向评审字样、两次运行逐字节一致；
  8. `case.json` 不声明文件路径时从输入目录自动发现稿件；
  9. 10 类植入缺陷端到端（其中摘要—正文冲突与因果越界用多页 PDF 验证原页引文）；
  10. 数字引用区间 `[1-3]` 展开不误报、文献表完全缺失时不报假引用只列待复核；
  11. 随附被引文献 PDF 与正文论断冲突时检出 `ft.citation_support_mismatch`（证据不足），文献侧引文在文献 PDF 中逐字可找；
  12. `review_notes` 假引文拦截转待复核、`dismiss` 留痕且剩余确定性 ID 稳定、干净稿加伪造高严重度 note 仍保持 `clean`、facet `not_applicable` 需理由且生效；
  13. 无文字层空白 PDF 降级 `undetermined`、缺失 `case.json` 降级 exit 0 写结果、`python -B -S`（无 site-packages 纯标准库）TXT 端到端 `clean`；
  14. `SKILL.md` YAML frontmatter 有效、主路径在 Optional 前不含测试/bench 步骤、`SKILL.md` 引用的包内路径全部存在、30 个 `ft.*` 规则全部在方法文档列明、`GITHUB_URL.txt` 与原文一致、`SUBMISSION.md` 三块标题与 references 文件齐备；
  15. （上述子项组织为 15 个测试方法）再加 2 个专门方法：`test_docx_and_latex_input_paths`（标准库 zip 构造 DOCX 全文审查 `clean` 且不伪造页数；LaTeX `\bibitem`+`\cite` 解析并检出缺失 bib key）与 `test_output_contract_list_and_schema_forms`（`output_contract` 为字符串列表或 JSON-schema `properties`/`required` 形式时键齐全且核心结构非 null）。再加 1 个低级别缺口同义表述守卫方法 `test_low_gap_synonyms_positive_and_negative`（英文 included as supplementary files / we tested whether 与中文见补充材料、向作者申请、拟探究、Objective 段、标题目的，及真正缺失时仍报 low、拟合不误判的负向测试）。新增合计 **18 个测试方法**，加原包 19 项共 **37 项**。

### 自带 bench（3 个脚本）

| bench | 原包场景数 | 本包场景数 | 说明 |
|---|---|---|---|
| `scripts/bench_quality.py` | 21 | 21 | 未改断言；全部原场景与契约检查通过 |
| `scripts/bench_draft.py` | 35 | 36 | 1 条断言显式更新（见下），新增 1 个全文零误报场景 `fp_real_fulltext_prose` |
| `scripts/bench_sections.py` | 55 | 57 | 1 条断言显式更新（见下），新增 2 个误报守卫场景 |
| 合计 | 111 | 114 | 各 bench 的 clean baseline 仍要求**零发现** |

## 3. 旧 bench 断言显式更新清单（不悄悄删改）

1. `bench_sections.py` 的 `rd_unitless` → 替换为 `rd_unitless_opt_in` + `fp_rd_samples_count_default`：
   - 原因：原断言要求 `"We observed 7 samples with no change."` 触发 `rd.unitless_number`，即把“观察到 7 个样本”中的计数 7 当作缺少物理单位。这属于已被实测证实的误报（原包该句正是一个必须零发现的守卫语义，却被当成正例）。且干净全文实测 `rd.unitless_number` 单规则产生 11 条 medium 误报，诱导 Agent 给 p 值、效应量或计数编造单位（违反 LESSONS L1“规则不得惩罚正确内容”）。
   - 影响：默认 `unitless_number` 关闭；显式 `require_units_for_numbers=True` 时真正无单位测量值仍报 medium（正向测试覆盖）；原句默认零发现（反向测试覆盖）。样本计数 7 在任何模式下都不因缺单位被报。
2. `bench_draft.py` 的 `caption_mismatch` → 场景保留原名与期望规则 `pd.figure_caption_mismatch`，输入显式加 `check_caption_values=True`：
   - 原因：原规则要求 `figures[].values`（图的数据值）全部出现在 `caption` 字符串里，否则报 high `figure_caption_mismatch`。真实科研图形的题注描述坐标、面板与误差线含义，不会罗列曲线上每个数据点；干净全文自然抽取实测误报 2 条 high。
   - 影响：默认不在题注里强查每个绘图值，题注缺失 `pd.figure_caption_missing` 与编号跳号等其他图规则保持原行为；调用方确实定义了“题注必须列出值”的交付契约时可显式开启并检出。

## 4. 本机真实验证结果记录（2026-12-27 本机实测）

环境：Windows 11（10.0.26300）、Python 3.14.2、PyMuPDF 1.28.2、scipy 可用（仅用于交叉核对测试，运行时不依赖）。

### 单元测试与 bench

| 项目 | 基线（原包临时副本实测） | 本包实测结果 | 耗时（本机墙钟） |
|---|---|---|---|
| `python -B -m unittest discover -s tests` | 19/19 OK（0.039s 内部计时） | **37/37 OK**（19 项原测试未改断言 + 18 项新增测试，含多次真实 CLI 子进程调用） | 约 11–12s |
| `scripts/bench_quality.py` | 21/21 pass | **21/21 pass** | 约 0.17s |
| `scripts/bench_draft.py` | 35/35 pass | **36/36 pass**（原 35 + 1 个全文零误报场景） | 约 0.13s |
| `scripts/bench_sections.py` | 55/55 pass | **57/57 pass**（原 55 + 2 个误报守卫场景；1 条有害误报断言改为 opt-in 正向 + 默认守卫） | 约 0.13s |
| bench 合计 | 111/111 | **114/114**（全部 clean baseline 0 发现） | — |

### 干净全文误报前后对照（同一 `EXAMPLE ONLY` 富全文，统计自洽、5 条规范文献）

- `secrun results_discussion`（自然抽取 Results/Discussion 与 Table 2 values 等同一 spec）：
  - 原包：`status=blocked`，**47 条 high/medium**（36 high = 34 `rd.value_not_in_figures` + 1 `rd.non_significant_claimed_as_effect` + 1 `rd.discussion_uncited`；11 medium = `rd.unitless_number`），`audit_report`/`evidence_and_boundaries`/`result_status` 全为 `null`。
  - 本包同 spec：`status=clean`，**0 条发现**（0 high/0 medium/0 low），三段契约字段均为非空结构。
- `secrun paper_draft`（自然抽取 draft、title 型 references、图对象，同一 spec）：
  - 原包：`status=blocked`，**61 条 high/medium**（55 high = 54 `pd.uncited_claim` + 1 `pd.materials_missing`；6 medium = 1 `pd.section_order_wrong` + 4 `pd.declaration_missing` + 1 `pd.change_log_missing`），三段契约字段 `null`。
  - 本包同 spec：`status=clean`，**0 条发现**，三段契约字段非空。
  - 补充另一组带 `declarations`/`figures.values` 的 spec 下原包实测为 60 条 high/medium（含 2 条 `pd.figure_caption_mismatch` high 与 1 条 `pd.declaration_missing` medium）；`qualityrun` 传 `legacy_sections` 混合 spec 实测 66 条（且 `results_discussion` 在 `limits` 中被拒绝运行）。两次基线原始明细均保留在本机验证工作目录日志中。
- 新主路径 `audit_case.py`（4 个干净变体的 `case.json` 均故意不写稿件路径，纯目录发现）：
  - `CLEAN_RCT_AY_TXT`（作者—年份 RCT）：`status=clean`，`audit_report=0`，高/中/低计数全 0，建议 0，待复核 0，覆盖矩阵 7 行（5 个声明检查项 R1–R5 全部保留，另补 2 行使六类审查面齐备），六面全 `pass`；进程内审查 **0.130s**，CLI 墙钟 **0.325s**。
  - `CLEAN_RCT_NUM_TXT`（数字 `[1]` 引用 RCT）：`clean`，确认 0，建议 0，待复核 0，六面全 `pass`；进程内 **0.131s**，CLI 墙钟 **0.342s**。
  - `CLEAN_OBS_TXT`（横断面观察性研究）：`clean`，确认 0，建议 **1**（单独在 `suggestions`），待复核 0，六面全 `pass`；进程内 **0.118s**，CLI 墙钟 **0.319s**。
  - `CLEAN_RCT_PDF`（多页 PDF 主稿）：`clean`，确认 0，建议 0，待复核 0，六面全 `pass`，引文页码回查断言通过；进程内 **0.217s**，CLI 墙钟 **0.448s**。
  - 四者 `output_contract` 全部键均存在且非 null，引文均在原稿原文中逐字可找。

### 植入缺陷检出前后对照（同一输入字符串）

- 上述 6 个与基线相同的植入缺陷：原包 `qualityrun.py` 主路径 **0/6 检出**（6 次全部 `status=clean`、稿件层面 finding 0）。
- 本包 `audit_case.py` 同输入：**6/6 检出**（全部 `status=blocked` 且有 high 确认发现，`quote` 全部逐字核验通过）：
  - 摘要—正文数值冲突：`ft.abstract_body_conflict`（事实错误/high）；
  - 作者—年份假引用与数字假引用 `[9]`：`ft.citation_not_in_reference_list`（事实错误/high）；
  - `t=3.80, p=0.081`：`ft.t_p_inconsistent`（事实错误/high）；
  - 横断面结论因果越界（后紧跟未来研究句）：`ft.causal_overreach`（证据不足/high）；
  - 主要结局 `p=0.24`/CI 跨 0 但摘要与结论写 `significantly increased`：`ft.significance_cross_section_conflict`（事实错误/high，跨章主要结局显著性对照检查）。
- 额外验证：随附被引文献 PDF 时 `ft.citation_support_mismatch` 检出 1 条（类型 `证据不足`，严重度 medium），匹配文献来源数 `reference_sources_matched=1`，文献侧引文在被引 PDF 提取文本中逐字核验通过。单元测试中另外 10 类植入场景（含样本、CI、百分比、区间引用、文献表缺失降级等）端到端全部按预期通过。

### 可靠性、纯标准库与包合规

- `python -B -S`（完全无 site-packages）对 TXT 干净全文端到端运行：退出码 0，`status=clean`，0 确认发现。
- `python -I playground/audit_skill_package.py github_export/p49-paper-quality-audit-push85-v1`：`valid: true`，无错误；UTF-8 文件 **39 个**，总计 **1,045,334 字节**（约 1.02 MB），最大单文件 **182,980 字节**（`scripts/sections.py`），无 symlink、无二进制、无缓存目录。
- `SKILL.md` 大小：**39,751 → 14,846 字节**（减少约 62.7%），YAML frontmatter 有效。
- 原包 `github_export/p49-paper-quality-audit-v2`：22 个文件 SHA-256 与开工前快照 100% 相同（未改一字节）；新包 `GITHUB_URL.txt` 与原包字节相同。
- **未验证**：Harbor 官方 DeepSeek Harness 平台运行、隐藏 3 案例与白板、平台最终分数均未在本地执行（由平台统一评分）。
