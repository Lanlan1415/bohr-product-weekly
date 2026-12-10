# p49-paper-quality-audit v2.1 维护记录

本记录只描述对 `p49-paper-quality-audit` 原包的本地改进。v2 目录是完整副本，原目录未修改。
挑战依据为 `p4all_full/challenge-0999879e/challenge.json`、`task.md` 与 `arm-source/README.md`
（该挑战目录没有独立 `rubric.md`，README 保留同一原始评分口径）。

## 已复现并修复的真实缺陷

| 缺陷 | 原行为 | v2.1 行为 | 回归测试 |
|---|---|---|---|
| LaTeX 章节标题漏识别 | `\section{Introduction}` 等被当作正文，全文结构检查误报缺章节 | 支持单行 LaTeX section/chapter/subsection 标题和 Markdown ATX 标题；`Results continuation` 仍不算标题 | `test_latex_section_headings_are_recognized`、`test_markdown_section_headings_are_recognized`、`test_results_continuation_remains_body_text` |
| 审查 schema 静默容错 | 非法 rating 被当作 assessed；非法 severity 被降成 medium；非法类别、空 concern、未知/重复维度可静默消失 | 新增 `pqa.invalid_review_schema`（review_process/medium），非法条目不进入论文 findings；受影响维度标 `review_incomplete`，同时进入 `not_checked` | 非法 rating/severity/defect_class/空 concern/未知与重复维度测试 |
| 数值输入边界 | NaN/负容差被当作零容差；负样本量被算成样本账目矛盾 | 非有限或负容差、负/非整数样本量均作为审查过程 schema 缺口，数值检查标 `not_computable` 或不执行，不污染论文严重度 | 非数字容差、负容差、负/小数样本量测试 |
| 因果结论定位过宽 | 无章节结论时，Methods 中带因果词的假设可被当成因果结论；有普通 Conclusion 时 Discussion 中的明确因果外推反而漏报 | 优先在 Conclusion/Discussion/无章节文本中找明确结论提示，再检查普通 Conclusion；排除 Methods 中的假设和 therefore | 假设、Methods、Discussion、无标题结论四组测试 |
| 拒绝路径不完整 | 无稿件时缺 `review_receipt`；secrun 拒绝路径不保留 output_contract；qualityrun 缺 `--out` 时可二次异常 | 拒绝路径保留标识、版本、契约键、骨架和说明；CLI 无 out 时使用默认目录 | 两个拒绝路径与 CLI 参数测试 |

## 验证结果（本地合成夹具，不是正式案例分数）

- `python -I -m unittest discover -s tests -v`：19/19 通过。
- `python -I scripts/bench_quality.py`：21/21 通过。
- `python -I scripts/bench_draft.py`：35/35 通过。
- `python -I scripts/bench_sections.py`：55/55 通过。
- 示例 `qualityrun.py --spec examples/spec-quality.json`：exit 0，status clean，findings 为空。
- 示例 `secrun.py --spec examples/spec-contract.json`：exit 4，命中预期的三条 legacy findings。

完整逐场景机器结果见 `scripts/report_quality.json`、`scripts/report_draft.json`、
`scripts/report_sections.json`。未运行平台固定案例，未生成或推测平台评分。

## 预期收益

- 降低 LaTeX 稿件全文审查的结构误报，避免“完整论文被报缺章节”。
- 防止错误审查输入被静默洗成合格/较低严重度，提高结果可核验性和异常恢复能力。
- 在保留真实因果越界检出的同时，减少把研究假设当结论的高严重度误报。
- 失败结果仍保留契约和复核记录，便于平台读取部分交付。

## 风险与边界

- 标题解析支持常见单行形式；同一行 `\section{X} text`、自定义宏、标题拆行仍可能需要人工复核。
- 因果规则仍是词法级启发，不能替代对因果识别策略的学科判断；复杂措辞可能漏报或需要 pending。
- schema 收紧会让旧调用方暴露此前被隐藏的输入错误，但错误归属于审查过程，不计为论文缺陷。
- 未验证真实平台案例、OCR 扫描件或所有学科排版；不得把这些合成测试结果当作挑战分数。
