# 完整规则清单（可复用审查清单资源）

本文件集中保留历史规则索引供人工复用与检索，主路径无需阅读。
历史规则中已收窄或改为 opt-in 的默认口径以 `references/legacy-routes.md` 为准；
新主路径规则以 `references/methods-and-limits.md` 第 4 节为准。

### qualityrun v2.1 —— 十一维评价与证据 gate（完整规则索引，20 条）

| rule | 默认 severity | 判定与边界 |
|-|-|-|
| `pqa.reviewer_substantiated_issue` | 由 assessment 给出并受锚点约束 | 经原文证据验证的实际逐维问题，不是模板 finding |
| `pqa.novelty_without_contrast` | medium | 有创新声称但未定位先行工作/基线对照；报告缺口 |
| `pqa.design_question_mismatch` | high | 明确声明的研究问题类型与设计不能回答彼此 |
| `pqa.comparative_design_no_control` | high | 比较型实验设计无对照/比较组声明 |
| `pqa.causal_conclusion_exceeds_design` | high | 非实验设计出现明确因果结论 |
| `pqa.sample_accounting_impossible` | high | 实算 analysed_n − recruited_n > 0 |
| `pqa.numeric_reporting_inconsistent` | high | 两个声明数值之差的绝对值实际超过容差 |
| `pqa.full_article_sections_missing` | high | 明确 full_article 的必要章节缺失；先排查抽取完整性 |
| `pqa.references_section_unresolved` | high | 有引用标记但 full article 未能解析参考文献节 |
| `pqa.data_availability_missing` | medium | full article 无数据可用性声明（正文已有声明时不报） |
| `pqa.code_availability_missing` | medium | 明确 computational study 无代码/伪代码声明 |
| `pqa.ethics_statement_missing` | medium | 明确人/动物研究无伦理/知情声明，属于报告缺口 |
| `pqa.competing_interests_missing` | medium | full article 无利益冲突声明 |
| `pqa.invalid_review_schema` | review_process | 评级/严重度/类别/维度/样本量/容差非法；不静默 reinterpret，受影响维度进 not_checked |
| `pqa.dimension_not_assessed` | review_process | 十一维之一没有审查 assessment；不等于论文方法错误 |
| `pqa.assessment_without_evidence` | review_process | 有维度评级但无原句，也无有界不可评说明 |
| `pqa.review_evidence_not_in_source` | high / review_process | 审查所引原句经空白归一化后仍不在原稿，阻止提交 |
| `pqa.concern_without_source` | high / review_process | 具体实质 concern 没有原句且无报告缺口边界 |
| `pqa.legacy_audit_failed` | review_process | 已请求旧规则但该旧 pass 不能执行；不掩盖失败 |
| `pqa.input_not_readable` | undetermined | 无原稿或原稿文字层不可读，十一维均未检查 |

### paper_draft —— 正文、引用、图、声明（完整规则索引，23 条）

| rule | severity | 证明什么 |
|-|-|-|
| `pd.draft_missing` | high | 没有提供正文，无稿可审 |
| `pd.sections_missing` | high | 学科模板要求的章节在正文中缺席 |
| `pd.section_order_wrong` | medium | 必备章节出现顺序与模板不符——层级被打乱 |
| `pd.declaration_missing` | medium | 四项必备声明之一缺失 |
| `pd.materials_missing` | high | 无材料索引，任何事实论断都无法溯源 |
| `pd.material_no_locator` | high | 材料无位置，引用它的论断无法核验 |
| `pd.material_unknown` | high | 正文引用了索引中不存在的材料 |
| `pd.material_unused` | medium | 索引中的材料没有任何句子引用 |
| `pd.uncited_claim` | high | 断言句无引用无材料锚点，读者无法核对 |
| `pd.unknown_source` | high | 引用了文献表中不存在的文献（方括号键与作者-年份两种写法同权） |
| `pd.citation_mismatch` | medium | 被引文献与句子主题重合低于 15%——装饰性引用信号 |
| `pd.citation_padding` | low | 一句挂四条以上引用——通常是凑数 |
| `pd.trend_as_causation` | high | 观察性研究使用因果措辞 |
| `pd.value_not_in_materials` | high | 正文数值不在其引用的材料中 |
| `pd.figure_caption_missing` | high | 图无题注 |
| `pd.figure_caption_mismatch` | high | 图数据中的值不在题注里——图文不一致 |
| `pd.figure_uncited` | medium | 图备好了但正文从未提及 |
| `pd.figure_numbering_gap` | medium | 图编号跳号——疑似删图后未同步 |
| `pd.abstract_result_conflict` | high | 摘要中的数值不在正文出现——两半不一致 |
| `pd.term_variant_used` | medium | 术语的已声明变体出现在正文——同一概念两种写法 |
| `pd.reference_metadata_incomplete` | medium | 文献缺作者/年份/期刊等识别信息 |
| `pd.reference_no_doi` | low | 声明需要 DOI 的文献没有 DOI |
| `pd.change_log_missing` | medium | 无修改记录，修订轨迹丢失 |

