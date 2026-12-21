---
name: latex-build-doctor
description: LaTeX 编译错误定位与修复技能。在指定模板与 TeX 发行版下把不能编译的 .tex 工程修到按协议轮次编译收敛：解析全部错误（不停在第一条）、按根因优先级修复、aux 标签哈希判定引用收敛、生成可复现构建记录。无 TeX 环境时走同等级静态检查路径交付。适用于编译报错、交叉引用/文献未解析、表格列数错误、中文/Unicode 报错、模板类缺失等场景；产物为可继续编辑的 main.tex、result.json、错误定位表与复现记录。
version: 2026.12-dec-fill-v1
license: MIT
---

# latex-build-doctor — 稳定编译修复工作流（2026-12 回补版）

> 本版以 11 月历史最佳 61 分前的 `build_loop.py` 与 pre-rebuild 执行手册为基线，
> 保留原编译协议、错误定位、源码交付和诚实降级；只加入 `texcase.py` 作为可选的统一入口。
> 未预计算任何官方案例，也未宣称本地测试等于平台分数。

本 Skill 解决题面四个问题：**编译得通 / 改得对 / 交得可用 / 复现得了**。
核心武器是 `scripts/` 下五个纯标准库 Python 脚本（探测、轮次编译、日志解析、静态检查、复现记录），本文件规定**何时调用、按什么顺序、判读哪个字段、如何落盘**。所有命令统一用 `python -I`（隔离模式，防目录内 planted 模块劫持）。

运行时硬约束（DeepSeek Harness）：**64 请求 / 900 秒 / 单响应 16384 token（含推理）**。跑不完 = 0 分，因此本文件的第一性原则是：**预算先于完美，先落盘再优化**。

---

## 推荐统一入口：`texcase.py`（先落盘，再真实编译）

真实工程复制到 `/app/work/build` 并完成定点编辑后，用统一入口执行静态检查、编译、
全量日志解析、契约镜像、源码交付和真实预览。它不会根据案例标签生成内容：

```bash
S=/skills/weekly-skill/scripts
python -I -B "$S/texcase.py" --case /input/case.json \
  --project /app/work/build --main main.tex --out /app/output \
  --changes /app/work/changes.json --engine auto --max-rounds 6 --time-budget 180
```

退出码：0=本轮真实编译严格收敛；3=partial（包括显式静态模式/无 TeX）；
4=源码或编译错误；5=结构化拒绝。所有路径都尽量写出 `result.json`。
`compilation_attempted`、`pdf_generated`、`build.converged` 是三个独立事实。
`--static-only` 只用于明确要求静态证据时；不解析旧 `.log`，不复制旧 PDF。
无 TeX 时同样输出可编辑源码、契约字段、静态报告和限制，不声称编译成功。

**失败恢复**：重新运行同一命令即可；脚本清理已知旧产物，不碰无关文件。
本轮开始会删除构建目录旧 `main.pdf`，避免旧 PDF 冒充新产物；编译目录中的源码在
运行期间不得被另一个进程修改。失败时读 `build_report.json`、`round_logs/` 和
`log_report.json`，修复磁盘上的 `.tex/.bib` 后再运行，成功只能来自修复后的那次运行。

**产物**：`result.json`、`main.tex`、`src/`（可编辑依赖）、`build_report.json`、
`environment.json`、`static_report.json`、`log_report.json`、`repro_record.json`、
实际生成的 `main.pdf` 和 `preview/*.png`。所有 `output_contract` 顶层字段逐字保留；
嵌套对象保留键，未知值置 null/[] 并写入 limits，绝不填造数字或官方案例答案。

---

## 0. 预算纪律（每个案例的时间分配表）

单一案例的可用预算按 280 秒规划（900 秒 ÷ 3 案例；若平台按案例独立计时，则单案例上限仍按 280s 规划、结余滚入下一案例）。**每完成一个阶段立即落盘**，任何时刻被打断，`/app/output` 里都必须已有可评分的完整交付。

| 阶段 | 预算 | 累计 | 超时动作 |
|--|--|--|--|--|
| A 读取输入与环境探测 | ≤30s | 30s | case.json 只读关键字段；探测超时 20s 上限直接砍掉 |
| B 静态预检 + 首轮编译 | ≤60s | 90s | 首轮编译超时即记录 timed_out，转错误表路径 |
| C 修复循环（≤3 轮修复迭代） | ≤120s | 210s | 达到修复轮次上限即停止，进收尾 |
| D 复验编译 + 复现记录 + 收尾断言 | ≤60s | 270s | 砍 preview，保 result.json |
| 机动缓冲 | 10s | 280s | — |

