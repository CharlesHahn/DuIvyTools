# Feature Specification: Web 界面（在浏览器里操作 DIT 的出图命令）

**Feature Branch**: `web`

**Created**: 2026-11-30

**Status**: Draft

**Input**: User description: "构建一个 web 界面，用于用户在 web 上可视化操作 dit 的全部功能。技术架构与前端 UI 审美对齐 `DuIvyInteractions` 的 `feature/visualization` 分支。"
（原始需求；"全部功能"已于 2026-12-02 收窄为 9 个出图命令，见下「范围收窄」。）

> 本 spec 采用 GitHub Spec Kit 模板骨架（轻量用法），格式与粒度对齐参考项目
> `DuIvyInteractions/specs/001-web-visualization/`。
> 参考项目是 DIT 的下游消费者（其 `pyproject.toml` 依赖 `DuIvyTools>=0.6.0`），
> 其 Web 实现已在真实使用中迭代过十余轮修复；本项目复刻其**架构与审美**，
> 但数据模型与命令面按 DIT 自身的 xvg/xpm 语义重建。

## 现状约束（设计的地基，非目标）

以下事实由只读代码勘察确认，直接决定架构，不是待解决的问题：

| 事实 | 证据 | 对设计的影响 |
|---|---|---|
| matplotlib 引擎可无头保存图片（`savefig`），支持全部 10 种图型（Line/Scatter/Stack/Bar/Box/Ramachandran/Imshow/Pcolormesh/ThreeDimension/Contour） | `Visualizer/Visualizer_matplotlib.py` `final()`、类清单 | **Web 出图的主力路径**：强制 `-eg matplotlib -ns -o <run_dir>/x.png` |
| plotly 引擎的 `final()` **无法保存图片**，只 warn「unable to save figure by DIT」然后 `.show()` | `Visualizer/Visualizer_plotly.py` `final()` | 交互式图表不能直接复用该引擎，需 D2 决策 |
| plotext 引擎为终端字符渲染 | `Visualizer/Visualizer_plotext.py` 类清单（仅 Line/Scatter/Bar/Imshow） | Web 不提供该引擎 |
| gnuplot 引擎需外部 `gnuplot` 可执行文件 | `Visualizer/Visualizer_gnuplot.py` | Web 不提供该引擎：出图固定 `-eg matplotlib` |
| DIT **不删除、不移动用户文件**；全部文字产物经 `-o`/`-csv` 写出，写前过 `check_output_exist()`（已存在则加时间戳另存） | 全 `Commands/*.py` 无 `os.remove`/`shutil`；`Commands.py` `check_output_exist` | Web 只需隔离输出目录即可保证零破坏，无需额外沙箱 |
| 唯一删除动作：gnuplot 引擎 `clean()` 删自己的临时脚本 `.gpl` | `Visualizer/Visualizer_gnuplot.py:490` | 无害（临时文件自删），但不得把"绝对不删文件"写进验收断言；gnuplot 非 web 主力引擎 |
| **12 个命令必然写文件**：`xvg_energy_compute`、`xvg_combine`、`xpm2csv`、`xpm2dat`、`xpm_diff`、`xpm_merge`、`mdp_gen`、`show_style`、`dccm_ascii`、`dssp`、`ndx_add`、`ndx_split`（另有 `xvg_ave` 可选 `-o` 写文本表） | 各命令写文件点 | 这 12 个命令现已全部不在 Web 层（见下「范围收窄」）；Web 唯一会写的是出图命令的 `-o` 图与可选的 `-csv` 表 |
| 24 个命令全部经 `Parameters`（~35 个 argparse 参数）解析，非法参数直接 `error()`→`sys.exit()` | `utils.py:58-352`、`DIT.py:109-134` | Web 表单 schema 只需覆盖 9 个出图命令，且必须与 argparse 对齐；退出码即校验反馈通道 |
| 命令为反射式注册（`inspect.getmembers`），新增命令只需改 `cmds` 列表 | `DIT.py:21-51` | Web 的 schema 是 CLI 出图命令的**子集**，仍需与命令列表同源维护，避免两处漂移 |

