# 论文质量审查报告

> 本报告为对指定稿件的结构化质量审查工作成果，逐条给出原文定位、核验依据与修改建议。所有确认发现的原文引文均经过逐字子串回查。

## 一、基本信息与审查范围

- 案例标识（case_id）：`EXAMPLE-ONLY-clean-001`
- 稿件来源：`examples\manuscript-clean-example.txt`
- 稿件版本 / 哈希标识：`synthetic-clean-v1`（SHA-256：`388179bc063c4d4f01d21758e74bf23da187ec21e85307d2add141ab759440a8`）
- 识别研究设计：随机对照试验（随机分配分组）（识别来源：manuscript_text）
- 审查范围：全文（full_article）；提取字符数 13153，解析参考文献 5 条
- 运行与审查状态：**clean（通过）**；综合分级：**no_major_defect_detected（在已检查范围内未发现确认的中/高严重度问题）**
- 说明：以上分级仅用于作者修改优先级排序，不构成期刊接收/拒稿决定。

## 二、结果状态摘要（通过 / 问题 / 待复核 / 未检查）

本次审查覆盖 6 个检查项（含题面声明检查项与六类审查面），其中通过 6 项、发现问题 0 项、待复核 0 项、未检查 0 项（另有 0 项不适用）。共确认 0 项稿件问题（事实错误 0、证据不足 0、规范问题 0；高/中/低严重度 = 0/0/0），另有待复核事项 0 项、建议性意见 0 条。在已核查范围内未确认事实错误或方法/引用缺陷，维持通过结论；未获外部原文或不可读部分已如实列入边界，不作强行判定。

| 指标 | 数量 |
|---|---|
| 覆盖矩阵检查项总数 | 6 |
| 通过项（无确认问题且核查完成） | 6 |
| 问题项（关联确认问题） | 0 |
| 待复核项（证据边界未决） | 0 |
| 未检查项（原稿不可读等） | 0 |
| 不适用项（有具体理由） | 0 |
| 确认稿件问题合计（高/中/低） | 0（0 / 0 / 0） |
| 其中：事实错误 / 证据不足 / 规范问题 | 0 / 0 / 0 |
| 建议性意见（非确认缺陷） | 0 |

## 三、case 声明检查项与审查面逐项覆盖矩阵

| 检查项 ID | 检查项名称 | 来源 | 归类审查面 | 状态 | 确认发现 | 依据摘要 |
|---|---|---|---|---|---|---|
| F01 | 摘要与正文事实一致性 | case.json | 事实核验 | 通过 | 0 | 已执行以下核查且未发现确认问题：摘要—正文同语境非统计数值比对（摘要提取 4 个数值声明，一致匹配 4 处）；样本/分组账目核对（随机分组记录 [120]、分析人数记录 [118]）；百分比—计数复算 2 处。 |
| F02 | 引用支持与文献表闭合 | case.json | 引用支持 | 通过 | 0 | 已执行以下核查且未发现确认问题：文后参考文献解析 5 条（块覆盖率 100%）；正文引用标记提取 8 处，成功映射文后条目 8 处；匹配外部/案例所附文献原文或摘要并完成双侧对照的文献 0 条（其余文献外部原文未提供… |
| F03 | 方法设计与因果口径 | case.json | 方法设计 | 通过 | 0 | 已执行以下核查且未发现确认问题：研究设计识别为“随机对照试验（随机分配分组）”（来源：manuscript_text）；核对对照设置/比较条件描述、样本量估算报告（仅对 RCT 提示）、纳排与抽样说明；伦理适用性按人… |
| F04 | 统计报告一致性 | case.json | 统计报告 | 通过 | 0 | 已执行以下核查且未发现确认问题：含自由度 t 检验表达式检查 3 处，p 复算记录 3 次（覆盖统计量与自由度舍入区间及末位容差）；置信区间包含点估计检验 6 处，显著性声明与 p/CI 冲突扫描，F/χ² 表达式抽查。 |
| F05 | 论证链与学术规范 | case.json | 学术规范 | 通过 | 0 | 已执行以下核查且未发现确认问题：全文检索数据可用性、代码可用性、伦理审批/知情同意、利益冲突、资助与作者贡献声明（按适用性与全文范围判断）；检查全文标题结构（支持编号、Markdown、LaTeX、别名与合并标题），… |
| FACET-argument_chain | 论证链 | standard_six | 论证链 | 通过 | 0 | 已执行以下核查且未发现确认问题：检查结论与摘要结论中的因果越界（当前设计 随机对照试验（随机分配分组），因果识别策略未声明）；研究问题/目的定位=已定位，局限性表述定位=已定位，普遍性强推荐扫描。 |

