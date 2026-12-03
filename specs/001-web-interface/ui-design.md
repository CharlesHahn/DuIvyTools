# UI 设计契约：DIT 的薄壳

**Branch**: `web` | **Date**: 2026-12-03 | **Status**: 实施契约（当前真实模型，与代码一一对应）

> DIT 是一个极简 CLI：`dit xvg_show -f a.xvg` → 一张图。
> Web 界面只是它的薄壳：**选命令 → 选文件 →（可选）调参数 → 点「绘制」→ 看图**。
> 除此之外的一切都是噪音，已经删掉：没有自动重绘，没有预解析，没有预填，没有历史。

## 1. 一条流水线

```
左栏点命令 ──▶ 中栏点文件 ──▶ 右栏填参数（可选）──▶ 点「绘制」──▶ 中栏看图
```

- 页面加载不绘制任何东西，不解析任何文件。
- 换命令、换文件、改参数都**不会**发起渲染；只有「绘制」按钮会。
- 渲染期间按钮变成「绘制中…」并禁用；结束后恢复，图上屏。

## 2. 三栏骨架

| 栏 | 宽度 | 内容 |
|---|---|---|
| 左：命令 | 180px | 9 个出图命令平铺，`命令名`（mono）+ `CommandSpec.label`（中文说明）；当前命令高亮 |
| 中：工作区 | flex | 工作区路径与「挂载/切换」表单 → 文件列表 → 图 → 命令回显 |
| 右：参数 | 300px | 当前命令的参数 + 「绘制」按钮 |

≤1100px 时三栏纵向堆叠（`.workbench { display: block; }`），不隐藏任何一栏。

## 3. 左栏：命令就是功能

- 只有 **9 个**会结束于 matplotlib 图的命令（`core.COMMANDS`），顺序见 `core.COMMANDS_FOR_INPUT`：
  `xvg_show` `xvg_compare` `xvg_show_distribution` `xvg_show_scatter` `xvg_show_stack`
  `xvg_box_compare` `xvg_ave_bar` `xvg_rama` `xpm_show`。
- 命令链接携带当前选择（`/?command=<name>&file=...`），所以刷新、书签、中键点击都落在同一个视图。
- 其余 15 个只计算/只导出的命令没有 Web 入口，CLI 完全保留。

## 4. 中栏：文件、图、回显

### 4.1 文件列表

- 只列当前命令能读的类型（`core.input_kind_of`）：xvg 命令列 `.xvg`，`xpm_show` 列 `.xpm`。
- **一行只有一个文件名**（工作区相对路径，mono，悬停显示完整路径）。
  不显示「4001 行 × 5 列」，不显示列名，不显示解析错误：Web 层根本不打开文件。
- `spec.multi_file` 为真用 checkbox，否则用 radio（`xvg_show` 单文件：它逐文件出图，
  第二张会带时间戳而 `/chart` 只取第一张）。

### 4.2 图

- 空态一行提示「选好文件与参数后，点右下角「绘制」」。
- 渲染中显示遮罩 + 「绘制中…」；成功后就地换图（`/chart/{job_id}?v=…`，图片可点开原图）。
- 失败时显示 `#chartError`：一行错误 + 日志末 10 行，旧图保留。

### 4.3 命令回显

- `<details class="echo">` 里显示真正执行的 `dit ...` 命令行（`shlex.quote` 风格转义）。
- 这是学习 CLI 的入口，不耗资源，保留。

## 5. 右栏：参数与「绘制」

- 渲染 `tier != "advanced"` 的参数（`data` 在前、`label` 在后），`advanced` 收进关闭的
  `<details class="advanced">`。
- **跳过 `-f`**（中栏文件区拥有它）与 **`-o`**（`build_argv` 强制覆盖到 run 目录）。
- 控件由 `ParamSpec.kind` 决定：`choice→select`、`int/float→number`、`flag→checkbox`、
  `text→text`、`multi_text→可增删文本行`。`help` 用 DIT 原文，不改写。
- **`-c` 是普通文本输入**（`multi_text`，可增删行），因为不再解析列名：
  - 字段旁一句提示（不改 help 原文）：`每行对应一个文件，多列用逗号，如 1,2、3`；
  - `columns_scope == "per_file"`：每个文件一行（行数与文件数不符 → 400，字段报错）；
  - `columns_scope == "shared"`（`xvg_ave_bar`）：只显示一行，不提供「添加」按钮；
  - `columns_scope == "none"`：不渲染该字段。
- 底部一个「绘制」按钮（`<button class="btn btn-primary" type="submit" id="renderBtn">`），
  是整个界面唯一的动作入口。
- 任何字段都不预填：没有「从文件头读标题/轴名」，`values` 全空。

## 6. 运行与产物

- `POST /api/render` 是唯一的渲染入口：`core.validate` 权威校验 → `core.build_argv`
  → `JobManager.start(..., replace=True)`。
