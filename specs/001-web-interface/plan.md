# Implementation Plan: Web 界面（在浏览器里操作 DIT 全部功能）

**Branch**: `web` | **Date**: 2026-11-30 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/001-web-interface/spec.md`

## Summary

给 DIT 加一个本地 Web 界面：`dit web` 启动 FastAPI（仅 127.0.0.1），
侧栏挂载工作区、按类型列出 xvg/xpm；出图操作台以**声明式 schema**
为 9 个出图命令自动生成表单，提交后经 subprocess 调用 DIT 自身 CLI，
产物隔离在 `runs/<job_id>/`，页面流式展示日志并内嵌结果图。
逻辑全部下沉 `web/core.py`（纯函数，可单测），`web/app.py` 只做路由与模板胶水。
前端直接复用参考项目 `DuIvyInteractions` 的设计系统（`app.css`）、pjax 路由器
（`router.js`）与 vendored Plotly，保证审美一致、零构建链、完全离线。

## Technical Context

**Language/Version**: Python 3.11（DIT 当前开发环境；`setup.py` 未声明 `python_requires`，
实施期建议补 `>=3.9` 以对齐依赖可用性）

**Primary Dependencies**: FastAPI（路由）+ Uvicorn（服务）+ Jinja2（模板）+ httpx（TestClient）；
前端为 vendored `plotly-basic.min.js`（~1MB，MIT）与 `app.css`/`router.js`（来自参考项目，
同作者同许可 GPLv3）。**不引入** tailwind/bootstrap/node 构建链，**不引入** plotly.py 新依赖
（它是 DIT 既有核心依赖，但决策 D2 决定是否使用）。

**Storage**: 无数据库。运行时状态在服务端内存（`state` dict + `RLock`）；
run 产物落盘 `<启动 cwd>/DIT_web_run/<job_id>/`（`--runs` 可显式覆盖）；启动时清空残留、
退出时整树删除，不写任何别的路径（没有最近工作区、没有主目录缓存）。

**Testing**: pytest（仓库约定：显式文件列表）。纯函数层用 tmp 目录构造 xvg/xpm fixture；
路由用 FastAPI `TestClient`（不真起 uvicorn）；subprocess 用 `FakeProcess` 注入
`JobManager(spawn=...)`（参考项目验证过的注入点）。

**Target Platform**: 本机 `127.0.0.1`（`--host` 可覆盖）；Windows/Linux/MacOS 同等对待
（DIT 现有代码跨平台）。

**Project Type**: 既有 CLI 库的子命令（`dit web`）+ 同包内本地 web-service。

**Performance Goals**: 200 文件工作区首屏 < 2 s（SC-002）；页面不解析输入文件，选文件不触发渲染（SC-003）。

**Constraints**: 只绑回环；核心包零 web 依赖；**任何运行产物不得写入用户工作区**（SC-006）；
任何页面面对损坏输入不 500；不改动 DIT 既有 CLI 行为。

**Scale/Scope**: 单用户单任务；9 个出图命令 × 各 6–31 个参数；工作区可达 10³ 文件；xvg 可达 10⁵ 行。

## Constitution Check

*GATE: 通过（对照 `AGENTS.md` 编程哲学与 DIT 既有规范）*

| 门 | 结论 |
|---|---|
| 零越界 | ✅ 只新增 `web/` 一个包（core.py/jobs.py/app.py）+ `DIT.py` 加子命令注册 + `setup.py` 加 extra/package_data + `Tests/web/`；**不改** `Commands/`/`FileParser/`/`Visualizer/`（D2 若选 A 是唯一例外，需单独授权） |
| KISS（函数 ≤20 行、类 ≤100 行） | ✅ 参考项目 `app.py` 1924 行的教训已记录（见"发现但不处理"）；本项目按职责拆 6 个纯函数模块 + 1 个薄路由模块 |
| 显式优于隐式 | ✅ 命令 schema 是显式数据表（非魔法推断）；所有常量具名；全函数带类型注解 |
| 单一职责、依赖单向 | ✅ `web/app.py` → `web/core.py` → DIT `FileParser/`；`core.py` 不 import fastapi，`jobs.py` 不 import fastapi |
| 不做"可能有用"的功能 | ✅ 明确非目标：多用户/鉴权体系/文件上传/SPA/浏览器端重算/3D 分子视图 |
| 可复现 | ✅ 每个 job 的 argv 与 cwd 落盘到 `run.log` 头部，产物可逐字节复算 |

## Project Structure

### Documentation (this feature)

```text
specs/001-web-interface/
├── spec.md              # 功能规格
├── plan.md              # 本文件
└── tasks.md             # 任务拆解
```

### Source Code (repository root)

```text
DuIvyTools/DuIvyTools/
├── web/                         # 一个包，三个 Python 模块
│   ├── __init__.py
│   ├── core.py                  # 纯函数：9 个出图命令 schema + argv 拼装/校验 + 工作区扫描 + 产物扫描
│   ├── jobs.py                  # 有副作用：Job 状态机 + JobManager（subprocess + 日志缓冲）
│   ├── app.py                   # 薄胶水：create_app() 路由 + 中间件 + Jinja + 静态挂载
│   ├── static/
│   │   ├── app.css              # 拷自参考项目设计系统（替换品牌色/删 DII 专属段）
│   │   └── app.js               # 动作切换 + 表单渲染 + 命令行预览 + 轮询换视图
│   └── templates/
│       ├── base.html            # 顶栏 + 侧栏 + main.content
│       ├── console.html         # 主区三态（S0 空态 / S1 表单态 / S2 结果态）互斥渲染
│       └── error.html           # 错误页
├── Commands/  FileParser/  Visualizer/     # 不动
├── utils.py                                # 不动
└── DIT.py                                  # + "web" 加入 cmds 列表；web 子命令分派
setup.py                         # + extras_require["viz"] + package_data(web)
Tests/
├── web/
│   ├── __init__.py
│   ├── test_web_core.py         # schema 9 命令完整性 + argv + 校验 + 工作区/产物扫描
│   ├── test_web_jobs.py         # 状态机、取消宽限、日志游标、并发拒绝（FakeProcess 注入）
│   └── test_web_routes.py       # TestClient 路由冒烟 + 安全头 + 缓存头 + 三态互斥
```

**Structure Decision**: 全部功能收在 `web/` 一个包里，只按"有无副作用"切成两半：
`core.py`（纯函数，可单测）与 `jobs.py`（起子进程，唯一有副作用处），`app.py` 只做路由粘合。
不做 `webviz/` 那样的双层目录——DIT 本身是 `Commands/*.py` 三文件装 24 个命令的风格，
多开一个包只会增加导航成本。模板也压到 3 个：三态共用一个 `console.html`，
靠 `{% if %}` 分支保证互斥，从结构上杜绝"两个视图同时存在"的可能。

## 关键技术决策

> **2026-12-02 范围已收窄**：Web 只保留 9 个出图命令（见 `spec.md`「范围收窄」）。下表 D1–D14 是历史决策
> 记录，原样保留；其中「24 命令全覆盖」一类的表述已不成立，命令面以下文「参数 schema（收窄后）」为准。

| # | 决策 | 依据 |
|---|---|---|
| **D1** | **出图路径：强制 `-eg matplotlib -ns -o <run_dir>/<fig>.png`**，再由前端内嵌该文件 | 只有 matplotlib 的 `final()` 能 `savefig()` 且覆盖全部 10 种图型；plotly 的 `final()` 明确无法保存（只 warn 后 `.show()`）；`-ns` 防 GUI 弹窗。零核心改动即获 100% 命令覆盖（spec SC-001） |
| **D2** | **交互式图表方案（需用户拍板）**：<br>**A（推荐）** 给 `Visualizer_plotly.final()` 增加 `-o *.json` / `*.html` 保存分支（约 10 行），Web 以 `-eg plotly -o fig.json` 产出 Plotly figure JSON，浏览器用 vendored plotly.js 渲染 → 复用 DIT 自己的图型组装，零重复。<br>**B** 在 `web/core.py` 自行组装 Plotly JSON（零核心改动，但重复 Line/Scatter/Stack/Bar/Box/Ramachandran/Pcolormesh/3D/Contour 九种图型逻辑）。 | A 唯一代价是改一个核心文件（违反"不改核心"），需单独授权；B 违反 DRY 但完全不动核心。**在用户拍板前，US3 不实施**，US1/US2 全走 D1 静态图 |
| **D3** | **声明式 schema 驱动表单**：`core.py` 用 `CommandSpec`/`ParamSpec` 数据类描述 24 命令，模板按 schema 渲染控件，同一模块反向把表单拼回 argv | 24 命令 × ~35 参数手写 24 套模板不可维护；schema 单一数据源同时服务表单、校验、argv 三处 |
| **D4** | 子进程调用 **`[sys.executable, str(DIT_ENTRY), <cmd>, ...]`**（按路径直接跑仓库里的 `DIT.py`），`cwd=run_dir` | 复用 CLI 全部校验与日志语义。**不用 `-m DuIvyTools.DuIvyTools.DIT`**：实测 `-m` 会解析到 site-packages 的已安装副本（版本可能与正在运行的代码不同，开发期尤其误导），按路径调用确保"web 跑的就是它自己这份代码"。`cwd=run_dir` 使 `mdp_gen`/`ndx_split`/`show_style` 的默认文件名落在 run 目录而非工作区 |
| **D5** | **输出硬隔离**：写文件命令**始终显式注入 `-o`**（不依赖 DIT 默认名），且目标必在 run 目录内；工作区只读 | `xpm2csv`/`xpm2dat` 的默认名是 `"dit_" + input[0].split(".")[0] + 后缀`，绝对路径下会生成 `dit_D:\...\x.csv` 这种非法名并直接 `OSError`（已实测）；且 `check_output_exist()` 只防覆盖不防越界。SC-006 用 mtime 断言守护 |
| **D6** | **日志：`since` 游标增量 + `run.log` 落盘（Web 侧写入）** | 不在 DIT CLI 里加 Tee（那是核心改动）；Web 捕获 stdout 后自行追加写 `runs/<id>/run.log`，效果等价且零侵入 |
| **D7** | `[viz]` extra + `dit web` 惰性导入 | `pip install DuIvyTools` 零污染（SC-004）；缺依赖时报"请安装 `pip install DuIvyTools[viz]`"而非 ImportError 栈 |
| **D8** | **只拷贝 `app.css`**（1881 行设计系统）；**不拷** `router.js`（pjax）与 `plotly-basic.min.js` | 用户已拍板"直接拷贝核心文件"（2026-11-30），但按极简复核后收窄：① 本项目页内交互只有"切动作/刷日志/换视图"，本质是片段替换，用 ~60 行 `app.js` 的 fetch + innerHTML 即可，216 行 pjax 路由器属过度设计；② 交互图（US3）已推迟，plotly 1MB 资产当前无用武之地。**只保留真正承载审美的 `app.css`**。需替换：品牌渐变块、DII 的 8 个 `--c-*` 类型色（换成 DIT mplstyle 色环）、`data-t` 映射段 |
| **D9** | 端口顺延 ≤10 次 + 延迟 0.5 s 自动开浏览器 + 仅回环时免 token | 对齐参考项目 `_run_web()`；回环绑定下 token 无安全收益，仅 `--host 0.0.0.0` 时强制 |
| **D10** | 服务端内存 `state` + `RLock`，无会话体系 | 单用户本地工具；参考项目 D4 已验证 |
| **D11** | **单任务并发**：默认拒绝并发（`replace=False`，已有 active 任务时拒绝新提交并说明）；自动重绘路径使用 opt-in 的 `replace=True` 取消并替换 | DIT 命令是 CPU 密集的分钟级任务，并发只会互相拖慢；实现上省掉队列复杂度；替换语义为工作台 700 ms 防抖自动重绘所需，任务表仍保证同一时刻至多一个 active |
| **D12** | 模板配置注入 `<script id="xxxConfig" type="application/json">{{ cfg \| tojson }}</script>` | 参考项目验证过的模板/JS 解耦手段，前端 `JSON.parse(textContent)` |
| **D13** | 四级缓存头：`/static` → `no-cache`（ETag）；HTML/API → `no-store`；产物 → `private, max-age=31536000, immutable`（按 run_id 内容不可变） | 参考项目 `app.py:133-145` 的成熟做法；run 目录内容一次性生成、永不改写，天然适格 immutable |
| **D14** | 打包：`setup.py` 的 `extras_require` 加 `viz`，`package_data` 加 `DuIvyTools/web/templates/*.html` 与 `DuIvyTools/web/static/*` | DIT 用 `setup.py`（非 pyproject.toml），且 `packages=["DuIvyTools"]` 只声明顶层包、靠 `package_data` 带子目录文件 —— 新增 web 资源必须显式列进 `package_data`，否则装包后 404 |

## DIT 品牌色（D8 替换用，已核实）

`app.css` 里参考项目的 `--c-*` 八色是 DII 的相互作用类型色，本项目须换成 DIT 自己的配色。
DIT 的图样式色环定义在 `DuIvyTools/DuIvyTools/data/mplstyle/DIT.mplstyle`：

```
axes.prop_cycle: cycler('color',
  ['38A7D0', 'F67088', '66C2A5', 'FC8D62', '8DA0CB',
   'E78AC3', 'A6D854', 'FFD92F', 'E5C494', 'B3B3B3'])
```

前两位 `#38A7D0` / `#F67088` 正是参考项目品牌渐变的两个色——两边的视觉基因同源。
Web 端沿用该色环作为图表主色与分类色（`--chart-primary: #38A7D0`、
`--chart-secondary: #F67088`、`--chart-tertiary: #66C2A5` …），品牌渐变保持不变。

## 参数 schema（收窄后：只剩出图命令）

按"是否出图 / 是否写文件"把 24 个 CLI 命令分三类（历史分类，保留如下）：

| 类 | 命令（逐个已核实） | Web 处理 |
|---|---|---|
| **A. 出图**（9） | `xvg_show`(L161) `xvg_compare`(L380) `xvg_show_distribution`(L919) `xvg_show_scatter`(L1191) `xvg_show_stack`(L1370) `xvg_box_compare`(L1530) `xvg_ave_bar`(L1727) `xvg_rama`(L1925) `xpm_show`(L342-352 四模式: pcolormesh/3d/contour/imshow) | **保留**：强制 `-eg matplotlib -ns -o <run>/fig.png`；结果区内嵌图片。其中 `xvg_compare`/`xvg_show_distribution`/`xvg_ave_bar` 另支持 `-csv`（同时出表，作附加产物） |
| **B. 写数据产物、不出图**（12） | `xvg_energy_compute`(L688) `xvg_combine`(L547) `xpm2csv`(L461) `xpm2dat`(L535) `xpm_diff`(L652) `xpm_merge`(L757) `mdp_gen`(L72) `show_style`(L171) `dccm_ascii`(L361) `dssp`(L413-414) `ndx_add`(L650) `ndx_split`(L717) | **已移出 Web**（2026-12-02 范围收窄）；CLI 不变 |
| **C. 纯文本输出**（3） | `xvg_ave`(L544) `find_center` `ndx_show`(L744) | **已移出 Web**（2026-12-02 范围收窄）；CLI 不变 |

> 合计 9 + 12 + 3 = 24，与 `DIT.py:26-51` 的 `cmds` 列表一一对应。**Web 只取 A 类**，
> 因此 `core.COMMANDS` 只有 9 项，`COMMANDS_FOR_INPUT` 只有 `xvg` / `xpm`，`TOOLBOX_COMMANDS` 为空。
> 注：`xvg_ave` 与 `xvg_energy_compute` **不出图**——初版草稿曾误将其归入出图类，已按代码核实纠正。

## 复刻参考项目时的显式取舍

| 参考项目有 | 本项目 | 理由 |
|---|---|---|
| Mol\* 3D 分子视图（`structure.js` 1929 行 + 5MB vendor） | **不做** | DIT 不处理拓扑/轨迹，无 3D 语义 |
| `visualizers/structure.py`（MDAnalysis/CIF） | **不做** | DIT 无此依赖 |
| canvas 矩阵虚拟化（`matrix.js`） | **降级**：服务端出图（D1），大 xpm 用 matplotlib 渲图 | 先保通用；若实测 xpm 交互需求强再补 |
| token 鉴权体系（含爆破计数） | **仅非回环绑定启用** | 本地工具，回环下无安全增量 |
| `dii-run.log` 的 CLI 侧 Tee | **Web 侧写 `run.log`**（D6） | 避免改 DIT 核心 |
| 单文件 `app.py` 1924 行 | **拆 6 + 1 模块** | 不重复其技术债 |

## Evaluation (SC 对照)

| SC | 验证方式 |
|---|---|
| SC-001（9 个出图命令全覆盖、产物一致） | 参数化测试遍历 schema 全部 9 个命令，各跑一次 fixture，断言 `returncode==0` 且产物存在；附加表格与命令行直跑 diff |
| SC-002（200 文件首屏 < 2s） | 构造 200 个 xvg fixture，TestClient 计时 |
| SC-003（10⁴ 行 xvg 预览 < 1.5s） | 生成 10⁴ 行 fixture，预览端点计时 |
| SC-004（核心零污染） | 无 `[viz]` 环境下 `import DuIvyTools` 不触碰 fastapi；`dit web` 给出友好缺依赖提示 |
| SC-005（纯函数 ≥25 用例） | `Tests/web/` 各文件用例统计 |
| SC-006（零越权写入） | 运行前后对工作区文件树做 `(path, size, mtime_ns)` 快照比对，必须完全一致 |
| SC-007（视觉一致） | 人工对照：设计令牌值、布局尺寸、组件形态与参考项目逐项核 |

## 待用户决策（阻塞 US3）

**D2 交互式图表**：选 A（改 `Visualizer_plotly.py` 约 10 行，换来复用 DIT 自身 plotly 图型组装）
还是 B（不动核心，`web/core.py` 重写九种图型）？

US1（出图操作台，含 9 个出图命令）与 US2（文件元信息预览）**不受此决策阻塞**，可直接开工。
