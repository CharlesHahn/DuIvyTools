---
name: duivytools-skills
description: "DuIvyTools (dit) 命令行 MD 分析与绘图指南。只要用户要分析或可视化 GROMACS XVG/XPM/NDX、cpptraj .dat 或 Grace .agr/.xmgr，画 RMSD/RMSF/能量/氢键/回转半径/DCCM/FEL/DSSP/Ramachandran，运行 dit 命令，选择 matplotlib/term/plotly/gnuplot/plotext 引擎，或使用 dit web 本地工作台，就用本 skill。它也适用于用户只说文件类型、说“画图/比较/统计/转换”而未点名工具，或需要判断该用哪条 dit 命令、如何选列/换单位/验证输出时；即使没有直接说 DuIvyTools 也应主动触发。覆盖 DuIvyTools v0.8.x 的 27 个命令与 web 入口。"
---

# DuIvyTools (dit)

> **Target: DuIvyTools v0.8.x**
>
> DIT 的 CLI 只有一个全局参数解析器，但派发前会按命令校验参数：传入不属于该命令的 flag 会打印 `Error -> <command> does not accept <flag>.` 并 **exit 2**，不再静默忽略；粘连短选项（如 `-c1`、`-lfoo`）按 argparse 规则识别并同样校验。长选项必须写全名（argparse `allow_abbrev=False`，如 `--columns` 不能缩写）。`-eg` 只属于绘图命令和 `show_style`，其它命令传 `-eg` 会 exit 2。退出码：成功 `0`；命令级运行期错误（`Error ->`）`1`；用法/参数错误 `2`（未知命令、不接受的选项、未知选项、`invalid choice`、取值不合法如 `-c abc`/`--x_precision -1`、`--version`/`-V` 带多余参数），exit 2 可能输出 `Error -> ...` 或 argparse `error: ...`。`dit <command> -h` 仍是判断某个 flag 是否属于该命令的第一手依据（help 已按新行为修正）。

本技能解决六件事：识别输入、把目标映射到命令、构造最小命令、选对输出/引擎、发现失败或参数被拒绝、在需要时读对参考文件。


## 安装这个技能

DIT 的 wheel 内置本技能。安装 DIT 后，用下面的命令把它装到**当前项目**，不要写入全局目录：

```bash
pip install DuIvyTools
dit skills install
```

默认安装到 `./.agents/skills/duivytools-skills/`，包含 `SKILL.md` 与 `references/`，不含 `evals/`。目录已存在时命令会拒绝覆盖，需要覆盖时加 `--force`；`--project PATH` 可指定其他项目。该命令不会写入用户主目录。

源码 checkout 中也可以手动复制：

```bash
mkdir -p .agents/skills
cp -r skills/duivytools-skills .agents/skills/duivytools-skills
```


## 信息优先级

按下面的顺序获取事实；越靠前越权威：

1. 当前安装版本的 `dit <command> -h`。先运行 `dit --version`（或 `dit` / `dit -h`）确认版本，再查具体命令。
2. 本 skill 的决策表与命令契约（本文件与 references）。
3. 输入文件头与最小样例。
4. 源码（`DIT.py`、`Commands/*.py`）只用于维护 DIT，不用于推断 CLI 行为。

help 与 skill/文档冲突时，以 help 为准。不要通过阅读 DIT 源码猜测 flag；实现细节不是 CLI 契约。


### 版本检查（先做）

先运行 `dit --version`（或 `dit` / `dit -h`）看版本和命令清单。技能目标是 **v0.8.x**；如果实际版本更旧：

- `dit --version` / `dit -V` 可能不存在；传入不属于该命令的 flag（包括非绘图命令的 `-eg`）可能仍被静默忽略或接受，命令级错误也可能仍以 0 退出；`dssp -o` 可能按首个点截断文件名；
- `dat_show` / `dat_matrix` / `agr_show`、`dit web`、`-eg term`、plotly HTML 可能不存在或行为不同，不要假设它们可用；
- 不要用 `dito` 代替：v0.7.0 起不再提供旧版 `dito` 入口，v0.8.x 同样没有；
- 对普通命令，以已安装版本的 `dit <command> -h` 为准，并明确告诉用户版本不匹配；需要 v0.8 功能时先安装或升级。


