# 学术文献检索：12 月有效分补齐候选包

## 作品与适用范围

本包提供可复现的学术文献检索 Skill：读取实际 case 与供入材料，冻结研究问题、检索范围和 output_contract，执行本地固定快照检索，输出去重候选、排序依据、逐字证据定位、查询日志、冲突与缺失说明。支持 Crossref、OpenAlex、Europe PMC、JSON/JSONL、CSV、RIS、TXT/MD 的常见元数据结构；PDF 必须由平台实际 PDF/OCR 工具先抽取，不能把文件名当作正文。

正式入口：

```bash
python -I -X utf8 scripts/academic_cli.py --case /input/case.json --out /app/output
```

运行只需 Python 3.9+ 标准库，无安装步骤、无网络调用。正常结果与拒绝结果均写入 `result.json`，保留可读取的 `case_id` 和全部 `output_contract` 字段。退出码：clean 0、review 3、blocked 4、undetermined 5、命令行用法错误 2。

## 12 月补齐策略

- 以 11 月稳定基线 `p3work/stage/p66-search-academic` 为唯一运行时来源，不混入未经正式评分验证的 `p66-search-academic-v2` 改动。
- 11 月基线现有 19 个文件与 11 月 23 日提交包 `submission_receipts/p66-search-academic-final.arm.zip` 的交付文件逐字节一致。
- 新包仅调整 `GITHUB_URL.txt` 的提交目录说明；运行时代码、示例和回归脚本保持基线字节不变，并排除 `__pycache__`、`.pyc` 等缓存。
- 未预计算官方案例，未提交平台，未执行 Git，未把本地回归结果称为正式分数。

## 最小调用示例

包内 `examples/case.json` 与 `examples/records.json` 是明确标注的合成编排示例，使用公共真实 DOI 元数据，不是官方案例，也不代表全球文献覆盖。

```bash
python -B -I -X utf8 scripts/academic_cli.py \
  --case examples/case.json --out ./_run_example
```

该示例预期返回 review/partial：三行导出聚合为两篇候选，重复行保留在去重审计中，未知契约字段为 null 并带限制说明。远程检索仅生成请求计划，`execution_status=planned_not_executed`、远程命中数为 null。

## 本次真实本地验证

2026-12-21 在新包目录实际运行：

| 公开回归 | 真实结果 |
|---|---|
| `scripts/bench_academic.py` | 8/8 通过 |
| `scripts/bench_academic_v2.py` | 21/21 通过 |
| `scripts/probe_academic_v2.py` | 22/22 通过 |
| `scripts/smoke_academic_v2.py` | 7/7 通过 |
| 独立冷复制最小接口烟测 | 14/14 通过 |

独立烟测额外核对：冷复制 CLI 示例退出码 3、case_id/output_contract 原样保留、全部契约字段存在、三行导出去重为两篇、逐字段字符切片等于 quote、远程命中为 null、两次输出字节一致、stdout 为单行 JSON、blocked 失败保留契约、空结果不补造，以及 11 月原包与 11 月提交包 19 个文件一致、新包无缓存、资源上限合规。烟测报告见 `scripts/report_dec_fill_smoke.json`。

这些回归覆盖：学术字段与查询、跨语言扩展、严格 all/any/not 门控、日期/语言边界、top-k 与稳定排序、DOI/题名去重、预印本/正式版冲突、空结果、权限限制、元数据缺失、未知契约字段、quote 字符定位、早期 partial、结构化失败、冷复制运行、无网络尝试、重复运行确定性和产物 SHA-256 复算。测试输入为公开真实 DOI 元数据及明示合成、无 DOI 的夹具；结果不是平台评分。

## 历史评分与失败证据

- 历史最佳 attempt 97298：70.6667 分，状态 final（11 月）。本地没有该 attempt 的原始提交包，因此不能证明当前基线与 97298 的交付载荷完全相同；只能确认它与 11 月 23 日已提交包一致。
- 12 月 attempt 154601 与 154787：同一 v2 包，ingress 已成功复制 28 个文件；随后日志为 `Standalone evaluation failed: JudgeUnavailable`，`harbor_status=evaluation_error`，`score_is_final=false`。失败发生在评测启动阶段，不是检索脚本返回错误，也不是有效零分。
- 12 月 attempt 139418 与 139650：attempt 列表和现存 139650 排队快照均显示最终评分失败；指定的 `status_139418_latest.json`、`status_139650_latest.json` 在本地不存在，无法恢复具体错误日志。
- 11 月后续 attempt 102469、102476 最终也失败，说明平台历史评分并非持续稳定；本包不能保证下一次正式评测成功。

## 限制与待办

- BM25 仅表示词面相关性，不评价研究质量或科学真值；不会自动覆盖未声明的改写、语义或全球数据库。
- DOI 语法规范化不等于注册、可访问性、撤稿或版本关系已核验。
- `GITHUB_URL.txt` 当前指向既有仓库并注明本候选包目录；该新目录尚未发布或匿名验证，须由主智能体在正式化时更新并核验有效公开链接。
- 平台 Judge 可用性、官方固定案例和隐藏白板不在本地控制范围内；12 月有效分仍须以正式提交后的真实评分为准。
