# DuIvyTools 对抗性审查报告

| 项 | 值 |
|---|---|
| 审查对象 | `CharlesHahn/DuIvyTools` |
| 基线 | 分支 `dev`，commit `fb2d517`（`docs: drop the stale todo list from the readme`） |
| 版本 | v0.7.0（2026-12-11 发布） |
| 审查日期 | 2026-12-16 |
| 审查方式 | 只读静态审查；6 路并行子审计 + 主审逐条复核 |
| 文档性质 | **忠实记录版**。结论与建议按审查所得原样记录，不因后续讨论而改写；对"删除功能"一类的建议，另在 §14 标注当前决策状态 |

> **后续执行更新（2026-12-18）**：Phase 0 与 Phase 1 已按用户批准范围完成、推送并通过 CI；执行结论、遗留事项与“**科学方法不改变**”后续开发安全阀见 **§17**、**§18**（追加记录，不改写 §0–§16 原始审查文本）。

> **A1 更正（2026-12-21）**：`xvg_ave` 的 `Std.Err = std(ddof=1)/√N` 经调研确认为 **MD 通用惯例且 DIT 设计如此**，用户裁决**保持原样不动**；原 S-01 /“统计是错的”相关表述按 **§19** 更正。（A2/A3 的后续裁决与实施见下一行及 §20。）

> **Phase 2 进展与审查（2026-12-21）**：A3（标准 trailing 含当前帧）与 A2（新增 `-smv SD`/`SE`，`CI` 不变）已获用户裁决并实现；经 3 路独立对抗性审查、返工与复审后 **PASS**，未发现额外科学语义变更；详见 **§20**。

> **用户裁决：设计特性与范围冻结（2026-12-21）**：A4-1～A4-4（`xvg_ave` 含 X 列、NaN/单行数据、`xvg_ave_bar` 副本间 SE、负 `-b/-e/-dt` 倒序切片）均为有意设计/合理方法学行为，**不修改、不再作为 bug 讨论**；Phase 2 其余项经用户裁定均为设计特性/不修复（如 `-c -1` 倒数第一列为设计语言）；§12.4 新科学能力提案全部否决/搁置。详见 **§21**。（**A5 `--json` 后续已获用户批准并于 2026-12-22 实施**，见 **§22**。）

> **用户裁决：MCP 永久否决；`.dit` 追溯文件已实施（2026-12-24）**：用户明确“**永远不会做 MCP，MCP 永远不如 CLI 程序好**”，`dit mcp` 从路线图**永久移除**，后续任何计划不得再提出；图片 metadata 内嵌路线同样否决，改为**每命令自动生成 `<主输出>.dit` 追溯 sidecar**（per-command、无新参数、绝对路径、SHA-256），实现 commit `3071f4f` 已推送、CI 全绿；详见 **§23**。

> **`.dit` 对抗性审查与返工完成（2026-12-30）**：对 `3071f4f` 做三路独立对抗性审查（科学正确性/旧新差分、Python 工程与优雅性、黑盒契约与边界）：科学/数值正确性 **PASS**；工程/契约发现 1 项高、多项中/低（git 来源误记用户项目仓库、`dssp` 锚点矛盾、选项前置 `command`/`argv` 错误、`_match_requested` 错锚 `ps` 样式、`finalize` 静默丢 manifest、`xvg_rama` 点号目录/告警、`utils` 包导入、git 容错/缓存、测试缺口、Web `.dit` 分类、文档精度等）。用户要求修复全部问题；返工 commit `d11603e` 已推送、CI 全绿，测试扩至 56 项 trace 测试，200+ 项验证通过；详见 **§24**。

> **给未来读者的提示**：§14「删除与冻结清单」中 plotext、gnuplot 等条目**尚未获得采用**。2026-12-16 用户明确表示不赞成删除这些功能，因此该清单只作为讨论稿；未经用户确认，不得据此删除任何代码。

---

## 阅读指引

- 只想快速判断：读 §0 摘要、§11 根因、§13 路线图。
- 想核对证据：每个结论都带 `文件:行号`，汇总见附录 A。
- 想知道"还能加什么"：读 §9（产品缺口）与 §12.5（新能力）。
- 想知道"我在担心什么"：读 §3（对四项自我主张的反证）。
- 想知道 Phase 0/1 执行结果、遗留事项与后续开发安全阀：读 **§17**、**§18**（2026-12-18 追加）。
- 想知道 A1 裁决与 S-01 更正：读 **§19**（2026-12-21 追加）。
- 想知道 Phase 2（A3/A2）对抗性审查、返工与残余项：读 **§20**（2026-12-21 追加）。
- 想知道用户确认的设计特性、Phase 2 冻结范围与被否决的新能力提案：读 **§21**（2026-12-21 追加）。
- 想知道 A5 `--json` 的用户裁决、schema、实现与验证：读 **§22**（2026-12-22 追加）。
- 想知道 MCP 永久否决与 `.dit` 自动追溯文件的设计/实现：读 **§23**（2026-12-24 追加）。
- 想知道 `.dit` 对抗性审查发现、返工修复与最终验证：读 **§24**（2026-12-30 追加）。
- 标记约定：**【复核】** = 主审亲自读码确认；**【子审计】** = 子审计给出、主审未逐条重读；**【推断】** = 由代码推断但未运行验证；**【未验证】** = 明确未验证的事项。

---

## §0 摘要

### 0.1 一句话结论

**DIT 不缺功能，缺的是"唯一真相"。** 27 个命令的解释权分散在 5 处，同一格式的文件语义有 2 套实现，"失败"被实现成**退出码 0**；与此同时，复杂度预算几乎全押在渲染引擎和浏览器上——渲染层 3,647 行只为画 10 种图，Web 层（含前端）约 1.93 万行——而 MD 用户真正会为它付钱的两件事：**可信的误差棒**与**能拼成 Figure 1**，一行都没有。

"更优雅、更极简、更丰富"不是三个方向，而是**同一个动作的三次收益**：把命令收敛成一份声明式规格，让帮助、Web 表单、文档、JSON、agent skill 全部从它生成；省下的预算投给分析，而不是第六个引擎。

### 0.2 最该先知道的五件事

1. **失败不可见**：`error()` 以 `sys.exit()`（无参）结束 → 退出码 0。CI、`&&`、agent 全都无法判错（§5.2）。
2. **参数静默失效**：全局 parser 让 27 个命令都"接受"全部 44 个 flag，多数命令根本不读；`xvg_show -c 1` 会画出全部列并返回成功（§5.1）。
3. **统计是错的**：`xvg_ave` 的 Std.Err 与 `-smv CI` 把强自相关的 MD 轨迹当成独立样本，误差被低估数倍；滑动平均还有半窗滞后（§6.1）。
4. **真相分裂**：命令元数据 5 处、文件解析 2 套、发布物与源码不一致（wheel 里还带着已删除的模板和 `.pyc`）（§8、§10）。
5. **定位在漂移**：自述是"可被人类和 agent 共同调用的执行层"，但实际投入最大的是本地浏览器工作台；分析能力停在"读文件 + 画图"（§9）。

> **2026-12-21 A1 更正**：第 3 条中 `xvg_ave` 的 `Std.Err = std(ddof=1)/√N` 是 MD 通用惯例且 DIT 设计如此，用户裁决**保持原样、不按 bug 修改**；原“统计是错的”仅作为方法学假设讨论线索保留，详见 **§19**。`-smv CI`（A2）与滑动平均窗口（A3）的后续裁决与实施见 §20。

### 0.3 如果只做三件事

1. **契约修复**（3–5 人日）：退出码、每命令参数白名单、`--version`、`--json`、`-o` 策略。这一步让后面所有工作可验证。
2. **统计可信**（5–8 人日）：块平均 + 统计低效因子 + 自相关时间，替换现有 SEM/CI。
3. **单一真值**（10–15 人日）：一份声明式命令规格，生成 help / docs / web 表单 / skill 参考 / JSON Schema。

---

## §1 审查方法与范围

### 1.1 覆盖范围

| 层 | 文件 | 行数量级 |
|---|---|---|
| 入口与参数 | `DuIvyTools/DuIvyTools/DIT.py`、`utils.py` | ~550 |
| 命令实现 | `Commands/*.py`（xvg 1962、xpm 774、dat 659、agr 351、other 744、amberHelpers 285） | ~4,920 |
| 文件解析 | `FileParser/*.py` | ~1,747 |
| 渲染 | `Visualizer/*.py` | ~3,647 |
| Web | `web/*.py` + `templates/` + `static/app.js` + `app.css` | ~19,300 |
| 数据与样式 | `data/docs/*.json`(31)、`mplstyle`(6)、`plotlystyle`(5)、`gnpstyle`(1)、`ramachandran`(4) | — |
| 测试 | `Tests/` 46 个文件 | ~26,375 |
| 打包/文档 | `setup.py`、`MANIFEST.in`、`docs/`、`docs_en/`、`skills/` | — |
| 仓库 | git 历史、分支、忽略规则、发布物 | 350 个 tracked 文件 |

不在范围：`DuIvyTools_old/`（legacy，不发布）的代码质量；`build/`、`dist/`、`egg-info/` 的内部内容（只在"发布物是否被污染"的意义上审）。

### 1.2 方法

- 只读：未 import 项目模块、未执行 `dit`、未跑 `pytest`、未装依赖、未联网。
- 6 路子审计并行，各自只读、各自给 `文件:行号` 证据。
- 主审复核 12 处关键断言，**纠正 2 处错误**（附录 D）。
- 行号来自静态阅读；未复核的个别行号以当前代码为准。

### 1.3 本报告不回答的问题

- 性能基准（未跑大数据集）。
- 实际出图观感（未渲染任何图）。
- 27 个命令在真实科研项目中的使用频率（无遥测数据，仅有 PyPI 下载徽章）。
- 第三方终端（iTerm2/Warp/Windows Terminal）的实机兼容性。

---

## §2 项目画像（定量）

| 维度 | 事实 | 备注 |
|---|---|---|
| 包内 Python | **21,640 行** | 不含测试、不含 legacy |
| 命令 | **27 个** + `web`/`skills` 两个特殊入口 | README 写 "about 30"，`DIT.py:60-88` 与测试钉死为 27 |
| 全局参数 | **44 个** `add_argument`，全部命令共享 | 每命令只读自己那几个 |
| 引擎分发 | `self.parm.engine ==` **50 次**；9 条 if/elif 分发链 | 加一种图 = 改 5 个文件 |
| 渲染层 | **3,647 行**（mpl 941 / plotly 934 / gnuplot 925 / plotext 217 / term 124） | term 用 124 行复用 mpl 拿到 10/10 图型 |
| 文件语义 | **2 套**：`FileParser` 1,747 行 + `web/inspect.py` 2,953 行 | inspect 自述不复用 FileParser（因其 `sys.exit`） |
| 命令元数据 | **5 处**：argparse/docstring、`data/docs/*.json`(31)、`web/core.py` ParamSpec、`web/app.py` 3 张表、`inspect.py` 4 张表 | 只有 argparse 与 core.py 被 AST 测试钉住 |
| Web 规模 | Python 10,627 + `app.js` 5,778 + CSS 2,329 + 模板 535 ≈ **19.3k 行** | 覆盖全部 27 命令 |
| 测试 | 46 文件 / **1,557** 个 test 函数 / 26,375 行；Web 14 文件 / 13,255 行 / 780 test | 无跨引擎一致性测试 |
| 安装闭包 | 科学库 ~374 MB + Web 依赖 ~18 MB ≈ **392 MB** | "轻量"卖点已被 Web 抵押 |
| 发布物 | wheel 111 文件，4.6 MB，含**已删除的** `console.html` 与 3 个 `.pyc`；METADATA `Name: DuIvyTools` 与文件名 `duivytools` 不一致 | 不可复现构建 |
| 仓库 | 350 tracked / 工作树 141 MB | `build/` 5.1 MB、`dist/` 0.96 MB、`_deprecated/` 55 MB 均未跟踪 |

---

## §3 对抗性审查：四项自我主张的反证

README 与 `skills/SKILL.md` 的自我描述是理解项目的入口，也是最该被检验的部分。

### 3.1 主张「一个经过验证的分析执行层」

**反证：它不验证自己，也不诚实报告失败。**

- `utils.py:48/55`：`error()` / `critical()` 打印日志后调用**无参 `sys.exit()`** → 退出码 **0**。
  触发面：缺文件、列越界、引擎不支持、plotly `-o` 非 `.html`、gnuplot stderr 非空。
  现象：stderr 有一行 `Error ->`，`$?` = 0。**【复核】**
- Web 层被迫用正则嗅探日志判错：`web/jobs.py:74` `_FAILURE_RE = re.compile(r"^(?:Error|CRITICAL) -> ")`，注释明确写"DIT's log.error()/critical() end with a bare sys.exit(), which reports exit code 0"。**【复核】**
- 静默忽略矩阵（详见 §5.1）：`xvg_show` 不读 `-c`，`xvg_ave` 除 `-f/-b/-e/-dt/-o` 外几乎全不读。
- 索引基准按格式分裂：xvg 列 0-based、`.dat` 列 0 禁用、agr 数据集 1-based、ndx 原子 1-based、ndx 组号 0-based。

> **判断**：一个"执行层"的最低要求是"成功/失败可判定"。当前连这一条都不成立。

### 3.2 主张「可复现」

**反证：输出名会被改写，图字节不可复现，没有 provenance。**

- `Commands.py:133-140` `check_output_exist()`：目标存在则改名加秒级时间戳；**另有 4 份复制**（`Visualizer_matplotlib.py:63-70`、`Visualizer_terminal.py:59-66`、`Visualizer_plotly.py:137-145`、`Visualizer_gnuplot.py:535-541`）。**【复核】**（Commands.py 一份）
  第二次 `-o out.dat` 产出 `out_<ts>.dat`，脚本读旧名拿到旧数据；同秒并发撞名。
- matplotlib 从不传 `metadata`：PNG 内嵌 `Software: Matplotlib version…` 与时间戳，PDF 内嵌 CreationDate/Producer，SVG 默认 `fonttype: path` → **字节级不可复现**；SVG 文字不可编辑。
- 无输入哈希、无命令行记录、无 `--manifest`。审稿人问"这张图怎么来的"，无法回答。
- 依赖全不锁版本：matplotlib / plotly / numpy / pandas / scipy 均无下限，默认字体、色环、plotly 模板都会漂。

### 3.3 主张「可被人类和 agent 共同调用」

**反证：agent 拿到的信号是错的。**

- 无 `--version`、`--json`、`--quiet`、`--dry-run`、`--manifest`、`--outdir`，无 stdin `-`。**【复核】**（全仓 grep 无 `--version`）
- `find_center` 用 `input()` 读 stdin（`otherCommands.py:233`），无 TTY 时阻塞或 EOFError。
- colorama 无条件着色，无 `NO_COLOR`/`isatty` 判断；`utils.py:19-24` 在 **import 时** `logging.basicConfig` 改写宿主 root logger；库内 `sys.exit()` 会杀掉嵌入进程。
- `dit -h` 走 argparse 通用帮助，**不列命令**；`dit help` 被当未知命令，同样 exit 0。

> **量化反讽**：`skills/duivytools-skills/SKILL.md` 共 299 行，"不要做/容易错"的表格占了近三分之一。它本质上是一份**缺陷说明书**——每一条"不要这样写"都是一个应该被修掉的接口问题，而不是应该被写成文档的"特性"。

### 3.4 主张「轻量」

**反证**：`pip install DuIvyTools` 现在拉 13 个依赖（含 fastapi / uvicorn / jinja2 / httpx / python-multipart），闭包约 392 MB；`INSTALL_REQUIRES` 里还写着 stdlib 的 `argparse`（会尝试安装 PyPI 上 2015 年的 backport）与仅测试用的 `httpx`。

### 3.5 「疤痕组织」总表

根因链条：**按应用写（print + `sys.exit`）→ 被当工具用（Web / skill / agent）→ 每个适配器长出一层补丁**。

| 疤痕 | 规模 | 根因 |
|---|---|---|
| `web/inspect.py` 第二套文件解析 | 2,953 行 | 解析器出错会 `sys.exit()` 杀进程 |
| `jobs.py` 正则嗅探 `Error ->` | 数十行 | 退出码不诚实 |
| `check_output_exist` 5 份副本 | ~40 行 | 没有统一输出策略 |
| `SKILL.md` 陷阱表 | ~100 行 | 接口不拒绝非法参数 |
| `web/core.py` 第二套命令 schema | 1,800+ 行 | argparse 与 Web 各自演化 |
| ANSI 转义剥离（`jobs.py` 的 `_ANSI_RE`） | 数行 | 日志不分流到 stderr、不判 isatty |

---

## §4 缺陷总表（P0 / P1 / P2）

> 编号用于后续 issue 与路线图引用。详细分析见 §5–§10。

> **2026-12-21 用户裁决（详见 §21，优先级高于本表原定性）**：本报告原列出的 A4 边界项、Phase 2 其余项（含 C-07/C-08/C-09/C-11～C-14、S-03～S-13、E 系列渲染/安全项等）不再作为 bug 或待修项；其中科学语义/行为类属用户确认的设计特性与合理方法学行为，渲染/安全类未获本轮修复授权并冻结；§12.4 新能力提案已否决/搁置；A5 `--json` 后续已批准并实施（§22）。后续审查与开发不得重复将其作为错误提出。

### 4.1 P0（错误结论、不可判定、或会造成数据损失）

| ID | 位置 | 问题 | 后果 |
|---|---|---|---|
| **C-01** | `utils.py:48/55` | 命令级失败以退出码 0 结束 | CI/agent/`&&` 无法判错，失败静默 |
| **C-02** | `utils.py:62-294` + 各命令 | 44 个全局 flag 对所有命令开放，未读取者静默忽略 | "成功"的错图（`xvg_show -c`） |
| **S-01** | `xvgParser.py:284-286`、`241-251` | SEM 与 `-smv CI` 假设样本独立；MD 轨迹强自相关 | 误差低估数倍，直接进论文 |
| **C-03** | `Commands.py:133-140` 等 5 处 | 输出存在即改名加时间戳 | 流水线读旧文件，结果不可复现 |
| **H-01** | `dist/*.whl`、`setup.py:108` | wheel 含已删除的 `console.html` 与 `.pyc`；METADATA 名称与文件名不一致 | 同一 commit 产出不同 wheel；pip 中出现重复发行 |

> **2026-12-21 A1 更正**：S-01 中 `xvg_ave` 的 `Std.Err = std(ddof=1)/√N` 经调研确认为 **MD 通用惯例且设计如此**，用户裁决保持原样不动，不再作为 P0 缺陷要求修改；原 S-01 的 `-smv CI`（A2）与滑动平均窗口（A3）后续裁决与实施见 §20。详见 **§19**。