## 不要替代 DIT

对 DIT 支持的格式和任务，DIT 已经封装了解析、列选择、单位换算和引擎差异；在 agent 侧重写会多出一套与 DIT 不一致的语义：

- 不要自己写 xvg/xpm/dat/agr/ndx 解析器。
- 不要用 pandas/matplotlib 重写 DIT 已有的分析或图。
- 不要绕过 DIT 的列选择、单位换算和引擎限制。

允许写代码做文件发现与组织、循环调用 `dit`、对 DIT 输出的 CSV/图片做后处理与汇总，以及验证和测试。

DIT 没有对应能力时，停下来说明缺口，并询问用户是否允许自定义实现。不要静默降级成自写脚本。用户明确要求或授权后，才可以例外；在结果里标注“不是 DIT 输出”，并记录输入、参数和 DIT 版本。


## 先判断，再敲命令

不要从“我会哪个命令”开始。先回答五个问题，再选命令：

1. **输入是什么？** 看后缀和文件头。`.dat` 尤其有歧义，必须看表头。
2. **目标是什么？** 显示 / 比较 / 统计 / 转换 / 交互浏览。
3. **单文件、多文件，还是分组？** 这决定 `-c` 要写几组、是否用 `xvg_ave_bar`。
4. **要全部列，还是指定列？** `xvg_show` 只能画全部数值列；选列必须换命令。
5. **结果要去哪里？** 终端内联 / 静态图片 / plotly HTML / Web。

## 输入类型决策

| 输入 | 语义 | 首选命令 | 不要做 |
|------|------|----------|--------|
| `.xvg` | GROMACS 曲线（时间序列、RMSD、Rg、能量、RMSF 等） | `xvg_show`（全部列）、`xvg_compare`（选列/叠加）、`xvg_ave`（统计）、`xvg_show_distribution`（分布） | 把 `-c` 传给 `xvg_show`；会被拒绝并 exit 2（改用 `xvg_compare`） |
| `.xvg`（`gmx rama`） | phi/psi 二面角 | `xvg_rama` | 用 `xvg_show` 当 Ramachandran 图 |
| `.xvg`（`gmx do_dssp -sc`） | 二级结构含量时间序列 | `xvg_show_stack`（堆积）或 `xvg_show` | 用 `xpm_show` 读 xvg |
| `.xpm` | 矩阵：DCCM、FEL、DSSP、氢键 occupancy | `xpm_show` | 当曲线画；`xpm_diff` 仅对连续矩阵有意义 |
| `.dat`，首行 `#Frame` + 一列或多列数值 | cpptraj 序列/表格 | `dat_show` | 用 `dat_matrix` |
| `.dat`，行标签后是数值表头，或三列 `(i, j, value)` / `#Res Res value` | cpptraj 矩阵 | `dat_matrix` | 用 `dat_show`；它会明确拒绝矩阵 |
| `.dat`，`gmx covar -ascii` 的协方差块 | 协方差 ASCII | `dccm_ascii` | 用 `dat_show` 或 `dat_matrix` |
| `.dat` / `.dssp`，每行是 DSSP 符号串 | GROMACS 2023+ `gmx dssp` 符号矩阵 | `dssp` | 用 `xpm_show` 直接读；它还不是 XPM |
| `.agr` / `.xmgr` | Grace 数据集（cpptraj `multicurve` 等） | `agr_show` | 用 `xvg_show`；后缀和格式都不同 |
| `.ndx` | GROMACS 索引组 | `ndx_show`（看组）、`ndx_add`、`ndx_split` | 用 `xvg_*` 读；组编号 0-based、原子编号 1-based，不要混 |
| `.gro` | GROMACS 结构 | `find_center`（几何中心） | 传 `.pdb`；当前 CLI 没有 PDB 入口 |
| `.mdp` | GROMACS 参数文件 | 无读取/校验命令；`mdp_gen` 只生成模板 | 指望 `dit` 校验已有 mdp |
| `.pdb` | PDB 结构 | 当前 CLI 没有命令读取 | 传给 `find_center`；它只认 `.gro` |

