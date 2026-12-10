# 系统性文献综述报告

> 本报告严格区分已执行导出、固定快照和前瞻协议。前瞻性 PRISMA 外部计数为 undetermined/null，不是 0；固定快照不声称全球完备。

- case_id：synthetic-sysrev-contract-001
- 运行状态：clean
- 协议：sr-protocol-v1-frozen / fixed_corpus

## 1. 研究结构与冻结标准

- P（对象）：成人慢性腰痛或慢性颈痛，分比较组分析
- I（干预/方法）：监督运动或数字化支持的居家运动
- C（比较）：常规照护或等待名单，按比较键分别处理
- O（结局）：12周疼痛与8周功能，跨组不直接合并
- 时间窗：2019-01-01 至 2026-11-24；语言：["English","Chinese"]
- 纳入：["成人慢性疼痛随机对照运动研究","可取全文并报告预设疼痛或功能结局"]
- 排除：["EX-POP 非慢性疼痛人群","EX-DESIGN 非随机设计、综述或方案","NOT-RETRIEVED 无全文且无法取得原作者文本"]
- 条款优先级：先重复与自动化移除，再题录人群/设计初筛，再全文设计与结局判定；任何阶段不得用后见标准改判
- 冲突裁决：双人判断不一致时由第三人依据冻结条款裁决，保留原票、最终决定和理由

## 2. 可复现检索式、数据库和日期

| 数据库 | 原检索式 | 字段 | 同义词/受控词 | 覆盖与检索日 | 执行状态/命中 | 实际供入行 |
|-|-|-|-|-|-|-|
| OpenAlex snapshot | `TITLE_ABSTRACT:(exercise OR telerehabilitation) AND TITLE_ABSTRACT:(chronic pain) AND YEAR:2019-2026` | ["title","abstract","publication_year"] | [["exercise therapy","physical exercise","telerehabilitation"],["Exercise Therapy","Chronic Pain"]] | ["2019-2026 case-provided OpenAlex snapshot","2026-11-24",{"language":["en","zh"],"design":"randomised trial"}] | fixed_corpus / undetermined | 4 |
| Semantic Scholar snapshot | `("chronic low back pain" OR "chronic neck pain") AND ("home exercise" OR "digital health")` | ["title","abstract","fieldsOfStudy","references"] | [["home-based exercise","remote exercise","wearable prompts"],["Telerehabilitation","Exercise"]] | ["same frozen search plus supplied citation expansion","2026-11-24",{"year":"2019-2026","language":["en","zh"]}] | fixed_corpus / undetermined | 4 |

原式、字段、过滤和实际供入记录另存 search_protocol.csv。executed 模式要求每源 hit_count 与供入导出记录数完全一致；fixed_corpus/prospective 不伪造该数。

## 3. 两轮筛选与 PRISMA 流向

题录和全文分别保留决策、理由代码、判定人和分歧裁决；重复版本、自动化移除、其他移除、未获取全文单独列出，剔除原因计数与阶段总数闭合。

| data | PRISMA box | 子阶段 | n | 单位 | 来源/原因明细 |
|-|-|-|-|-|-|
| database_results | box2 | identified | 8 | reports/rows | OpenAlex snapshot, 4; Semantic Scholar snapshot, 4 |
| duplicates | box3 | duplicates | 1 | reports | — |
| excluded_automatic | box3 | automation_removed | 0 | reports | — |
| excluded_other | box3 | other_removed | 0 | reports | — |
| records_screened | box4 | title_abstract | 7 | reports | — |
| records_excluded | box5 | title_abstract_excluded | 1 | reports | EX-POP, 1 |
| dbr_sought_reports | box6 | sought_for_retrieval | 6 | reports | — |
| dbr_notretrieved_reports | box7 | not_retrieved | 1 | reports | — |
| dbr_assessed | box8 | assessed_full_text | 5 | reports | — |
| dbr_excluded | box9 | full_text_excluded | 1 | reports | EX-DESIGN, 1 |
| new_studies | box10 | new_studies | 4 | studies | — |
| new_reports | box10 | new_reports | 4 | reports | — |
| total_studies | box16 | total_studies | 4 | studies | no previous-review arm |
| total_reports | box16 | total_reports | 4 | reports | no previous-review arm |
| total_studies_ma | box17 | computed_meta_groups | 4 | studies | actual computed groups only |