### 范围收窄：只保留出图命令（2026-12-02 实施）

Web 界面**不再覆盖 DIT 全部 24 个命令**，只保留 9 个出图命令：

- xvg（8 个）：`xvg_show` `xvg_compare` `xvg_show_distribution` `xvg_show_scatter` `xvg_show_stack` `xvg_box_compare` `xvg_ave_bar` `xvg_rama`
- xpm（1 个）：`xpm_show`

**原因**：24 个命令铺开给用户是灾难。每个命令又带十几个参数，界面一次呈现的信息量超出用户可承受的范围；
用户明确要求先砍掉所有"只计算、不出图"的命令，只保留能直接给出图的入口。

**代价（如实记录）**：15 个纯计算 / 导出类命令——`xvg_ave` `xvg_energy_compute` `xvg_combine`
`xpm2csv` `xpm2dat` `xpm_diff` `xpm_merge` `ndx_show` `ndx_add` `ndx_split` `find_center`
`mdp_gen` `show_style` `dccm_ascii` `dssp`——**暂不提供 Web 入口**。CLI 一行未删，仍完整可用；
需要这些操作时必须回退命令行。这是功能面的净损失，不是"暂时没列出"。

**随之收缩的契约**：

| 项 | 收窄后 |
|---|---|
| `core.COMMANDS` | 9 个出图命令 |
| `core.COMMANDS_FOR_INPUT` | 只有 `"xvg"` / `"xpm"` 两个键（`ndx` / `gro` 已移除） |
| `core.TOOLBOX_COMMANDS` | 空元组 `()` |
| `core.SUPPORTED_INPUT_KINDS` | `("xvg", "xpm")` |
| `GET /c/{command}` | 路由已删除，任何请求返回 404 |
| 侧栏 | 三栏工作台：左命令（9 个平铺）/ 中工作区（文件 + 图）/ 右参数（+「绘制」按钮） |
| 文件类型 | 只列 `.xvg` / `.xpm`；`.ndx` / `.gro` / `.dat` / `.mdp` 不再索引 |
| 文件解析 | **不做**：Web 不读输入文件，文件行只有文件名，不解析列名、不预填标题轴名 |
| 绘制时机 | **显式**：只有点「绘制」才 `POST /api/render`；载入、换命令、换文件、改参数都不画 |
| 历史 / 缓存 | 不落盘、不记忆：没有最近工作区，没有运行历史；`DIT_web_run` 退出即删 |

## User Scenarios & Testing *(mandatory)*

### User Story 1 - 出图操作台：在浏览器里跑通 9 个出图命令 (Priority: P1)

用户启动 `dit web`，浏览器打开本地页面（默认挂载当前目录），在右栏挂载/切换工作目录（含 .xvg / .xpm）。
左栏选一个出图命令，中栏的文件列表只列该命令能读的文件（一行一个文件名），点选文件；
右栏按该命令的真实参数集渲染控件（字段全空，不做任何预填），填好想调的参数后点「绘制」。
点「绘制」后任务后台执行，页面轮询日志，结束后就地展示生成的图（内嵌预览）与可选表格产物（可下载）。
**9 个出图命令全部可通过该界面完成，不要求记忆参数名。**

**Why this priority**: 这是用户诉求收敛后的核心——"可视化操作能出图的那部分 dit 功能"。
它单独交付即完整可用，且不依赖任何其它故事。

**Independent Test**: 挂载 `Tests/fixtures/` 为工作区，逐个出图命令在界面上填表运行，
产物与命令行 `dit <cmd> ...` 逐字节一致（图片比对 PNG 像素、表格产物 diff）。

**Acceptance Scenarios**:

1. **Given** 已挂载含 xvg 文件的工作区，**When** 选 `xvg_show` 并在文件列表里点某个 .xvg，**Then** 页面**不**发起渲染；点「绘制」后才启动
   `dit xvg_show -f <path> -ns -eg matplotlib -o <run_dir>/xvg_show.png`，回显区显示这条命令