模型请求预算：每案例 ≤ 15 个请求（读输入 1、探测判读 1、静态判读 1、每修复轮 2、收尾 3），三案例合计 ≤ 45，留 19 给平台开销与重试。单次响应输出控制在 6K token 以内：**读脚本 JSON 输出时只摘 summary/categories 字段**，不要把整份 JSON 复述进上下文。

**立即落盘协议（每阶段结束执行，不可跳过）：**
1. `result.json` 一旦有 case_id 就先写骨架（status=running），之后每阶段重写一次；
2. 修复版 main.tex 每改一处**先写盘再编译**——编译验证的是磁盘上的文件，不是脑中的版本；
3. 中间产物（detect.json / static.json / build_report.json / parse.json / repro.json）全部落 `/app/work/`，最终拷贝/汇总进 `/app/output`；
4. 任何时刻剩余预算 < 60s 且 status != success：立刻执行第 8 节收尾断言，交付 partial。

---

## 1. 环境探测（双路径，先探测后分支）

```bash
cd /app/work && python -I /skills/weekly-skill/scripts/detect_tex.py --out detect.json
```

输出 JSON 关键字段：`status`（"ok"|"no_tex"）、`engines_available`、`recommended.command`、`tools.*.version`。exit 3 = 无引擎。**判读规则：**

- `status=ok` → **路径一（编译路径）**：按 `recommended` 走第 2-3 节。引擎选择优先级 latexmk > pdflatex > xelatex > lualatex > tectonic；但**源码含中文/大量非 ASCII 时直接 `--engine xelatex`**（见决策树 D5）。
- `status=no_tex` → **路径二（静态路径）**：跳到第 4 节。**静态路径是同等级完整交付，不是降级凑合**——同样产出修复版 main.tex + result.json + 问题定位表 + 修复依据，只是 `status` 诚实标注为 `cannot_determine`（编译态），并给出"他人在有 TeX 环境中的复现命令"。
- 探测本身失败（python 异常等）→ 视同 no_tex，记录探测失败原因，走静态路径。

无论哪条路径，**先跑一次静态预检**（编译路径也要跑——花 1 秒找到的括号不配对能省一轮 30 秒的编译）：

```bash
python -I /skills/weekly-skill/scripts/static_check.py --dir /app/work/src --out static.json
```

---

## 2. 编译轮次协议（含收敛判定与轮次预算）

```bash
python -I /skills/weekly-skill/scripts/build_loop.py main.tex \
  --dir /app/work/src --engine auto --max-rounds 6 \
  --time-budget 180 --report build_report.json \
  --make-preview /app/work/preview
```

**轮次结构**（build_loop.py 内置，不要手工替代）：
- latexmk 可用：`latexmk -pdf -interaction=nonstopmode -file-line-error` 为一轮，重复至收敛；
- 无 latexmk：pass1 → bibtex/biber（仅当 .aux 含 `\bibdata` 或存在 .bcf）→ pass2 → pass3 → 额外轮仅当标签还在变；
- tectonic：一次调用即一轮（内部自动多遍）。

**收敛判定（严格规则，三条件同时成立）**：
1. 最后两轮 exit_code = 0；
2. aux 树 `\newlabel` 集合的 MD5 哈希在最后两轮**完全一致**（`label_hashes[-1] == label_hashes[-2]`）；
3. 最后一份 log 无 "Rerun to get" / "Label(s) may have changed" 标记。

**判读 build_report.json 的字段**：`status`（success/partial/failed/time_budget_exceeded/cannot_determine）、`converged`（true/false/null=弱收敛）、`convergence_rule`（判据原文，必须抄进 result.json 作证据）、`passes[*].exit_code` 与 `aux_labels_hash`、`time_budget_exceeded`。

