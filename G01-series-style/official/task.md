# 科研绘图｜G01 系列图的素材与风格统一

G01｜系列图的素材与风格统一
1. 题目介绍
在一篇论文或一套研究汇报中，往往包含多张科研插图。不同图稿中的同类对象，可能画法不同、配色不统一、字体也不一致；新增或替换其中一张图时，又得重新调整视觉细节，很难让整套图保持统一。
本题要求参赛者设计并提交一个可复用的 Skill，用来指导 AI 调用生图模型完成系列图的素材复用与风格统一。参赛者需要把如何使用给定的素材和参考样式、如何统一对象画法、图标、配色和字体，整理成 AI 能够遵循的步骤和规则。新增或替换图稿时，AI 也应能按照这个 Skill，继续沿用已经确认的素材和样式规则。
提交后，平台会让 AI 读取这个 Skill，调用生图模型处理不同测试案例，并根据实际生成的系列图进行评测：各图的风格是否一致，原有科学内容是否准确保留，以及素材对应关系和样式配置能否继续复用。
2. 评分维度概要
指定对象和素材是否用对：
 案例指定的对象、可用素材及数量等要求是否在图稿中准确落实。
系列图的画法、配色和字体是否统一：
 同一系列图稿之间的对象画法、图标、配色及字体等视觉规则是否保持统一。
需要保留的内容是否完整准确：
 原有科学内容以及案例指定需要保留的部分是否完整维持、未被篡改。
图稿和配置是否符合交付要求：
 运行生成的实际图稿及相关配置是否符合案例交付要求。
3. 参赛提交与平台测试
1. 选手需要提交什么
提交可复用的 Skill，入口为 SKILL.md（包含有效的 name、description YAML frontmatter）。
如 Skill 实际依赖脚本、配置、规则或其他文本资源，请一并放入包中。
提供足以说明如何调用、输入输出和适用限制的说明文档。
说明：
 正式参赛时，选手只需提交 Skill 包，不需要提前制作测试案例的结果文件。
2. 平台怎样测试这个 Skill
平台会提供本题的测试材料，让 AI 读取选手提交的 Skill，按照其中的步骤调用生图模型完成任务。测试时，AI 需要生成以下结果：
风格统一处理后的系列图稿。
可继续复用的素材对应关系和样式配置（不限定固定文件格式，以案例要求及实际可复用为准）。
符合平台统一约定的 result.json。
这些文件由 AI 在平台测试时生成，用于判断 Skill 是否有效。选手不需要另外提交这些材料。
4. Harbor 技术提交约定
平台采用统一的 Harbor 运行与提交机制，具体技术约定如下：
项目
统一技术约定
执行框架
官方 DeepSeek Harness
提交入口
/app/submission/SKILL.md
实际 Skill 挂载位置
/skills/weekly-skill
运行时输入
/input/case.json 和 task.md
工作目录
/app/work
实际结果目录
/app/output
结果元数据文件
/app/output/result.json：包含 case_id，并满足本案例 output_contract 规定的全部输出字段
运行环境资源
以运行环境中的 environment/resources.yaml 为准
Skill 文本资源限制
最多 50 个 UTF-8 文本文件，单文件不超过 500 KB，总计不超过 2 MB，不含符号链接（运行产生的图像等产物可以是二进制文件，不受此文本资源限制）
参考执行预算
64 次模型请求、900 秒、单次响应含推理不超过 16384 tokens
真实性要求
结果应如实说明运行状态、来源和限制，不捏造科学数据或未完成的软件检查
5. 输入材料与任务范围
输入材料：
 一组已有或待增补的图稿、对象说明、可用素材、参考图或明确的样式要求（由 /input/case.json 和 task.md 组织提供）。
已给定信息：
 图稿中各对象的科学含义、需使用的素材以及参考视觉要求均由输入明确给出。
支持的变化范围：
 在组织方提供的测试案例中，系列图的图稿数量、待增补或替换的图稿内容、指定对象数量及参考样式规则会随案例变化。
能力边界：
 本题重点考察系列图的一致性保持与规则复用，不要求 Skill 自行创造科学内容，也不将“顶刊风格”或“去 AI 味”作为唯一评判标准。


## GitHub 公开作品链接（5 分）

提交本题作品的 GitHub 公开链接。评审无需登录即可打开链接并找到本次提交的作品，得 5 分。缺交或经核实链接无效，本项得 0 分，其他评分项按原规则计分。

请在提交材料中填写作品所在的 GitHub 仓库、目录或文件链接。如一个仓库包含多个作品，请直接链接到本题作品所在位置，或在链接旁注明目录或文件名。提交前请用未登录 GitHub 的浏览器窗口打开一次，确认能看到作品。

请在提交目录根路径放置 `GITHUB_URL.txt`，第一行写 GitHub 链接。如需指定作品文件，可在第二行写本次提交目录中的相对文件路径。

## Task goals, constraints and completion criteria (English summary)

### Goal
Design and submit a reusable Skill that guides an AI agent to reuse figure assets and unify the visual style across a series of related scientific figures (consistent object rendering, icons, colors and fonts), while newly added or replaced figures continue to follow the confirmed asset and style rules.

### Constraint
The platform runs the Skill against provided test cases; the agent must preserve the original scientific content, layout orientation and node counts of each figure, honor the given asset-mapping and style rules, and deliver actually generated figure files plus a reusable style configuration instead of suggestions only.

### Completion
For each test case the agent must produce the unified figure files (editable SVG plus PNG preview where required), a reusable asset-to-stage mapping and style configuration, and a result.json that satisfies the output_contract defined in the case input, with all mandatory output fields present.
