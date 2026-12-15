# claim-verdict-auditor — usage（reading-06｜文献证据溯源与事实核验）

## What it does
把 claims-to-verify.json 的论断拆成可独立核验的子判断，逐条给四级
verdict 并绑定逐字 quote；机检 quote 逐字命中 + 立场词一致 + 拆解覆盖。
交付：/app/output/result.json（claims + evidence_ledger + verdict_audit + 信封）。

## Commands (eval sandbox; $SKILL = install root)
```bash
# 1 读边界（PDF 材料先转文本）
python3 -I $SKILL/scripts/extract_text.py --input <材料> --out /app/work/<id>.txt
# 2 你只写 /app/work/claims.json（schema 见 SKILL.md；quote 一律复制原文切片）
# 3 审计并修复到全绿
python3 -I $SKILL/scripts/verdict_check.py --input /input/claims-to-verify.json \
  --claims /app/work/claims.json \
  --source S1=/app/work/a.txt --source S2=/app/work/b.txt \
  --json /app/work/verdict_check.json
# 4 组装（嵌入审计 + 坐标 + 契约镜像）
python3 -I $SKILL/scripts/assemble_result.py --case /input/case.json \
  --input-root /input --claims /app/work/claims.json \
  --input-claims /input/claims-to-verify.json \
  --source S1=/app/work/a.txt --source S2=/app/work/b.txt \
  --work /app/work --output /app/output/result.json
# 5 出厂许可
python3 -I $SKILL/scripts/validate_result.py /app/output/result.json \
  --contract $SKILL/resources/output_contract.json --case /input/case.json
```

## Exit codes
| script | 0 | 1 | 2 |
|-|-|-|-|
| extract_text.py | text written | no text layer/检出错误 | usage |
| verdict_check.py | 全绿（警告允许） | errors listed | usage/源缺失 |
| assemble_result.py | result.json written | — | case/args unreadable |
| validate_result.py | ok | violations | inputs unreadable |
| run_example.py | all green incl. 6 negatives | failure | — |

## Assumptions and limits
- quote ≤80 字符，exact/ws 通过；nfc（全角/半角）=警告须返工。
- 立场词表（en+zh）内置于 verdict_check.py：否定标记（did not/无显著/并未…）、
  部分标记（in part/部分/仅在…）、复合标记（and/but/because/than/相比…）。
- 单源案例只给一个 --source 也要带 ID（--source S1=...）。
- verdict 别名自动归一（supports→supported 等），报告与 result 一律用题面词表。
- 无网络、纯标准库、Python ≥ 3.8。

## Self-check
`python3 -I $SKILL/scripts/run_example.py`