2. **Given** 表单有必填项未填（如 `xvg_compare` 缺 `-c`），**When** 点运行，**Then** 前端就地报错并高亮该字段，**不启动子进程**
3. **Given** 任务运行中，**When** 观察日志区，**Then** 每 ≤1 秒出现新增日志行，图未生成时显示加载态
4. **Given** 任务成功，**When** 查看结果区，**Then** 图片内嵌渲染、附带的 csv 列入下载清单、`returncode=0`
5. **Given** 参数非法（如 `xvg_rame` 拼错命令名、`-b 10 -e 5`），**When** 运行，**Then** 页面展示 DIT 自己的 `error:` 原文与退出码，不伪造友好化措辞
6. **Given** 勾选了 `-csv` 的出图命令（`xvg_compare` / `xvg_show_distribution` / `xvg_ave_bar`），**When** 运行，**Then** 表格落在 `runs/<job_id>/` 内，**绝不写入用户工作区**

---

### User Story 2 - 工作区文件列表（只给文件名） (Priority: P2)

挂载工作区后，中栏按当前命令需要的类型列出文件，一行只有文件名。
**不解析文件**：不显示行数/列数、不显示列名、不预填标题与轴名，也不因某个文件解析失败而报警——
Web 层根本不打开它，读文件是命令自己的事。

**Why this priority**: 文件列表只是"要画哪个文件"的选择器；解析与元信息属于 CLI，
放进 Web 会变成第二套文件读者。

**Independent Test**: 挂载 `Tests/fixtures/`，页面文件行文本必须与工作区文件名逐一对应，
且 HTML 里不出现 `行 ×` / `矩阵` 之类的解析摘要。

**Acceptance Scenarios**:

1. **Given** 工作区含 `.xvg`，**When** 打开 `xvg_show`，**Then** 文件行只显示工作区相对路径
2. **Given** `.xpm` 文件，**When** 打开 `xpm_show`，**Then** 只列 `.xpm`，且仍只有文件名
3. **Given** 损坏或空文件，**When** 选中并点「绘制」，**Then** 由 DIT 自己报错，页面原样展示日志与退出码

---

### User Story 3 - 交互式图表（缩放/悬停/切图型） (Priority: P3)

在预览与结果区，曲线与热图可切换为交互视图：滚轮缩放、框选、悬停读数、
导出 PNG。图型切换（line/scatter/stack）就地重绘，不重跑命令。

**Why this priority**: 静态图已满足"看到结果"，交互是体验升级；且受 D2 决策影响
（plotly 引擎当前无法保存），实施成本最高。

**Independent Test**: 交互视图的数值与同次运行的静态 PNG 一致（抽样比对坐标轴刻度与数据点）。

**Acceptance Scenarios**:

1. **Given** xvg 预览，**When** 切到交互视图，**Then** 曲线可缩放且悬停显示 x/y 值
2. **Given** 交互视图，**When** 点「导出 PNG」，**Then** 下载图片与静态视图视觉一致

---

### User Story 4 - 任务历史、重跑与产物管理 (Priority: P4) — 当前版本不做

**当前实现**：不保留历史、不提供重跑。每次「绘制」都是一次新任务，旧任务在
`JobManager` 里被 `replace=True` 退休；`DIT_web_run` 退出时整棵树删除，没有任何落盘记录。
原因：历史与最近工作区是同一个"记忆"噪音，用户明确要求 Web 只是一次性的薄壳。

**未来若要**：命令、参数、耗时、退出码、产物清单全部来自 `run.log` 与 run 目录，
不需要第二个存储；「重跑」= 用同一 argv 再 `POST /api/render`。

---

### Edge Cases

