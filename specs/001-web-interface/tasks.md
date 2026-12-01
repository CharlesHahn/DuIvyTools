# Tasks: Web 界面（在浏览器里操作 DIT 全部功能）

**Input**: 设计文档 `spec.md`、`plan.md`、`ui-design.md`

**Prerequisites**: `ui-design.md` 的五条硬规则与命令归属表是**实现契约**，先读它。

**Organization**: 按模块分组。

---

## 实施状态（2026-12-01 更新）

**Phase 1–9 已全部完成并通过验收。**

| 验证项 | 结果 |
|---|---|
| `pytest Tests/web/` | **682 passed** |
| `pytest Tests/`（全仓库回归） | **1238 passed**（含既有 556 例，零破坏） |
| 端到端真跑（TestClient + 真子进程） | 挂载→选文件→`xvg_show`→done→下载 259984 字节合法 PNG |
| 工作区零变更（INV-6） | 跑完写文件命令后 21 个文件 `(size, mtime_ns)` 完全一致 |
| 路径穿越 | `/download/{id}/../../conftest.py` → 404；URL 编码变体 → 400 |
| 失败判定（INV-9） | 故意传错参数：`status=failed`、`returncode=0` 如实保留、徽章红色 |
| 取消流程 | terminate → cancelled，页面徽章正确 |
| 串行拒绝 | 第二个任务被拒，S1 顶部 banner 提示 |
| 真实 uvicorn | `GET /` 200、静态资源 200、CSP/X-Frame-Options/Cache-Control 全对 |
| 命令归属唯一性（INV-1） | 拿 `DIT.py`/`utils.py` 源码 AST 做真值的独立脚本，14 项全 PASS |

实际交付：`web/` 合计 4029 行（core 1543 / app 1065 / jobs 357 / 模板 305 / 静态 764）；
`Tests/web/` 合计 2853 行、4 个测试文件、682 个用例。

---

## Format: `[ID] [P?] [模块] Description`

- **[P]**: 可并行（不同文件，无依赖）

---

## Phase 1: Setup（骨架与打包）

- [ ] **T001** [Setup] 建 `DuIvyTools/DuIvyTools/web/{static,templates}/` 与 `Tests/web/`，各补 `__init__.py`（仅 Python 包需要）
- [ ] **T002** [Setup] `setup.py`：`extras_require` 增加 `"viz": ["fastapi>=0.100", "uvicorn>=0.20", "jinja2>=3.0", "httpx>=0.24"]`
- [ ] **T003** [Setup] `setup.py`：`package_data` 增加 `DuIvyTools/web/templates/*.html`、`DuIvyTools/web/static/*`（漏了会装包后 404）
- [ ] **T004** [Setup] `DIT.py`：`cmds` 列表加 `"web"`，`cmds_infos` 加说明；`run()` 内 `web` 分支**惰性导入** `web.app`，解析 `--port/--host/--root`，不经过 `Parameters`

## Phase 2: core.py — 命令 schema（US1 地基）

- [ ] **T005** [core] `web/core.py`：`ParamSpec` 数据类（`name/flag/long_flag/kind/help/required/choices/default/accepts/nargs`），`kind ∈ {flag,text,int,float,choice,multi_text,file,file_multi}`
- [ ] **T006** [core] `web/core.py`：`CommandSpec` 数据类（`name/summary/group/output_kind/writes_files/params/example`），`group ∈ {xvg,xpm,ndx,gro,tool}`，`output_kind ∈ {figure,file,text,figure+file}`
- [ ] **T007** [core] `web/core.py`：注册全部 **24** 个 `CommandSpec`，逐个对照 `DIT.py` 的 `cmds` 与各命令 docstring 的 `:Parameters:` 段
- [ ] **T008** [core] `web/core.py`：`COMMANDS`（dict）、`COMMANDS_FOR_INPUT`（`xvg/xpm/ndx/gro` → 命令元组）、`TOOLBOX_COMMANDS`（4 个）、`FIGURE_COMMANDS`/`WRITE_COMMANDS`/`TEXT_COMMANDS`
- [ ] **T009** [core] `web/core.py`：`default_command(input_kind) -> str`（xvg→`xvg_show`、xpm→`xpm_show`、ndx→`ndx_show`、gro→`find_center`）

## Phase 3: core.py — argv 与校验