### 4.2 P1（会误导、会崩、或明显损害体验）

| ID | 位置 | 问题 |
|---|---|---|
| C-04 | 帮助系统 | 命令契约 5 处描述，已出现实例性漂移（§5.5） |
| C-05 | `otherCommands.py:412-425`、`Visualizer_matplotlib.py:590` | 单 `-o` 写多个产物，且用 `split(".")[0]` 截断扩展名 |
| C-06 | `utils.py:258-269` | `-m` 的 `choices` 不含 `imshow`，help 却说可用 |
| C-07 | `utils.py:300-309` + 各 parser | `-c` 负数/空项/超大范围语义不一致，可静默生成空图 |
| C-08 | `otherCommands.py:233`、`209-218` | `find_center` 读 stdin、重复 ndx 只取第一个 |
| C-09 | 全仓 | 列号/原子号/组号/数据集四套索引基准混用 |
| C-10 | 全仓 | 无机器可读输出（`--json` 缺席），统计只印 ASCII 表 |
| S-02 | `xvgParser.py:238-244` | 滑动平均 `mean(x[i-ws:i])` 画在 `x[i]`，整体滞后半窗 |
| S-03 | `otherCommands.py:242-273` | `find_center` 不做 PBC/unwrap、不加质量、只读 `frames[0]`、5 nm 硬上限 |
| S-04 | `xvgCommands.py:765-793` | `xvg_combine` 不校验行数/时间轴 |
| S-05 | `xpmParser.py:236-249` | `xpm_diff` 用整数斜坡重建色标 |
| S-06 | `xpmCommands.py:747/756` | `xpm_merge` 名为"左上/右下"，实为对角切分 |
| S-07 | `otherCommands.py:475,497-520` | `dssp` 的 x 轴是猜的；未知 DSSP 符号抛 `ValueError` |
| S-08 | `otherCommands.py:704` | `ndx_split` 组号 0-based 与原子号 1-based 混用 |
| S-09 | `datParser.py:239-244` | 含 "res"/"atom" 的 3 列被误判为 long matrix |
| E-01 | `Visualizer_gnuplot.py:121-129,495-497` | title/legend/label 直拼进 `.gnu` 脚本并执行，另有 `shell=True` 路径 |
| E-02 | `Visualizer_matplotlib.py:70` | `savefig` 无 `bbox_inches`，`--legend_location outside` 的图例被裁 |
| E-03 | `Visualizer_plotly.py:128-160` | plotly 不能存图片；每图内嵌 4.6 MB plotly.js |
| E-04 | `Visualizer_plotly.py:734,746,792,826,916,928` | `z_precision` 为 None 时写入非法格式 `.Nonef` |
| E-05 | `Visualizer_plotly.py:577` | `RamachandranPlotly` 缺 `super().__init__()` |
| E-06 | `Visualizer_plotly.py:91-101` | 把 cwd 下任意 `.json` 当模板 |
| E-07 | `Visualizer_gnuplot.py:544-550,507-508` | `-ns` 与其他引擎语义相反；stderr 有 warning 即退出 |
| E-08 | `terminal_images.py:114,145` | 终端图只按列宽缩放，无行数预算、无光标回退 |
| E-09 | `Visualizer_plotext.py`、`xpmCommands.py:411-424` | 3d/contour 静默退化为二维矩阵；`-o` 不产文件 |
| E-10 | 全仓 | 无 `--figsize/--dpi`，无 tick 旋转 → 长标签重叠 |
| E-11 | `Visualizer_matplotlib.py:462` 等 | 抖动未播种，同命令两次图不同 |
| E-12 | 全仓 | `savefig` 无 `metadata`，图字节不可复现 |
| E-13 | `data/mplstyle/nature|science.mplstyle` | 未设 `savefig.dpi`，"期刊风格"反而 100 dpi |
| E-14 | 各引擎 | 同一命令跨引擎的 grid/legend/cmap 默认值不一致 |
| W-01 | `web/app.py:1910-1918`、`2498` | 无 Origin/Host 校验、回环默认无 token → CSRF/DNS rebinding |
| W-02 | `web/app.py:538-544,550` | `--runs` 归属标记永久化，复用目录会被"收养"并清空 |
| W-03 | `web/app.py:569-577`、`jobs.py:429` | 产物退出即 `rmtree`；超过 18 个任务删旧 run |
| W-04 | `web/core.py`、`app.py`、`inspect.py` | 命令 schema 第三至第五套，无跨文件断言 |
| W-05 | `web/inspect.py` | 第二套文件读取语义，与 FileParser 可静默分叉 |
| H-02 | `setup.py` | 无 `python_requires` |
| H-03 | `setup.py:54,62` | 依赖含 `argparse`（backport）与 `httpx`（仅测试用） |
| H-04 | 12 个文件 | 版本号硬编码 12 处，无 `--version` |
| H-05 | `docs/conf.py:32,63` | `recommonmark`（2021 归档）+ `source_parsers`（Sphinx 5 已移除） |
| H-06 | `.github/` | 无 CI、无 lint 配置 |
| H-07 | `.gitignore:12` | 拼写 `.pytest_cash/*`；缺通用 `__pycache__/`、`*.pyc`、`*.whl` |
| H-08 | `Tests/_deprecated/` | 55 MB 废弃产物留在工作树，靠 `collect_ignore` 不运行 |

### 4.3 P2（体验、可维护性、噪声）

- **C-11** `-l` 逗号写法不校验条数 → `Visualizer_matplotlib.py:178` IndexError，且 `data/docs/xvg_show.json` 把该 IndexError 写成"既定行为"。
- **C-12** `xvg_ave` 从 0 开始遍历 `data_heads`，把 X 列也统计进去（`xvgCommands.py:545-546`，`xvgParser.py:111` 把 xlabel 放进 `data_heads[0]`）。**【复核】**
- **C-13** `mdp_gen -o` 的语义是"模板名"而不是路径；同名存在时改名，用户拿到旧内容。
- **C-14** `xvg_compare` 的 `-csv` 与 `-o` 各自独立改名。
- **S-10** `xvg_ave` 无表头列被静默跳过；单行数据 `ddof=1` → nan；空 xvg 在 `xvgParser.py:112` IndexError（`:144` 的报错是死代码）。
- **S-11** `xvg_energy_compute` ylabel 硬写 `(kJ/mol)`（`xvgCommands.py:696`）；`:627` 报错串漏 `.format`。
- **S-12** `xpmCommands.py:664-668` 的 `-zs/-zp` 在生成颜色后才改数值 → 保存结果忽略该参数。
- **S-13** `xpm_diff`/`xpm_merge` 轴不同只 warn 仍写盘。
- **E-15** `-cmap` 在 gnuplot/plotext 静默忽略；`--legend_ncol` 仅 mpl/term；`--colorbar_location` 仅 mpl/term。
- **E-16** `xvg_rama` 的 matplotlib 版用 `split(".")[0]` 命名（`Visualizer_matplotlib.py:590`），plotly 版用 `splitext`，同命令两套文件名规则。
- **E-17** `DIT.gpstyle` 写死 1400×1000 pngcairo，`-o fig.pdf` 输出的是 PNG 内容。
- **W-06** `".." in filename` 子串检查会误伤合法文件名 `sim..run.xvg`（`core.py:2724-2729`）。
- **W-07** `--root` 只约束浏览器视角，手输路径不受限（`app.py:2524-2527`、`core.py:2071-2072`）。
- **W-08** 每个 matplotlib run 的 `DIT.mplstyle` 被当成产物列进 Files 面板。
- **W-09** 27 条中文 `label` 被传入但模板只渲染 `name`（死元数据）。
- **W-10** `workspace` 模型（`scan_workspace`/`picker_files`/`WorkspaceIndex`）生产路径零调用。
- **H-09** `docs_en` 永不构建（三份 `.readthedocs.yaml`，RTD 只读根目录那份）；zh 1285 行 vs en 981 行。
- **H-10** `docs/DIT.md:943-963` 把 `.mplstyle` 内容用 `##` 标题混进正文，污染 Sphinx 目录树。
- **H-11** `LICENSE` 正确（GPLv3 全文）但 METADATA 无 `License:` 字段，`setup.py` 无 `license=`。
- **H-12** `TEST_REQUIRES` 整段注释 → `pip install -e .[test]` 不装 pytest。
- **H-13** `DuIvyTools_old/` 6,743 行仍在工作树（不发布、无 import），`DuIvyTools/__init__.py:14` 仍把它描述成"第二个包"。

---

## §5 命令契约（CLI）

### 5.1 静默忽略矩阵（C-02）

全局 parser 定义 44 个 flag（`utils.py:62-294`），`Parameters.__dict__ = args.__dict__`，每个命令自行挑自己要的字段。下表 ✘ = parser 接受、命令体从不读取：

| 命令 | 静默忽略的 flag |
|---|---|
| `xvg_show` | ✘ `-c -csv -cmap -m -ip -ipf -al -smv -ws -cf` |
| `xvg_compare` | ✘ `-cmap -m -ip -ipf -al` |
| `xvg_ave` | ✘ 除 `-f -b -e -dt -o` 外几乎全部（含 `-c -l -csv -eg -ns`） |
| `xvg_ave_bar` | ✘ `-smv -ws -cf -cmap -m -ip -ipf`；多组 `-c` 只保留第一组 |
| `xvg_show_distribution` | 部分：`-al` 与 `-m` 语义被重定义 |
| `xpm_show` | ✘ `-c -csv -b -e -dt -smv -ws -cf -al`（裁剪只认 `-xmin/-xmax`） |
| `dat_show` | ✘ `-m -cmap --colorbar_location -ip -ipf -al -z*` |
| `dat_matrix` | ✘ `-c -l -b -e -dt -smv -ws -cf -al` |
| `agr_show` | ✘ `-m -cmap --colorbar_location -ip -ipf -al -z*` |
| `find_center` | ✘ 除 `-f -m` 外全部（含 `-o`） |
| `mdp_gen` | ✘ 除 `-o` 外全部 |
| `xvg_rama` | ✘ `-c -b -e -dt -l -csv -smv` |
| `dssp` | ✘ `-ns -eg -l -csv`；且 `-c` 改义为 y 值、`-b/-e/-dt` 改义为 x 值 |

**最典型的一条**：`xvg_show` 的 `__call__`（`xvgCommands.py:102-185`）全篇不读 `parm.columns` 与 `parm.csv`，而 `dit -h` 里 `-c` 的 help 写的是"select the column indexs for visualization or calculation"。

### 5.2 退出码与错误通道（C-01）

| 情形 | 当前退出码 | 期望 |
|---|---|---|
| 成功 | 0 | 0 |
| 命令级错误（缺文件、列越界、引擎不支持） | **0** | 1 或 3 |
| argparse 语法错误 | 2 | 2 |
| `dit skills` 安装失败 | 1（`DIT.py:164`） | 1 |
| web 依赖缺失 | 1（`DIT.py:42`） | 1 |

错误文本格式：`时间戳\nError -> 正文`，带 ANSI 颜色，无结构化字段。

### 5.3 输出命名与策略（C-03 / C-05）

- 存在即改名：`Commands.py:133-140` 等 5 处，秒级时间戳。
- 单 `-o` 多产物：`dssp` 用 `output.split(".")[0]` 作 stem，写 `<stem>.xpm`、`<stem>_sc.xvg`、`<stem>_residue.xvg`；`-o my.run.xpm` → `my.xpm`。`xvg_rama` 同类：强制 `.png` 并写 4 张。
- `-ns/-o` 语义随引擎变化：mpl/plotly/term 是"只存不显示"，gnuplot 是"只写脚本不出图"，plotext 是"忽略 `-o`"。

### 5.4 参数解析边界（C-07）

`Parameters.__parse_column`（`utils.py:296-320`）：

| 输入 | 行为 |
|---|---|
| `-c 1-10` | `range(1,10)`，**右开**；`xvgCommands.py:265` 的示例正是 `-c 1-4` → 只选 1,2,3 |
| `-c 1-10-2` | 步长 2 |
| `-c -1` | 接受；xvg 侧静默选最后一列，dat/agr 侧报错 |
| `-c 5-1` | 空列表 → 空图，exit 0 |
| `-c "1,,2"`、`-c ""` | `int("")` → 报错，但 exit 0 |
| `-c 1-1000000` | 先在内存里造百万元素列表，无上限 |
| `-c 1, 2`（空格） | 被 shell 切成两个 token → columns=[[1],[2]]，单文件命令报错，`xvg_show` 完全不报 |

### 5.5 帮助系统漂移（C-04）

同一命令的契约有 5 处描述：① 类 docstring（`dit <cmd> -h`）、② `data/docs/*.json`（Web 表单与参数帮助）、③ README、④ `docs/DIT.md` 与 `docs_en/DIT.md`、⑤ `skills/.../commands-reference.md`。

已确认的漂移实例：

| 处 | 文档说 | 代码实际 |
|---|---|---|
| `data/docs/dssp.json` | 写 `dssp.*` | 写 `dit_dssp_gmx2023.*`（`otherCommands.py:412-417`） |
| `data/docs/find_center.json` | 重复文件"会被拒绝" | 静默取第一个（`otherCommands.py:209-218`） |
| `data/docs/mdp_gen.json` | 非模板名"会被拒绝" | warn 后 exit 0 |
| `data/docs/params-a.json` | 数据列从 1 开始 | `xvg_combine` 用 `-c 0,1`（`xvgCommands.py:739`） |
| `dssp` docstring 示例 | `-c 1-43` | 实际得 42 个值 |
| `utils.py:269` help | `-m imshow` 可用 | `choices` 不含它（`utils.py:260-268`） |

另：`DIT.py:142` 的 `skills` 子命令未出现在任何文档的命令块中。

### 5.6 交互与阻塞（C-08）

`find_center` 在给了 `.ndx` 时用 `input()` 让用户选组（`otherCommands.py:233`）。agent / CI / 管道场景下阻塞或 EOFError。SKILL.md 的"管道输入避免挂起"就是在描述这个缺陷。

### 5.7 索引基准（C-09）

| 对象 | 基准 | 备注 |
|---|---|---|
| xvg 列 | 0-based，0 = X | 范围右开 |
| dat 列 | 0-based，0 禁用（作 X） | |
| agr 数据集 | 1-based | |
| ndx 原子 | 1-based，范围右开 | |
| ndx 组号 | 0-based | |
| xpm/dat 矩阵裁剪 | 像素/索引 | 不是残基号 |
| `-b/-e/-dt` | 行索引 | `dssp` 里变成 x 轴数值 |

### 5.8 机器可读性（C-10）

| 能力 | 状态 |
|---|---|
| `--version` | 无 |
| `--json` | 无 |
| `--quiet` / `--verbose` | 无 |
| `--dry-run` | 无 |
| `--manifest`（产物清单） | 无 |
| `--outdir` | 无 |
| stdin `-` | 无 |
| glob 展开 | 依赖 shell；带引号的 `"*.xvg"` 直接报 No such file |
| 结构化错误 | 无 |
| 颜色控制 | 无 `NO_COLOR`、无 isatty 判断 |
| 日志分流 | 全部走 root logger（stdout/stderr 取决于 logging 配置） |

---

## §6 数值与语义

> 这是全篇最需要被认真对待的部分：**算错比报错危险**。

### 6.1 统计层（S-01、S-02）

> **2026-12-21 A1 更正**：`xvg_ave` 的 `Std.Err = std(ddof=1)/√N` 是 MD 通用惯例（GROMACS `gmx analyze` 默认即 `s/√n`；多篇 MD 应用论文报告 `SD/√frames`/`SD/√snapshots`）且 DIT 设计如此，用户裁决**保持原样、不修改**。下文对 S-01 的“独立样本假设”讨论仅作为方法学边界说明保留，不构成修改默认的理由；`-smv CI`（A2）与滑动平均窗口（A3）后续裁决与实施见 §20。详见 **§19**。

**SEM 假设独立样本。** `xvgParser.py:283-286`：

```python
ave = np.average(column[begin:end:dt])
std = np.std(column[begin:end:dt], ddof=1)
ste = std / np.sqrt(len(column[begin:end:dt]))
```

500 ns、每 10 ps 一帧的 RMSD 有 50,000 帧，但自相关时间 τ 常有几十到几百 ps，**有效独立样本数只有几百**。报告出来的 `±0.001 nm` 比真实不确定度小一到两个数量级。

**`-smv CI` 不是置信区间。** `xvgParser.py:241-251`：

```python
for i in range(windowsize, self.row_num):
    window_data = np.array(column_data[i - windowsize : i])
    ave = np.mean(window_data)
    std = np.std(window_data, ddof=1)
    ste = std / np.sqrt(windowsize)
    interval = stats.norm.interval(confidence, ave, ste)
```

三个独立问题：① 用正态而非 t（窗口小的时候偏窄）；② 窗口**重叠**，相邻点强相关，画出的平滑带被误读为"独立估计"；③ MD 数据本身自相关，`windowsize` 不等于有效样本数。用户会据此判断"平台期已达成"或"两条曲线 CI 不重叠即显著"。

同一逻辑复制到 `datParser.py:338-343` 与 `agrParser.py:243-248`。

**滑动平均半窗滞后（S-02）。** `mvaves[i]` 是 `data[i-ws:i]` 的均值，中心在 `i - ws/2`，却画在 `x[i]`。默认 `ws=50` 时，所有曲线的转折点整体右移 25 帧。

**其他**：`np.average` 对含 NaN 的切片返回 NaN，不报错；`xvg_ave` 单行数据 `ddof=1` → `std/sem = nan`；`xvg_ave` 从 `data_heads[0]` 开始统计，把 X 列也列进表（**C-12【复核】**）。

### 6.2 合并、差值、拼接（S-04、S-05、S-06）

- **`xvg_combine`**：不校验行数、不校验时间轴，按行号拼接；`x` 取第一个文件。两个文件帧数不同或 `dt` 不同时，`Rg` 与 `RMSD` 静默错位，图完全正常。**【复核】** 另外 `-l` 的条数校验写成 `sum(len(c)) - 1`（`xvgCommands.py:761`）。
- **`xpm_diff`**：数值差先量化到 6 位小数，再用 `16000000 // n * i` 的整数斜坡重建颜色（`xpmParser.py:236-249`）→ 差值图的 0 不对应中性色，色标无物理意义。**【复核】**
- **`xpm_merge`**：文档说"左上/右下对角拼接"，代码是沿对角线切分（`xpmCommands.py:747/756`）→ 对 DCCM 这类对称矩阵会产出非对称结果。
- **轴不同只 warn**：`xpm_diff`/`xpm_merge` 尺寸不一致时警告后仍写盘。

### 6.3 结构类命令（S-03、S-07、S-08、S-09）

