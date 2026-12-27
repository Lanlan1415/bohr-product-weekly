# 示例说明（全部标注 EXAMPLE ONLY）

本目录下所有文件均为 **EXAMPLE ONLY** 本地合成示例，用于演示接口形状与完整调用流程；
它们不是组织方正式案例、不是平台测试输出，也不包含任何预置正式答案。

## 新版主路径示例（全文审查，一条命令）

- `case-fulltext-example.json`：合成的 `case.json`（`case_id` 为 `EXAMPLE-ONLY-clean-001`，显式 `"example_only": true`），
  含 `output_contract` 与 5 个声明的 `review_facets` 检查项。
- `manuscript-clean-example.txt`：合成的干净随机对照试验全文（统计量经 scipy 核对自洽、含规范作者—年份参考文献与全部声明）。
- `result-fulltext-example.json`：下面这条命令真实运行后原样复制的 `result.json`（`status: clean`，`audit_report` 为空数组，
  但覆盖矩阵、`citation_checks`、`recomputations`、`positive_evidence` 完整给出已核查证据）：

  ```bash
  python -B scripts/audit_case.py --case examples/case-fulltext-example.json --manuscript examples/manuscript-clean-example.txt --out out_example --work work_example
  ```

  本地运行后 `out_example/result.json` 与 `examples/result-fulltext-example.json` 逐字节一致。
- `review-report-example.md`：同一命令真实生成的 `review_report.md` 原文。

## 历史结构化 spec 路径示例（保留能力）

- `spec-quality.json` / `spec-paper.json` / `spec-structure.json` / `spec-longdoc.json`：旧三路由与十一维输入示例。
- `spec-contract.json`：契约透传缺陷示例（合成数据，`case_id` 为 `EXAMPLE-ONLY-contract-01`），植入三处缺陷
  （引用不在文献表、摘要 `9-fold` 与正文 `three-fold` 冲突、声明需要 DOI 的文献缺 DOI）。
- `result-example.json`：执行 `python -B scripts/secrun.py --spec examples/spec-contract.json --out out_sec` 后真实产出的
  `result.json` 原样复制（`status: blocked`，3 条发现；与旧版不同，`audit_report`、`evidence_and_boundaries`、`result_status`
  均已由脚本填充为结构化对象而非 `null`）。