**后缀是硬约束。** DIT 的解析器会拒绝错误后缀：`.xvg`、`.xpm`、`.dat`、`.ndx`、`.gro`、`.agr`/`.xmgr`。不要靠改后缀蒙混；先确认内容与命令是否匹配，内容对但后缀错时让用户处理文件或先转换。

## 目标决策

| 目标 | 命令 | 关键点 |
|------|------|--------|
| 快速看一条 XVG 的全部数值列 | `xvg_show -f a.xvg` | 第 0 列是 X；其余数值列全部画出 |
| 只看/叠加某几列 | `xvg_compare -f a.xvg [b.xvg ...] -c ...` | 每个文件一组 `-c`；单文件也可用 |
| 多文件叠加比较 | `xvg_compare -f a.xvg b.xvg -c 1 1` | 不要用 `xvg_show` 的多文件模式，它每文件单独出图 |
| 每列的平均/标准差/标准误 | `xvg_ave -f a.xvg` | 打印所有列（含第 0 列；无表头数值列跳过）；窗口含 NaN/单点时结果为 `nan`；`-o` 写文本表，不是 CSV |
| 平行实验分组均值柱状图 | `xvg_ave_bar -f "g1a.xvg,g1b.xvg" "g2a.xvg,g2b.xvg" -c 1` | 逗号分组；`-c` 只取第一组；误差为副本间标准误 `std(各副本均值, ddof=1)/sqrt(副本数)`（非帧级），单副本为 `nan` |
| 分布（直方图/PDF/CDF） | `xvg_show_distribution -f a.xvg -c 1` | `-m pdf` / `-m cdf`；`-al` 是 bin 数 |
| 堆积面积图 | `xvg_show_stack -f a.xvg -c 2-7` | 列范围左闭右开 |
| 2D/3D 散点 | `xvg_show_scatter -f a.xvg -c 1,2[,0]` | 两列 X-Y；三列时第三列是颜色 |
| 分布的小提琴图比较 | `xvg_box_compare -f a.xvg b.xvg -c 1 1` | `-m withoutScatter` 只留小提琴 |
| 多个 XVG 合并成一个 XVG | `xvg_combine -f a.xvg b.xvg -c 0,1 1 -o out.xvg` | 行数必须一致；首列只应出现一次 |
| Ramachandran 图 | `xvg_rama -f rama.xvg` | 只支持 matplotlib/term/plotly |
| 蛋白-配体相互作用能 | `xvg_energy_compute -f prolig.xvg pro.xvg lig.xvg` | 三文件都必须恰好 5 列且表头顺序固定 |
| XPM 矩阵显示 | `xpm_show -f dccm.xpm` | 不写 `-m` 就是 imshow；`-m imshow` 不是合法值，会被拒绝（exit 2） |
| XPM 转 CSV / DAT | `xpm2csv` / `xpm2dat` | 纯转换，不绘图 |
| 两个 XPM 差值 / 对角拼接 | `xpm_diff` / `xpm_merge` | 尺寸要一致；差值只对连续矩阵有物理意义 |
| cpptraj 序列/表格 | `dat_show -f rmsd.dat` | 默认全部数值 Y；第 0 列是 X 且不能选 |
| cpptraj 矩阵热图 | `dat_matrix -f matrix.dat` | 与 `dat_show` 互斥；只接受一个文件 |
| Grace 数据集曲线 | `agr_show -f ac.agr` | 数据集索引从 1 开始 |
| 生成 mdp 模板 | `mdp_gen -o nvt.mdp` | 不带 `-o` 只列模板；`-o` 必须是六个模板名之一 |
| 生成/查看样式文件 | `show_style [-eg plotly]` | 不带 `-o` 会写出默认样式文件；`-o` 必须是随包文件名 |
| 几何中心 | `find_center -f complex.gro [ligand.ndx]` | 带 ndx 会从 stdin 询问组名；管道输入避免挂起 |
| 协方差 ASCII 转 DCCM | `dccm_ascii -f covar.dat -o dccm.xpm` | `-o` 必填；输出是连续 XPM |
| GROMACS 2023 DSSP 转换 | `dssp -f dssp.dat -o dssp.xpm` | 输出 `.xpm` + 两个 `.xvg`；`-o` 去掉扩展名作 base，保留文件名中的点 |
| 索引组增/拆/看 | `ndx_add` / `ndx_split` / `ndx_show` | 原子编号 1-based；组编号 0-based |
| 浏览器里操作 | `dit web` | 只有 matplotlib 和 plotly；不提供 term/gnuplot/plotext |

