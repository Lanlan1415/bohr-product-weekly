# formula-triple-audit — usage（reading-07｜公式解析与数学推理）

## What it does
公式还原（XML parser 精确 source_id + MathML/LaTeX 规范化结构核对）+ 变量表
（每个符号绑定原文定义 quote 与单位，provenance 三档区分）+ 代入复算（源文
数值代入，脚本 AST 白名单复算比对）。结构无法可靠判定时输出 unknown 并阻断
success；可计算公式缺 recheck 是错误，不可计算须 availability_note。
交付：/app/output/result.json（formulas + evidence_ledger + formula_audit + 信封）。

## Commands (eval sandbox; $SKILL = install root)
```bash
# 1 读边界；确认 artifacts 是否存在（缺失 = 真实缺失分支）
cat /input/case.json && ls /input/artifacts/ 2>/dev/null
# PDF 材料先转文本：
python3 -I $SKILL/scripts/extract_text.py --input <材料> --out /app/work/paper.txt
# 2 你只写 /app/work/formulas.json（schema 见 SKILL.md；quote 一律复制原文切片）
# 3 三链审计并修复到全绿
python3 -I $SKILL/scripts/formula_check.py --formulas /app/work/formulas.json \
  --source /app/work/paper.txt --source /input/artifacts/publisher-source.xml \
  --formulas-source /input/artifacts/source-formulas.xml \
  --json /app/work/formula_check.json
# 4 组装（嵌入审计 + 坐标 + 契约镜像）
python3 -I $SKILL/scripts/assemble_result.py --case /input/case.json \
  --input-root /input --formulas /app/work/formulas.json \
  --source /app/work/paper.txt --source /input/artifacts/publisher-source.xml \
  --formulas-source /input/artifacts/source-formulas.xml \
  --work /app/work --output /app/output/result.json
# 5 出厂许可
python3 -I $SKILL/scripts/validate_result.py /app/output/result.json \
  --contract $SKILL/resources/output_contract.json --case /input/case.json
```

## Exit codes
| script | 0 | 1 | 2 |
|-|-|-|-|
| extract_text.py | text written | no text layer/检出错误 | usage |
| formula_check.py | 全绿（警告允许） | errors listed | usage/源缺失 |
| assemble_result.py | result.json written | — | case/args unreadable |
| validate_result.py | ok | violations | inputs unreadable |
| run_example.py | EXAMPLE ONLY: 全链 + 10 负向 + 18 结构例全绿 | failure | — |

## Assumptions and limits
- quote ≤80 字符，exact/ws 通过；nfc（全角/半角）=警告须返工。
- latex 符号识别剥除 \text{}/\mathrm{} 等说明词与 ≥2 字母下标标签——词形
  下标请写成 \mathrm{max} 形态。
- recheck.expr 仅允许四则/幂/括号与 values 中的名字（AST 白名单）；
  tolerance 默认 1e-6，禁改大掩盖数量级错误。可计算公式缺 recheck 直接
  判错；不可计算时须 availability_note，computability=unknown 不等于通过。
- 结构核对覆盖 Presentation MathML 与小型 OpenMath/Content-MathML 子集：
  分式、平方根/索引根式、上下标、上下限、希腊字母与基本运算。矩阵、
  分段函数、复杂 csymbol 等未覆盖构造为 unknown 硬错误，禁止冒充 pass。
- source_id 只匹配 formula 节点的 id 属性；注释或正文出现同名字符串无效。
- --formulas-source 缺失 = C02 型真实缺失分支：restored 一律硬错误；
  not_available + availability_note 是合法交付。
- 无网络、纯标准库、Python ≥ 3.8。

## Self-check
`python3 -I -B $SKILL/scripts/run_example.py`
结果为 EXAMPLE ONLY 合成回归，不是平台成绩或官方案例答案。
