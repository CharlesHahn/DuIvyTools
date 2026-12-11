# DuIvyTools 命令参考文档

本文件包含所有命令的详细参数说明。关于核心概念和快速入门，请参考主 SKILL.md 文件。

> **重要说明**：不同命令支持的参数不同。以下列出的是所有可能的参数，具体某个命令支持哪些参数，请使用 `dit <command> -h` 查看。

## 目录

- [DuIvyTools 命令参考文档](#duivytools-命令参考文档)
  - [目录](#目录)
  - [通用参数说明](#通用参数说明)
    - [输入输出参数](#输入输出参数)
    - [数据选择参数](#数据选择参数)
    - [绘图标签参数](#绘图标签参数)
    - [数据范围参数](#数据范围参数)
    - [数据变换参数](#数据变换参数)
    - [绘图控制参数](#绘图控制参数)
    - [统计分析参数](#统计分析参数)
    - [插值参数](#插值参数)
    - [模式参数](#模式参数)
  - [XVG 命令](#xvg-命令)
    - [xvg\_show](#xvg_show)
    - [xvg\_compare](#xvg_compare)
    - [xvg\_ave](#xvg_ave)
    - [xvg\_show\_distribution](#xvg_show_distribution)
    - [xvg\_show\_stack](#xvg_show_stack)
    - [xvg\_show\_scatter](#xvg_show_scatter)
    - [xvg\_box\_compare](#xvg_box_compare)
    - [xvg\_combine](#xvg_combine)
    - [xvg\_ave\_bar](#xvg_ave_bar)
    - [xvg\_rama](#xvg_rama)
    - [xvg\_energy\_compute](#xvg_energy_compute)
  - [XPM 命令](#xpm-命令)
    - [xpm\_show](#xpm_show)
    - [xpm2csv](#xpm2csv)
    - [xpm2dat](#xpm2dat)
    - [xpm\_diff](#xpm_diff)
    - [xpm\_merge](#xpm_merge)
  - [NDX 命令](#ndx-命令)
    - [ndx\_add](#ndx_add)
    - [ndx\_split](#ndx_split)
    - [ndx\_show](#ndx_show)
  - [Amber 命令](#amber-命令)
    - [dat\_show](#dat_show)
    - [dat\_matrix](#dat_matrix)
    - [agr\_show](#agr_show)
  - [其他命令](#其他命令)
    - [mdp\_gen](#mdp_gen)
    - [show\_style](#show_style)
    - [find\_center](#find_center)
    - [dccm\_ascii](#dccm_ascii)
    - [dssp](#dssp)
  - [Web 工作台](#web-工作台)
    - [web](#web)
  - [常用 Colormap 参考](#常用-colormap-参考)

---

## 通用参数说明

以下是 DuIvyTools 各命令可能支持的参数。**不同命令支持的参数不同**，具体请查看 `dit <command> -h`。

### 输入输出参数

| 参数 | 说明 |
|------|------|
| `-f INPUT [INPUT ...]` | 输入文件（一个或多个） |
| `-o OUTPUT` | 输出文件名 |

### 数据选择参数

| 参数 | 说明 |
|------|------|
| `-c COLUMNS [COLUMNS ...]` | 选择数据列索引（0-based）。格式：`1-7,10` 表示第1到6列和第10列。多组文件：`1-7,10 0,1,4` |
| `-b BEGIN` | 起始行索引（包含） |
| `-e END` | 结束行索引（不包含） |
| `-dt DT` | 步长，默认为1 |

### 绘图标签参数

| 参数 | 说明 |
|------|------|
| `-l LEGENDS [LEGENDS ...]` | 图例标签。不显示：`-l "" "" ""`。支持 LaTeX：`-l "$\Delta G_{energy}$"` |
| `-x XLABEL` | X 轴标签 |
| `-y YLABEL` | Y 轴标签 |
| `-z ZLABEL` | Z 轴标签（用于颜色、3D图等） |
| `-t TITLE` | 图片标题。不显示：`-t ""` |

### 数据范围参数

| 参数 | 说明 |
|------|------|
| `-xmin XMIN` / `-xmax XMAX` | X 轴范围 |
| `-ymin YMIN` / `-ymax YMAX` | Y 轴范围 |
| `-zmin ZMIN` / `-zmax ZMAX` | Z 轴范围（某些情况下可能是颜色值） |

### 数据变换参数

| 参数 | 说明 |
|------|------|
| `-xs XSHRINK` / `-ys YSHRINK` / `-zs ZSHRINK` | 数据缩放因子，默认1.0 |
| `-xp XPLUS` / `-yp YPLUS` / `-zp ZPLUS` | 数据偏移量，默认0.0 |

**警告**：变换后必须更新对应的轴标签，不可以随意修改数据，除非用户明确要求！

### 绘图控制参数

| 参数 | 说明 |
|------|------|
| `-ns` | 不显示图形（用于批量处理） |
| `--alpha ALPHA` | 图形元素透明度 |
| `-csv CSV` | 将数据导出到 CSV 文件 |
| `-eg {matplotlib,term,plotly,gnuplot,plotext}` | 绘图引擎，默认 matplotlib |
| `-cmap COLORMAP` | 颜色映射（matplotlib、term 和 plotly） |
| `--colorbar_location {None,left,top,bottom,right}` | 颜色条位置 |
| `--legend_location {inside,outside}` | 图例位置 |
| `--legend_ncol LEGEND_NCOL` | 图例列数，默认1 |

### 统计分析参数

| 参数 | 说明 |
|------|------|
| `-smv [{,CI,origin}]` | 显示滑动平均值。`CI` 显示置信区间, `origin`显示原始数据作为背景 |
| `-ws WINDOWSIZE` | 滑动平均窗口大小，默认50 |
| `-cf CONFIDENCE` | 置信区间可信度，默认0.95 |

### 插值参数

| 参数 | 说明 |
|------|------|
| `-ip INTERPOLATION` | 插值方法（bilinear, bicubic, nearest, linear, cubic, quintic），需要根据程序输出进行调整，当使用imshow的时候，插值方法是matplotlib的插值方法，当使用其它mode的时候，使用的是scipy支持的插值方法 |
| `-ipf INTERPOLATION_FOLD` | 插值倍数，默认10 |

### 模式参数

| 参数 | 说明 |
|------|------|
| `-m MODE` | 模式选择：`pcolormesh`, `3d`, `contour`, `pdf`, `cdf` 等 |

---

## XVG 命令

### xvg_show

**功能**：快速显示一个或多个 XVG 文件中的所有数据。

**说明**：
- 默认第0列为 X 值，第1列及之后为 Y 值
- 自动解析图例、X/Y 轴标签

**参数**：标准参数（见全局参数）

**示例**：
```bash
# 显示单个文件
dit xvg_show -f rmsd.xvg

# 显示多个文件
dit xvg_show -f rmsd.xvg gyrate.xvg

# 选择特定列并设置标签
dit xvg_show -f rmsd.xvg -c 1 -x "Time (ns)" -y "RMSD (nm)" -t "RMSD Analysis"

# 终端内联显示
dit xvg_show -f rmsd.xvg -eg term

# 输出自包含的交互式 HTML
dit xvg_show -f rmsd.xvg -eg plotly -o figure.html
```

---

### xvg_compare

**功能**：比较多个 XVG 文件中的数据，支持灵活的列选择和滑动平均。

**说明**：
- 比 xvg_show 更灵活，推荐使用
- 每个输入文件可以选择不同的列
- 支持滑动平均和置信区间显示

**示例**：
```bash
# 比较两个文件的不同列
dit xvg_compare -f rmsd.xvg gyrate.xvg -c 1 1,2

# 设置图例和轴标签
dit xvg_compare -f rmsd.xvg gyrate.xvg -c 1 1,2 -l RMSD gyrate gyrate_X -x "Time(ps)" -y "(nm)"

# 显示滑动平均值
dit xvg_compare -f energy.xvg -c 1,3 -l "LJ(SR)" "Coulomb(SR)" -smv

# 使用 plotly 引擎
dit xvg_compare -f energy.xvg -c 1,3 -l "LJ(SR)" "Coulomb(SR)" -smv -eg plotly

# 导出数据到 CSV
dit xvg_compare -f energy.xvg -c 1,3 -ns -csv data.csv
```

---

### xvg_ave

**功能**：计算 XVG 文件中每一列数据的平均值、标准偏差和标准误差。

**参数**：
- `-f`：输入 XVG 文件
- `-b`：起始行索引（包含）
- `-e`：结束行索引（不包含）

**示例**：
```bash
# 计算平均值
dit xvg_ave -f rmsd.xvg -b 1000 -e 2001

# 输出示例：
# >>>>>>>>>                    rmsd.xvg                    <<<<<<<<<<<<<<
# ----------------------------------------------------------------------------
# |                  |     Average      |     Std.Dev      |     Std.Err      |
# ----------------------------------------------------------------------------
# |    Time (ps)     |   15000.000000   |   2891.081113    |    91.378334     |
# ----------------------------------------------------------------------------
# |    RMSD (nm)     |     0.388980     |     0.038187     |     0.001207     |
# ----------------------------------------------------------------------------
```

---

### xvg_show_distribution

**功能**：显示数据的分布情况，支持直方图、PDF 和 CDF。

**参数**：
- `-m`：显示模式
  - 默认：直方图
  - `pdf`：概率密度函数
  - `cdf`：累积密度函数

**示例**：
```bash
# 显示分布
dit xvg_show_distribution -f gyrate.xvg -c 1,2

# 显示 PDF
dit xvg_show_distribution -f gyrate.xvg -c 1,2 -m pdf -eg plotly

# 显示 CDF
dit xvg_show_distribution -f gyrate.xvg -c 1,2 -m cdf
```

---

### xvg_show_stack

**功能**：绘制堆积折线图，适用于二级结构含量变化等场景。

**示例**：
```bash
# 绘制二级结构含量堆积图
dit xvg_show_stack -f dssp_sc.xvg -c 2-7 -x "Time (ns)"
```

---

### xvg_show_scatter

**功能**：绘制散点图，支持两列或三列数据。

**说明**：
- 两列：X-Y 散点图
- 三列：X-Y 散点图，第三列用于颜色映射

**示例**：
```bash
# 两列散点图
dit xvg_show_scatter -f gyrate.xvg -c 1,2

# 三列散点图（用第三列着色）
dit xvg_show_scatter -f gyrate.xvg -c 1,2,0 -z "Time(ps)" -eg plotly
```

---

### xvg_box_compare

**功能**：以小提琴图和散点图的形式比较数据列。

**参数**：
- `-m withoutScatter`：不显示散点图

**示例**：
```bash
# 显示小提琴图和散点图
dit xvg_box_compare -f gyrate.xvg -c 1,2,3,4 -l Gyrate Gx Gy Gz -z "Time(ps)"

# 仅显示小提琴图
dit xvg_box_compare -f gyrate.xvg -c 1,2,3,4 -l Gyrate Gx Gy Gz -m withoutScatter

# 使用 plotly 引擎
dit xvg_box_compare -f gyrate.xvg -c 1,2,3,4 -l Gyrate Gx Gy Gz -eg plotly
```

---

### xvg_combine

**功能**：从多个 XVG 文件中读取数据并组合成一个新的 XVG 文件。

**示例**：
```bash
# 组合两个文件的数据
dit xvg_combine -f RMSD.xvg Gyrate.xvg -c 0,1 1 -l RMSD Gyrate -x "Time(ps)"

# 组合并输出到新文件
dit xvg_combine -f f1.xvg f2.xvg -c 1,2 2,3 -o res.xvg
```

---

### xvg_ave_bar

**功能**：计算多组数据的平均值和误差，并绘制柱状图。

**说明**：适用于比较多个平行模拟的结果。

**参数**：
- `-al`：X 轴标签
- `-csv`：导出数据到 CSV

**示例**：
```bash
# 比较三个配体体系的氢键数量（逗号分隔表示平行实验）
dit xvg_ave_bar -f bar_0_0.xvg,bar_0_1.xvg bar_1_0.xvg,bar_1_1.xvg \
  -c 1,2 -l MD_0 MD_1 -al Hbond Pair -csv hhh.csv -y Number
```

---

### xvg_rama

**功能**：将 Ramachandran 数据（phi 和 psi 二面角）绘制成拉式图。

**示例**：
```bash
# 绘制拉式图
dit xvg_rama -f rama.xvg

# 保存为图片
dit xvg_rama -f rama.xvg -ns -o rama.png
```

---

### xvg_energy_compute

**功能**：计算蛋白质和配体之间的能量。

---

## XPM 命令

### xpm_show

**功能**：可视化 XPM 矩阵文件。

**支持的绘图模式**（`-m` 参数）：
| 模式 | 说明 | 支持引擎 |
|------|------|----------|
| `imshow` | 快速图像显示（默认） | matplotlib, term |
| `pcolormesh` | 网格可视化 | matplotlib, term, plotly, gnuplot |
| `3d` | 3D 表面图 | matplotlib, term, plotly, gnuplot |
| `contour` | 等高线图 | matplotlib, term, plotly, gnuplot |

**特有参数**：
| 参数 | 说明 |
|------|------|
| `-xmin/-xmax/-ymin/-ymax` | 图像切割（像素索引） |
| `--x_numticks/--y_numticks/--z_numticks` | 刻度数量 |

**示例**：
```bash
# 基本显示
dit xpm_show -f DSSP.xpm

# 不显示图形，保存到文件
dit xpm_show -f DSSP.xpm -ns -o dssp.png

# 3D 模式
dit xpm_show -f FEL.xpm -m 3d -x PC1 -y PC2 -z Energy -t FEL --alpha 0.5

# 等高线模式
dit xpm_show -f FEL.xpm -m contour -cmap jet -zmin 0 -zmax 20

# 图像切割（显示部分区域）
dit xpm_show -f DSSP.xpm -xmin 1000 -xmax 2001 -ymin 50 -ymax 101

# 使用 plotly 引擎
dit xpm_show -f FEL.xpm -eg plotly -m 3d -cmap spectral

# 使用 gnuplot 引擎
dit xpm_show -f FEL.xpm -eg gnuplot -m 3d -ip cubic

# 终端内联显示
dit xpm_show -f FEL.xpm -eg term -m contour

# 输出自包含的交互式 HTML
dit xpm_show -f FEL.xpm -eg plotly -m 3d -o fel.html
```

---

### xpm2csv

**功能**：将 XPM 文件转换为 CSV 格式（x, y, v 三列）。

**示例**：
```bash
dit xpm2csv -f test.xpm -o test.csv
```

---

### xpm2dat

**功能**：将 XPM 文件转换为 M×N 的 DAT 格式。

**输出格式**：
- 第一行：X 轴标题、Y 轴标题、矩阵标题
- 第二行：X 轴数据
- 第三行：Y 轴数据（从下到上）
- 后续：M×N 数据矩阵

**示例**：
```bash
dit xpm2dat -f test.xpm -o test.dat
```

---

### xpm_diff

**功能**：计算两个相同尺寸 XPM 文件的差值。

**说明**：
- 仅适用于 Continuous 类型（如 DCCM、FEL）
- 不适用于 Discrete 类型（如 DSSP）

**示例**：
```bash
dit xpm_diff -f DCCM0.xpm DCCM1.xpm -o DCCM0-1.xpm
```

---

### xpm_merge

**功能**：将两个相同尺寸的 XPM 文件沿对角线一半一半拼接。

**示例**：
```bash
dit xpm_merge -f DCCM0.xpm DCCM1.xpm -o DCCM0-1.xpm
```

---

## NDX 命令

### ndx_add

**功能**：向 NDX 索引文件添加新的索引组。

**参数**：
- `-al`：组名（可多个）
- `-c`：原子索引（从1开始，GROMACS 约定）

**示例**：
```bash
# 添加单个组
dit ndx_add -f index.ndx -o test.ndx -al lig -c 1-10

# 添加多个组
dit ndx_add -al lig mol -c 1-10-3,11-21 21-42
```

---

### ndx_split

**功能**：将一个索引组均匀切分成多个组。

**参数**：
- `-al`：组名或组索引 + 切分数量

**示例**：
```bash
# 按组索引切分
dit ndx_split -f index.ndx -al 1 2

# 按组名切分
dit ndx_split -f index.ndx -al Protein 2

# 切分并输出到新文件
dit ndx_split -f index.ndx -al Protein 2 -o test.ndx
```

---

### ndx_show

**功能**：显示 NDX 文件中所有索引组的名称。

**示例**：
```bash
dit ndx_show -f test.ndx
```

---

## Amber 命令

### dat_show

**功能**：将 cpptraj `.dat` 文件的数值列绘制为曲线。

**说明**：
- 默认第 0 列为 X 列，其余数值列作为 Y 列。首列不是数值时（例如 hbond 平均表的 acceptor、donor 列），使用行号（从 1 开始）作为 X 值。
- `.dat` 的首列通常是帧序号而不是时间；可用 `-xs`/`-xp` 换算成时间轴，或让 cpptraj 直接写出时间。
- `dat_show` 会拒绝矩阵文件（请用 `dat_matrix`）、cpptraj `write noxcol` 写出的文件以及 `#F1 F2` 成对数据文件。`write invert` 写出的文件无法自动识别，不应作为普通序列可视化。
- `-smv` 可显示滑动平均及置信区间。`--csv` 导出长表，列为 `legend,x,y`；`-smv CI` 时为 `legend,x,mvave,high,low`，`-smv origin` 时为 `legend,x,mvave,origin`。

**参数**：
| 参数 | 说明 |
|------|------|
| `-f INPUT [INPUT ...]` | 输入 dat 文件（一个或多个） |
| `-c COLUMNS [COLUMNS ...]` | 每个输入文件要显示的列索引组，列索引从 0 开始；第 0 列（X 列）不可选。不指定时选择所有数值 Y 列 |
| `-l LEGENDS [LEGENDS ...]` | 图例，数量应与选中列数一致 |
| `-o OUTPUT` | 保存图片的文件名 |
| `-ns` | 不显示图形 |
| `-x/-y/-t` | X 轴标签、Y 轴标签、标题 |
| `-eg {matplotlib,term,plotly,gnuplot,plotext}` | 绘图引擎，默认 matplotlib |
| `-b/-e/-dt` | 起始行、结束行、步长 |
| `-smv [{,CI,origin}]` | 滑动平均；`CI` 显示置信区间，`origin` 以原始数据为背景 |
| `-ws WINDOWSIZE` | 滑动平均窗口大小，默认 50 |
| `-cf CONFIDENCE` | 置信区间可信度，默认 0.95 |
| `-xs/-ys/-xp/-yp` | X/Y 数据缩放与偏移 |
| `-xmin/-xmax/-ymin/-ymax` | 画布范围 |
| `--alpha ALPHA` | 原始数据或置信区间的透明度，默认 0.4 |
| `--legend_location {inside,outside}` | 图例位置 |
| `--legend_ncol LEGEND_NCOL` | 图例列数 |
| `--x_precision/--y_precision` | 刻度标签精度 |
| `--x_numticks/--y_numticks` | 刻度数量 |
| `--csv CSV` | 导出长格式 CSV 的文件名 |

**示例**：
```bash
# 基本显示
dit dat_show -f rmsd.dat

# 首列是帧序号，换算成时间
dit dat_show -f rmsd.dat -xs 0.001 -x "Time(ns)"

# 选择列并保存图片
dit dat_show -f dist.dat -c 1,2 -ns -o dist.png

# hbond 平均表：首列非数值，使用行号作为 X
dit dat_show -f hbavg.dat -c 3

# 多个文件，每个文件选不同的列
dit dat_show -f rmsd.dat dist.dat -c 1 1 -l RMSD Dist

# 滑动平均与置信区间
dit dat_show -f rmsd.dat -c 1 -smv CI -ws 50 -cf 0.90

# 导出长格式 CSV
dit dat_show -f rmsd.dat --csv rmsd.csv
```

---

### dat_matrix

**功能**：将 cpptraj `.dat` 矩阵（稠密或长格式）显示为热图。

**说明**：
- 稠密矩阵通过行标签列之后的数值表头识别；长格式矩阵通过三列 `(i, j, value)` 或类似 `#Res Res value` 的表头识别。数值通过各引擎的 colormap 映射为颜色。
- matplotlib 默认 `imshow`，也支持 `pcolormesh`、`3d`、`contour`；term 支持与 matplotlib 相同的四种模式；plotly 默认 `pcolormesh`，也支持 `3d`、`contour`；gnuplot 默认 `imshow`，也支持 `3d`、`contour`。
- `imshow` 是 matplotlib 和 term 的默认模式，不通过 `-m` 指定；CLI 不接受显式的 `-m imshow`。plotext 引擎不支持此命令。
- `-xmin/-xmax/-ymin/-ymax` 按矩阵的像素索引裁剪，`-ip` 可插值。
- `--csv` 导出 `x,y,z` 长格式 CSV。

**参数**：
| 参数 | 说明 |
|------|------|
| `-f INPUT` | 输入 dat 矩阵文件 |
| `-o OUTPUT` | 保存图片的文件名 |
| `-ns` | 不显示图形；对 gnuplot 会生成输入脚本 |
| `-x/-y/-z/-t` | X 轴标签、Y 轴标签、Z（颜色）标签、标题 |
| `-xs/-ys/-zs` | X/Y/Z 数据缩放 |
| `-xp/-yp/-zp` | X/Y/Z 数据偏移 |
| `-xmin/-xmax/-ymin/-ymax` | 矩阵的像素索引裁剪范围 |
| `-zmin/-zmax` | 颜色条的最小值和最大值 |
| `-m MODE` | 显示模式：`pcolormesh`、`3d`、`contour`；不指定时使用 `imshow` |
| `-eg {matplotlib,term,plotly,gnuplot}` | 绘图引擎，默认 matplotlib；不支持 plotext |
| `-cmap COLORMAP` | 颜色映射 |
| `-ip INTERPOLATION` | 插值方法：`linear`、`cubic`、`quintic`（matplotlib 的 imshow 模式除外） |
| `-ipf INTERPOLATION_FOLD` | 插值倍数 |
| `--alpha ALPHA` | 图形透明度 |
| `--x_precision/--y_precision/--z_precision` | 刻度标签精度 |
| `--legend_location`/`--legend_ncol` | 图例位置与列数 |
| `--colorbar_location` | 颜色条位置（matplotlib）：`left`、`top`、`bottom`、`right` |
| `--x_numticks/--y_numticks/--z_numticks` | 刻度数量 |
| `--csv CSV` | 导出 `x,y,z` 长格式 CSV |

**示例**：
```bash
# 基本显示
dit dat_matrix -f matrix.dat

# 保存为图片
dit dat_matrix -f matrix.dat -ns -o matrix.png

# 指定 colormap
dit dat_matrix -f uumatrix.dat -cmap jet

# pcolormesh 模式
dit dat_matrix -f rmsd.dat -m pcolormesh -cmap solar

# 3D 模式
dit dat_matrix -f rmsd.dat -m 3d -x Frame -y Frame -z RMSD

# 终端内联显示
dit dat_matrix -f matrix.dat -eg term -cmap jet

# 导出矩阵为长格式 CSV
dit dat_matrix -f matrix.dat --csv matrix.csv
```

---

### agr_show

**功能**：将 Grace `.agr`（或 `.xmgr`）文件的数据集绘制为曲线。

**说明**：
- Grace 文件可由 cpptraj（如 `multicurve`）生成，一个文件可包含多个数据集，每个数据集对应一条线。
- 数据集索引从 1 开始，例如 `-c 1,3` 选择第 1 和第 3 个数据集。
- `-smv` 可显示滑动平均及置信区间。`--csv` 导出长表，列为 `legend,x,y`；若选中的数据集带 y 误差，则追加 `yerror` 列（表头为 `legend,x,y,yerror`），没有 y 误差的数据集该单元格为空。`-smv CI` 与 `-smv origin` 的列与 `dat_show` 相同。

**参数**：
| 参数 | 说明 |
|------|------|
| `-f INPUT [INPUT ...]` | 输入 agr/xmgr 文件（一个或多个） |
| `-c COLUMNS [COLUMNS ...]` | 每个输入文件要显示的数据集索引组，索引从 1 开始；不指定时选择所有数据集 |
| `-l LEGENDS [LEGENDS ...]` | 图例，数量应与选中数据集数一致 |
| `-o OUTPUT` | 保存图片的文件名 |
| `-ns` | 不显示图形 |
| `-x/-y/-t` | X 轴标签、Y 轴标签、标题 |
| `-eg {matplotlib,term,plotly,gnuplot,plotext}` | 绘图引擎，默认 matplotlib |
| `-b/-e/-dt` | 起始行、结束行、步长 |
| `-smv [{,CI,origin}]` | 滑动平均；`CI` 显示置信区间，`origin` 以原始数据为背景 |
| `-ws WINDOWSIZE` | 滑动平均窗口大小，默认 50 |
| `-cf CONFIDENCE` | 置信区间可信度，默认 0.95 |
| `-xs/-ys/-xp/-yp` | X/Y 数据缩放与偏移 |
| `-xmin/-xmax/-ymin/-ymax` | 画布范围 |
| `--alpha ALPHA` | 原始数据或置信区间的透明度，默认 0.4 |
| `--legend_location {inside,outside}` | 图例位置 |
| `--legend_ncol LEGEND_NCOL` | 图例列数 |
| `--x_precision/--y_precision` | 刻度标签精度 |
| `--x_numticks/--y_numticks` | 刻度数量 |
| `--csv CSV` | 导出长格式 CSV 的文件名 |

**示例**：
```bash
# 显示全部数据集
dit agr_show -f ac.agr

# 选择数据集并保存图片
dit agr_show -f ac.agr -c 1,3 -ns -o ac.png

# 设置轴标签和标题
dit agr_show -f ac.agr -x Frame -y ACF -t Autocorrelation

# 比较两个文件
dit agr_show -f ac.agr ac2.agr -c 1 1 -l ACF1 ACF2

# 滑动平均与置信区间
dit agr_show -f ac.agr -c 1 -smv CI -ws 10 -cf 0.90

# 导出长格式 CSV
dit agr_show -f ac.agr --csv ac.csv
```

---

## 其他命令

### mdp_gen

**功能**：生成 GROMACS MDP 文件模板。

**说明**：生成的模板不一定适合您的体系，请根据实际情况调整参数。

**示例**：
```bash
# 生成默认模板
dit mdp_gen

# 生成指定文件名的模板
dit mdp_gen -o nvt.mdp
```

---

### show_style

**功能**：显示或生成不同绘图引擎的格式控制文件。

**说明**：生成的样式文件放在工作目录会自动被 DIT 加载。

**示例**：
```bash
# 显示默认 matplotlib 样式
dit show_style

# 显示 plotly 样式
dit show_style -eg plotly

# 显示 gnuplot 样式
dit show_style -eg gnuplot

# 生成样式文件
dit show_style -eg plotly -o DIT_plotly.json
```

---

### find_center

**功能**：寻找 GRO 文件中原子组的几何中心。

**参数**：
- `-m AllAtoms`：在所有原子中寻找指定原子组的几何中心

**示例**：
```bash
# 计算所有原子的几何中心
dit find_center -f test.gro

# 使用索引文件
dit find_center -f test.gro index.ndx

# 在所有原子中寻找指定组的几何中心
dit find_center -f test.gro index.ndx -m AllAtoms
```

---

### dccm_ascii

**功能**：将 GROMACS `covar` 命令的 ASCII 格式协方差矩阵转换为动态互相关矩阵（DCCM）XPM 文件。

**示例**：
```bash
dit dccm_ascii -f covar.dat -o dccm.xpm
```

---

### dssp

**功能**：处理 GROMACS 2023 的 `dssp` 命令生成的 DAT 文件，转换为 DSSP XPM 和 sc.xvg 文件。

**说明**：将 GROMACS 2023 格式转换为旧版本格式。

**参数**：
- `-c`：残基索引（用于时间序列生成）
- `-b/-e/-dt`：时间序列参数

**示例**：
```bash
# 基本转换
dit dssp -f dssp.dat -o dssp.xpm

# 生成时间序列
dit dssp -f dssp.dat -c 1-42,1-42,1-42 -b 1000 -e 2001 -dt 10 -x "Time (ps)"
```

---

## Web 工作台

### web

**功能**：在本机启动 DuIvyTools Web 工作台。

**说明**：
- `web` 是 CLI 的特殊入口，不在 `DIT().cmds` 命令列表中，参数也独立于其他命令。
- Web 依赖（`fastapi`、`uvicorn`、`jinja2`、`httpx`、`python-multipart`）已包含在基础安装中，不需要 `[viz]` extra。
- 默认绑定 `127.0.0.1:8888`；端口被占用时向上尝试 10 个端口。绑定到回环地址时会自动打开浏览器，`--no-browser` 可关闭。
- Web 端可浏览本地路径或拖拽上传文件，按命令表单填写参数并运行，查看一次运行生成的所有图片，并在绘图前编辑 matplotlib 样式。绘图引擎只提供 `matplotlib` 和 `plotly`。
- `--root` 只限制文件浏览器，手输或粘贴的绝对路径不受限制。绑定到非回环地址时必须提供 `--token`。
- 运行目录默认是 `<当前目录>/DIT_web_run`，启动时清空、退出时删除；可用 `--runs` 指定其他根目录。

**参数**：
| 参数 | 说明 |
|------|------|
| `--host HOST` | 监听地址，默认 `127.0.0.1` |
| `--port PORT` | 监听端口，默认 `8888`；被占用时向上尝试 10 个端口 |
| `--root DIR` | 只允许文件浏览器访问 DIR（默认整个文件系统） |
| `--runs DIR` | 运行目录根，默认 `<当前目录>/DIT_web_run` |
| `--token TOKEN` | 访问令牌；非回环地址必填 |
| `--no-browser` | 不自动打开浏览器 |

**示例**：
```bash
# 启动并自动打开浏览器
dit web

# 不自动打开浏览器
dit web --no-browser

# 指定端口
dit web --port 9000

# 限制文件浏览器范围
dit web --root ~/md_runs --no-browser

# 绑定非回环地址（必须提供 token）
dit web --host 0.0.0.0 --token mytoken
```

---

## 常用 Colormap 参考

| 名称 | 适用场景 |
|------|----------|
| `coolwarm` | 对称数据（DCCM） |
| `jet` / `jet_r` `Blues_r` | 自由能景观 |
| `viridis` / `plasma` | 连续数据 |
| `Blues` / `Reds` / `Greys` | 单色调 |
| `tab10` | 离散数据 |

输入错误的 colormap 名称会显示所有可用选项。