## 单文件、多文件与分组

- **`xvg_show -f a.xvg b.xvg`**：每个文件单独一张图，不是叠加。想要叠加用 `xvg_compare`。
- **`xvg_compare -c`**：`-c` 的组数必须等于 `-f` 的文件数。`-f a.xvg b.xvg -c 1 1` 是每文件第 1 列；`-f a.xvg -c 1,3` 是单文件两列。
- **`xvg_ave`**：逐文件统计，不分组；分组均值用 `xvg_ave_bar`。
- **`xvg_ave_bar -f`**：一个参数是一组；组内文件用逗号连接。路径含目录时把整组用引号括起来，例如 `-f "runs/a_0.xvg,runs/a_1.xvg" "runs/b_0.xvg,runs/b_1.xvg"`。`-c` 只接受一组列号，多个组会被忽略并告警；`-l` 每组一个；`-al` 每个选中列一个刻度标签。
- **`--json`（仅 `xvg_ave`、`xvg_ave_bar`）**：只向 stdout 输出严格 JSON（`schema_version: 1`），不写 JSON 文件；`-o`/`--csv`/`-ns`/绘图与默认文本行为不变（`xvg_ave --json` 仍写 `-o` 文本表；`xvg_ave_bar --json` 抑制两段文本表但仍绘图，脚本中加 `-ns`）。`xvg_ave` 的 `files[].columns[]` 含 `column_index`/`legend`/`average`/`std_dev`/`std_err`；`xvg_ave_bar` 的 `groups[]` 含 `legend`、`files[].columns[]` 与 `final[]`（`column_index`/`legend`/`average`/`std_err`）；NaN/±Inf → `null`；其它命令传 `--json` exit 2。
- **`xvg_box_compare`**：和 `xvg_compare` 一样，`-c` 每个文件一组。
- **`dat_show` / `agr_show`**：`-c` 每个文件一组；`dat_show` 不允许选第 0 列，`agr_show` 数据集从 1 开始。
- **`xvg_combine`**：`-c` 每个文件一组；DIT 不检查各文件行数是否一致，拼接前自己确认。

## 列、行与单位

DIT 的索引很容易错，先复述再写命令：

| 概念 | 规则 | 常见错误 |
|------|------|----------|
| XVG/XPM/列号 | 从 0 开始；`1` 是第二个文件列（第一个数据列）；XVG 选列命令支持 Python 负索引，`-c -1` 是最后一列 | 把用户说的“第 1 列”直接当 X 列 |
| 列范围 | 左闭右开；`1-7` 是 1,2,3,4,5,6 | 以为包含 7 |
| 行范围 `-b/-e/-dt` | 行索引，从 0 开始，`-e` 不含；不是时间；负值按 Python 切片语义（可倒序/从末尾），负值 warning 只是提示，`-dt 0` 非法 | 用 `-b 20000` 表示 20 ns |
| 数据换算 `-xs/-xp` | X 乘/加；`-ys/-yp` 对 Y；`-zs/-zp` 对 Z/颜色 | 换单位后不改轴标签 |
| NDX 原子 | 1-based，范围同样左闭右开；`1-10` 是 1..9 | 以为 `1-10` 含 10 |
| NDX 组编号 | 0-based；`ndx_show` 打印的编号可直接用 | 把第 1 组写成 `1` |
| AGR 数据集 | 1-based；`-c 1` 是第一个数据集 | 用 0 选第一个数据集 |
| XPM/DAT 矩阵裁剪 | `-xmin/-xmax/-ymin/-ymax` 是像素/索引，不是坐标值 | 用残基号裁剪 |
| `.dat` 第 0 列 | X 列；`dat_show` 的 `-c 0` 与负值非法；首列非数值时用行号 1..N 作 X | 把帧序号当时间，或把第 0 列当 Y |