**轮次预算纪律**：
- 单次 build_loop 调用 `--time-budget` ≤ 180s；修复迭代之间累计编译时间纳入阶段 C 的 120s 预算；
- `--max-rounds 6` 是硬上限：引用不收敛时最多 6 轮，仍不收敛 → 修源码（通常是 label 打在浮动体之后或 bib 步没跑），而不是无脑加轮次；
- 连续 2 轮 exit_code != 0 → build_loop 自动停止，这是"当前修复无效"的信号，回来改修复策略而不是原地重跑；
- `time_budget_exceeded=true` 时**绝不**把 status 写成 success，诚实写 partial + 原因。

**每轮之后 diff aux（引用收敛的机器判定）**：`passes[]` 里相邻两轮 `aux_labels_hash` 相同 = 引用集合稳定，可以停；不同 = 还需再跑一轮。undefined reference 类问题先看这个哈希序列再决定动不动源码（见决策树 D2）。

---

## 3. 错误修复循环（修复决策树）

编译失败后：

```bash
python -I /skills/weekly-skill/scripts/parse_log.py /app/work/src/main.log --blg auto --out parse.json
```

parse.json 给出**全部**错误与警告的 `{file, line, message, category, fix_hint}` 分类定位表（13 类错误 + 9 类警告，与 `references/error-playbook.md` 一一对应）。判读时只看 `summary.categories` 和 errors 列表，然后按下面的**修复决策树**行动——不是按表平铺顺序修。

### 修复决策树（按此顺序走，每节点修完回根节点重新编译）

**D0 根因排序（总纲）**：emergency_stop / fatal 永远是前面错误的**症状**，不是病因。修复顺序 = errors 表里**按 log 出现顺序的第一条非 emergency_stop 错误**。症状类错误（emergency_stop、级联的 Undefined control sequence）在根因修掉后会自行消失，单独修它们是浪费时间且会改坏源码。

```
拿到 parse.json
├─ 错误表为空但 status=failed？→ 检查超时/引擎崩溃记录，重试一轮；仍失败→记 partial
├─ 第一条根因类别是？
│   ├─ missing_package / missing_class / missing_file  ──→ D1
│   ├─ undefined_reference / undefined_citation（警告类但需处置）──→ D2
│   ├─ table_column_mismatch                            ──→ D3
│   ├─ math_mode_error / unicode_error                  ──→ D4 / D5
│   ├─ environment_mismatch / runaway_argument          ──→ D6
│   └─ 其他                                              ──→ D7
└─ 每修一处：立即写盘 + 单点验证（见 D8），然后回根节点重新编译
```

**D1 缺文件三兄弟（最高优先级，多数 fatal 链的源头）**
- `missing_package`：先查拼写（fix_hint 会给出包名）；拼写对且题目明确允许时，才按环境文档安装（TeX Live `tlmgr install <pkg>`；MiKTeX 可显式 `--miktex-installer auto`）。默认不联网、不自动装包；装不了 → 找功能替代包，替代必须在 source_changes 里记录方案与局限。
- `missing_class`：模板类缺失，**.cls 及其 .def/.clo/.fd 伴生文件必须一起复制**到 main.tex 同目录，只装 cls 不够。在 /input 的材料目录里搜同名文件；材料里也没有 → 记录缺口，**不得静默换成 article 后仍称指定模板**；只有题目允许替代时才采用最近类并明确版式差异。
- `missing_file`：查 \input/\include/\includegraphics 路径、大小写（Linux 区分）、工作目录是否正确。材料里有但路径错 → 修路径；材料里没有 → 明确记 missing，不得凭空造文件。

**D2 引用/文献不解析（90% 是轮次问题，不是源码问题）**
按顺序排除，**先轮次后源码**：
1. 看 build_report：bib 步（bibtex/biber）跑了吗？`.blg` 里有没有 "I found no \bibdata"（= bib 步之前那轮编译被跳过了）？→ 重跑完整协议。
2. 轮次 ≥ 3 了吗？aux 标签哈希还在变吗？→ 哈希未稳定就再跑一轮（上限 6）。
3. 仍 undefined：**先 grep aux 文件确认该 key 是否存在**——aux 里有 `\newlabel{key}` 或 `\bibcite{key}` → 纯粹是轮次问题，继续跑；aux 里没有 → 回源码：\label 是否真的打在目标上（浮动体的 \label 必须在 \caption 之后）、\cite key 与 .bib 的 key 拼写是否一致（static_check.py 的 ref_undefined/cite_undefined 检查此时直接给出行号）。aux 标签稳定但 bibliography/BBL/TOC 仍变化时不得判定收敛，保留未收敛状态。
4. `multiply_defined_label`：直接改源码，重命名其一。

