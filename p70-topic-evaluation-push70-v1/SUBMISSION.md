# 科研选题与创新性评估：迁移型增量边界修复 push70-v1

## 好任务

`challenge-041f89c5` 要求把模糊设想推进到可复核的选题判断：研究问题可检验、已有工作逐项比较、创新边界有原文证据、可行性前提有来源或明确假设，并保留来源定位、运行状态和不确定性。题面特别指出，“把应用场景的迁移说成理论创新”是典型失败模式。

本任务对应的真实缺陷是：原包已经能把碰撞计算为 `incremental_transfer_not_method_first`，但整体决策没有让该状态进入 `pre_study_required`，在资源充足时仍可能落到 `go_within_scope`。这会让“换场景/常规适配”被包装成可直接承诺的方法项目。

## 好作品

新目录为 `p70-topic-evaluation-push70-v1`，由原包 `p70-topic-evaluation` 完整复制；原包未修改。只移植两类有题面和 v2 证据支持的修复：

1. **迁移型增量不能升级为 go。** `scripts/topic_engine.py` 在全部已评估创新点均为 `incremental_transfer_not_method_first` 且无高风险发现时，将整体等级设为 `pre_study_required`。有明确剩余差异、可核证据且其他门通过时仍可按声明范围给 `go_within_scope`；有直接覆盖仍为 `revise_and_recheck`；有反证、证据不足或高风险发现仍为 `undetermined`。资源充足不能抵消创新门。
2. **输出契约缺口不能藏在 clean 中。** `scripts/case_contract.py` 新增逐字段 `contract_validation`（provenance、missing/null/warning）；`scripts/topicrun.py` 在正常路径契约不完整时改为 `blocked`，记录 `topic.output_contract_incomplete`，并重新生成包含最终发现的报告。未知字段保持 null+limits，不编造科学数据。

未移植 v2 的其他功能（v3 schema、跨文献引用校验、日期/重复 ID/路线校验、quote 覆盖统计等），避免把未被本题修复目标要求的变更混入。

公开题面要求输出保留输入标识、研究产物、证据矩阵、运行状态和不确定性，并要求 `result.json` 覆盖原案例的全部 `output_contract` 字段。当前公开题面 JSON 没有内嵌官方三案例的字段清单，因此回归使用包内 11 字段合成契约，以及从题面要求构造的 EXAMPLE ONLY 契约；不冒充官方案例。

运行入口不变：

```bash
python -B -I -X utf8 scripts/topicrun.py \
  --spec /app/work/topic-spec.json --case /input/case.json --out /app/output
```

## 好效果

2026-12-24 在新包目录实际运行完整回归：

| 验证 | 真实结果 |
|---|---|
| `scripts/bench_topic_engine.py` | 26/26 通过（原 18 + 新增 8） |
| `scripts/probe_topic_v2.py` | 14/14 通过 |
| `scripts/bench_topic.py` | 40/40 通过 |
| `scripts/bench_sections.py` | 51/51 通过 |
| 合计 | 131/131 通过 |

新增正向/负向覆盖：迁移型增量必须 `pre_study_required`；有原文定位的剩余差异可以 `go_within_scope`；未回应反证不得 go；高风险发现必须 `undetermined`；迁移路径 CLI/报告/契约一致；题面契约成功路径完整；未知契约字段 null 必须 blocked；原 11 字段契约继续通过。

**EXAMPLE ONLY / synthetic_only：全部测试输入均为合成接口数据。** 测试报告中的 `data_label` 已标为 `EXAMPLE ONLY`；这些结果不是平台固定三案例、白板、正式 trace 或竞赛分数。

## 限制与交付状态

- 引擎不联网、不验证 DOI 真伪、不证明全球文献完备性；碰撞分类与原文真实性仍依赖实际材料阅读。
- 本地回归只证明代码与包体行为，不证明平台分数提升；未运行平台固定三案例。
- `GITHUB_URL.txt` 已按要求写入新分支候选目录链接；本次未联网验证该链接是否已公开。
- 未提交平台、未执行 git commit/push、未读取凭据、未伪造 trace。原包保持不动。
