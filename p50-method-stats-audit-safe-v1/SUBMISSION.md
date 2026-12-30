# SUBMISSION

## 好任务

本包围绕 challenge-9e7302fd 原任务中“默认引擎结果已有 findings，但 output_contract 指定的 audit_report、evidence_and_boundaries、result_status 三段仍为 null”这一可核验缺口，新增一个纯可选收尾工具。它只读取已经生成的 result.json，不调用、不替代、不修改 secrun.py、statsrun.py、sections.py 或 statscore.py。默认工作流保持原样；SKILL.md 未加入任何执行或调用指令。

## 好作品

新增 `scripts/finalize_contract.py`：逐条复制现有 findings 到 audit_report，从 finding 已有字段提取证据与定位到 evidence_and_boundaries，并在 result_status 中记录原状态、逐条 problem、原 limits 及证据边界。不重算严重度、不去重、不删除发现、不改 status/grade/退出语义；已有非 null 的三段不覆盖，重复运行幂等。坏 JSON、缺 findings、非对象根、不可读输入均返回结构化降级结果，不输出 traceback。

新增本 SUBMISSION.md，仅说明可选后处理及其边界。原包 20 个文件全部保持字节相同；候选包只新增上述两个文件。原四个 bench 文件字节不变。

## 好效果

实测（命令详见同级证据记录与报告，所有测试使用 `python -B`，产物在系统临时目录）：

- 原 bench：48/48、27/27、25/25、54/54，共 154/154 通过。
- 原包 `examples/spec-contract.json` 经原 secrun：三段为 null，5 条 findings，status=blocked，退出码 4。
- 后处理：5 条 findings 逐条保留，三段均为非空结构，status 仍 blocked，case_id 保留，其余原字段相同；第二次运行结果完全相同。
- 干净输入：原包与新包 findings 均为空，status 均 clean。
- 植入缺陷输入：原包与新包均为相同 5 条 findings（control_missing、cutpoint_unjustified、model_type_mismatch、sample_size_basis_missing、attrition_unaccounted），后处理前后规则集合不变，status 均 blocked。
- 坏 JSON、缺 findings、文件不存在：均结构化降级、无 traceback、后处理退出码 2；缺 findings 的 status/grade 保留且重复运行幂等。
- 静态检查与包审计：`python -B playground/push85_static_checks.py github_export/p50-method-stats-audit-safe-v1` 和 `python -I playground/audit_skill_package.py github_export/p50-method-stats-audit-safe-v1` 均通过（0 problems / 0 errors）。

以上仅为本地实测。原最佳 81 分是历史记录；本可选工具未经平台提交验证，不承诺提分。它不自动执行，不能替代原引擎或人工判断。