- [ ] **T010** [core] `web/core.py`：`FieldError` 数据类 + `validate(spec, form) -> list[FieldError]`（必填、类型、choices、文件存在性）
- [ ] **T011** [core] `web/core.py`：`build_argv(spec, form, run_dir) -> list[str]`——按 schema 拼 `-f/-o/-c/-l/-b/-e/-dt/-x/-y/-t/-eg/-m/-al/-smv` 等，多值展开为空格分隔
- [ ] **T012** [core] `web/core.py`：argv 后处理——出图命令强制 `-ns` + `-eg matplotlib` + `-o <run_dir>/<name>.png`；写文件命令的 `-o`/`-csv` 重写为 run 目录内相对名（INV-3/INV-4）
- [ ] **T013** [core] `web/core.py`：`preview(argv) -> str`（`shlex.quote` 单行展示）

## Phase 4: core.py — 工作区与产物

- [ ] **T014** [core] `web/core.py`：`scan_workspace(root) -> WorkspaceIndex`——只列 `.xvg/.xpm/.ndx/.gro`（**不列 pdb/mdp**），分组并带 size/mtime
- [ ] **T015** [core] `web/core.py`：`file_metadata(path) -> dict`——解析文件头给元信息（xvg 列名/图例/行数、xpm 标签/值域、ndx 组名与原子数、gro 原子数）。**必须捕获 `SystemExit`**（DIT 解析器出错时 `error()` 会 `sys.exit()`，不能让它逃逸出请求线程）与 `Exception`；解析期间用 `contextlib.redirect_stdout` 吞掉 DIT 的彩色输出
- [ ] **T016** [core] `web/core.py`：`confine(root, raw) -> Path`——路径必须落工作区内，越界抛 `OutOfRoot`
- [ ] **T017** [core] `web/core.py`：`recent_workspaces()` 读写 `~/.cache/DuIvyTools/web_recent.json`（≤10 条，损坏静默重建）
- [ ] **T018** [P] [core] `web/core.py`：`scan_artifacts(run_dir) -> list[Artifact]`——按扩展名分 image(png/svg/pdf)/text(csv/dat/xvg/xpm/ndx/mdp/style)/other，带 size 与相对路径

## Phase 5: jobs.py — 任务运行器

- [ ] **T019** [jobs] `web/jobs.py`：`Job` 数据类 + 状态机 `pending → running → done|failed`，active 可进 `cancelled`；`finish()` 对已取消任务保持 `cancelled`
- [ ] **T020** [jobs] `web/jobs.py`：`JobManager.start(command, argv, run_dir)`——`Popen(argv, stdout=PIPE, stderr=STDOUT, text=True, bufsize=1, cwd=run_dir)`；已有 active 时抛 `RunInProgress`
- [ ] **T021** [jobs] `web/jobs.py`：守护线程逐行读 stdout 入 `deque(maxlen=2000)`，同时追加写 `<run_dir>/run.log`；日志头部写 argv/cwd/版本/启动时间
- [ ] **T022** [jobs] `web/jobs.py`：`lines_since(job_id, cursor) -> (lines, next_cursor)`、`recent() -> list[Job]`（≤18，只淘汰终态）
- [ ] **T023** [jobs] `web/jobs.py`：`cancel()`——`terminate()` → 宽限 3 秒 → `kill()`；`shutdown()` 终止全部（lifespan 调用）
- [ ] **T024** [jobs] `web/jobs.py`：`spawn` 可注入（默认 `subprocess.Popen`），供测试用 FakeProcess

## Phase 6: app.py — 路由与中间件