**D3 表格列数错误（数数，别猜）**
单元数 = 该行 `&` 数 + 1；`\multicolumn{n}{...}` 占 n 列。static_check.py 已内置此计数（table_column_mismatch 检查，multicolumn-aware），直接采纳其行号。修法二选一：改该行 & 数量，或改列规范；**以符合原文意图为准**——数据列不能删，优先扩列规范。修完对该表格局部验证（D8），不要整轮编译验证一个 &。

**D4 数学模式报错（真凶常在上一行）**
"Missing $ inserted" 报错行的**前一行**往往才是病灶：前一行缺闭合 $、或用了文本模式的命令、或空行打断了公式。修复前先读报错行 ±3 行。static_check 的 math_dollar_unbalanced / math_paren_unbalanced / math_bracket_unbalanced 检查会给出未闭合定界符的**起始行**，比 log 的报错行更接近根因——两者结合定位。

**D5 中文/Unicode 报错（优先换引擎，别硬声明）**
pdflatex 报 "Unicode character not set up" 且源码含中文 → **正解是 xelatex（或 lualatex）+ ctex/xeCJK**，用 `--engine xelatex` 重跑；不要堆 \DeclareUnicodeCharacter 逐个字符硬扛（中文有成千上万个字符，硬声明必失败）。仅当是非 ASCII 的零星符号（如 °、—）且必须留在 pdflatex 下时才用 \DeclareUnicodeCharacter。换引擎的动作要记进 repro_record 的 commands 里。

**D6 环境不配对（从内往外修）**
static_check 的栈匹配报告（env_mismatch / env_unclosed / env_extra_end）给出的就是**修复顺序**：先修最内层的未闭合环境，再逐层向外。改 \end{X} 之前先确认当前最内层环境名。runaway_argument（括号失控）同理：brace_unclosed 指出的第一个未闭合 `{` 行就是修的地方。

**D7 其他错误**
读 message + detail 里的 `l.<n>` 上下文片段，映射到 playbook 最接近类别。float_problem：把 \begin{figure} 移出盒子/minipage 到顶层，或加 \clearpage。font_problem：换已声明的字体族或装字体包，装不了则记录替换。3 轮修复迭代（阶段 C 的 120s）内修不完 → 停手，进收尾，error_table 摘要写进 status_notes。

**D8 单点验证（省时间的关键）**
小改动不做整轮编译验证：
- 单文件工程：改一处后用一次 `pdflatex -interaction=nonstopmode -file-line-error main.tex` 快速验证（不等 build_loop 全协议）；
- 疑问局部：构造最小复现片段（snippet.tex 只含改动处 + 必要导言），单独编译验证；
- 非编译类改动（改 \label、改 & 数）：用 static_check.py 单文件跑一次（秒级）确认无新问题。
局部验证通过后，再跑完整 build_loop 协议做收敛判定与复现记录。

**警告处置纪律**：overfull/underfull hbox 是排版警告不是错误——**只有题目明确要求修版式时才动**，否则原样记录不修（避免为消警告改坏内容）。记录格式：warnings 摘要进 result.json 的 warnings 字段，注明"记录未修复（非任务要求）"。

**每处改动必须记录**：`{file, line, before→after 摘要, category, 依据（log 行/静态检查行号）}`，最终汇成 result.json 的 `source_changes` 数组。改动与依据可逐条回溯 = 可核验性 5 分。

---

## 4. 无 TeX 静态路径（同等级完整交付）

`detect_tex.json` 为 no_tex 时走此路径。**交付物与编译路径同构**，缺的只是"已编译验证"这一环，用静态证据补位：