- **工作区路径不存在/不可读**：挂载失败就地提示，不改变已有挂载状态
- **输入文件在运行中被删除**：DIT 自身 `error()` 退出，页面展示原文与退出码
- **同名产物**：`check_output_exist()` 自动加时间戳（DIT 既有行为），页面如实展示实际文件名
- **超长输出**：日志环形缓冲上限（常量 `LOG_LIMIT = 2000` 行），超出丢弃最旧行
- **任务超时**：不设任务级超时（DIT 命令为分钟级）；只提供「取消」（terminate → 3 秒 → kill）
- **并发**：同时只允许 1 个任务（本地单用户工具），第二个提交被拒绝并说明
- **端口被占用**：默认 8888，占用则 +1 顺延最多 10 次，页面显示实际地址
- **引擎选择**：Web 出图命令固定 `-eg matplotlib`（唯一能无头存图的引擎），表单不提供引擎选项；gnuplot / plotly / plotext 不进入 Web
- **XPM 的 3D/contour 模式**：照常可用（matplotlib 引擎支持）
- **中文路径/文件名**：下载响应使用 `filename*=UTF-8''` 编码
- **浏览器兼容**：仅保证最新两版 Chrome/Firefox/Edge

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: 系统 MUST 提供 CLI 入口 `dit web`，仅绑定 `127.0.0.1`（`--host` 可覆盖）；参数为 `--port`（默认 8888，占用自动顺延 ≤10 次）、`--host`、`--root`（工作区根，缺省为当前目录）；启动后自动打开默认浏览器
- **FR-002**: Web 相关依赖 MUST 全部声明在 `setup.py` 的可选 extra `viz` 中（fastapi/uvicorn/jinja2/httpx）；核心安装 MUST NOT 引入 web 依赖，`dit web` 内 MUST 惰性导入
- **FR-003**: 系统 MUST 挂载一个工作区（启动时默认当前目录，可通过表单切换），文件列表 MUST 只列当前命令能读的类型（`.xvg` / `.xpm`），**MUST NOT** 在文件行展示任何解析结果（行数、列名等），文件行只有文件名
- **FR-004**: 系统 MUST 为 9 个出图命令提供表单化执行入口，表单字段 MUST 由与 `Parameters` 对齐的声明式 schema 生成，MUST NOT 手写 9 套模板
- **FR-005**: 命令 schema MUST 声明每个出图命令的：允许参数、必填参数、输入文件类型与是否多值、输出图型、是否可用 `-csv` 附带表格
- **FR-006**: 表单 MUST 在前端做必填/类型校验，校验不通过 MUST NOT 启动子进程
- **FR-007**: 系统 MUST 在提交前展示等价的命令行预览（`shlex.quote` 安全拼接）
- **FR-008**: 执行 MUST 通过 `subprocess` 调用 `[sys.executable, "-m", "DuIvyTools.DuIvyTools.DIT", <cmd>, ...]`，MUST NOT 在 web 进程内直接实例化命令类
- **FR-009**: 每次运行 MUST 分配独立 run 目录 `<runs 根>/<job_id>/`，子进程 `cwd` MUST 设为该目录，所有 `-o`/`-csv` MUST 重定向到该目录；runs 根 MUST 为**启动 `dit web` 时的当前目录**下的 `DIT_web_run`（`--runs` 可显式覆盖），MUST NOT 位于 `~/.cache` 或任何用户主目录
- **FR-010**: 子进程 MUST 被强制追加 `-ns`（禁止 GUI 弹窗）；出图命令 MUST 强制 `-eg matplotlib` 并给出 `-o` 目标文件名
- **FR-011**: 系统 MUST 以不超过 1 秒的间隔流式推送日志增量（`?since=<游标>` 语义），并在终态（done/failed/cancelled）停止轮询
- **FR-012**: 系统 MUST 支持取消任务（terminate → 宽限 3 秒 → kill），且 MUST 提供 `POST /api/job/{id}/cancel` 路由；界面 MUST NOT 渲染取消按钮（极简：一次点击一次绘制）
- **FR-013**: 系统 MUST 将任务日志完整落盘到 `<runs 根>/<job_id>/run.log`，并提供下载
- **FR-014**: 系统 MUST 提供产物下载（出图命令的 PNG，以及 `-csv` 附带表格等），响应 MUST 设置正确的 `Content-Type` 与 RFC 5987 文件名
- **FR-015**: 图表 MUST 由服务端生成图片文件后由前端内嵌展示；**MUST NOT** 在浏览器里重算数据
- **FR-016**: 交互式图表（US3）MUST 与静态图同源同数据，且 MUST 明确标注其引擎与数据来源
- **FR-017**: 所有校验/argv 拼装/日志差分/产物扫描逻辑 MUST 位于 `web/core.py` 纯函数层并可单元测试；`web/app.py` 与模板 MUST 只做胶水；Web 层 **MUST NOT** 打开用户的输入文件（不解析、不预填）
- **FR-018**: 遇到损坏/缺失输入 MUST 由 DIT 自己报错并在页面原样展示（日志 + 退出码），页面本身 MUST NOT 崩溃（不 500）
- **FR-019**: 静态资源 MUST 全部本地打包（无 CDN）；`/static` MUST 使用 `no-cache`（ETag 协商），HTML/API MUST 使用 `no-store`
- **FR-020**: 安全头 MUST 包含 CSP（`default-src 'self'`）、`X-Frame-Options: DENY`；非回环绑定时 MUST 要求 token
- **FR-021**: 任务表 MUST 保留最近 `MAX_JOBS` 个任务（默认 18），超出淘汰最旧终态任务
- **FR-022**: 系统 MUST 在应用退出时终止所有运行中子进程，并删除整个 runs 根；删除前 MUST 校验 `.dit_web` 标记，标记缺失或删除失败 MUST NOT 让退出失败

