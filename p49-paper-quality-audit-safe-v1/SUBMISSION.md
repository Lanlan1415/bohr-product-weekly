# p49 paper-quality-audit safe-v1 提交说明

- 挑战：challenge-0999879e；原最佳 79.6667。
- 基线：`p49-paper-quality-audit-v2` 的只读原包；本副本仅做已批准的单变量文档增量。
- 好任务：论文质量审查需要逐面、可回查、诚实标注不确定性的证据，不能只填满审查表。
- 好作品：新增 `references/facet-evidence-checklist.md`，按事实核验、引用支持、方法设计、
  统计报告、论证链、学术规范六面提供状态、原文 quote/位置、判断依据、缺陷类型/严重度、
  修改建议、待复核/未检查原因字段；明确禁止凑数编造、把未报告等同方法错误、删除原引擎发现。
- 好效果：帮助评测 Agent 在交付前发现六面证据缺项，并把待复核与未检查原因显式交付；
  不改变引擎、规则、默认工作流、findings、status 或退出码语义。
- 唯一 SKILL 改动：在“交付前验收清单”之后插入一行可选阅读指引；其余字节与原包一致。
- 未改动：`qualityrun.py`、`secrun.py`、`sections.py`、`ft_checks.py`、旧 bench、旧 tests、
  旧 examples、`GITHUB_URL.txt`；未执行 git 或平台提交。
- 验证边界：本地原测试与 bench、同输入 A/B 和字节检查用于证明行为不变；平台效果与分数
  提升未验证，不把本地合成夹具结果表述为平台成绩。
