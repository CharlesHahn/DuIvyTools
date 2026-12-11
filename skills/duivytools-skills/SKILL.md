---
name: duivytools-skills
description: "DuIvyTools (dit) 命令行 MD 分析与绘图指南。只要用户需要分析或可视化 GROMACS XVG/XPM/NDX 结果、cpptraj .dat 或 Grace .agr 数据，绘制 RMSD/RMSF/能量/氢键/回转半径/DCCM/FEL/DSSP/Ramachandran 图，运行 dit 命令，使用 dit web 本地工作台，或需要 matplotlib、term 终端内联图、plotly 交互图或自包含 HTML、gnuplot、plotext 五种绘图引擎中的任意一种，就使用本 skill；即使用户没有直接点名 DuIvyTools、只提到分析文件或命令，也应主动触发。它对应 DuIvyTools v0.7.x 的 27 个命令加 web 入口。"
---

# DuIvyTools (DIT)

> **Target: DuIvyTools v0.7.x**
>
> **重要：使用前务必查看命令帮助**
>
> DuIvyTools 持续开发中。**务必**先运行 `dit <command> -h` 获取该命令最准确、最新的参数信息。

用 `dit` 处理 GROMACS 与 cpptraj/Amber 的分子动力学结果。它提供 27 个命令，外加 `web` 入口，用于处理 XVG、XPM、NDX、`.dat`、`.agr` 等常见输出文件。

## 参考文件使用时机

- 只在本文件中选命令、看约定：本文件的命令表和核心概念足以完成大多数日常选择。
- 需要某条命令的完整参数、可选值或模式支持时，读 [commands-reference.md](references/commands-reference.md) 的对应章节；不要凭记忆猜参数，CLI 的帮助才是最终依据。
- 需要端到端流程、批量脚本或排错示例时，读 [examples.md](references/examples.md)。

## 快速入门

### 安装

```bash
pip install DuIvyTools
```

或使用清华镜像（国内更快）：
```bash
pip install DuIvyTools -i https://pypi.tuna.tsinghua.edu.cn/simple
```

### 验证安装

```bash
dit
```

### 获取帮助

```bash
dit                    # 所有可用命令
dit -h                 # 全局参数
dit xvg_show -h        # 特定命令帮助（务必先执行此操作！）
dit web --help         # Web 工作台参数
```

## 核心概念

### 单位与数据转换

- **GROMACS 默认单位**：时间 = ps，距离 = nm，能量 = kJ/mol
- **默认不转换单位**：除非用户明确要求，否则保留原始单位
- **转换时**：必须同时更新数据和坐标轴标签
- **cpptraj `.dat` 的首列通常是帧序号而非时间**：需要时用 `-xs`/`-xp` 换算成时间轴，或让 cpptraj 直接写出时间

### 列与行索引

- **列索引**：从 0 开始（0 = 第一列）
- **行索引**：从 0 开始（0 = 第一行）
- **原子索引（NDX）**：从 1 开始（GROMACS 惯例）
- **`.agr` 数据集索引**：从 1 开始（Grace 惯例）
- **范围**：左闭右开（如 `1-7` 表示第 1 至第 6 列）

### XPM 数据类型

- **离散型（Discrete）**：如 DSSP，每个像素代表一个离散状态
- **连续型（Continuous）**：如 DCCM、FEL，每个像素代表一个连续值
- **xpm_diff**：仅适用于连续型，不适用于 DSSP 等离散型

## 命令列表

### XVG 命令（数据可视化）

| 命令 | 功能说明 |
|------|----------|
| `xvg_show` | 显示 XVG 数据，自动解析图例和坐标轴 |
| `xvg_compare` | 比较多个 XVG 文件，支持灵活的列选择 |
| `xvg_ave` | 计算每列的平均值、标准差、标准误 |
| `xvg_show_distribution` | 显示数据分布（直方图/PDF/CDF） |
| `xvg_show_stack` | 绘制堆积面积图 |
| `xvg_show_scatter` | 绘制 2D 或 3D 散点图 |
| `xvg_box_compare` | 使用小提琴图和散点图比较分布 |
| `xvg_combine` | 将多个 XVG 文件的数据合并为一个 |
| `xvg_ave_bar` | 计算并显示平行实验的平均值 |
| `xvg_rama` | 根据 phi/psi 二面角绘制拉式图（Ramachandran plot） |
| `xvg_energy_compute` | 计算蛋白质-配体相互作用能 |

### XPM 命令（矩阵可视化）

| 命令 | 功能说明 |
|------|----------|
| `xpm_show` | 使用 5 种绘图引擎可视化 XPM 矩阵 |
| `xpm2csv` | 将 XPM 转换为 CSV 格式（x, y, value） |
| `xpm2dat` | 将 XPM 转换为 M×N 矩阵格式 |
| `xpm_diff` | 计算两个 XPM 文件的差值（仅连续型） |
| `xpm_merge` | 将两个 XPM 文件沿对角线合并 |

### NDX 命令（索引文件）

| 命令 | 功能说明 |
|------|----------|
| `ndx_add` | 向 NDX 文件添加新的索引组 |
| `ndx_split` | 将一个索引组切分为多个 |
| `ndx_show` | 显示所有索引组名称 |

### Amber 命令（cpptraj / Grace）

