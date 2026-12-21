# 科研问题驱动检索 v2.3：范围继承最小优化

## 本次改动

仅新增 `p3work/stage/p63-search-question-opt-v1`，以 `p63-search-question-content-v2` 为复制基线；未修改原包、未提交、未执行 Git。

修复三个相互关联的确定性缺口：

1. 子问题显式写 `concepts: []` 不再静默丢弃顶层对象/人群范围；空声明表示“无本地面”，顶层 `object`/`population`/`context`/`organism`/`material` 范围仍作为查询边界继承。
2. 顶层范围统一从 `concepts`、`concept_groups`、`facets`、`term_groups` 的列表或字典声明规范化；按字典键识别的 `population` 等角色不会被错误降为 `topic`。显式冻结 query 保持原样，不追加范围。
3. R01 联合查询按 required concept 执行 AND 门槛，`required=false` facet 仅作上下文，不得把缺 optional facet 的记录排除；全部 concept 均 optional 时命中只作诊断，不能成为直接答案。`scope_inheritance`、required/optional concept ID、joint gate 与停止理由均写入结果。查询、逐字 quote、去重审计和 record screening 继续完整保存。

`case_id`、`output_contract` 直通、旧布尔入口及旧 schema 字段保持兼容；新 `schema_version` 为 `question-search/v2.3-scope-opt-v1`。不联网，不读取隐藏案例，不预计算官方案例答案，不宣称平台评分改善。

## 调用

```bash
python -I -X utf8 /skills/weekly-skill/scripts/question_cli.py \
  --case /input/case.json --out /app/output
```

只需 Python 3.9+ 标准库。`result.json` 保留 `case_id` 和全部 `output_contract` 字段；退出码沿用 clean=0、review=3、blocked/undetermined=4/5。

## 公开与新增回归（均为本地执行事实，不是官方评分）

| 命令（包内 scripts 下） | 真实结果 |
|---|---|
| `python -B -I -X utf8 scripts/bench_question.py` | 8/8 |
| `python -B -I -X utf8 scripts/bench_question_v2.py` | 32/32 |
| `python -B -I -X utf8 scripts/probe_question_v2.py` | 25/25 |
| `python -B -I -X utf8 scripts/smoke_question_v2.py` | 8/8 |
| `python -B -I -X utf8 scripts/regress_scope_opt_v1.py` | 7/7，EXAMPLE ONLY |

新增回归全部使用明确标注的合成记录，覆盖空子问题列表保留 population 门槛、字典容器角色继承、optional facet 不参与必需门槛、纯 optional 不得作答、冻结 query 不扩张、单面诊断不升级，以及 quote/去重/契约/远程 null。详细结果见 `scripts/report_scope_opt_v1.json`；公开结果见 `scripts/report_question_v2.json`、`report_question_hostile.json`、`report_question_smoke.json`。

## 限制与风险

- 这是确定性词面范围规则，不是语义理解器；专业主题仍应显式提供 concepts/subquestions。
- 范围继承约束的是固定快照内的本地检索，不能证明全球覆盖或研究空白。
- 远程 OpenAlex/Crossref/Europe PMC 请求仍只是 `planned_not_executed` 计划，`remote_hit_count=null`。
- 历史 12 月最佳 69、历史 69.3333、公开 leaderboard 74.3333 仅作用户提供的背景；本包未获得新的官方评分，不能推断分数提升。
- `GITHUB_URL.txt` 第一行沿用既有公开仓库，第二行是本候选包相对目录；该目录尚未发布，也未做匿名浏览器可访问性验证，提交前须发布并确认链接有效。