- **`find_center`**：对坐标做**裸算术平均**（`otherCommands.py:242-250`），不 unwrap、不加质量；只读 `frames[0]`；搜索半径硬编码 5 nm（`otherCommands.py:261`）。跨周期分子（尤其膜体系、周期像贴近的复合物）会得到蛋白外的"中心"。距离计算本身有 `**0.5`，不是平方距离（复核确认）。
- **`dssp`**：x 轴标签是**猜出来的**（`otherCommands.py:497-520` 只造标签，不读帧时间）；未知符号经 `"~EBSTPIHG=".index()` 抛 `ValueError`（`:475`）；输出名用 `split(".")[0]` 截断。
- **`ndx_split`**：组号 0-based、原子号 1-based、范围右开，三种约定同时出现；组不存在时 `len(None)`；`-al X 0` 触发 `ZeroDivisionError`。
- **`dat` 判别**：含 `res`/`atom` 的 3 列被误判为 long matrix（`datParser.py:239-244`）；x 列白名单过严，`#Temp`、`#lambda` 被硬拒（`:190-194`）。

### 6.4 解析器（S-10）

- 空 xvg：`xvgParser.py:112` 直接 `IndexError`，`:144` 准备的报错是死代码。
- 无表头列（pmf 型）：静默跳过，`xvg_ave` 的统计表少行。
- `failed to pair ylabel` 只 warn。
- `xpm` 轴长 +1 时取中点（`xpmParser.py:166/174`）。
- 对 Discrete 矩阵做插值（`xpmCommands.py:335/375/397`）。
- 列数不一致才报错（`xvgParser.py:104`）——这条是对的。

### 6.5 规模与内存

- 无任何降采样；`xvg_show` 给每个 y 列复制一份完整 x 列（`xvgCommands.py:120-125`）。
- `-m cdf` 是 O(n²)（`xvgCommands.py:1019`）。
- 百万行 xvg 未做基准测试（本报告未测性能）。

### 6.6 静默降级清单

`only the first ... used`：`xvg_ave_bar:1645`、`xvg_rama:1815`、`xpm2csv:472`、`xpm2dat:546`、`xpm_diff:649`、`xpm_merge:715`、`dssp:408`、`dccm:316`、`ndx_add:642`、`ndx_split:702`。

`ignored`：`xvgCommands:879`（`-al`）、`utils.py:335-346`（负 `-b/-e/-dt` 仅 warn）。

---

## §7 渲染层

### 7.1 图型 × 引擎矩阵

| 图型 | matplotlib | term | plotly | gnuplot | plotext |
|---|---|---|---|---|---|
| Line | ✓ | ✓ | ✓ | ✓ | ✓ |
| Scatter | ✓ | ✓ | ✓ | ✓ | ✓ |
| Stack | ✓ | ✓ | ✓ | ✓ | △ 降级折线 |
| Bar | ✓ | ✓ | ✓ | ✓ | ✓ |
| Box | ✓ | ✓ | ✓ | ✓ | ✗ |
| Ramachandran | ✓ | ✓ | ✓ | ✗ | ✗ |
| Imshow | ✓ | ✓ | ✗（走 Heatmap） | ✓ | ✓ |
| Pcolormesh | ✓ | ✓ | ✓（Heatmap） | △ 强制 imshow | △ |
| 3D | ✓ | ✓ | ✓ | ✓ | △ 静默二维 |
| Contour | ✓ | ✓ | ✓ | ✓ | △ |

### 7.2 参数生效矩阵（节选）

| 参数 | mpl | term | plotly | gnuplot | plotext |
|---|---|---|---|---|---|
| `-cmap` | ✓ | ✓ | ✓（名称集不同） | ✗ warn | ✗ warn |
| `--colorbar_location` | ✓ | ✓ | ✗（模板写死） | ✗ warn | ✗ warn |
| `--legend_location` | ✓ | ✓ | ✗ 静默 | ✓ | ✗ 静默 |
| `--legend_ncol` | ✓ | ✓ | ✗ | ✗ | ✗ |
| `--alpha` | 部分（bar/contour/rama 无效） | — | 仅填充层 | 仅填充层 | ✗ |
| `-ip` 插值 | 像素插值 | ✓ | 数据重采样（语义不同） | 数据重采样 | ✗ warn |
| `--x_numticks` | ✓ | ✓ | ✗ warn | △ | ✗ |

### 7.3 重复度（极简的最大敌人）

| 重复 | 次数 |
|---|---|
| 引擎分发表 | 9 份（xvg 8 处 + `amberHelpers:139`），每处 ~20 行 |
| `kwargs = {...}` 组装 | xvg 8 处 + dat 1 + xpm 1；`make_line_kwargs`（`xvgCommands.py:74-126`）只服务 agr/dat |
| legend-outside 5 行块 | ×6 |
| colorbar + z_precision 12 行块 | ×6 |
| xlim/ylim 4 行块 | ×5 |
| gnuplot 图例数校验 | ×4（Commands 层已校验过） |
| 矩阵插值 63 行块 | ×2（`amberHelpers:226-284` vs `xpmCommands:138-200`） |
| `hex2rgb` | 3 份、三种返回类型 |
| `check_output_exist` | 5 份 |

**量化结论**：加一个参数 = 6 个 kwargs 站点 + 5 个 visualizer 类 + 3 处文档。term 引擎用 124 行复用 mpl 拿到 10/10 图型，证明 plotly/gnuplot 的平行实现是**可避免的重写**，不是能力差异。

### 7.4 可发表性缺口（E-02、E-10、E-12、E-13）

- `--legend_location outside` 的图例**会被裁掉**：`savefig` 不传 `bbox_inches`，mplstyle 也未设 `savefig.bbox`。**【子审计】**
- PDF/EPS 默认 **Type3 字体**（未设 `pdf.fonttype/ps.fonttype: 42`），多数期刊不接受。
- SVG 默认 `fonttype: path`，文字不可编辑。
- `nature.mplstyle` / `science.mplstyle` **未设 `savefig.dpi`** → 100 dpi（`ieee` 与 `DIT` 已设 300）。**【复核：ieee 确实有 300，nature/science 没有】**
- 无 `--figsize`、无 `--dpi`、无 tick 旋转 → `xvg_ave_bar` 的 x 标签与 `legend - file.xvg` 长标签必然重叠。
- 无 panel/grid 拼版 API：`xvg_rama` 的 4 张图是 4 个独立文件，不是 2×2。

### 7.5 跨引擎不一致（E-14）

| 项 | matplotlib | plotly | gnuplot |
|---|---|---|---|
| grid | 关 | 开（模板未写 showgrid） | 关 |
| 图例位置 | `best` 内嵌 | 模板写死 x=1.0 外置 | 参考 style |
| 热图 cmap | coolwarm | 自带 | RdBu 8 色 |
| stack 配色 | 正序 | 反转后按 i 取 | 正序 |

同一命令换引擎换掉的不只是外观，还有"看起来是什么"。

### 7.6 安全（E-01）

`Visualizer_gnuplot.py:121-129` 把 title/xlabel/ylabel/zlabel/legend 用 f-string 拼进 `.gnu` 脚本，`run()` 把整段脚本灌给 `gnuplot` 子进程。gnuplot 支持 `system("...")`。触发条件：`-eg gnuplot` 且 legend 默认取自 xvg 列头（未给 `-l`）或 `-t/-x/-l` 含 `"`、`;`、换行。**共享一个 xvg 即可在他人机器上执行命令。**

另有 `run_file()`（`Visualizer_gnuplot.py:493-508`）用 `echo load "..." | gnuplot` + `shell=True`，目前是死代码。

### 7.7 终端内联图（E-08）

`terminal_images.py:114,145` 只取终端列数、丢弃行数，只补一个 `\n`：图按 `cols*8` 像素放大后约 90 行，在 24 行终端里滚出屏幕，提示符压在图上。这就是 README 里"Windows Terminal 只做基本光标处理"的真实含义。

### 7.8 交互产物（E-03）

plotly 只写 HTML，`final()` 从不 `write_image`，`.png` 在 `Visualizer_plotly.py:133-136` 被显式拒绝；每图内嵌整份 plotly.js（约 4.6 MB），`xvg_rama` 一次 4 个 HTML ≈ 18 MB。→ plotly 进不了论文，也进不了批处理。

---

## §8 Web 工作台

> 先纠正一个常见误解：Web 早已不是"9 个出图命令的薄壳"，它覆盖**全部 27 个命令**。`specs/001-web-interface/spec.md` 的"范围收窄到 9 个"已经过期两个版本。

### 8.1 规模与重心

| 指标 | 数值 |
|---|---|
| Web Python | 10,627 行（`app.py` 2,651 / `core.py` 3,068 / `inspect.py` 2,953 / `mplstyle.py` 555 / `jobs.py` 571 / `docs.py` 422 / `fsbrowse.py` 184 / `picker.py` 154） |
| 前端 | `app.js` 5,778 行 / `app.css` 2,329 行 / 模板 535 行 |
| 测试 | 14 文件 / 13,255 行 / 780 个 test |
| 对比 | CLI 命令层 + 解析层约 6,667 行 |

Web 已是仓库最大的单一子系统，且带有**自己的校验实现**（`app.js:516` 注释自认"minimum subset of core.validate"）。

### 8.2 安全（W-01）

- `_json_body` 只调 `request.json()`（`app.py:1910-1918`），Starlette 不校验 Content-Type → 任意网页可用 `text/plain` 简单请求跨站 `POST /api/render|/api/style|/api/inspect`。
- 全仓无 Origin / Referer / Sec-Fetch / TrustedHost 检查。
- 回环绑定默认 `token=""`（`app.py:2498`、`2569-2571`）→ guard 不生效。
- `GET /api/list` 默认整盘（`fsbrowse.py:9-11`）。

**威胁模型**：用户开着 `dit web` 浏览任意站点 → 该站点可启停任务、上传文件；DNS rebinding 后同源可读文件列表与文件头。本机路径与任意 `.xvg/.xpm/.dat` 头部外泄。

### 8.3 数据安全（W-02、W-03）

- **`--runs` 的归属标记永久化**：`app.py:538-544` 只要 `.dit_web` 标记存在就 `_clear_directory` 整目录；标记在 `:550` 每次启动重写、从不过期。`mkdir ~/results && dit web --runs ~/results` 跑过一次之后，往该目录放任何文件，再启动就被删。
- **产物退出即删**：所有图/CSV/HTML/`run.log`/上传副本都在 `DIT_web_run/<job>/`，`app.py:605` 的 lifespan 调 `_remove_runs_root`（`:569-577`）整树 `rmtree`；`jobs.py:429` 在超过 18 个任务时还会删旧 run 目录。控制台有披露，**页面内零提示**。
- 结局：用户不点 Download 就丢；`xpm2csv`/`dssp` 等纯计算产物同样消失。

### 8.4 同源性（W-04、W-05）

命令元数据共 5 处（§2），其中 `core.py` 的 ParamSpec、`app.py` 的三张表（`MODE_DEPENDENCIES`/`ENGINE_MODE_OPTIONS`/`TITLE_PLACEHOLDERS`）、`inspect.py` 的四张表（`COMMAND_POLICIES`/`COMMAND_DEFAULTS`/`COLUMNS_MODE_BY_COMMAND`/`NO_AUTO_*`）都**没有跨文件断言**。

已确认的漂移：

| 项 | argparse | Web |
|---|---|---|
| `-eg` 取值 | 5 个（含 `term`） | 4 个（无 `term`，help 也只列 4 个） |
| `-m imshow` | help 宣传、choices 拒绝 | 围绕这个提交不进来的值建规则 |

`inspect.py` 自建了 xvg 的 `@legend/@title`、xpm meta、dat 矩阵形状、agr dataset、ndx 组解析，且明说不复用 `FileParser`（`inspect.py:17-20`）。**DIT 改解析规则时，Web 表单默认值会静默过期。**

### 8.5 与 CLI 的割裂

- 跑完一次不能导出等价 `dit ...` 命令 → 无法从 Web 交接到脚本/论文方法部分。
- 不能保存/加载"配方"。
- 纯计算命令的产物同样随进程消失。
- 规格文档与代码矛盾已达 5 处（`spec.md:36-39/53-57` 命令数、`:174 FR-017` 不读输入文件、`:169` 不渲染取消按钮、`:147` 并发被拒、`:202` 不做上传）。

### 8.6 测试覆盖

已有：路径穿越/绝对路径拒绝（`test_web_core.py:1303,1371,1478-1493`）、删除守卫（`test_web_jobs.py:922-976`、`test_web_routes.py:2864-2916`）。

缺失：Origin/Host 校验、`--runs` 复用的数据安全、页面是否提示"产物会消失"。

---

## §9 产品缺口（MD 用户视角）

### 9.1 用户旅程：500 ns 跑完 → 论文里的图与数

| # | 用户要做的事 | DIT 覆盖 | 体验 |
|---|---|---|---|
| 1 | 判断 RMSD/Rg 平衡平台 | `xvg_show`/`xvg_compare` + `-b` | 能干活；`-b` 是行号不是时间 |
| 2 | RMSD/RMSF/Rg/SASA/氢键时序 | 全覆盖 | 全项目最好的一段 |
| 3 | 氢键 occupancy（逐条概率） | 无，只能 `xpm2csv` 后自己算 | 断点 |
| 4 | DSSP 二次结构 | `dssp` → xpm/xvg → `xpm_show` | 能用但脆：三步链路、只认 gmx2023 格式 |
| 5 | DCCM | `dccm_ascii` + `xpm_show` | 能干活 |
| 6 | PCA 投影散点 | `xvg_show_scatter -c 1,2` | 能干活 |
| 7 | FEL/FES | 只能读现成 xpm | **断点**：不能从 PC1/PC2 生成 |
| 8 | "这个数 ± 多少" | `xvg_ave` 给 mean/std/SE | **能用但算错**（§6.1） |
| 9 | 块平均 / 统计低效因子 | 无 | **最大断点** |
| 10 | 多副本比较 | `xvg_ave_bar` 柱均值±SE | 部分：丢了时间轴 |
| 11 | 拼成 Figure 1 | 无 panel | **断点** |
| 12 | 留痕/复现 | 无 provenance | 断点，与自述定位冲突 |

### 9.2 缺口排序（价值 / 成本）

| 缺口 | 需求强度 | 成本 | 契合 xvg/xpm 语义 | 边界 |
|---|---|---|---|---|
| 自相关感知误差 + 块平均 | 很强 | S | 极契合 | 无人做好 |
| 任意两列 → 2D 直方图/FES → xpm | 很强 | S | 极契合 | `gmx sham` 格式极挑；cpptraj 要拓扑 |
| 多副本 mean±std 带 | 强 | S | 契合 | 无对手 |
| provenance + `--json` | 强（agent 场景） | S | 契合 | 无对手 |
| 批量/glob + 配方文件 | 中强 | M | 契合 | shell 能凑，agent 不好用 |
| 列间算术（差/比/单位） | 中 | S | 契合 | 唯一现成算术是硬编码的 `xvg_energy_compute` |
| panel 拼版 | 中强 | M | 边缘 | ImageMagick/PPT 能做但走形 |
| `--csv` 全覆盖 | 中 | S | 契合 | 现在只有 6 条命令有 |
| 接触图/聚类/从轨迹算 RMSD | — | L | **不契合** | MDAnalysis/ProDy/cpptraj 已做好且要拓扑 |

### 9.3 定位判断

**用户为什么选 dit**：不是对抗 `gmx`（GROMACS 没有 xvg 查看器），也不是对抗 MDAnalysis/MDTraj（要拓扑+轨迹，不是竞品），而是对抗"每次自己写 20 行 matplotlib"。真正不可替代的只有三处：`xvg_energy_compute`（MM/PBSA 分解，硬编码 5 列）、`xvg_rama`（区域统计）、`dssp`/xpm 格式互转。

**这个理由正在变弱**：AI 已能一句话生成 matplotlib 脚本，"省下 20 行"不再值钱。如果定位仍是"更好用的画图工具"，可视化已经输给 matplotlib/plotly。

**建议的定位**：MD 结果文件的**统计与语义正确性层**——算对（块平均、FES、occupancy）、输出对（JSON/CSV/provenance）、拼对（panel）。这恰好是 agent 最需要、脚本最难自证的部分。

---

## §10 工程卫生

### 10.1 发布物（H-01）**【复核】**

```
$ unzip -l dist/*.whl | grep -E "console.html|.pyc"
  1436  DuIvyTools/DuIvyTools/__pycache__/__init__.cpython-312.pyc
  5983  DuIvyTools/DuIvyTools/__pycache__/skills.cpython-312.pyc
 10656  DuIvyTools/DuIvyTools/web/templates/console.html
  1325  DuIvyTools/__pycache__/__init__.cpython-312.pyc
$ unzip -p dist/*.whl '*/METADATA' | head -2
Name: DuIvyTools
Version: 0.7.0
```

- `console.html` 在 commit `4451170` 已删除，`Tests/web/test_web_routes.py:2702` 还在断言它不该存在——但 wheel 里仍然有。
- 机制：`setup.py:108` 的 `package_data` 用 `"DuIvyTools/*"`、`"DuIvyTools/DuIvyTools/*"` 目录 glob，distutils 展开时把 `__pycache__` 一起走进去；`BuildPyWithSkills._clean_stale_target` 只清 skills 目录，`build/lib` 其余内容被 `bdist_wheel` 原样复用。
- `Name: DuIvyTools` 与文件名 `duivytools-0.7.0` 不一致 → `pip install` 后与后来 `name="duivytools"` 的构建**并存**，`pip list` 重复、`pip uninstall` 只删一个。

### 10.2 版本与依赖（H-02、H-03、H-04）

- `__version__` 只在 `setup.py:79`；运行时不暴露。手写 `0.7.0` 的位置共 **12 个文件**（`DIT.py:132` 的 ASCII banner、`DuIvyTools/__init__.py`、`docs/conf.py`、`docs_en/conf.py`、`docs/DIT.md`、`docs_en/DIT.md`、`README.md`、`CHANGELOG.md`、`SKILL.md`）。
- 无 `python_requires`（wheel METADATA 确认无 `Requires-Python`）。
  - **更正**：子审计曾判断"代码实际要 ≥3.10"。主审复核认为**不成立**：`web/core.py:263` 的 `ParamSpec` 是本地 dataclass，不是 `typing.ParamSpec`；`core.py:40` 有 `from __future__ import annotations`，`str | os.PathLike` 全是延迟求值的注解。真正的问题只是"没声明下限"。
- `INSTALL_REQUIRES` 含 `argparse`（setup.py:54）与 `httpx`（setup.py:62，仅测试用）。前者会尝试安装 PyPI 上的 Python 2 时代 backport；CPython 默认 `sys.path` 中 stdlib 先于 site-packages，通常不会 shadow，但依赖声明本身是错的。
- 5 个科学库不锁版本；Web 5 个依赖进 base install，使 `pip install` 从 ~374 MB 涨到 ~392 MB。

