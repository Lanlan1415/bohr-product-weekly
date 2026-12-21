# Submission — p106-claim-verify-opt-v1

Challenge: `challenge-cbe96f01`（引用与事实核验，2026-12）

## 作品与最小改进

本包从现有 `p3work/stage/p106-claim-verify-v2` 复制，原包和 `format-v2` 均未修改。唯一新增目录为 `p3work/stage/p106-claim-verify-opt-v1`。保留 claims-to-verify v2 的四态 verdict、七维值域、逐字 quote/context 定位、charspan、来源质量、冲突双侧、claim 聚合、旧 contract 隔离和退出码契约。

只补一个确定性缺口：**复合 claim 原子拆分覆盖 + supported 七维词面交叉审计**。

1. `scripts/atomic_guard.py`：对并列/转折/因果等复合 claim 检查原句内容词是否覆盖于原子 statements。多个 subclaims 仍漏掉第二命题时，新增 high `verify.compound_atomic_coverage_gap`；`because` 整句复用也会被拦下。单纯比较不会被机械多拆。
2. 同一模块对 `supported` 检查显式否定、比较对象、显著性、因果强度、动物/人群 scope 和终点标记。只增加 high finding，不自动改写 verdict、不生成证据、不把 unknown 升为 supported，也不放宽任何旧 supported 条件。
3. `scripts/verify_workorder.py`：接入上述检查，输出 `claims[].atomic_decomposition_audit`，并在 `evidence_bounds`/`change_records` 明示加固版本与 `supported_requirements_relaxed=false`。
4. `scripts/bench_atomic_opt.py`：12 项 **EXAMPLE ONLY** 合成回归；其余 v2 文件、测试与示例保持基线字节不变。

运行时仍使用原入口：

```bash
python -I /skills/weekly-skill/scripts/verify_workorder.py \
  --case /input/case.json \
  --claims-to-verify /input/claims-to-verify.json \
  --verdicts /app/work/verdicts.json \
  --sources /app/work/sources.json \
  --out /app/output
```

输入 claims 始终是待核验问题，不是预制事实。Agent 先按实际材料写原子子判断与完整上下文，再运行 CLI；finding 未解决时保留诚实 partial，不通过删除否定词、改比较对象或伪造 quote 追求 exit 0。

## 题面与历史边界

- 实际读取公开元数据 `p4all_full/challenge-cbe96f01.json`，确认 challenge ID、标题“引用与事实核验”和公开状态。
- 公开评分概要 `p3work/av_accept/rubrics/challenge-cbe96f01.md` 强调引用存在不等于引用支持、证据定位、四类支持状态和可复核链；本包只针对其中的原子拆分/七维一致性做最小加固。
- 12 月历史最佳 69、公开 leader 78 为用户提供的背景信息；本次没有重新测评、访问隐藏案例、预计算官方案例答案或伪造新分数。
- 没有执行提交、Git 或推送。`GITHUB_URL.txt` 为候选目录链接，目录尚未发布，链接匿名可访问性仍须由主智能体在发布后确认。

## 本次真实本地验证（2026-12-21）

环境：Windows、Python 3.14.2、纯标准库。

| 验证 | 真实结果 |
|---|---|
| 修改前 v2 基线 `python -I -B scripts/bench_v2.py --suite all` | 24/24 通过 |
| opt-v1 旧回归 `python -I -B scripts/bench_v2.py --suite all` | 24/24 通过 |
| opt-v1 新增 `python -I -B scripts/bench_atomic_opt.py --suite all` | 12/12 通过，EXAMPLE ONLY |

新增 12 项覆盖：旧 compound_not_split 保留、两条 statement 仍漏第二命题、完整拆分不误报、单比较不过拆、because 未原子化、否定误支持、比较对象错配、显著性缺失、因果强度升级、scope 错配、endpoint 错配、unknown 不自动升级。

开发中曾出现比较对象尾部范围词误报和 because 覆盖样例问题，已修正为“操作数互相包含且仅忽略语法功能词”，并用通用内容词规则复跑；上述通过数是最终代码的真实运行结果，不是平台分数。

## 包体与完整性

- 以 v2 为唯一复制来源；`scripts/atomic_guard.py`、`scripts/bench_atomic_opt.py` 为新增文件，`scripts/verify_workorder.py`、`SKILL.md`、`GITHUB_URL.txt` 和本说明为修改/新增文件。
- 其余脚本、示例、报告与契约文件保持基线字节不变。
- 最终包体须满足公开限制：不超过 50 个 UTF-8 文本文件、总大小不超过 2 MB、单文件不超过 500 KB、无软链接。
- 运行结束清理 `__pycache__` 与 `.pyc`；测试均使用 `-I -B`，临时 synthetic 输入由 `TemporaryDirectory` 管理。

## 剩余风险

- 词面规则不是通用 NLI/句法解析器。复杂否定、隐含比较、跨句改写、上下文指代和未列入词表的 scope/endpoint 仍可能漏报或误报；必须结合完整上下文人工复核。
- 内容词覆盖只能发现“明显漏掉某命题”，不能证明剩余 statements 的原子性、独立性或语义等价。
- 新 high finding 可能使旧的可审输入转为 partial；这是刻意 fail-closed，不应通过删改原 claim 绕过。
- 七维值仍主要由 Agent 填写；规则只能拒绝过度支持，不能证明科学真理或替代来源质量/方法学判断。
- 所有本地测试均为 synthetic，不证明固定官方案例准确率提升；未获得 12 月新分数，不能预测 leaderboard 结果。
