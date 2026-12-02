# 学术样式令牌建议值（无明确样式要求时的默认令牌库）

## palette（角色键 → hex，全系列唯一允许色）
- primary: "#2e74b5"（主对象/结构）
- secondary: "#ed7d31"（次级对象/对照）
- neutral: "#d5f5e3"（背景块/面板）
- alert: "#c0392b"（抑制/警示）
- ink: "#555555"（描边/标注文字）
- text: "#222222"（正文文字）
- muted: "#7f8c8d"（脚注/来源）

## font
- family: "Helvetica,Arial,sans-serif"（无衬线，跨平台）
- size_label: 14（对象标签）  - size_annotation: 12（关系标注/脚注）

## stroke
- width: 1.5  - color: ink  - relation_color: ink

## icons（按对象类映射 shape/fill）
- 受体/酶/大分子: round + primary
- 产物/小分子: rect + neutral
- 复合物: round + secondary

## 冲突规则
- 案例明确样式 > 参考图取色（从参考 SVG 提取并登记为令牌）> 本默认
- 参考图取色时逐个登记进 palette 并给角色键，禁止直接写 hex 进 figures.json