### 10.3 测试（H-06 相关）

- 46 文件 / 1,557 个 test / 26,375 行；Web 占一半。
- **没有跨引擎一致性测试**：`Tests/visualizer/` 6 个文件各测各的。
- gnuplot 用例在 `shutil.which("gnuplot")` 缺失时 skip（`test_gnuplot.py:808,846,882`）→ CI 会无声丢掉整个引擎。
- CLI 退出码只有散落的 `pytest.raises(SystemExit)`，没有集中契约表。
- `TEST_REQUIRES` 整段注释掉，`pip install -e .[test]` 不装 pytest。
- `.pytest_cache/v/cache/lastfailed` 里还留着 2026-12-11 的失败记录。
- fixtures 22 MB / 38 文件，可离线跑。

### 10.4 文档（H-05、H-09、H-10）

- `docs/conf.py:32` `extensions = ['recommonmark', ...]`；`recommonmark` 已于 2021 年归档。
- `conf.py:63` 的 `source_parsers` 在 Sphinx 5.0 已移除；本机 Sphinx 9.1.0 配置注册表里已无该键。
- 三份 `.readthedocs.yaml`（root / docs / docs_en），RTD 只读根目录那份 → **`docs_en` 永不构建**：zh 1285 行 vs en 981 行；`docs/static` 49 张 12 MB vs `docs_en/static` 3 张 768 KB。
- 命令表：README、`DIT.py:89`、`docs/DIT.md`、`docs_en/DIT.md` 四处基本一致（27 条 + web），唯一缺口是 `skills` 子命令未进任何命令块。

### 10.5 仓库（H-07、H-08、H-13）

- 350 个 tracked 文件里**没有** build/dist/egg-info/.pyc/.pytest_cache——污染只在工作树，没进历史。**【复核】**
- `.gitignore:12` 拼成 `.pytest_cash/*`；`git check-ignore -v .pytest_cache` 之所以生效，是因为 pytest 自己写了 `.pytest_cache/.gitignore`。
- 缺通用 `__pycache__/`、`*.pyc`、`*.whl`、`docs_en/_build`。
- `DuIvyTools_old/` 6,743 行、14 文件仍在工作树；`find_packages()` 实测 6 个包，legacy 未被收、也未被 `package_data` 塞进 wheel（此前担心的那条不成立）。
- `Tests/_deprecated/` 55 MB 旧 PNG，靠 `conftest.py:38` 的 `collect_ignore` 不运行。
- 仓库 141 MB（.git 约 32 MB）。

---

## §11 根因分析

把 60 多个缺陷归并，只剩四条根因：

### 11.1 应用写成了库，又被当工具用

`log.error()` 直接 `sys.exit()`；parser 出错也 `sys.exit()`；`import` 时改 root logger；`print` 当返回值。于是：
- Web 不能复用 parser → 重写 2,953 行 `inspect.py`；
- Web 不能信退出码 → 正则嗅探日志；
- agent 不能嵌入 → 一调用就可能被杀进程。

**这是一个根因，不是五个缺陷。** 修 `DITError` + 顶层退出码映射，能同时消掉 §3.5 表里的五行。

### 11.2 命令契约没有单一真值

44 个全局 flag + 每命令各自读取 = 契约不存在，只有"惯例"。惯例靠 5 处文档维护，必然漂移。**修法是声明式规格 + 生成**，不是继续写文档。

### 11.3 复杂度投在了错误的维度

- 渲染维度：5 个引擎、3,647 行、50 个分支、350 格参数矩阵 → 换来的是"换个引擎还是那些图"。
- 分析维度：0 行块平均、0 行 FES 生成、0 行 panel → 换来的是"数不可信、图拼不起来"。
- Web 维度：19.3k 行、780 测试 → 覆盖 27 命令，但产物会消失、无认证、与 CLI 两套语义。

### 11.4 没有护栏

无 CI、无 lint、无跨引擎测试、无 CLI 契约测试。上面所有 P0 都能在第一次 CI 里被发现（退出码断言、wheel 文件清单 golden、`dit --json` schema 校验）。

---

## §12 改进提案

### 12.1 极简 = 单一真值（对应 11.2）

把命令定义收敛成一份声明式规格：

```python
@command("xvg_show", family="xvg", accepts=("xvg",), summary="画全部数值列")
params = (
    P("input",   "-f",   nargs="+", required=True, accept=".xvg", tier="data"),
    P("columns", "-c",   kind="int_list", default="all",          tier="data"),
    P("xmin",    "-xmin", kind="float",                            tier="label"),
    ...
)
```

生成物：

| 产物 | 现状 | 规格化后 |
|---|---|---|
| 严格 argparse 子命令 | 全局 44 flag | 每命令白名单，越界 exit 2 |
| `dit <cmd> -h` | 类 docstring | 生成 |
| `data/docs/*.json` | 31 个手写 | 生成 |
| Web 表单 schema | `core.py` 手写 | 生成 |
| SKILL 参考表 | 手写 | 生成 |
| JSON Schema | 无 | 生成 |
| shell 补全 | 无 | 生成 |
| MCP tool 定义 | 无 | 生成 |

**收益**：删 ~1.5k 行手写重复；加一个参数的边际成本从"6 个 kwargs + 5 个 visualizer + 3 处文档"降到 1 行。

### 12.2 优雅 = 库化（对应 11.1）

- `DITError`，`main()` 顶层映射退出码（2=用法错，3=运行失败）。
- 命令返回 `Result(artifacts, stats, warnings)`。
- `--json` 信封：`{"ok": true, "command": ..., "inputs": [{"path", "sha256"}], "outputs": [...], "stats": {...}, "warnings": [...]}`。
- `write_output(path, policy="version|overwrite|fail")` 统一 5 份改名逻辑。
- `FileParser` 提供 header-only API，`inspect.py` 复用，删除第二套解析。
- 日志走 stderr、尊重 `NO_COLOR`、不 `basicConfig`。

### 12.3 引擎收敛（对应 11.3）

**建议**（待议，见 §14）：matplotlib（发表）+ plotly（交互 HTML）+ term（终端）为主；gnuplot 冻结；plotext 评估去留。

**无论去留都必须做的**：
- 统一 `render(kind, engine)` 分发表，删 9 份 if/elif。
- capability 表进代码：不支持的参数一次性 warn，支持才进 kwargs。
- `savefig(bbox_inches="tight", metadata={"Software": None})`。
- mplstyle 补 `pdf.fonttype/ps.fonttype: 42`、`svg.fonttype: none`、`savefig.dpi: 300`（nature/science）。
- 新增 `--figsize/--dpi`、`--xtick_rotation`。

### 12.4 五个新能力（对应 11.3）

| 能力 | CLI 形态 | 价值 | 成本 |
|---|---|---|---|
| 可信误差 | `dit xvg_ave -f rmsd.xvg -c 1 -b 5000 --block 100 --json` → `{mean, se_iid, g, tau, se_corrected}` | 审稿必填的"±" | S |
| FES 生成 | `dit xvg_fes -f pc1.xvg pc2.xvg -c 1 1 -al 120 --T 300 -o fes.xpm` | FEL 是头图；现在只能读 | S |
| 多副本带 | `dit xvg_rep -f "r1.xvg,r2.xvg,r3.xvg" -c 1 --band std` | 三副本是底线 | S |
| 拼版 | `dit panel -f a.png b.png c.png d.png --grid 2x2 -l (a)(b)(c)(d)` | 论文图必须拼 | M |
| provenance | `--stamp` → 图角标 + PNG tEXt / PDF keywords + `.json`（命令、输入 sha256、版本、时间） | "可复现"变可检查 | S |

### 12.5 明确不做

轨迹/拓扑读取、聚类、接触图、从 xtc 算 RMSD、MSM——MDAnalysis / MDTraj / cpptraj / PyEMMA 已做好且需要拓扑。抢过来是灾难。

---

## §13 路线图（提案，未承诺）

| 阶段 | 内容 | 人日 | 验收标准 |
|---|---|---|---|
| **P0 契约修复** | C-01 退出码、C-02 参数白名单、`--version`、C-03 `-o` 策略、C-10 `--json`；顺手 E-04/E-05/C-05/C-06 | 3–5 | 27 命令 smoke 矩阵：退出码 / JSON / 产物路径全部可断言 |
| **P1 真相归一** | 命令规格单一源；`FileParser` header API；help/docs/web/skill 生成；删 4 套重复 | 10–15 | 加一个 flag 只改 1 个文件 |
| **P2 科学能力** | S-01 块平均+τ、S-02 半窗、FES、replica band、panel、stamp | 10–15 | 论文级图与数，`--json` 可核对 |
| **P3 agent 原生** | JSON Schema、`dit mcp`、`--manifest`、`--dry-run`、batch recipe | 5–8 | 一次对话可复现整条分析链 |

顺序不可换：P2 的输出如果仍建立在"退出码 0 + 静默忽略"上，等于把错误做得更漂亮。

---

## §14 删除 / 冻结 / 合并清单（**待议，未采用**）

> **状态说明（2026-12-16）**：用户明确表示不赞成删除 plotext、gnuplot 等功能。以下仅为审查所得建议，**尚未获得采用**。在用户逐项确认之前，不得据此删除或停用任何代码。

| 对象 | 审查建议 | 理由 | 当前状态 |
|---|---|---|---|
| plotext 引擎（217 行 + 4 处特判） | 删 | 4/10 图型、`-o` 不产文件、3D/contour 静默退化；term 已覆盖 | **保留（用户保留意见）** |
| gnuplot 引擎（925 行） | 冻结（只修注入） | 需外部二进制、`-ns` 语义相反、stderr 即退出 | **保留（用户保留意见）** |
| `mdp_gen` | 移出到 DuIvySkills | 只复制 6 个静态模板，与 gmx 版本漂移 | 待议 |
| `find_center` | 修 PBC 并支持 pdb，否则删 | 真实需求是 `gmx select` | 待议 |
| `xpm_merge` / `ndx_add` / `ndx_split` | 评估后合并或删 | 用途窄 / `gmx make_ndx` 是标准路径 | 待议 |
| `xvg_show` + `xvg_compare` | 合并（`-c` 可选） | 头号误用来源 | 待议 |
| `DuIvyTools_old/`（6,743 行） | 清出工作树 | 不发布、无 import | 待议 |
| `Tests/_deprecated/`（55 MB） | 清出 | `collect_ignore` 不运行 | 待议 |
| Web 功能扩展 | 冻结，只修 W-01/W-02/W-03 | 成本中心，不是护城河 | 待议 |

**如果最终保留多引擎**，最小必做项是：统一分发、capability 表、跨引擎一致性测试、gnuplot 转义。这样保留的成本才可控。

---

## §15 决策记录

| 日期 | 决策 | 说明 |
|---|---|---|
| 2026-12-16 | 审查报告采纳为后续工作的输入 | 用户："大部分我认为都合理" |
| 2026-12-16 | **不赞成删除 plotext / gnuplot 等功能** | 用户原话："不太赞成删除plotext和gnuplot等功能"。§14 全部条目转为"待议/保留" |
| 2026-12-16 | 先忠实记录，再逐步优化修复 | 用户："你先忠实记录，我们后面一步步来优化和修复" |
| 2026-12-18 | **Phase 0 / Phase 1 按批准范围完成并推送** | `phase0/engineering@4a5422b` 与远端同步；CI run `50274851010` 全绿（Python 3.11/3.12/3.13 + wheel）；`dev` 未合并（仍 `55edf66`）；详见 §17 与附录 D |
| 2026-12-18 | **用户硬规则：“科学方法不改变”是后续开发的安全阀** | 工程修复不得改变科学事实的处理结果；科学 bug 修复与新科学能力须单独列出、经用户明确批准、配独立基线测试与前后差分验证；详见 §18 |
| 2026-12-21 | **A1 裁决：`xvg_ave` 的 Std.Err 保持原样** | 经 MD 文献/工具调研，`std(ddof=1)/√N` 是 MD 通用惯例且 DIT 设计如此；不作为 bug、不改公式/输出；审查报告中 S-01/“统计是错的”相关表述按 §19 更正 |
| 2026-12-21 | A2 / A3 / A5 初步状态（已被下方 A2/A3 最终裁决取代） | A2 `-smv CI` 与 A3 trailing 滑动平均窗口对齐属同一问题，待后续讨论（初步方向：必须保持 trailing、可讨论包含当前帧；A2 后续可增加 SD/SE 参数选项；均未实施）；A5 `--json` 另排期。详见 §19 |
| 2026-12-21 | **A3 裁决与实施：标准 trailing 含当前帧** | 用户确认“需要包含当前帧”。改为 pandas rolling（`min_periods=windowsize`）：前 `ws-1` 个 NaN，`i >= ws-1` 为 `mean(data[i-ws+1:i+1])`，覆盖首尾所有行；保留返回类型/校验/`calc_CI=False` 形状/零宽度 CI NaN/NaN 窗口语义。实现 commit `858e19a` 已推送，CI run `50725073884` success；详见 §20 |
| 2026-12-21 | **A2 裁决与实施：新增 `-smv SD`/`SE`，CI 不变** | 用户确认：原 `CI` 内容不变；新增 `SD = mean ± 1×std(ddof=1)`、`SE = mean ± 1×std/√ws` 带；SD/SE 只画带不叠 origin；零宽度 SD/SE `high=low=mean`，CI 保持 NaN；CSV 沿用 `mvave,high,low`；仅 `xvg_compare`/`dat_show`/`agr_show` 生效；Web `showMV` choices 与文档/命令 docstring 同步；详见 §20 |
| 2026-12-21 | **Phase 2（A3/A2）对抗性审查与返工完成** | 3 路独立对抗性审查（科学语义/旧新差分/契约文档测试）+ 主审复核；发现数值精度、Web 依赖、文档同步问题并返工修复；终审 **PASS**，除 A3/A2 批准语义外无额外科学语义变化；详见 §20 |
| 2026-12-21 | **用户裁决：A4-1～A4-4 均为设计特性/合理方法学行为** | `xvg_ave` 含 X 列、NaN/单行→nan、`xvg_ave_bar` 副本间 SE、负 `-b/-e/-dt` 倒序切片均为有意设计；不修改、不再讨论；手册/技能已标注；详见 §21.1 |
| 2026-12-21 | **用户裁决：Phase 2 其余项均不修复、范围冻结** | `-c -1` 倒数第一列为设计语言；C-07/C-08/C-09/C-11～C-14、S-03～S-13、E 系列渲染/安全细节等不再作为 bug/待办；§20.5 预存项亦不再反复提示；详见 §21.2 |
| 2026-12-21 | **新科学能力提案全部否决/搁置；A5 待议** | `xvg_fes`、`xvg_rep` 否决；`panel` 暂缓；`--stamp` 不需要；项目成熟需克制，不再主动提议；A5 `--json` 待用户思考，暂不推进；详见 §21.3 |
| 2026-12-22 | **A5 裁决与实施：`--json` 仅输出 stdout** | 用户确认：仅 `xvg_ave`/`xvg_ave_bar` 支持 `--json`；JSON 直接输出 stdout，不通过 `-o` 写文件；`-o`/`--csv`/`-ns`/绘图/默认文本表不变；实现 commit `83df521` 已推送，CI run `51007027882` 全绿；详见 §22 |
| 2026-12-24 | **用户裁决：MCP 永久否决；图片 metadata 路线否决** | 用户明确“永远不会做 MCP，MCP 永远不如 CLI 程序好”，`dit mcp` 从一切路线图永久移除；改图片元数据的追溯路线同样否决（易被剥离、改变文件字节、跨格式不一致）；详见 §23.1 |
| 2026-12-24 | **`.dit` 自动追溯文件实施** | 每命令执行且实际写出≥1 个输出文件时，自动在主输出同目录写 `<主输出>.dit`（严格 JSON schema v1：绝对路径、SHA-256、argv/cwd、结果/告警/错误、版本/git/环境）；无输出不生成、无新 CLI 参数、不改既有产物/退出码/stdout；实现 commit `3071f4f` 已推送，CI run `51543256194` 全绿；详见 §23 |
| 2026-12-30 | **`.dit` 对抗性审查与返工完成** | 三路独立审查：科学/数值正确性 PASS，工程/契约/边界 FAIL；用户要求修复全部问题；返工 commit `d11603e` 已推送，CI run `52726940204` 全绿；测试 2911 passed + 1 已知 gnuplot 环境失败，3.13 1506 passed；清理审查临时产物完成；详见 §24 |

---

## §16 更正、存疑与未验证

### 16.1 主审对子审计的更正

| # | 子审计断言 | 复核结论 |
|---|---|---|
| 1 | 工程卫生：代码实际需要 Python ≥3.10（`web/core.py:2190` 的 `ParamSpec \| None`，且无 `from __future__`） | **不成立**。`ParamSpec` 是 `core.py:263` 的本地 dataclass；`core.py:40` 有 `from __future__ import annotations`。真正问题是**没声明** `python_requires` |
| 2 | 渲染：ieee/nature/science 都未设 `savefig.dpi` | **部分不成立**。`ieee.mplstyle:5` 与 `DIT.mplstyle:23`、`colorblind` 都有 `savefig.dpi: 300`；缺的是 `nature` / `science` |

### 16.2 存疑（代码推断，未运行验证）

- `-dt 0` 触发 `ValueError: slice step cannot be zero`。
- `-f a,b` 的 `TypeError`。
- plotly 无头环境 `figure.show()` 是静默还是拉起浏览器。
- gnuplot 多组 bar 是否重叠绘制。
- plotly `symbol=i` 在 `i>32` 的 JS 侧行为。
- `.Nonef` 在浏览器是抛错还是静默回退。
- iTerm2 / Warp / Windows Terminal 的实机表现（文档自认未实测）。
- `dit -h` 与 `dit help` 的确切输出（未运行）。

### 16.3 未验证

- pytest 实际通过率（未运行）。
- 大数据集性能。
- 文档能否在 RTD 上构建（`recommonmark` 与 Sphinx 版本兼容性未实测）。
- 第三方依赖的真实安装行为（未 `pip install`）。

---

## §17 后续执行记录：Phase 0 与 Phase 1（2026-12-18）

> 本节为原审查报告（§0–§16，审查基线 `dev@fb2d517` / v0.7.0）之后的执行补充，不改写原报告的历史结论；原始审查发现保留原编号（C/S/E/W/H 等）以便追溯。

### 17.1 当前交付状态