### 计数闭合检查

| 恒等式 | 通过 |
|-|-|
| identification_closes | True |
| title_abstract_closes | True |
| retrieval_closes | True |
| fulltext_closes | True |
| ta_exclusion_reasons_close | True |
| ft_exclusion_reasons_close | True |

重复导出去向：

- R1D → R1（匹配键 synthetic-r1）

逐条原始筛选记录见 screening_log.csv；任一阶段未决或拒绝原因不齐都会保留输出但标为 blocked。

## 4. 质量与偏倚：逐域证据驱动总体判断

总体等级由域 judgment 计算，不由 overall 自报；域汇总不加权，避免样本量/权重掩盖研究构成。

| 研究 | 工具 | 域 | judgment | 依据 | 精确证据 | 计算总体 |
|-|-|-|-|-|-|
| S1 | ROB2 | D1 | low | D1 synthetic domain decision tied to R1:Q1 | R1 [R1:Q1] @ synthetic-R1 methods bias assessment — “Random sequence generation and allocation concealment were described.” | low |
| S1 | ROB2 | D2 | low | D2 synthetic domain decision tied to R1:Q2 | R1 [R1:Q2] @ synthetic-R1 outcomes bias assessment — “Outcome assessment followed a prespecified analysis with masked assessors.” | low |
| S1 | ROB2 | D3 | low | D3 synthetic domain decision tied to R1:Q2 | R1 [R1:Q2] @ synthetic-R1 outcomes bias assessment — “Outcome assessment followed a prespecified analysis with masked assessors.” | low |
| S1 | ROB2 | D4 | low | D4 synthetic domain decision tied to R1:Q2 | R1 [R1:Q2] @ synthetic-R1 outcomes bias assessment — “Outcome assessment followed a prespecified analysis with masked assessors.” | low |
| S1 | ROB2 | D5 | low | D5 synthetic domain decision tied to R1:Q2 | R1 [R1:Q2] @ synthetic-R1 outcomes bias assessment — “Outcome assessment followed a prespecified analysis with masked assessors.” | low |
| S2 | ROB2 | D1 | low | D1 synthetic domain decision tied to R2:Q1 | R2 [R2:Q1] @ synthetic-R2 methods bias assessment — “Random sequence generation and allocation concealment were described.” | high |
| S2 | ROB2 | D2 | low | D2 synthetic domain decision tied to R2:Q2 | R2 [R2:Q2] @ synthetic-R2 outcomes bias assessment — “Outcome assessment followed a prespecified analysis with masked assessors.” | high |
| S2 | ROB2 | D3 | high | D3 synthetic domain decision tied to R2:Q3 | R2 [R2:Q3] @ synthetic-R2 flow and missing-data analysis — “Differential follow-up between arms was present among the 18% lost by week 12.” | high |
| S2 | ROB2 | D4 | low | D4 synthetic domain decision tied to R2:Q2 | R2 [R2:Q2] @ synthetic-R2 outcomes bias assessment — “Outcome assessment followed a prespecified analysis with masked assessors.” | high |
| S2 | ROB2 | D5 | low | D5 synthetic domain decision tied to R2:Q2 | R2 [R2:Q2] @ synthetic-R2 outcomes bias assessment — “Outcome assessment followed a prespecified analysis with masked assessors.” | high |
| S3 | ROB2 | D1 | low | D1 synthetic domain decision tied to R3:Q1 | R3 [R3:Q1] @ synthetic-R3 methods bias assessment — “Random sequence generation and allocation concealment were described.” | some_concerns |
| S3 | ROB2 | D2 | some_concerns | D2 synthetic domain decision tied to R3:Q2 | R3 [R3:Q2] @ synthetic-R3 outcomes bias assessment — “Outcome assessment followed a prespecified analysis with masked assessors.” | some_concerns |
| S3 | ROB2 | D3 | low | D3 synthetic domain decision tied to R3:Q2 | R3 [R3:Q2] @ synthetic-R3 outcomes bias assessment — “Outcome assessment followed a prespecified analysis with masked assessors.” | some_concerns |
| S3 | ROB2 | D4 | low | D4 synthetic domain decision tied to R3:Q2 | R3 [R3:Q2] @ synthetic-R3 outcomes bias assessment — “Outcome assessment followed a prespecified analysis with masked assessors.” | some_concerns |
| S3 | ROB2 | D5 | low | D5 synthetic domain decision tied to R3:Q2 | R3 [R3:Q2] @ synthetic-R3 outcomes bias assessment — “Outcome assessment followed a prespecified analysis with masked assessors.” | some_concerns |
| S4 | ROB2 | D1 | low | D1 synthetic domain decision tied to R4:Q1 | R4 [R4:Q1] @ synthetic-R4 methods bias assessment — “Random sequence generation and allocation concealment were described.” | low |
| S4 | ROB2 | D2 | low | D2 synthetic domain decision tied to R4:Q2 | R4 [R4:Q2] @ synthetic-R4 outcomes bias assessment — “Outcome assessment followed a prespecified analysis with masked assessors.” | low |
| S4 | ROB2 | D3 | low | D3 synthetic domain decision tied to R4:Q2 | R4 [R4:Q2] @ synthetic-R4 outcomes bias assessment — “Outcome assessment followed a prespecified analysis with masked assessors.” | low |
| S4 | ROB2 | D4 | low | D4 synthetic domain decision tied to R4:Q2 | R4 [R4:Q2] @ synthetic-R4 outcomes bias assessment — “Outcome assessment followed a prespecified analysis with masked assessors.” | low |
| S4 | ROB2 | D5 | low | D5 synthetic domain decision tied to R4:Q2 | R4 [R4:Q2] @ synthetic-R4 outcomes bias assessment — “Outcome assessment followed a prespecified analysis with masked assessors.” | low |