| 命令 | 功能说明 |
|------|----------|
| `dat_show` | 将 cpptraj `.dat` 的数值列显示为曲线 |
| `dat_matrix` | 将 cpptraj `.dat` 矩阵显示为热图 |
| `agr_show` | 将 Grace `.agr`/`.xmgr` 的数据集显示为曲线 |

### Web 入口

| 入口 | 功能说明 |
|------|----------|
| `web` | 启动本地 Web 工作台（`dit web`） |

### 工具命令

| 命令 | 功能说明 |
|------|----------|
| `mdp_gen` | 生成 GROMACS MDP 文件模板 |
| `show_style` | 显示/生成绘图样式配置文件 |
| `find_center` | 查找原子组的几何中心 |
| `dccm_ascii` | 将 ASCII 协方差矩阵转换为 DCCM XPM |
| `dssp` | 将 GROMACS 2023 DSSP 格式转换为 XPM/XVG |

完整参数说明请参阅 [commands-reference.md](references/commands-reference.md)。

## 绘图引擎

| 引擎 | 适用场景 |
|------|----------|
| `matplotlib`（默认） | 功能最全面，支持所有模式 |
| `term` | 终端内联图像，快速预览，无需图片查看器 |
| `plotly` | 交互式图表，可输出自包含 HTML，适合网页展示 |
| `gnuplot` | 高质量输出，需单独安装 |
| `plotext` | 终端字符画显示，快速预览 |

使用 `-eg` 参数指定引擎：`dit xvg_show -f data.xvg -eg plotly`

注意：`dit web` 只提供 `matplotlib` 和 `plotly` 两种引擎。

## 本地 Web 工作台

当用户不想记参数，或需要在浏览器里浏览本地路径、拖拽上传文件、按表单运行时，用 `dit web`。它会展示一次运行生成的所有图片，并允许在绘图前编辑 matplotlib 样式。Web 依赖已包含在基础安装中，不需要 `[viz]` extra；绑定到回环地址时会自动打开浏览器，`--no-browser` 可关闭。Web 端只提供 matplotlib 和 plotly 两种引擎，需要 term、gnuplot、plotext 时改用 CLI。

```bash
dit web
dit web --no-browser
dit web --help
```

## Amber `.dat` / `.agr` 支持

遇到 cpptraj `.dat` 或 Grace `.agr` 时，先判断数据结构再选命令：1D 序列和多列表格用 `dat_show`；稠密矩阵或 `(i, j, value)` 长格式矩阵用 `dat_matrix`；`.agr`/`.xmgr` 里的多个数据集用 `agr_show`。`dat_show` 会拒绝矩阵文件，因为按曲线画矩阵没有意义。`dat_matrix` 不支持 plotext 引擎。

```bash
dit dat_show -f rmsd.dat
dit dat_matrix -f matrix.dat -cmap jet
dit agr_show -f ac.agr -c 1,3
```

## 终端内联图像

在支持图形协议的终端里用 `-eg term` 直接内联显示图片，省去打开图片查看器：

- Kitty graphics：Kitty、WezTerm、Ghostty
- iTerm2 OSC 1337：iTerm2、Warp
- Sixel：Windows Terminal 1.22+、foot、mlterm、yaft、contour

终端不支持这些协议时，DIT 会明确报错并建议换引擎或使用 `-o` 保存，**没有 ANSI 回退**。iTerm2 和 Warp 路径按协议规范实现并有协议级测试，但尚未在真实 iTerm2/Warp 上实机验证。

```bash
dit xvg_show -f rmsd.xvg -eg term
```

## plotly 自包含 HTML

需要把可交互图片作为单个文件分享、且对方可能离线打开时，用 plotly 引擎并指定 `.html` 后缀：plotly.js 会内嵌到文件里。

```bash
dit xvg_show -f rmsd.xvg -eg plotly -o figure.html
dit xpm_show -f fel.xpm -eg plotly -m 3d -o fel.html
```

## 常用工作流

### 可视化 XVG 数据

```bash
# 基本显示
dit xvg_show -f rmsd.xvg

# 比较多个文件
dit xvg_compare -f rmsd.xvg gyrate.xvg -c 1 1,2 -l RMSD Gyrate

# 计算平均值（从第 2000 行到末尾）
dit xvg_ave -f rmsd.xvg -b 2000

# 显示分布
dit xvg_show_distribution -f gyrate.xvg -c 1
```

### 显示 XPM 矩阵

```bash
# 基本显示
dit xpm_show -f dccm.xpm -cmap coolwarm -zmin -1 -zmax 1

# 3D 模式
dit xpm_show -f fel.xpm -m 3d -x PC1 -y PC2 -z Energy

# 等高线图
dit xpm_show -f dccm.xpm -m contour -cmap coolwarm

# 交互式 plotly
dit xpm_show -f fel.xpm -eg plotly -m 3d
```

更多实际场景请参阅 [examples.md](references/examples.md)。

## 参考文档

- 需要某条命令的完整参数时，读 [commands-reference.md](references/commands-reference.md)。
- 需要真实场景、批量脚本或排错示例时，读 [examples.md](references/examples.md)。

## 相关资源

- GitHub: https://github.com/CharlesHahn/DuIvyTools
- 文档: https://duivytools.readthedocs.io/
- 引用: https://doi.org/10.5281/zenodo.6339993
