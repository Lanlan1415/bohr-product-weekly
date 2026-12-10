# p70-topic-evaluation-v2 改进报告

日期：2026-12-11。对应挑战：`challenge-041f89c5`（科研选题与创新性评估）。

## 范围与基线

- 输入依据：`p4all_full/challenge-041f89c5.json`、`p4all/challenge-041f89c5.json`、
  `p3work/av_accept/rubrics/challenge-041f89c5.md`，以及原包代码、测试、合成示例和历史运行报告。
- 原包 `p70-topic-evaluation` 保持不动；本目录是完整副本后改进的 v2。
- 个人最佳 **63.6667**、公开约 **247 submissions** 是用户提供的历史上下文，不是本包测得的数据。
  本包没有访问隐藏案例、白板、评分系统，也没有声称新的竞赛分数。

## 实质改动

1. **创新证据归属**：碰撞与反证引用现在必须属于该行 `work_id`。v1 会把 W002 的碰撞行引用
   W001 的证据仍判为 clean/go；v2 将其阻断为 blocked/undetermined。
2. **结论边界**：直接/改名/等价/迁移碰撞必须写明 `remaining_difference`；空边界不再被当作完整审计。
   至少一条核心创新仅为常规适配或场景迁移时，整体降为 `pre_study_required`，禁止资源充足换来 go。
   v1 的同类迁移输入为 clean/go_within_scope，v2 为 clean/pre_study_required。
3. **可行性回链**：路线必须用 `validates` 指向已声明 prerequisite；未知 ID、重复前提/创新/路线 ID、
   非法类别与倒置检索日期都会留发现。v1 会放过未知 P999，v2 为 blocked/undetermined。
4. **证据覆盖透明化**：每条 quote 增加子串验证状态，并输出 evidence_coverage；无 source_excerpt 时
   明确 not_checked，不把“有 locator”冒充“引擎已核对原文”。
5. **契约与失败留档**：逐字段记录 provenance、missing/null/warning；契约不完整使状态 blocked。
   输入或引擎失败保留失败报告、空 CSV、failure_record、原 case 契约和 undetermined 决策，
   不再只写一个不完整 JSON。成功与失败路径均验证跨进程字节确定性。
6. **报告与文档**：报告新增证据覆盖、契约校验和失败留档；新增实际生成的合成报告示例，更新
   SKILL、novelty protocol 和比较模板，明确 v3 行为、边界和风险。

## 本地验证结果（全部实际运行）

| 测试 | 结果 |
|---|---|
| `scripts/bench_topic_engine.py` | 30/30 通过 |
| `scripts/probe_topic_v2.py` | 17/17 通过 |
| `scripts/bench_topic.py`（旧 proposal 兼容） | 40/40 通过 |
| `scripts/bench_sections.py`（共享旧审计器兼容） | 51/51 通过 |

新增覆盖：跨文献引用、迁移降级、空差异边界、日期倒置、路线未知前提、重复 ID、quote 验证状态、
契约 null 阻断、失败产物保存与失败路径确定性。机读结果在 `scripts/report_topic_engine.json` 和
`scripts/probe_topic_v2.json`；两者均标注 `synthetic_only: true`。

## 收益与对应评分点

- 创新证据（创新增益 5 分）：可复现地堵住“引用错文献仍通过”的假阳性和“场景迁移=方法首创”的升级。
- 结果正确性/可核验性（实际效果）：将归属错误、契约缺失和路线断链变成可见 finding，而非干净结论。
- 异常处理与稳定体验：失败仍有可审计交付，不 traceback，不把未运行伪装成无发现。
- 生态贡献：字段级 provenance、覆盖计数、失败 schema 和合成报告均可复用。

## 风险与未验证项

- 本地合成回归不是平台固定三案例的对照实验，不能推断分数提升幅度。
- 更严格的规则可能使过去 clean 的输入转为 blocked/pre_study；这是有意的保守边界，不保证提高所有样本分数。
- 引擎仍不联网、不验 DOI、不证明全球完备性；碰撞分类和 quote 真实性仍依赖真实材料阅读。
- 契约字段名与原 case 强绑定；平台若更换字段名，需要按实际 output_contract 重新运行核验。

## 提交结论

**代码与包体层面可提交 v2，但正式提交前应再用平台实际三案例做一次 harness 冒烟。**
当前没有提交、没有 git 操作，也没有修改原包或其他目录。若平台校验要求 v2 内不存在临时文件或
报告类附加文件，应仅提交 SKILL.md、scripts、references、examples 和 GITHUB_URL.txt。
