# 学术文献检索：12 月官方材料协议适配 v3

## 作品与适用范围

本包在 `p66-search-academic-dec-fill-v1` 之上新增 v3，原包未修改。它读取实际 case 与供入材料，保留原 `case_id` 和全部 `output_contract` 字段，执行本地固定快照检索，输出去重候选、排序依据、逐字证据定位、查询日志、冲突、材料来源哈希/摘要与组织方协议映射。

正式入口：

```bash
python -I -X utf8 scripts/academic_cli.py --case /input/case.json --out /app/output
```

运行只需 Python 3.9+ 标准库，无安装步骤、无网络调用。正常结果与拒绝结果均写入 `result.json`。退出码：clean 0、review 3、blocked 4、undetermined 5、命令行用法错误 2。

## 本次最小适配

1. **真实目录材料。** 内联 records/documents 等优先；否则递归读取声明的 `materials`/`files` 目录中的 JSON、JSONL、CSV、RIS、TXT、MD。相对路径先按 case 目录解析，再按 `/input` 解析。每个实际读取文件记录原字节 SHA-256、字节数、字符数和短摘要；不整份复制材料。
2. **raw_response_ref 按需读取。** 没有内联或目录科学记录时才解析为候选回退；已有候选时只读取原始响应做哈希/摘要留痕，不重复并入候选集。缺失或不可解析引用保留 unavailable/parse status，不伪造响应。
3. **有界加载。** 目录最多 128 个支持文件、单文件 8 MiB、单文件 2000 条、总记录 4000 条、单记录 20000 字符、总文本 200 万字符、参考边 500 条、单类 workflow 100 项、增量状态 100 项。超限明确拒绝，不静默截断。混合目录中坏/非科学/不支持文件进入 `material_provenance.material_issues` 和 `academic.material_partial`，不会悄悄丢掉。
4. **协议映射。** `reference_graph` 保留原边、来源定位、kind/属性与两端 work_id 解析状态；不能双端解析的边标记 unresolved。query/reference/iteration/quality workflows 保留每项原定义和依赖，但明确 `mapped_not_executed`、结果 null。organizer-local incremental/import states 只读保留，`applied=false`、`newly_imported=null`，不推进游标或写回状态。未知协议语义不猜测，未提供的值为 null 并带 limits。
5. **契约与旧行为。** `case_id`、`output_contract` 回显和未知字段 null + limits 规则不变；BM25、查询门控、去重、版本冲突、证据字符定位和退出码保持旧回归。
6. **新增产物。** `material_provenance.json` 与 `protocol_mapping.json` 独立保存，`result.json` 同步包含 `material_provenance`、`protocol_mapping`；可读报告新增协议映射摘要。

PDF 仍不在 CLI 输入格式内，必须由平台实际 PDF/OCR 工具先抽取，不能把 PDF 文件名当作正文。

## 最小调用示例（EXAMPLE ONLY）

包内 `examples/case.json` 与 `examples/records.json` 是明确标注的合成编排示例，使用公共真实 DOI 元数据，不是官方案例，也不代表全球文献覆盖。

```bash
python -B -I -X utf8 scripts/academic_cli.py \
  --case examples/case.json --out ./_run_example
```

预期返回 review/partial：三行导出聚合为两篇候选，重复行保留在去重审计中，未知契约字段为 null 并带限制说明。远程检索仅生成请求计划，`execution_status=planned_not_executed`、远程命中数为 null。

合成协议烟测：

```bash
python -B -I -X utf8 scripts/smoke_protocol_v3.py
```

该脚本自行创建临时目录、参考图、workflow、增量状态和原始响应夹具；全部为 EXAMPLE ONLY，不读取隐藏案例，不写正式答案。

## 本次真实本地验证

2026-12-21 在新包目录实际运行：