**单位换算只改数据，不会自动改标签。** 用户说“时间换成 ns”时，用 `-xs 0.001` 并同时写 `-x "Time (ns)"`；说“能量换成 kcal/mol”时，用 `-ys 0.239` 并写 `-y "Energy (kcal/mol)"`。不要做用户没要求的换算，DIT 默认保留原始单位。

**`.dat` 首列通常是帧号，不是时间。** 先看文件头：如果第 0 列是 `#Frame` 且每帧间隔已知，用 `-xs <每帧时间>` 和 `-xp <起始偏移>` 换算，并在 `-x` 里写清单位。不要用 `-b` 当时间裁剪；`-b` 永远是行号。

## 输出与引擎

| 需求 | 写法 | 限制 |
|------|------|------|
| 静态图片 | `-ns -o figure.png` | 默认 matplotlib；支持 png/pdf/svg/eps 等 |
| 终端内联 | `-eg term`，不要加 `-ns` | 终端需支持 Kitty/iTerm2/Sixel；不支持会报错，没有 ANSI 回退 |
| 自包含交互 HTML | `-eg plotly -ns -o figure.html` | plotly 只写 `.html`；`.png` 会报错；HTML 内嵌 plotly.js |
| 终端字符画 | `-eg plotext` | 不能保存文件；`-o` 无效；不支持 CI/SD/SE 带、箱线图、`dat_matrix` |
| gnuplot 出图 | `-eg gnuplot -o figure.png` | 需要系统安装 `gnuplot`；加 `-ns` 只会写 `DIT_gnuplot_script_<timestamp>.gnu`，不会生成图片 |
| Web 工作台 | `dit web [--no-browser]` | 只有 matplotlib/plotly；长驻服务，启动后不要等它结束，告知用户 URL |

**自动化场景默认加 `-ns`。** 不加时 matplotlib 可能尝试弹窗、plotly 可能尝试打开浏览器、term 会向 stdout 写转义序列，都会让 agent 会话卡住或输出不可读。要文件就同时给 `-o`；只计算/只校验时可只给 `-ns`。gnuplot 是例外：要出图时不要加 `-ns`，否则只写脚本。

**输出文件可能被改名。** 目标已存在时，DIT 会加时间戳而不是覆盖，并打印 `Warning -> ... save to ...`。运行后不要假设文件名就是 `-o` 给的名字；检查实际路径、文件大小和非空。

**自动 `.dit` 追溯文件。** 凡是通过 CLI 或 `dit web` 执行、且实际写出至少一个输出文件的命令，都会自动在主输出同目录生成 `<主输出>.dit`（严格 JSON：命令/argv/cwd、实际输入与输出的绝对路径/size/sha256、状态/退出码/警告/错误、python/platform 与 git 信息）；不需要也不存在新的 CLI 参数。没有写出任何文件时不生成；正常成功且无重名时不改变既有 stdout/产物/退出码。主输出按“实际 `-o` → 实际 `--csv` → 首个实际输出”选择，不按命令名特判（`dssp -o out` → `out.xpm.dit`）；唯一例外是 `xvg_rama` 锚定请求的 `-o` 路径（`-eg plotly -o rama` → `rama.dit`；普通 plotly `-o out` → `out.html.dit`；matplotlib `-o fig` → `fig.png.dit`）。输出或对应 `.dit` 任一已存在时成对按时间戳改名并告警，绝不覆盖旧 `.dit`（`xvg_rama` 仅派生图或其 `.dit` 冲突时告警指向实际冲突文件；无碰撞保持旧式命名，带点目录保留目录）；命令写出部分输出后失败仍会生成 `status: "failure"` 的 `.dit`；哈希读取失败或 manifest 写入失败只在 stderr 告警。`inputs` 还包含当前目录实际加载的本地样式/模板文件（不含内置资源）；git 信息仅在 DIT 源码本身被某仓库跟踪时记录，否则为 `null`。读取 `.dit` 的 `outputs[]` 可确认实际文件名，不要按 `-o` 猜测。