### 不加权域汇总

| 工具:域 | 各 judgment 计数 | n | 比例 |
|-|-|-|-|
| ROB2:D1 | {"low":4} | 4 | {"low":1.0} |
| ROB2:D2 | {"low":3,"some_concerns":1} | 4 | {"low":0.75,"some_concerns":0.25} |
| ROB2:D3 | {"low":3,"high":1} | 4 | {"low":0.75,"high":0.25} |
| ROB2:D4 | {"low":4} | 4 | {"low":1.0} |
| ROB2:D5 | {"low":4} | 4 | {"low":1.0} |

完整域证据见 quality_appraisal.csv；偏倚影响通过主分析/敏感性研究集合改变来呈现，而非把高偏倚研究静默删除。

## 5. 异质性与证据综合

| 比较组 | 研究 | 设计/对象/干预/对照/结局/随访差异 | 风险等级 | 合并决定 | Q(df) / I² / tau² |
|-|-|-|-|-|-|
| exercise_vs_care_pain_12w | ["S1","S2"] | {"design":["randomised trial"],"population":["adults with chronic low back pain"],"intervention":["12周手机应用指导居家运动，对照为常规照护，无现场监督","12周监督下个体化力量与有氧训练，对照为常规照护"],"comparator":["usual care"],"outcome":["12周0-10疼痛数字评分变化与95%置信区间","12周0-10疼痛数字评分变化与组间差值"],"followup":["12 weeks"],"direction":["no_effect","positive"]} | ["high","low"] | computed_but_exploratory | Q=5.2(1) / I²=80.7692% / tau²=0.6825 |
| digital_home_vs_waitlist_function_8w | ["S3","S4"] | {"design":["randomised trial"],"population":["adults with chronic neck pain"],"intervention":["8周可穿戴活动提醒加异步消息反馈，对照为等待名单","8周每周视频反馈的居家功能训练，对照为等待名单"],"comparator":["waiting-list control"],"outcome":["8周功能障碍指数变化，报告组间估计与不确定性","8周同一功能障碍指数和最小临床重要差异达标率"],"followup":["8 weeks"],"direction":["positive"]} | ["low","some_concerns"] | computed | Q=0.0883978(1) / I²=0% / tau²=0 |

定量合并仅在允许且整组研究都有同 measure、有限 estimate、正 se 时执行；同时报告逆方差固定效应与 DL 随机效应，不会只挑同方向子集。I²≥75% 只能 exploratory，不能作无条件 headline。

