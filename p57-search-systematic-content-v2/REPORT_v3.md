# p57-search-systematic-content-v2 局部修复报告

## 范围与身份

- 对应挑战：`challenge-5b90f5e9`（系统性文献检索与纳排筛选）。
- 本目录由 `github_export/p57-search-systematic-v2` 原样复制后修复；原包与基线均保留，未修改。
- 结果模式：`search-systematic/v3`；本次只修复 reviewer 槽位与仲裁独立性，不增加无关功能。
- 本报告及包内测试均为作者自测，不是平台官方分数、固定案例答案或真实人工筛选记录。
- 未访问隐藏案例或预计算答案；未执行 Git、提交或平台上传。

## content-v2 必要修复

### 1. 无效票不再占用 reviewer 槽位

增强包 `scripts/systematic.py` 原先在完成证据、身份、版本与排除理由检查前，就写入 `seen_reviewers`。因此同一 reviewer 先提交无效票、再提交合法更正票时，更正票被误判为 `duplicate_reviewer_vote`。

修复后只有通过全部有效性检查的票才占用 `(cluster_id, stage, normalized_reviewer)` 槽位。无效票的原始输入、声明证据与无效原因仍完整保存在 `invalid_votes` 和 `review_audit.json`。已有有效票后到达的冲突有效票仍作为无效重复票留档，不会覆盖第一张有效票，也不会冒充第二名 reviewer。

### 2. 仲裁独立性检查全部原始投票记录

增强包原先只排除有效投票人，使提交过无效票的人可以改任同 cluster/stage 仲裁人。

修复后独立性检查遍历该 cluster/stage 的全部已解析投票记录，不筛掉 `invalid`； reviewer 身份继续按去首尾空格、忽略大小写规范化。违反时仍触发 `systematic.adjudicator_independence_invalid`，拒绝仲裁并保持 pending；真正独立第三人仲裁不受影响。

### 3. 耦合与确定性缺陷检查

两处修复共用一个规范化 reviewer 身份，但用途不同：票槽只由有效票占用，仲裁排除则包含所有票。二者已分别回归覆盖。未发现需要额外修复的确定性缺陷；重复仲裁键规则、输出契约、schema 与退出码保持原行为。

## 测试与复现

在包根目录执行（Windows 路径替换为实际绝对路径即可）：

```bash
python -I -X utf8 scripts/bench_systematic.py
python -I -X utf8 scripts/bench_systematic_analysis.py
python -I -X utf8 scripts/probe_systematic.py
python -I -X utf8 scripts/probe_reviewer_independence.py
python -I -X utf8 scripts/systematic_cli.py --case examples/case.json --out ./_run_example
```

| 测试 | 修复包结果 | 未修复增强包副本结果 | 覆盖 |
|---|---:|---:|---|
| `bench_systematic.py` | 8/8 | 8/8 | 原通用布尔回归 |
| `bench_systematic_analysis.py` | 23/23 | 23/23 | 原协议/纳排/证据/去重/仲裁/闭合 |
| `probe_systematic.py` | 21/21 | 21/21 | 原敌意/契约/退出/失败留档 |
| `probe_reviewer_independence.py` | 6/6 | 2/6（exit 1） | 无效票更正、冲突有效票不覆盖、题录/全文无效票提交人禁仲裁、正常独立仲裁 |

新增 6 项全部使用包内明确标注的合成 fixture，经 CLI 运行并核对 `result.json`、阶段 `invalid_votes` 与持久化 `review_audit.json`。在未修复增强包的临时副本上，4 项按预期失败，证明测试能捕获两个已复现缺口，而非只验证修复后的输出。

示例冷输出复核：两次独立输出目录均 exit 0 / clean，纳入 1、排除 2、待定 0，3 个工作簇计数闭合；`result.json`、`search_protocol.json`、`screening_decisions.jsonl`、`flow_audit.json`、`adjudication_and_agreement.json`、`review_audit.json`、`run_checkpoint.json` 共 7 个产物逐字节一致。更正票测试中流程可完成，但原无效票 finding 保留，状态仍为 review / exit 3，这是预期审计行为。

## 风险与边界

- reviewer 字符串规范化不能验证真实人员身份；仲裁排除不能识别冒名、共享账号或未被录入的幕后参与。
- 无效票更正不会抹去历史 finding，因此完成筛选仍可能保持 review；这是保守审计语义，不是流程未完成。
- 原增强包关于全文 OCR、词面规则、去重、agreement/kappa、有限快照与实时检索的限制不变。
- 尚未运行组织方三个固定案例，不能声称平台分数、排名或相对基础 Agent 的实证增益。

## 交付结论

局部改进包已完成，仅在新目录内修改；可复现命令与真实数量如上。未执行 Git、提交或平台上传，正式提交前仍应由主智能体审计并运行组织方固定案例验证。