## 命令速查

完整契约（输入、最小调用、关键参数、输出限制、易错点）见 [commands-reference.md](references/commands-reference.md)。这张表只用于快速定位。

| 命令 | 输入 | 一句话契约 |
|------|------|------------|
| `xvg_show` | `.xvg`，可多个 | 画全部数值列；每文件一张图；不能选列 |
| `xvg_compare` | `.xvg`，可多个 | 按 `-c` 选列并叠加；多文件每组一个 |
| `xvg_ave` | `.xvg`，可多个 | 打印每列均值/标准差/标准误；`-o` 写文本表 |
| `xvg_energy_compute` | 3 个 5 列 `.xvg` | 结合能 = prolig - pro - lig；输出 10 列 XVG |
| `xvg_combine` | `.xvg`，可多个 | 按 `-c` 把列拼成新 XVG；不校验行对齐 |
| `xvg_show_distribution` | `.xvg`，可多个 | 直方图/PDF/CDF；`-al` 是 bin 数 |
| `xvg_show_scatter` | `.xvg`，可多个 | 2 或 3 列：X,Y[,颜色] |
| `xvg_show_stack` | `.xvg`，可多个 | 按 `-c` 画堆积面积图 |
| `xvg_box_compare` | `.xvg`，可多个 | 小提琴图 + 散点；无 plotext |
| `xvg_ave_bar` | 逗号分组 `.xvg` | 组均值柱状图；`-c` 只取第一组 |
| `xvg_rama` | `gmx rama` 的 `.xvg` | Ramachandran 图；仅 matplotlib/term/plotly |
| `xpm_show` | `.xpm`，可多个 | 矩阵热图/3D/contour；每文件一张 |
| `xpm2csv` | `.xpm`（只用第一个） | 转 `x,y,z` CSV |
| `xpm2dat` | `.xpm`（只用第一个） | 转 M×N DAT |
| `xpm_diff` | 两个 `.xpm`（只用前两个） | 逐像素相减；连续矩阵才有意义 |
| `xpm_merge` | 两个 `.xpm`（只用前两个） | 左上/右下对角拼接 |
| `dat_show` | `.dat` 序列/表格 | 画数值列；拒绝矩阵；第 0 列不可选 |
| `dat_matrix` | `.dat` 矩阵 | 热图；只接受一个文件；无 plotext |
| `agr_show` | `.agr`/`.xmgr`，可多个 | 画 Grace 数据集；索引 1-based |
| `mdp_gen` | 无 | 复制内置 mdp 模板；`-o` 必须是模板名 |
| `show_style` | 无 | 生成内置样式文件；`-o` 必须是随包文件名 |
| `find_center` | `.gro` + 可选 `.ndx` | 几何中心与最近原子；ndx 会读 stdin |
| `dccm_ascii` | covar ASCII `.dat` | 转 DCCM `.xpm`；`-o` 必填 |
| `dssp` | gmx2023 dssp 符号矩阵 | 转 `.xpm` + 两个 `.xvg` |
| `ndx_add` | 可选 `.ndx` | 加原子组；原子 1-based，范围左闭右开 |
| `ndx_split` | `.ndx` | 均分组；组编号 0-based |
| `ndx_show` | `.ndx` | 打印组编号、名称、原子数 |
| `web` | 无 | 启动本地 Web；仅 matplotlib/plotly |

## 执行前检查

按这个顺序做，能挡掉大多数“命令跑通了但结果是错的”：

