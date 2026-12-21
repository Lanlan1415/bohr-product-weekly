# opt-v1 示例与验证说明

本目录是 `p53-library-mgmt-opt-v1` 的作者示例与本地验证记录，不是平台固定案例或正式评分答案。它复制自 `p53-library-mgmt-v2`；两个原导出包均保持不变。新增碰撞/回滚场景仅为 **EXAMPLE ONLY** 合成烟测，不是隐藏案例或预计算答案。

## 示例

从包根目录执行：

```bash
python -I -X utf8 scripts/filecare_cli.py \
  --root examples/real_library \
  --spec examples/filecare_spec.json \
  --case examples/case.json \
  --query "缓冲液" \
  --out ./out-filecare-v2
```

仓库中的 `example-output/` 是上述命令的实际本地输出快照。示例输入包含三个文件、一组原始字节完全相同的重复文件，以及一条从 `protocol-copy.txt` 指向别名 `buffer-protocol` 的显式版本声明。命令只读取源文件，输出 `status=ok`、`executed_moves=0`；重复内容和版本链接均保留在结果中。`ok` 表示本次检查没有完整性/可读性/链接/冲突限制，不表示重复文件已被删除或版本已被认定为权威。

主要证据位置：

- `documents[].meta_evidence`：字段来源定位与规范值 SHA-256。
- `declared_version_links[]`：声明来源、别名解析结果与目标定位。
- `retrieval.hits[].evidence`：命中字符区间和来源定位。
- `operation_plan[]` / `operation_log[]`：相同 `operation_id` 的只读计划及日志。
- `rollback_plan` / `operation_plan[].destination_existed`：仅校验的回滚前置条件和真实目标占用记录。
- `failure_recovery.recovery`：是否需要恢复以及恢复动作；成功运行不需要恢复。

## 验证结果

```text
python -I -X utf8 scripts/bench_library.py    25/25 PASS
python -I -X utf8 scripts/bench_filecare.py   19/19 PASS
合计                                     44/44 PASS
```

完整场景结果见 `scripts/report_library.json` 和 `scripts/report_filecare.json`。opt-v1 在 v2 的 17 项真实文件场景之上新增 2 项 **EXAMPLE ONLY** 烟测：

1. `real_tree_collision_rollback_readonly`：真实目标占用与大小写折叠冲突产生确定性后缀；回滚前置条件可校验；整个输入树字节不变。
2. `rollback_blocks_conflicting_target`：模拟目标已存在且原源缺失时明确阻止回滚，不覆盖目标、不执行移动。

v2 原有的 7 项增强为版本谱系、差异证据、来源定位、操作契约、非法目录回退、连续计划碰撞与导出失败恢复，均继续通过。

## 收益与边界

- 可复核性提高：评审可从字段、字符和文件 stat 定位回溯证据，而不是只信任汇总统计。
- 版本链更可靠：环、分支、断链被显式报告，差异仅在真实可比较文本上计算。
- 失败更诚实：导出失败不写成完成，也不谎称已清理部分输出。
- 未改变：源文件零写入、内容哈希去重、不猜测元数据、不自动执行计划。
- 限制：diff 最多保留 200 行；二进制或无文本层的版本只报告不可比较；新增字段会改变 JSON 字节内容，但相同输入和路径重复运行保持确定一致。真实目标检查是读取时点的证据，执行前仍需重新校验。
- 12 月最佳 67（151242）、历史 68.3333 与公开 75.3333 仅为用户提供的历史上下文；本次未提交、未运行平台三案例，不能据此声称分数已经提高。