### structure_logic —— 论证链与结构诊断（完整规则索引，25 条）

| rule | severity | 证明什么 |
|-|-|-|
| `struct.no_manuscript` | high | 正文与段落都未提供 |
| `struct.research_question_missing` | high | 无明确研究问题 |
| `struct.question_absent_from_text` | high | 研究问题与正文措辞几乎不重叠 |
| `struct.conclusion_missing` | high | 有研究问题但没有结论——引言提出的问题没有被回应 |
| `struct.contribution_unanchored` | high | 声称的贡献未锚定到交付它的章节 |
| `struct.contribution_anchor_unknown` | medium | 贡献指向正文不存在的位置 |
| `struct.no_diagnosis` | high | 未提供结构诊断——交付物缺失 |
| `struct.dimension_missing` | high | 六个必查维度有缺 |
| `struct.dimension_unknown` | low | 诊断维度超出任务定义的六维 |
| `struct.finding_no_evidence` | high | 发现不引用原文——无法与想象出的缺陷区分 |
| `struct.evidence_not_in_text` | high | 发现所引文本在稿件中不存在——疑似编造 |
| `struct.finding_no_locator` | high | 发现无章节/段落/页定位 |
| `struct.style_as_defect` | high | 风格偏好被报成结构缺陷 |
| `struct.suggestion_missing` | high | 实质性发现无修改建议 |
| `struct.suggestion_no_action` | high | 建议无可执行动作（移/合/拆/删/增） |
| `struct.suggestion_orphaned` | medium | 建议指向不存在的发现 |
| `struct.multiple_claims` | medium | 一段承载多个论点 |
| `struct.orphan_paragraph` | medium | 段落无论点——装饰性段落 |
| `struct.claim_without_support` | high | 论点无支持指针（引用/图/表/段落） |
| `struct.circular_support` | high | 论点由同一大纲中的另一论点支持——自我循环 |
| `struct.support_weaker_than_claim` | high | 证据弱于它被要求承载的论点 |
| `struct.duplicate_paragraph` | medium | 两段内容高度重复 |
| `struct.section_interleaved` | medium | 章节中断后恢复——疑似块错位 |
| `struct.conclusion_exceeds_scope` | high | 结论使用了设计无法支持的因果措辞 |
| `struct.limitations_missing` | medium | 有边界性结论却全文无局限说明 |

### longdoc —— 学位论文章章一致性（完整规则索引，32 条）

| rule | severity | 证明什么 |
|-|-|-|
| `long.no_chapters` | high | 未提供章节 |
| `long.outline_item_unwritten` | high | 大纲条目无对应章节——计划与文档不符 |
| `long.chapter_not_in_outline` | medium | 章节映射到不存在的大纲条目 |
| `long.argument_element_missing` | high | 论证的一段（问题/方法/结果/讨论/局限）无章承载 |
| `long.reference_section_missing` | medium | 无参考文献部分 |
| `long.figure_list_missing` | medium | 无插图清单 |
| `long.appendix_missing` | medium | 未声明附录 |
| `long.terminology_missing` | high | 无术语表——同一概念可被写成两种样子 |
| `long.symbol_table_missing` | medium | 无符号表 |
| `long.term_variant_declared` | low | 术语声明了变体 |
| `long.duplicate_definition` | medium | 同一术语在两章定义 |
| `long.claim_no_citation` | high | 章内论断未绑定引用 |
| `long.citation_unknown` | high | 章内引用了文献表之外的文献 |
| `long.citation_conclusion_mismatch` | high | 被引文献与论断主题几乎不重叠 |
| `long.questionable_citation` | medium | 重合度 15%-35%——疑似二手引用，需人工复核 |
| `long.conclusion_contradiction` | high | 两章对同一事项给出相反结论 |
| `long.numbering_unreadable` | medium | 章号非整数，编号无法核对 |
| `long.numbering_gap` | high | 章号不是 1..n——缺章或重号 |
| `long.dangling_crossref` | high | 交叉引用指向不存在的章 |
| `long.figure_numbering_gap` | medium | 图编号不是 1..n |
| `long.figure_ref_unknown` | high | 正文指向文档中不存在的图号 |
| `long.definition_unused` | medium | 定义未被任何后续章节使用 |
| `long.toc_incomplete` | medium | 目录漏掉已存在的章 |
| `long.no_chapter_changelog` | medium | 章无修改历史 |
| `long.change_no_reason` | medium | 修改条目只说改了什么不说为什么 |
| `long.change_impact_untraced` | medium | 修改涉及他章定义的术语但未列出波及章 |
| `long.word_budget_unmeasured` | low | 声明了字数预算但未记录实际字数 |
| `long.word_budget_off` | medium | 实际字数偏离预算 40% 以上——论证失衡信号 |
| `long.chapter_no_question` | medium | opt-in：章未声明它回答什么问题 |
| `long.authorship_undeclared` | medium | opt-in：章未声明作者撰写还是机器生成 |
| `long.feedback_not_decomposed` | high | opt-in：审稿意见未分解为可跟踪动作 |
| `long.action_no_status` | medium | opt-in：动作项无状态 |

