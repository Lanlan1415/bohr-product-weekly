# 专利与技术文献检索：确定性缺口最小修复 opt-v1

## 范围与审计结论

仅新增 `p3work/stage/p59-search-patent-opt-v1`；未修改原 `github_export/p59-search-patent-v2`、`github_export/p59-search-patent` 或旧 stage 包。官方题面仅读取公开元数据 `p4all_full/challenge-ad3e9357.json`，未访问隐藏案例、案例答案或评分内部数据。

现有 v2 已实现：四类号码独立字段、独立日期与缺日期/非法日期报告、简单族/INPADOC 族分口径、query battery、当前状态需带日期官方登记核验。因此本次不重做这些能力，只补一个审计中真实复现的缺口及其关联证据问题：

1. 同一记录明确声明多个权利要求版本时，v2 只按“任一版本命中”，未报告冲突，还可能把首个版本写成看似确定的标量结论。
2. query battery 并集同一候选时只保留首个查询的 `field_evidence`；反转查询顺序可改变保留的字段核验与片段顺序。

## opt-v1 改动

- 保留 `metadata`、文本标签和显式列表中的全部去重权利要求版本；新增 `patent.claim_version_conflict`（medium/review）。冲突时标量 `claim_version=null`，完整版本写入 `claim_versions`，不选择权威版本。
- 单查询新增 `claim_version_summary`；battery 并集重新汇总版本冲突，并对候选的 `claim_versions`、`claim_version_status` 统一规范化。
- battery 合并字段核验时按字段取并集：保留任一查询发现的未定位项，合并 values，任一可定位则 verified；同一候选的证据片段与 `query_id` 使用稳定顺序。
- 当前状态升级在原有“官方来源类型 + registry_verified + 有效 query_date”条件上，额外要求实际非空状态 token；缺 token 不得升级为某个当前状态。
- 旧号码、日期、族、权限、拒绝路径、CLI 与契约逻辑不变；schema 标记为 `patent-search/v3-opt-v1`。

## 真实离线验证（2026-12-21）

运行环境 Python 3.14；所有命令均使用 `-B -I -X utf8`，仅本地合成材料，无网络请求。

| 验证 | 真实结果 | 证据 |
|---|---:|---|
| 旧回归 bench | 64/64，通过 17 个 FP guard | `scripts/report_patent.json` |
| 旧黑盒探针 | 31/31，预期 exit/result.json/无 traceback | `scripts/report_probe.json` |
| EXAMPLE ONLY 烟测 | 8/8 | `scripts/report_opt_v1.json` |

新增烟测覆盖：号码类型隔离、日期缺失不跨字段替补、简单族/INPADOC 与 battery 并集、权利要求版本冲突/单版本/缺失、battery 字段证据并集与查询顺序确定性、状态 token/官方类型/日期三条件。全部 fixture 显式 **EXAMPLE ONLY**，不是正式案例答案或法律意见。

旧示例材料未改；旧契约、拒绝路径和索引重放回归均通过。未提交平台、未执行 Git、未伪造 12 月分数，也未把历史 69 或公开 leader 77.3333 当作本次测试结果。

## 风险与限制

- 多版本冲突仅表示元数据不唯一；不判断两个版本文本实质是否相同。实际权项仍须回原始页核验。
- 结构化记录无 `text` 时，引擎生成定位文本不等于原件原文定位；必须按既有 `verified=false` 规则回源，不能把合成文本当成官方核验。
- 字段证据并集是跨查询汇总；不证明所有查询均验证了同一字段，也不证明全球同族/法律状态覆盖。
- 官方类型与日期是记录中的声明，引擎不联网验证其真实性；无实际官方登记查询时不得声称实时状态。
- 检索仍为确定性 lexical + 字段匹配，无语义检索；空结果不是全球不存在证明。
- 本包不输出侵权、FTO、有效性或保护范围结论。

## 交付入口与发布状态

运行入口保持不变：

```bash
python -B -I -X utf8 scripts/search_cli.py --case /input/case.json --corpus /app/work/corpus.json --query-file /app/work/queries/q01.json --out /app/output
```

`GITHUB_URL.txt` 已指向同仓库候选目录并补第二行目录名。新目录尚未发布，故未验证该 URL 的匿名可见性；发布后需重新核查，不能把候选链接称为已验证的公开页面。