1. **静态全检**：`static_check.py --dir <src目录> --out static.json`。它覆盖：环境配对（栈匹配）、括号平衡、数学定界符配对、\ref↔\label、\cite↔\bibitem/.bib、表格列数（multicolumn-aware）、编码与 CJK 声明、\documentclass 存在性。issues 按 `{file, line, check, severity, message, fix_hint}` 结构输出。
2. **按第 3 节决策树修复**：静态 issues 的 check 名与错误类别映射关系——`env_*`/`brace_*`→D6，`math_*`→D4，`ref_undefined`/`cite_undefined`/`label_duplicate`→D2（跳过轮次排查，直接源码层），`table_column_mismatch`→D3，`non_ascii`/`encoding_suspect`→D5，`bib_file_missing`→D1。每修一处重跑 static_check 直到无 severity=error。
3. **编译态诚实标注**：result.json 中 `compile.status = "cannot_determine"`，附 detect.json 证据（无引擎 + install_hints）。**绝不声称编译通过、绝不伪造 PDF**。
4. **给出一键复现命令**：基于源码特征推荐命令（含中文 → `latexmk -xelatex`；否则 `latexmk -pdf`）+ 完整轮次说明，写入 result.json 的 `reproduce_instructions`，让有 TeX 的他人按记录复现。
5. **无 log 时的复现记录**：`repro_record.py --main main.tex`（无 --log/--rounds 时 packages/fonts 诚实记 null + note），inputs 哈希仍然完整——源码级可复现性不打折。

---

## 5. 产物路径（写死，禁止漂移）

```
/app/output/
├── result.json          # 必含 case_id + output_contract 全字段镜像
├── main.tex             # 可继续编辑主源码
├── src/                 # .bib/.cls/.sty/图片等配套源码（推荐统一入口）
├── build_report.json    # 真实编译轮次、退出码、标签哈希、预算与停止原因
├── environment.json     # 真实工具探测，未启用联网安装
├── static_report.json   # 源文件级问题定位
├── log_report.json      # 最后一轮真实日志的全量分类定位
├── repro_record.json    # 工具/宏包/字体/命令/输入与 PDF 哈希
├── error_table.json     # parse.json 的 errors+warnings（手工路径）
├── main.pdf             # 仅本轮实际生成时交付
├── preview/*.png        # 真实 PDF 栅格化（有工具时）
└── round_logs/          # 每轮真实日志快照
```

工作区 `/app/work/` 存放探测/中间 JSON 与被修复的源码副本；最终成品**拷贝**进 /app/output。材料原文放 `/app/work/src_orig/`，修复版放 `/app/work/src/`，两者共存以便 diff 出 source_changes。

result.json 顶层结构（output_contract 四形态镜像——同一事实在四个层级都可核验）：

```json
{
  "case_id": "<从 /input/case.json 原样读取，禁止编造>",
  "status": "success | partial | failed | cannot_determine",
  "main_output": {"path": "/app/output/main.tex", "description": "修复后可编译主文件"},
  "compile": {"engine": "...", "rounds": 3, "converged": true,
              "convergence_rule": "<build_report 原文>", "pdf": "build/main.pdf 或 null"},
  "error_table": {"errors": [...], "warnings": [...], "categories": {...}},
  "source_changes": [{"file": "...", "line": 12, "change": "...", "category": "...",
                      "evidence": "log line / static check"}],
  "repro_record": "<repro.json 内容嵌入>",
  "uncertainty": ["未确认项逐条列出：材料缺口/替代方案局限/未修复警告"],
  "honesty_notes": {"preview_is_real": true, "no_fabricated_results": true}
}
```

---

## 6. 收尾断言（交付前逐条自检，任何一条不过 = 修完再交）

1. **case_id 断言**：result.json 的 case_id 与 /input/case.json 完全一致。
2. **四问覆盖断言**：编译得通（compile 字段有真实轮次数据或诚实 cannot_determine）；改得对（source_changes 每条有 evidence）；交得可用（/app/output/main.tex 是完整可编辑源码，含 \documentclass）；复现得了（repro.json 有命令序列、工具版本、输入哈希；无 TeX 路径有 reproduce_instructions）。
3. **诚实性断言**：status 与实际证据一致——converged=false 时不写 success；time_budget_exceeded 时不写 success；静态路径不声称编译通过；**不伪造 benchmark 数据、不虚构软件状态**。
4. **PREVIEW 真实性断言**：若 result.json 或说明中提到 preview，则 build/preview/ 下必须存在 build_loop `--make-preview` **实际生成**的 PNG 文件；make_preview 返回 `method: null`（无 pdftoppm/magick/ghostscript/mutool）时，**交付 PDF 本体并在 uncertainty 里注明"无栅格化工具，预览不可用"**——绝不放占位图、绝不引用不存在的 PNG。preview 文件数 ≤ 3 页（110dpi），方法名记录在案。
5. **改动可回溯断言**：source_changes 的每条 line/category 在 error_table 或 static_report 中能找到对应条目（抽查 3 条）。
6. **预算断言**：本次案例累计耗时 < 280s、请求数 < 15；若曾触发第 0 节的超时动作，相应降级已执行且 status_notes 有记录。