### Failure handling —— 拒绝运行（1 条）

| rule | severity | 说明 |
|-|-|-|
| `audit.no_section` | high（finding 字段；secrun 顶层 `status` 为 `undetermined`，退出码 5） | spec 文件缺失或不可读、不是 JSON 对象、未声明 section 或 section 名未知——写 status 为 undetermined 的 result.json，绝不抛 traceback |


### `results_discussion`（`rd.*`）与新版主路径规则索引说明

- `results_discussion` 当前实现共 **19 个不同规则 id**：`rd.causal_overreach`、`rd.comparison_no_verdict`、`rd.conflicting_literature_ignored`、`rd.discussion_missing`、`rd.discussion_uncited`、`rd.errorbar_meaning_undeclared`、`rd.interpretation_in_results`、`rd.limitation_level_narrow`、`rd.limitation_level_unknown`、`rd.limitation_vague`、`rd.limitations_missing`、`rd.mechanism_as_fact`、`rd.negative_result_omitted`、`rd.non_significant_claimed_as_effect`、`rd.overclaim`、`rd.results_missing`、`rd.statistic_missing`、`rd.unitless_number`、`rd.value_not_in_figures`。各规则默认开启/关闭与严重度以 `references/legacy-routes.md` 第 3 节表格为准。
- 新主路径 `audit_case.py` 的确定性检查共使用 **30 个 `ft.*` 规则 id**（全部在 `scripts/ft_checks.py` 中，且逐一对应
  `references/methods-and-limits.md` 第 4 节表格；测试断言每个规则 id 都出现在该表中）：
  事实核验 5 个（`ft.abstract_body_conflict`、`ft.arm_sum_mismatch`、`ft.sample_accounting_impossible`、
  `ft.sample_total_cross_location`、`ft.percent_count_mismatch`）；
  引用支持 3 个（`ft.citation_not_in_reference_list`、`ft.reference_not_cited_in_text`、`ft.citation_support_mismatch`）；
  方法设计 2 个（`ft.comparative_design_no_comparator`、`ft.sample_size_justification_gap`）；
  统计报告 9 个（`ft.t_p_inconsistent`、`ft.f_p_inconsistent`、`ft.chi2_p_inconsistent`、`ft.ci_excludes_estimate`、
  `ft.ci_bounds_reversed`、`ft.p_reported_as_zero`、`ft.significance_claim_conflict`、`ft.significance_cross_section_conflict`、
  `ft.ci_reporting_gap`）；
  论证链 3 个（`ft.causal_overreach`、`ft.universal_overgeneralization`、`ft.research_question_reporting_gap`）；
  学术规范 8 个（`ft.ethics_statement_reporting_gap`、`ft.animal_ethics_reporting_gap`、`ft.data_availability_missing`、
  `ft.competing_interests_missing`、`ft.funding_statement_suggestion`、`ft.contributions_suggestion`、
  `ft.limitations_missing`、`ft.section_heading_missing`）。
  注：部分规则带 `related_categories` 交叉审查面（如因果越界同时关联方法设计），这里只按主 `category` 分组计数（5+3+2+9+3+8=30）。
- 审查员补充且通过逐字引文核验的实质问题默认使用 `ft.reviewer_substantiated_issue`（或审查员自带 `rule` 名）；
  审查员补充但未通过引文核验的实质论断不会占用确认问题编号，只进入 `pending_review`（待复核列表）。
