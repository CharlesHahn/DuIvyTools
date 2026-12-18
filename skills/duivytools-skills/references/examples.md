# DuIvyTools 使用示例

本文件的命令都按 DuIvyTools v0.8.x 的 CLI 核对过。能对应仓库 fixture 的示例直接用 `Tests/fixtures/` 路径；其余用 `a.xvg` 等占位名。换成自己的文件时保持同样的列/组结构。

> 先读 `dit <command> -h`，再看本文件。示例里的列号是 DIT 的 0-based 列号；`-b` 是行号，不是时间。

## 目录

- [开始之前：先看文件头和列](#开始之前先看文件头和列)
- [场景 1：多文件选列比较并保存 PNG](#场景-1多文件选列比较并保存-png)
- [场景 2：看全部列 vs 只看指定列](#场景-2看全部列-vs-只看指定列)
- [场景 3：单文件多列叠加](#场景-3单文件多列叠加)
- [场景 4：单位换算与时间轴](#场景-4单位换算与时间轴)
- [场景 5：只统计平衡阶段](#场景-5只统计平衡阶段)
- [场景 6：能量比较与结合能](#场景-6能量比较与结合能)
- [场景 7：平行实验分组柱状图](#场景-7平行实验分组柱状图)
- [场景 8：氢键分析](#场景-8氢键分析)
- [场景 9：GROMACS 2023 DSSP](#场景-9gromacs-2023-dssp)
- [场景 10：DCCM、FEL 与 XPM](#场景-10dccmfel-与-xpm)
- [场景 11：cpptraj 矩阵热图](#场景-11cpptraj-矩阵热图)
- [场景 12：Grace 数据集](#场景-12grace-数据集)
- [场景 13：Ramachandran 图](#场景-13ramachandran-图)
- [场景 14：几何中心（交互命令）](#场景-14几何中心交互命令)
- [场景 15：批处理](#场景-15批处理)
- [场景 16：引擎与输出选择](#场景-16引擎与输出选择)
- [常见错误对照](#常见错误对照)
- [运行后验证](#运行后验证)

---

## 开始之前：先看文件头和列

```bash
# 看列数、表头、单位
head -30 rmsd.xvg
head -5 rmsd.dat
```

判断 `.dat` 的类型：

- 第一行是 `#Frame` + 一列/多列数值 → 序列/表格，用 `dat_show`。
- 行标签后是数值表头，或三列 `(i, j, value)` / `#Res Res value` → 矩阵，用 `dat_matrix`。
- 大块协方差数值 → `dccm_ascii`。
- 每行是 DSSP 符号串 → `dssp`。

判断列号：

- DIT 的列号从 0 开始；`-c 1` 是第二个文件列（通常是第一个数据列）。
- 用户说“第 1 列”时，先确认他指的是 X 列（0）还是第一个数据列（1）。把这句话复述给用户，比猜更便宜。

---

## 场景 1：多文件选列比较并保存 PNG

**目标**：比较两条 RMSD 曲线的同一数据列，只画第 1 列，保存 PNG。

**正确写法**：

```bash
dit xvg_compare \
  -f Tests/fixtures/xvg/rmsd.xvg Tests/fixtures/xvg/rmsd.xvg \
  -c 1 1 \
  -l MD1 MD2 \
  -x "Time (ps)" -y "RMSD (nm)" \
  -ns -o rmsd_compare.png
```

要点：

- 多文件必须用 `xvg_compare`；`-c` 的组数等于文件数。
- `-c 1 1` 表示每个文件各选第 1 列。
- `-ns -o` 是自动化保存静态图的标准组合。
- 如果两个文件的实际列不同，把各自的列号写进对应的组：`-c 1 2`。
- 如果只是用同一 fixture 演示两文件，传两次即可；真实数据换成三个或更多文件时，继续加 `-c 1`。

**为什么不能用 `xvg_show`**：

- `xvg_show` 没有列选择；它会把每个文件的所有数值列都画出来。
- 给它传列选择 flag（如 `-c`）会在派发前被拒绝并 exit 2，并提示改用 `xvg_compare`。
- 多文件时 `xvg_show` 还会每个文件单独出一张图，不是叠加。

**验证**：

```bash
ls -l rmsd_compare.png
# 如果提示 "already in current directory, save to ..."，用改名后的文件
```

---

## 场景 2：看全部列 vs 只看指定列

**目标 A**：先快速看一个 XVG 的全部数值列。

```bash
dit xvg_show -f Tests/fixtures/xvg/gyrate.xvg -ns -o gyrate_all.png
```

**目标 B**：只看第 1、2、3、4 列，并叠加。

```bash
dit xvg_compare -f Tests/fixtures/xvg/gyrate.xvg -c 1,2,3,4 \
  -l Rg RgX RgY RgZ \
  -x "Time (ps)" -y "Rg (nm)" \
  -ns -o gyrate_selected.png
```

边界：

- 要“全部列” → `xvg_show`。
- 要“指定列” → `xvg_compare`，即使只有一个文件。
- 要“多文件叠加” → `xvg_compare`。
- 不要给 `xvg_show` 传 `-c`；它没有列选择，传了会被拒绝并 exit 2。

---

## 场景 3：单文件多列叠加

**目标**：把一个 gyrate 文件的四个分量画在同一张图。

```bash
dit xvg_compare -f Tests/fixtures/xvg/gyrate.xvg -c 1,2,3,4 \
  -l Rg RgX RgY RgZ \
  -x "Time (ps)" -y "Rg (nm)" \
  -t "Radius of Gyration" \
  -ns -o gyrate.png
```

如果每一列来自不同文件：

```bash
dit xvg_compare -f a.xvg b.xvg c.xvg -c 1 1 1 -l A B C -ns -o compare.png
```

**常见错误**：多文件只写一组 `-c 1,2`。DIT 会提示 `columns must contain 2 list`；改成 `-c 1 2` 或按文件分组。

---

## 场景 4：单位换算与时间轴

### XVG 时间 ps → ns

```bash
dit xvg_show -f Tests/fixtures/xvg/rmsd.xvg \
  -xs 0.001 -x "Time (ns)" \
  -ns -o rmsd_ns.png
```

- `-xs 0.001` 只把 X 数据乘以 0.001。
- 必须同时把 `-x` 改成 `Time (ns)`；DIT 不会自动改标签。
- 不要用 `-b` 表示时间；`-b` 是行号。

### cpptraj `.dat` 的帧号 → 时间

`Tests/fixtures/amber/cpptraj/standard_1d.dat` 的第 0 列是 `#Frame`，不是时间。如果每帧 1 ps，要换成 ns：

```bash
dit dat_show -f Tests/fixtures/amber/cpptraj/standard_1d.dat \
  -xs 0.001 -x "Time (ns)" \
  -ns -o rmsd_time.png
```

解释给用户时要写清：

- 第 0 列是 X 列，当前是帧号；`dat_show` 不会把它当 Y 画。
- `-xs` 是乘在 X 上的因子；如果帧间隔不是 1 ps，因子要按实际间隔算。
- 如果时间不从 0 开始，再加 `-xp <偏移>`，并同步标签。
- `dat_show` 的 `-c` 不能选第 0 列；`-c 1` 才是第一个数据列。

### 能量单位 kJ/mol → kcal/mol

```bash
# 只画第 1 列并换算（用 xvg_compare 选列）
dit xvg_compare -f energy.xvg -c 1   -ys 0.239 -y "Energy (kcal/mol)" -ns -o energy_kcal.png

# 画全部数值列并换算（xvg_show 没有列选择）
dit xvg_show -f energy.xvg   -ys 0.239 -y "Energy (kcal/mol)" -ns -o energy_all_kcal.png
```

- `-ys 0.239` 只乘 Y 数据；X 不变。
- 必须同时改 `-y` 标签；DIT 不会自动改。
- 只想画一列时用 `xvg_compare -c`；不要给 `xvg_show` 加列选择 flag（会被拒绝并 exit 2）。

---

## 场景 5：只统计平衡阶段

**目标**：模拟共 4001 行，前 1000 行是平衡阶段，统计后 3001 行。

```bash
dit xvg_ave -f Tests/fixtures/xvg/rmsd.xvg -b 1000
```

- `-b 1000` 从第 1000 行开始（0-based）。
- `-e` 不含；`-b 1000 -e 2001` 是 1000..2000。
- `xvg_ave` 会统计所有列，包括第 0 列；读表时找对应行。

不要写 `-b 20` 表示 20 ns。先确认每行时间间隔，再换算成行号。

---

## 场景 6：能量比较与结合能

### 比较两条能量曲线

先看表头确认列号，再选列：

```bash
dit xvg_compare -f Tests/fixtures/xvg/prolig_energy.xvg -c 1,3 \
  -l "LJ(SR)" "Coulomb(SR)" \
  -x "Time (ps)" -y "Energy (kJ/mol)" \
  -smv -ws 100 \
  -ns -o energy.png
```

### 计算结合能

输入必须是三个 5 列文件，顺序 prolig、pro、lig：

```bash
dit xvg_energy_compute \
  -f Tests/fixtures/xvg/prolig_energy.xvg \
     Tests/fixtures/xvg/pro_energy.xvg \
     Tests/fixtures/xvg/lig_energy.xvg \
  -o binding.xvg
```

输出是 10 列 XVG；先看表头再选列画图：

```bash
head -30 binding.xvg
dit xvg_show -f binding.xvg -ns -o binding.png
```

注意：`xvg_energy_compute` 不画图；`xvg_show` 会画输出文件的全部数值列。

---

## 场景 7：平行实验分组柱状图

**目标**：两组体系，每组两个重复，比较氢键数量的均值 ± 标准误。

**正确分组**：

```bash
dit xvg_ave_bar \
  -f "Tests/fixtures/xvg/bar_0_0.xvg,Tests/fixtures/xvg/bar_0_1.xvg" \
     "Tests/fixtures/xvg/bar_1_0.xvg,Tests/fixtures/xvg/bar_1_1.xvg" \
  -c 1 \
  -l MD0 MD1 \
  -al Hbond \
  -x System -y Number \
  -ns -o bars.png
```

要点：

- 每个 `-f` 参数是一组；组内文件用逗号连接；整组含目录时用引号。
- `-c 1` 只给一组列号，作用于所有文件。
- `-l` 每组一个图例：`MD0 MD1`。
- `-al` 每个选中列一个 X 刻度标签；这里只有一列，所以一个 `Hbond`。
- `-x` 是 X 轴标题，`-y` 是 Y 轴标题。

**错误写法**（不要用）：

```bash
# 错误 1：三个 -c 组会被当成三个列组，只有第一组生效
dit xvg_ave_bar -f a.xvg b.xvg c.xvg -c 1 1 1 -l A B C

# 错误 2：空格分开的文件被当成三个组，而不是一组重复
dit xvg_ave_bar -f a_0.xvg a_1.xvg a_2.xvg -c 1 -l A
```

正确做法是把重复放同一组：`-f "a_0.xvg,a_1.xvg,a_2.xvg"`。

---

## 场景 8：氢键分析

```bash
# 看全部数值列
dit xvg_show -f hbonds.xvg -x "Time (ps)" -y "Number of H-bonds" -ns -o hbonds.png

# 统计稳定阶段
dit xvg_ave -f hbonds.xvg -b 3000

# 分布
dit xvg_show_distribution -f hbonds.xvg -c 1 -x "Number of H-bonds" -ns -o hbonds_dist.png

# 两组比较
dit xvg_compare -f wt_hbonds.xvg mutant_hbonds.xvg -c 1 1 \
  -l "Wild-Type" "Mutant" -ns -o hbond_compare.png
```

注意：`xvg_show_distribution` 的 `-c` 是列选择，不是 bin 数；bin 数用 `-al`。

---

## 场景 9：GROMACS 2023 DSSP

GROMACS 2023+ 的 `gmx dssp` 输出符号矩阵，先用 `dssp` 转成 XPM/XVG：

```bash
dit dssp -f Tests/fixtures/dssp/2023dssp.dat -o dssp.xpm
```

会生成：

- `dssp.xpm`
- `dssp_sc.xvg`
- `dssp_residue.xvg`

然后：

```bash
# 二级结构矩阵
dit xpm_show -f dssp.xpm -x "Time (ps)" -y "Residue" -ns -o dssp.png

# 含量堆积图
dit xvg_show_stack -f dssp_sc.xvg -c 2-7 -x "Time (ps)" -y "Residues" -ns -o dssp_sc.png
```

要点：

- 默认不给 `-c` 时，y 轴残基编号自动 1..N。
- 要自定义残基编号时，`-c` 的数量必须等于矩阵行数；范围左闭右开。932 个残基要 `1-933`。
- `-o` 只控制 base 名（去掉扩展名，保留文件名中的点：`-o sub.run.xpm` 生成 `sub.run.xpm`、`sub.run_sc.xvg`、`sub.run_residue.xvg`）；三个输出都要检查。
- `dssp` 是转换，不是绘图；不要再传 `-eg`。

比较两个 DSSP 矩阵时，不要用 `xpm_diff` 做“差值图”；DSSP 是离散状态，索引相减没有物理意义。可以并排看两个矩阵，或用 `xvg_show_stack` 看含量变化。

---

## 场景 10：DCCM、FEL 与 XPM

```bash
# DCCM：对称数据，固定颜色范围
dit xpm_show -f Tests/fixtures/xpm/dccm.xpm \
  -cmap coolwarm -zmin -1 -zmax 1 \
  -x "Residue" -y "Residue" \
  -ns -o dccm.png

# 等高线
dit xpm_show -f Tests/fixtures/xpm/dccm.xpm -m contour \
  -cmap coolwarm -zmin -1 -zmax 1 -ns -o dccm_contour.png

# 3D
dit xpm_show -f Tests/fixtures/xpm/gibbs.xpm -m 3d \
  -x PC1 -y PC2 -z "Energy (kJ/mol)" \
  -cmap jet_r -ns -o fel_3d.png
```

要点：

- 不写 `-m` 就是 imshow；`-m imshow` 不是合法值，会被 argparse 拒绝（exit 2）。
- `-xmin/-xmax/-ymin/-ymax` 是矩阵像素索引，不是残基号。
- 连续矩阵用 `-cmap`；离散矩阵（DSSP）优先保留原始颜色。
- 两个连续矩阵做差：

```bash
dit xpm_diff -f holo_dccm.xpm apo_dccm.xpm -o dccm_diff.xpm
dit xpm_show -f dccm_diff.xpm -cmap coolwarm -zmin -2 -zmax 2 -ns -o dccm_diff.png
```

---

## 场景 11：cpptraj 矩阵热图

`Tests/fixtures/amber/cpptraj/matrix_2d.dat` 是稠密方阵，`matrix_long.dat` 是 `(i, j, value)` 长格式：

```bash
# 稠密矩阵，默认 imshow
dit dat_matrix -f Tests/fixtures/amber/cpptraj/matrix_2d.dat \
  -cmap jet -ns -o matrix.png

# 长格式矩阵，contour
dit dat_matrix -f Tests/fixtures/amber/cpptraj/matrix_long.dat \
  -m contour -cmap jet -ns -o matrix_long.png

# 导出长格式 CSV
dit dat_matrix -f Tests/fixtures/amber/cpptraj/matrix_2d.dat --csv matrix.csv
```

要点：

- `dat_matrix` 只接受一个输入文件。
- 不要用 `dat_show` 画矩阵；它会报 `is a matrix; use dat_matrix`。
- 反过来，非矩阵用 `dat_matrix` 会报 `is not a matrix; use dat_show`。
- `-m imshow` 不是合法值（invalid choice，exit 2）；省略 `-m`。
- `dat_matrix` 不支持 plotext。

---

## 场景 12：Grace 数据集

```bash
# 看全部数据集
dit agr_show -f Tests/fixtures/amber/cpptraj/grace_multi.agr -ns -o acf_all.png

# 选第 1、3 个数据集（1-based）
dit agr_show -f Tests/fixtures/amber/cpptraj/grace_multi.agr -c 1,3 \
  -l ACF1 ACF3 -ns -o acf.png

# 多文件比较
dit agr_show -f Tests/fixtures/amber/cpptraj/grace_multi.agr \
  Tests/fixtures/amber/cpptraj/grace_single.agr \
  -c 1 1 -l ACF1 ACF2 -ns -o acf_compare.png
```

注意：`agr_show` 的数据集索引从 1 开始，`-c 0` 非法；这和 XVG 的列索引不同。

---

## 场景 13：Ramachandran 图

```bash
dit xvg_rama -f Tests/fixtures/xvg/rama.xvg -ns -o rama.png
```

- 输入是 `gmx rama` 生成的 phi/psi XVG。
- 只支持 matplotlib、term、plotly；gnuplot/plotext 会报错。
- 不要用 `xvg_show` 代替；它不会做正常/异常区统计。

---

## 场景 14：几何中心（交互命令）

```bash
# 只用 gro：所有原子的几何中心
dit find_center -f Tests/fixtures/gro/test.gro
```

带索引文件时，命令会打印组列表并从 stdin 读取选择：

```bash
printf 'Protein\n' | dit find_center -f complex.gro ligand.ndx
```

- 组编号是 0-based（`ndx_show` 打印的编号可直接用），也可以输入组名。
- 不喂 stdin 会一直等待；自动化里必须用管道。
- `-m AllAtoms` 只改变“最近原子”的搜索范围，不改变几何中心的原子组；仍然要先选组。
- 当前 CLI 只读 `.gro`，不读 `.pdb`。

---

## 场景 15：批处理

**Bash**：

```bash
for file in md*_rmsd.xvg; do
  out="${file%.xvg}.png"
  dit xvg_show -f "$file" -x "Time (ps)" -y "RMSD (nm)" -ns -o "$out"
done
```

**PowerShell**：

```powershell
Get-ChildItem md*_rmsd.xvg | ForEach-Object {
  $out = $_.BaseName + ".png"
  dit xvg_show -f $_.FullName -x "Time (ps)" -y "RMSD (nm)" -ns -o $out
}
```

批量时注意：

- 每次只给一个 `-o`；`xvg_show` 多文件会出多张图，共用 `-o` 会被改名。
- 输出已存在时 DIT 不覆盖；脚本要接受时间戳改名，或先让用户清理。
- 检查每个文件的退出码和 stderr：命令级运行期错误（`Error ->`）退出码为 1；用法/参数错误为 2（可能输出 `Error -> ...` 或 argparse `error: ...`）。

---

## 场景 16：引擎与输出选择

### 终端内联（term）

```bash
dit xvg_show -f Tests/fixtures/xvg/rmsd.xvg -eg term
```

- 不要加 `-ns`，否则不显示。
- 终端需支持 Kitty graphics、iTerm2 OSC 1337 或 Sixel；不支持会报错，没有 ANSI 回退。
- 自动化会话不要用 term；用 `-ns -o` 存文件。

### 自包含交互 HTML（plotly）

```bash
dit xvg_show -f Tests/fixtures/xvg/rmsd.xvg -eg plotly -ns -o rmsd.html
```

- plotly 只写 `.html`；`-o rmsd.png` 会报错。
- `-ns` 阻止自动打开浏览器；HTML 内嵌 plotly.js，可离线分享。
- 要交互图但不想记参数，用 `dit web`；Web 只提供 matplotlib 和 plotly。

### Web 工作台

```bash
dit web --no-browser
```

- 适合浏览/上传文件、表单运行、看一次运行的所有图片。
- 没有 term/gnuplot/plotext；需要这些引擎回 CLI。
- 非回环地址必须给 `--token`。

### gnuplot

```bash
dit xvg_show -f Tests/fixtures/xvg/rmsd.xvg -eg gnuplot -o rmsd.png
```

- 需要系统安装 `gnuplot`。
- 加 `-ns` 只会生成 gnuplot 脚本，不会生成图片；要图片就不要加 `-ns`。

### plotext

```bash
dit xvg_show -f Tests/fixtures/xvg/rmsd.xvg -eg plotext
```

- 终端字符画，适合快速预览。
- 不能保存文件；`-o` 会提示无法保存。
- 不支持置信区间、箱线图、`dat_matrix`；`xpm_show` 只适合小矩阵。

---

## 常见错误对照

| 错误意图 | 错误写法 | 正确写法 |
|----------|----------|----------|
| 只看某几列 | 给 `xvg_show` 传列选择 flag（会被拒绝并 exit 2） | `dit xvg_compare -f a.xvg -c 1,3` |
| 多文件叠加 | `dit xvg_show -f a.xvg b.xvg`（每文件一张图） | `dit xvg_compare -f a.xvg b.xvg -c 1 1` |
| 画矩阵 | `dit dat_show -f matrix.dat` | `dit dat_matrix -f matrix.dat` |
| 画序列 | `dit dat_matrix -f series.dat` | `dit dat_show -f series.dat` |
| 指定 imshow | `-m imshow`（invalid choice，exit 2） | 不写 `-m` |
| plotly 存 PNG | `-eg plotly -o fig.png` | `-eg plotly -o fig.html` |
| gnuplot 出图 | `-eg gnuplot -ns -o fig.png` | 去掉 `-ns` |
| plotext 存文件 | `-eg plotext -o fig.png` | 换 matplotlib/plotly/term |
| 用时间裁剪 | `-b 20000` 表示 20 ns | 先按时间步换算行号；只改单位用 `-xs`，它不裁剪 |
| 换单位 | 只写 `-xs 0.001` | 同时写 `-x "Time (ns)"` |
| 选 AGR 第一个数据集 | `-c 0` | `-c 1` |
| 选 DAT 第 0 列 | `-c 0` | 第 0 列是 X，不可选；选 `-c 1` |
| 用 NDX 组 1 | `-al 1 2` 以为是第一组 | 组编号 0-based；第一组是 `0` |
| 用旧命令 | `dito` 或其它不在清单里的名字 | 运行 `dit` 看当前命令清单 |
| 用 PDB 找中心 | `dit find_center -f a.pdb` | 先转 `.gro` |
| 校验 mdp | `dit mdp_gen -f a.mdp` | `mdp_gen` 只生成模板，不读输入 |

---

## 运行后验证

```bash
# 1. 看退出码（0 成功；1 命令级运行期错误；2 用法/参数错误）
dit xvg_compare -f a.xvg b.xvg -c 1 1 -ns -o compare.png
echo "exit=$?"

# 2. 看 stderr
#    命令级错误：Error -> ... / CRITICAL -> ...（退出码 1）
#    用法/参数错误：does not accept / invalid choice / unrecognized arguments / Error -> ...（退出码 2）

# 3. 看输出是否真的生成、是否被改名
ls -l compare.png compare_*.png 2>/dev/null
```

DIT 的退出码约定：

- 退出码 0 + 没有 `Error ->` / `CRITICAL ->` = 成功。
- 退出码 1 + stderr 有 `Error ->` / `CRITICAL ->` = 命令级运行期失败（例如文件不存在、列越界、引擎不支持、矩阵/序列用错命令），按错误提示修正后重跑。
- 退出码 2 = 用法/参数错误，stderr 可能是 `Error -> ...`（派发前拒绝或 `Parameters` 校验，例如给 `xvg_show` 传 `-c` 或 `-c1`、未知命令、`-c abc`、`--x_precision -1`、非绘图命令传 `-eg`）或 argparse 的 `error: ...`（例如 `-m imshow` 的 `invalid choice`、未知选项、长选项缩写），重读 `dit <command> -h`。
- 退出码 0 + stderr 有 `only the first ... used` / `ignored` / `failed to pair ...` = 输入或参数被部分忽略，修正后重跑（这些仍是警告，不改变退出码）。
- 退出码 0 + 没报错 + 输出文件不存在 = 检查 `-ns`/`-o`/引擎组合（例如 plotext 不能存文件、plotly 只写 HTML、gnuplot `-ns` 只写脚本）。

如果结果和请求不符，先检查 flag 是否在该命令的 help 里；不属于该命令的 flag（含粘连短写法，以及非绘图命令的 `-eg`）会在派发前被拒绝并 exit 2。命令成功但结果不符时，检查列号、行号与单位语义，不要靠“再试一次”猜。
