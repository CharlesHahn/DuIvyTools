# DuIvyTools 命令契约参考

本文件按命令给出**输入类型、最小正确调用、常用参数、输出/引擎限制、常见错误**。它回答“这条命令能不能做这件事、哪些参数属于这条命令”，不替代 `dit <command> -h`。

> 版本：DuIvyTools v0.8.x。CLI 仍用一个全局参数解析器接受所有 flag，但派发前按命令校验：传入该命令不读取的 flag 会打印 `Error -> <command> does not accept <flag>.` 并 exit 2，不再静默忽略；粘连短选项（如 `-c1`、`-lfoo`）按 argparse 规则识别并同样校验；`-eg` 只属于绘图命令和 `show_style`，其它命令传 `-eg` 会 exit 2；长选项必须写全名（`allow_abbrev=False`）。先读 `dit <command> -h`，再用本文件对照语义。

## 目录

- [全局参数模型](#全局参数模型)
  - [输入与输出](#输入与输出)
  - [列选择](#列选择)
  - [行选择](#行选择)
  - [数据变换](#数据变换)
  - [标签、范围与图例](#标签范围与图例)
  - [引擎、模式与样式](#引擎模式与样式)
  - [后缀与输出改名](#后缀与输出改名)
- [XVG 命令](#xvg-命令)
  - [xvg_show](#xvg_show)
  - [xvg_compare](#xvg_compare)
  - [xvg_ave](#xvg_ave)
  - [xvg_energy_compute](#xvg_energy_compute)
  - [xvg_combine](#xvg_combine)
  - [xvg_show_distribution](#xvg_show_distribution)
  - [xvg_show_scatter](#xvg_show_scatter)
  - [xvg_show_stack](#xvg_show_stack)
  - [xvg_box_compare](#xvg_box_compare)
  - [xvg_ave_bar](#xvg_ave_bar)
  - [xvg_rama](#xvg_rama)
- [XPM 命令](#xpm-命令)
  - [xpm_show](#xpm_show)
  - [xpm2csv](#xpm2csv)
  - [xpm2dat](#xpm2dat)
  - [xpm_diff](#xpm_diff)
  - [xpm_merge](#xpm_merge)
- [Amber 命令](#amber-命令)
  - [dat_show](#dat_show)
  - [dat_matrix](#dat_matrix)
  - [agr_show](#agr_show)
- [NDX 命令](#ndx-命令)
  - [ndx_add](#ndx_add)
  - [ndx_split](#ndx_split)
  - [ndx_show](#ndx_show)
- [其他命令](#其他命令)
  - [mdp_gen](#mdp_gen)
  - [show_style](#show_style)
  - [find_center](#find_center)
  - [dccm_ascii](#dccm_ascii)
  - [dssp](#dssp)
- [Web 入口](#web-入口)
  - [web](#web)
- [快速对照：输入 → 命令](#快速对照输入--命令)
- [快速对照：引擎 → 能用/不能用](#快速对照引擎--能用不能用)
- [Colormap 参考](#colormap-参考)

---

## 全局参数模型

> 退出码约定：成功 `0`；命令级运行期错误（如文件不存在、列越界、引擎不支持）`1`，stderr 输出 `Error -> ...`；用法/参数错误 `2`，包括未知命令、该命令不接受的 flag（含 `-c1` 粘连写法）、未知选项、`invalid choice`、参数取值不合法（如 `-c abc`、`--x_precision -1`）、`--version`/`-V` 带多余参数。exit 2 可能输出 `Error -> ...`（派发前拒绝或 `Parameters` 校验）或 argparse 的 `error: ...`。`dit --version` / `dit -V` 打印 `dit 0.8.0`。

### 输入与输出

| 参数 | 语义 | 注意 |
|------|------|------|
| `-f/--input` | 输入文件，`nargs+` | 空格分隔多个文件；只有 `xvg_ave_bar` 用逗号表示“同一组” |
| `-o/--output` | 输出文件名 | 图片、CSV、XPM、XVG 等由命令决定；已存在时会被加时间戳改名 |
| `-ns/--noshow` | 不显示图 | 自动化默认加；不加时可能弹窗/开浏览器/写终端转义 |
| `-csv/--csv` | 导出 CSV | `xvg_compare`、`dat_show`、`agr_show` 等含义不同，见各命令 |

`-f` 是**空格**分隔。`xvg_ave_bar` 是例外：每个 `-f` 参数是一组，组内文件用逗号连接；路径含目录时把整组用引号括起来。其它命令把逗号放进 `-f` 会被当成嵌套列表并报 “files should be seperated by space not ,”。

### 列选择

`-c/--columns` 的每个值是一个列索引表达式，解析后是 `List[int]`：

- 单列：`1`
- 多列：`1,3,5`
- 范围：`1-7` 表示 1..6（左闭右开）
- 带步长：`1-10-2` 表示 1,3,5,7,9（左闭右开）
- 组合：`1-3,7,10-12`

**关键规则：**

- 列号从 **0** 开始；第 0 列通常是 X 列。
- `-c` 可以出现多次，每次是一组。多数多文件命令要求**组数 = 文件数**：`-f a.xvg b.xvg -c 1 1`。
- 单文件选多列用**一组**：`-f a.xvg -c 1,3`。
- 只有 help 里列出 `-c` 的命令才接受它。`xvg_show` 的 help 没有 `-c`；传了（含粘连写法 `-c1`）会在派发前被拒绝并 exit 2（并提示改用 `xvg_compare`），不会出图。
- XVG 选列命令的列索引按 Python 索引解释，支持负索引：`-c -1` 表示最后一列（有意支持的设计）。
- `dat_show` 的 `-c` 不接受负值或第 0 列；`agr_show` 的数据集索引从 1 开始；`ndx_add` 的原子索引从 1 开始。

### 行选择

| 参数 | 语义 | 注意 |
|------|------|------|
| `-b/--begin` | 起始行索引，包含 | 从 0 开始；不是时间 |
| `-e/--end` | 结束行索引，不包含 | 左闭右开 |
| `-dt/--dt` | 行步长，默认 1 | 每隔 `dt` 行取一个 |

`-b 2000` 表示“从第 2000 行开始”，不是“从 20 ns 开始”。要按时间裁剪，先确认每行时间间隔，换算成行号。

`-b/-e/-dt` 按 Python 切片 `[begin:end:dt]` 语义解释：负索引/负步长可用于倒序或从末尾切片（设计特性）；负值触发的 warning 只是提示、不是错误；`-dt 0` 非法。

### 数据变换

| 参数 | 语义 |
|------|------|
| `-xs/--xshrink` | X 数据乘以该因子，默认 1.0 |
| `-xp/--xplus` | X 数据加上该值，默认 0.0 |
| `-ys/--yshrink`、`-yp/--yplus` | 对 Y 数据 |
| `-zs/--zshrink`、`-zp/--zplus` | 对 Z/颜色数据 |

变换只改数据，不会自动改轴标签。换单位时同时写 `-x`/`-y`/`-z`。

### 标签、范围与图例

| 参数 | 语义 | 备注 |
|------|------|------|
| `-x/-y/-z` | X/Y/Z 轴或颜色条标签 | `-z` 在 XPM/散点/箱线图中常是颜色标签 |
| `-t` | 标题 | |
| `-xmin/-xmax/-ymin/-ymax` | 画布范围（XPM/DAT 矩阵中是像素/索引裁剪） | 曲线命令里是坐标值 |
| `-zmin/-zmax` | 颜色条范围 | 矩阵/散点 |
| `-l/--legends` | 图例，`nargs+` | 数量应与实际曲线/数据集数一致；用空格分隔，不要用逗号 |
| `--legend_location` | `inside` / `outside` | matplotlib/gnuplot 有效 |
| `--legend_ncol` | 图例列数 | matplotlib |
| `--x_precision/--y_precision/--z_precision` | 刻度标签精度 | |
| `--x_numticks/--y_numticks/--z_numticks` | 刻度数量 | 部分引擎会警告/忽略 |

### 引擎、模式与样式

`-eg/--engine` 的全局可选值：`matplotlib`（默认）、`term`、`plotly`、`gnuplot`、`plotext`。每条命令实际支持哪些，见各命令和文末对照表。

`-m/--mode` 的全局可选值：`withoutScatter`、`pcolormesh`、`3d`、`contour`、`AllAtoms`、`pdf`、`cdf`。**没有 `imshow`**：`-m imshow` 会因 `invalid choice` 被 argparse 直接拒绝（exit 2）。imshow 是“不写 `-m`”时的默认模式。

`-ip/-ipf` 是插值方法和倍数；`-cmap` 是 colormap；`--alpha` 是透明度。不同引擎/模式支持程度不同，见各命令。

### 后缀与输出改名

DIT 的解析器强制后缀：

- `.xvg`：`XVG`
- `.xpm`：`XPM`
- `.dat`：`DAT`（`dat_show`/`dat_matrix`）
- `.ndx`：`NDX`
- `.gro`：`GRO`
- `.agr` / `.xmgr`：`AGR`

`dssp`、`dccm_ascii` 直接读文件内容，不靠 DAT 解析器，因此后缀不是它们的判定依据。

输出目标已存在时，DIT 不覆盖，而是改成 `name_YYYYmmddHHMMSS.ext` 并打印：

```text
Warning -> xxx is already in current directory, save to xxx_20260101120000.png for instead.
```

运行后必须按实际路径检查文件，不能假设 `-o` 的名字一定存在。

**自动 `.dit` 追溯文件。** 通过 CLI 或 `dit web` 执行命令时，只要实际写出了至少一个输出文件，DIT 就会在主输出同目录自动生成 `<主输出>.dit`；没有实际输出（纯 stdout 输出、`xvg_ave --json` 不带 `-o`、`-ns` 且无 `-o`、plotext 引擎的 `-o`、`find_center`、`mdp_gen` 不带 `-o` 等）时不会生成。该行为不需要任何新 CLI 参数；正常成功且无重名时不改变原有 stdout、产物内容/文件名或退出码，重名时按成对保护改名并告警（见下）；直接在 Python 中调用命令类不会生成。

- **主输出与锚点**：实际写出的 `-o` 文件 → 实际写出的 `--csv` → 第一个实际输出（默认输出文件名）。不按命令名特判：`dssp -o out` 实际写 `out.xpm`/`out_sc.xvg`/`out_residue.xvg`，锚定 `out.xpm.dit`；`-o run.xvg` 锚定 `run.xpm.dit`；无 `-o` 锚定 `dit_dssp_gmx2023.xpm.dit`。`.dit` 文件名是主输出完整文件名加 `.dit`（不是替换后缀），与其同目录（`-o foo.dit` → `foo.dit.dit`）。多输出命令（`dssp` 三个文件、图+CSV、`xvg_rama` 多张分类图）把所有实际输出按主输出优先列在 `outputs[]`。`xvg_rama` 是唯一按请求 `-o` 路径锚定的例外（同目录 `<请求的 -o>.dit`；`-eg plotly -o rama` → `rama.dit`，不是 `rama.html.dit`），`outputs[0]` 仍是第一张实际图；普通 plotly `-o out` 自动补 `.html` 并锚定 `out.html.dit`；matplotlib `-o fig` 按 `savefig.format` 补后缀（默认 `fig.png`，本地样式可改 `ps` 等）并锚定实际后缀文件。`xvg_rama`、`dssp`、`dccm_ascii`、`xpm2csv`、`xpm2dat` 只把实际使用的首个输入写入 `inputs`，`xpm_diff`/`xpm_merge` 只写前两个，`xvg_ave_bar` 的分组输入会展平并去重；`inputs` 还包含当前目录实际加载并影响输出的本地样式/模板文件（`.mplstyle`/`.gpstyle`/`.json`，数据输入在前、样式随后；内置资源不计入）；无文件输入时 `inputs` 为 `[]`。`show_style` 无 `-o` 会写默认样式文件并生成 `.dit`；`find_center` 无输出不生成。
- **重名成对保护**：目标输出或它的 `.dit` 任一已存在时，输出与 `.dit` 成对按 `%Y%m%d%H%M%S` 时间戳基名改名，不覆盖旧文件或旧 `.dit`，并打印/记录告警（相对旧版可能覆盖或失败，这是有意更安全的行为）。`dssp` 多输出共享新基名并保留计数后缀；`xvg_rama` 无碰撞保持旧式命名（matplotlib `-o sub.run.png` 写 `sub_General.png`/`sub_GLY.png`；带点目录 `-o sub.dir/run.png` 写 `sub.dir/run_General.png`/`sub.dir/run_GLY.png` 并保留目录），碰撞（含仅派生图或 `.dit` 存在）时多图共享新基名：请求的 `-o` 或其 `.dit` 冲突沿用旧文案 `<requested> is already in current directory, save to <candidate> for instead.`，仅派生图冲突则告警首个实际冲突路径 `<conflict> is already in current directory, save derived plots with base <candidate> for instead.`。无扩展名文本输出碰撞新名为同目录 `name_<timestamp>`（修正旧版 `_<timestamp>.<name>` 丢目录问题）。
- **JSON 内容**：严格 JSON（UTF-8、2 空格缩进、末尾换行），固定字段顺序 `schema_version`(1)、`kind`("dit.trace")、`run_id`(uuid4)、`created_at`(UTC 秒级 `...Z`)、`dit_version`、`git_commit`/`git_dirty`（仅当 DIT 源码本身被某 git 仓库跟踪时记录，否则 `null`；安装在用户项目 `.venv` 中不会误记用户提交）、`command`（始终真实命令名）、`argv`（原始 `sys.argv[1:]` token 顺序，选项前置原样保留，可用 `dit <argv>` 重放）、`cwd`（`os.path.abspath`，不解析符号链接）、`inputs`/`outputs`（每项 `path` 为 `os.path.abspath` 规范化路径、`size`、流式小写 `sha256`；`outputs` 不含 `.dit` 自身）、`result`（`status` 为 `success`/`failure`、`exit_code`、逐行清洗掉 ANSI/行首时间戳/`Warning|Error|CRITICAL|Info|Debug ->` 前缀的 `warnings`/`errors`；`errors` 仅来自命令日志/异常，成功时 `errors` 为 `[]`，同一错误不重复）、`environment`（`python`、`platform` 如 `Linux-x86_64`）。
- **失败与 Web**：命令写出至少一个输出后失败（命令级错误、未捕获异常或非 0 退出）仍写 `.dit`，`status` 为 `failure`、`exit_code` 为实际退出码、`errors` 记录错误文本（退出码非 0 且无其它错误时补 `command exited with status N`），原退出码/异常传播不变；哈希读取失败只在 `stderr` 告警且不写入 `errors`/不翻转 `status`（所有输出不可读则不生成 manifest），`.dit` 写入失败仅在 `stderr` 打印带异常类型的警告，不影响产物与退出码。`dit web` 任务目录同样自动出现 `.dit`（结果面板 Files 列为文本产物，Content-Type `application/json`），无需额外参数。
- **gnuplot 脚本**：`-eg gnuplot -ns` 写出 `DIT_gnuplot_script_<timestamp>.gnu`（不写图片），该脚本算实际输出但不是主输出，列入 `outputs[]`；碰撞时用 `_2`/`_3` 计数（如 `DIT_gnuplot_script_<ts>_2.gnu`）；没有实际写出的 `-o`/`--csv` 文件时以它作为主输出锚点，`-o` 指向的图片未写出时不会仅凭 `-o` 生成 `.dit`（`xvg_rama` 例外，仍按请求的 `-o` 路径锚定）。

---

## XVG 命令

### xvg_show

**输入**：一个或多个 `.xvg`。第 0 列作为 X；其余数值列全部作为 Y。非数值列会被跳过。

**最小调用**：

```bash
dit xvg_show -f rmsd.xvg
```

**常用参数**：

- `-o figure.png` 保存；`-ns` 不显示。
- `-x/-y/-t` 标签与标题。
- `-b/-e/-dt` 行范围；`-xs/-xp`、`-ys/-yp` 数据变换。
- `-l` 图例；数量应与实际画出的曲线数一致。
- `-eg` 五引擎均可用。

**输出/引擎限制**：

- 每个输入文件单独出一张图；多文件**不是叠加**。
- 一次 `-o` 只适合一个输入文件；多文件共用一个 `-o` 会被时间戳改名。
- plotly 只写 `.html`；plotext 不能保存；gnuplot 的 `-ns` 只写 `DIT_gnuplot_script_<timestamp>.gnu`，不出图。
- term 需要终端协议支持，且没有 ANSI 回退。

**常见错误/易混点**：

- **`xvg_show` 不支持 `-c`。** 它没有列选择逻辑；传 `-c 1` 会在派发前被拒绝并 exit 2（stderr 为 `Error -> xvg_show does not accept --columns.`，并提示改用 `xvg_compare`）。只画指定列必须改用 `xvg_compare`。
- 多文件想看叠加，用 `xvg_compare`。
- 用户说“第 1 列”时，先确认是 DIT 的 0-based 第 1 列（第二个文件列），还是口语的“第一列数据”。

**示例**：

```bash
dit xvg_show -f rmsd.xvg -ns -o rmsd.png
dit xvg_show -f rmsd.xvg -x "Time (ps)" -y "RMSD (nm)" -t "RMSD"
dit xvg_show -f rmsd.xvg -eg term
dit xvg_show -f rmsd.xvg -eg plotly -ns -o rmsd.html
```

---

### xvg_compare

**输入**：一个或多个 `.xvg`；必须用 `-c` 选列。每个输入文件给一组列号，组数必须等于文件数。

**最小调用**：

```bash
dit xvg_compare -f rmsd.xvg gyrate.xvg -c 1 1
```

**常用参数**：

- `-c`：单文件可 `-c 1,3`；多文件每组一个，如 `-c 1 1,2`。
- `-l`：总数应等于所有选中列数。
- `-smv [CI|SD|SE|origin]`：滑动平均；`CI` 画置信带（不变），`SD` 画 ±1×标准差带，`SE` 画 ±1×标准误带，`SD`/`SE` 均不叠加 origin 原始数据背景；`-ws` 窗口（默认 50）；`-cf` 置信度（仅对 CI 生效，默认 0.95）。
- `-b/-e/-dt`、`-xs/-xp`、`-ys/-yp`、`-xmin/...`。
- `--csv data.csv`：导出选中数据的宽表。
- `-eg`：五引擎；plotext 不能显示 CI/SD/SE 带。

**输出/引擎限制**：

- 多文件叠加在同一张图；这是它和 `xvg_show` 的核心分工。
- `-eg plotext` 可用但不显示 CI/SD/SE 带；需要区间带时换 matplotlib/plotly/gnuplot/term。
- `--csv` 输出**宽表**（不是 `legend,x,y` 长表）。首列名为该 xvg 的 x 轴标签（记作 `xlabel`，如 `Time (ps)`），`<legend>` 为 DIT 图例名（形如 `Rg - gyrate.xvg`）：单输入普通模式为 `xlabel,<legend>...`；`-smv CI`/`SD`/`SE` 为 `xlabel,mvave_<legend>,high_<legend>,low_<legend>`；`-smv origin` 为 `xlabel,mvave_<legend>,origin_<legend>`。多输入时每个序列各自前置一列 `xlabel`。
- plotly 只写 `.html`。

**常见错误/易混点**：

- 多文件只写一组 `-c 1,3` 会报 `columns must contain N list`。
- 单文件写多组 `-c 1 3` 也会报组数不匹配；单文件多列应写 `-c 1,3`。
- `-smv` 不带值是 `origin`；要置信区间写 `-smv CI`，要标准差带/标准误带写 `-smv SD`/`-smv SE`。

**示例**：

```bash
dit xvg_compare -f rmsd.xvg gyrate.xvg -c 1 1 -l RMSD Rg -ns -o compare.png
dit xvg_compare -f gyrate.xvg -c 1,2,3,4 -l Rg RgX RgY RgZ
dit xvg_compare -f energy.xvg -c 1,3 -smv CI -ws 100 -cf 0.95
dit xvg_compare -f rmsd.xvg -c 1 -ns --csv rmsd.csv
```

---

### xvg_ave

**输入**：一个或多个 `.xvg`。逐文件、逐列计算均值、标准差、标准误；包括第 0 列（时间/索引）；没有表头的数值列会被跳过；窗口含 NaN 或仅单个数据点时结果为 `nan`（正常数学行为，不报错）。

**最小调用**：

```bash
dit xvg_ave -f rmsd.xvg
```

**常用参数**：

- `-b/-e/-dt`：行范围。
- `-o table.txt`：把打印的表格写入文本文件；不是 CSV，扩展名随意。
- `--json`：只向 stdout 输出严格 JSON（`schema_version: 1`），不写 JSON 文件；默认文本表抑制，`-o` 仍写文本表。`files[].columns[]` 含 `column_index`、`legend`（原始表头）、`average`、`std_dev`、`std_err`；NaN/±Inf 写 `null`。仅 `xvg_ave`/`xvg_ave_bar` 支持，其它命令 exit 2。

**输出/引擎限制**：

- 只打印/写文本，不绘图，没有 `-eg`/`-c`。
- 不想看全部列时，只能读输出表格中对应的行；需要按列裁剪请先用 `xvg_compare -c ... --csv` 或 `xvg_combine`。

**常见错误/易混点**：

- `-b` 是行号，不是时间。
- `-o` 写的是文本表，不是图片；不要写 `.png`。
- 没有 `-c`；传了会被拒绝并 exit 2。

**示例**：

```bash
dit xvg_ave -f rmsd.xvg -b 1000 -e 2001
dit xvg_ave -f rmsd.xvg -b 1000 -o rmsd_ave.txt
dit xvg_ave -f rmsd.xvg --json
```

---

### xvg_energy_compute

**输入**：恰好三个 `.xvg`，顺序必须是 prolig、pro、lig。每个文件必须恰好 5 列，表头顺序固定：

```text
Time, LJ(SR), Disper.corr., Coulomb(SR), Coul.recip.
```

三个文件的行数、时间轴必须一致。

**最小调用**：

```bash
dit xvg_energy_compute -f prolig.xvg pro.xvg lig.xvg
```

**常用参数**：

- `-o out.xvg`：输出文件名，默认 `dit_energy_compute.xvg`。

**输出/引擎限制**：

- 输出 10 列 XVG：Time、4 个分项结合能、LJ(all)、Coulomb(all)、Short-Range(all)、Long-Range(all)、Total Energy。
- 不绘图；要画图再用 `xvg_compare`/`xvg_show` 读输出文件，并按输出表头选列。
- 输出文件已存在时会加时间戳。

**常见错误/易混点**：

- 输入不是任意 energy.xvg；必须是 `gmx energy` 的这 5 列分解，且三个文件表头一致。
- 不能多传或少传文件；不能有额外列。
- 时间轴不一致会报错。

**示例**：

```bash
dit xvg_energy_compute -f prolig_energy.xvg pro_energy.xvg lig_energy.xvg -o binding.xvg
dit xvg_show -f binding.xvg -ns -o binding.png
```

---

### xvg_combine

**输入**：一个或多个 `.xvg`；必须用 `-c` 给每个文件一组列号，按顺序拼成一个新 XVG。

**最小调用**：

```bash
dit xvg_combine -f rmsd.xvg gyrate.xvg -c 0,1 1 -o combined.xvg
```

**常用参数**：

- `-c`：第一组通常包含第 0 列（X）和要保留的 Y 列；后续组只放 Y 列。
- `-l`：数量 = 所有选中列数 - 1（因为 X 列不算图例）；不匹配会报错。
- `-x/-y/-t`：输出 XVG 的标签/标题。
- `-b/-e/-dt`：行范围；`-ys/-yp`：Y 变换。
- `-o`：默认 `dit_xvg_combine.xvg`。

**输出/引擎限制**：

- 只写 XVG，不绘图。
- DIT 不检查各文件行数是否一致；行数不同时结果可能按首列长度截断，或直接索引越界报错。拼接前自己确认行数。
- 输出已存在时加时间戳。

**常见错误/易混点**：

- 第 0 列只应出现一次；如果把多个文件的第 0 列都拼进去，会得到多个 X 列。
- `-l` 数量不是“文件数”，而是“总选中列数 - 1”。
- 行数不一致时 DIT 不会给出清晰的“行不对齐”错误；结果不可用，拼接前自己确认。

**示例**：

```bash
dit xvg_combine -f rmsd.xvg gyrate.xvg -c 0,1 1 -l RMSD Rg -x "Time (ps)" -o combined.xvg
```

---

### xvg_show_distribution

**输入**：一个或多个 `.xvg`；必须用 `-c` 给每个文件一组列号。

**最小调用**：

```bash
dit xvg_show_distribution -f gyrate.xvg -c 1,2
```

**常用参数**：

- `-m pdf`：核密度估计；`-m cdf`：累积核密度；不写 `-m` 是直方图。
- `-al N`：直方图 bin 数（只读第一个值）；不是轴标签。
- `-b/-e/-dt`：参与统计的行范围。
- `--csv`：导出分布数据。
- `-eg`：五引擎均可用。

**输出/引擎限制**：

- 不写 `-m` 时 y 轴是频率百分比；`pdf` 时是概率密度，`cdf` 时是累积密度。
- `-al` 在 pdf/cdf 下不参与核密度估计（`calc_density` 不使用 bin），只对默认直方图有实际作用。
- `-c` 组数必须等于文件数。

**常见错误/易混点**：

- `-al` 不是“X 轴标题”；X 轴标题用 `-x`。
- 多文件不要只给一组 `-c`。

**示例**：

```bash
dit xvg_show_distribution -f gyrate.xvg -c 1,2 -al 50
dit xvg_show_distribution -f rmsd.xvg -c 1 -m cdf -eg plotly
```

---

### xvg_show_scatter

**输入**：一个或多个 `.xvg`；必须用 `-c` 给每个文件 2 或 3 列：X、Y、可选的颜色列。

**最小调用**：

```bash
dit xvg_show_scatter -f gyrate.xvg -c 1,2
```

**常用参数**：

- `-c 0,1`：用第 0 列做 X、第 1 列做 Y。
- `-c 1,2,0`：第三列用于着色。
- `-z`：颜色条标签；`-cmap`、`-zmin/-zmax`、`--colorbar_location`。
- `-zs/-zp`：对颜色数据做变换。
- `-eg`：五引擎均可用。

**输出/引擎限制**：

- 两列 = X-Y 散点；三列 = X-Y + 颜色，第三列不是第二个 Y。
- 多个文件、每个都带第三列颜色时，colorbar 可能重叠并造成误读；不要用这种方式比较复杂分组。

**常见错误/易混点**：

- `-c` 只给 1 列或 4 列会报错。
- 把第三个颜色列写成 Y 的第二个分量，会得到错误的散点图。

**示例**：

```bash
dit xvg_show_scatter -f gyrate.xvg -c 1,2
dit xvg_show_scatter -f gyrate.xvg -c 1,2,0 -z "Time (ps)" -cmap jet
```

---

### xvg_show_stack

**输入**：一个或多个 `.xvg`；必须用 `-c` 给每个文件一组列号。

**最小调用**：

```bash
dit xvg_show_stack -f dssp_sc.xvg -c 2-7
```

**常用参数**：

- `-c`：要堆叠的列；左闭右开。
- `-l`：数量应等于该文件选中的列数。
- `-x/-y/-t`、`-b/-e/-dt`、`-xs/-xp`、`-ys/-yp`。
- `--alpha`：堆叠层透明度，默认 1.0。

**输出/引擎限制**：

- 五引擎均列出支持；plotext 使用简化渲染，不适合精细比较。
- 多文件时每个文件一组 `-c`，分别出图。

**常见错误/易混点**：

- `-c 2-7` 是 2..6；要包含 7 写 `2-8`。
- `-c` 组数不等于文件数会报错。

**示例**：

```bash
dit xvg_show_stack -f dssp_sc.xvg -c 2-7 -x "Time (ps)" -y "Residues"
```

---

### xvg_box_compare

**输入**：一个或多个 `.xvg`；必须用 `-c` 给每个文件一组列号。每个选中列画一个小提琴图；散点用该文件第 0 列着色。

**最小调用**：

```bash
dit xvg_box_compare -f gyrate.xvg -c 1,2,3,4
```

**常用参数**：

- `-m withoutScatter`：只画小提琴，不画散点。
- `-l`：每个选中列一个标签。
- `-z`：颜色条标签；`-cmap`、`-zmin/-zmax`。
- `-eg`：matplotlib、term、plotly、gnuplot；**plotext 会报错**。

**输出/引擎限制**：

- 散点颜色来自第 0 列（通常是时间），不是第二个 Y。
- plotext 不支持箱线/小提琴图。

**常见错误/易混点**：

- `-c` 组数不等于文件数会报错。
- 把 `-m` 写成别的值会破坏箱线图逻辑；只支持 `withoutScatter`。

**示例**：

```bash
dit xvg_box_compare -f gyrate.xvg -c 1,2,3,4 -l Rg RgX RgY RgZ
dit xvg_box_compare -f gyrate.xvg -c 1,2 -m withoutScatter
```

---

### xvg_ave_bar

**输入**：多个 `.xvg`，按“组”组织。每个 `-f` 参数是一组；组内文件用逗号连接。每组算一个柱，组内重复实验用于误差；最终误差/误差棒为副本间标准误 `std(各副本均值, ddof=1) / sqrt(副本数)`（不是帧级标准误），单副本时为 `nan`。

**最小调用**：

```bash
dit xvg_ave_bar -f "a_0.xvg,a_1.xvg" "b_0.xvg,b_1.xvg" -c 1 -l A B
```

**常用参数**：

- `-c`：列号，作用于所有文件；**只取第一组**，多组会告警并忽略。
- `-l`：每组一个图例。
- `-al`：每个选中列一个 X 刻度标签；不是轴标题。
- `-x`：X 轴标题；`-y`：Y 轴标题。
- `--csv`：导出均值/标准误；加 `--json` 时 CSV 内容不变。
- `--json`：只向 stdout 输出严格 JSON（`schema_version: 1`）；默认两段文本表被抑制，`--csv` 仍写 CSV、`-o`/绘图行为不变（不隐式 `-ns`，脚本中加 `-ns`）。`groups[]` 含 `legend`、`files[].columns[]`（`column_index` 保留原值含 `-1`、`legend`、`average`、`std_dev`、`std_err`）和 `final[]`（`column_index`、`legend`、`average`、`std_err`）；NaN/±Inf → `null`；多组 `-c` 只取第一组并告警。
- `-eg`：五引擎均可用。

**输出/引擎限制**：

- 只画柱状图/误差棒，不画原始曲线。
- 组内文件应具有相同列结构和相近行数；DIT 不做对齐检查。

**常见错误/易混点**：

- `-c 1 1 1` 不是“三个重复”，而是三组列号；只有第一组生效。重复实验应放在同一个 `-f` 逗号组里。
- `-al` 数量必须等于选中列数，不是组数。
- 路径含目录时，逗号组要整体加引号；否则后面的文件会按当前目录解析。
- `-l` 数量必须等于组数。

**示例**：

```bash
dit xvg_ave_bar \
  -f "bar_0_0.xvg,bar_0_1.xvg" "bar_1_0.xvg,bar_1_1.xvg" \
  -c 1 -l MD0 MD1 -al Hbond -x System -y "Number" -ns -o bars.png
dit xvg_ave_bar -f "bar_0_0.xvg,bar_0_1.xvg" "bar_1_0.xvg,bar_1_1.xvg" -c 1,2 -l MD_0 MD_1 -al Hbond Pair --json -ns
```

---

### xvg_rama

**输入**：`gmx rama` 生成的 `.xvg`（phi/psi 二面角）。不需要 `-c`。

**最小调用**：

```bash
dit xvg_rama -f rama.xvg
```

**常用参数**：

- `-o`、`-ns`、`-x/-y/-t`。
- `-eg`：仅 `matplotlib`、`term`、`plotly`。

**输出/引擎限制**：

- gnuplot/plotext 会报错：“Ramachandran plot only supported by matplotlib, plotly and term engine”。
- 会打印 Normal/Outlier 统计；这是文本输出的一部分。

**常见错误/易混点**：

- 不要用 `xvg_show` 代替；`xvg_rama` 需要 phi/psi 两列并做区域统计。
- `-c` 不是它的参数；传了会被拒绝并 exit 2。

**示例**：

```bash
dit xvg_rama -f rama.xvg -ns -o rama.png
dit xvg_rama -f rama.xvg -eg plotly -ns -o rama.html
```

---

## XPM 命令

### xpm_show

**输入**：一个或多个 `.xpm`（后缀强制）。矩阵类型由 XPM 头部注释的 `type` 决定：`Continuous`（DCCM/FEL）或 `Discrete`（DSSP）。

**最小调用**：

```bash
dit xpm_show -f dccm.xpm
```

**模式与引擎**：

| 引擎 | 默认模式 | 其它可用模式 | 备注 |
|------|----------|--------------|------|
| matplotlib | imshow | pcolormesh, 3d, contour | 功能最全 |
| term | imshow | pcolormesh, 3d, contour | 终端需协议支持 |
| plotly | pcolormesh | 3d, contour | `imshow` 语义会落到 pcolormesh；只写 `.html` |
| gnuplot | imshow | 3d, contour | pcolormesh 会落到 imshow；需安装 gnuplot |
| plotext | imshow | 无 | 只适合小矩阵；忽略 cmap/插值；不能保存 |

**常用参数**：

- `-m`：`pcolormesh`、`3d`、`contour`；不写 `-m` 即 imshow。**`-m imshow` 不是合法值，会被 argparse 拒绝（exit 2）**。
- `-cmap`：连续矩阵用；离散矩阵优先保留原始颜色，matplotlib 的 pcolormesh 会改用 cmap。
- `-zmin/-zmax`：颜色条范围。
- `-xmin/-xmax/-ymin/-ymax`：矩阵像素索引裁剪，不是坐标值。
- `-ip/-ipf`：插值与倍数；plotext 忽略。
- `-x/-y/-z`：轴/颜色标签。

**输出/引擎限制**：

- 每个输入文件单独出图；一次 `-o` 只适合一个文件。
- plotext 不保存文件，`-o` 会打印 “unable to save figure with plotext engine”。
- plotly 只写 `.html`；gnuplot 的 `-ns` 只写 `DIT_gnuplot_script_<timestamp>.gnu`。
- 离散矩阵做 `xpm_diff` 没有物理意义；DIT 会拒绝任何非 `Continuous` 类型的输入，并报 “Only supported to apply xpm_diff to Continuous type of xpms”。

**常见错误/易混点**：

- `-m imshow` 不是合法值（invalid choice，exit 2）；省略 `-m` 即可。
- 把 `-xmin` 当残基号：它是矩阵列索引。
- 对 DSSP 用 `-cmap` 再解释颜色：只有部分引擎/模式会按 colormap 重映射。

**示例**：

```bash
dit xpm_show -f dccm.xpm -cmap coolwarm -zmin -1 -zmax 1
dit xpm_show -f fel.xpm -m contour -cmap jet_r
dit xpm_show -f fel.xpm -m 3d -x PC1 -y PC2 -z "Energy (kJ/mol)"
dit xpm_show -f dssp.xpm -xmin 50 -xmax 151 -ymin 1000 -ymax 2001
dit xpm_show -f fel.xpm -eg plotly -m 3d -ns -o fel.html
```

---

### xpm2csv

**输入**：`.xpm`；只使用第一个文件（多传会告警）。

**最小调用**：

```bash
dit xpm2csv -f fel.xpm -o fel.csv
```

**常用参数**：

- `-o`：输出 CSV；不写时由输入名推导（`dit_...csv`）。带目录或多点文件名时显式给 `-o`，不要依赖默认值。
- `-x/-y/-z`：覆盖 CSV 表头。
- `-xs/-xp` 等：输出前变换坐标/数值。

**输出/引擎限制**：

- CSV 为长格式 `x,y,z`。
- 非连续 XPM 会在文件头写注释说明离散标签；读取时跳过 `####` 行。
- 不绘图，没有 `-eg`。

**常见错误/易混点**：

- 多传 `-f` 只会用第一个文件，其余被忽略。
- `-o` 不写时由输入名推导，不要假设是 `xpm2csv.csv`；带目录时显式给 `-o`。
- 离散 XPM 的 CSV 不是连续数值表；第一段 `####` 是标签说明。

**示例**：

```bash
dit xpm2csv -f dssp.xpm -o dssp.csv -x "Time (ns)" -xs 0.001 -y "Residue No."
```

---

### xpm2dat

**输入**：`.xpm`；只使用第一个文件（多传会告警）。

**最小调用**：

```bash
dit xpm2dat -f fel.xpm -o fel.dat
```

**输出格式**：

- 注释行说明 x 轴（左→右）、y 轴（上→下和从下→上）、矩阵数值（上→下、左→右）。
- 随后是 x 轴一行、y 轴两行、矩阵行。

**常用参数**：

- `-o`、`-x/-y/-z`、`-xs/-xp` 等。

**输出/引擎限制**：

- 纯转换，不绘图。
- 非连续 XPM 会带离散标签注释。

**常见错误/易混点**：

- 多传 `-f` 只会用第一个文件。
- 输出 DAT 不是“数值矩阵裸文件”：前面有 `####` 注释、x 轴一行、y 轴两行；读回时按这些行定位。
- `-o` 不写时由输入名推导（`dit_...dat`）；带目录或多点文件名时显式给 `-o`。

**示例**：

```bash
dit xpm2dat -f dssp.xpm -o dssp.dat -x "Time (ns)" -xs 0.001
```

---

### xpm_diff

**输入**：两个 `.xpm`；只用前两个（多传告警，少传告警但随后可能失败）。类型必须都是 `Continuous`，尺寸必须一致。

**最小调用**：

```bash
dit xpm_diff -f dccm_holo.xpm dccm_apo.xpm -o dccm_diff.xpm
```

**常用参数**：

- `-o`：输出 XPM，默认 `dit_xpm_diff.xpm`。
- `-x/-y/-z`：输出矩阵标签；`-xs/-xp` 等：坐标/数值变换。

**输出/引擎限制**：

- 输出是“第一个 - 第二个”的 XPM 矩阵；不绘图。
- 只支持 Continuous（DCCM/FEL）；Discrete（DSSP）会被拒绝并报 `Only supported to apply xpm_diff to Continuous type of xpms`。
- 尺寸不一致会报错；坐标/标签不同只告警，但结果可能不可比。

**常见错误/易混点**：

- 少传一个文件会先告警，随后仍尝试访问第二个输入并失败。
- 对 DSSP 等 Discrete XPM 做差值会被拒绝，不是“结果不可信”而是直接报错。
- 顺序决定符号：`-f A B` 是 A - B；不要按字母序猜。

**示例**：

```bash
dit xpm_diff -f holo_dccm.xpm apo_dccm.xpm -o dccm_diff.xpm
dit xpm_show -f dccm_diff.xpm -cmap coolwarm -zmin -2 -zmax 2
```

---

### xpm_merge

**输入**：两个同尺寸 `.xpm`；第一个放左上，第二个放右下。

**最小调用**：

```bash
dit xpm_merge -f apo_dccm.xpm holo_dccm.xpm -o dccm_merged.xpm
```

**常用参数**：

- `-o`：输出 XPM，默认 `dit_xpm_merge.xpm`。
- `-x/-y/-z`、`-xs/-xp` 等。

**输出/引擎限制**：

- 纯矩阵拼接，不绘图。
- 两个矩阵类型必须相同、尺寸必须一致，否则报错；标签/坐标不同只告警，结果可能不可比。

**常见错误/易混点**：

- 两个输入的顺序决定左上/右下；先放哪个就显示在左上。
- Discrete（DSSP）可以拼接，但拼接后的图仍需按离散色标解释，不要用连续 colormap 的语义读它。
- 少传文件会先告警，随后仍访问第二个输入并失败。

**示例**：

```bash
dit xpm_merge -f apo_dccm.xpm holo_dccm.xpm -o dccm_merged.xpm
dit xpm_show -f dccm_merged.xpm -cmap coolwarm -zmin -1 -zmax 1
```

---

## Amber 命令

### dat_show

**输入**：一个或多个 `.dat`（后缀强制）。支持：

- 1D 序列（如 cpptraj RMSD）
- 多列表格（距离、每残基统计）
- hbond 平均表（前几列是字符串）

**最小调用**：

```bash
dit dat_show -f rmsd.dat
```

**列语义**：

- 第 0 列是 X；其余数值列是 Y；默认画全部数值 Y。
- `-c` 可选，每个文件一组；第 0 列不能选。
- hbond 表首列非数值时，用行号 1..N 作为 X。
- `.dat` 首列通常是帧号而非时间；用 `-xs`/`-xp` 换算，并更新 `-x` 标签。

**常用参数**：

- `-c 1,2` 选列；`-l` 图例。
- `-smv [CI|SD|SE|origin]`（`SD` 画 ±1×标准差带，`SE` 画 ±1×标准误带，均不叠加 origin 背景）、`-ws`、`-cf`（仅对 CI 生效）。
- `-b/-e/-dt` 行范围；`-xs/-xp`、`-ys/-yp`。
- `--csv`：长表 `legend,x,y`；`-smv CI`、`-smv SD`、`-smv SE` 为 `legend,x,mvave,high,low`；`-smv origin` 为 `legend,x,mvave,origin`。
- `-eg`：五引擎均可用。

**输出/引擎限制**：

- 矩阵会被拒绝：“is a matrix; use dat_matrix”。
- cpptraj `write noxcol` 的布局和成对 `#F1 F2` 文件会被拒绝；`write invert` 无法自动识别，不应按普通序列画。
- plotly 只写 `.html`。

**常见错误/易混点**：

- `-c 0` 非法；第 0 列永远是 X。
- 选择列号按**原始列**计，包括非数值列；hbond 表里 `-c 3` 是 Frames，不是第一个数值 Y。
- `-b` 是行号，不是时间。
- 多文件时 `-c` 组数必须等于文件数。

**示例**：

```bash
dit dat_show -f rmsd.dat
dit dat_show -f dist.dat -c 1,2 -ns -o dist.png
dit dat_show -f hbavg.dat -c 3
dit dat_show -f rmsd.dat -xs 0.001 -x "Time (ns)"
dit dat_show -f rmsd.dat -c 1 -smv CI -ws 50 -cf 0.90
```

---

### dat_matrix

**输入**：一个 `.dat` 矩阵（后缀强制）。支持两类：

- 稠密矩阵：第一列是行标签，表头是数值列标签，行数/列数构成方阵。
- 长格式矩阵：三列 `(i, j, value)`，或表头像 `#Res Res value`。

**最小调用**：

```bash
dit dat_matrix -f matrix.dat
```

**模式与引擎**：

| 引擎 | 默认模式 | 其它可用模式 | 备注 |
|------|----------|--------------|------|
| matplotlib | imshow | pcolormesh, 3d, contour | 最全 |
| term | imshow | pcolormesh, 3d, contour | 终端需协议支持 |
| plotly | pcolormesh | 3d, contour | 只写 `.html` |
| gnuplot | imshow | 3d, contour | pcolormesh 会落到 imshow |
| plotext | 不支持 | 不支持 | 会报错 |

**常用参数**：

- `-m`：`pcolormesh`、`3d`、`contour`；不写即 imshow；**`-m imshow` 不是合法值，会被 argparse 拒绝（exit 2）**。
- `-cmap`、`-zmin/-zmax`。
- `-xmin/-xmax/-ymin/-ymax`：像素/索引裁剪。
- `-ip/-ipf`：插值；matplotlib imshow 用 imshow 自己的方法，其它模式用 scipy 的 `linear`/`cubic`/`quintic`。
- `--csv`：导出 `x,y,z` 长表。

**输出/引擎限制**：

- 只接受一个输入文件；多文件会报错。
- 非矩阵会被拒绝：“is not a matrix; use dat_show”。
- plotext 不支持。

**常见错误/易混点**：

- 矩阵识别是启发式的：表头数值 + 方阵/首列 1..N 会被判为矩阵。若一个长表被误判，先看 `dat_matrix -h` 和文件头，再决定是否改用 `dat_show`。
- `-xmin` 等是索引，不是残基号/坐标值。
- `-m imshow` 不是合法值（invalid choice，exit 2）；省略 `-m`。

**示例**：

```bash
dit dat_matrix -f matrix.dat
dit dat_matrix -f matrix.dat -cmap jet -ns -o matrix.png
dit dat_matrix -f matrix.dat -m contour -ip linear -ipf 5
dit dat_matrix -f matrix.dat -m 3d -x Frame -y Frame -z RMSD
```

---

### agr_show

**输入**：一个或多个 `.agr` / `.xmgr`（后缀强制）。一个文件可含多个数据集，每个数据集一条线。

**最小调用**：

```bash
dit agr_show -f ac.agr
```

**常用参数**：

- `-c`：数据集索引，从 **1** 开始；每个文件一组；默认全部。
- `-l`：图例数量应等于选中数据集数。
- `-smv [CI|SD|SE|origin]`（`SD` 画 ±1×标准差带，`SE` 画 ±1×标准误带，均不叠加 origin 背景）、`-ws`、`-cf`（仅对 CI 生效）。
- `-b/-e/-dt`、`-xs/-xp`、`-ys/-yp`。
- `--csv`：长表 `legend,x,y`；带 y 误差的数据集会多一列 `yerror`。
- `-eg`：五引擎均可用。

**输出/引擎限制**：

- `-c 0` 非法；第一个数据集是 1。
- 多文件时 `-c` 组数必须等于文件数。
- plotly 只写 `.html`。

**常见错误/易混点**：

- 把 XVG 的 0-based 列号习惯套到 AGR 上；AGR 的 `-c` 从 1 开始。
- `-l` 数量不等于选中数据集数时，图例会错位或报错。
- `--csv` 对带 y 误差的数据集会多一列 `yerror`，不要按固定三列解析。

**示例**：

```bash
dit agr_show -f ac.agr
dit agr_show -f ac.agr -c 1,3 -l ACF1 ACF3
dit agr_show -f ac.agr ac2.agr -c 1 1 -l ACF1 ACF2
dit agr_show -f ac.agr -c 1 -smv CI -ws 10
```

---

## NDX 命令

### ndx_add

**输入**：可选一个已有 `.ndx`；不提供则新建。必须给 `-al` 组名和 `-c` 原子索引组。

**最小调用**：

```bash
dit ndx_add -al lig -c 1-10
```

**索引规则**：

- 原子编号从 **1** 开始。
- 范围左闭右开：`1-10` 是 1..9；要 1..10 写 `1-11`。
- 带步长：`1-10-2` 是 1,3,5,7,9。
- 每个 `-c` 参数是一组；组名数量必须等于组数。

**常用参数**：

- `-f existing.ndx`：在已有文件末尾追加；多个输入只用第一个。
- `-o out.ndx`：默认 `dit_index.ndx`；已存在会加时间戳。

**输出/引擎限制**：

- 只写 NDX，不绘图。
- 不检查原子编号是否超出结构；自己确认。
- 已存在同名组只告警，仍会追加同名组；需要避免重复时先 `ndx_show`。

**常见错误/易混点**：

- `1-10` 是 1..9；要包含 10 写 `1-11`。
- 组名数量必须等于 `-c` 组数；`-al lig mol` 配 `-c 1-10` 会报数量不匹配。
- `-f` 多传只用第一个文件；不要指望追加到多个索引文件。
- 输出默认 `dit_index.ndx`，不是原地覆盖输入。

**示例**：

```bash
dit ndx_add -al lig -c 1-10
dit ndx_add -f index.ndx -o test.ndx -al lig -c 1-10
dit ndx_add -al lig mol -c 1-10-3,11-21 21-42
```

---

### ndx_split

**输入**：一个 `.ndx`；`-al` 给“组名或组编号 + 切分数”。

**最小调用**：

```bash
dit ndx_split -f index.ndx -al Protein 2
```

**索引规则**：

- 组编号是 **0-based**（`ndx_show` 打印的编号可直接用）。
- 组的原子数必须能被切分数整除，否则报错。
- 新组名是 `<原名>_0`、`<原名>_1`……

**常用参数**：

- `-o out.ndx`：默认 `dit_index.ndx`；已存在会加时间戳。

**输出/引擎限制**：

- 只写 NDX，不绘图。
- 组编号 0-based；原子数不能被切分数整除时直接报错。

**常见错误/易混点**：

- 把 `-al 1 2` 当成“第 1 组切 2 份”；实际上 1 是 **0-based** 的第 2 组。第一组要写 `0`。
- 切分后组名带 `_0`…`_N-1`；后续引用要用新名字。

**示例**：

```bash
dit ndx_split -f index.ndx -al 1 2
dit ndx_split -f index.ndx -al Protein 2 -o test.ndx
```

---

### ndx_show

**输入**：一个或多个 `.ndx`；每个文件依次打印。

**最小调用**：

```bash
dit ndx_show -f index.ndx
```

**常用参数**：

- 只有 `-f` 是实际参数；`-eg` 以及其它全局 flag（`-o`、`-c` 等）都会在派发前被拒绝并 exit 2。

**输出/引擎限制**：

- 只读并打印每个索引组的编号（0-based）、组名和原子数，不写文件，不绘图。
- 组编号是 **0-based**；`find_center`、`ndx_split` 的交互/编号都以这个打印为准。

**常见错误/易混点**：

- 不要把打印的组编号当成 1-based；第一组是 `0`。
- 不要用 `-o` 指望导出组列表；它不会写文件。

**示例**：

```bash
dit ndx_show -f index.ndx
```

---

## 其他命令

### mdp_gen

**输入**：无。`-o` 必须是内置模板名之一：

```text
blank.mdp  ions.mdp  em.mdp  nvt.mdp  npt.mdp  md.mdp
```

**最小调用**：

```bash
dit mdp_gen -o nvt.mdp
```

**常用参数**：

- `-o`：模板文件名，必须是 `blank.mdp`、`ions.mdp`、`em.mdp`、`nvt.mdp`、`npt.mdp`、`md.mdp` 之一。

**输出/引擎限制**：

- 不带 `-o` 只打印可用模板列表，**不会生成文件**。
- `-o` 不是内置名时：告警、列出模板，不生成。
- 输出已存在时加时间戳。
- 不读取/校验已有 `.mdp`；不要给它 `-f`。

**常见错误/易混点**：

- 把 `-o my_nvt.mdp` 当成“自定义输出名”；DIT 只接受内置模板名，会告警并退回列表。
- 不带 `-o` 时以为会生成默认模板；实际只打印列表。
- 除 `-o` 外，`-eg`、`-f`、`-c` 等其它 flag 都会被拒绝并 exit 2。

**示例**：

```bash
dit mdp_gen
dit mdp_gen -o nvt.mdp
```

---

### show_style

**输入**：无。`-eg` 只对 `matplotlib`（默认）、`plotly`、`gnuplot` 有意义；其它值会按 matplotlib 处理。

**最小调用**：

```bash
dit show_style
```

**常用参数**：

- `-eg`：`matplotlib`（默认）、`plotly`、`gnuplot`；其它值按 matplotlib 处理。
- `-o`：必须是该引擎的随包样式文件名；不能自定义新名字。

**输出/引擎限制**：

- 不带 `-o`：打印可用列表，并**写出默认样式文件**到当前目录：`DIT.mplstyle` / `DIT.json` / `DIT.gpstyle`。
- `-o` 必须是随包文件名之一，否则报错；不能自定义新名字。
  - matplotlib：`DIT.mplstyle`、`blank.mplstyle`、`colorblind.mplstyle`、`ieee.mplstyle`、`nature.mplstyle`、`science.mplstyle`
  - plotly：`DIT.json`、`bootstrap.json`、`dit_ggplot2.json`、`dit_plotly.json`、`dit_seaborn.json`
  - gnuplot：`DIT.gpstyle`
- 输出已存在时加时间戳。

**常见错误/易混点**：

- `-o DIT_plotly.json` 这类“自己起的名字”会报错；只能用上面列出的名字。
- 不带 `-o` 会真的写文件，不只是“查看”；在只读目录会失败。
- `-eg term`/`-eg plotext` 没有专门样式，会按 matplotlib 处理；不要以为生成了 term 样式。

**示例**：

```bash
dit show_style
dit show_style -eg plotly
dit show_style -eg gnuplot -o DIT.gpstyle
dit show_style -o science.mplstyle
```

---

### find_center

**输入**：一个 `.gro`，可选一个 `.ndx`（都通过 `-f` 传）。没有 `.pdb` 支持。

**最小调用**：

```bash
dit find_center -f complex.gro
```

**常用参数**：

- `-f`：`.gro` 必给；可再跟一个 `.ndx`。顺序不敏感，命令按后缀识别。
- `-m AllAtoms`：最近原子在所有原子中找；几何中心仍按所选组算。

**带索引文件**：

```bash
printf 'Protein\n' | dit find_center -f complex.gro index.ndx
```

- 带 `.ndx` 时，命令会打印组列表并**从 stdin 读取组名或组编号**；不提供 stdin 会挂起等待。
- 组编号 **0-based**；也可以直接输入组名。
- `-m AllAtoms` 只改变“最近原子”的搜索范围（在所有原子中找），不改变几何中心的原子组；仍然先选组。

**输出/引擎限制**：

- 打印几何中心坐标和离中心最近的原子信息；不写图片，没有 `-eg`。
- 带 `.ndx` 时只从 stdin 读一次选择；读不到会一直等待。
- 最近原子搜索默认限制在 5 nm 球内；超出时只报告“no atom detected”。

**常见错误/易混点**：

- `-m AllAtoms` 不是“用所有原子算中心”。
- 输入 `.pdb` 会报没有 `.gro`。
- 交互式提示在自动化里必须用管道喂入。
- 只接受 `-f`、`-m`；传 `-eg`、`-o`、`-c` 等其它 flag 会被拒绝并 exit 2。

**示例**：

```bash
dit find_center -f test.gro
printf 'Protein\n' | dit find_center -f test.gro index.ndx
printf '0\n' | dit find_center -f test.gro index.ndx -m AllAtoms
```

---

### dccm_ascii

**输入**：`gmx covar -ascii` 生成的协方差 ASCII `.dat`。

**最小调用**：

```bash
dit dccm_ascii -f covar.dat -o dccm.xpm
```

**常用参数**：

- `-o`：输出 XPM，**必填**。
- `--z_precision`：DCCM 数值精度，默认 3。

**输出/引擎限制**：

- 输出连续型 DCCM XPM；不绘图。
- 输入不是 cpptraj 的普通矩阵；不要用 `dat_matrix` 读它。
- 输出已存在时加时间戳。

**常见错误/易混点**：

- `-o` 不写会直接报错；这是必填项，不是默认输出。
- 输入是 `gmx covar -ascii` 的协方差块，不是 `dat_matrix` 的矩阵；两者数值布局不同。
- 输出是 DCCM，不是原始协方差；要原始矩阵请保留 covar 文件。

**示例**：

```bash
dit dccm_ascii -f covar.dat -o dccm.xpm --z_precision 3
dit xpm_show -f dccm.xpm -cmap coolwarm -zmin -1 -zmax 1
```

---

### dssp

**输入**：GROMACS 2023+ `gmx dssp` 生成的符号矩阵文件（通常 `.dat`；内容每行是 DSSP 符号串）。不依赖后缀。

**最小调用**：

```bash
dit dssp -f dssp.dat -o dssp.xpm
```

**输出/引擎限制**：

- `<base>.xpm`
- `<base>_sc.xvg`：二级结构含量随时间
- `<base>_residue.xvg`：每个残基的帧数统计
- 只做转换，不绘图，没有 `-eg`。
- `-o` 只控制 base 名；三个输出文件都要检查。
- 已存在同名输出时加时间戳；三个文件会一起改名。

`-o` 用 `splitext` 去掉扩展名作为 base，保留文件名中的点：`-o dssp.xpm` → base `dssp`；`-o sub.run.xpm` → `sub.run.xpm`、`sub.run_sc.xvg`、`sub.run_residue.xvg`。默认 base 为 `dit_dssp_gmx2023`。

**常用参数**：

- `-c`：自定义 XPM 的 y 轴（残基编号）。只取第一组，长度必须等于矩阵行数（残基数）。范围左闭右开：932 个残基要写 `1-933`。
- `-b/-e/-dt`：生成时间轴；`-b` 和 `-e` 同时给时，长度必须等于帧数。只给 `-b` 会自动按帧数生成。
- `-x/-y/-t`：XPM 标签/标题。

**常见错误/易混点**：

- `-c 1-42` 只给 41 个残基编号；42 个残基要 `1-43`。
- 不给 `-c` 时 y 轴自动 1..N，通常够用。
- `-o` 只控制 base 名；会生成三个文件，检查全部三个。

**示例**：

```bash
dit dssp -f 2023dssp.dat -o dssp.xpm
dit dssp -f dssp.dat -c 1-933 -b 0 -x "Time (ps)"
dit xpm_show -f dssp.xpm -x "Time (ps)" -y "Residue"
```

---

## Web 入口

### web

**输入**：无；启动本地 Web 服务。

**最小调用**：

```bash
dit web
```

**常用参数**：

- `--no-browser`：不自动打开浏览器（无图形环境/远程会话用）。
- `--port`：默认 8888；被占用时向上尝试 10 个端口。
- `--host`：默认 `127.0.0.1`；非回环地址必须给 `--token`。
- `--root DIR`：只限制文件浏览器；手输/粘贴的绝对路径不受限。
- `--runs DIR`：运行目录根，默认 `<当前目录>/DIT_web_run`；启动时清空、退出时删除。

**输出/引擎限制**：

- Web 端只提供 `matplotlib` 和 `plotly`；需要 term/gnuplot/plotext 时回 CLI。
- 不是命令类，不在 `DIT().cmds` 里；参数独立。
- 依赖已包含在基础安装中，不需要额外 extra。
- 启动后是长驻服务；agent 应后台启动（或告知用户在前台运行）并给出 URL，不要等待进程退出。

**常见错误/易混点**：

- 绑定非回环地址却不给 `--token` 会被拒绝；不要用 `--host 0.0.0.0` 做无鉴权共享。
- `--root` 只限制文件浏览器；手输/粘贴的绝对路径仍可访问，别把它当安全边界。
- 运行目录启动时清空、退出时删除；不要把需要保留的结果只放在默认 `DIT_web_run` 里。
- 无图形环境/远程会话忘记 `--no-browser` 会尝试打开浏览器；自动化里总是显式加上。

**示例**：

```bash
dit web --no-browser
dit web --port 9000
dit web --root ~/md_runs --no-browser
dit web --host 0.0.0.0 --token mytoken
```

---

## 快速对照：输入 → 命令

| 输入/目标 | 命令 |
|-----------|------|
| 看 XVG 全部列 | `xvg_show` |
| 看 XVG 指定列 / 多文件叠加 | `xvg_compare` |
| XVG 均值/标准差 | `xvg_ave` |
| XVG 分组均值柱状图 | `xvg_ave_bar` |
| XVG 分布 | `xvg_show_distribution` |
| XVG 散点 | `xvg_show_scatter` |
| XVG 堆积 | `xvg_show_stack` |
| XVG 小提琴比较 | `xvg_box_compare` |
| XVG 合并 | `xvg_combine` |
| Ramachandran | `xvg_rama` |
| 相互作用能 | `xvg_energy_compute` |
| XPM 显示/转换/差值/拼接 | `xpm_show` / `xpm2csv` / `xpm2dat` / `xpm_diff` / `xpm_merge` |
| cpptraj 序列 | `dat_show` |
| cpptraj 矩阵 | `dat_matrix` |
| Grace 数据集 | `agr_show` |
| 索引组 | `ndx_show` / `ndx_add` / `ndx_split` |
| 几何中心 | `find_center` |
| mdp 模板 / 样式 | `mdp_gen` / `show_style` |
| 协方差转 DCCM | `dccm_ascii` |
| GROMACS 2023 DSSP | `dssp` |
| 浏览器操作 | `web` |

## 快速对照：引擎 → 能用/不能用

| 场景 | matplotlib | term | plotly | gnuplot | plotext |
|------|------------|------|--------|---------|----------|
| 保存 PNG/PDF/SVG | 是 | 是（savefig；不需要终端协议） | 否（只 .html） | 是（需安装） | 否 |
| 终端内联显示 | 否 | 是（需终端协议） | 否 | 否 | 是（字符画） |
| 交互/HTML | 否 | 否 | 是（自包含 .html） | 否 | 否 |
| XVG 曲线 | 是 | 是 | 是 | 是 | 是 |
| XPM imshow/pcolormesh/3d/contour | 是 | 是 | 是（imshow→pcolormesh） | 是（pcolormesh→imshow） | 仅小矩阵 imshow |
| dat_matrix | 是 | 是 | 是 | 是 | 否 |
| xvg_box_compare | 是 | 是 | 是 | 是 | 否 |
| xvg_rama | 是 | 是 | 是 | 否 | 否 |
| 区间带（-smv CI/SD/SE） | 是 | 是 | 是 | 是 | 否 |
| 插值（-ip） | 是 | 是 | 是 | 是 | 否 |

## Colormap 参考

| 名称 | 适用场景 |
|------|----------|
| `coolwarm` | 对称数据（DCCM 差值、相关性） |
| `jet` / `jet_r` | 自由能景观；连续数据 |
| `viridis` / `plasma` | 连续数据，色盲友好 |
| `Blues` / `Reds` / `Greys` | 单色调 |
| `tab10` | 离散数据（DSSP） |

输入不存在的 colormap 名称时，按引擎的报错提示选择；不要猜名称。