| 项 | 状态 |
|---|---|
| 工作分支 | `phase0/engineering` @ `4a5422b`，已推送并与 `origin/phase0/engineering` 同步 |
| CI | GitHub Actions run `50274851010` 全绿：`tests (3.11)`、`tests (3.12)`、`tests (3.13)`、`wheel` 四个作业均 success |
| 工作树 | 干净；`git diff fb2d517..HEAD --check` 通过（无尾随空白问题） |
| 版本 | `0.8.0`；`DuIvyTools/DuIvyTools/version.py` 为版本单源，banner、`--version`、`setup.py`/wheel 元数据、Sphinx conf（运行时读取 `version.py`）均为 0.8.0 |
| `dev` | **未合并、未改动**，仍为 `55edf66`（仅含引用统计文档 + 二维码修复；RTD 当前仍为 0.7.0 手册） |
| 发布 | 未打 `v0.8.0` tag、未发布 PyPI；合并 `dev`/tag/发布待用户决定 |
| 安全阀 | 本报告 §18 已写入用户“科学方法不改变”硬规则；工程改动受科学基线测试 + 前后差分验证约束 |

### 17.2 Phase 0 执行结论（契约与发布工程）

**范围**：按用户批准的子集实施，对应本报告 C-01、C-02、`--version`、E-04/E-05/C-05/C-06 等；**未包含** C-03（`-o` 输出存在时的策略）与 C-10（`--json` 机器可读输出），留待后续决策/Phase 2–3。

**落地内容**（提交清单见附录 D）：

- **退出码契约**：成功 `0`；命令级运行期错误 `1` 并在 stderr 输出 `Error -> ...`；用法/参数错误 `2`（未知命令、命令不接受的选项、未知选项/`invalid choice`、参数取值错误如 `-c abc`/`--x_precision -1`、`--version`/`-V` 带多余参数等）。派发前的选项拒绝先于 `Parameters` 取值转换（因此 `xvg_show -c abc` 报告不支持 `--columns` 而非列解析错误）；exit 2 可输出 `Error -> ...`（派发拒绝/参数校验）或 argparse 的 `error: ...`。
- **逐命令选项白名单**：`cli_schema.py` 为唯一选项契约表；`Tests/test_cli_contract.py` 以**方法级 AST 可达性**（沿 MRO 追踪命令实际调用的 `self.<method>` 与传 `parm` 的 helper）重新推导并比对。`-eg` 仅绘图命令与 `show_style` 可用；父类残留选项与短选项粘连写法（`-c1`、`-lfoo` 等）均会被拒绝；长选项禁止缩写（`allow_abbrev=False` 覆盖主 CLI、`dit web`、`dit skills`）；`prog="dit"` 使脚本/安装模式的 usage 与错误前缀一致。
- **Web / 技能错误通道**：`web/jobs.py` 的 `_settle_locked` 在 0/非 0 退出时优先取日志 `Error ->`/`CRITICAL ->` 行作为失败原因，无失败行回退退出码措辞；`failed_via_log` 表示原因来自日志失败行；`dit web` 缺依赖与 `dit skills` 命令级错误统一 stderr `Error -> ...`（exit 1）。
- **发布工程**：`version.py` 单源；`setup.py` 显式 `package_data`、`BuildPyWithSkills._prune_stale` 清理旧 `build/lib`、`python_requires>=3.11`、`matplotlib>=3.10`、`plotext<6`、`[test]` extra 含 pytest/httpx/setuptools、移除运行时 `argparse`/`httpx`；`.gitignore` 修正；`.github/workflows/ci.yml` 3.11/3.12/3.13 矩阵 + wheel 内容校验；`dssp -o` 保留点、输出冲突时三文件统一 `<base>_<timestamp>` 基名。
- **文档/技能/发布说明**：中英文手册、README、CHANGELOG、`skills/duivytools-skills/**` 同步 0.8.0 契约；`dit -h` / `xpm_show -h` 摘录与真实输出一致；引用统计与二维码修复随 `dev` 合并进入本分支。
- **科学行为基线**：新增 `Tests/test_science_baseline.py`（24 项）：独立公式重算 + 固定 fixture 数值锁定 XVG `calc_ave`（ddof=1/ste/slice）、`calc_mvave`（trailing 窗口/正态 CI）、列解析、`xvg_ave`、`xvg_combine`、`xvg_energy_compute`、XPM 解析/diff/merge/转换、DAT/AGR、dssp 映射、dccm、find_center、ndx_add/ndx_split 等当前科学语义。

**两阶段深入对抗审查（3 路独立审查 + 主审逐条复现）确认并修复的问题**：

| 编号 | 严重度 | 问题（修复前实测） | 处理结果 |
|---|---|---|---|
| H1 | High | 继承白名单过宽：`xvg_box_compare` 静默接受 8 个父类专属选项（`confidence,csv,legend_location,legend_ncol,showMV,windowsize,xplus,xshrink`），`-csv` exit 0 但不写文件；`xvg_show_distribution` 同理 7 个 | 改为方法级可达性推导，移除两命令 15 个选项；负向测试锁定 |
| H2 | High | 短选项粘连绕过校验：`xvg_show -c1`、`xvg_ave -lfoo` 等 exit 0 并静默忽略（`-c 1`/`-c=1` 才 exit 2） | 按 argparse 规则识别粘连值，与空格写法一致校验；补测试 |
| M1 | Medium | 14 个非绘图命令接受但完全忽略 `-eg`（如 `xvg_ave -eg gnuplot` exit 0 输出不变），与文档“只接受实际读取的选项”矛盾 | 白名单移除 14 个命令的 `engine`；文档/技能同步为拒绝 exit 2 |
| M2 | Medium | 版本元数据残留：`docs/conf.py`、`docs_en/conf.py` 仍 0.7.0（RTD `<title>` 显示 0.7.0）；`__init__.py` docstring v0.7.0；`skills/README.md` v0.7.x；顶层 `__init__.py` 仍描述 v0.5/dito | Sphinx conf 改为运行时读取 `version.py`；包 docstring/技能 README 更新；`test_version.py` 扩展覆盖 |
| M3 | Medium | 退出码/错误文案与文档不一致：`xvg_compare -c abc`、`xvg_show --x_precision -1` 原 exit 1；未知命令 `dit bogus` exit 1；`skills` 错误前缀 `Error:`；`mdp_gen -c` 误提示改用 `xvg_compare` | 参数取值校验改 exit 2；未知命令/额外 `--version` 参数 exit 2；错误前缀与列建议统一；派发拒绝先于取值转换 |
| M4 | Medium | `xpm_show` 帮助/docstring 仍写 4 引擎（漏 term）、`-m` 列 `imshow`（实际 exit 2）、gnuplot 默认模式写错；手册粘贴的 `dit xpm_show -h` 非真实输出；`ndx_show` docstring 仍写单文件；`dit -h` 摘录与真实输出有小差异 | 修正 docstring/手册/摘录（gnuplot 实际为 imshow 默认、`-m pcolormesh` 落到 imshow）；文档测试按真实输出与跨 Python 3.11–3.13 稳健比较 |
| Low/Nit | Low | `dispatch_visualizer` 的 `on_error` 未约定必须抛异常；头解析双导入路径类身份不同；引擎分发测试缺口；Web 顺序测试只做集合比较；`test_doc_consistency` 仅结构检查；`web/core.py` dssp 过期注释；`web/jobs.py` 多行错误；`allow_abbrev` 未覆盖 web/skills；`[test]` extra 为空；引用 CSV CRLF；`dit nope -h --bogus` 返回 0；文档测试在 Python 3.13 失败等 | 均修复并补测试/说明（仅 web 作业多行错误仍只取首条失败行，属现有设计极小限制，保留记录） |

**Phase 0/1 深入审查总评**：修复前 Phase 0 契约/文档/版本为 FAIL（存在上述 2 High + 4 Medium），Phase 1 为 PASS（无 High/Medium），累积科学冻结 PASS；完成修复后全部 PASS，CI 全绿。

**Phase 0 遗留（未做/需用户决策）**：

- C-03 输出策略（`-o` 已存在时自动加时间戳 vs 报错/覆盖）；C-10 `--json` 机器可读输出；
- 既有科学 bug 按用户指示**未改**：`-c -1` 负列索引静默选末列（`FileParser/xvgParser.py` 仅检查上界）；`xvg_rama` 多图输出文件名仍用 `split(".")[0]` 截断点（`Visualizer_matplotlib.py:590`）；
- 原审查 S-01～S-10 等既有科学语义问题留待 Phase 2 逐项批准处理（不得静默修改，见 §18）；
- 基线测试覆盖扩展（命令级选列/绘图数值等）留待后续；
- `v0.8.0` 合并 `dev`、tag、PyPI/RTD 发布尚未执行。

### 17.3 Phase 1 执行结论（真相归一）

**范围**：按用户批准的四项实施，明确要求不改变科学行为。

- **P1-A 解析器归一**：将 `web/inspect.py` 原有容错头部读取（`FileHeader`、5 个 `parse_*_header` 及相关正则/helper）原样搬移到 `DuIvyTools/DuIvyTools/FileParser/headers.py`，`web/inspect.py` 保留策略/校验并改为导入（净减约 740 行）；严格 `FileParser` 解析器类一行未动；`Tests/test_header_api.py` 锁定 header API 与严格解析器在 fixture 上的一致性、容错性与导入路径 payload 等价。
- **P1-B 命令元数据单一索引**：`cli_schema.py` 新增 `COMMANDS`、`COMMAND_FAMILIES`、`COMMAND_SUMMARIES`、`format_command_index()`；`DIT.cmds`/`cmds_infos` 由其派生，输出与旧版逐字节一致；`Tests/test_command_index.py` 锁定顺序/家族/摘要/Web 命令集合与 UX 顺序。
- **P1-C 引擎分发归一**：模块级 `dispatch_visualizer(parm, mapping, kwargs, on_error, ...)` 替换重复逐引擎 if/elif 阶梯（`self.parm.engine ==` 50→12，`amberHelpers` 5→0），类选择、kwargs、`.final(output, noshow)`、`xvg_rama finalize=False`、`xvg_box_compare`/`xpm_show`/`dat_matrix` 特殊分支与错误文案均保持等价；`Tests/test_engine_dispatch.py` 扩展覆盖全部引擎/mode/特殊分支并验证 `on_error` 契约。
- **P1-D 文档漂移清理与一致性测试**：补两本手册 `ndx_show` 小节；修正 dssp 三输出与 `-o`、show_style 文件名、find_center AllAtoms、`RectBivariateSpline`、banner `Agent: skills`、xpm_show/ndx_show 帮助与 gnuplot 模式等文档事实；`Tests/test_doc_consistency.py` 校验命令索引逐行、`dit -h`/`xpm_show -h` 摘录与真实输出、版本标题、`dit <cmd>` 引用；`docs/static/citations/duivytools_citations.csv` 转 LF。

**独立验证结论：科学行为冻结 PASS**：

- 解析器搬移：41 个搬移定义 AST 与旧 `web/inspect.py` 逐定义一致（仅 5 个函数改名）；6000 个确定性随机输入 + 36 个构造文件 × 6 命令 + 35 个 fixture × 7 命令的 payload 对比 0 差异；严格解析器类零改动。
- 引擎分发：旧树 vs 当前树 272 个（命令 × 引擎 × mode）组合差分 0 差异，覆盖类选择、kwargs、final、CSV 写出、错误文案/异常类型。
- 命令索引：`COMMANDS`/`format_command_index()` 与旧 `DIT.cmds`/`cmds_infos` 逐字节一致。
- 累积差分：修复前基线 vs 当前版本，数据文件/CSV、确定性 PNG 像素、Plotly HTML、50 项 `web.inspect` payload 一致；差异仅为有意修复的帮助/错误文案与既有非确定性（box 随机抖动、`show_style` `os.listdir` 顺序、gnuplot PID、时间戳/UUID）。
- 全量测试：本地修复后 `2791 passed, 1 failed`（唯一失败为本机 gnuplot 6 环境既有问题，CI 上全过）；CI 3.11/3.12/3.13 全绿；干净 wheel 构建/隔离安装验证通过。

**Phase 1 遗留**：

- 原 P1 提案“声明式规格自动生成 help/docs/web 表单/skill”只完成命令索引与一致性测试；`web/core.py` 表单定义、`data/docs/*.json`（31 个）、命令 docstring、技能参考仍是受测试保护的手写副本，“加一个 flag 只改 1 个文件”尚未完全达成；可作为 Phase 1.5/工程项继续。

### 17.4 验证证据摘要

| 验证项 | 结果 |
|---|---|
| 全量测试（本地 3.12，修复后） | `2791 passed, 1 failed`（唯一失败 `Tests/visualizer/test_gnuplot.py::TestGnuplotExecution::test_run_file_creates_output` 为本机 gnuplot 6 既有环境问题，修复前基线同样失败；CI 3.11/3.12/3.13 均通过） |
| GitHub Actions CI（推送后） | run `50274851010`：`tests (3.11)`、`tests (3.12)`、`tests (3.13)`、`wheel` 全 success |
| Python 3.13 专项 | 本地 3.13.5 复现并修复文档测试（3.13 自动 dedent `__doc__`、argparse 选项行格式变化）；相关套件 155 passed |
| 前后行为差分 | 66 项 CLI 用例（数据/fixture/帮助/错误码/PNG 像素/Plotly HTML/`web.inspect` payload），归一化后 0 非预期差异；272 个分发组合与 6000 个解析器随机输入 0 差异（见 §17.3） |
| 干净 wheel | `duivytools-0.8.0`（111 文件），含 `FileParser/headers.py`、无 `.pyc`；`[test]` extra 含 `pytest`/`httpx`/`setuptools`；隔离 venv 安装后 `dit --version`=0.8.0、`dit -h`→`usage: dit`、`dit xpm_show -h`→5 引擎、`-c1`→exit 2、`skills --hel`→exit 2、`web --help`→0 |
| 文档/技能/版本 | `Tests/test_doc_consistency.py`、`test_version.py`、`test_skills.py`、`test_skills_install.py`、`test_cli_contract.py` 等全过；`git diff fb2d517..HEAD --check` 干净 |

### 17.5 下一步（对应 §13 路线图）

- **发布决策（待用户）**：将 `phase0/engineering` 合并至 `dev`（会触发 RTD 更新为 0.8.0 文档）、打 `v0.8.0` tag、按需发布 PyPI。
- **Phase 2**：A1 已裁决保持原样（§19）；A3（标准 trailing 含当前帧）与 A2（新增 `-smv SD`/`SE`，`CI` 不变）已获裁决并实施（§20）；A4-1～A4-4 经用户确认为设计特性/合理方法学行为（§21.1）；Phase 2 其余既有语义/渲染项经用户裁定不修复、范围冻结（§21.2）；新能力提案 `xvg_fes`/`xvg_rep`/`panel`/`--stamp` 已否决/搁置（§21.3）；A5 `--json` 已获批准并实施（2026-12-22，§22）；Phase 2 无剩余待办。
- **Phase 3（agent 原生）**：~~JSON Schema、`dit mcp`、`--manifest`、`--dry-run`、batch recipe~~。**2026-12-24 更新**：`dit mcp` 经用户**永久否决**（“永远不会做 MCP”）；C-10 `--json` 已按 §22 实现；追溯已改为 `.dit` 自动 sidecar（§23）；JSON Schema/`--dry-run`/batch recipe 未裁决、未排期，后续需逐项经用户批准后再议。
- **其他待议**：C-03 输出策略；§14 删除/冻结/合并清单（均未采用，plotext/gnuplot 等保留）。

---

## §18 后续开发安全阀：科学方法不改变（用户硬规则）

> **用户明确要求（2026-12-18）**：后续开发中，**科学方法不改变**——科学事实的处理结果不得改变。这是后续开发的**安全阀**，优先级高于工程便利、架构整洁与功能扩展。

### 18.1 规则本体

1. **科学行为冻结**：未经用户明确批准，任何改动不得改变数值结果、统计/误差/置信区间语义、滑动平均/平滑语义、列选择与索引约定、合并/差值/拼接/解析规则、绘图数据与坐标/色标/单位语义。
2. **工程修复只修“契约/工程缺陷”，不得夹带科学语义改动**：退出码、参数校验、报错文案、打包、CI、Web 失败展示、帮助/文档/技能同步、机械等价重构等，可以在**保持科学行为逐项等价**的前提下修复。
3. **科学语义改动必须单独列出、用户批准、可验证、可追溯**：修复既有科学 bug（如 `-c -1`、S-01 统计误差、S-02 半窗滞后）与新增科学能力（Phase 2/3 的 `xvg_fes`、`xvg_rep` 等）都属于科学变更，必须在任务包/issue/提交中单独标注，不得混入 refactor/perf/文档清理，也不得“顺手修”。
4. **批准前保留旧行为并诚实记录**：既有科学 bug 在用户批准方案前不改变默认行为（例如 §17.2 列出的 `-c -1` 与 `xvg_rama` 输出名问题）；不得因等待修复而静默修改。
5. **文档/技能不得先于代码改变科学语义声明**：帮助、手册、技能的科学语义描述必须与代码事实一致，并由一致性测试保护。

### 18.2 强制执行流程（任何后续开发）

1. **改动分类**：提交前判断是否涉及科学语义（`FileParser/` 数值/解析规则、`Commands/` 统计与数据处理、`Visualizer/` 数据映射与坐标/色标、`web/inspect.py` 元数据解析等）；默认视为“涉及”，除非能证明仅工程改动。
2. **基线先行**：工程改动前后必须运行/保持 `Tests/test_science_baseline.py`（24 项核心语义锁定）与现有全量测试；**不得删除、弱化、跳过或改写基线断言**来让新代码通过。
3. **前后差分验证**：涉及科学/绘图/解析实现的重构或修复，必须用旧版本基线（`git archive <baseline>` 或独立 worktree）与新版本在相同 fixture、相同环境下运行同一批命令，比较数据文件、CSV、PNG 像素、Plotly HTML/数据载荷、`web.inspect` payload；仅允许已知非确定性（随机抖动、`os.listdir` 顺序、时间戳/UUID/PID）差异，且须逐项说明。
4. **科学变更的额外要求**：
   - 独立推导基准期望值（不得用被测实现自证）；
   - 新增/更新 golden/基线测试；
   - 明确兼容策略（新选项/新默认/版本说明）；默认行为变更必须用户批准；
   - 更新文档、技能、CHANGELOG，并在 §15 决策记录追加决策。
5. **验收门槛**（缺一不可）：全量测试在 CI 3.11/3.12/3.13 + wheel 全绿；前后差分无非预期差异；独立对抗性审查通过；工作树/文档一致性检查通过；无越界修改。不满足不得合并到 `dev` 或发布。

### 18.3 当前锁定资产（安全阀的执行工具）