## 四、题面六类审查面覆盖总览

| 审查面 | 状态 | 确认问题数 | 待复核数 | 已执行的核查内容 |
|---|---|---|---|---|
| 事实核验 | 通过 | 0 | 0 | 摘要—正文同语境非统计数值比对（摘要提取 4 个数值声明，一致匹配 4 处）；样本/分组账目核对（随机分组记录 [120]、分析人数记录 [118]）；百分比—计数复算 2 处；论断原文逐字回查（全文 89 个正文句/表格行单元） |
| 引用支持 | 通过 | 0 | 0 | 文后参考文献解析 5 条（块覆盖率 100%）；正文引用标记提取 8 处，成功映射文后条目 8 处；匹配外部/案例所附文献原文或摘要并完成双侧对照的文献 0 条（其余文献外部原文未提供时不臆断不支持） |
| 方法设计 | 通过 | 0 | 0 | 研究设计识别为“随机对照试验（随机分配分组）”（来源：manuscript_text）；核对对照设置/比较条件描述、样本量估算报告（仅对 RCT 提示）、纳排与抽样说明；伦理适用性按人类/动物研究分别判断 |
| 统计报告 | 通过 | 0 | 0 | 含自由度 t 检验表达式检查 3 处，p 复算记录 3 次（覆盖统计量与自由度舍入区间及末位容差）；置信区间包含点估计检验 6 处，显著性声明与 p/CI 冲突扫描，F/χ² 表达式抽查 |
| 论证链 | 通过 | 0 | 0 | 检查结论与摘要结论中的因果越界（当前设计 随机对照试验（随机分配分组），因果识别策略未声明）；研究问题/目的定位=已定位，局限性表述定位=已定位，普遍性强推荐扫描 |
| 学术规范 | 通过 | 0 | 0 | 全文检索数据可用性、代码可用性、伦理审批/知情同意、利益冲突、资助与作者贡献声明（按适用性与全文范围判断）；检查全文标题结构（支持编号、Markdown、LaTeX、别名与合并标题），报告缺口统一归为规范问题而非实质错误 |

## 五、确认问题清单（事实错误 / 证据不足 / 规范问题）

本次审查未确认任何事实错误、证据不足或规范问题缺陷。

### 已核查通过的正面证据示例（非凭空给“通过”）

- **样本账目核对**（行 6 · §Abstract · 句 4）：> Results: A total of 120 participants were randomized (60 intervention, 60 control) and 118 were included in the primary analysis (59 per group).
- **对照设置说明**（行 5 · §Abstract · 句 2）：> Methods: We conducted a two-arm parallel randomized controlled trial comparing a 4-week structured sleep hygiene programme with an active sleep-education control in adults with mild insomnia.
- **伦理审批/知情同意声明**（行 14 · §2.1 Study design and participants）：> episode, or current hypnotic medication use. All participants provided written informed consent. The study protocol was approved by the institutional ethics committee (approval EC-2022-118) and the trial was registered
- **数据可用性声明**（行 30 · §2.6 Declarations）：> for publication: Not applicable; no identifiable individual data are reported. Availability of data and materials: Deidentified participant-level data and the analysis code are available in a public repository at https:
- **代码可用性声明**（行 26 · §2.5 Statistical analysis）：> intervals. Analyses used R version 4.3.1 and the prespecified script archived with the code repository. 2.6 Declarations Ethics approval and consent to participate: The institutional ethics committee approved the protocol
- **利益冲突声明**（行 31 · §2.6 Declarations）：> in a public repository at https://doi.org/10.5281/zenodo.7654321 (version 1.0). Competing interests: The authors declare that they have no competing interests. Funding: This work was supported by the National Health Research
- **资助声明**（行 32 · §2.6 Declarations）：> Competing interests: The authors declare that they have no competing interests. Funding: This work was supported by the National Health Research Fund (grant NHRF-2022-041). The funder had no role in study design
- **作者贡献声明**（行 33 · §2.6 Declarations）：> had no role in study design, data collection, analysis, or manuscript writing. Authors' contributions: L.Z. and M.W. conceived and designed the study; L.Z., H.S., and R.K. acquired and analysed the data; L.Z. drafted the
- **局限性说明**（行 63 · §4 Discussion）：> difference, although participant expectancy cannot be fully excluded. Several limitations should be considered. First, participants and session leaders could not be blinded to group allocation, which may allow

