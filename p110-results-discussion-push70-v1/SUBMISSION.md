# p110 结果与讨论：逐比较证据绑定修复包

## 作品定位

本包修复结果与讨论审计中的两个实质漏洞：显著性比较不再借用全文任意 p 值或检验名；冲突文献不再因正文出现 key 而被视为已经回应。每个比较必须绑定 `test_name`、`p_value`、`alpha`、`source_ref` 和对应的 Results 正文句。正文 p 值与判决冲突直接产生 high，材料不足时只允许带原因的 `not_computable` 诚实降级，不允许补造统计量。

原包 `p110-results-discussion-format-v2` 未修改。本包复制后修复，保留原 `result.json` 契约、`deliverable`、`evidence_map`、`boundary`、`checked.numeric_ledger` 与 `output_contract` 回显，并固定写出 `results_and_discussion.md` 和 `numeric_ledger.json`。

## 调用方式

Python 3.9+ 标准库，无网络、无模型调用、无第三方依赖。

```bash
python -B -I -X utf8 scripts/secrun.py --spec /app/work/spec.json --out /app/output
```

退出码：`0=clean`、`3=review`、`4=blocked`、`5=undetermined`。输出固定包含：

- `result.json`：原契约与审计详情；
- `results_and_discussion.md`：可编辑 Results / Discussion；
- `numeric_ledger.json`：逐比较证据绑定、效应与不可计算原因、冲突文献响应记录。

比较声明示例（EXAMPLE ONLY，不是科研数据）：

```json
{
  "name": "treatment vs control",
  "test_name": "t-test",
  "p_value": 0.08,
  "alpha": 0.05,
  "significant": true,
  "source_ref": "Table 1, treatment-control row",
  "source_sentence": "Treatment differed from control (t-test, p = 0.08)."
}
```

上述声明会被 `rd.significance_misclassified`（high）阻断。若没有统计输出，使用 `inference_status: "not_computable"` 与 `inference_not_computable` 说明真实缺口，并保留未验证状态；不得虚构 p 值、检验名或效应量。

冲突文献必须同时提供 `response_type`、`response_reason`、`this_study_evidence` 和 `response_sentence`。响应句须原文出现、包含文献 key、说明一致/不一致关系并指向本研究数据；仅在正文列出 key 不通过。

## 本次真实本地验证

所有测试均为本地运行，未调用平台，未执行 git commit/push，未读取凭据。统计夹具和报告均标注 EXAMPLE ONLY。

| 验证 | 真实结果 |
|---|---|
| `scripts/bench_rd.py` | 45/45，退出码 0 |
| `scripts/bench_sections.py` | 51/51，退出码 0 |
| `scripts/regression_challenge.py` | 6/6，退出码 0 |
| 公开题面 `challenge-caca73b2` 端到端契约 | 生成三份固定产物，`case_id` 与 `output_contract` 字段保留 |
| EXAMPLE ONLY `p=0.08`、`significant=true` 显式声明 | `blocked`，退出码 4，`rd.significance_misclassified` high |
| EXAMPLE ONLY 仅正文绑定 `p=0.08`、比较未填 p_value | `blocked`，退出码 4，同一正文 p 值冲突被捕获 |
| EXAMPLE ONLY 冲突文献仅在正文提 key | `blocked`，退出码 4 |
| EXAMPLE ONLY 缺少 Arm B 统计输出 | `review`，退出码 3，仅 `rd.inference_not_computable` medium |
| 同一 not_computable 输入重复运行 | 三份产物字节一致 |

端到端报告与真实输入/输出保存在工作区 `playground/p110_push70_regression/report.json` 及各场景子目录；完整 stdout 保存在 `playground/p110_push70_rd.log`、`playground/p110_push70_sections.log`、`playground/p110_push70_e2e.log`。报告不是平台评分，也不是原论文科研结论。

## 证据边界

公开 `p4all_full/challenge-caca73b2.json` 没有 `content` 字段；题面来自 `p3all/challenge-caca73b2.json` 的 `content` 和 `p3all/challenge-caca73b2.md`。公开导出声明了科研数据集 ID，但本地对应数据集目录为空，且没有论文、图表或统计输出。因此：

- 公开题面测试只证明输入读取、契约回显与固定产物生成；
- 统计冲突、冲突文献和降级测试使用明确标注的合成夹具；
- 没有伪造论文原文 p 值，没有伪造平台 trace，没有宣称平台效果增益。

## 复跑

```bash
python -B -I -X utf8 scripts/bench_rd.py
python -B -I -X utf8 scripts/bench_sections.py
python -B -I -X utf8 scripts/make_example.py --package . --out /tmp/example-spec.json
python -B -I -X utf8 scripts/secrun.py --spec /tmp/example-spec.json --out /tmp/example-output
```

`make_example.py` 从包内示例生成带完整证据绑定的 EXAMPLE ONLY 输入；`secrun.py` 对其返回 `review`，原因是 Arm B 的统计输出确实未提供。示例不会为了得到 clean 而补造 p 值。

## 资源与发布状态

`GITHUB_URL.txt` 指向指定 feature 分支目录。本包未在本地执行发布，也未验证远端匿名访问；本次不提交平台。资源审计结果：17 个文件均为 UTF-8 文本，总计 387,009 字节，最大单文件 201,955 字节；无超过 500KB 文件、无超过 2MB 总量、无软链接、无 `__pycache__`/`.pyc`。原包 14 个复制源文件哈希核对未变。完整清单见工作区 `playground/p110_push70_resource_audit.json`。