- 图与 `-csv` 表都写在 `DIT_web_run/<job_id>/` 内；子进程 `cwd` 也是该目录。
- `GET /api/job/{id}?since=` 轮询增量日志与产物；`GET /chart/{id}` 取第一张图；
  `GET /download/{id}/{name}` 下载产物。
- `POST /api/job/{id}/cancel` 保留（路由可测），但界面**不提供**取消按钮。

## 7. `DIT_web_run` 生命周期（唯一的写路径）

```
<dit web 启动时的 cwd>/DIT_web_run        （或 --runs 显式指定）
```

| 时机 | 行为 |
|---|---|
| `create_app`（启动，先于任何请求） | 解析 runs 根并固化（`Path.cwd()/DIT_web_run`，只取一次）。目录不存在 → 创建；存在且为空或带标记 `.dit_web` → 清空内容后重新写标记；**存在、非空、无标记 → 拒绝启动**（`RuntimeError`，`dit web` 以非零码退出并打印原因）。随后写探针文件并删除，证明可写；不可写 → 同样立刻退出，报 `current directory is not writable: <path>` |
| 每次渲染 | `DIT_web_run/<8 位 token>/` 内落 `-o` 图、`-csv` 表、`run.log` |
| lifespan shutdown | `jobs.shutdown()` 终止所有子进程 → 校验标记仍在 → `shutil.rmtree(DIT_web_run)` 整棵树；只删这个目录，不碰父目录；删除失败（文件被占用）只记一条 warning，退出不失败；标记缺失 → 不删（防 `--runs` 误指用户数据） |

**零外溢**：除 `DIT_web_run/` 外，DIT 自己的代码不写任何路径——不写 `~/.cache`，
不写工作区，不写临时目录。（matplotlib 库自己的字体缓存不归本层管。）

## 8. 视觉

设计令牌不变：`--bg #f6f7f9` `--surface #fff` `--surface-2 #fbfbfd` `--border #e5e7eb`
`--text #0f172a` `--text-2 #475569` `--muted #7b8794` `--accent #4f46e5` `--accent-soft #eef2ff`
`--danger #b42318` `--radius 12px`；Chart 色环 `#38A7D0` `#F67088` `#66C2A5`。
顶栏 56px；正文 14px/1.55；mono 只用于路径、文件名、日志、命令行。

## 9. 安全与传输

- 每次响应带 CSP（`default-src 'self'`）、`X-Frame-Options: DENY`、`nosniff`、`no-referrer`。
- 缓存策略按前缀：`/static` → `no-cache`；`/download` → `immutable`；页面/API → `no-store`。
- 错误三通道：`/api/*` → JSON，`/download/*` → 纯文本，页面 → `error.html`；都不吐 traceback。
- 非回环绑定时强制 token；回环绑定不需要。

## 10. 明确不做（当前版本）

| 不做 | 理由 |
|---|---|
| 自动重绘（防抖 / 排队 / 载入即画） | 用户已选好参数，画不画由「绘制」决定；一次点击一次进程 |
| 文件解析与元信息展示（行数、列名、预填标题轴名） | Web 不读 xvg/xpm；读文件是 CLI 的事 |
| 最近工作区、运行历史、重跑 | 不落盘、无历史；`DIT_web_run` 退出即删 |
| 列名复选框、`/x/params` 片段接口 | `-c` 就是文本；右栏随页面渲染 |
| 三态向导（空态/表单态/结果态） | 三栏常驻，没有互斥状态机 |
| 交互式图表、文件预览图 | 静态 PNG 已满足「看结果」 |
| `.ndx` / `.gro` / `.mdp` / `.pdb` 文件列表 | 没有出图命令消费 |
| 取消按钮、多任务并行 | 极简；路由保留但界面不给按钮 |

## 11. 可测试的不变量

| # | 不变量 |
|---|---|
| INV-1 | 9 个出图命令在左栏恰好各出现一次，并集等于 `core.COMMANDS`，是 `DIT.cmds` 的子集 |
| INV-2 | 任何 `CommandSpec` 声明的 flag 都在 `Parameters` 真实 flag 集合内 |
| INV-3 | 出图命令的 argv 必含 `-ns`、`-eg matplotlib`，且 `-o` 指向 run 目录 |
| INV-4 | argv 里任何输出路径（`-o`/`-csv`）解析后必在 runs 根内 |
| INV-5 | GET 页面/静态资源不启子进程、不写文件；文件行里没有 `行 ×` 之类的解析结果 |
| INV-6 | 运行结束后工作区文件树 `(path,size,mtime_ns)` 与运行前完全一致 |
| INV-7 | `xvg_compare` 缺 `-c` 必报错（字段级错误，不启动子进程） |
| INV-9 | 任务「成功」不能只看退出码：`returncode == 0` 时仍要扫日志里的 `Error ->` / `CRITICAL ->` |
| INV-10 | `DIT_web_run` 在启动 cwd 下建、启动清残留、退出整树删除；无标记目录既不清理也不删除 |
| INV-11 | 除 `DIT_web_run` 外，HOME 与工作区零新增文件（渲染产物只落在 runs 根内） |
