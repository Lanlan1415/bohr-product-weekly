# 学术格式与模板适配：opt-v1 提交说明

## 作品与调用

本包以 `p3work/stage/p12b-format-template` 最佳稳定包为唯一复制基线。主入口和输入输出契约不变：

```bash
python -I scripts/formatfit.py --spec /app/work/format-spec.json \
  --case /input/case.json --input-root /input --out /app/output
```

运行时仅需 Python 3.9+ 标准库，无网络、安装或个人路径依赖。主结果仍为
`/app/output/result.json`，保留 `case_id`、全部 `output_contract` 字段、状态、来源、限制和变更记录。
退出码继续为 `clean=0`、`review=3`、`blocked=4`、`undetermined=5`。

## 最小增量及证据边界

现有包已实现 DOCX/TeX 模板识别、样式应用、目录/页码域检测和九类单元数量守恒。因此本次不重做这些
功能，只新增独立证据探针 `scripts/template_probe.py`，补两个可复现缺口：

1. 对真实 DOCX/TeX 模板逐项记录页边距、字体、标题样式、目录、页码、导出格式的
   observed/status/evidence；缺项如实标为 unverified 或 fail，不把声明当实测。
2. 对转换前后 DOCX 的正文和图表、表格、公式、脚注、批注、修订、域、分节、嵌入对象九类单元
   比较数量及 OOXML 身份。可检出“数量不变但表格内容被替换”的旧盲点；页边距等预期格式变化
   单独实测，不误报为分节损坏。

探针不接入主判定、不改规则、退出码或 `result.json` 契约，也不声称视觉检查、真实字体嵌入、
分页或 TeX 编译成功。TeX 最终导出格式保持 unverified。合成模板烟测全部标注 EXAMPLE ONLY。

## 最小调用示例

包内 `examples/bench_template_probe.py` 生成临时合成 DOCX/TeX 文件并自动清理：

```bash
python -I examples/bench_template_probe.py
python -I scripts/template_probe.py --template /path/template.docx \
  --before /path/before.docx --after /path/after.docx --out /path/evidence.json
```

示例不读取官方案例或隐藏案例，不是预计算答案。`required=null` 表示探针只测量、不声明合规。

## 本次真实本地验证

2026-12-21 在新包目录实际运行：

| 验证 | 真实结果 |
|---|---|
| `scripts/bench_formatfit.py` | 15/15 通过 |
| `scripts/bench_format.py` | 44/44 通过 |
| `scripts/bench_writing.py` | 20/20 通过 |
| `examples/bench_template_probe.py` | 9/9 通过，EXAMPLE ONLY |
| `examples/run_minimal.py` | clean；15 项应用；正文相同；缺契约字段为 null；视觉检查未执行 |

现有 79 项回归和新增 9 项烟测全部通过。新包 20 个 UTF-8 文本文件、273,813 字节，最大单文件
65,473 字节；无缓存、`.pyc` 或符号链接，符合最多 50 文件、单文件 500KB、总量 2MB 的限制。
主运行文件 `formatfit.py`、`writing.py`、`guard.py`、`redline.py`、`writeaudit.py` 及三个旧 bench
均与基线字节一致；仅新增探针、合成烟测及说明，并更新 `SKILL.md` 使用说明。

## 风险与待办

- 身份守恒是必要条件，不证明科学语义、参考文献样式或视觉保真；复杂 DOCX 关系仍需渲染复核。
- 探针的 TOC/PAGE 结论只是域指令存在性；不会刷新目录、页码或嵌入字体。
- 12 月最佳 61、公开 leaderboard 61.6667 是用户提供背景，不是本次测试得分；未伪造或预测平台分数。
- `GITHUB_URL.txt` 使用同仓库候选目录链接；该目录尚未发布或匿名验证，正式分享前须由主智能体发布并确认公开可访问。
- 未访问隐藏案例、未预计算官方案例答案、未提交平台、未执行 Git、未修改原包。