| 公开回归 | 真实结果 |
|---|---|
| `scripts/bench_academic.py` | 8/8 通过 |
| `scripts/bench_academic_v2.py` | 21/21 通过 |
| `scripts/probe_academic_v2.py` | 22/22 通过 |
| `scripts/smoke_academic_v2.py` | 7/7 通过 |
| 旧回归合计 | 58/58 通过 |
| `scripts/smoke_dec_fill.py` | 13/14（2026-12-30 复跑；原版 v3 隔离复跑同样 13/14，见下） |
| `scripts/smoke_protocol_v3.py` | 18/18 通过，EXAMPLE ONLY |

14 项冷复制/契约检查覆盖：冷复制 CLI 示例退出码 3、case_id/output_contract 原样保留、全部契约字段存在、三行导出去重为两篇、逐字段字符切片等于 quote、远程命中为 null、两次输出字节一致、stdout 单行 JSON、blocked 失败保留契约、空结果不补造、v1 原包哈希未变、无缓存、资源上限合规。2026-12-30 复跑时，前 13 项通过；`original_v1_package_unchanged` 因旧 v1 目录只有 3 个文件、无法满足完整清单比对而失败。将未修改的原版 v3 与旧 v1 放入隔离目录复跑，结果同样 13/14，因此不是 safe-v1 引入的回归；不修改该断言或检索算法。

18 项协议烟测覆盖：五种材料格式递归读取、raw_response_ref 不重复入候选、来源哈希复算、参考图 resolved/unresolved、四类 workflow 只映射不执行、增量状态只读、未知契约与未知协议 null + limits、case_id/契约保留、无远程/质量伪造、协议 sidecar 零假命中、raw_response_ref 回退、空目录拒绝、坏 JSON 结构化拒绝、混合目录 partial 留痕、超限拒绝、workflow 数量上限显式留痕。

对应报告：`scripts/report_academic.json`、`report_academic_v2.json`、`report_academic_hostile.json`、`report_academic_smoke.json`、`report_dec_fill_smoke.json`、`report_protocol_smoke.json`。这些是本地执行事实，不是平台评分。

## 历史评分与失败证据

- 历史最佳 attempt 97298：70.6667 分，状态 final（11 月）。本地没有该 attempt 的原始提交包，因此不能证明当前基线与 97298 的交付载荷完全相同；只能确认 v1 与 11 月 23 日已提交包一致。
- 12 月 attempt 154601 与 154787：同一 v2 包，ingress 已成功复制 28 个文件；随后日志为 `Standalone evaluation failed: JudgeUnavailable`，`harbor_status=evaluation_error`，`score_is_final=false`。失败发生在评测启动阶段，不是检索脚本返回错误，也不是有效零分。
- 12 月 attempt 139418 与 139650：attempt 列表和现存 139650 排队快照均显示最终评分失败；指定的 `status_139418_latest.json`、`status_139650_latest.json` 在本地不存在，无法恢复具体错误日志。
- 11 月后续 attempt 102469、102476 最终也失败，说明平台历史评分并非持续稳定；本包不能保证下一次正式评测成功。

`JudgeUnavailable` 不是当前代码根因；本适配不承诺修复平台 Judge 可用性。

## 限制与边界

- BM25 仅表示词面相关性，不评价研究质量或科学真值；不会自动覆盖未声明的语义改写或全球数据库。
- DOI 语法规范化不等于注册、可访问性、撤稿或版本关系已核验。
- 参考图只保留并解析实际供入的边，不证明引用完整性或引用数；workflow 定义不等于执行记录；质量 workflow 不产生人工质量判断。
- organizer-local incremental state 是声明快照，不是可写远程游标，也不证明导入完整性；本包不修改它。
- 目录/记录/文本上限是防无界复制边界，不是语义完整性保证。超过上限会拒绝，不会截断后冒充完整结果。
- 未访问隐藏案例、隐藏白板或正式固定案例；当前公开目录仅有 task.md/challenge.json/config.json，因此无法在本地声称官方案例通过。
- `GITHUB_URL.txt` 的最终公开链接由主代理在发布时统一填写并匿名核验；本包代码与工作流未因发布步骤改变。
- 未提交平台、未执行 Git；12 月有效分仍须以正式提交后的真实评分为准。
