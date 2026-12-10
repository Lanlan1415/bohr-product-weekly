# v2 示例与验证说明

本目录是 `p53-library-mgmt-v2` 的作者示例与本地验证记录，不是平台固定案例或正式评分答案。原 `p53-library-mgmt` 包保持不变。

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
- `failure_recovery.recovery`：是否需要恢复以及恢复动作；成功运行不需要恢复。

## 验证结果

```text
python -I -X utf8 scripts/bench_library.py    25/25 PASS
python -I -X utf8 scripts/bench_filecare.py   17/17 PASS
合计                                     42/42 PASS
```

完整场景结果见 `scripts/report_library.json` 和 `scripts/report_filecare.json`。v2 在原有 35 项之上新增 7 项：

1. `version_lineage_diagnostics`：版本环、分支、悬空目标及越界目标。
2. `version_difference_evidence`：文本 unified diff、差异哈希与定位。
3. `source_and_search_locators`：元数据、标题回退、stat 与检索定位。
4. `operation_log_and_contract`：计划/日志 ID 对应、契约输出、只读与确定性。
5. `invalid_folder_falls_back_safely`：不安全目录的安全回退与显式报告。
6. `collision_suffix_cannot_repeat`：多个同名计划目标的连续碰撞处理。
7. `export_failure_recovery`：模拟磁盘满后的部分产物清单与恢复契约。

## 收益与边界

- 可复核性提高：评审可从字段、字符和文件 stat 定位回溯证据，而不是只信任汇总统计。
- 版本链更可靠：环、分支、断链被显式报告，差异仅在真实可比较文本上计算。
- 失败更诚实：导出失败不写成完成，也不谎称已清理部分输出。
- 未改变：源文件零写入、内容哈希去重、不猜测元数据、不自动执行计划。
- 限制：diff 最多保留 200 行；二进制或无文本层的版本只报告不可比较；新增字段会改变 JSON 字节内容，但相同输入和路径重复运行保持确定一致。
- 平台个人最佳 68.3333 是历史结果；本次未提交、未运行平台三案例，不能据此声称分数已经提高。
