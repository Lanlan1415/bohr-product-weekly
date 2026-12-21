# 多数据库联合检索：官方材料协议适配 v3

## 好任务

真实多库检索的困难不只是“多查几个库”，而是同一论文以不同 DOI/PMID/题名形态出现、字段语义不一致、原始响应庞大且需要复核。12 月 challenge-5c918ff0 进一步要求处理 organizer-authorized 的真实 Crossref/Europe PMC/publisher 响应、retained reference graph、query/reference/iteration/quality workflows 与 organizer-local incremental import states。若 Skill 只接受内联 `sources.*.records/results`，就无法按当前官方材料协议运行。

## 好作品

本包只新增 `p3work/stage/p61-search-multi-db-dec-fill-v3`，保留 v1 原包不改。运行入口统一为原 case：

```bash
python -B -I -X utf8 /skills/weekly-skill/scripts/search_cli.py \
  --case /input/case.json --out /app/output
```

无需手工预处理 `multidb_case.json`。`case_id` 与全部 `output_contract` 字段保留；未知必需字段为 `null + limits`。

关键流程：

1. `material_adapter.py` 只读递归扫描 `/input/materials`、`/input/files` 和 case 声明的材料根，解析实际 JSON/JSONL/NDJSON/CSV/TXT/MD 与 `sources.*.raw_response_ref`。
2. 文件按内容 SHA-256 + 来源身份去重；不同来源身份不因哈希相同而塌缩。只把响应 envelope 中的记录作为候选，引用图、workflow、状态和 TXT/MD 不自动变成论文答案。
3. 沿用 v1 的 DOI/PMID/PMCID/arXiv 精确归并、保守题名作者年份匹配、不同 DOI/传递桥接否决、显式版本合并、字段 provenance、冲突保留、覆盖与闭合计数。
4. 明确输出 `reference_graph`、`query_workflow`、`reference_workflow`、`iteration_workflow`、`quality_workflow`、`incremental_import_states`。缺依据时 `status=missing/value=null/limits`；增量状态限定 organizer-local，不声称实时同步。
5. 路径型证据输出 `path + sha256 + format + record_index`、材料哈希与有界摘要。`material_probe.py` 可按需读取一条记录并校验哈希，避免在单条消息或结果中无界复制 raw response。`--compact` 只保留记录 ID；超过 32 MiB 的结果自动启用有界摘要。

旧内联 `examples/multidb_case.json` 与 `--corpus/--query-file` 接口保持兼容。运行仅需 Python 3.9+ 标准库，无网络调用、无账号凭证。

## 好效果

2026-12-21 在 v3 目录实际运行：

| 验证 | 真实结果 |
|---|---|
| 旧公开多库回归 `bench_multidb.py` | 20/20 通过 |
| EXAMPLE ONLY 路径/参考图/增量/大规模 raw 烟测 | 35/35 通过 |
| v1 与 v3 对同一旧内联示例的结果对比 | 除预期 schema version 外完全一致；4 条源记录归并为 2 个唯一工作，计数闭合 |
| 冷复制、重复运行、旧 CLI、缺证据、哈希不符拒绝 | 均通过 |

新增烟测全部使用临时合成材料，显式标注 **EXAMPLE ONLY**；未访问隐藏案例、白板或官方案例。`scripts/report_multidb.json` 与 `scripts/report_dec_fill_smoke.json` 记录本次实际通过数，不是平台评分。

## 限制

- 仅处理实际供入的 retained exports；不执行实时远程请求、分页抓取、限流重试或引用追踪。单库独有不等于全域唯一。
- 目录发现上限 4000 文件，单文件 64 MiB，每源 20000 条记录；超限/坏文件显式记录并降级。JSON/CSV 仍在内存解析，极端大文件可能耗内存。
- reference graph/workflow/state 只做显式映射与有界裁剪，不证明全球覆盖、最新出版、全文阅读或未供入的引用/状态事实。
- 未提交平台、未执行 Git、未宣称获得 12 月分数。`GITHUB_URL.txt` 使用同仓库候选目录链接；新目录是否已公开需发布后由主智能体匿名验证，本次未伪造验证结论。