| 资产 | 作用 |
|---|---|
| `Tests/test_science_baseline.py`（24 项） | 锁定 XVG `calc_ave`/`calc_mvave`、列解析、xvg_ave/combine/energy_compute、XPM 解析/diff/merge/转换、DAT/AGR、dssp、dccm、find_center、ndx 等当前科学语义 |
| `Tests/test_header_api.py` | 锁定容错 header API 与严格解析器 fixture 一致性、容错性（不抛 `SystemExit`/`DITError`）与导入路径 payload 等价 |
| `Tests/test_engine_dispatch.py` | 锁定各命令 × 引擎的类选择、kwargs、`.final` 调用、finalize 特例与错误文案 |
| `Tests/test_cli_contract.py`、`test_command_index.py`、`test_doc_consistency.py`、`test_version.py` | 锁定 CLI 契约/选项白名单、命令索引、帮助与文档事实一致性、版本单源 |
| 独立差分方法 | 旧基线 vs 新版本运行同批命令/Payload 对比（§17.3–§17.4 所用方法，可按同样方式复现） |
| `.github/workflows/ci.yml` | Python 3.11/3.12/3.13 全量测试（自动跳过需要浏览器的 `Tests/browser`）+ wheel 内容检查 |

### 18.4 明确禁止

- 以“架构更干净/去重/性能/顺手修”为由改变数值、默认统计/平滑/解析结果或绘图数据；
- 修改、删除、跳过或弱化科学基线测试/差分结果以通过新代码；
- 在工程修复中夹带既有科学 bug 的默认行为变更；
- 伪造、隐瞒或绕过验证结果（科研诚信底线）；
- 未经用户批准合并 `dev`、打 tag、发布，或把科学变更推给用户。

### 18.5 适用范围

本安全阀适用于 **Phase 2（科学能力）、Phase 3（agent 原生）以及后续所有维护、重构、优化与发布**；Phase 0/1 的已完成记录作为本安全阀建立前的基线证据（§17.4），后续不得以“历史上已经改过”为由绕过本规则。

---

## §19 A1 裁决与更正（2026-12-21）：`xvg_ave` 的 `Std.Err` 是 MD 通用惯例且设计如此

> **用户裁决（2026-12-21）**：**A1 保持原样不动**。`xvg_ave` 的 Average / Std.Dev / Std.Err = `std(ddof=1)/√N` 是 MD 领域通用惯例，且是 DIT 的设计选择（**不是 bug**）；不得按原审查报告 S-01 的“统计是错的”去修改默认公式或输出。本报告 §0.2、§4.1、§6.1 中相关表述以本节为准。

### 19.1 被更正的原审查表述

- 原文 §0.2 第 3 条称“**统计是错的**：`xvg_ave` 的 Std.Err 与 `-smv CI` 把强自相关的 MD 轨迹当成独立样本，误差被低估数倍……”；§4.1 将 S-01 列为 P0 缺陷；§6.1 称 SEM 假设独立样本会低估不确定度并要求修正。
- **更正**：对 `xvg_ave` 而言，`std(ddof=1)/√N` 是 MD 论文/工具中的通用统计报告惯例，也是 DIT 明确的设计语义；原审查把它按“错误”列入 P0 并建议替换默认值，定性过重。保留的仅是方法学使用说明：该公式隐含独立样本假设，对强自相关时间序列不应被解读为严格不确定度——这是假设边界，不是实现错误，也不构成修改现有默认的理由。
- 原 S-01 中关于 `-smv CI` 的部分归入 A2，滑动平均窗口对齐归入 A3，均待后续与用户逐项讨论（§19.3），不在本裁决范围内。

### 19.2 调研依据（2026-12-21，真实可查）

- **MD 工具默认实现**：
  - GROMACS `gmx analyze` 默认统计的误差为 `sqrt(cum2/(n-1)) = s/√n`（官方源码 `gmx_analyze.cpp`）；官方手册 `-errbar error` 写明 *“the error (assuming the points are independent)”*，同时另提供 `-ee` 分块平均误差与自相关拟合（Hess 2002）。来源：https://manual.gromacs.org/current/onlinehelp/gmx-analyze.html
  - GROMACS `gmx energy` 的 `Err.Est.` 默认对 5 个 blocks 的块均值计算 block SEM（`-nbmin/-nbmax` 默认 5）。来源：https://manual.gromacs.org/current/onlinehelp/gmx-energy.html
  - AMBER cpptraj `avg` 输出 avg/SD（无 SEM）：https://amberhub.chpc.utah.edu/avg/ 。可见主流工具对“平均/标准差/标准误”的默认报告方式并不统一，naive SEM 与 block SEM 均有官方实现。
- **MD 应用论文常见写法**：
  - Genheden & Ryde 2015（DOI: 10.1517/17460441.2015.1032936）：*“standard error of the mean … the standard deviation divided by the square root of the number of snapshots”*（文中同时说明快照独立性假设与多短模拟建议）。
  - Mahapatra et al. 2025（DOI: 10.1039/D5CP00365B）：*“standard deviation divided by the square root of the number of frames”*（检索索引原文）。
  - Kumari et al. 2021（DOI: 10.3389/fmolb.2021.658312）、2023（DOI: 10.1021/acs.jpcb.2c06325）：*“standard deviation divided by the square root of the number of snapshots”*。
  - Zhu, Tajkhorshid & Schulten 2002（DOI: 10.1016/S0006-3495(02)75157-6）：*“The standard deviation of the frames is shown as error bars.”*
  - 独立副本 SEM 同样常见：Thomasen et al. 2024（DOI: 10.1038/s41467-024-50647-9）：*“standard error of the mean over 10 replica simulations”*。
  - 证据说明：Mahapatra 2025、Kumari 2021/2023 等原句来自检索索引片段（期刊页受付费墙/脚本限制）；Genheden & Ryde 2015、Zhu 2002 已通过可获取全文核实。
- **方法学边界（保留为使用说明，不改默认）**：
  - Flyvbjerg & Petersen 1989（DOI: 10.1063/1.457480）、Grossfield & Zuckerman 2009（DOI: 10.1016/S1574-1400(09)00502-7；`SE = σ/√N_ind`、`N_ind ≈ t_sim/τ`）、Grossfield et al. 2018（DOI: 10.33011/livecoms.1.1.5067）、PLUMED Trieste 教程（block analysis 用于检测相关数据误差棒低估，https://www.plumed.org/doc-v2.9/user-doc/html/trieste-2.html ）、pymbar timeseries 文档（`g = 1 + 2τ`，https://pymbar.readthedocs.io/en/latest/timeseries.html ）指出：对相关轨迹使用帧数 N 的 naive SEM 与独立样本假设不符；严谨的不确定度报告可另用块平均 / 有效样本数 / 独立 replica。
  - 因此该公式属于“通用惯例 + 明确假设/方法学边界”，不是实现错误；是否另加可选误差方法属于后续增强，须另行讨论与批准。
- **调研局限**：未找到对 MD 论文 naive SEM 使用比例的系统性统计；部分论文全文付费/抓取截断，证据以官方文档、可提取原文与检索索引原文为准，未确认项未当作已确认结论。

### 19.3 当前状态与后续（A2/A3 的后续裁决与实施见 §20）

| 项 | 状态 |
|---|---|
| **A1** `xvg_ave` Average / Std.Dev / Std.Err | **已裁决保持原样**；不修改代码、输出、公式或默认语义；`Tests/test_science_baseline.py` 继续锁定 `std(ddof=1)/√N` 数值 |
| **A2** `-smv CI` / 新增 `SD`/`SE` | **已裁决（2026-12-21）并实现**：原 `CI` 内容不变；新增 `SD = mean ± 1×std(ddof=1)`、`SE = mean ± 1×std/√ws` 带；SD/SE 只画带不叠 origin；零宽度 SD/SE `high=low=mean`、CI 保持 NaN；CSV 沿用 `mvave,high,low`；仅 `xvg_compare`/`dat_show`/`agr_show`；Web/文档/命令 docstring 同步；详见 §20 |
| **A3** 滑动平均窗口 | **已裁决（2026-12-21）并实施**：**保持 trailing，但包含当前帧**；标准 trailing 窗口为 `data[i-ws+1:i+1]`（`i >= ws-1`），前 `ws-1` 个 NaN，覆盖首尾所有行；均值用 pandas rolling（线性复杂度），标准差用 numpy 分块滑窗精确计算（A2 返工修正 pandas rolling std 近常量数值失真，见 §20）；实现 commit `858e19a` 已推送，CI run `50725073884` success；详见 §20 |
| **A4** 相邻边界项 | **已确认设计特性/合理方法学行为（2026-12-21）**：A4-1～A4-4 保持原样，文档已标注；详见 §21.1 |
| **A5** `--json` | **已裁决（2026-12-22）并实施**：仅 `xvg_ave`/`xvg_ave_bar` 支持；JSON 只输出 stdout（不通过 `-o` 写文件）；schema v1；`-o`/`--csv`/`-ns`/绘图/默认文本表不变；实现 commit `83df521` 已推送，CI run `51007027882` 全绿；详见 §22 |

> 2026-12-22：A1 保持原样；A2/A3/A4/A5 均已获用户明确裁决并实施/确认（详见 §20–§22）；Phase 2 无剩余待办。后续任何科学行为变更仍须按 §18 安全阀逐项批准。

---

## §20 Phase 2 对抗性审查记录（2026-12-21）：A3 与 A2

### 20.1 审查范围与方法

- **基线**：`4a5422b`（Phase 0/1 完成态）；A3 commit `858e19a`（已推送，CI run `50725073884` success）；A2 + 命令 docstring + 配套同步在当前工作树（相对 `4a5422b` 共 **27 个修改文件**，全部为 `M`，无新增/删除/重命名/未跟踪文件；`git diff --check` 干净）。
- **3 路独立只读对抗性审查** + 主审独立复核：
  1. 科学语义/边界审查（公式、首尾窗、NaN/常数/ws 边界、无额外科学语义、测试有效性）；
  2. 旧树 `4a5422b` vs 当前工作树差分与范围冻结审查（AST/函数级对比、行为矩阵、帮助/解析器/Web 差分）；
  3. CLI/Web/文档/技能/测试契约审查。

### 20.2 批准的科学语义变化（仅此两项）

1. **A3**：三 parser（XVG/DAT/AGR）`calc_mvave` 从旧 trailing `data[i-ws:i]`（不含当前帧、漏最后一行）改为**标准 trailing 含当前帧**：`i < ws-1` 为 NaN（`ws-1` 个），`i >= ws-1` 为 `data[i-ws+1:i+1]` 的均值，覆盖首尾所有行；保留返回类型/校验/`calc_CI=False` 形状/零宽度 CI NaN/NaN 窗口语义。
2. **A2**：`-smv` 新增 `SD`、`SE` 两个 choice；`SD = mean ± 1×std(ddof=1)`、`SE = mean ± 1×std(ddof=1)/√ws`（同一 trailing 窗口）；SD/SE 只画带不叠 origin；零宽度 SD/SE `high=low=mean`，CI 保持 NaN；CSV 仍为 `mvave,high,low`（xvg_compare 宽表 / dat/agr 长表）；`-cf` 仅 CI；仅 `xvg_compare`/`dat_show`/`agr_show`；Web `showMV` choices/help/依赖与文档/命令 docstring 同步。

**无额外科学语义变更证据**：函数级 AST 对比确认仅三 parser 的 `calc_mvave`（+pandas import）、三 command 的 `showMV` 分支/CSV 与 docstring、`utils.py`/`web/core.py` 的 `showMV` choices/help、`web/app.py` 的 `showMV` 依赖常量变化；`XVG.calc_ave`、`xvg_ave`、`xvg_ave_bar`、列选择/`-c`、解析器其它定义、合并/差值、Visualizer、`cli_schema`、`setup.py` 等与 `4a5422b` 一致；A1 裁决项完全未动。

### 20.3 审查发现、返工与复核

| # | 严重度 | 发现（含证据） | 返工修复 | 复核 |
|---|---|---|---|---|
| F1 | High（科学数值） | `pandas rolling.std(ddof=1)` 在近常量窗口数值失真：`grace_multi.agr` set1 `ws=50` 窗口 `data[157:207]` 全为 `0.0137`，pandas 给 `std=2.985e-9`（独立 `np.std(ddof=1)=3.50e-18`），导致 SD/SE 伪宽度 ~6e-9、CI 端点与旧版相对差 ~6e-8，违反批准的“零宽度 SD/SE `high=low=mean`” | 均值保留 pandas rolling（O(N)）；标准差改用 numpy `sliding_window_view(...).std(axis=1, ddof=1)` 逐窗精确计算，并按 `chunk=max(1, 1_000_000//windowsize)` 分块归约以限制内存；SD/SE/CI 由 numpy 数组计算，CI 零宽度 NaN mask 不变；新增 AGR 近常量回归测试 | **PASS**：修复后 row=206 SD `high-low=6.94e-18`、SE `high-low=0`，CI 与独立 numpy 差 ≤1e-12；全窗扫描最大差 ≤1.07e-14；分块后临时内存上界约 8MB（n=12000/ws=6000 增量 276MB→~8MB、n=100000/ws=1000 764MB→~8-21MB），OOM 风险关闭；回归测试通过 |
| F2 | Medium（Web 交互） | `web/app.py` 的 `MODE_DEPENDENCIES["xvg_compare"]` 未含 SD/SE（仍 `windowsize=("origin","CI")`、`alpha=("CI",)`）；Web UI 选 SD/SE 时 `windowsize`/`alpha` 字段被禁用并静默丢弃，短文件可能因默认 ws=50 失败；两处 Web 测试仍锁定旧值 | 更新为 `windowsize=("origin","CI","SD","SE")`、`alpha=("CI","SD","SE")`、`confidence=("CI",)`；同步 `Tests/web/test_web_ui_percmd.py`、`Tests/web/test_web_routes.py` | **PASS**：SD/SE 时仅 confidence 禁用；Web 路由/UI/依赖测试通过 |
| F3 | Medium/Low（文档/技能） | ① `skills/.../commands-reference.md` 把 `xvg_compare --csv` 误写为长表 `legend,x,y`/`legend,x,mvave,high,low`（本次编辑把错误扩展到 SD/SE），实际为宽表；② plotext 限制只写 CI，未涵盖 SD/SE；③ `data/docs/agr_show.json` csv.effect 缺 `-smv` 列；④ `SKILL.md:166` plotext 限制未含 SD/SE；⑤ 命令 docstring 中 `-smv` 背景句与 `--alpha` 措辞不够准确 | 按实测格式修正 xvg_compare CSV 宽表说明（单输入 `xlabel,<legend>...`；CI/SD/SE `xlabel,mvave_<legend>,high_<legend>,low_<legend>`；origin 同理；多输入每个序列前置 `xlabel`）；plotext 限制/引擎表改 CI/SD/SE 带；补全 `agr_show.json`（并补 `dat_show.json` 的 origin 说明）；`SKILL.md` 同步；三命令 docstring 修正 `-smv` 背景与 `--alpha` | **PASS**：文档/技能/JSON/docstring 复核通过，`test_doc_consistency` 3.12/3.13 通过 |
| F4 | Low（测试稳健性） | 近常量回归测试断言 `0.0 < std < 1e-12` 锁定浮点求和伪影（数学常数值的 numpy std 因均值舍入为 3.5e-18；若平台返回精确 0 会误报） | 改为 `0.0 <= std < 1e-12` | **PASS** |

### 20.4 差分与最终验证结论

- **范围**：27 个修改文件（原 23 个 A2 文件 + `web/app.py`、`skills/duivytools-skills/SKILL.md`、`Tests/web/test_web_ui_percmd.py`、`Tests/web/test_web_routes.py`），全部为 A3/A2 及配套；无新增/删除/重命名/未跟踪；`git diff 4a5422b --check` 干净。
- **行为差分（旧 `4a5422b` vs 当前）**：
  - 非 `showMV` 路径（`xvg_show`、distribution、scatter、stack、`xvg_ave`、`ave_bar`、`rama`、`energy_compute`、`combine`、`xpm_*`、无 smv 的 dat/agr/dat_show/dat_matrix、`dssp`、`find_center`、`ndx_*`、`dccm_ascii`、`mdp_gen`、`show_style`、错误路径等）exit/stdout/stderr/文本/PNG 一致；
  - `xvg_compare`/`dat_show`/`agr_show` 无 `-smv` 一致；`-smv origin/CI` 仅按 A3 新窗口前移，CI 公式/零宽度/CSV 结构不变；`-smv SD/SE` 旧版 exit 2、新版 exit 0 并生成预期 PNG/CSV；`-cf` 仅 CI；
  - 51 组 parser 配置（ws=1..上限、NaN、CI/SD/SE、band 变体）与独立 numpy 公式最大绝对差 ≤1.07e-14；`calc_ave` 与旧版完全一致；
  - 帮助 39 例：仅 `-smv` choices/help/相关命令 docstring 差异；其余 24 命令 help、version、未知命令一致。
- **测试**：
  - 全量 3.12 `python3 -m pytest -q --ignore=Tests/browser`：**2832 passed, 1 failed**；唯一失败为本机既有 gnuplot 6 环境项 `Tests/visualizer/test_gnuplot.py::TestGnuplotExecution::test_run_file_creates_output`（非 Phase 2 引入；CI 环境通过）；
  - 目标/Web/文档套件 2234 passed；3.12/3.13 目标（science_baseline/doc_consistency/web_core/web_ui_percmd/web_routes 等）均 **1476 passed**；近常量回归 1 passed；
  - `git diff --check` 干净。
- **安全阀结论**：**PASS**——除 A3/A2 已批准的科学语义外，没有额外科学语义/数值/解析/绘图数据改动；A1 未动；所有差异可归因于批准的 A3/A2、pandas/numpy 实现浮点尾差（≤1e-14）或既有非确定性（Plotly UUID、box 随机抖动）。
- **三路复审结论**：科学语义/边界复审 PASS；旧新差分/范围复审 PASS；契约/Web/文档/测试复审在分块 std 修复后 PASS。

### 20.5 残余项（非阻塞；预存或实现边界）

- **非有限 `inf` 输入**：pandas rolling.mean 对含 `inf` 的窗口返回 NaN，旧 numpy `mean([inf])` 返回 `inf`；有限数据完全一致，属批准 pandas 均值实现的边界行为（未新增处理）。
- **Web 预存**：`alpha` 依赖列表仍不含 `origin`（即 `origin` 模式背景也使用 alpha，基线即如此；本次仅补 SD/SE）。
- **帮助预存措辞**：`utils.py`/`web/core.py` 全局 `-smv` help 首句仍写“if -smv is set, the original data will be shown as background”（对 CI/SD/SE 不精确；命令 docstring 与两本手册已澄清；未改以最小化 CLI help/摘录变化）。
- **文档预存**：`data/docs/params-c.json` 的 “Only xvg_compare … / Other commands ignore it” 通用文案、`xvg_compare.json` csv 泛述为基线既有；本轮未改。
- **边界预存**：`-cf` 对 SD/SE 的越界值仍由通用校验报错（`-smv SD -cf 2` exit 1）；“仅对 CI 生效”指有效值下的带宽语义，校验未变。
- **`ws=1`**：numpy `std(ddof=1)` 会产生 RuntimeWarning（旧 `np.std` 同样），返回 NaN 语义正确。
- **本地 gnuplot 失败**：既有测试环境问题，与 Phase 2 无关。

