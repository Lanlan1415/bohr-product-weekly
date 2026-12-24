# examples/minimal

玩具出版商 XML + source-formulas.xml.txt（EQ-3/EQ-4）+ 2 条公式：1 条 restored
（完整变量表+复算链）+ 1 条 not_available（真实缺失分支）。
一键自检（包根或任意目录）：

```bash
python3 -I ../../scripts/run_example.py
```

证明（EXAMPLE ONLY）：正向全链绿（审计 0 错误，restored 公式通过真实 MathML
结构核对、变量逐字回锚、复算在容差内；not_available 诚实走 uncertainty，
status=partial）。10 个负向全部 CAUGHT——括号不平衡、变量定义 quote 虚构、
复算数量级错误、无 --formulas-source 时声明 restored、假 source_id、分式
结构错、可计算公式缺 recheck、unsupported 结构 unknown、不可计算缺说明、
纯文本伪装 source_id；另有 18 个分式/根式/上下标/上下限/希腊字母正负结构例。
这些均是合成测试，不是官方案例结果、平台分数或 native trace。