### Key Entities

- **Workspace**（新）：已挂载的工作区根目录 + 按类型分组的文件索引（路径、大小、mtime）
- **CommandSpec**（新，纯数据）：命令名 → 允许参数集、必填项、输入类型、输出类型、是否写文件、UI 分组
- **ParamSpec**（新，纯数据）：单个参数的声明（flag、类型、choices、nargs、默认值、帮助文本）
- **Job**（新）：`id`/`command`/`params`/`argv`/`status`(pending|running|done|failed|cancelled)/`returncode`/`started`/`ended`/`log_lines`/`artifacts`
- **Artifact**（新）：run 目录内的产物（name、相对路径、size、kind: image|text|csv|other）

## Success Criteria *(mandatory)*

- **SC-001**: 9 个出图命令在 Web 上全部可执行，且产物与命令行逐字节一致（文本 diff / 图片像素比对），覆盖率 100%
- **SC-002**: 挂载含 200 个文件的工作区后，总览页首次渲染 < 2 秒
- **SC-003**: 选好参数点「绘制」之前，页面不启动任何子进程、不写任何文件（测试断言 `spawn.calls == []` 且工作区文件树不变）
- **SC-004**: 核心包零污染——`pip install DuIvyTools` 不引入任何 web 依赖，`dit web` 在无 `[viz]` 时报清晰的缺依赖提示而非 ImportError 栈
- **SC-005**: 纯函数层单测 ≥ 25 个用例，覆盖 schema 完整性（9 个出图命令全覆盖）、argv 拼装、日志差分、产物扫描、路径 confinement
- **SC-006**: 零越权写入——任何命令运行的产物路径都位于 `DIT_web_run/` 内（测试断言工作区文件树与 HOME 在运行前后完全一致）
- **SC-007**: 前端视觉与参考项目一致：同一套 `app.css` 设计令牌、同一布局骨架、同一组件形态

## Assumptions

- 本机单用户工具：无多用户、无鉴权体系（仅回环绑定下不启用 token）、无并发压力设计
- 不做文件上传：输入文件通过「工作区路径 + 文件列表选择」引用本机文件
- 不改动 DIT 核心（`DIT.py`/`utils.py`/`Commands/`/`FileParser/`/`Visualizer/`）的既有行为；唯一可能的例外见 plan.md 决策 D2（需用户单独授权）
- 不做 SPA：服务端渲染模板 + 少量原生 JS；关闭 JS 时仍可挂载工作区，但「绘制」依赖 JS（按钮通过 `fetch` 提交 JSON）
- 保留 DIT 原有 CLI 行为不变，Web 与 CLI 并存
- 参考项目 `DuIvyInteractions` 的 Web 实现仅作**只读参考**，不引入其为依赖（避免循环依赖：它依赖 DIT）