## 六、待复核项（未确认，不冒充缺陷结论）

当前没有需要人工补充确认的待复核事项（外部文献未提供原文的常规边界见第九节说明）。

## 七、未检查项与运行边界

覆盖矩阵中没有标记为“未检查”的检查项。

**依据与边界说明：**
- 未报告不等于做错：凡属未报告/未检索到的内容均按规范问题（reporting_gap/norm_issue）或建议呈现，绝不表述为研究未做该方法或未获批准的事实。
- 统计量（p、t/F 与自由度、n、置信区间上下限与置信水平、SD/SE、效应量 r/R²/d/OR/HR、α）不参与单位缺失或图值包含检查；复算比较采用末位舍入/截断区间容差。
- 引文支持核验分层：引用编号/作者年份与文后列表闭合性为确定性核验；论断是否被文献支持在获得文献原文/摘要或案例文献记录时做文本对照并保留双侧引文，仅有题名而重合不足时只列待复核。
- 图内像素、扫描页无文字层部分与未提供的原始数据集不在自动判定范围内；相关页码或文件已在 sources/limits 中列明，需环境 OCR 或图表工具进一步核查。
- 本报告不是期刊录用/拒稿决定；publication_decision 固定为 null。

**运行与材料限制（limits）：**
- 审查员补充条目处理：新增 0、引文自动对齐 0、合并入已有 0、引文未核实转待复核 0、格式不符忽略 0。

## 八、建议性意见（单独呈现，不计入确认缺陷）

无额外建议性意见。

## 九、引用—文献逐条对应核查记录

文后参考文献解析 5 条；正文引用提及 8 处；成功映射文后条目 8 处；未在列表中找到对应条目的独立引用标签 0 个；匹配到外部/所附文献原文并完成内容对照的文献 0 条。完整机器可读记录见 `result.json` 的 `citation_checks` 字段。

| 正文引用标记 | 文献表条目编号 | 文献表闭合 | 支持关系核验状态 | 正文引文位置 |
|---|---|---|---|---|
| Smith 2019 | Smith 2019 | resolved | bibliographic_match_confirmed_external_source_not_supplied | 行 10 · §1 Introduction · 句 1 |
| Johnson 2020 | Johnson 2020 | resolved | bibliographic_match_confirmed_external_source_not_supplied | 行 10 · §1 Introduction · 句 2 |
| Garcia 2021 | Garcia 2021 | resolved | bibliographic_match_confirmed_external_source_not_supplied | 行 10 · §1 Introduction · 句 3 |
| Chen 2022 | Chen 2022 | resolved | bibliographic_match_confirmed_external_source_not_supplied | 行 10 · §1 Introduction · 句 4 |
| Patel 2023 | Patel 2023 | resolved | bibliographic_match_confirmed_external_source_not_supplied | 行 10 · §1 Introduction · 句 4 |
| Chen 2022 | Chen 2022 | resolved | bibliographic_match_confirmed_external_source_not_supplied | 行 63 · §4 Discussion · 句 2 |
| Patel 2023 | Patel 2023 | resolved | bibliographic_match_confirmed_external_source_not_supplied | 行 63 · §4 Discussion · 句 2 |
| Garcia 2021 | Garcia 2021 | resolved | bibliographic_match_confirmed_external_source_not_supplied | 行 63 · §4 Discussion · 句 4 |

## 十、数值与统计复核记录

复核日志共记录 13 条：一致 13、不一致 0、不可直接计算/边界项 0。比较均计入报告小数末位的舍入或截断容差。

