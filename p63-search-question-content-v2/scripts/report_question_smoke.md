# 科研问题驱动检索（固定快照）

- case_id：question-synthetic-cross-language-v2
- 状态：review
- 远程请求：仅计划，未执行；命中数只计算本次供入记录。

## 问题拆解与依赖

| 子问题 | 依赖 | 状态 | 直接证据 | 诊断性部分证据 |
|-|-|-|-|-|
| S01 固态电解质中，晶界如何影响离子电导率？阻抗谱如何表征界面电阻？是否已有分子动力学模拟证据？ → mechanism / 晶界 | — | answered_with_conflicts_human_review | 2 | 0 |
| S02 固态电解质中，晶界如何影响离子电导率？阻抗谱如何表征界面电阻？是否已有分子动力学模拟证据？ → outcome / 离子电导率 | — | answered | 1 | 0 |
| S03 固态电解质中，晶界如何影响离子电导率？阻抗谱如何表征界面电阻？是否已有分子动力学模拟证据？ → method / 阻抗谱 | — | answered | 2 | 0 |
| S04 固态电解质中，晶界如何影响离子电导率？阻抗谱如何表征界面电阻？是否已有分子动力学模拟证据？ → outcome / 界面电阻 | — | answered | 1 | 0 |
| S05 固态电解质中，晶界如何影响离子电导率？阻抗谱如何表征界面电阻？是否已有分子动力学模拟证据？ → method / 分子动力学模拟 | — | bounded_gap_partial_facets_only | 0 | 5 |

## 子问题—概念覆盖

| 子问题 | 概念 | 状态 | 文献数 |
|-|-|-|-|
| S01 | 固态电解质 | direct_evidence | 2 |
| S01 | 晶界 | direct_evidence | 2 |
| S02 | 固态电解质 | direct_evidence | 1 |
| S02 | 离子电导率 | direct_evidence | 1 |
| S03 | 固态电解质 | direct_evidence | 2 |
| S03 | 阻抗谱 | direct_evidence | 2 |
| S04 | 固态电解质 | direct_evidence | 1 |
| S04 | 界面电阻 | direct_evidence | 1 |
| S05 | 固态电解质 | no_direct_evidence | 0 |
| S05 | 分子动力学模拟 | no_direct_evidence | 0 |

## 逐记录筛查

| 文献 | 决定 | 原因 | 受限访问 |
|-|-|-|-|
| zh-grain-01 | included | direct_evidence | False |
| en-interface-02 | included | direct_evidence | False |
| zh-liquid-03 | not_selected | diagnostic_only_not_direct | False |
| zh-dendrite-04 | included | direct_evidence | False |
| en-polymer-05 | not_selected | diagnostic_only_not_direct | False |

## 检索轮次

| 子问题 | query | 轮次 | 本地命中 | 远程命中 |
|-|-|-|-|-|
| S01 | S01-Q01 | R01 | 2 | null |
| S02 | S02-Q01 | R01 | 1 | null |
| S03 | S03-Q01 | R01 | 2 | null |
| S04 | S04-Q01 | R01 | 1 | null |
| S05 | S05-Q01 | R01 | 0 | null |
| S05 | S05-GAP01 | R02 | 3 | null |
| S05 | S05-GAP02 | R02 | 2 | null |

停止判定：stop_for_human_adjudication；All frozen queries ran, but declared evidence/version conflicts remain; no majority-vote resolution.

R02 分面命中只用于定位缺口。没有满足原联合查询的记录时，不把单面命中升级成子问题答案，也不声称全球研究空白。

原式、对象范围、同义词/跨语言映射、受控词候选、布尔逻辑、时间/语言边界、逐篇证据切片和冲突见 result.json、query_log.json 与 question_evidence.csv。
- medium / question.evidence_conflict：subquestion S01 has conflicting declared positions or source versions
- medium / question.evidence_metadata_incomplete：evidence work work-c62c4c83d68d11 for S01 lacks journal, doi
- medium / question.evidence_metadata_incomplete：evidence work work-e633b89d935923 for S01 lacks journal, doi
- medium / question.evidence_metadata_incomplete：evidence work work-e633b89d935923 for S02 lacks journal, doi
- medium / question.evidence_metadata_incomplete：evidence work work-e633b89d935923 for S03 lacks journal, doi
- medium / question.evidence_metadata_incomplete：evidence work work-e7c028500eea8c for S03 lacks journal, doi
- medium / question.evidence_metadata_incomplete：evidence work work-e7c028500eea8c for S04 lacks journal, doi
- medium / question.only_partial_evidence：subquestion S05 has single-facet diagnostics but no joint evidence