- [ ] **T025** [app] `web/app.py`：`create_app(root=None, runs_dir=None)` 工厂 + 服务端 `state`（`root/index/jobs/lock:RLock`）
- [ ] **T026** [app] 页面路由：`GET /`（三态渲染）、`POST /workspace`（挂载→302）、`GET /f/{kind}/{name}`（选中文件→S1）、`GET /c/{command}`（工具箱动作→S1）、`POST /run`（提交→302 到 `/j/{id}`）、`GET /j/{job_id}`（S2）、`GET /error`
- [ ] **T027** [app] 片段路由（供 app.js 片段替换）：`GET /x/form?command=`（表单 HTML）、`GET /api/job/{id}?since=`（日志增量 JSON）、`POST /api/job/{id}/cancel`
- [ ] **T028** [app] 下载路由：`GET /download/{job_id}/{name}`——产物名必须 confine 到该 run 目录，`Content-Disposition` 用 RFC 5987
- [ ] **T029** [app] 中间件：`GZipMiddleware(minimum_size=1024)`；安全头（CSP `default-src 'self'`、`X-Frame-Options: DENY`）；缓存头（`/static` no-cache、HTML/API no-store、产物 immutable）
- [ ] **T030** [app] 统一错误通道（`/api/`→JSON、`/download/`→纯文本、其余→`error.html`），不泄漏栈
- [ ] **T031** [app] lifespan：`jobs.shutdown()`
- [ ] **T032** [app] `DIT.py::_run_web()`——端口试连顺延 ≤10、延迟 0.5s 开浏览器、非回环要求 token、缺 `[viz]` 打印安装指引

## Phase 7: 前端（模板 + 样式 + 脚本）

- [ ] **T033** [P] [web] 从参考项目只读拷入 `app.css`，替换品牌渐变块与 `--c-*` 八色/`data-t` 段为 DIT 色环（`--chart-primary:#38A7D0` 等）
- [ ] **T034** [web] `templates/base.html`：顶栏（56px 毛玻璃）+ 侧栏（236px）+ `main.content`；侧栏四段：工作区/文件/工具/最近运行
- [ ] **T035** [web] `templates/console.html`：主区三态互斥渲染——S0 挂载表单（含最近工作区）、S1 动作下拉 + schema 驱动表单 + 命令行预览、S2 状态徽章 + 日志 + 产物 + 结果图
- [ ] **T036** [web] `templates/error.html`
- [ ] **T037** [web] `static/app.js`：动作切换（fetch `/x/form` 换表单片段）、表单实时生成命令行预览、提交、800ms 轮询 `since` 增量追加日志、终态停止、"返回"回 S1

## Phase 8: 测试

- [ ] **T038** [P] [test] `Tests/web/test_web_core.py`：INV-1（24 命令并集与唯一性）、INV-2（flag ⊆ Parameters）、INV-3/INV-4（argv 强制项与路径隔离）、validate、preview 转义、workspace 扫描与 confine 越界、metadata 对损坏文件不抛 `SystemExit`、artifacts 分类
- [ ] **T039** [P] [test] `Tests/web/test_web_jobs.py`：状态机全路径、取消宽限 kill、`since` 游标不重不漏、并发拒绝、LRU 只淘汰终态、日志落盘
- [ ] **T040** [P] [test] `Tests/web/test_web_routes.py`：TestClient 冒烟（三态页面 200）、INV-5（GET 不产生文件不起子进程）、INV-8（三态容器互斥）、安全头、缓存头、下载文件名编码、路径越界 4xx
- [ ] **T041** [test] 全量回归：`pytest Tests/ --ignore=Tests/_deprecated --ignore=Tests/fixtures`（既有 556 用例必须全绿）

## Phase 9: 端到端验证

- [ ] **T042** [verify] 24 命令逐一跑通（用 `Tests/fixtures/`），产物与命令行直跑 diff，覆盖 SC-001
- [ ] **T043** [verify] INV-6：运行前后工作区 `(path,size,mtime_ns)` 快照完全一致
- [ ] **T044** [verify] 性能：200 文件工作区首屏、10⁴ 行 xvg 元信息解析计时（SC-002/SC-003）
- [ ] **T045** [verify] 视觉核验：设计令牌、骨架尺寸、组件形态与参考项目逐项对照（SC-007）
- [ ] **T046** [verify] `dit web` 实机启动冒烟：端口顺延、自动开浏览器、缺依赖提示

---

## Notes

- `T004`/`T032` 是对既有核心文件 `DIT.py` 的**唯一改动**，只是新增分派分支，不动既有命令路径。
- `T033` 是跨仓库拷贝资产（同作者、GPLv3），开工前需用户确认。
- US3（交互式图表）**已推迟**，不列入本清单；D2 决策悬置。
- US4（历史/重跑）已并入侧栏"最近运行"（T034/T026），不单立故事。
- `T015` 的 `SystemExit` 捕获是硬要求：DIT 解析器出错走 `error()`→`sys.exit()`，在 web 线程里会逃逸成 500 甚至杀死请求处理。