- `ci_contains_estimate` [consistent] 位置 行 6 · §Abstract · 句 5：输入 {"estimate": 4.1, "ci_low": 2.0, "ci_high": 6.2, "tolerance": 0.1} → 计算 {}
- `student_t_p` [consistent] 位置 行 6 · §Abstract · 句 6：输入 {"t": 3.8, "df": 115.2, "reported_p": "= 0.00023", "alpha": 0.05} → 计算 {"two_sided_p_min": 0.000223708521, "two_sided_p_max": 0.00023804713}
- `ci_contains_estimate` [consistent] 位置 行 6 · §Abstract · 句 6：输入 {"estimate": 4.1, "ci_low": 2.0, "ci_high": 6.2, "tolerance": 0.1} → 计算 {}
- `student_t_p` [consistent] 位置 行 41 · §3.2 Primary outcome · 句 20：输入 {"t": 3.87, "df": 114.0, "reported_p": "< 0.001", "alpha": 0.05} → 计算 {"two_sided_p_min": 0.0001738751, "two_sided_p_max": 0.00018623595}
- `ci_contains_estimate` [consistent] 位置 行 41 · §3.2 Primary outcome · 句 20：输入 {"estimate": 4.1, "ci_low": 2.0, "ci_high": 6.2, "tolerance": 0.1} → 计算 {}
- `student_t_p` [consistent] 位置 行 41 · §3.2 Primary outcome · 句 21：输入 {"t": 3.8, "df": 115.2, "reported_p": "= 0.00023", "alpha": 0.05} → 计算 {"two_sided_p_min": 0.000223708521, "two_sided_p_max": 0.00023804713}
- `ci_contains_estimate` [consistent] 位置 行 41 · §3.2 Primary outcome · 句 21：输入 {"estimate": 4.1, "ci_low": 2.0, "ci_high": 6.2, "tolerance": 0.1} → 计算 {}
- `ci_contains_estimate` [consistent] 位置 行 41 · §3.2 Primary outcome · 句 22：输入 {"estimate": 4.0, "ci_low": 1.9, "ci_high": 6.1, "tolerance": 0.1} → 计算 {}
- `ci_contains_estimate` [consistent] 位置 行 44 · §3.3 Secondary outcomes and harms · 句 24：输入 {"estimate": -4.5, "ci_low": -7.2, "ci_high": -1.8, "tolerance": 0.1} → 计算 {}
- `arm_sum_accounting` [consistent] 位置 行 6 · §Abstract · 句 4：输入 {"arm_counts": [60, 60], "stated_total": 120} → 计算 {"arm_sum": 120, "difference": 0}
- `arm_sum_accounting` [consistent] 位置 行 38 · §3.1 Participant flow and baseline charac · 句 14：输入 {"arm_counts": [60, 60], "stated_total": 120} → 计算 {"arm_sum": 120, "difference": 0}
- `percent_from_count_table_cell` [consistent] 位置 行 49 · §3.3 Secondary outcomes and harms：输入 {"cell": "34 (56.7%)", "column_index": 1, "count": 34, "denominator_from_header": 60, "reported_pct": 56.7, "tolerance_pct_points": 0.12} → 计算 {"computed_pct": 56.6667}
- `percent_from_count_table_cell` [consistent] 位置 行 49 · §3.3 Secondary outcomes and harms：输入 {"cell": "35 (58.3%)", "column_index": 2, "count": 35, "denominator_from_header": 60, "reported_pct": 58.3, "tolerance_pct_points": 0.12} → 计算 {"computed_pct": 58.3333}

## 十一、材料来源与执行记录

- `examples\manuscript-clean-example.txt`（角色：manuscript，提取方式：plain_text，页数：非分页文本，SHA-256：`388179bc063c4d4f01d21758…`）

**审查执行与修订记录（change_records）：**
- 步骤 1：result.json 与 review_report.md 已在解析稿件前落盘（）
- 步骤 2：{'added': 0, 'auto_aligned': 0, 'pending_unverified': 0, 'merged_into_existing': 0, 'skipped_invalid': 0}（）
- 步骤 reviewer_notes_merged：reviewer_notes_merged（）
- 步骤 2：完成阶段 6 个，产出确定性发现 0 条（）
- 步骤 3：所有确认发现引文通过逐字回查，output_contract 字段逐项填充（）
- 步骤 2：解析 89 个正文句/条目单元、5 条参考文献（）
- 步骤 3：完成统计复算、摘要—正文数值比对、样本账目、引用闭合与支持对照、方法因果与规范检查（）
- 步骤 4：覆盖矩阵 6 行；确认发现 0、待复核 0、建议 0（）
