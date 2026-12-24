# Submission — p107-formula-push70-v1

Challenge: `challenge-7c37626c`（公式解析与数学推理，2026-12）

## 作品与最小改进

本包从 `github_export/p107-formula-format-v2` 复制；原包和
`playground/p3r07/submission` 同源实现均未修改。保留原输出契约、脚本链、
变量 quote/单位/provenance 审计、AST 代入复算、诚实 `not_available` 分支和
`assemble_result.py` 的 result.json 信封。

只修复三个确定性缺口：

1. **真实 MathML 提取与结构核对**：`scripts/mathml_structure.py` 用
   `xml.etree.ElementTree` 解析公式目录，`source_id` 必须精确匹配
   `formula`/`disp-formula`/`inline-formula` 节点的 `id` 属性，禁止子串
   命中。把 Presentation MathML 与示例中的小型 OpenMath/Content-MathML
   子集规范化后，与 LaTeX 比较分式、上下标、根式、上下限、希腊字母和基本
   运算结构。结果写入 `evidence_ledger[].structure_check`，并汇总为
   `formula_audit.structure_checks/pass/fail/unknown`。
2. **unknown 不冒充 pass**：矩阵、分段函数、复杂 csymbol 等未覆盖构造返回
   `status=unknown`、`structure_verdict=unknown`，直接记为审计错误，
   `validate_result.py` 也拒绝 success 携带 structure_unknown/fail。
3. **强制 recheck**：可计算公式（有完整数值证据或源文数值 RHS）缺 recheck
   直接判错；未证明可计算的公式缺 recheck 时必须提供
   `availability_note`，保留 `computability=unknown`，不得视为已通过数值核验。

## 题面与边界

- 已读取 `p4all_full/challenge-7c37626c.json`：公开内容为元数据，确认 ID、
  标题“公式解析与数学推理”、公开状态；该文件没有完整 content。
- 已读取 `p3all/challenge-7c37626c.json` 的 `content` 与
  `p3all/challenge-7c37626c.md`：题面明确 C01/C03 有出版商 XML 和保留
  MathML 分式/上下标/来源 ID 的公式目录；C02 无公式表示/逐条预测/可复算
  数据，必须诚实 partial，不得反推或填 0。
- 运行时仍读取 `/input` 实际材料。包内示例均为 **EXAMPLE ONLY** 合成数据，
  不是官方案例答案、预制答案、平台分数或 native trace。

## 真实本地验证（2026-12-24）

环境：Windows、Python 3.14.2、纯标准库；测试命令均使用 `python -I -B`。

| 验证 | 真实结果 |
|---|---|
| 原包复制后基线 `run_example.py` | 原正向 + 5 负向通过（修复前基线） |
| 新包最终 `python -I -B scripts/run_example.py` | 正向 assemble/validate 通过，审计 0 错误；10 个负向全部 CAUGHT；18 个结构正负例全部符合预期；`ALL PASSED` |

10 个负向 fixture：花括号不平衡、变量定义 quote 虚构、复算数量级错、缺
`--formulas-source` 却 restored、假 source_id、**分式结构错**、**可计算公式
缺 recheck**、unsupported 结构必须 unknown、不可计算缺 recheck 且缺说明、
source_id 仅出现在 XML 正文/注释而不在 id 属性。

18 个结构例覆盖分式及交换分子分母、平方根及漏根号、索引根式及根指数错、
双上下标及上下标互换、上下限及上下限互换、单下标、单上标、希腊字母及
错字母、另一组简单分式正负例。正向玩具案例保留 1 restored + 1
not_available，因此状态为诚实 partial，而不是伪 success。

这些是合成回归结果，只证明本包脚本按预期运行，不证明固定官方案例准确率
提升，也不能替代平台真实对照评测。

## 包体与完整性

- 新增：`scripts/mathml_structure.py`、`SUBMISSION.md`。
- 修改：`scripts/formula_check.py`、`scripts/assemble_result.py`、
  `scripts/validate_result.py`、`scripts/run_example.py`、`SKILL.md`、
  `USAGE.md`、`resources/output_contract.json`、
  `examples/minimal/source-formulas.xml.txt`、`examples/minimal/README.md`、
  `GITHUB_URL.txt`。
- `GITHUB_URL.txt` 指向
  `https://github.com/Lanlan1415/bohr-product-weekly/tree/feature/december-push70-20261224/p107-formula-push70-v1`。
- 测试临时文件由 `TemporaryDirectory` 管理；交付前清理 `__pycache__`、
  `.pyc`、`.jsonl` 等缓存。包体限制由 `playground/audit_skill_package.py`
  实际审计。

## 剩余风险

- 结构核对是受控子集，不是通用 TeX/MathML 解释器；未覆盖构造一律
  unknown，需人工复核或保守标注，不能为了通过而删结构。
- 可计算性采用保守证据规则；未发现数值证据只表示 unknown，不证明科学上
  不可计算，也不免除完整数值核验。
- 本次未访问隐藏案例、未读取凭据、未执行平台提交、git commit 或 git push。
  `GITHUB_URL.txt` 是候选目录地址，分支发布与匿名可访问性不由本地测试证明。
