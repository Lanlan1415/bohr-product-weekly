# common-field-comparison-matrix — usage

## What it does
把多篇论文落成统一 schema 对照矩阵（cells × conflicts），每格逐字回锚、口径
随值、冲突必归因。Deliverable: /app/output/result.json。

## Commands (eval sandbox; $SKILL = install root)
```bash
# PDF 语料先转文本（一篇一文件；txt/md 直接给 matrix_check 也能吃）
python3 -I $SKILL/scripts/extract_text.py --input <材料> --out /app/work/<doc_id>.txt
# 你只写 /app/work/matrix.json（schema 如下）
python3 -I $SKILL/scripts/matrix_check.py --matrix /app/work/matrix.json \
  --sources /app/work /input --json /app/work/matrix_audit.json
python3 -I $SKILL/scripts/assemble_result.py --case /input/case.json \
  --input-root /input --sources /app/work /input \
  --matrix /app/work/matrix.json --work /app/work --output /app/output/result.json
python3 -I $SKILL/scripts/validate_result.py /app/output/result.json \
  --contract $SKILL/resources/output_contract.json --case /input/case.json
# quote 打不中原文？最近似位置建议：
python3 -I $SKILL/scripts/note_check.py --source /app/work/<doc_id>.txt \
  --cards /app/work/matrix.json --out /app/work/nc.json
```

## matrix.json schema
```json
{"documents": [{"doc_id": "D1", "title": "...", "source_file": "D1.txt"}],
 "field_defs": [{"field_id": "f", "definition": "统一定义", "value_rule": "取值规则"}],
 "cells": [{"cell_id": "C1", "doc_id": "D1", "field_id": "f",
   "status": "reported|not_reported", "value": "...",
   "value_quote": "逐字≤80", "paragraph_id": "p2",
   "unit": "mg/L", "metric": "...", "dataset_ref": "...",
   "conditions": [{"text": "...", "quote": "逐字≤80"}],
   "comparable": true, "comparability_note": "", "search_note": ""}],
 "conflicts": [{"conflict_id": "X1", "field_id": "f",
   "cell_ids": ["C1","C2"], "doc_ids": ["D1","D2"],
   "direction": "consistent|partial|conflict",
   "attribution": "sample|method|condition|metric|dataset|unknown",
   "attribution_quotes": [{"doc_id": "D1", "quote": "逐字≤80"}],
   "explanation": "..."}]}
```
网格必须 field_defs × documents 全覆盖：没报告的 (doc, field) 也要有
not_reported 格 + search_note。同一 field 出现不同取值必须有覆盖这些格子的
conflict|partial 条目（attribution + explanation + 两侧 quote）。

## Exit codes
| script | 0 | 1 | 2 |
|-|-|-|-|
| extract_text.py | text written | no text layer | usage |
| matrix_check.py | 全绿 | 错误列表 | 输入不可读 |
| assemble_result.py | result.json written | — | case/args unreadable |
| validate_result.py | ok | violations | inputs unreadable |
| run_example.py | all green incl. 3 negatives | failure | — |

## Assumptions and limits
- quote ≤80 字符，exact/ws 通过（nfc 弱通过须返工）；每格绑定单一 doc 的源文本。
- 归一值比较：纯数字按数值、其余按折叠空白小写串；条件差异靠 comparable 字段
  与 conflict 条目表达，脚本不做科学裁决。
- 不联网、纯标准库、Python ≥ 3.8。真实论文/目标值/隐藏答案只在评测期出现。

## Self-check
`python3 -I $SKILL/scripts/run_example.py`
