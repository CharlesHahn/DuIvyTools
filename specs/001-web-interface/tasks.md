# Tasks: Web 界面（在浏览器里操作 DIT 的出图命令）

**Input**: 设计文档 `spec.md`、`plan.md`、`ui-design.md`

**Prerequisites**: `ui-design.md` 的五条硬规则与命令归属表是**实现契约**，先读它。

---

## 实施状态（2026-12-02）

### Phase 1–9 已完成（首个可交付版本，9 个出图命令）

| 验证项 | 结果 |
|---|---|
| `pytest Tests/web/` | 383 passed |
| `pytest Tests/`（全仓库） | 939 passed（既有 556 例零破坏） |
| 端到端真跑（TestClient + 真子进程） | 挂载→选文件→`xvg_show`→done→下载合法 PNG |
| 工作区零变更（INV-6） | 跑完写操作后文件树 `(size, mtime_ns)` 完全一致 |
| 路径穿越 | `/download/{id}/../../x` → 404；URL 编码变体 → 400 |
| 失败判定（INV-9） | 故意传错参：`failed`、`returncode=0` 如实保留、徽章红色 |
| 死入口 | `/c/*`、`/f/ndx/*`、`/f/gro/*` 全部 404 |
| 真实 uvicorn | 页面 200、静态 200、CSP/X-Frame-Options/Cache-Control 全对 |

已完成的模块（全部经主 agent 独立核验）：

- [x] **T001–T004** 骨架、`[viz]` extra、package_data、`dit web` 子命令 + 帮助信息
- [x] **T005–T009** `core.py` 声明式 schema（`CommandSpec`/`ParamSpec`）、命令归属、默认命令
- [x] **T010–T013** `argv` 拼装与校验、`-ns`/`-eg matplotlib`/`-o` 强制、路径重写、命令预览
- [x] **T014–T018** 工作区扫描、`file_metadata`（含 `SystemExit` 兜底）、`confine`、最近工作区、产物扫描
- [x] **T019–T024** `jobs.py` 任务状态机、`stdin=DEVNULL`、增量日志、取消宽限、LRU
- [x] **T025–T032** `app.py` 路由、片段接口、下载、中间件、错误三通道、lifespan、`dit web` 启动
- [x] **T033–T037** `app.css`（设计系统裁剪至 602 行）、`app.js`（162 行零依赖）、三个模板（三态互斥）
- [x] **T038–T041** `Tests/web/` 四个测试文件
- [x] **T042–T046** 端到端、不可变性、性能、视觉、`dit web` 实机冒烟

### 2026-12-02 范围收窄：只保留出图命令

用户判定"24 个命令 + 平均 24 个参数的表单"超出可承受的信息量。第一步先砍命令：

- [x] **T047** `core.py`：`COMMANDS` 24 → **9**（全部会调用 Visualizer `final()` 出图）
- [x] **T048** `COMMANDS_FOR_INPUT` → 仅 `xvg`(8) / `xpm`(1)；`SUPPORTED_INPUT_KINDS` → `("xvg","xpm")`
- [x] **T049** `TOOLBOX_COMMANDS` → `()`；`WRITE_COMMANDS`/`TEXT_COMMANDS` → 空集
- [x] **T050** `scan_workspace` 只索引 xvg/xpm；`others` 恒空；`picker_files` 只返回两类
- [x] **T051** `app.py` 删除 `/c/{command}` 与全部工具箱逻辑；`/f/{kind}` 对非 xvg/xpm 返回 404
- [x] **T052** 模板删除「工具」段，侧栏改三段（工作区/文件/最近运行）
- [x] **T053** 测试同步：删 17 个已移除命令的用例，新增 8 个（死入口 404、下拉数量等）

### 未实施（等待用户指示）

- [ ] **T054** **参数精简**：当前 9 个命令仍有 **217 个表单字段**（`xvg_show_scatter` 33 个、`xpm_show` 31 个、`xvg_box_compare` 29 个…）。用户将指定保留策略（白名单 / 逐命令点名 / 高级折叠 / 全命令统一）。
- [ ] **T055** 清理死常量：`_MDP_TEMPLATES`、`_ASCII_INPUT_SUFFIXES`、`OTHER_KIND`、`_BARE_OUTPUT_COMMANDS`、`_DEFAULT_OUTPUT_NAMES`，以及 `core.py` 中"侧栏使用 TOOLBOX_COMMANDS"的过期注释
- [ ] **T056** 交互式图表（原 US3，仍推迟；决策 D2 悬置）

---

## 首个版本的完整任务清单（历史记录，已完成）

格式：`[ID] [P?] [模块] Description`，`[P]` = 可并行。

**Phase 1 Setup**：T001 骨架 / T002 `[viz]` extra / T003 package_data / T004 `dit web` 子命令
**Phase 2 core.py schema**：T005 `ParamSpec` / T006 `CommandSpec` / T007 注册命令 / T008 归属与集合 / T009 `default_command`
**Phase 3 core.py argv**：T010 `validate` / T011 `build_argv` / T012 强制项与路径重写 / T013 `preview`
**Phase 4 core.py 工作区**：T014 `scan_workspace` / T015 `file_metadata` / T016 `confine` / T017 最近工作区 / T018 `scan_artifacts`
**Phase 5 jobs.py**：T019 状态机 / T020 `start` / T021 日志缓冲与落盘 / T022 游标与 LRU / T023 取消与 `shutdown` / T024 `spawn` 注入
**Phase 6 app.py**：T025 工厂 / T026 页面路由 / T027 片段与 JSON / T028 下载 / T029 中间件 / T030 错误通道 / T031 lifespan / T032 启动器
**Phase 7 前端**：T033 `app.css` / T034 `base.html` / T035 `console.html` / T036 `error.html` / T037 `app.js`
**Phase 8 测试**：T038 `test_web_core` / T039 `test_web_jobs` / T040 `test_web_routes` / T041 全量回归
**Phase 9 验证**：T042 端到端 / T043 不可变性 / T044 性能 / T045 视觉 / T046 实机冒烟

---

## Notes

- `DIT.py` 的改动仅限：`web` 子命令分派、`_run_web()`、`cmds_infos` 的 `Web:` 小节。`self.cmds` 仍是 24，未变。
- `Tests/web/` 下没有 `__init__.py`：有它会令 pytest 把该目录注册成 `web` 包，遮蔽 DIT 自己的 `web` 包。
- 本机沙箱禁止子进程写文件。子代理会话因此跑不了 `tmp_path` 类测试；主 agent 在自己的会话里执行 pytest 取得正式结果。