---

## 7. 异常降级表

| 异常 | 现象 | 处置 | result.json 落点 |
|--|--|--|--|
| 无 TeX 引擎 | detect exit 3 | 第 4 节静态路径，同构交付 | compile.status=cannot_determine + install_hints |
| Python 缺失/版本过低 | 脚本无法运行 | 按本文件决策树手工执行等效逻辑（读 log 分类、数 &、配环境栈），过程照记 | uncertainty 注明"脚本不可用，人工判读" |
| 编译超时 | build_report timed_out=true | 停该轮；若已有部分 PDF 交付 partial；排查是否缺字体循环等待 | status=partial, time_budget_exceeded=true |
| 缺宏包装不上 | tlmgr/miktex 失败 | 默认不联网；题目允许时才显式安装或采用替代包 | source_changes 记替代 + uncertainty 记局限 |
| 模板类缺失 | missing_class 且材料无 cls | 登记缺失文件与影响；不得静默换标准类并声称模板合规 | uncertainty 逐项列出待人工确认 |
| 权限不足 | /app/output 写失败 | 先写 /app/work，重试 output；仍失败则最后手段写当前目录并显式记录路径 | honesty_notes 记实际落盘路径 |
| 输入材料缺失/无法判读 | case.json 或源码缺 | 明确说明缺失项，不补造 | uncertainty + status 不高于 partial |
| 报错级联误导 | 修一条冒三条新错 | 回 D0：新错多为级联症状，先重跑 parse_log 看根因顺序再动手 | — |
| 3 轮修复仍失败 | 迭代上限 | 停手收尾，错误表 + 已完成改动照交 | status=partial, error_table 完整 |
| preview 工具全缺 | make_preview method=null | 交 PDF 本体，注记 | uncertainty（见第 6 节断言 4） |

---

## 8. 脚本接口速查（参数与关键字段）

| 脚本 | 调用 | 关键输出字段 | exit code |
|--|--|--|--|
| detect_tex.py | `--out F [--timeout 20]` | status / engines_available / recommended.command | 0 有引擎；3 无 |
| build_loop.py | `MAIN.tex --dir D --engine E --max-rounds 6 --time-budget S --report F --make-preview D2 [--miktex-installer auto]` | status / converged / convergence_rule / passes[].aux_labels_hash / time_budget_exceeded | 0 有 PDF；1 无；2 无引擎 |
| parse_log.py | `LOG [--blg auto] --out F` | errors[] / warnings[]（file,line,category,fix_hint）/ summary.categories / rerun_needed | 0；3 log 缺 |
| static_check.py | `FILE... 或 --dir D [--out F] [--fail-on-error]` | issues[]（check,severity,fix_hint）/ summary.by_severity | 0；3 无输入 |
| repro_record.py | `--main M --log L [--rounds R] [--workdir W] --output F` | tool/packages/fonts/commands/inputs(sha256)/pdf/rounds.converged | 0；3 无输入 |
| selftest.py | （本地自测，非运行时必需） | 7 项离线测试 | 0/1 |

依赖：Python ≥ 3.8 纯标准库，无网络、无第三方包。错误类别全集与修复模板详见 `references/error-playbook.md`；轮次协议细则见 `references/build-protocol.md`；result.json 契约见 `references/output-contract.md`；评分自查见 `references/rubric-checklist.md`。最小调用示例见 `examples/example-01.md`（标注为示例，非正式案例结果）。

## 9. 适用范围与限制

- **适用**：单文件/多文件 LaTeX 工程的编译错误定位修复、引用与文献收敛、表格列数修正、中文工程引擎适配、模板迁移中的类文件配套、可复现构建记录。
- **限制**：不做版式美化（除非任务明确要求）；不改写内容语义（事实与来源一致性优先于编译通过）；minted 等需外部工具（-shell-escape）的编译会如实记录工具缺失；静态路径无法发现仅编译期暴露的问题（如宏展开冲突），已在 uncertainty 中声明此边界。
- **重复运行稳定性**：全部脚本确定性输出（无随机），同一输入同一结果；修复决策树对同类错误给出同一处置路径。