### 综合论断、冲突与偏倚敏感性

**[contested] 12周运动对慢性疼痛的效果存在实质性分歧：监督个体化训练显示获益，而应用指导的无监督居家训练未达到临床重要阈值**

- 比较组：exercise_vs_care_pain_12w；支持研究：["S1"]；相反研究：["S2"]
- 方向覆盖：{"no_effect":["S2"],"positive":["S1"]}；偏倚过滤后研究：["S1"]；敏感性改变：True
- 支持证据：R1 [R1:R] @ synthetic-A p.5 Results ¶1 — “Pain decreased more in the exercise group than in usual care at 12 weeks.”
- 相反证据：R2 [R2:R] @ synthetic-B p.6 Results ¶2 — “The pain difference did not reach the prespecified clinically important threshold.”；不作多数票平均。
- 定量：固定估计 -0.71，DL 随机估计 -0.580769，I²=80.7692%；exploratory_only_high_heterogeneity

**[established_within_scope] 两项8周数字支持居家研究一致提示功能改善，但等待名单对照与反馈方式差异限制了对关注和依从性机制的解释**

- 比较组：digital_home_vs_waitlist_function_8w；支持研究：["S3","S4"]；相反研究：[]
- 方向覆盖：{"positive":["S3","S4"]}；偏倚过滤后研究：["S3","S4"]；敏感性改变：False
- 支持证据：R3 [R3:R] @ synthetic-C p.4 Results ¶1 — “Function improved more with video-supported exercise than with waiting-list control.”；R4 [R4:R] @ synthetic-D p.5 Results ¶2 — “Functional improvement favoured wearable support, although the responder estimate was imprecise.”
- 定量：固定估计 4.97901，DL 随机估计 4.97901，I²=0%；computed_summary_with_reported_heterogeneity

### 研究空白

- **[supported_bounded_gap] 数字居家运动超过12周的依从性机制与持续效果证据不足**：只可将该缺口表述为本固定语料内的长期证据不足，后续方案需测依从性过程和延长随访，不能声称全球无人研究。 正向证据：R2 [R2:L] @ synthetic-B p.7 Discussion ¶3 — “Follow-up beyond 12 weeks and adherence mechanisms remain unresolved.”；范围核查：[{"source":"fixed synthetic corpus and supplied citation graph","query":"(digital home exercise) AND (adherence OR follow-up) AND (beyond 12 weeks)","covered_years":"2021-2024 within the supplied snapshot","outcome":"no additional eligible longitudinal study was supplied; this is not a live database result","status":"fixed_corpus"}]。

## 6. 引用覆盖、不确定性与限制

纳入报告引用覆盖：4/4；带 locator 的综合论断：2/2；未引用：[]。

- heterogeneity：比较组 exercise_vs_care_pain_12w 存在临床/方法或统计异质性，不能做无条件合并解释。
- heterogeneity：比较组 digital_home_vs_waitlist_function_8w 存在临床/方法或统计异质性，不能做无条件合并解释。
- risk_sensitivity：论断 C1 在排除高/不明确偏倚研究后证据基础改变，主结论必须降级。
- clinical_heterogeneity：R1/R2为慢性腰痛，R3/R4为慢性颈痛；不同疼痛部位和结局不跨比较组直接合并。
- small_snapshot：example has four included synthetic records and cannot estimate publication bias or real-world coverage.
- publication_and_selection_bias：固定合成快照仅两个来源，不能估计完整数据库覆盖或排除发表偏倚；数字综合不代替分级证据评价。
- 限制：No live database search is performed. Executed exports must reconcile exactly; fixed-corpus counts are snapshot-relative.
- 限制：Narrative and quantitative synthesis require source-reading. I2/Q/tau2 do not alone prove or refute clinical poolability.
- 限制：Overall risk is computed from supplied domain judgements; no causal or GRADE claim is made.
- 限制：Prospective PRISMA counts remain null rather than fabricated zeroes.

evidence_synthesis.csv 逐条保存支持/相反证据；evidence_matrix.csv 保存全部原文 quote 与定位；heterogeneity.csv 保存完整异质性与合并参数。
