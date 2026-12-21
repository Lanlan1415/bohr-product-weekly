# 多数据库联合检索：12 月有效分补齐候选包

## 作品与适用范围

本包从实际供入的 retained exports 出发，按各库原生语法生成查询计划，保留材料中真实提供的查询与响应定位，规范化跨库字段，执行保守的 DOI/次级标识符/题名作者年份去重和显式版本合并。输出逐记录来源谱系、字段级 provenance、元数据冲突、单库独有与重合覆盖、闭合计数，以及缺源、空结果、坏记录和权限/超时状态。

运行入口（平台安装后路径）：

```bash
python -I -X utf8 /skills/weekly-skill/scripts/search_cli.py \
  --case /input/case.json --out /app/output
```

运行仅需 Python 3.9+ 标准库，无安装步骤、无网络调用。正式结果写入 `/app/output/result.json`，保留可读取的 `case_id` 与全部 `output_contract` 字段。退出码：`clean=0`、`review=3`、`undetermined=5`、命令行用法错误 `2`。查询翻译是计划，不是执行证据；`executed_query` 只采用输入材料提供的查询，`execution_claim=retained_export_only`。

## 12 月补齐策略与证据边界

- 运行时以 11 月稳定目录 `p3work/stage/p61-search-multi-db` 为唯一复制来源，未混入后来 v2/内容重写版本。
- `SKILL.md`、三个示例、四个 Python 脚本及 `scripts/report_multidb.json` 均保持 11 月基线字节不变。新增本说明、`GITHUB_URL.txt` 和独立烟测/报告；不改变检索、去重、排序、状态或输出契约行为。
- 11 月本地验证记录 `agent_runs/littrack_verification/p61/round1/baseline.json` 为 20/20；冷复制验证记录 `round3/cold-smoke.json` 显示输入 4 条、唯一工作 2 个、重复观察 2 个、计数闭合、冷导入与重复运行确定性通过。
- 历史最佳 attempt 97293 的缓存记录为 72.6667、11 月、final。本地没有该 attempt 对应的原始提交 bundle；现有证据只能证明本包与 11 月后期基线一致，不能证明它与 97293 的完整历史载荷逐字节一致。
- 12 月 attempt 141798 的现存状态日志显示：standalone ingress 已成功复制 9 个文件，随后 `Standalone evaluation failed: JudgeUnavailable`，`harbor_status=evaluation_error`、`score_is_final=false`。这是评测启动失败，不是检索脚本返回错误或有效零分；本地没有可据以归责本包代码的脚本 traceback。
- 指定的 `status_139424_latest.json` 在本地不存在。只能从缓存提交快照和 attempt 列表确认 139424 最终评分失败，不能恢复其详细错误日志。现存 `playground/playground-arm.zip` 已被其他题包覆盖，不能作为 139424 或 141798 的载荷证据。

## 最小调用示例

包内 `examples/multidb_case.json` 是明确标注的合成演示，不是官方案例，也不代表全球数据库覆盖。

```bash
python -B -I -X utf8 scripts/search_cli.py \
  --case examples/multidb_case.json --out ./_run_example
```

预期结果：4 条源记录归并为 2 个唯一工作，重复观察 2 个；保留三库查询、来源记录、字段 provenance、冲突和闭合计数。空结果会保留空列表；缺源/超时保留缺口；无源输入返回结构化 `undetermined`，不补造记录。

## 本次真实本地验证

2026-12-21 在新包目录实际运行：

| 验证 | 真实结果 |
|---|---|
| 11 月公开回归 `python -B -I -X utf8 scripts/bench_multidb.py` | 20/20 通过 |
| 独立冷复制、冷导入、重复运行与官方接口烟测 | 25/25 通过 |

公开回归覆盖：旧接口、跨库计数、原生查询翻译、DOI/题名去重、传递否决、版本谱系、冲突保留、来源覆盖、缺源降级、坏记录、显式过滤、无源拒绝、冷导入、任意 output_contract 回显与重复运行字节一致性。

独立烟测核对：包无缓存/软链接、资源上限合规、运行时与 11 月基线逐文件哈希一致、11 月原包与冷复制新包对同一示例的 `result.json` 字节完全一致、复制后 CLI 退出码与单行 stdout、case_id/output_contract 保留、真实 retained 查询定位、空结果与缺源状态、重复输出一致，以及旧版兼容烟测。详细通过数与哈希见 `scripts/report_dec_fill_smoke.json`；这些结果不是平台评分。

## 限制与待办

- 仅处理实际供入的 retained exports，不执行实时远程请求、分页抓取或限流重试；单库独有不等于全域唯一。
- 题名模糊规则刻意保守；未声明的版本关系、作者缺失或大幅改写仍需人工仲裁。
- `GITHUB_URL.txt` 当前为既有仓库加候选目录占位；该新目录尚未发布或匿名验证，须由主智能体改为正式分支/目录链接并确认公开可访问。
- 平台 Judge 可用性、官方固定案例与隐藏白板不在本地控制范围内。未预计算官方案例、未提交平台、未执行 Git、未宣称已获得 12 月分数；下一次正式评测仍可能因 Judge 服务或案例差异失败。
