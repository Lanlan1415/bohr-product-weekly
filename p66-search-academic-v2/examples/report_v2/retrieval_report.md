# 学术文献检索结果（固定快照）

- case_id：synthetic-orchestration-real-public-metadata-v2
- 状态：review
- 范围：仅实际供入的记录/响应。API 请求均已生成但未执行，远程命中数为 null；不是全球检索或全球召回证明。

## 查询与迭代

| 查询 | 轮次 | 目的 | 本地快照命中 | 远程命中 |
|-|-|-|-|-|
| QBASE | R01 | literal question baseline for explicit expansion comparison | 0 | null |
| QEXP | R02 | expand declared synonyms/translations within concept groups; OR across concepts for recall | 2 | null |

原查询、布尔概念、时间/语言边界和 OpenAlex/Crossref/Europe PMC 请求计划见 query_plan.json 与 query_log.json。

## 去重候选与排序

| rank | 文献 | DOI | 年 | BM25相关度 | 元数据完整性 | 来源可追溯性 | 查询 |
|-|-|-|-|-|-|-|-|
| 1 | Highly accurate protein structure prediction with AlphaFold | 10.1038/s41586-021-03819-2 | 2021 | 0.864446 | 1.000 | 0.90 | QEXP |
| 2 | Attention Is All You Need | 10.48550/arxiv.1706.03762 | 2017 | 0.430171 | 0.667 | 0.65 | QEXP |

三个分数分别表示词面主题相关性、元数据存在性、来源可追溯性；不能互相替代，也不是论文研究质量评分。

输入导出 3 条，去重/版本组 2 个，候选 2 个。所有原始记录仍在 dedup_audit.csv 中，预印本/正式版本或来源冲突不被静默删除。

## 空结果、冲突与限制

- QBASE：No supplied record satisfied this query and the declared boundaries. This is not global absence or a failed remote query.
- OpenAlex/Crossref/Europe PMC URLs are reproducible plans only and were not executed; remote_hit_count remains null.
- Lexical matching is language-aware but not semantic inference; paraphrases outside declared synonyms can be missed.
- DOI normalization and syntax checks do not prove registration, publication status, retraction status or current online availability.
- output_contract field 'unknown_review_field' remains null: not derivable from supplied evidence
- medium / academic.metadata_incomplete：candidate work-1f7f15ea6e1a3e lacks journal, abstract
- medium / retrieval.contract_field_missing：