### 20.6 当前提交/推送状态

- **A3**：`858e19a` 已推送 `origin/phase0/engineering`，CI run `50725073884` success。
- **A2 + 命令 docstring + 配套同步**：`e856f3c`（`feat(smv): add SD/SE bands and keep CI unchanged`，27 个文件）已推送 `origin/phase0/engineering`，与远端同步、工作树干净；CI run `50765227320` **全绿**（`tests (3.11)`、`tests (3.12)`、`tests (3.13)`、`wheel` 均 success）；`dev` 仍为 `55edf66` 未动。`docs/adversarial-review` 分支的本报告（含 §20）单独提交推送。

---

## §21 设计特性确认与范围冻结裁决（2026-12-21）

> **用户裁决（2026-12-21）**：以下内容均为有意设计、合理方法学行为或明确否决的提案。后续审查报告、开发与 agent **不得再将其作为 bug/缺陷反复提出或建议修改**；本报告 §4/§6/§7 中与此冲突的旧定性以本节为准。项目已较成熟，任何新设计必须非常克制。

### 21.1 A4 相邻边界项：确认设计特性 / 合理方法学行为

| 项 | 用户裁决与含义 | 文档标注 |
|---|---|---|
| **A4-1** `xvg_ave` 含 X 列（C-12） | 统计所有带表头列（含第 0 列 X/时间）是正常且合理的方法学行为；无表头数值列跳过；**保持原样** | `docs/DIT.md`、`docs_en/DIT.md`、`skills/.../commands-reference.md`、`SKILL.md` |
| **A4-2** NaN / 单行 / 空切片 | 数学上未定义即输出 `nan`（不报错）是正常行为；**保持原样** | 同上 |
| **A4-3** `xvg_ave_bar` 副本间 SE | 误差为副本间标准误 `std(各副本均值, ddof=1)/√副本数`（不是帧级 SEM）；单副本为 nan；合理标准做法，**保持原样** | 同上 |
| **A4-4** 负 `-b/-e/-dt` / 倒序切片 | **设计特性**：遵循 Python 切片语义，负值/负 `-dt` 支持从末尾截取与倒序切片（例如 `-dt -1` 倒着切）；负值 warning 仅提示、不是错误；`-dt 0` 非法；**不修改、不必再议** | 同上 |

### 21.2 Phase 2 其余项：设计特性 / 不修复 / 范围冻结

- **`-c -1` 负列索引（XVG 命令）是设计语言**：表示倒数第一列，有意支持；不是 bug、不修改。（`dat_show` 的 `-c` 不接受负值/0；`agr_show` 数据集从 1 开始，仍按各自索引约束。）
- **既有科学语义/行为项**（C-07、C-08、C-09、C-11、C-13、C-14、S-03～S-13、E-16/C-05 的 `xvg_rama` 文件名等）：用户裁定均属特性/很小细节，**不是 bug、不必修**；从待修清单移除，不再作为 Phase 2 待办。
- **渲染/安全 E 系列**（E-01～E-17 等）：未获本轮修复授权；按用户“Phase 2 其他项都不必修”的决定范围冻结，不列入待办；如未来用户主动提出再单独评估。
- **§20.5 所列预存/边界项**（`inf` 边界、Web `alpha` 预存、全局 `-smv` help 旧措辞、`params-c.json`/`xvg_compare.json` 旧文案、`ws=1` RuntimeWarning、本机 gnuplot 环境失败等）：不再反复提示，不进入修复计划。
- **A5 `--json`**：用户已于 2026-12-22 批准并实施（仅 stdout、两个统计命令、schema v1）；详见 **§22**；Phase 2 至此无剩余待办。

### 21.3 新科学能力提案：全部否决/搁置

- **`xvg_fes`**：**否定**。属于分析手段而非 DIT 的可视化目的；不再提议。
- **`xvg_rep`**：**否定**。没有明确需求/意义；不再提议。
- **`panel`**：**暂缓 / 目前不需要**（放到最后面再说）。
- **`--stamp`**：**否定 / 目前不需要**（用途不明确，后续不着急讨论）。
- **`--json`**：已单独作为 A5 批准并实施（见 §22），不属于被否决的新能力提案。
- **原 §12.4“可信误差（block/g/τ 新字段）”**：不属于当前需求；A1 已裁决现有 `std(ddof=1)/√N` 保持原样，不再提议新增默认统计字段。
- **原则**：项目已较成熟，任何新设计必须非常克制；未经用户主动提出，不再提出新能力提案。

### 21.4 文档同步与后续纪律

- 手册 `docs/DIT.md`/`docs_en/DIT.md` 与技能 `skills/duivytools-skills/references/commands-reference.md`/`SKILL.md` 已补充上述设计特性说明（不改代码/help 输出）。
- 后续审查/agent 纪律：不得再把这些已确认设计或已否决提案作为 bug/改进项反复汇报；所有未来科学行为变更仍遵守 §18 安全阀（须用户明确批准）。
- 提交状态：功能基线 `phase0/engineering@e856f3c`（A2；CI run `50765227320` 全绿）；设计特性文档更新 `0ad5019`（`docs: mark intentional A4 design features in manuals and skills`）已推送，CI run `50777566828` 全绿；A5 `--json` 实现 `83df521`（`feat(cli): add --json stdout output for xvg_ave and xvg_ave_bar`）已推送，CI run `51007027882` 全绿；`dev@55edf66` 未动。

---

## §22 A5 `--json` 实施与验证记录（2026-12-22）

### 22.1 用户裁决与需求

- **定位**：A5 是统计结果的机器可读输出格式，**不是**图片 provenance/内嵌 manifest；不改变任何科学计算。
- **范围**：仅 `xvg_ave`、`xvg_ave_bar` 支持 `--json`；其它命令经 `cli_schema` 白名单拒绝（exit 2，stderr `<cmd> does not accept --json.`）。
- **关键裁决（用户 2026-12-22）**：`--json` **只直接输出到 stdout**，不通过 `-o` 保存 JSON、不新增 JSON 文件参数；`-o`、`--csv`、`-ns`、绘图和默认文本表行为保持不变。
  - `xvg_ave --json -o file`：stdout 为 JSON；`file` 仍写原文本表（与不加 `--json` 字节一致）。
  - `xvg_ave_bar --json`：抑制两段默认文本表；`-o` 仍图片、`--csv` 仍 CSV、默认仍绘图（不隐式 `-ns`，脚本中配合 `-ns`）。
- **JSON 规则**：严格 JSON（UTF-8、`indent=2`、`allow_nan=False`、末尾换行）；固定 key 顺序、无时间戳/随机；完整 Python float 精度；NaN/±Inf → `null`；`file` 保留用户传入路径；`column_index` 保留原始索引（含 `-c -1` 的 `-1`）。
- **schema v1**：
  - 顶层：`schema_version: 1`、`command`、`dit_version`、`options`、`files`（`xvg_ave`）或 `groups`（`xvg_ave_bar`）。
  - `xvg_ave`：`options{begin,end,dt}`；`files[{file, columns[{column_index, legend, average, std_dev, std_err}]}]`（列顺序同 `data_heads`，含第 0 列 X、跳过无表头列）。
  - `xvg_ave_bar`：`options{begin,end,dt,columns}`（实际生效列，多组 `-c` 取第一组并照旧告警）；`groups[{legend, files[{file, columns[{column_index, legend, average, std_dev, std_err}]}], final[{column_index, legend, average, std_err}]}]`；`legend` 为最终有效标签（`-l`/`-al`/LaTeX 清理后），`final` 沿用 A4-3 副本间标准误公式。

### 22.2 代码实现

- 提交：`83df521 feat(cli): add --json stdout output for xvg_ave and xvg_ave_bar`，已推送 `origin/phase0/engineering`；共 11 个修改文件。
- 修改文件：
  `utils.py`（全局 `--json` 无短选项）、`cli_schema.py`（仅两命令白名单含 `json`）、`Commands/xvgCommands.py`（`_json_number`/`_print_json` 辅助、两命令 JSON 收集与输出、docstring）、`docs/DIT.md`、`docs_en/DIT.md`（`dit -h` 摘录实际输出同步、参数说明与示例）、`skills/.../commands-reference.md`、`SKILL.md`、`Tests/commands/test_xvg_commands.py`、`Tests/test_cli_contract.py`、`Tests/test_science_baseline.py`、`Tests/test_utils.py`。
- 未改：`data/docs/params-c.json`、`web/core.py`（Web 不暴露 `--json`，CLI-only；契约测试满足 `Web submitted flags ⊆ COMMAND_FLAGS`）、其他命令、科学计算/默认输出/图片/CSV 行为；无新增依赖。

### 22.3 验证结果

- **独立 CLI 复核（主审）**：`xvg_ave --json` 数值与独立 numpy `np.average`/`np.std(ddof=1)/√N` 全精度一致；`xvg_ave --json -b -5 -e -1 -dt -1 -o` options 正确、`-o` 文本表与无 `--json` 字节一致、无额外文件；单行切片 `std_dev/std_err → null` 且无 `NaN`/`Infinity` 词元；`xvg_ave_bar --json -ns` 的 `groups/files/final` 与独立逐副本/副本间标准误公式一致，`-l`/`-al` 生效，`-c -1` 保留 `column_index=-1`；`xvg_show`/`dat_show`/`agr_show`/`mdp_gen` 传 `--json` exit 2 且 stdout 为空；stdout 均只含单个严格 JSON，日志仅在 stderr。
- **测试**：
  - 3.12 目标套件（`test_xvg_commands`、`test_cli_contract`、`test_science_baseline`、`test_doc_consistency`、`test_skills*`、`test_utils`、`web/test_web_{core,ui_percmd,routes}`）：**1716 passed**；
  - 3.13 目标套件（commands/cli_contract/science_baseline/doc_consistency/utils/web_core）：**1395 passed**；
  - 清理根目录 stray 文件后，从仓库根目录运行全量 `python3 -m pytest -q --ignore=Tests/browser`：**2854 passed, 1 failed**（唯一为既有本机 gnuplot 环境项 `Tests/visualizer/test_gnuplot.py::TestGnuplotExecution::test_run_file_creates_output`）；
  - `git diff --check` 干净。
- **CI**：run `51007027882` **全绿**：`tests (3.11)`、`tests (3.12)`、`tests (3.13)`、`wheel` 均 success。
- **范围/安全阀**：仅新增输出格式与契约/文档/测试同步；A1/A2/A3/A4 科学计算与既有默认输出未变；无额外科学语义变化；无新增依赖；Web 未暴露。

### 22.4 遗留与清理

- 调研图片内嵌 manifest 时误生成的 3 个未跟踪临时文件（`ext7_rs.err`、`ext7_rs.json`、`search-png-xmp-pub.txt`）经用户 2026-12-22 授权清理；它们曾使从仓库根目录运行 pytest 时 39 个 plotly 测试失败（`Visualizer_plotly` 扫描 cwd 下 `.json`），清理后全量恢复 2854 passed + 1 已知 gnuplot 环境失败。
- 本次不扩展到其它命令 JSON/JSON Schema/manifest；未来如需另议；A5 已关闭，Phase 2 无剩余待办。

---

## §23 `.dit` 自动追溯文件（2026-12-24）

### 23.1 用户裁决

- **MCP 永久否决**：用户明确“我不喜欢 mcp，也不会做 mcp……我永远不会做 mcp，mcp 永远不如 cli 程序好”。`dit mcp` 从一切路线图**永久移除**，后续审查/开发/agent 不得再提出；本报告 §13/§17.5 原路线图中的该项以此为准。
- **图片 metadata 路线否决**：不改图片内嵌元数据（平台/工具会剥离、改变文件字节与哈希、跨格式实现不一致）。
- **采用 sidecar 追溯文件**：每命令执行 → 一个追溯文件；**粒度 per-command**（一次命令的所有输出在同一个 `outputs[]`）；**所有实际写出文件的命令自动生成，不加任何 CLI 参数**；无输出命令不生成。
- **命名（方案 A）**：`<实际主输出文件名>.dit`（完整文件名追加 `.dit`，不替换扩展名），与主输出同目录；后缀用 `.dit` 而非 `.json`（避免被误当数据文件；内容仍是严格 JSON）。命令+时间戳命名方案被否（从产物反查困难）。
- **路径必须绝对**（`cwd`/`inputs[].path`/`outputs[].path`，`os.path.abspath` 规范化）；`argv` 保留用户原始 token（相对路径原样）供精确重放。
- **哈希用 SHA-256**（MD5 可碰撞，被否）；输入/输出均流式计算，小写 64 hex。
- **失败也留痕**：已写出≥1 个输出后失败仍写 `status="failure"` + 实际退出码 + 错误文本；无输出不写。
- **重名成对保护**：输出或 `.dit` 任一存在 → 成对沿用既有时间戳改名规则，绝不覆盖旧 `.dit`。
- **Web 一致**：`dit web` 经同一命令子进程自动获得 `.dit`；**`dit verify` 暂缓**，后续另行设计。

### 23.2 Schema v1（最终版，逐字段经用户批准）

```json
{
  "schema_version": 1,
  "kind": "dit.trace",
  "run_id": "<uuid4>",
  "created_at": "<UTC 秒级 ISO 8601，…Z>",
  "dit_version": "<version.py>",
  "git_commit": "<40 位或 null>",
  "git_dirty": "<bool 或 null>",
  "command": "<命令名>",
  "argv": ["<sys.argv[1:] 原始 token，从命令名开始>"],
  "cwd": "<绝对路径>",
  "inputs": [{"path": "<绝对>", "size": 0, "sha256": "<64 hex>"}],
  "outputs": [{"path": "<绝对，实际写出>", "size": 0, "sha256": "<64 hex>"}],
  "result": {"status": "success|failure", "exit_code": 0, "warnings": [], "errors": []},
  "environment": {"python": "3.12.12", "platform": "Linux-x86_64"}
}
```

裁决删除的字段（对抗性审查结论）：`role`/`format`/`primary`（`outputs[0]` 即主输出，路径扩展名自明）、相对路径副本、`hash_algorithm`（字段名自描述）、manifest 自身哈希（自引用）、`mtime`（复制即变）、图片尺寸/像素哈希、解析后参数表（`argv`+版本已可重放）、依赖清单（部分列出反而误导）、`duration`/`finished_at`、签名/C2PA（证书/信任链过重，且整体仍可被剥离）。

### 23.3 实现摘要（commit `3071f4f`）

- 新增 `DuIvyTools/DuIvyTools/Trace.py`：线程局部 `RunTrace`/`TraceContext`，在 `DIT.run` 生命周期内启动/结束；捕获 `log.warn`/`log.error`/`usage_error`（清洗时间戳/ANSI/前缀，错误去重）；流式 SHA-256；git 信息只读获取并缓存（不可得为 `null`）；严格 JSON、固定字段顺序、同目录临时文件+原子替换；写失败仅 stderr 警告。
- 主输出锚点：实际 `-o` → 实际 `--csv` → 第一个实际输出；`xvg_rama` 锚定请求的 `-o` 路径（`<请求 -o>.dit`，`outputs[0]` 为第一张实际图）；plotly 自动补 `.html`、matplotlib 无后缀自动 `.png` 均按实际输出记录；`dssp` 三文件共享基名并保留计数；gnuplot `-ns` 写出的 `DIT_gnuplot_script_*.gnu` 计为实际输出。
- 输入审计：`dssp`/`dccm_ascii`/`xvg_rama`/`xpm2csv`/`xpm2dat`/`ndx_add`/`ndx_split` 只记实际使用的首个输入，`xpm_diff`/`xpm_merge` 记前两个，`xvg_ave_bar` 分组展平去重；`mdp_gen`/`show_style` 无文件输入为 `[]`。
- 行为冻结：除新增 `.dit` 外，命令 stdout/stderr/产物内容/文件名/退出码不变；`xvg_rama` 点号基名保持旧命名（`sub.run.png` → `sub_General.png`/`sub_GLY.png`，manifest 锚点仍 `sub.run.png.dit`），仅碰撞时走安全时间戳基名（实现审查中发现并返工恢复，见 §23.4）；`xvg_ave --json` stdout 保持纯 JSON。
- 修改文件：`Trace.py`（新增）、`DIT.py`、`utils.py`、`Commands/{Commands,otherCommands,xpmCommands,xvgCommands}.py`、`Visualizer/{Visualizer_matplotlib,Visualizer_terminal,Visualizer_plotly,Visualizer_gnuplot}.py`、`docs/DIT.md`、`docs_en/DIT.md`、skills 两份、`CHANGELOG.md`、`Tests/test_trace_manifest.py`（新增）、`Tests/web/test_web_cli_smoke.py`。

### 23.4 验证与审查

- **主审对抗性审查**：27 命令独立 CLI 矩阵（正常/多输出/失败/重名/无输出/gnuplot/plotly/rama）；26 份独立生成 manifest 逐份校验（字段顺序、严格 JSON、绝对路径、SHA-256/size 与磁盘一致、无 `.dit` 自引用、result 正确）；失败场景（部分输出后失败 → `failure` manifest）、孤儿 `.dit` 碰撞、`xvg_ave_bar --json` stdout 纯净均通过。
- **审查发现并返工 1 项**：首版实现把 `RamachandranMatplotlib` 的 `split(".")[0]` 派生命名改为 `splitext`，导致 `-o sub.run.png` 的输出名从 `sub_General.png` 变为 `sub.run_General.png`（`xvg_rama` 命名属用户冻结的设计特性）→ 返工恢复旧命名并补回归测试（无碰撞旧公式；碰撞时安全时间戳基名 + splitext 派生），复测通过。
- **测试**：3.12 全量 `pytest -q --ignore=Tests/browser` → **2879 passed, 1 failed**（唯一为本机既有 gnuplot 环境项）；目标套件 262 passed；3.13 目标 202 passed；`git diff --check` 干净；新增 `Tests/test_trace_manifest.py` 27 项 + Web smoke `.dit` 断言。
- **CI**：commit `3071f4f feat(trace): write automatic .dit trace manifests beside command outputs`（`83df521..3071f4f`）已推送 `origin/phase0/engineering`；CI run `51543256194` **全绿**（tests 3.11/3.12/3.13 + wheel）。
- **范围/安全阀**：未改任何科学计算（`calc_ave`/`calc_mvave` 等未动）；无新增依赖；Web 生产代码未改（子进程自然继承）。

