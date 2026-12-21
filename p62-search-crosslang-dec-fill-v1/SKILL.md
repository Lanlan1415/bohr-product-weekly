---
name: search-crosslang
description: >
  跨语言文献检索：从原问题与目标语种出发，用有 provenance 的受控术语表生成逐语查询，
  在调用方提供的本地文献视图上检索；保留原字段精确引文、语言/版本、work/view 去重、
  空查询、冲突和服务失败状态。稳定旧版检索核心，不调用网络或机翻，不冒充全球召回。
---

# 跨语言文献检索：稳定旧版基线与可复核证据

## 1. 本版边界

本包只恢复历史旧版的可复现检索行为，不采用未经验证的 v2 排序、PRF 或词形扩展行为。
历史最佳 attempt 97294 的分数为 68.6667（11 月），但本地没有该 attempt 的原始 bundle 或
原生 trace；因此不能证明本包与 97294 的完整运行逐字节一致，也不能承诺复现其分数。
可核对的事实是：公开仓库初始提交 `e4893e4`（2026-11-22 13:10 +08:00）早于 97294
提交时间（2026-11-22 13:14 +08:00），其中 `scripts/search.py` 和
`scripts/bench_crosslang.py` 与本包所用稳定核心一致（仅换行符不同）。

不预计算官方案例，不提交正式答案，不伪造分数。公开回归全部使用 `examples/case.json`
的合成 fixture 和独立临时构造数据。

## 2. 调用

```bash
python -I -X utf8 /skills/weekly-skill/scripts/crosslang_cli.py \
  --case /input/case.json --out /app/output
```

本地合成示例：

```bash
python -I -X utf8 scripts/crosslang_cli.py --case examples/case.json --out ./_run_example
```

只读调用方提供的 JSON/JSONL/CSV/TXT/MD 材料。支持 `documents/views/studies/corpus/records/
candidates`、`materials/files/attachments` 和本地 `*_path`。PDF 必须先由平台提供的
解析/OCR 工具提取；本包不访问网络、不调用 MT、不下载文献。

## 3. 输入与术语

- `case_id` 和原 `output_contract` 原样保留；缺失字段明确记 null，不用占位文本冒充证据。
- `source_language`、`target_languages` 决定查询路由。没有源语言时 baseline 为 null 并 review。
- `concepts/term_table/terminology/concept_map` 中每个概念提供受控术语。术语可来自
  `terms/controlled_terms/controlled_vocabulary/local_names/spelling_variants/misspellings/
  abbreviations/transliteration`，并保留 `source/kind/translation_service/
  translation_version/license`。
- 缺目标语言术语时保留缺口，不生成伪查询。声明翻译服务失败时继续使用已提供的受控词，
  记录 `crosslang.translation_service_unavailable`，不捏造替代译文。
- 本版不执行整句机翻、回译或 PRF；`feedback_runs` 明确为空。跨语排序采用 work 最佳 view
  的受控词命中数，不采用 v2 的 RRF/PRF 改动。

## 4. 语言、版本与去重

语言优先级：声明元数据 > 假名/汉字脚本线索 > 拉丁停用词线索 > `und`。推断语言保留
`language_basis` 并 review；声明 en 与纯 CJK 文本冲突时记 `crosslang.language_conflict`。

view 记录语言、`version_kind`、`full_text_available`、`abstract_only` 和来源。
abstract-only 不升级为已读全文。去重键为 work 标识 + 语言 + 版本类型 + 科学文本内容哈希；
ID、DOI、source 字符串不参与内容哈希。相同 view 的精确副本移除；同 work/语言/版本但
科学文本不同则双方保留并报告 `crosslang.version_conflict`。召回按 work 计数，证据按
view 计数，多语译版不能抬高 work 数。

## 5. 查询、排序与 quote

每个受控概念生成该语言的 OR 查询，并生成该语言的组合 OR 查询。每个查询记录
`query_id/language/kind/concept_ids/expression/hit_count/empty`，只路由到同语言视图。
拉丁词使用 Unicode-aware 词边界；CJK 使用原文字符串短语匹配。

每条证据包含原字段 `{document_id,unit,source_field,start,end}`，且严格满足
`quote == original_field[start:end]`。出版方译文或机翻视图的 quote 使用
`translation_version_evidence_not_original_quotation`，机翻另记
`is_machine_translated_quote=true`，不能冒充原语原文。

## 6. 输出与状态

运行只写两个 UTF-8 JSON 文件：

- `result.json`：case_id、output_contract、术语 provenance、逐语查询、候选、work/view
  计数、语言摘要、原文证据、召回、状态和变更记录。
- `concept_alignment.json`：概念到语言的受控词及来源。

`multilingual_queries` 和 `evidence_ledger` 嵌入 `result.json`，**不再输出 `.jsonl`**。
这是为了避免 154599 的资源类型预检失败；运行输出目录不得作为 Skill 提交资源打包。

`检索结果/证据记录/状态说明` 三个中文字段同时提供。状态规则：

| status | exit | 含义 |
|-|-|-|
| clean | 0 | 所有声明语言有受控查询且有结果；精确副本仅为低级留痕 |
| review | 3 | 缺术语/参考集、语言推断或冲突、空查询、版本/材料冲突、服务失败或契约缺口 |
| undetermined | 5 | case/材料不可用、无文档或无可执行概念表 |
| case_not_object | 4 | case 不是 JSON 对象 |
| usage | 2 | argparse 用法错误 |

失败也写结构化 `result.json`，不泄漏 traceback。没有已知相关集时召回为 null；
`absolute_crosslingual_recall` 始终为 null，不声称全球覆盖。

## 7. 合成示例

`examples/case.json` 是教学 fixture，不是官方案例或真实文献断言：6 个输入 views 去除
1 个精确副本后为 5 views、3 works；葡萄牙语 baseline 为 2/3，扩展英语后为 3/3，
marginal gain 为 1。结果可由临时目录中的两个冷运行逐字节比较复核。

## 8. 公开回归

```bash
python -I -X utf8 scripts/bench_crosslang.py    # 稳定旧版核心 8/8
python -I -X utf8 scripts/bench_dec_fill.py     # 本版接口/异常 13/13
```

`bench_dec_fill.py` 覆盖契约回显、中英文检索、quote 切片、work/view 去重、版本冲突、
空语言、缺参考集、服务失败、abstract-only、译文证据角色、坏 JSON/数组/空文档/空概念和
冷目录字节确定性。测试结果只说明合成接口行为，不代表平台分数或真实用户效果。

## 9. 依赖与限制

Python 3.9+（本次 Python 3.14.2 实测），仅标准库，无安装步骤、API key、网络或外部服务。
匹配是 lexical candidates，不能自动判断科学相关性；语言推断、术语翻译和误译仍需原语言
专家复核。没有受控术语表或真实原文时，不保证未见语言、语义变体或全球文献召回。