1. **读 help。** `dit <command> -h`；全局参数用 `dit -h`；Web 用 `dit web --help`。不要凭记忆写 flag。
2. **确认输入。** 文件存在、后缀匹配、不是空文件；`.dat` 先看头几行判断 series/table/matrix/covar/dssp。
3. **确认语义。** 第 0 列是什么？列号是 0-based 还是用户口语的 1-based？单位是什么？`-b` 要的是行号还是时间？
4. **确认命令能选列。** 只有 help 里有 `-c, --columns` 的命令才选列。`xvg_show` 的 help 没有 `-c`；传了（含粘连写法 `-c1`）会在派发前被拒绝并 exit 2，并提示改用 `xvg_compare`。
5. **先写最小命令。** 不加装饰参数，先验证命令、文件、列号能跑通，再加标签/引擎/输出。
6. **决定输出去向。** 自动化用 `-ns -o`；终端人看用 `-eg term`；分享交互图用 `-eg plotly -ns -o figure.html`；不想记参数用 `dit web`。

## 执行后验证

DIT 的退出码分三类：成功 `0`；命令级运行期错误（如文件不存在、列越界、引擎不支持）打印 `Error -> ...` 后 **exit 1**；用法/参数错误 **exit 2**，包括未知命令、该命令不接受的 flag（含 `-c1`/`-lfoo` 这类粘连短写法）、未知选项、`invalid choice`、参数取值不合法（如 `-c abc`、`--x_precision -1`）、`--version`/`-V` 带多余参数。exit 2 的输出可能是 `Error -> ...`（派发前拒绝或 `Parameters` 校验），也可能是 argparse 的 `error: ...`。`-eg` 只属于绘图命令和 `show_style`，其它命令传 `-eg` 会被拒绝并 exit 2。

运行后依次检查：

1. **退出码。** `0` 成功；`1` 是命令级运行期错误（stderr 有 `Error ->`）；`2` 是用法/参数错误（未知命令、该命令不接受的 flag（含 `-c1`）、未知选项、`invalid choice`、取值不合法如 `-c abc`/`--x_precision -1`、`--version`/`-V` 带多余参数），stderr 可能是 `Error -> ...` 或 argparse 的 `error: ...`，重读 help。
2. **stderr。** 失败时搜索 `Error ->` 和 `CRITICAL ->`（通常伴随退出码 1）。成功时通常有 `Info -> ... successfully`。`Warning ->` 也要读：`only the first ... used`、`ignored`、`failed to pair ...` 仍是警告，往往表示输入/参数被部分忽略或图例错位，不要当成成功。
3. **输出文件。** 如果写了 `-o`，确认文件存在且非空；如果看到 “already in current directory, save to ...”，用改名后的路径。
4. **参数是否被接受。** 传入不属于该命令的 flag（包括非绘图命令的 `-eg`、粘连短写法 `-c1`）会在派发前被拒绝并 exit 2；命令成功但结果不符时，回到 `dit <command> -h` 对照列号、行号与单位语义。
5. **图是否可信。** 轴标签和单位是否被换算改对？列数/图例数是否匹配？矩阵是否被误当曲线？离散 DSSP 是否被做了差值？

出现以下任一情况，停止并重新查 help，不要“再试一个参数”：

- 退出码 2：`does not accept`、`invalid choice`、`unrecognized arguments`，或 `Parameters` 取值校验的 `Error -> ...`（如 `-c abc`、`--x_precision -1`）；
- 退出码 1 且命令级 `Error ->`，例如 `is a matrix; use dat_matrix`、`is not a matrix; use dat_show`，以及选列越界/选第 0 列的错误；
- stderr 出现 `only the first ... used`、`ignored`、`failed to pair ...`，说明输入/参数被部分忽略；
- 输出文件不存在、为空，或实际文件名被时间戳改名；
- 用户要的列/单位/图型与结果明显不符。

## 何时不要用