### 23.5 遗留

- `dit verify`（按 `.dit` 校验/重跑）按用户指示**暂缓**，后续另行设计；本期只做自动生成。
- 直接以 Python 构造命令类调用不在 `DIT.run` 生命周期内，不生成 `.dit`（已写入文档）。
- 发布决策（合并 `dev`/打 `v0.8.0` tag/PyPI）仍待用户：当前 `phase0/engineering` 领先 `dev@55edf66` 29 个提交（含 `d11603e` 返工），`version.py` 已为 0.8.0 但未打 tag。
- 2026-12-30 复审返工记录见 **§24**。

---

## §24 `.dit` 自动追溯的对抗性审查与返工（2026-12-30）

### 24.1 审查范围与方法

- **审查对象**：`phase0/engineering@3071f4f`（`.dit` 自动追溯，18 文件）对比基线 `83df521`。
- **三路独立只读对抗性审查** + 主审复核：
  1. 科学正确性与旧新差分（27 命令、84 用例；比对产物字节/stdout/stderr/退出码，忽略新增 `.dit`）；
  2. Python 工程哲学与代码优雅性（`Trace.py` 与全部接入点、测试质量、文档）；
  3. 黑盒行为契约与边界（触发覆盖、锚点/排序、碰撞、失败、路径、Web、schema）。
- 审查临时产物置于 gitignored `build/review-dit/`；审查结束经用户授权清理。

### 24.2 审查结论

- **科学/数值正确性：PASS**——27 个命令正常路径的产物内容、CSV/XPM/XVG/DAT/PNG 字节、stdout、退出码与基线一致，仅多出 `.dit`；固定随机种子下渲染一致；Trace 不扰动计算/RNG/读取顺序；72 份差分清单 + 194 份契约清单的 schema/绝对路径/SHA-256/size/字段顺序/严格 JSON 全部通过。
- **Python 工程与行为契约：FAIL**（中高优先级 findings，均已修复）：
  - **高**：`Trace._git_root` 向上找 `.git`，DIT 装在用户 git 项目 `.venv` 内时把用户项目 HEAD 记为 `git_commit`、`git_dirty=true`（主审实测）。
  - **高/中**：`dssp` 的 `virtual_anchor` 与已批准“仅 `xvg_rama` 按请求 `-o` 锚定”的规则/文档矛盾：`dssp -o out` → `out.dit`、`-o run.xvg` → `run.xvg.dit`（实际输出是 `out.xpm`/`run.xpm`）；`_choose_anchor` 硬编码命令名。
  - **中**：选项写在命令名前（`dit -ns xvg_show ...`，argparse 合法）时 manifest `command="-ns"`、`argv[0]="-ns"`，违反 `command`/`argv` 契约。
  - **中**：`_match_requested` 正则启发式过度复杂且有死条件/硬编码后缀列表；本地 `ps.mplstyle`（`savefig.format: ps`）时 `-o out --csv data.csv` 错锚到 `data.csv.dit` 而非 `out.ps.dit`。
  - **中**：`finalize` 输出不可读时静默返回 None 无警告；输入不可读产生 `status:"failure"` + `exit_code:0`；宽泛 `except Exception` 吞掉实现错误。
  - **中**：`xvg_rama` 碰撞/点号目录问题（旧派生文件碰撞改名与警告指向不存在的基名；带点目录 `sub.dir/run.png` 旧命名写到 cwd 而 manifest 写到请求目录）；plotly 碰撞命名/警告变化。
  - **中**：`utils.py` 顶层 `import Trace` 破坏 package-qualified 导入（`import DuIvyTools.DuIvyTools.utils` → `ModuleNotFoundError: Trace`）且与 `Trace` 延迟导入 `utils.DITError` 形成概念双向依赖。
  - **中**：`_git_info` 中 `git status` 超时/失败经外层 `except` 丢弃已取得的 commit；模块级 `_GIT_CACHE` 在长进程使 `git_dirty` 过期且成为测试需 mock 的私有全局状态。
  - **中**：测试缺口与白盒 mock（`_write_atomic` 整体替换导致无临时文件断言恒真；`fake_call` 手写登记绕过真实失败路径；缺 dssp/选项前置/ps/Rama 点号目录/不可读文件/git 超时/Web `.dit` 等覆盖）。
  - **低/文档**：无后缀 `-o`（matplotlib/terminal 覆盖/崩溃边界、文本输出碰撞旧 `_<ts>.out` vs 新同名目录 `name_<ts>`）、gnuplot `-ns` 同秒脚本碰撞、本地样式文件未记入 `inputs`、`find_center` 记录未用输入、`-o foo.dit` → `foo.dit.dit`、Web `.dit` 作为 `other` 产物暴露且 Content-Type `application/det`、`cwd` 文档“规范路径”措辞、CHANGELOG/文档“不改变 stdout/stderr”绝对声明与碰撞告警/哈希/manifest 失败警告矛盾。

### 24.3 返工修复（commit `d11603e`）

- **git 来源**：`_git_info(source_file)` 仅当候选 git 仓库真实跟踪 `DuIvyTools/DuIvyTools/Trace.py`（realpath 一致 + `git ls-files --error-unmatch`）时采用；移除 `_GIT_CACHE`；`rev-parse HEAD` 与 `status --porcelain` 分开容错（status 失败保留 commit、`git_dirty=null`；空 commit → `(null,null)`）。venv-in-user-repo 实测 `git_commit: null, git_dirty: null`。
- **锚点显式化**：删除 `_match_requested` 与命令名硬编码；`RunTrace` 记录 `primary_output` / `requested_output_actual` / `requested_csv_actual`；visualizer `final`（matplotlib/terminal/plotly/gnuplot 实际写出时）登记 primary；`check_output_exist` 登记实际输出并关联请求路径；`_choose_anchor` 仅按 `anchor_override` → `primary_output` → `requested_output_actual` → `requested_csv_actual` → `actuals[0]`。`dssp` 删除虚拟锚点，回退首个实际输出（`-o out` → `out.xpm.dit`，`-o run.xvg` → `run.xpm.dit`）；`xvg_rama` 保持请求 `-o` 锚定（前置设置 anchor，dispatch 后 `effective_outfig` 覆盖）；`ps` 样式实测锚定 `out.ps.dit`。
- **选项前置**：`command` 始终取 `parm.cmd`；`argv` 保留原始 `sys.argv[1:]` 顺序（可 `dit <argv>` 重放）；文档写明口径。
- **`finalize`**：拆分为 `_existing_outputs`/`_hash_records`/`_choose_anchor`/`_manifest_path`/`_build_payload`/`_write_atomic`；哈希 `OSError` 只打印 `Warning -> unable to read input/output file <path>: <exc>` 并跳过记录，不写 `errors`、不翻转 `status`，所有输出不可读则返回 None；`errors` 仅来自命令日志/异常；外层异常警告含异常类型；`_write_atomic` 使用 `newline="\n"`。
- **`xvg_rama`**：legacy matplotlib 命名保留 basename 首点前缀但保留目录（`sub.run.png` → `sub_General.png`/`sub_GLY.png`；`sub.dir/run.png` → `sub.dir/run_General.png`/`sub.dir/run_GLY.png`，manifest 同目录）；碰撞时整体共享时间戳基名，请求冲突保留旧告警句式，仅派生冲突告警指向真实冲突派生文件（`<conflict> is already..., save derived plots with base <candidate> for instead.`）；plotly 无后缀 `-o rama` → `rama.dit`。
- **导入/依赖**：`utils.py`/`Trace.py` 加入包路径插入块；`Trace` 顶层 `from version import __version__`；`record_exception` 不再导入 `utils.DITError`（用 `SystemExit.message` 提取）；package-qualified 导入实测通过。
- **代码打磨**：共享 `prepare_savefig_output`（matplotlib/terminal）；plotly `save_html`、gnuplot `dump`/`final` 使用统一 `paired_output_exists`/`unique_timestamped_output`；gnuplot 脚本碰撞用 `_2`/`_3` 计数；`TraceContext` 去 `_popped`；`_clean_message` 逐行清洗；`unique_timestamped_output` 返回 `str`；`output_exists` 更名 `paired_output_exists`；本地 `.mplstyle`/`.gpstyle`/`.json` 模板实际加载时登记 `inputs`；`find_center` 记录实际使用的首个 gro/ndx。
- **Web**：`.dit` 归入 `ARTIFACT_TEXT_SUFFIXES`（`kind="text"`）；`_EXTRA_MEDIA_TYPES[".dit"] = "application/json"`；文档说明结果面板 Files 可下载。
- **文档/技能/CHANGELOG**：取消绝对“不改 stdout/stderr”声明，准确说明正常无碰撞路径不变、冲突成对改名并告警（相对旧版有意更安全）、哈希/manifest 失败仅 stderr 警告；补充 dssp 通用锚点、`xvg_rama` 唯一例外、plotly/matplotlib 后缀锚点、`inputs` 含本地样式、`cwd` 为 `os.path.abspath` 不解析符号链接、`-o foo.dit` → `foo.dit.dit`、无后缀文本碰撞、gnuplot `_2`、git null 语义等。
- **测试**：`Tests/test_trace_manifest.py` 25 → **56 项**；新增 git 5 项、dssp 锚点、选项前置、`ps` 样式、Rama 点号目录/派生冲突、plotly 无后缀/碰撞、本地样式 inputs、输出/输入不可读、真实 `_write_atomic` 失败清理、无后缀文本碰撞、gnuplot `_2`、`-o foo.dit`、package 导入、`_clean_message` 参数化等；`Tests/web/test_web_core.py` 补 `.dit` 文本分类；`Tests/web/test_web_routes.py` 补 `.dit` 列表与 `application/json` 下载。

### 24.4 最终验证与清理

- **测试**：3.12 全量 `pytest -q --ignore=Tests/browser` → **2911 passed, 1 failed**（唯一为本机既有 gnuplot 环境项）；3.13 目标（trace/science_baseline/doc_consistency/web_core/web_cli_smoke/web_routes）→ **1506 passed**；最终文档/trace/web_core 复核 1209 passed；`git diff --check` 干净。
- **独立探针（主审）**：venv-in-user-repo `git_commit/git_dirty=null`；dev 仓库 `git_commit` 与 HEAD 一致；`dssp -o out`→`out.xpm.dit`、`-o run.xvg`→`run.xpm.dit`；选项前置 `command="xvg_show"`、`argv[0]="-ns"`；`ps.mplstyle`→`out.ps.dit`；Rama 点号 basename/点号目录/plotly 无后缀/派生冲突告警真实；缺第二输入 failure manifest `errors` 仅命令错误；`show_style` 无 `-o` 写默认文件并生成 `.dit`、`mdp_gen` 无输出不生成；package-qualified 导入成功。
- **CI**：commit `d11603e fix(trace): harden .dit anchoring, git provenance and manifest errors`（`3071f4f..d11603e`）已推送 `origin/phase0/engineering`；CI run `52726940204` **全绿**（tests 3.11/3.12/3.13 + wheel）。
- **范围/安全阀**：仅 trace 实现/测试/文档/Web 分类改动（20 文件）；未改任何科学计算/默认数值；无新增依赖；`dev@55edf66` 未动（当前领先 29 个提交）。
- **清理（用户授权）**：已删除仓库根审查探针误生成 `atomic/`（3 文件）、`build/review-dit/`（约 13GB）、`build/fix-dit/`（约 102MB）；工作树无未跟踪文件；与本轮无关的旧 `build/review-*`（phase0/1/2 等）与 `build/ci313` 测试环境保留。

### 24.5 遗留

- `dit verify` 仍按用户指示暂缓；`docs/web.md`/`docs_en/web.md` 未改（本轮 writeScopes 外；`.dit` Web 行为已写入 DIT 手册与技能）。
- 发布决策（合并 `dev` / 打 `v0.8.0` tag / PyPI）仍待用户。
- 既有本机 gnuplot 环境测试失败（`TestGnuplotExecution::test_run_file_creates_output`）与 trace 无关，未处理。

---

## 附录 A 证据索引

| 主题 | 位置 |
|---|---|
| 退出码 | `utils.py:43-55`；`web/jobs.py:70-74`；`DIT.py:42,161,164` |
| 全局参数 | `utils.py:62-294`；`utils.py:292-293` |
| 列解析 | `utils.py:296-320` |
| 输出改名 | `Commands.py:133-140`；`Visualizer_*:63/59/137/535` |
| 命令注册 | `DIT.py:59-88`；`DIT.py:186-188` |
| xvg_show 不读 -c | `xvgCommands.py:99-185` |
| xvg_ave 统计 | `xvgCommands.py:535-563`；`xvgParser.py:254-286` |
| 滑动平均/CI | `xvgParser.py:209-252`；`datParser.py:302-343`；`agrParser.py:243-248` |
| combine | `xvgCommands.py:742-793` |
| ave_bar | `xvgCommands.py:1630-1770` |
| find_center | `otherCommands.py:198-282` |
| dssp | `otherCommands.py:392-520` |
| ndx_split | `otherCommands.py:642-720` |
| xpm 色标重建 | `xpmParser.py:236-249` |
| xpm_merge | `xpmCommands.py:715-760` |
| dat 判别 | `datParser.py:142-260` |
| gnuplot 注入 | `Visualizer_gnuplot.py:121-129,493-519` |
| plotly 格式/模板 | `Visualizer_plotly.py:91-101,128-160,734-928` |
| rama 命名 | `Visualizer_matplotlib.py:590`；`Visualizer_plotly.py:655-656` |
| 终端图 | `terminal_images.py:114-145` |
| web 安全 | `web/app.py:1910-1918,2498,2569-2571`；`web/fsbrowse.py:9-11` |
| web 删除 | `web/app.py:538-544,550,569-577`；`web/jobs.py:429` |
| web schema | `web/core.py:662-666,1733,1754-1806`；`web/app.py:221-226,1030-1034` |
| 第二套解析 | `web/inspect.py:1-30,484-1165` |
| 打包 | `setup.py:48-66,79,91,101-112` |
| 文档构建 | `docs/conf.py:32,63` |
| 忽略规则 | `.gitignore:12` |

## 附录 B 子审计交付摘要

| 子审计 | 交付内容 | 结论 |
|---|---|---|
| CLI 契约 | 静默忽略矩阵、退出码、help 漂移、解析边界、输出契约、机器可读性 | PASS |
| 命令语义 | 统计、合并、结构、解析器、规模、静默降级 | PASS |
| 渲染引擎 | 图型×引擎矩阵、参数矩阵、重复度、可发表性、安全 | PASS（1 处更正） |
| Web | 规模、安全、数据安全、同源性、割裂、测试 | PASS |
| 产品缺口 | 12 步旅程、缺口排序、Top 5、定位 | PASS |
| 工程卫生 | 发布物、版本、依赖、测试、文档、仓库 | PASS（1 处更正） |

## 附录 C 本报告的自我限制

1. 全程静态阅读，未运行任何命令——所有"现象"都是代码路径推断，不是实测。
2. 行号来自审查时刻的 `dev@fb2d517`；后续改动会使行号偏移。
3. 未做性能、观感、真实用户频率的量化。
4. 产品缺口部分（§9）含领域判断，已尽量标注，但仍属**建议**而非事实。
5. 本报告不构成修改授权；§12–§14 均为提案。

---

## 附录 D Phase 0 / Phase 1 提交与审查修复台账（2026-12-18）

### D.1 提交清单（`fb2d517` → `4a5422b`，均已在 `phase0/engineering`）

| 阶段/类别 | 提交 |
|---|---|
| Phase 0 契约与构建 | `7373465`（退出码/选项校验/`--version`）、`8f61d65`（wheel 清洁 + CI）、`b584d95`（`dssp -o` 保留点）、`46d9ced`/`ff9b87f`/`b388cdd`/`f220cde`（CI 矩阵与内联 wheel 校验） |
| Phase 0 收尾 | `4a6c5ad`（web 失败原因取日志行）、`9fe77d8`（技能/评测同步）、`24605a0`（手册退出码与 `-m` help）、`a9206f2`（0.8.0 版本/CHANGELOG/README）、`e8ff21e`（科学行为基线测试） |
| `dev` 文档合并 | `7f00f67`/`b39be40`/`1e2bd4b`（引用统计/CSV；由 `851e002` 合并）、`55edf66`（中英文二维码修复；由 `424bcd2` 合并） |
| Phase 1 | `64d8bce`（`FileParser/headers.py`）、`c18407c`（`cli_schema` 命令索引）、`5bfd8b5`（`dispatch_visualizer`）、`2a56fcd`（文档漂移 + 文档一致性测试） |
| 深入审查修复 | `93a55a5`（CLI 契约 H1/H2/M1/M3 + `prog="dit"`）、`a8bc61c`（dssp/help/headers/jobs/分发测试/Web 顺序）、`4e50154`（版本元数据/conf/`[test]`/CSV/`test_version`）、`83c74b4`（手册/技能/README/CHANGELOG/文档摘录/文档测试）、`4a5422b`（跨 Python 3.11–3.13 帮助摘录测试修复） |

当前 head：`phase0/engineering@4a5422b`；CI run `50274851010` 全绿；`dev@55edf66` 未合并。

### D.2 深入审查问题 → 修复提交对照

| 问题 | 修复提交 |
|---|---|
| H1 继承白名单过宽（`xvg_box_compare`/`xvg_show_distribution`） | `93a55a5` |
| H2 短选项粘连绕过（`-c1`/`-lfoo`） | `93a55a5` |
| M1 非绘图命令 `-eg` 接受但忽略 | `93a55a5`（白名单）+ `83c74b4`（文档/技能） |
| M2 版本元数据残留（conf/`__init__`/skills README） | `4e50154` |
| M3 退出码/校验顺序/错误前缀/列建议 | `93a55a5`（代码/测试）+ `83c74b4`（文档/技能） |
| M4 `xpm_show`/`ndx_show` 帮助、手册摘录、gnuplot 模式 | `a8bc61c`（docstring）+ `83c74b4`（手册/摘录/技能）+ `4a5422b`（跨版本测试） |
| Phase 1 Low：`dispatch_visualizer` 契约 / 头导入约定 / 分发测试缺口 / Web 顺序 / `failed_via_log` / `web/core` 注释 / dssp 冲突命名 | `a8bc61c` |
| Phase 1 Low：`test_doc_consistency` 结构过弱 | `83c74b4`、`4a5422b` |
| Phase 1 Low：安装包双导入路径类身份 | `a8bc61c`（文档约定 + payload 等价测试） |
| 退出码文档补充/help 摘录/`dit -h`/`prog="dit"`/`xpm_show -h` 同步 | `83c74b4`、`93a55a5`、`a8bc61c` |
| CI 3.13 文档测试失败（docstring dedent / argparse 格式） | `4a5422b` |
