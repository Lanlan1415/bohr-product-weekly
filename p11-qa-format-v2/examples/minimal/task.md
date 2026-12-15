# 示例任务（EXAMPLE ONLY — 非正式案例结果）

回答 case.json 中三个问题，要求：

1. 逐题作答，覆盖问题及其子问。
2. 每条论断绑定证据：`paragraph_id` + 从该段**逐字**复制的 `quote`。
3. `kind` 诚实区分 reported（原文报告）/ inferred（推断，须注明依据段）。
4. 数值、单位、条件原样保留；材料未报告的如实说明。

运行：

```bash
python3 -I ../scripts/assemble_result.py --case case.json --input-root . \
  --answers answers.json --work ./work --output ./result.json
python3 -I ../scripts/quote_audit.py --case case.json --result ./result.json
python3 -I ../scripts/validate_result.py ./result.json \
  --contract ../resources/output_contract.json --case case.json
```