| 情形 | 不要做 | 改做 |
|------|--------|------|
| 只要某几列 | `xvg_show -c 1,3` | `xvg_compare -f a.xvg -c 1,3` |
| 多文件叠加 | `xvg_show -f a.xvg b.xvg` | `xvg_compare -f a.xvg b.xvg -c 1 1` |
| cpptraj 矩阵 | `dat_show -f matrix.dat` | `dat_matrix -f matrix.dat` |
| 非矩阵 `.dat` | `dat_matrix -f series.dat` | `dat_show -f series.dat` |
| 显式指定 imshow | `-m imshow` | 不写 `-m`；imshow 是默认值，`imshow` 不在 `-m` 的合法值里（exit 2） |
| plotly 存 PNG | `-eg plotly -o a.png` | `-eg plotly -o a.html` |
| gnuplot 只要脚本 | `-eg gnuplot -ns -o a.png` | 想要图片就不要加 `-ns` |
| plotext 存文件 | `-eg plotext -o a.png` | 换 matplotlib/plotly/term；plotext 不能保存 |
| Web 里要 term/gnuplot/plotext | `dit web` | 用 CLI 的 `-eg` |
| 用 `.pdb` 找中心 | `find_center -f a.pdb` | 先转 `.gro`；当前 CLI 只读 `.gro` |
| 校验已有 `.mdp` | `dit mdp_gen -f a.mdp` | `mdp_gen` 只生成模板，不读输入 |
| 用已移除的旧入口 | `dito` 或任何不在当前清单里的名字 | 当前 CLI 没有这个命令；运行 `dit` 看清单，索引操作用 `ndx_show`/`ndx_add`/`ndx_split` |

## 最容易混淆的三组命令

**`xvg_show` vs `xvg_compare`**

- `xvg_show`：一个文件里的**全部**数值列；多文件时每文件一张图；没有列选择。
- `xvg_compare`：**必须**用 `-c` 选列；单文件选列、多文件叠加都用它；多文件时 `-c` 组数等于文件数。
- 用户说“只画第 1 列”“只画 RMSD 那一列”“把三条轨迹叠一起”，都应落到 `xvg_compare`。**`xvg_show -c` 是错误用法**：`-c` 不属于 `xvg_show`，会在派发前被拒绝并 exit 2（提示改用 `xvg_compare`），不会出图。

**`dat_show` vs `dat_matrix`**

- `dat_show`：1D 序列、多列表格、hbond 平均表；默认第 0 列是 X，其余数值列是 Y；矩阵会被拒绝。
- `dat_matrix`：稠密方阵或 `(i, j, value)` 长格式矩阵；只接受一个文件；非矩阵会被拒绝。
- 判断依据是**表头/形状**，不是文件名。先 `head` 看几行，再选命令。

**`xpm_show` / `dat_matrix` 的 mode 与 engine**

- `imshow` 是 matplotlib/term/gnuplot 的默认模式，**不能显式写 `-m imshow`**；不写 `-m` 即可（`imshow` 不在 argparse 的 choices 里，会以 invalid choice 拒绝并 exit 2）。
- `plotext` 不支持 `dat_matrix`，`xvg_box_compare` 也不支持；`xpm_show` 的 plotext 只适合小矩阵，且忽略 `-cmap`/插值。
- plotly 的 `imshow` 会落到 pcolormesh；gnuplot 的 `pcolormesh` 会落到 imshow。要精确控制时优先 matplotlib。

## 参考文件何时读

- **选命令/快速判断**：本文件足够；先看上面的决策表和速查表。
- **要某个命令的完整参数、模式/引擎矩阵、易错点**：读 [commands-reference.md](references/commands-reference.md) 的对应章节。它按命令给出输入、最小调用、关键参数、输出限制和常见错误。
- **要端到端流程、批量脚本、单位换算、Web/term/plotly 的实际写法**：读 [examples.md](references/examples.md)。里面有正确/错误对照。
- **要改技能本身**：`evals/evals.json` 是行为评估集；`Tests/test_skills.py` 校验命令清单、`xvg_show -c` 禁令、命令名真实性与 evals 结构。

不要在没读 help 的情况下照抄参考里的命令；参考是当前版本的快照，`dit <command> -h` 才是最终依据。

## 验证安装

```bash
dit --version       # 版本（dit 0.8.0）
dit                 # 命令清单
dit -h              # 全局参数
dit xvg_show -h     # 单命令契约
dit web --help      # Web 参数
```

## 相关资源

- GitHub: https://github.com/CharlesHahn/DuIvyTools
- 文档: https://duivytools.readthedocs.io/
- 引用: https://doi.org/10.5281/zenodo.6339993
