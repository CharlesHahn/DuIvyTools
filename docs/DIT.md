# DuIvyTools v0.8.0

![](static/cover.png)


同学们好，欢迎阅读DuIvyTools的文档。DuIvyTools是一个基于命令行的MD分析工具，可以对MD结果文件（GROMACS的`.xvg`/`.xpm`、cpptraj的`.dat`、Grace的`.agr`）进行快速的可视化和分析。


## v0.8.0 更新

相较于v0.7.0，v0.8.0中有如下更新和改进：

1. 统一退出码约定：成功为`0`；命令级运行期错误（如文件缺失、列越界、引擎不支持等）为`1`并在`stderr`输出`Error -> ...`；用法/参数错误为`2`，包括未知命令、命令不接受的选项（含`-c1`这类粘连短写法）、未知选项、`invalid choice`、`--version`/`-V`带多余参数，以及`-c abc`、`--x_precision -1`等参数取值校验错误。退出码为`2`时可能输出`Error -> ...`（派发前拒绝或参数校验）或 argparse 的`error: ...`。
2. 逐命令校验选项：每个命令只接受它实际读取的参数，父类专属选项（如`xvg_box_compare`、`xvg_show_distribution`不读取的选项）不再残留接受；`-eg`只在绘图命令和`show_style`可用；传入未知或多余的选项会报用法错误并提示正确用法，且派发前的选项拒绝先于取值转换，不再静默忽略。
3. 新增`dit --version` / `dit -V`，输出当前版本。
4. `dssp -o`保留文件名中的点，例如`-o run.1.xpm`会生成`run.1.xpm`、`run.1_sc.xvg`和`run.1_residue.xvg`；输出名冲突时三个文件统一使用同一`<base>_<timestamp>`基名。
5. 运行环境要求更新为Python >=3.11、matplotlib>=3.10、plotext<6。
6. wheel不再包含`.pyc`缓存文件和已删除的旧模板，包内容由显式列表控制。
7. 新增CI工作流，在Python 3.11/3.12/3.13上运行测试，并校验wheel内容与`dit --version`。


## v0.7.0 更新

相较于v0.6.0，v0.7.0中有如下更新和改进：

1. 新增本地Web工作台`dit web`：在浏览器里操作全部命令，支持本地路径浏览与文件上传、按命令生成参数表单、编辑matplotlib样式、查看一次运行产生的所有图，并可选用plotly交互式出图。
2. 新增Amber支持：`dat_show`、`dat_matrix`、`agr_show`可直接读取cpptraj的`.dat`与Grace的`.agr`文件。
3. 新增`-eg term`终端内联图像引擎：支持Kitty graphics、iTerm2 OSC 1337与Sixel（含Windows Terminal 1.22+），并按终端身份自动探测。
4. plotly引擎支持自包含HTML：`-o figure.html`会内嵌plotly.js，生成的单文件可离线打开和分享。
5. Web依赖并入基础安装，不再需要`[viz]` extra；同时新增中英双语Web图文教程与截图。
6. 不再打包旧版v0.4.8，不再提供`dito`入口；旧版文档仅作为历史参考保留。


## v0.6.0 更新

相较于去年发布的v0.5.0，在v0.6.0中有如下更新和改进：

1. 新增参数`-xp`、`-yp`、`-zp`用于对数据做加减操作，可用于自定义坐标轴刻度标签。
2. 增加`--legend_ncol`参数用于指定图例的列数，方便绘图，仅对matplotlib绘图引擎有效。
3. 在DIT.mplstyle中新增了`figure.figsize`参数，方便用户自定义图片尺寸
4. 新增了`--x_numticks`、`--y_numticks`、`--z_numticks`参数，用于指定坐标轴刻度标签的数量，对matplotlib绘图引擎有效，至于plotly和gnuplot，则只对X和Y轴有重复数据的矩阵图绘制有效。
5. 增加了对无列名数据文件的支持；在如pmf.xvg中，包含了多列没有列名的数据，原本DIT会将之当成字符列，现在DIT可以自动处理成数字了。
6. 修复了计算置信区间的bug，`-smv`现在可以赋予参数，默认是显示原始数据作为背景，滑动平均作为前景；如果`-smv CI`，则背景为置信区间。
7. 修复了一系列小问题。


在DIT使用过程中，如果您遇到任何程序问题或者疑问，都请在DuIvy飞书群中新建话题并提问和讨论，很抱歉因为工作繁忙我可能不会及时回复，但是我会抽时间查看并尝试解决问题。如果问题比较急，可以尝试通过[杜艾维]公众号后台联系我。

也可以直接扫描下方二维码加入 DuIvy 飞书交流群：

![DuIvy 飞书交流群二维码](static/feishu_qr.png)

该二维码永久有效。

也可以关注「杜艾维」微信公众号：

![杜艾维微信公众号二维码](static/wechat_qr.jpg)



## Installation

DIT可以通过源码安装(https://github.com/CharlesHahn/DuIvyTools)，也可以通过`pip`安装：

```bash
pip install DuIvyTools
```

如果网速较慢，也可以使用国内的源，例如使用清华源：

```bash
pip install DuIvyTools -i https://pypi.tuna.tsinghua.edu.cn/simple
```


### 安装 agent skill

DIT 的 Python wheel 内置专用 agent 技能 `duivytools-skills`。安装 DIT 后，在当前项目中执行：

```bash
pip install DuIvyTools
dit skills install
```

该命令将 `SKILL.md` 与 `references/` 安装到当前项目的 `.agents/skills/duivytools-skills/`，不安装 `evals/`。默认不覆盖已存在的目录，需要覆盖时加 `--force`；`--project PATH` 可指定其他项目。命令不会写入用户主目录。

从源码 checkout 使用，或不便运行该命令时，也可手动复制：

```bash
mkdir -p .agents/skills
cp -r skills/duivytools-skills .agents/skills/duivytools-skills
```


## 帮助信息

`dit`是一个基于命令行的软件。用户在命令行里输入命令，对数据进行操作和绘图。

用户可以通过`dit`命令获取所有可用的命令的名字及简短的信息：

```bash
 *******           **                  **********               **
/**////**         /**          **   **/////**///               /**
/**    /** **   **/** **    **//** **     /**  ******   ****** /**  ******
/**    /**/**  /**/**/**   /** //***      /** **////** **////**/** **////
/**    /**/**  /**/**//** /**   /**       /**/**   /**/**   /**/**//*****
/**    ** /**  /**/** //****    **        /**/**   /**/**   /**/** /////**
/*v0.8.0  //******/**  //**    **         /**//****** //****** *** ******
///////    ////// //    //    //          //  //////   ////// /// //////

DuIvyTools is a simple analysis and visualization tool for MD result files written by 杜艾维 (https://github.com/CharlesHahn/DuIvyTools).

DuIvyTools provides about 30 commands for visualization and processing of MD result files, including GROMACS .xvg/.xpm and cpptraj .dat/.agr.

All commands are shown below:
XVG:
    xvg_show              : easily show xvg file
    xvg_compare           : visualize xvg data
    xvg_ave               : calculate the averages of xvg data
    xvg_energy_compute    : calculate eneries between protein and ligand
    xvg_combine           : combine data of xvg files
    xvg_show_distribution : show distribution of xvg data
    xvg_show_scatter      : show xvg data by scatter plot
    xvg_show_stack        : show xvg data by stack area plot
    xvg_box_compare       : compare xvg data by violin and scatter plots
    xvg_ave_bar           : calculate and show the averages of parallelism
    xvg_rama              : draw ramachandran plot from xvg data
XPM:
    xpm_show              : visualize xpm data
    xpm2csv               : convert xpm data into csv file in form (x, y, z)
    xpm2dat               : convert xpm data into dat file in form (N*N)
    xpm_diff              : calculate the difference of xpms
    xpm_merge             : merge two xpm by half and half
AMBER:
    dat_show              : show cpptraj .dat columns as lines
    dat_matrix            : show a cpptraj .dat matrix as a heatmap
    agr_show              : show Grace .agr datasets as lines
Others:
    mdp_gen               : generate mdp file templates
    show_style            : show figure control style files
    find_center           : find geometric center of one group of atoms
    dccm_ascii            : convert dccm from ascii data file to xpm
    dssp                  : generate xpm and xvg from ascii file of gmx2023
    ndx_add               : new a index group to ndx file
    ndx_split             : split one index group into several groups
    ndx_show              : show the groupnames of index file
Web:
    web                   : start the local web interface (dit web --help)

Agent:
    skills : install the bundled agent skill into ./.agents/skills

You can type `dit <command> -h` for detailed help messages about each command, like: `dit xvg_show -h`.

All possible parameters could be inspected by `dit -h` or `dit --help`.

Cite DuIvyTools by DOI at https://doi.org/10.5281/zenodo.6339993

Have a good day !
```

还可以通过`dit -h`可以获取DIT中的所有参数，以及通过`dit <command> -h`可以获得具体命令的相关信息及输入参数。



## 命令行参数

输入`dit -h`可以查看DIT中的全部参数：

```bash
$ dit -h
usage: dit [-h] [-f INPUT [INPUT ...]] [-o OUTPUT] [-ns] [--json]
           [-c COLUMNS [COLUMNS ...]] [-l LEGENDS [LEGENDS ...]] [-b BEGIN]
           [-e END] [-dt DT] [-x XLABEL] [-y YLABEL] [-z ZLABEL] [-t TITLE]
           [-xmin XMIN] [-xmax XMAX] [-ymin YMIN] [-ymax YMAX] [-zmin ZMIN]
           [-zmax ZMAX] [--x_precision X_PRECISION]
           [--y_precision Y_PRECISION] [--z_precision Z_PRECISION]
           [-xs XSHRINK] [-ys YSHRINK] [-zs ZSHRINK] [-xp XPLUS] [-yp YPLUS]
           [-zp ZPLUS] [--x_numticks X_NUMTICKS] [--y_numticks Y_NUMTICKS]
           [--z_numticks Z_NUMTICKS] [-smv [{,CI,SD,SE,origin}]]
           [-ws WINDOWSIZE] [-cf CONFIDENCE] [--alpha ALPHA] [-csv CSV]
           [-eg {matplotlib,term,plotext,plotly,gnuplot}] [-cmap COLORMAP]
           [--colorbar_location {None,left,top,bottom,right}]
           [--legend_location {inside,outside}] [--legend_ncol LEGEND_NCOL]
           [-m {withoutScatter,pcolormesh,3d,contour,AllAtoms,pdf,cdf}]
           [-al ADDITIONAL_LIST [ADDITIONAL_LIST ...]] [-ip INTERPOLATION]
           [-ipf INTERPOLATION_FOLD]
           cmd

DuIvyTools: A Simple MD Analysis Tool

positional arguments:
  cmd                   command of DIT to run

options:
  -h, --help            show this help message and exit
  -f INPUT [INPUT ...], --input INPUT [INPUT ...]
                        specify the input file or files
  -o OUTPUT, --output OUTPUT
                        specify the output file
  -ns, --noshow         not to show figure
  --json                output statistics as strict JSON on stdout (only for
                        xvg_ave and xvg_ave_bar)
  -c COLUMNS [COLUMNS ...], --columns COLUMNS [COLUMNS ...]
                        select the column indexs for visualization or
                        calculation, or input numerical list
  -l LEGENDS [LEGENDS ...], --legends LEGENDS [LEGENDS ...]
                        specify the legends of figure or data
  -b BEGIN, --begin BEGIN
                        specify the index for beginning (include)
  -e END, --end END     specify the index for ending (not include)
  -dt DT, --dt DT       specify the index step, default to 1
  -x XLABEL, --xlabel XLABEL
                        specify the xlabel of figure or data
  -y YLABEL, --ylabel YLABEL
                        specify the ylabel of figure or data
  -z ZLABEL, --zlabel ZLABEL
                        specify the zlabel of figure or data
  -t TITLE, --title TITLE
                        specify the title of figure or data
  -xmin XMIN, --xmin XMIN
                        specify the X value limitation, x_min
  -xmax XMAX, --xmax XMAX
                        specify the X value limitation, x_max
  -ymin YMIN, --ymin YMIN
                        specify the Y value limitation, y_min
  -ymax YMAX, --ymax YMAX
                        specify the Y value limitation, y_max
  -zmin ZMIN, --zmin ZMIN
                        specify the Z value limitation, z_min
  -zmax ZMAX, --zmax ZMAX
                        specify the Z value limitation, z_max
  --x_precision X_PRECISION
                        specify the precision of X values for visualization
  --y_precision Y_PRECISION
                        specify the precision of Y values for visualization
  --z_precision Z_PRECISION
                        specify the precision of Z values for visualization
  -xs XSHRINK, --xshrink XSHRINK
                        modify X values by multipling xshrink, default to 1.0
  -ys YSHRINK, --yshrink YSHRINK
                        modify Y values by multipling yshrink, default to 1.0
  -zs ZSHRINK, --zshrink ZSHRINK
                        modify Z values by multipling zshrink, default to 1.0
  -xp XPLUS, --xplus XPLUS
                        modify X values by plusing xplus, default to 0.0
  -yp YPLUS, --yplus YPLUS
                        modify Y values by plusing yplus, default to 0.0
  -zp ZPLUS, --zplus ZPLUS
                        modify Z values by plusing zplus, default to 0.0
  --x_numticks X_NUMTICKS
                        specify the xtick number for visualization
  --y_numticks Y_NUMTICKS
                        specify the ytick number for visualization
  --z_numticks Z_NUMTICKS
                        specify the ztick number for visualization
  -smv [{,CI,SD,SE,origin}], --showMV [{,CI,SD,SE,origin}]
                        whether to show moving averages of data, default is
                        no; if -smv is set, the original data will be shown as
                        background; 'CI' for showing the moving averages with
                        confidence interval; 'SD' for showing the moving
                        averages with standard deviation band; 'SE' for
                        showing the moving averages with standard error band
  -ws WINDOWSIZE, --windowsize WINDOWSIZE
                        window size for moving average calculation, default to
                        50
  -cf CONFIDENCE, --confidence CONFIDENCE
                        confidence for confidence interval calculation,
                        default to 0.95
  --alpha ALPHA         the alpha of figure items
  -csv CSV, --csv CSV   store data into csv file
  -eg {matplotlib,term,plotext,plotly,gnuplot}, --engine {matplotlib,term,plotext,plotly,gnuplot}
                        specify the engine for plotting: 'matplotlib', 'term'
                        (inline terminal image), 'plotext', 'plotly',
                        'gnuplot'
  -cmap COLORMAP, --colormap COLORMAP
                        specify the colormap applied for figures, available
                        for 'matplotlib', 'term' and 'plotly' engine
  --colorbar_location {None,left,top,bottom,right}
                        the location of colorbar, also determining the
                        orientation of colorbar, ['left', 'top', 'bottom',
                        'right'], available for 'matplotlib'
  --legend_location {inside,outside}
                        the location of legend box, ['inside', 'outside'],
                        available for 'matplotlib' and 'gnuplot'
  --legend_ncol LEGEND_NCOL
                        the number of columns of legend, default to 1,
                        available for 'matplotlib'
  -m {withoutScatter,pcolormesh,3d,contour,AllAtoms,pdf,cdf}, --mode {withoutScatter,pcolormesh,3d,contour,AllAtoms,pdf,cdf}
                        additional parameter: 'withoutScatter' will NOT show
                        scatter plot for 'xvg_box_compare'; for 'xpm_show'
                        command, 'imshow' is the default mode when '-m' is
                        omitted and is not accepted as a '-m' value, while
                        'pcolormesh', '3d', 'contour' are accepted by '-m';
                        'AllAtoms' were used for 'find_center' command; 'cdf'
                        and 'pdf' are for 'xvg_show_distribution' command;
  -al ADDITIONAL_LIST [ADDITIONAL_LIST ...], --additional_list ADDITIONAL_LIST [ADDITIONAL_LIST ...]
                        additional parameters. Used to set xtitles for
                        'xvg_ave_bar'
  -ip INTERPOLATION, --interpolation INTERPOLATION
                        specify the interpolation method, default to None
  -ipf INTERPOLATION_FOLD, --interpolation_fold INTERPOLATION_FOLD
                        specify the interpolation fold, default to 10
```

下面依次介绍各个参数：

`-f`参数主要用于输入文件，具体输入文件的类型在不同的命令中有所不同，主要以xvg文件和xpm文件为主。可以同时输入多组文件，每组文件之间用空格隔开，组内文件用逗号隔开。

`-o`参数用于指定输出文件的名字；在对数据进行可视化的时候，此参数一般用于指定输出图片的名字；如果是数据处理的命令，则此参数一般用于指定输出文件的名字。

`-ns` 如果需要不显示图片，则加上该参数。对于Gnuplot绘图引擎，加上该参数DIT会直接输出Gnuplot的输入脚本。

`-c`  选择数据列，这个参数通常在xvg文件相关的操作中用得多。比如说`-c 1-7,10  0,1,4` 表示选择第一组xvg文件的第1到6列数据，第10组数据，以及选择第二组文件的第0列，1列和第4列数据。**注意，该参数的计数都是从0开始的。** 同时，短横`-`两端的列序号，是左边包含右边不包含的，所以上面的`1-7`是第1到第6列，不包括第7列。在XVG选列命令中，列索引按Python索引解释，支持负索引（`-c -1`表示最后一列，是有意支持的设计）；`dat_show`的`-c`不接受负值或第0列，`agr_show`的数据集索引从1开始。在某些情况下，该参数也用于数据的生成，比如说`dssp`命令中将之用于用户指定残基的序号。

`-l` 指定绘图的legends，不同的命令中关于指定legends的数量有不同的要求。如果你想不显示legend，可以将之设置为“”，例如`-l "" "" ""`即可不显示legend。同时也支持简单的latex语法，如`-l "$nm^2$" "$\Delta G_{energy}$"`。

`-b`, `-e`, `-dt`  这三个参数用于指定数据的哪些行用于数据处理和绘图。如`-b 100 -e 201 -dt 2`这句的意思是只对第100行到第200行（包括）的偶数行数据进行处理。同样的，这里的行索引也是从0开始计数的。这三个参数按Python切片语义解释：负索引从末尾计数，负`-dt`可用于倒序切片，属于设计特性；负值触发的warning只是提示、不是错误；`-dt 0`非法。在`dssp`命令中，这三个参数也用于时间序列的生成。

`-x`, `-y`, `-z` 这三个参数用于指定数据的X，Y，和Z的label。常见的图只包含两个数据维度，对于有颜色标签的散点图、3D图、热力图等则可能需要指定第三个维度的标签，也即`-z`。如果你想不显示，可以将之设置为“”。同时也支持latex语法，如`-Z "$\Delta G_{energy}$"`。

`-t`  指定图片的title。如果你想不显示，可以将之设置为“”。同时也支持latex语法。

`-xmin`, `-xmax`, `-ymin`, `-ymax`, `-zmin`, `-zmax` 这一组参数通常用于指定数据的截断。`-xmin`, `-xmax`, `-ymin`, `-ymax`常用于指定xvg数据生成图片的X和Y轴的上下界数值；对于xpm数据则是用于指定对xpm图片的切割。是的，DIT支持只可视化xpm图片的一部分。 `-zmin`, `-zmax` 则通常用于指定第三个数据维度（通常是colorbar）的数据上下界。

`--x_precision`, `--y_precision`, `--z_precision`  用于设置三个数据维度的数据呈现精度，如`--x_precision 2` 则是X轴数据标签都显示2位小数点后的数字。`--z_precision`通常用于指定colorbar等第三个数据维度的数据呈现精度。

`-xs`, `-ys`, `-zs` 对三个维度的数据进行缩放，如`-xs 0.001` ，则所有第一个数据维度的数据都会被乘以0.001。

`-xp`, `-yp`, `-zp` 对三个维度的数据进行加减操作，如`-xp 10` ，则所有第一个数据维度的数据都会被加10。

`--x_numticks`, `--y_numticks`, `--z_numticks`  用于设置坐标轴刻度标签的数量，对matplotlib绘图引擎有效；至于plotly和gnuplot，则只对X和Y轴有重复数据的矩阵图绘制有效。

`-smv`用于指定是否显示滑动平均值，以及显示的背景。如果`-smv`不加参数，则默认显示滑动平均值并以原始数据作为背景，等同于`-smv origin`；如果`-smv CI`则显示置信区间作为背景；如果`-smv SD`则显示±1×标准差（窗口内样本标准差，ddof=1）的带作为背景；如果`-smv SE`则显示±1×标准误（标准差除以窗口大小的平方根）的带作为背景。`-smv CI`、`-smv SD`、`-smv SE`都只画滑动平均与对应的带，不叠加原始数据背景；`-smv SD`与`-smv SE`的带不受`-cf`影响。

`-ws`参数用于指定计算滑动平均值时的窗口大小，默认是50。

`-cf`参数用于设置`-smv CI`置信区间的可信度，对`-smv SD`与`-smv SE`无效。

`--alpha` 通常用于指定绘图的透明度。

`-csv` 对于已经有绘图的命令，此参数可用于将一些数据导出成csv文件；如`xvg_compare`命令搭配这个参数可以将xvg数据转换成csv数据。

`--json` 仅由`xvg_ave`和`xvg_ave_bar`支持：把统计结果作为严格JSON（`schema_version: 1`）输出到stdout（末尾换行）；不通过`-o`写JSON，也不改变`-o`/`--csv`/`-ns`/绘图或默认文本表的行为；非有限值（NaN/±Inf）输出为`null`。其它命令传入`--json`会被拒绝并exit 2。

`-eg` 用于指定绘图引擎，目前DIT支持五种绘图引擎：matplotlib、term、plotly、gnuplot（需要自行安装并添加环境变量，保证在命令行中`gnuplot`可以调用），以及plotext（用于直接在命令行中绘制简单的字符图形）。默认的绘图引擎是matplotlib。该参数只属于绘图命令和`show_style`；其它命令传入`-eg`会被拒绝并 exit 2。

`-eg term` 是终端内联图像引擎：它复用 matplotlib 的绘图类，把图像直接显示在当前终端中，支持 Kitty graphics、iTerm2 OSC 1337 inline image 和 Sixel 三种协议，并按终端身份变量自动探测（Kitty/WezTerm/Ghostty 使用 Kitty；iTerm2/Warp 使用 iTerm2；Windows Terminal 1.22+、foot、mlterm、yaft、contour 使用 Sixel；xterm 等只有在 `TERM` 含 `sixel` 时才自动识别，普通 `TERM=xterm` 不会被当作一定支持 Sixel，其中 Windows Terminal 目前只做基础光标处理）。探测和显示**不新增任何 `DIT_*` 环境变量，也不需要用户设置环境变量**；终端不支持图形协议时会明确报错，并提示改用 `-eg matplotlib/plotly/plotext/gnuplot` 或 `-o` 保存文件。

`-eg term` 与 `plotext` 不同：term 输出的是 matplotlib 图像，plotext 输出的是字符图。使用 `-o` 时 term 会先保存文件再显示；使用 `-ns` 时不显示，若同时指定 `-o` 则只保存文件。iTerm2 协议已按规范实现并通过协议级测试，但维护者目前没有 iTerm2 实机环境，标记为**未实测**。

`-cmap` 用于指定绘图的colormap，对于matplotlib、term和plotly有效。如果开始不清楚具体的可选参数，可以随便写，报错信息里面会列出所有可能的colormap参数。

`--colorbar_location` 用于指定colorbar的位置，目前只对matplotlib有效。

`--legend_location`  用于指定图例的位置，目前对matplotlib和gnuplot有效。

`--legend_ncol` 用于指定图例的列数，默认为1。

`-m` 选择模式，对于不同的命令，该参数有不同的值可以选择。

`-al` 一个附加的参数，具体的输入要视命令而定。

`-ip` 是否对xpm文件进行插值，可以选择不同的插值方法。

`-ipf` 如果执行了插值，指定插值的倍数，默认是10。

### 退出码与选项校验

`dit` 使用明确的退出码，便于脚本、CI 和 agent 判断运行结果：

| 退出码 | 含义 |
| --- | --- |
| `0` | 命令成功完成 |
| `1` | 命令级运行期错误，如输入文件不存在、列越界、绘图引擎不支持等；`stderr` 输出 `Error -> ...` |
| `2` | 用法/参数错误：未知命令、命令不接受的选项、未知选项、`invalid choice`、参数取值不合法（如 `-c abc`、`--x_precision -1`）、`--version`/`-V` 带多余参数等 |

退出码 `2` 可能来自两种输出：派发前拒绝或 `Parameters` 的参数取值校验会输出 `Error -> ...`（例如未知命令、`dit xvg_show -c 1`、`dit xvg_compare -f a.xvg -c abc`）；argparse 层的错误输出 `... error: ...`（例如 `-m imshow` 的 `invalid choice`、未知选项、`dit web`/`dit skills` 的用法错误）。派发前的选项拒绝先于取值转换，例如 `dit xvg_show -c abc` 会报告不支持 `--columns`（exit 2），而不是列解析错误。

自 v0.8.0 起，每个命令只接受它实际读取的选项，不再静默忽略多余参数。例如 `xvg_show -c 1` 会报用法错误并提示改用 `xvg_compare`；短选项粘连写法（如 `-c1`、`-lfoo`）按 argparse 规则识别，并与空格写法一样接受校验，例如 `dit xvg_show -f a.xvg -c1` 同样 exit 2。长选项必须写全名（`allow_abbrev=False`，如 `--columns` 不能缩写）。`-eg` 只属于绘图命令和 `show_style`，其它命令传入 `-eg` 会被拒绝并 exit 2。可用 `dit <command> -h` 查看该命令接受的参数；`dit <command> -h`、`dit <command> --help` 或 `dit <command> help` 即使带多余参数也会打印命令帮助，而对未知命令请求帮助仍为 exit 2。

`dit web` 和 `dit skills` 遵循相同的退出码约定：它们的 argparse 用法错误为 `2`（前缀为 `dit web: error:` / `dit skills: error:`），命令级运行期错误为 `1` 并在 `stderr` 输出 `Error -> ...`（如 `dit web` 缺少依赖、`dit skills install` 安装失败）。

`dit --version` 或 `dit -V` 输出当前版本，例如 `dit 0.8.0`；带多余参数则 exit 2。



## 自动 `.dit` 追溯文件

DIT 会为每次实际写出至少一个输出文件的命令自动生成一个与主输出同目录的 `<主输出>.dit` 追溯文件，不需要新增任何命令行参数。正常成功且没有重名路径时，命令原有的 stdout、产物内容、产物文件名和退出码保持不变。该行为在 CLI 和 `dit web` 工作台（通过子进程调用 `DIT.py`）中一致；直接在 Python 中构造并调用命令类不在此生命周期内，不会生成 `.dit`。没有实际写出任何输出文件时（例如纯 stdout 输出、`xvg_ave --json` 不带 `-o`、`-ns` 且没有 `-o`、plotext 引擎传入 `-o`、`find_center`、`mdp_gen` 不带 `-o` 等）不会生成 `.dit`。

**主输出与文件名**：优先使用实际写出的 `-o` 文件；否则使用实际写出的 `--csv` 文件；否则使用第一个实际写出的输出文件（默认输出文件）。不按命令名做特殊判断：`dssp -o out` 实际写出 `out.xpm`、`out_sc.xvg`、`out_residue.xvg`，锚点为首个实际输出 `out.xpm`（即 `out.xpm.dit`）；`dssp -o run.xvg` 锚定 `run.xpm.dit`；`dssp -o run.1.xpm` 锚定 `run.1.xpm.dit`；不带 `-o` 时锚定 `dit_dssp_gmx2023.xpm.dit`。`.dit` 文件名是主输出完整文件名后追加 `.dit`（不是替换扩展名），位于主输出同目录；因此 `-o foo.dit` 会写出 `foo.dit` 并得到 `foo.dit.dit`。多输出命令（如 `dssp` 的三个文件、同时写图和 CSV、`xvg_rama` 的多张分类图）会把所有实际写出的输出按顺序列入 `outputs[]`，主输出排第一。`xvg_rama` 是唯一按请求 `-o` 路径锚定的例外：`-o` 只是派生图名的基名前缀，本身不一定会写出文件，因此生成同目录的 `<请求的 -o>.dit`；例如 `-o sub.run.png` 写 `sub_General.png`/`sub_GLY.png` 并锚定 `sub.run.png.dit`，`-eg plotly -o rama`（无后缀）写 `rama_General.html` 等并锚定 `rama.dit`（不是 `rama.html.dit`）。普通 plotly 命令的 `-o out` 自动补全 `.html`，锚定 `out.html.dit`；matplotlib 的 `-o fig` 按 `savefig.format` 自动补后缀（默认 `fig.png`，本地样式设置 `savefig.format: ps` 时为 `fig.ps`）并锚定实际后缀文件。

**重名成对保护与告警**：目标输出或其 `.dit` 任一已存在时，输出与 `.dit` 会成对使用现有的时间戳基名规则（`%Y%m%d%H%M%S` 本地时间）避让，不会覆盖旧文件或旧 `.dit`。相对旧版可能静默覆盖或直接失败，这是有意更安全的行为，并会打印/记录对应告警。`dssp` 的多个实际输出共享同一个新基名并保留计数后缀；`xvg_rama` 无碰撞时保持旧式命名（matplotlib 的 `-o sub.run.png` 仍写 `sub_General.png`/`sub_GLY.png`；带点目录 `-o sub.dir/run.png` 写 `sub.dir/run_General.png`/`sub.dir/run_GLY.png` 并保留目录，修正旧版写到当前目录的问题），发生碰撞（包括仅某张派生图或其 `.dit` 已存在）时所有派生图共享新的带时间戳基名：若冲突的是请求的 `-o` 路径或其 `.dit`，告警沿用旧句式 `Warning -> <requested> is already in current directory, save to <candidate> for instead.`；若冲突只来自派生图，则告警指向首个实际冲突的派生路径 `Warning -> <conflict> is already in current directory, save derived plots with base <candidate> for instead.`。普通文本输出无扩展名碰撞时新名为同目录 `name_<timestamp>`（修正旧版 `_<timestamp>.<name>` 会丢目录的问题）；`-eg gnuplot -ns` 的脚本名已含时间戳，碰撞时用 `_2`/`_3` 计数（如 `DIT_gnuplot_script_<ts>_2.gnu`）。读取输入/输出文件失败或写入 manifest 失败只会在 `stderr` 额外打印 `Warning -> ...`，不改变产物与退出码。

**`.dit` 内容**：严格 JSON（UTF-8、2 空格缩进、末尾换行；不含 NaN/Infinity 或非 JSON 类型），字段顺序固定：

```json
{
  "schema_version": 1,
  "kind": "dit.trace",
  "run_id": "uuid4",
  "created_at": "2026-12-23T16:51:05Z",
  "dit_version": "0.8.0",
  "git_commit": "full git HEAD or null",
  "git_dirty": true,
  "command": "xvg_show",
  "argv": ["xvg_show", "-f", "input.xvg", "-ns", "-o", "out.png"],
  "cwd": "/absolute/path",
  "inputs": [{"path": "/absolute/path/input.xvg", "size": 123, "sha256": "64 lowercase hex"}],
  "outputs": [{"path": "/absolute/path/out.png", "size": 456, "sha256": "64 lowercase hex"}],
  "result": {"status": "success", "exit_code": 0, "warnings": [], "errors": []},
  "environment": {"python": "3.12.0", "platform": "Linux-x86_64"}
}
```

- `schema_version` 固定为 `1`；`kind` 固定为 `dit.trace`；`run_id` 为 UUID v4；`created_at` 为 UTC 秒级时间（如 `2026-12-23T16:51:05Z`）；`dit_version` 为 DIT 版本；`git_commit` / `git_dirty` 仅当 DIT 源码本身（`DuIvyTools/DuIvyTools/Trace.py`）确实被某个 git 仓库跟踪时只读获取该仓库的 HEAD 与工作区状态，否则为 `null`（DIT 安装在其它项目的 `.venv` 中不会误记用户项目的提交；`git status` 失败时保留已取得的 commit 而 `git_dirty` 为 `null`）。
- `command` 始终为真实命令名（即使选项写在命令名前）；`argv` 为原始 `sys.argv[1:]` token 顺序（保留相对路径写法，选项前置时原样保留，可用 `dit <argv>` 重放）；`cwd` 为执行时绝对路径（`os.path.abspath`，不解析符号链接）；所有 `inputs[].path` 与 `outputs[].path` 都用 `os.path.abspath` 规范化（解析相对路径与 `..`，不强制解析符号链接）。
- `inputs` 记录用户通过命令行指定的数据输入文件（首次出现顺序去重；`xvg_ave_bar` 的分组列表会被展平；`xvg_rama`、`dssp`、`dccm_ascii`、`xpm2csv`、`xpm2dat` 只记录实际使用的首个输入，`xpm_diff`/`xpm_merge` 只记录前两个），以及当前目录实际加载并影响输出的样式/模板文件（`.mplstyle`/`.gpstyle`/`.json`；程序内置资源不计入；顺序为数据输入在前、样式文件随后）；每项含 `size` 与流式计算的小写 `sha256`；无文件输入为 `[]`。`find_center` 记录实际使用的首个 gro/ndx 文件，但它不写输出文件，因此不会生成 `.dit`；`show_style` 不带 `-o` 会写出默认样式文件并生成对应 `.dit`。`outputs` 只记录本次实际写出的文件（按实际路径，包含重名改名、plotly 自动 `.html`、`xvg_rama` 派生名、`dssp` 多文件、gnuplot `-ns` 脚本等），按主输出优先排序，不包含 `.dit` 自身。
- `result.status` 为 `success` 或 `failure`；`exit_code` 为实际退出码；`warnings` / `errors` 收集命令执行期间 `Warning ->` / `Error ->` 日志的纯文本（逐行去除 ANSI 色码、行首时间戳和 `Warning|Error|CRITICAL|Info|Debug ->` 前缀，支持多行并保留顺序；同一错误不因 `log.error` 和异常重复记录）；成功时 `errors` 为 `[]`。`errors` 仅来自命令日志/异常；读取输入或输出文件失败只在 `stderr` 打印 `Warning -> unable to read input/output file <path>: <exc>` 并跳过该文件记录，不写入 `errors`、不翻转 `status`；若所有输出均不可读则不生成 manifest。`exit_code` 非 0 且无其它错误时 `errors` 补充 `command exited with status N`。命令在已写出至少一个输出文件后失败（命令级错误、未捕获异常或非 0 退出）时仍会写出 `.dit`，`status` 为 `failure`、`exit_code` 为实际退出码、`errors` 记录错误文本；退出码与异常传播不变。
- `environment` 记录 `python`（`platform.python_version()`）和 `platform`（`<system>-<machine>`，如 `Linux-x86_64`）。
- `-eg gnuplot -ns` 不写图片，而是写出 `DIT_gnuplot_script_<timestamp>.gnu` 脚本；该脚本属于实际输出但不是主输出，会列入 `outputs[]` 并参与主输出选择（没有实际写出的 `-o`/`--csv` 文件时以第一个实际输出为锚，`-o` 指定的图片未写出时不会仅凭 `-o` 生成 `.dit`；`xvg_rama` 仍是上述按请求 `-o` 路径锚定的例外）。
- `.dit` 采用同目录临时文件加原子替换写入，避免留下半截损坏文件；写入失败只在 `stderr` 打印带异常类型的警告（如 `Warning -> unable to write` 后接 `.dit` trace manifest 与 `OSError: ...`），不改变命令的退出码、异常或产物，也不留下临时文件。
- `dit web` 工作台的每个任务运行目录也会因同一命令生命周期自动出现 `.dit` 文件，无需额外 Web 参数；Web 结果面板的 `Files` 会将 `.dit` 列为文本产物（可下载），下载/服务时的 Content-Type 为 `application/json`。



## 命令详情

每一个命令的详细信息、可用参数、使用示例都可以通过`dit <command> -h`获得，比如：

```bash
$ dit xpm_show -h
====== command: xpm_show ======

    Visualize the xpm file.
    DIT supports 5 plot engines (matplotlib, term, plotly, gnuplot, and plotext) and several modes to plot xpm into figures. 4 modes are supported for matplotlib and term (imshow which is default, pcolormesh, 3d, and contour), 3 modes for plotly (pcolormesh which is default, 3d, and contour), and 3 modes for gnuplot (imshow which is default, 3d, and contour; when `-m pcolormesh` is given for gnuplot, it is drawn as imshow). Plotext only supports plotting simple and small size xpm in gray.
    Modes imshow and pcolormesh mainly show the matrix of xpm. For `Continuous` type xpms, matplotlib, plotly and gnuplot will NOT use its original colors, and the colormaps of each engine will be used. For matploblib and plotly, you can set colormaps by `-cmap`. For `Discrete` type of xpms, only pcolormesh of matploblib will NOT use its original colors. But you can set colors by mplstyle file or other style files.For the methods using its original colors, you can set colors by directly modifing the xpm file.
    Mode 3d mainly plot a 3d figure for `Continuous` xpm. Mode contour plot a contour figure for `Continuous` xpm. Also, you can set colormaps by `-cmap`.
    You can perform INTERPOLATION to data by specifing `-ip`.
    For imshow of matplotlib, the interpolation method was using the interpolation method of imshow function of matplobli, and there are lots of interpolation methods could be selected. If you do not know the names of interpolation methods, simply specify `-ip hhh`, then the error message will show you all names of interpolation methods for you to choose.
    For any other engines or modes, DIT use `scipy.interpolate.RectBivariateSpline` to do the interpolation, so the methods for you to choose is `linear`, `cubic`, and `quintic`. Also, `-ip hhh` trick works. For this interpolation methods, you need to define a `--interpolation_fold` (default to 10).
    DIT support performing xpm cutting by `-xmin`, `-xmax`, `-ymin`, and `-ymax`, like only show 100*100 pixels from a 132*10000 DSSP xpm by setting `-xmin 100 -xmax 200 -ymin 200 -ymax 300`.

    :Parameters:
        -f, --input
                specify the input xpm file (or files)
        -o, --output (optional)
                specify the file name for saving figures
        -ns, --noshow (optional)
                whether not to show figures. When applied to gnuplot, DIT will generate a gnuplot input script
        -x, --xlabel (optional)
                specify the xlabel of figure
        -y, --ylabel (optional)
                specify the ylabel of figure
        -z, --zlabel (optional)
                specify the zlabel of figure
        -t, --title (optional)
                specify the title of figure
        -xs, --xshrink (optional)
                specify the shrink fold number of X values
        -ys, --yshrink (optional)
                specify the shrink fold number of Y values
        -zs, --zshrink (optional)
                specify the shrink fold number of Z values
        -xp, --xplus (optional)
                specify the addtion number of X values
        -yp, --yplus (optional)
                specify the addtion number of Y values
        -zp, --zplus (optional)
                specify the addtion number of Z values
        -xmin, --xmin (optional)
                specify the xmin index of xpm matrix to show
        -xmax, --xmax (optional)
                specify the xmax index of xpm matrix to show
        -ymin, --ymin (optional)
                specify the ymin index of xpm matrix to show
        -ymax, --ymax (optional)
                specify the ymax index of xpm matrix to show
        -zmin, --zmin (optional)
                specify the min value of colorbar to show
        -zmax, --zmax (optional)
                specify the max value of colorbar to show
        -m, --mode (optional)
                specify the mode of visualization: pcolormesh, 3d, contour. imshow is the default mode for matplotlib and term when -m is omitted, and is not a valid value for -m
        -eg, --engine (optional)
                specify the plot engine: matplotlib (default), term (inline terminal image), plotly, gnuplot, plotext
        -cmap, --colormap (optional)
                specify the colormap for visualization
        -ip, --interpolation (optional)
                specify the interpolation method
        -ipf, --interpolation_fold (optional)
                specify the multiple of interpolation
        --alpha (optional)
                specify the alpha of figure
        --x_precision (optional)
                specify the precision of X ticklabels
        --y_precision (optional)
                specify the precision of Y ticklabels
        --z_precision (optional)
                specify the precision of Z ticklabels
        --legend_location (optional)
                specify the location of legend, inside or outside
        --legend_ncol (optional)
                specify the number of columns of legends
        --colorbar_location (optional)
                specify the location of colorbar, available for matplotlib: left, top, bottom, right
        --x_numticks (optional)
                specify the number of X ticklabels
        --y_numticks (optional)
                specify the number of Y ticklabels
        --z_numticks (optional)
                specify the number of Z ticklabels

    :Usage:
        dit xpm_show -f FEL.xpm
        dit xpm_show -f hbond.xpm
        dit xpm_show -f DSSP.xpm -ns -o dssp.png
        dit xpm_show -f FEL.xpm -m pcolormesh -ip linear -ipf 5 -cmap solar
        dit xpm_show -f FEL.xpm -m 3d -x PC1 -y PC2 -z Energy -t FEL --alpha 0.5
        dit xpm_show -f FEL.xpm -m 3d --x_precision 1 --y_precision 2 --z_precision 0
        dit xpm_show -f FEL.xpm -m contour -cmap jet --colorbar_location bottom
        dit xpm_show -f FEL.xpm -m contour -cmap jet -zmin 0 -zmax 20
        dit xpm_show -f DSSP.xpm -xs 0.001 -x Time(ns) --legend_location outside
        dit xpm_show -f dm.xpm --x_numticks 5 --y_numticks 5
        dit xpm_show -f fel.xpm --x_numticks 5 --y_numticks 5 --z_numticks 5 -m 3d
        dit xpm_show -f DSSP.xpm -eg plotly -xmin 1000 -xmax 2001 -ymin 50 -ymax 101
        dit xpm_show -f FEL.xpm -eg plotly -m 3d
        dit xpm_show -f FEL.xpm -eg plotly -m contour
        dit xpm_show -f DSSP.xpm -eg gnuplot --legend_location outside
        dit xpm_show -f FEL.xpm -eg gnuplot -m 3d -ip cubic
        dit xpm_show -f FEL.xpm -eg gnuplot -m contour -ns -o contour.png

```

因而下文的介绍都是极其简略的，某些命令在之前版本的DIT中也存在，可以相互参考。



### xvg_show

绘制一个或多个xvg文件中的所有数据。

自v0.6.0起，DIT也能支持包含无legend数据列的xvg文件的可视化了。

```bash
dit xvg_show -f rmsd.xvg gyrate.xvg
```



### xvg_compare

对一个或多个xvg文件中的数据进行折线图的比较；可以通过`-c`选择数据列，可以设置计算和显示滑动平均。


```bash
dit xvg_compare -f energy.xvg -c 1,3 -l "LJ(SR)" "Coulomb(SR)" -xs 0.001 -x "Time(ns)" -smv
```

![xvg_compare matplotlib](static/dit_xvg_compare_matplotlib.png)

```bash
dit xvg_compare -f energy.xvg -c 1,3 -l "LJ(SR)" "Coulomb(SR)" -xs 0.001 -x "Time(ns)" -smv -eg plotly
```

![xvg_compare matplotlib](static/dit_xvg_compare_plotly.png)

```bash
dit xvg_compare -f energy.xvg -c 1,3 -l "LJ(SR)" "Coulomb(SR)" -xs 0.001 -x "Time(ns)" -smv -eg gnuplot
```

![xvg_compare matplotlib](static/dit_xvg_compare_gnuplot.png)

plotext的图像是字符串，这里就不贴了。

如果需要输出数据到csv的话，可以使用类如：

```bash
dit xvg_compare -f energy.xvg -c 1,3 -l "LJ(SR)" "Coulomb(SR)" -xs 0.001 -x "Time(ns)" -ns -csv data.csv
```

旧版本DIT中的`xvg2csv`和`xvg_mvave`命令在v0.5.0当中被去掉了，但是其功能完全可以由这里的`-csv`参数来实现。



### xvg_ave

计算xvg中每一列数据的的平均值、标准偏差和标准误差。包含第0列（时间/索引X列）；没有表头的数值列会被跳过；窗口含NaN或仅单个数据点时，结果为nan（正常数学行为，不报错）。

```bash
$ dit xvg_ave -f rmsd.xvg -b 1000 -e 2001

>>>>>>>>>>>>>>                    rmsd.xvg                    <<<<<<<<<<<<<<
----------------------------------------------------------------------------
|                  |     Average      |     Std.Dev      |     Std.Err      |
----------------------------------------------------------------------------
|    Time (ps)     |   15000.000000   |   2891.081113    |    91.378334     |
----------------------------------------------------------------------------
|    RMSD (nm)     |     0.388980     |     0.038187     |     0.001207     |
----------------------------------------------------------------------------
```

加`--json`时只向stdout输出严格JSON，抑制默认文本表；`-o`仍按原逻辑写文本表，不写JSON文件。`files[].columns[]`依次给出`column_index`、`legend`（原始表头）、`average`、`std_dev`、`std_err`，NaN/±Inf写作`null`。

```bash
dit xvg_ave -f rmsd.xvg --json
dit xvg_ave -f rmsd.xvg --json -o rmsd_ave.txt
```



### xvg_show_distribution

呈现数据的分布，默认是展示数据列的distribution。如果将`-m`设置为`pdf`，则呈现Kernel Density Estimation；如果是`cdf`，则呈现的是Cumulative kernel Density Estimation。

```bash
dit xvg_show_distribution -f gyrate.xvg -c 1,2 
```

![dit_xvg_show_distribution_matplotlib](static/dit_xvg_show_distribution_matplotlib.png)



```bash
dit xvg_show_distribution -f gyrate.xvg -c 1,2 -m pdf -eg plotly
```

![dit_xvg_show_distribution_plotly](static/dit_xvg_show_distribution_plotly.png)



```bash
dit xvg_show_distribution -f gyrate.xvg -c 1,2 -m cdf -eg gnuplot
```

![dit_xvg_show_distribution_gnuplot](static/dit_xvg_show_distribution_gnuplot.png)



### xvg_show_stack

对于选择的数据列，绘制堆积折线图。

```bash
dit xvg_show_stack -f dssp_sc.xvg -c 2-7 -xs 0.001 -x "Time (ns)"
```

![dit_xvg_show_stack](static/dit_xvg_show_stack.png)



### xvg_show_scatter

选择两列或者三列数据（第三列用于着色），绘制散点图。

```bash
dit xvg_show_scatter -f gyrate.xvg -c 1,2,0 -zs 0.001 -z "Time(ns)" -eg plotly --x_precision 2 --y_precision 2
```

![dit_xvg_show_scatter_plotly](static/dit_xvg_show_scatter_plotly.png)

这里虽然选择的是第0列（时间），但是在散点图中，其为着色的数据，也即被认为是第三个数据维度，故而对其的调整要应用`-zs 0.001 -z Time(ns)`。



### xvg_energy_compute

此命令同时也存在于以前的DIT版本中，可前往参考。

分子间相互作用，如果用基于相互作用原理的方法计算的话（相互作用能 = 复合物能量 - 分子A能量 - 分子B能量），这个命令可以帮你快速执行这一过程。

输入三个文件，复合物能量文件、分子A能量文件、分子B能量文件；每个文件应包含且只包含五列数据（时间、LJ(SR)、Disper.corr.、Coulomb(SR)、Coul.recip.），顺序也要正确。这个脚本会读入这三个文件，然后执行计算，输出计算结果到xvg文件。

```bash
dit xvg_energy_compute -f prolig.xvg pro.xvg lig.xvg -o results.xvg
```

当然现在我不太建议你用这个方法了。比较推荐你设置能量组，增大cutoff直接rerun，得到的数据似乎还更准确一些。



### xvg_box_compare

跟`xvg_compare`类似，`xvg_box_compare`也是进行数据比较的。此命令会将用户选中的数据列以小提琴图和散点图的形式呈现出来。

```bash
dit xvg_box_compare -f gyrate.xvg -c 1,2,3,4 -l Gyrate Gx Gy Gz -z "Time(ns)" -zs 0.001
```

![dit_xvg_box_compare_matplotlib](static/dit_xvg_box_compare_matplotlib.png)



```bash
dit xvg_box_compare -f gyrate.xvg -c 1,2,3,4 -l Gyrate Gx Gy Gz -z "Time(ns)" -zs 0.001 -eg plotly
```

![dit_xvg_box_compare_plotly](static/dit_xvg_box_compare_plotly.png)



```bash
dit xvg_box_compare -f gyrate.xvg -c 1,2,3,4 -l Gyrate Gx Gy Gz -z "Time(ns)" -zs 0.001 -eg gnuplot -ymin 2
```

![dit_xvg_box_compare_gnuplot](static/dit_xvg_box_compare_gnuplot.png)



如果想要不显示散点图，只需要设置`-m withoutScatter`即可：

```bash
dit xvg_box_compare -f gyrate.xvg -c 1,2,3,4 -l Gyrate Gx Gy Gz -z "Time(ns)" -zs 0.001 -m withoutScatter 
```

![dit_xvg_box_compare_matplotlib](static/dit_xvg_box_compare_matplotlib2.png)





### xvg_combine

此命令用于从多个xvg文件中读取数据并按照用户的选择组合成一个新的xvg文件。

```bash
dit xvg_combine -f RMSD.xvg Gyrate.xvg -c 0,1 1 -l RMSD Gyrate -x "Time(ps)"
```



### xvg_ave_bar

我们假设这样一个场景：你模拟了三个不同的配体分别与蛋白的相互作用，每一个体系都进行了三次平行模拟，这样你就一共有9个模拟轨迹，相应的有9个蛋白与配体的氢键数量随时间变化的xvg文件。现在咱们需要把每一个模拟体系的稳定时期的平均氢键数量计算出来，然后做体系之间的比较。

按照通常的做法，我们需要先对每一个xvg文件中稳定时期的氢键数目求个平均值，一共有9个平均值。然后把同样体系的三次平行的平均值再求个平均，以及误差。最后把三个体系的平均值和误差作成柱状图。

```bash
dit xvg_ave_bar -f bar_0_0.xvg,bar_0_1.xvg bar_1_0.xvg,bar_1_1.xvg -c 1,2 -l MD_0 MD_1 -al Hbond Pair -csv hhh.csv -y Number
```

![dit_xvg_ave_bar_matplotlib](static/dit_xvg_ave_bar_matplotlib.png)

上述的命令实现的就是这样的一个需求。其中`-al`参数指定的是X轴的标签，`-csv`可以将计算得到的数据输出到csv文件中。

误差棒/最终误差按副本间标准误计算：`std(各副本均值, ddof=1) / sqrt(副本数)`，不是帧级标准误；单副本时结果为nan。

加`--json`时只向stdout输出严格JSON（`schema_version: 1`），默认两段文本表被抑制，但`--csv`仍写CSV、`-o`/绘图行为不变（不会隐式加`-ns`，脚本中可配合`-ns`）。`groups[]`按组顺序给出`legend`、`files[].columns[]`（`column_index`保留选中的原始列索引，含`-c -1`；另有`legend`、`average`、`std_dev`、`std_err`）和`final[]`（`column_index`、`legend`、`average`、`std_err`），NaN/±Inf写作`null`。`-c`多组仍只取第一组并在stderr告警。

```bash
dit xvg_ave_bar -f bar_0_0.xvg,bar_0_1.xvg bar_1_0.xvg,bar_1_1.xvg -c 1,2 -l MD_0 MD_1 -al Hbond Pair --json -ns
```



### xvg_rama

`gmx rama`命令可以得到蛋白质的二面角(phi和psi)数据，`xvg_rama`命令就是把这样的数据转换成拉式图。

```bash
dit xvg_rama -f rama.xvg
```

![dit_xvg_rama](static/dit_xvg_rama.png)



### xpm_show

此命令支持五种绘图引擎(matplotlib, term, plotly, gnuplot, plotext)，也有四种绘图模式(imshow, pcolormesh, 3d, contour)。matplotlib和term支持四种模式（`imshow`为省略`-m`时的默认模式，另有`pcolormesh`、`3d`、`contour`）；plotly支持三种（`pcolormesh`为默认模式，另有`3d`、`contour`）；gnuplot支持三种（`imshow`为默认模式，另有`3d`、`contour`，显式指定`-m pcolormesh`时实际按`imshow`绘制）；plotext就没有模式可以选择了，也只能绘制尺寸较小的图片。对于matplotlib和term，`-m`只接受`pcolormesh`、`3d`和`contour`，不能写成`-m imshow`（会被argparse以invalid choice拒绝，exit 2）。

对于**Discrete**类型的xpm文件，matplotlib的imshow，以及plotly和gnuplot的pcolormesh模式都是使用xpm本身的颜色进行绘图。对于**Continuous**类型的xpm文件，则是都调用colormap进行着色。colormap可以在命令行里进行设置，也可以通过各自绘图引擎的格式控制进行设置。

用户可以对数据进行插值，一般是对Continuous类型的xpm图片进行插值，但是DIT并不做限制，因而需要**用户自己保证出图的物理意义**。对于matplotlib的imshow，使用的插值方式是imshow函数内置的插值方式，不知道写什么参数的话，随便赋值，比如说`-ip hhh`，出来的报错信息里就会列出你当前matplotlib的imshow函数支持哪些插值方式。对于其它的模式，则使用scipy的RectBivariateSpline进行插值，同时用户还可以通过`-ipf`设置插值倍数。

DIT还支持使用`-xmin`、`-xmax`、`-ymin`、`-ymax`对图片进行切割，只显示被选中的区域。注意这里赋值使用的是图片横竖像素的index。

```bash
dit xpm_show -f DSSP.xpm -xmin 1000 -xmax 2001
```

![dit_xpm_show_dssp](static/dit_xpm_show_dssp.png)

```bash
dit xpm_show -f fel.xpm
```

![dit_xpm_show_fel](static/dit_xpm_show_fel.png)

```bash
dit xpm_show -f fel.xpm -cmap Blues_r -ip bilinear
```

![dit_xpm_show_fel2](static/dit_xpm_show_fel2.png)

```bash
dit xpm_show -f fel.xpm -m pcolormesh -ip linear -ipf 5 -cmap Greys_r
```

![dit_xpm_show_fel3](static/dit_xpm_show_fel3.png)

```bash
dit xpm_show -f fel.xpm -m 3d --x_precision 1 --y_precision 2 --z_precision 0 -cmap summer --colorbar_location bottom 
```

![dit_xpm_show_fel4](static/dit_xpm_show_fel4.png)

```bash
dit xpm_show -f fel.xpm -m contour -cmap jet 
```

![dit_xpm_show_fel5](static/dit_xpm_show_fel5.png)

```bash
dit xpm_show -f fel.xpm -eg plotly -m 3d -cmap spectral
```

![dit_xpm_show_fel6](static/dit_xpm_show_fel6.png)

```bash
dit xpm_show -f fel.xpm -eg gnuplot -m 3d
```

![dit_xpm_show_fel7](static/dit_xpm_show_fel7.png)


DIT v0.6.0开始还支持用户自定义刻度数目，例如我们将XY轴的刻度设置为5，同时将第三数据维度，也即这里的colorbar的刻度也设置成5：

```bash
dit xpm_show -f dccm.xpm --x_numticks 5 --y_numticks 5 --z_numticks 5 -zmin -1
```

![dit_xpm_show_fel7](static/dit_xpm_show_8.png)


### xpm2csv

此命令将xpm数据以（X, Y, Z）的格式转换为csv文件。

```bash
dit xpm2csv -f fel.xpm -o fel.csv
```



### xpm2dat

此命令将xpm数据转换成M*N的dat文件。

```bash
dit xpm2dat -f fel.xpm -o fel.dat
```



### xpm_diff

对两个相同尺寸相同物理含义的xpm图片进行**减**的操作，以获得两个图片的差值。比如说可以用于呈现模拟前后残基接触矩阵的差异，或者比较不同DSSP的差异。

```bash
dit xpm_diff -f DCCM0.xpm DCCM1.xpm -o DCCM0-1.xpm
```



### xpm_merge

因着某些XPM矩阵图是沿对角线对称的，有的时候需要将两张不同xpm矩阵图沿对角线一半一半拼接起来以节省篇幅。此命令可以将两个相同尺寸，相同X和Y轴的xpm图片进行一半一半的对角线拼接。

```bash
dit xpm_merge -f DCCM0.xpm DCCM1.xpm -o DCCM0-1.xpm
```



### dat_show

此命令读取cpptraj生成的`.dat`文件，并用折线图展示其中的数据列。支持的数据包括一维数值序列（如RMSD）、多列数据表（如距离、逐残基统计量）以及包含字符串列的氢键平均表（如`hbavg.dat`）。

`.dat`文件中的列索引从0开始，其中第0列是X列，不能被`-c`选中。可以用`-c`为每个输入文件分别指定要展示的列，写法如`-c 1,2`；每个文件对应一组，组之间用空格分隔（如两个文件：`-c 1 1,2`）。如果不指定`-c`，则展示每个文件中所有数值型的Y列。

第0列通常是frame号，**不一定是时间**。如果需要时间轴，可以用`-xs`与`-xp`对X值做缩放与平移（例如每帧0.001 ns时可用`-xs 0.001`），或者让cpptraj直接输出time列。

DIT暂不支持cpptraj `write noxcol`（首列不是已知的X列）、pairwise `#F1 F2`以及`write invert`写出的数据。其中前两种格式会在解析时明确报错；`write invert`无法被自动检测，请不要将其当作普通数据列绘制。

当`.dat`文件的第0列不是数值列时（如氢键平均表中的acceptor、donor等字符串列），DIT将使用从1开始的行号作为X值，此时X轴的默认标签为`Index`。矩阵类型的`.dat`文件不能使用此命令绘制，请使用`dat_matrix`。

`-smv`参数可以展示移动平均，`-smv CI`会同时展示置信区间，`-smv SD`会同时展示±1×标准差的带，`-smv SE`会同时展示±1×标准误的带，`-smv origin`会同时展示原始数据；`-smv CI`、`-smv SD`、`-smv SE`只画滑动平均与对应的带，不叠加原始数据背景。其余参数如`-b`、`-e`、`-dt`、`-xs`、`-ys`、`-xp`、`-yp`、`-l`等与`xvg_compare`一致。

```bash
dit dat_show -f rmsd.dat
dit dat_show -f dist.dat -c 1,2 -ns -o dist.png
dit dat_show -f hbavg.dat -c 4
dit dat_show -f rmsd.dat dist.dat -c 1 1 -l RMSD Dist
dit dat_show -f rmsd.dat -c 1 -smv CI -ws 50 -cf 0.90
```

`--csv`可以将展示的数据以**长格式**导出为csv文件。默认情况下csv的表头为`legend,x,y`，每行是一个数据点；`-smv CI`、`-smv SD`、`-smv SE`时表头为`legend,x,mvave,high,low`，`-smv origin`时表头为`legend,x,mvave,origin`。

```bash
dit dat_show -f rmsd.dat --csv rmsd.csv
```



### dat_matrix

此命令读取cpptraj生成的`.dat`矩阵文件，并绘制为热图。支持两种矩阵格式：一种是稠密矩阵（表头为行标签加数值型的列标签，数据为N*N的矩阵），另一种是长格式矩阵（三列`i j value`，或表头形如`#Res Res value`）。

热图默认使用`imshow`模式，matplotlib和term还支持`pcolormesh`、`3d`、`contour`模式；plotly支持`pcolormesh`（默认）、`3d`、`contour`；gnuplot支持`imshow`（默认）、`3d`、`contour`。plotext引擎不支持此命令。注意`imshow`是matplotlib的默认模式，通过**不指定`-m`**来使用，CLI不会显式接受`-m imshow`。

用户可以通过`-cmap`设置colormap，通过`-zmin`、`-zmax`设置colorbar的范围，通过`-xmin`、`-xmax`、`-ymin`、`-ymax`（像素索引）对矩阵进行切割，并通过`-ip`、`-ipf`进行插值。`-ip`用于matplotlib的`imshow`模式时会直接使用imshow内置的插值方式，用于其它模式或引擎时使用`linear`、`cubic`、`quintic`三种插值方式。

```bash
dit dat_matrix -f matrix.dat
dit dat_matrix -f uumatrix.dat -cmap jet
dit dat_matrix -f rmsd.dat -m pcolormesh -cmap solar
dit dat_matrix -f rmsd.dat -m 3d -x Frame -y Frame -z RMSD
dit dat_matrix -f fel.dat -m contour -ip linear -ipf 5
dit dat_matrix -f rmsd.dat -eg plotly -m 3d -cmap spectral
```

`--csv`可以将矩阵以`x,y,z`的长格式导出为csv文件。

```bash
dit dat_matrix -f rmsd.dat --csv matrix.csv
```



### agr_show

此命令读取cpptraj生成的Grace格式文件（`.agr`或`.xmgr`），并用折线图展示其中的数据集。Grace文件中可以包含多个数据集，每个数据集对应图中的一条线。数据集序号从1开始，因此`-c 1,3`表示展示第1个和第3个数据集。

可以用`-c`为每个输入文件分别指定要展示的数据集，写法如`-c 1,3`；每个文件对应一组，组之间用空格分隔（如两个文件：`-c 1 1`）。如果不指定`-c`，则展示每个文件中的所有数据集。数据集的图例默认取其Grace文件中的legend，若没有legend则使用`set N`；当输入多个文件时，图例后面会追加文件名。

`-smv`参数可以展示移动平均（`-smv CI`同时展示置信区间，`-smv SD`同时展示±1×标准差的带，`-smv SE`同时展示±1×标准误的带，`-smv origin`同时展示原始数据；`-smv CI`、`-smv SD`、`-smv SE`不叠加原始数据背景），其余参数如`-b`、`-e`、`-dt`、`-xs`、`-ys`、`-xp`、`-yp`、`-l`等与`dat_show`一致。

```bash
dit agr_show -f ac.agr
dit agr_show -f ac.agr -c 1,3 -ns -o ac.png
dit agr_show -f ac.agr -x Frame -y ACF -t Autocorrelation
dit agr_show -f ac.agr ac2.agr -c 1 1 -l ACF1 ACF2
dit agr_show -f ac.agr -c 1 -smv CI -ws 10 -cf 0.90
```

`--csv`可以将展示的数据以**长格式**导出为csv文件。默认情况下csv的表头为`legend,x,y`；如果所选数据集带有yerror，则表头为`legend,x,y,yerror`，没有yerror的数据集该列留空。`-smv CI`、`-smv SD`、`-smv SE`时表头为`legend,x,mvave,high,low`，`-smv origin`时表头为`legend,x,mvave,origin`。

```bash
dit agr_show -f ac.agr --csv ac.csv
```



### web

`dit web` 在本机启动浏览器工作台，把选择文件、填写参数、出图和下载结果放到同一个页面里，适合不熟悉 CLI 的用户，也可以当作命令行的参数探索器。

完整的安装、启动选项、界面说明、出图流程、输出格式、样式编辑、目录与安全注意事项，见[完整的 Web 使用教程](web.html)。



### mdp_gen

此命令可以提供简单生物体系模拟常见的gromacs的mdp控制文件。

```bash
dit mdp_gen 
dit mdp_gen -o nvt.mdp
```



### show_style

此命令会生成不同绘图引擎的格式控制文件。可以通过`-eg`指定绘图引擎，默认给出的是DIT默认使用的格式控制文件。也可以通过`-o`参数生成DIT内置的其它格式控制文件。用户只需要将自己调整过的格式控制文件放置在当前的工作目录，DIT启动之后就会加载该文件到对应的引擎并应用到绘图上。

`dit show_style -h`命令的信息中给出了一些可供参考的调整格式的网页链接或者格式模板，用户可以参考。

```bash
dit show_style
dit show_style -eg plotly
dit show_style -eg gnuplot 
dit show_style -eg plotly -o dit_plotly.json
```



### find_center

`find_center`命令主要用于寻找gro文件中组分的几何中心。
用户可以通过指定索引文件和索引组以寻找特定组的几何中心。如果参数中不包括索引文件，则默认寻找整个gro文件所有原子的几何中心。
`-m AllAtoms`参数表示在所有原子中寻找距离指定原子组几何中心最近的原子，而不是只在指定组内寻找；几何中心本身仍由指定组计算。有的时候，距离指定原子组的几何中心最近的原子不一定出现在该组中，所以加了这么个参数。

```bash
dit find_center -f test.gro
dit find_center -f test.gro index.ndx
dit find_center -f test.gro index.ndx -m AllAtoms
```



### dccm_ascii

`gmx covar`命令支持以`-ascii`的方式导出协方差矩阵的数据，此命令可以读入该数据并生成动态互相关矩阵的xpm文件。

```bash
dit dccm_ascii -f covar.dat -o dccm.xpm
```



### dssp

该命令和DIT v0.4.8中的`dssp`命令完全不同，该命令读取GROMACS2023的`dssp`命令生成的dat文件，并处理成GROMACS2022及更老版本中常见的DSSP输出：一个`.xpm`文件和两个`.xvg`文件（`<base>_sc.xvg`记录各二级结构随时间的残基数，`<base>_residue.xvg`记录各残基在各二级结构中的帧数统计）。`-o`用于指定输出文件名，DIT会去掉其扩展名作为`<base>`并保留文件名中的其它点，例如`-o run.1.xpm`会生成`run.1.xpm`、`run.1_sc.xvg`和`run.1_residue.xvg`；不指定`-o`时`<base>`为`dit_dssp_gmx2023`。如果三个输出中任一已存在，DIT会统一使用`<base>_<timestamp>`作为三个输出的共同基名（冲突仍存在时再追加计数），不会只给个别文件改名。

```bash
dit dssp -f dssp.dat -o dssp.xpm
dit dssp -f dssp.dat -c 1-42,1-42,1-42 -b 1000 -e 2001 -dt 10 -x "Time (ps)"
```



### ndx_add

有的时候需要给index索引文件添加一个新的组，这里DIT可以通过`-c`和`-al`参数，给gmx的index文件新增一个组。

```bash
dit ndx_add -f index.ndx -o test.ndx -al lig -c 1-10
dit ndx_add -al lig mol -c 1-10-3,11-21 21-42
```



### ndx_split

将一个index索引组均匀切分成几个组。

```bash
dit ndx_split -f index.ndx -al 1 2
dit ndx_split -f index.ndx -al Protein 2
dit ndx_split -f index.ndx -al Protein 2 -o test.ndx
```



### ndx_show

读取`.ndx`索引文件，打印其中每个索引组的编号、组名和原子数。组编号从`0`开始计数；使用`-f/--input`指定文件，可以一次指定多个`.ndx`文件，DIT会按顺序依次打印。该命令只打印结果，不生成文件。

```bash
dit ndx_show -f index.ndx
```



## 绘图样式

除了上文提到的可以通过命令行参数进行部分绘图样式的调整（X和Y的精度、colormap颜色和位置、legend位置等），每种绘图引擎还有些独立的样式控制方式。

对于各个绘图引擎，可以通过`dit show_style`命令得到对应的DIT默认的格式控制文件。将自己调整过的格式控制文件放置在当前工作目录，DIT就会自动读取并应用。

### matplotlib

matplotlib支持使用mplstyle文件进行格式控制，请参考：https://matplotlib.org/stable/tutorials/introductory/customizing.html#the-matplotlibrc-file 。以下是DIT中默认的mplstyle：

```bash
## Matplotlib style for DuIvyTools
## https://matplotlib.org/stable/tutorials/introductory/customizing.html#the-matplotlibrc-file

axes.labelsize:     12
axes.linewidth:     1
xtick.labelsize:    12
ytick.labelsize:    12
ytick.left:         True
ytick.direction:    in
xtick.bottom:       True
xtick.direction:    in
lines.linewidth:    2
legend.fontsize:    12
legend.loc:         best
legend.fancybox:    False
legend.frameon:     False
font.family:        Arial
font.size:          12
image.cmap:         coolwarm
image.aspect:       auto # for fitting into axes
# figure.figsize:     8, 6
figure.dpi:         100
savefig.dpi:        300
axes.prop_cycle:    cycler('color', ['38A7D0', 'F67088', '66C2A5', 'FC8D62', '8DA0CB', 'E78AC3', 'A6D854', 'FFD92F', 'E5C494', 'B3B3B3', '66C2A5', 'FC8D62'])
```

用户可以通过在mplstyle文件中设置这些参数的取值或者根据上述链接增加新的参数来控制matplotlib引擎出图的样式。

下面对其中部分默认参数做简单的解释：

`legend.loc`：当`-legend_location`为默认设置的时候，用户可以通过此文件的此参数控制legend的位置，默认的best会让绘图引擎自动选择legend的位置。用户可以根据https://matplotlib.org/stable/api/_as_gen/matplotlib.pyplot.legend.html的说明自行设置legend的位置，比如设置成`upper right`。

`axes.prop_cycle`参数后面定义了绘图引擎默认的颜色循环，也即折线图、堆积折线图等图所使用的颜色。如果用户想要修改折线图的颜色，除了直接使用matplotlib的出图GUI的设置进行修改，还可以在这里自行定义。比如说我的图上有三条折线并且我想要调整它们的颜色，则只需要将前三个颜色值修改一下即可。



### plotly

plotly就厉害了，**基本上所有呈现在你眼前的东西都可以通过template文件修改**。实际上其template文件就是记录了参数和取值的json文件。

一些自定义plotly样式的信息：https://plotly.com/python/reference/index/. 一些可能可用的templates文件: https://github.com/AnnMarieW/dash-bootstrap-templates/tree/main/src/dash_bootstrap_templates/templates 。

DIT的plotly默认样式文件较长，这里就不直接列出了，只在下面做一点点简单的介绍。

plotly的格式控制json文件主要分为两块：data和layout。

```json
{
  "data":{
    ...
  },
  "layout": {
    ...
  }
}
```

其中data里面记录的是对应于每一种绘图类型的样式控制，layout里面记录的则是整体的一些样式。

比如关于data里面contour类型的图的样式控制如下：

```json
        "contour": [
            {
                "showscale": true,
                "colorbar": {
                    "outlinewidth": 0,
                    "ticks": "",
                    "x": 1.02,
                    "y": 0.02,
                    "xanchor": "left",
                    "yanchor": "bottom",
                    "len": 0.50,
                    "lenmode": "fraction",
                    "title": {
                        "side": "right"
                    }
                },
                "type": "contour"
            }
        ],
```

比如这里定义了一大段关于colorbar的设置，包括其位置和长度等。

一个重要的问题：我怎么知道该有哪些参数又有哪些取值呢？

首先，可以去查plotly关于contour的文档，https://plotly.github.io/plotly.py-docs/generated/plotly.graph_objects.Contour.html，其中就有关于各个参数的介绍等等信息；其次，你可以随便新增一个参数和取值，然后运行，得到的报错信息里面就会给你列出所有可能的取值以及相关的信息。

还有layout的示例：

```json
"layout": {
        "showlegend": true,
        "legend_orientation": "v",
        "legend": {
            "x": 1.0,
            "y": 1.0,
            "xanchor": "left",
            "yanchor": "top",
            "bgcolor": "rgba(0,0,0,0)"
        },
        "colorway": [
            "#38A7D0",
            "#F67088",
            "#66C2A5",
            "#FC8D62",
            "#8DA0CB",
            "#E78AC3",
            "#A6D854",
            "#FFD92F",
            "#E5C494",
            "#B3B3B3",
            "#66C2A5",
            "#FC8D62"
        ],
        "font": {
            "family": "Arial, Times New Roman",
            "size": 18,
            "color": "#2a3f5f"
        },
        "title": {
            "x": 0.05
        },
        "xaxis": {
            "automargin": true,
            "linecolor": "black",
            "linewidth": 2,
            "title": {
                "standoff": 15
            },
            "mirror": true,
            "ticks": "",
            "showline": true
        },
        "yaxis": {
            "automargin": true,
            "linecolor": "black",
            "linewidth": 2,
            "title": {
                "standoff": 15
            },
            "mirror": true,
            "ticks": "",
            "showline": true
        },
        "paper_bgcolor": "white",
        "plot_bgcolor": "white",
        "polar": {
            "angularaxis": {
                "gridcolor": "white",
                "linecolor": "black",
                "ticks": ""
            },
            "bgcolor": "white",
            "radialaxis": {
                "gridcolor": "white",
                "linecolor": "black",
                "ticks": ""
            }
        },
        "scene": {
            "xaxis": {
                "backgroundcolor": "white",
                "linecolor": "black",
                "linewidth": 2,
                "showline": true,
                "showbackground": true,
                "ticks": "",
                "zerolinecolor": "white",
                "tickfont": {
                    "size": 14,
                    "family": "Arial, Times New Roman"
                }
            },
            "yaxis": {
                "backgroundcolor": "white",
                "linecolor": "black",
                "linewidth": 2,
                "showline": true,
                "showbackground": true,
                "ticks": "",
                "zerolinecolor": "white",
                "tickfont": {
                    "size": 14,
                    "family": "Arial, Times New Roman"
                }
            },
            "zaxis": {
                "backgroundcolor": "white",
                "linecolor": "black",
                "linewidth": 2,
                "showline": true,
                "showbackground": true,
                "ticks": "",
                "zerolinecolor": "white",
                "tickfont": {
                    "size": 14,
                    "family": "Arial, Times New Roman"
                }
            }
        },
```

这里简单地介绍下各个重要的参数：

`legend`表示的自然就是legend的位置了，`colorway`表示的是颜色循环，要修改折线图等图的颜色可以在这里进行。`xaxis`和`yaxis`自然就是X和Y周的信息了。`scene`中的`xaxis`、`yaxis`和`zaxis`表示的是3维图中的X、Y和Z轴信息。

总的来说，plotly的格式自由度是最高的，当然调整出一张漂亮的图还是需要用户对plotly有一些了解。



#### 自包含 HTML

plotly 引擎除了在浏览器中显示交互图，还可以把图保存为一个自包含的 HTML 文件：plotly.js 会嵌入文件中，因此该文件可以离线打开、单独转发或归档。

```bash
dit xvg_compare -f energy.xvg -c 1,3 -eg plotly -o energy.html
dit xpm_show -f fel.xpm -eg plotly -m 3d -o fel.html
```

`-o` 应使用 `.html` 后缀（不写后缀时会自动补 `.html`，写成其他后缀会报错）。文件在任意现代浏览器中打开后都可以缩放、平移和查看数据点；若不想同时弹出浏览器窗口，可再加 `-ns`。



### gnuplot

Gnuplot，顶牛的一款科研绘图软件，开源软件的一个成功范例。

Gnuplot的所有东西都可以通过它的输入脚本进行调整，DIT也支持直接输出绘图的gnuplot脚本。因而，用户可以直接修改gnuplot脚本来精调图片。

DIT本身只对gnuplot设置了非常简单的信息：

```gnuplot
# define line styles
set style line 1 lt 1 lc rgb "#38A7D0"
set style line 2 lt 1 lc rgb "#F67088"
set style line 3 lt 1 lc rgb "#66C2A5"
set style line 4 lt 1 lc rgb "#FC8D62"
set style line 5 lt 1 lc rgb "#8DA0CB"
set style line 6 lt 1 lc rgb "#E78AC3"
set style line 7 lt 1 lc rgb "#A6D854"
set style line 8 lt 1 lc rgb "#FFD92F"
set style line 9 lt 1 lc rgb "#E5C494"
set style line 10 lt 1 lc rgb "#B3B3B3"
set style line 11 lt 1 lc rgb "#66C2A5"
set style line 12 lt 1 lc rgb "#FC8D62"
# define palette
set palette defined ( 0 '#2166AC',\
                    1 '#4393C3',\
                    2 '#92C5DE',\
                    3 '#D1E5F0',\
                    4 '#FDDBC7',\
                    5 '#F4A582',\
                    6 '#D6604D',\
                    7 '#B2182B' )

set term pngcairo enhanced truecolor font "Arial, 14" fontscale 1 linewidth 2 pointscale 1 size 1400,1000
```

如果用户需要修改线型（颜色，款式等）和colormap的颜色，可以直接在这个格式控制文件里面修改。

关于一些可用的gnuplot样式设置，可以参考：

- https://github.com/hesstobi/Gnuplot-Templates
- https://github.com/Gnuplotting/gnuplot-palettes

目前DIT对gnuplot的调用还不是很理想，绘图数据和绘图样式部分还杂糅在一起。现今似乎还没有特别理想的从python中调用gnuplot的库，未来可能打算自己整一个。希望到时候，能对DIT中的这部分代码有一个比较好的改进。



### plotext

plotext已经是我能找到的较好的可以进行命令行绘图的工具了，支持格式调整？不太可能。要是觉得不好看，把眼镜摘掉，可能图看起来就会好一些……



### term

`term` 是五种绘图引擎中的终端内联图像引擎。它复用 matplotlib 的绘图类（因而也使用 DIT.mplstyle 样式），把图像直接渲染到当前终端，不打开 GUI 窗口；与 `plotext` 输出的字符图不同，`term` 输出的是真正的图像。

```bash
dit xvg_show -f rmsd.xvg -eg term
dit xpm_show -f fel.xpm -eg term
```

它支持三种终端图形协议，并通过终端自身的身份变量自动探测：

- **Kitty graphics**：Kitty、WezTerm、Ghostty
- **iTerm2 OSC 1337 inline image**：iTerm2、Warp
- **Sixel**：Windows Terminal 1.22+、foot、mlterm、yaft、contour，以及 `TERM` 中含 `sixel` 的终端

普通的 `TERM=xterm` 不会被当作一定支持 Sixel。探测只读取终端身份变量，不新增任何 `DIT_*` 环境变量，也不需要用户设置环境变量。

使用 `-o` 时，`term` 会先保存文件，再在终端中显示；使用 `-ns` 时不显示，若同时指定 `-o` 则只保存文件。标准输出不是终端，或终端不支持上述协议时，DIT 会明确报错，并提示改用其他引擎或 `-o` 保存文件；**没有 ANSI 字符画回退**。

iTerm2 与 Warp 的编码按协议规范实现，并通过协议级测试，但维护者没有对应的实机环境，标记为**未实测**。Windows Terminal 目前只做基础光标处理。



## 程序模块

DIT v0.5.0 以前的版本中，基本上每个命令就是单独的一个类，杂糅了命令的逻辑与绘图的部分在里面，同时还交织了用户参数的解析，基本上很难另外编程去调用，除了原本文件解析的模块。在DIT v0.5.0的版本中，这个问题得到了一定的改善。首先是绘图完全独立了出来，命令逻辑虽然不可避免地需要处理用户参数，但是现在有了统一的用户参数接口，所以也还算方便。命令的帮助也放弃了原来的独立模块思路，转而使用类的doc来实现，这样的话新增命令会方便很多。

**文件解析**

支持xvg、xpm、ndx、mdp、pdb以及gro文件的简单解析，得到一个文件类。

```python
from DuIvyTools.DuIvyTools.FileParser import   xvgParser,xpmParser,groParser,pdbParser,ndxParser,mdpParser
```

**绘图引擎**

五种绘图引擎（matplotlib、term、plotly、gnuplot、plotext），主要实现了折线图、散点图、热力图等绘图方式，后续可能会视情况继续增加绘图种类。

```python
from DuIvyTools.DuIvyTools.Visualizer import Visualizer_matplotlib
```

**命令模块**

每一个命令都是一个类，用于处理命令逻辑和调用相应的绘图模块等。想要自己调用命令类可能会有些难，需要自己构造用户参数parm类才行，不如直接命令行里调用DIT了。



## Cite DuIvyTools


> DuIvyTools目前是基于GPLv3协议开源的，同时也已申请软件著作权。
>
> 我欢迎大家在日常工作中使用和修改，但**不得以任何理由使用DuIvyTools牟利**，包括但不限于付费获取、商业使用等等。

Cite DuIvyTools by：

[![](https://zenodo.org/badge/DOI/10.5281/zenodo.6339993.svg)](https://doi.org/10.5281/zenodo.6339993)

### 引用记录

以下记录来自 Google Scholar 的引用提醒邮件，**统计截至 2026-12-16**（最近一封提醒邮件发于 2026-12-11），共 **127 篇**。提醒邮件只覆盖 Google Scholar 能索引到的提及，因此这是一个下限，不是完整的引用统计。

下图按引用提醒邮件的到达月份累计（不是论文出版月份）：

![DuIvyTools 引用按月累计](static/dit_citations_cumulative_by_month.png)

对外整理的引用数据见 [引用数据 CSV](static/citations/duivytools_citations.csv)（标题、作者、期刊、出版年、DOI、链接与提醒月份）。下面的完整列表与 CSV 一致；作者与期刊中过长的部分由 Google Scholar 截断（显示为 `…`）。

**完整引用列表（127 条）**

<table>
<thead><tr><th>#</th><th>Year</th><th>Title</th><th>Authors</th><th>Journal</th><th>Link</th></tr></thead>
<tbody>
<tr><td>1</td><td>2023</td><td>Structural and functional changes on polyhydroxy alcohol-mediated curing pork myofibrillar protein: Experimental and molecular simulation investigations</td><td>L Liu, Y Zhou, Y Liu, J Wan, Q Zhu, S Bi, M Zhou…</td><td>Food Research International</td><td><a href="https://www.sciencedirect.com/science/article/pii/S0963996923005574">Link</a></td></tr>
<tr><td>2</td><td>2023</td><td>Design, synthesis, and evaluation of novel benzoylhydrazone derivatives as Nur77 modulators with potent antitumor activity against hepatocellular carcinoma</td><td>F He, J Chen, T Zhao, Q Wu, N Yin, X Wang, Y Zhong…</td><td>Journal of Enzyme Inhibition …</td><td><a href="https://doi.org/10.1080/14756366.2023.2227777">DOI</a></td></tr>
<tr><td>3</td><td>2023</td><td>Exploring insecticidal properties and acetylcholinesterase inhibition by three plant essential oils against the cheese skipper Piophila casei (Diptera: Piophilidae)</td><td>S Bi, L Liu, M Jia, B Feng, J Wan, Y Zhou, Y Liu, J Liu…</td><td>Industrial Crops and …</td><td><a href="https://www.sciencedirect.com/science/article/pii/S0926669023009639">Link</a></td></tr>
<tr><td>4</td><td>2023</td><td>Topology-and size-dependent binding of DNA nanostructures to the DNase I</td><td>Y Xu, ZS Yan, YQ Ma, HM Ding</td><td>International Journal of Biological Macromolecules</td><td><a href="https://www.sciencedirect.com/science/article/pii/S0141813023056027">Link</a></td></tr>
<tr><td>5</td><td>2024</td><td>In silico development of a novel anti-mutation, multi-epitope mRNA vaccine against MPXV variants of emerging lineage and sub-lineages by using immunoinformatics …</td><td>C Tan, J Zhou, A Wu, C Li</td><td>Journal of Biomolecular Structure and Dynamics</td><td><a href="https://doi.org/10.1080/07391102.2024.2325109">DOI</a></td></tr>
<tr><td>6</td><td>2024</td><td>Development of Multi-epitope mRNA Vaccine against Clostridioides difficile Using Reverse Vaccinology and Immunoinformatics Approaches</td><td>C Tan, T Liu, S Chen, J Zhou, S Zhang, Y Hu, A Wu…</td><td>Synthetic and Systems …</td><td><a href="https://www.sciencedirect.com/science/article/pii/S2405805X24000838">Link</a></td></tr>
<tr><td>7</td><td>2024</td><td>Network pharmacological study and in vitro studies validation-Molecular dynamics simulation of Cistanche deserticola in promoting periodontitis and bone remodeling</td><td>C Shan, Z Wu, Y Xia, X Ji, W Zhang, X Peng, J Zhao</td><td>International …</td><td><a href="https://www.sciencedirect.com/science/article/pii/S1567576924008191">Link</a></td></tr>
<tr><td>8</td><td>2025</td><td>Impacts of Nutlin-3a and exercise on murine double minute 2–enriched glioma treatment</td><td>Y Chen, Z Fan, Z Luo, X Kang, R Wan, F Li, W Lin…</td><td>Neural Regeneration …</td><td><a href="https://journals.lww.com/nrronline/fulltext/2025/04000/impacts_of_nutlin_3a_and_exercise_on_murine_double.29.aspx">Link</a></td></tr>
<tr><td>9</td><td>2024</td><td>Enhanced catalytic performance and pH stability of Streptomyces Laccase Y230R and its degradation of malachite green</td><td>L Bian, S Zhang, T Chang, J Zhang, X Zhu, C Zhang</td><td>International Journal of …</td><td><a href="https://www.sciencedirect.com/science/article/pii/S0141813024049134">Link</a></td></tr>
<tr><td>10</td><td>2024</td><td>Mechanisms of Luteolin Against Gastro-Esophageal Reflux Disease Based on Network Pharmacology, Molecular Docking, and Molecular Dynamics Simulation</td><td>X Wang, C Yan, T Wang, Y Li, Z Zheng</td><td>Cell Biochemistry and Biophysics</td><td><a href="https://doi.org/10.1007/s12013-024-01471-x">DOI</a></td></tr>
<tr><td>11</td><td>2024</td><td>Discovery of urea-based hit compound as novel inhibitor of transforming growth factor-β type 1 receptor: In silico and in vitro studies</td><td>S Liu, Z Wang, X Wang, J Xu, K Yao, R Zhang, C Lu…</td><td>… Chemistry Chemical Physics</td><td><a href="https://pubs.rsc.org/en/content/articlehtml/2024/cp/d4cp02480j">Link</a></td></tr>
<tr><td>12</td><td>2024</td><td>Virtual Screening, Molecular Dynamics, and Mechanism Study of Homeodomain-Interacting Protein Kinase 2 Inhibitor in Renal Fibroblasts</td><td>X Hu, Y Wu, H Ouyang, J Wu, M Yao, Z Chen, Q Li</td><td>Pharmaceuticals</td><td><a href="https://www.mdpi.com/1424-8247/17/11/1420">Link</a></td></tr>
<tr><td>13</td><td>2025</td><td>An integrative analysis reveals cancer risk associated with artificial sweeteners</td><td>J Xie, Y Zhu, Z Yang, Z Yu, M Yang, Q Wang</td><td>Journal of Translational Medicine</td><td><a href="https://doi.org/10.1186/s12967-024-06047-0">DOI</a></td></tr>
<tr><td>14</td><td>2025</td><td>Elucidation of molecular recognition of catecholamine enantiomer by cyclodextrin combined ion mobility spectrometry and theoretical calculation</td><td>J Du, Y Chu, Y Yan, Z Li, CF Ding</td><td>Carbohydrate Polymers</td><td><a href="https://www.sciencedirect.com/science/article/pii/S0144861725000414">Link</a></td></tr>
<tr><td>15</td><td>2025</td><td>Discovery of Fluorescent Probe ABDS-2 for Farnesoid X Receptor Modulator Characterization and Cell-Based Imaging</td><td>X Qiu, W Li, X Li, B Wu, M Dai, Y Xia, G Zhang, Y Bian…</td><td>Analytical Chemistry</td><td><a href="https://doi.org/10.1021/acs.analchem.4c03743">DOI</a></td></tr>
<tr><td>16</td><td>2025</td><td>In Slico Screening and In Vitro Identification of Hyperuricemia-Inhibiting Peptides from Trachurus japonicus</td><td>Z Xu, M Gan, W Guan, F Tian, Y Wang, J Zhang, L Cai</td><td>Foods</td><td><a href="https://www.mdpi.com/2304-8158/14/3/524">Link</a></td></tr>
<tr><td>17</td><td>2025</td><td>Study on the Mechanism of Formononetin Against Hepatocellular Carcinoma: Regulating Metabolic Pathways of Ferroptosis and Cell Cycle</td><td>N Bao, Z Chen, B Li, H Yang, X Li, Z Zhang</td><td>International Journal of Molecular …</td><td><a href="https://www.mdpi.com/1422-0067/26/6/2578">Link</a></td></tr>
<tr><td>18</td><td>2025</td><td>Integrating deep learning and molecular dynamics simulations for FXR antagonist discovery</td><td>Y Yang, Y Huang, H Shen, D Wang, Z Liu, W Zhu, Q Liu</td><td>Molecular Diversity</td><td><a href="https://doi.org/10.1007/s11030-025-11145-2">DOI</a></td></tr>
<tr><td>19</td><td>2025</td><td>The Potential of Siraitia grosvenorii to Promote Bone Regeneration via Modulating Macrophage Polarization: A Network Pharmacology and Experimental Study</td><td>Y Mai, L Huang, Y Qiao, Y Qin, L Wang, H Liao</td><td>International Journal of Molecular …</td><td><a href="https://www.mdpi.com/1422-0067/26/8/3609">Link</a></td></tr>
<tr><td>20</td><td>2025</td><td>Deciphering the mechanism of baicalein in cervical cancer via bioinformatics, machine learning and computational simulations: PIM1 and CDK2 are key target …</td><td>S Wang, C Liu, D Ye, J Qi, Y Xing, J Wang, X Fan, X Li…</td><td>International Journal of …</td><td><a href="https://www.sciencedirect.com/science/article/pii/S0141813025045660">Link</a></td></tr>
<tr><td>21</td><td>2025</td><td>Discovery of 3-(Fluoro-imidazolyl) pyridazine Derivatives as Potent STING Agonists with Antitumor Activity</td><td>H Hou, J Zhou, Q Sui, C Zhang, Z Su, R Cui, B Shan…</td><td>Journal of Medicinal …</td><td><a href="https://doi.org/10.1021/acs.jmedchem.4c01873">DOI</a></td></tr>
<tr><td>22</td><td>2025</td><td>Malvidin Alleviates Lipopolysaccharide-Induced Acute Lung Injury by Modulating JAK2/STAT3 Signaling to Inhibit Macrophage M1 Polarization and Oxidative Stress</td><td>X Mao, X Liu, C Wei, H Tang, F Yin, Z Zhang, K Yu…</td><td>Journal of Agricultural and …</td><td><a href="https://doi.org/10.1021/acs.jafc.5c00077">DOI</a></td></tr>
<tr><td>23</td><td>2025</td><td>Chemoproteomics reveals Ailanthone directly binds to PKM2 to inhibit the progression of Hepatocellular carcinoma</td><td>C Lin, Y Wan, Q Huo, D Liu, X Liu, H Liu, Y Zhang…</td><td>Phytomedicine</td><td><a href="https://www.sciencedirect.com/science/article/pii/S0944711325005240">Link</a></td></tr>
<tr><td>24</td><td>2025</td><td>Rhein Alleviates Cisplatin-Induced Acute Kidney Injury via Downregulation of NOX4-COX2/PGFS Signaling Pathway</td><td>X Yuan, L Long, M Wang, W Chen, B Liang, L Xu…</td><td>Drug Design, Development …</td><td><a href="https://doi.org/10.2147/DDDT.S515409">DOI</a></td></tr>
<tr><td>25</td><td>2025</td><td>Developing Potent and Selective Anticancer Therapy through Chemical Approaches and the Combination of Cationic Amphipathic Oncolytic Peptides</td><td>H Bui Thi Phuong, BL Nguyen, L Huang, TOO Nguyen…</td><td>Journal of Medicinal …</td><td><a href="https://doi.org/10.1021/acs.jmedchem.5c00699">DOI</a></td></tr>
<tr><td>26</td><td>2025</td><td>Ultrasound-assisted extraction of anti-inflammatory actives from corn silk (Zea mays L.): process optimization, machine learning screening, and interaction …</td><td>HF Zhao, SY Han, L Xiao, BK Yu, N Xia, YH Zhang</td><td>Ultrasonics Sonochemistry</td><td><a href="https://www.sciencedirect.com/science/article/pii/S1350417725001993">Link</a></td></tr>
<tr><td>27</td><td>2025</td><td>Assembly and the gating mechanism of the Pel exopolysaccharide export complex PelBC of Pseudomonas aeruginosa</td><td>M Benedens, C Rosales-Hernandez, SAP Straathof…</td><td>Nature Communications</td><td><a href="https://www.nature.com/articles/s41467-025-60605-8">Link</a></td></tr>
<tr><td>28</td><td>2025</td><td>Highly Efficient Biosynthesis of O-(3-Chloro-2-propenyl) hydroxylamine through Structure-Guided Engineering of Deacetylase</td><td>Y Huang, X Li, M Han, J Huang, L Li, S Zou, Y Xue…</td><td>Journal of Agricultural and …</td><td><a href="https://doi.org/10.1021/acs.jafc.5c03751">DOI</a></td></tr>
<tr><td>29</td><td>2025</td><td>Deciphering key residues governing thermostability in Thermomyces lanuginosus lipase through Gibbs free energy-guided engineering</td><td>X Xiang, S Wan, S Zhang, E Zhu, X Lin, N Han</td><td>Enzyme and Microbial Technology</td><td><a href="https://www.sciencedirect.com/science/article/pii/S014102292500122X">Link</a></td></tr>
<tr><td>30</td><td>2025</td><td>Oleic acid inhibits the proliferation, invasion and migration of tongue squamous cell carcinoma cells under high glucose conditions through S100A9-HK2/PKM2-SOD2 …</td><td>Y Ma, R Liu, J Zhan, Y Lai, S Li, W Wang, Y Shao…</td><td>Tissue and Cell</td><td><a href="https://www.sciencedirect.com/science/article/pii/S0040816625003064">Link</a></td></tr>
<tr><td>31</td><td>2025</td><td>Mechanism of Astragaloside-Brucea javanica oil nanoemulsion against oral squamous cell carcinoma through CDK1/MTFR2: Network pharmacology, bioinformatics …</td><td>Y Lai, R Liu, H Shao, J Zhan, Y Ma, L Zhou, Z Wan, S Li…</td><td>PloS one</td><td><a href="https://doi.org/10.1371/journal.pone.0329622">DOI</a></td></tr>
<tr><td>32</td><td>2025</td><td>Hydrophilic deep eutectic solvents endowed lipases excellent dynamic conformation and enhanced the efficiency of medium-and long-chain triglycerides synthesis</td><td>Y Han, H Fang, X Nie, X Zhang, Z Lu, Y Hu, D Tang…</td><td>Food Bioscience</td><td><a href="https://www.sciencedirect.com/science/article/pii/S2212429225015305">Link</a></td></tr>
<tr><td>33</td><td>2025</td><td>Computational identification of potential UNC-51-like kinase 1 inhibitors by an integrated structure-based and molecular dynamics-guided approach</td><td>Z Li, Y Lu, Z Yuan, J He, H Li, Q Yang, Y Wang, B Yin…</td><td>International Journal of …</td><td><a href="https://www.sciencedirect.com/science/article/pii/S0141813025070898">Link</a></td></tr>
<tr><td>34</td><td>2025</td><td>Bisphenol A promotes OSCC progression via GABBR1-mediated MAPK signaling and macrophage polarization: A network toxicology based study</td><td>Q He, A Ma, Z Yang, X Pang, C Li, J Diao, Y Liu, Q Liu…</td><td>… and Environmental Safety</td><td><a href="https://www.sciencedirect.com/science/article/pii/S0147651325011807">Link</a></td></tr>
<tr><td>35</td><td>2025</td><td>Effect of desalination-related pH shift on whey protein structure and digestion: Insights from spectroscopy, molecular dynamics simulation, and peptidomics</td><td>MQ Liu, Y Chen, HF Zhao, YC Qiu, YH Zhang, ZS Mu</td><td>Food Chemistry</td><td><a href="https://www.sciencedirect.com/science/article/pii/S0308814625032285">Link</a></td></tr>
<tr><td>36</td><td>2025</td><td>Molecular insights into α-Lactalbumin–Chlorogenic acid interaction: Peptide design and anti-inflammatory mechanisms</td><td>S Zheng, C Han, T Zhang, X Zeng, W Bao, D Pan, M Tu…</td><td>Food Research International</td><td><a href="https://www.sciencedirect.com/science/article/pii/S096399692501703X">Link</a></td></tr>
<tr><td>37</td><td>2025</td><td>2′, 4′-dihydroxychalcone induces ferroptosis through ERO1A/GPX4 regulatory axis in cholangiocarcinoma</td><td>T Wang, X Zhou, N Wang, Z Su, Y Bi, L Sun, L Liu…</td><td>Phytomedicine</td><td><a href="https://www.sciencedirect.com/science/article/pii/S0944711325008311">Link</a></td></tr>
<tr><td>38</td><td>2025</td><td>Neurotoxic mechanisms of the pesticide myclobutanil: integration of network toxicology, transcriptomics, and molecular simulation</td><td>J Zhou, J Hu, N Tian, Y Zhang, C Shang</td><td>Xenobiotica</td><td><a href="https://doi.org/10.1080/00498254.2025.2550363">DOI</a></td></tr>
<tr><td>39</td><td>2025</td><td>When simulations meet reality: a critical analysis of conformational accuracy in DNA aptamer-target interactions</td><td>Z Chen, Y Yang, S Jiang, Y Liang, Y Chen, L Chai…</td><td>Microchemical Journal</td><td><a href="https://www.sciencedirect.com/science/article/pii/S0026265X25027626">Link</a></td></tr>
<tr><td>40</td><td>2025</td><td>High-Yield Production of Novel C30 Carotenoids with an Artificial Biosynthesis Pathway in Yarrowia lipolytica</td><td>K Zhu, Y Li, C Cao, X Zhu, S Liang, X Zhang, Y Lin</td><td>Journal of Agricultural and Food …</td><td><a href="https://doi.org/10.1021/acs.jafc.5c06970">DOI</a></td></tr>
<tr><td>41</td><td>2025</td><td>A Triple-Focus Workflow of a Novel Nitrilase for Simultaneously Optimizing Activity, Thermostability, and Specificity</td><td>XT Zhou, KY Wei, S Li, Q Shen, YP Xue, YG Zheng</td><td>Journal of Agricultural and Food …</td><td><a href="https://doi.org/10.1021/acs.jafc.5c07983">DOI</a></td></tr>
<tr><td>42</td><td>2025</td><td>Fragment-based discovery, dynamics simulation and pharmacological study of 2-amino-pyrimidine derivative as HIPK2 inhibitor</td><td>Y Wu, X Hu, S Wang, H Ouyang, M Yao, Z Chen, Q Li</td><td>Chemico-Biological …</td><td><a href="https://www.sciencedirect.com/science/article/pii/S0009279725004016">Link</a></td></tr>
<tr><td>43</td><td>2025</td><td>Interplay of PRMTs and Identification of Biomarkers Through Machine Learning Algorithms in Pan‐Cancer, Highlighting PRMT3 as a Biomarker in Pancreatic Cancer</td><td>S Chen, L Xu, J Mao, T Zheng, C Li, B Hao, Y Hao…</td><td>The FASEB Journal</td><td><a href="https://doi.org/10.1096/fj.202500729R">DOI</a></td></tr>
<tr><td>44</td><td>2025</td><td>Deciphering the microbiological mechanism of Tongxie Yaofang in treating IBS-D: a multimodal mechanistic study in mice integrating network pharmacology …</td><td>D Yu, Q Tian, J Shen, L Fang, Z Tan, Y Cai</td><td>Experimental Biology and Medicine</td><td><a href="https://pmc.ncbi.nlm.nih.gov/articles/PMC12531855/">Link</a></td></tr>
<tr><td>45</td><td>2026</td><td>In Silico Discovery of Permethrin-Driven Myeloid Leukemogenesis: Molecular Mechanisms and Public Health Implications</td><td>Z Jiang, J Sung, W Li, Y Zhuang, Y Huang</td><td>Journal of Hazardous, Toxic, and …</td><td><a href="https://doi.org/10.1061/JHTRBP.HZENG-1584">DOI</a></td></tr>
<tr><td>46</td><td>2025</td><td>Exploring the Therapeutic Potential of Ginseng in Diabetic Retinopathy: A Network Pharmacology and Molecular Docking Study</td><td>Y Fu, C Liu, G Xu, C Zhou</td><td>Applied Bionics and Biomechanics</td><td><a href="https://pmc.ncbi.nlm.nih.gov/articles/PMC12560116/">Link</a></td></tr>
<tr><td>47</td><td>2025</td><td>Prediction of the therapeutic mechanism of Sugemule-4 in insomnia treatment using network pharmacology and molecular docking</td><td>R Su, J Wang, D Su, R Su, C Sa, L Bao</td><td>Medicine</td><td><a href="https://journals.lww.com/md-journal/fulltext/2025/12050/prediction_of_the_therapeutic_mechanism_of.140.aspx">Link</a></td></tr>
<tr><td>48</td><td>2025</td><td>Metabolic Engineering of Escherichia coli for High-Yield Production of l-Homoserine Using Glycerol as a Sole Carbon Source</td><td>M Zhao, L Huang, B Hu, Y Chen, X Li, K Niu, Z Liu…</td><td>Journal of Agricultural and …</td><td><a href="https://doi.org/10.1021/acs.jafc.5c13135">DOI</a></td></tr>
<tr><td>49</td><td>2026</td><td>Investigating the therapeutic mechanism of Asarum for oral ulcer from a network pharmacology perspective</td><td>X Zhu, M Zhao, H Zhu, Y Wang, Y Lu</td><td>Medicine</td><td><a href="https://journals.lww.com/md-journal/fulltext/2026/01020/investigating_the_therapeutic_mechanism_of_asarum.62.aspx">Link</a></td></tr>
<tr><td>50</td><td>2026</td><td>Integrative Approaches to Uncover the Therapeutic Action of Huaiqihuang in Myocarditis: Network Pharmacology, Molecular Docking, and Molecular Dynamics</td><td>Z Du, Y Zeng, Z Zhao, Y Xu, M Xu, M Zhao, S Zhao</td><td>Current Pharmaceutical Design</td><td><a href="https://doi.org/10.2174/0113816128393399251021101651">DOI</a></td></tr>
<tr><td>51</td><td>2026</td><td>Structural plasticity enables broad cA n binding and dual activation of CRISPR-associated ribonuclease Cdn1</td><td>W Zhang, J Kong, Y Zeng, Y Su, S Zhang, Y Li, C Hu…</td><td>Nucleic Acids Research</td><td><a href="https://academic.oup.com/nar/article/54/3/gkaf1524/8437504">Link</a></td></tr>
<tr><td>52</td><td>2026</td><td>AI-driven virtual screening platform identifies novel NSUN2 inhibitor candidates for targeted cancer therapy: a computational drug discovery approach</td><td>S Yu, Q Peng, W Wei, X Li, S Long</td><td>npj Precision Oncology</td><td><a href="https://www.nature.com/articles/s41698-026-01296-2_reference.pdf">Link</a></td></tr>
<tr><td>53</td><td>2026</td><td>Sanguinarine inhibits deep venous thrombosis by suppressing platelets TLR4 and reducing the release of platelets-derived HMGB1</td><td>D Shu, Y Zhu, X Yi, Y Fan, X Wu, F Guo, XB Zeng, M Lu…</td><td>International …</td><td><a href="https://www.sciencedirect.com/science/article/pii/S1567576926001669">Link</a></td></tr>
<tr><td>54</td><td>2026</td><td>Pharmacophore-based virtual screening, molecular dynamics simulations, and bioactivity validation for JAK1/TYK2 dual inhibitors</td><td>H Tian, M Chen, J Nong, T Liang, Y Wu, Y Huang…</td><td>Results in Chemistry</td><td><a href="https://www.sciencedirect.com/science/article/pii/S2211715626001700">Link</a></td></tr>
<tr><td>55</td><td>2026</td><td>Structure-guided multi-strategy engineering of 3-ketosteroid-Δ1-dehydrogenase for enhanced catalytic performance and efficient enzymatic synthesis of (11α)-11, 17 …</td><td>L Luo, C Huang, J Yue, J Yue, B Liu, S Yang, X Guo…</td><td>Bioresource Technology</td><td><a href="https://www.sciencedirect.com/science/article/pii/S0960852426004736">Link</a></td></tr>
<tr><td>56</td><td>2026</td><td>Molecular insights into SEN177 binding to human glutaminyl cyclase: a combined MD and DFT Study</td><td>J Li, H Zhang, X Zhou, Y Wang, C Wei, H Yan, J Wang</td><td>Journal of Molecular …</td><td><a href="https://www.sciencedirect.com/science/article/pii/S1093326326000987">Link</a></td></tr>
<tr><td>57</td><td>2026</td><td>Uncovering the therapeutic mechanism of Baicalein in diabetic retinopathy through ferroptosis regulation</td><td>C Liu, Y Fu, S Xu, X Wang, X Cao</td><td>Computer Methods in Biomechanics and …</td><td><a href="https://doi.org/10.1080/10255842.2026.2646309">DOI</a></td></tr>
<tr><td>58</td><td>2026</td><td>Computational design of a universal vaccine mRNA vaccine for mammarenaviruses</td><td>D Zhang, R Li, X Fang, Z Chen, J Lu</td><td>—</td><td><a href="https://www.researchsquare.com/article/rs-8995286/latest.pdf">Link</a></td></tr>
<tr><td>59</td><td>2026</td><td>Long-term artificial sweetener exposure increases the risk of atherosclerosis</td><td>J Xie, Z Song, W Fang, Y Zhu, Y Chao, S Wang, S Liu</td><td>… -Schmiedeberg&#x27;s Archives of …</td><td><a href="https://doi.org/10.1007/s00210-026-05241-9">DOI</a></td></tr>
<tr><td>60</td><td>2026</td><td>Targeted restoration of macrophage mitochondrial function by astaxanthin-geniposide co-assembled nanosystem for atherosclerosis treatment</td><td>X Luo, C Zhao, F Yu, X Dong, Y Hao, H Zhang, B Liu…</td><td>Chemical Engineering …</td><td><a href="https://www.sciencedirect.com/science/article/pii/S1385894726034984">Link</a></td></tr>
<tr><td>61</td><td>2026</td><td>A SP1-Driven Translational-Proteostatic Checkpoint Modulates the Autophagy-Proteasome Network</td><td>A Ahmed, J Chen, A Hamzatova, Y Zhang, X Fu…</td><td>—</td><td><a href="https://www.researchsquare.com/article/rs-9285543/latest.pdf">Link</a></td></tr>
<tr><td>62</td><td>2026</td><td>Hesperidin from Chenpi Ameliorates Skin Photoaging by Targeting HSPA1L to Stabilize GPX4 and Suppress Ferroptosis</td><td>X Guo, M Wu, Y Li, J He, Y Ma, T Su, C Li, J Wang</td><td>Antioxidants</td><td><a href="https://www.mdpi.com/2076-3921/15/4/484">Link</a></td></tr>
<tr><td>63</td><td>2026</td><td>A Computational Framework Identifies a Matrisome-Related Gene Signature for Bladder Cancer Prognosis and Prioritizes Candidate Compounds</td><td>G Wu, W Yu, D Yao, X Ma, C Fan, J Hou, X Ren, J Tian</td><td>Computational Biology and …</td><td><a href="https://www.sciencedirect.com/science/article/pii/S1476927126001969">Link</a></td></tr>
<tr><td>64</td><td>2026</td><td>Inhibition effects and mechanisms of isorhamnetin against α-glucosidase and pancreatic lipase</td><td>X Kou, Q Yu, Y Wen, M Zhu, X Xu</td><td>Journal of Molecular Structure</td><td><a href="https://www.sciencedirect.com/science/article/pii/S0022286026011361">Link</a></td></tr>
<tr><td>65</td><td>2026</td><td>Computer-Aided Engineering of Trans-Anethole Oxygenase for Enhanced Catalytic Synthesis of Vanillin from Isoeugenol</td><td>F Hou, D Wu, P Chen, P Zheng</td><td>Catalysts</td><td><a href="https://www.mdpi.com/2073-4344/16/5/374">Link</a></td></tr>
<tr><td>66</td><td>2026</td><td>FADS-Based Universal Ultra-High-Throughput Evolution of Transaminases Using a Dual-Functional Probe</td><td>W Jiang, P Gui, P Chang, X Li, T Lu, X Wang, X Guo…</td><td>ACS Catalysis</td><td><a href="https://doi.org/10.1021/acscatal.6c00636">DOI</a></td></tr>
<tr><td>67</td><td>2026</td><td>Integrative Multi-omics and Single-cell Profiling Identify TNFRSF1A+ Macrophages as a Prognostic and Therapeutic Target in Diffuse Large B-cell Lymphoma</td><td>W Yin, X Wang, Z Chen, M Sun, Y Zhang, J Su, Z Yuan…</td><td>Computational and …</td><td><a href="https://doi.org/10.34133/csbj.0119">DOI</a></td></tr>
<tr><td>68</td><td>2026</td><td>Computation-Guided Discovery of a Dual-Function Peptide from Rice Bran Hydrolysates: Nerve Agent VX Neutralization via Direct Sequestration and AChE …</td><td>X Lei, S Cao, X Liu, H Liu, J Wu, J Liu</td><td>Journal of Agricultural and Food Chemistry</td><td><a href="https://doi.org/10.1021/acs.jafc.6c01891">DOI</a></td></tr>
<tr><td>69</td><td>2026</td><td>Structural and Pharmacological Basis for the State-Dependent Activation of the Autoinhibited P. aeruginosa ClpP2 Protease</td><td>N Zhao, H Ma, Z Zhu, D Fan, D Dai, X Mou, J Zhou, Y Li…</td><td>ACS Chemical Biology</td><td><a href="https://doi.org/10.1021/acschembio.6c00141">DOI</a></td></tr>
<tr><td>70</td><td>2026</td><td>Aspartame Increases the Risk of Pancreatic Ductal Adenocarcinoma</td><td>J Xie, W Fang, Z Song, Z Yu, Y Zhu, S Liu</td><td>eFood</td><td><a href="https://doi.org/10.1002/efd2.70160">DOI</a></td></tr>
<tr><td>71</td><td>2026</td><td>6′&#x27;-O-acetylsaikosaponin D targets STAT3-mediated transcriptional remodeling to induce ferroptosis and apoptosis</td><td>X Li, Y Qiao, X Xu, J Zhu, C Xie, S Lin, L Xu, F Yuan</td><td>Phytomedicine</td><td><a href="https://www.sciencedirect.com/science/article/pii/S0944711326005349">Link</a></td></tr>
<tr><td>72</td><td>2026</td><td>Material Basis and Mechanisms of Action of PuRenDan in the Treatment of Type 2 Diabetes Mellitus: An Integrated Network Pharmacology and Molecular Simulation …</td><td>W Yang, G Ouyang, W Zhou, B Lu, Z Pang</td><td>—</td><td><a href="https://www.preprints.org/manuscript/202605.1236">Link</a></td></tr>
<tr><td>73</td><td>—</td><td>Network Pharmacological Analysis of Lentinan in Regulating Intervertebral Disc Degeneration: Combined with Machine Learning-Based Screening and Molecular …</td><td>H Cai, Y Chen, H Liu, T Zhang</td><td>OMICS: A Journal of Integrative Biology</td><td><a href="https://doi.org/10.1177/15578100261454407">DOI</a></td></tr>
<tr><td>74</td><td>2026</td><td>Obacunone Targets Serine–Threonine Kinase Receptor–Associated Protein to Promote the Formation of the TGF‐β/Smad7 Complex and Ameliorates Bleomycin …</td><td>Y Chen, H Chen, G Li, N Li, X Li, Z Jiang</td><td>Food Frontiers</td><td><a href="https://search.proquest.com/openview/c000527a02e83781727892d875161be7/1?pq-origsite=gscholar&amp;cbl=5066166">Link</a></td></tr>
<tr><td>75</td><td>2026</td><td>Integrative Network Toxicology Reveals Potential Molecular Targets Linking Plasticizer Exposure to Inflammatory Gastrointestinal Disorders</td><td>Y Chen, J Shi, Y Ruan, J Guan, M Yan, Z Zhang, L Wu…</td><td>Genes</td><td><a href="https://www.mdpi.com/2073-4425/17/6/667">Link</a></td></tr>
<tr><td>76</td><td>2026</td><td>Liensinine Ameliorating Oxidative Damage to Vascular Endothelium In Vitro via Upregulating eNOS and Nrf2/HO‐1 Signaling</td><td>F Gao, F Deng, Q Du, T Xia, Y Deng, S Liu, B Yu…</td><td>Food Science &amp; Nutrition</td><td><a href="https://pmc.ncbi.nlm.nih.gov/articles/PMC13247127/">Link</a></td></tr>
<tr><td>77</td><td>2026</td><td>Daurichromenic Acid Isolated from Rhododendron rupicola var. chryseum Exhibits Antibacterial Activity against Xanthomonas citri subsp. citri</td><td>J Zhang, AC Lu, Y Liang, Q Xiong, XJ Qin, J Zhang</td><td>Journal of Agricultural and Food …</td><td><a href="https://doi.org/10.1021/acs.jafc.6c05911">DOI</a></td></tr>
<tr><td>78</td><td>2026</td><td>Exploring the material basis and potential mechanism of spleen-strengthening and damp-resolving prescriptions in the treatment of diabetes mellitus complicated with …</td><td>R Yang, H Li, J Qiu, M Luo, Y Liu, W Gu</td><td>Naunyn-Schmiedeberg&#x27;s Archives of …</td><td><a href="https://doi.org/10.1007/s00210-026-05548-7">DOI</a></td></tr>
<tr><td>79</td><td>2026</td><td>Jianpi Huayu Decoction alleviates hepatic fibrosis involving coordinated modulation of PPARα-mediated lipid metabolic reprogramming and the ROCK pathway</td><td>R Luo, Y Lai, S Zhang, R Yao, P He, S Liu, H Li…</td><td>Phytomedicine</td><td><a href="https://www.sciencedirect.com/science/article/pii/S0944711326007269">Link</a></td></tr>
<tr><td>80</td><td>2026</td><td>Assessing the impact of polycyclic aromatic hydrocarbon exposure on liver cancer using network toxicology and molecular docking</td><td>Q Wang, S Rao, Y Lu, Y Li, J Zhang, L Wan</td><td>Molecular Diversity</td><td><a href="https://doi.org/10.1007/s11030-026-11624-0">DOI</a></td></tr>
<tr><td>81</td><td>2026</td><td>Diosgenin alleviates radiation nephropathy by suppressing renal mTORC1 signalling with concomitant effects on the gut and liver</td><td>C Hu, G Hong, Z Li, S Qi, J Li, J Luo, M Li, H Li, J Ma…</td><td>Cellular Signalling</td><td><a href="https://www.sciencedirect.com/science/article/pii/S0898656826003578">Link</a></td></tr>
<tr><td>82</td><td>2026</td><td>Limited enzymatic hydrolysis reshapes whey protein antigenicity, taste profile, and techno-functional properties</td><td>MQ Liu, WQ Liang, D Su, YH Zhang, ZS Mu</td><td>Food Chemistry</td><td><a href="https://www.sciencedirect.com/science/article/pii/S0308814626024477">Link</a></td></tr>
<tr><td>83</td><td>2026</td><td>Innovative rhein and hydroxy fatty acid ester prodrugs for the treatment of chronic inflammation</td><td>L Han, T Zang, ZP Li, Y Deng, JQ Liu, YX He, TT Li…</td><td>Phytomedicine</td><td><a href="https://www.sciencedirect.com/science/article/pii/S0944711326007968">Link</a></td></tr>
<tr><td>84</td><td>—</td><td>Integrated Multi-Omics Analysis Identifies Key Microglial Subpopulations and Therapeutic Targets in Parkinson&#x27;s Disease</td><td>L Yang, L Wang, J Guo, H Zhang, H Xu, M He, G Wan…</td><td>Parkinsonism &amp; Related Disorders</td><td><a href="https://www.prd-journal.com/article/S1353-8020(26)00245-2/fulltext">Link</a></td></tr>
<tr><td>85</td><td>2026</td><td>Rational selection of ketopantoate hydroxymethyltransferase with low product feedback inhibition based on binding free energy calculation analysis</td><td>K Zheng, AP Pang, FY Zhu, YH Liu, XJ Zhang, Q Yang…</td><td>Applied and Environmental …</td><td><a href="https://doi.org/10.1128/aem.00267-26">DOI</a></td></tr>
<tr><td>86</td><td>2026</td><td>Integrative network pharmacology and transcriptomics analysis reveals the multi-target anti-allergic mechanism of ginsenoside Rh1</td><td>C Chen, Y Li, Y Wang, H Yu, S Xu</td><td>In Silico Pharmacology</td><td><a href="https://doi.org/10.1007/s40203-026-00705-5">DOI</a></td></tr>
<tr><td>87</td><td>2026</td><td>Integrated network pharmacology and bioinformatics analysis reveals multi-target mechanisms of HeJie Shengfa Decoction against alopecia areata</td><td>L Zhao, H Mi, Z Diao, A Tiemuer, L Mou, J Yang, L Zuo…</td><td>PeerJ</td><td><a href="https://pmc.ncbi.nlm.nih.gov/articles/PMC13378497/">Link</a></td></tr>
<tr><td>88</td><td>2026</td><td>Discovery of a potent and digestively stable DPP4 inhibitory peptide from rice bran protein via an integrated peptidomics and in silico/in vitro strategy</td><td>W Zeng, C Lv, J Wang, S Cai, J Xu, X Zeng, Y Liang</td><td>Food Research International</td><td><a href="https://www.sciencedirect.com/science/article/pii/S0963996926017941">Link</a></td></tr>
<tr><td>89</td><td>2026</td><td>Phytochemical and anti-inflammatory profiling of Amomum maximum Roxb. Fruits reveal undescribed diarylheptanoids and labdane diterpenoids</td><td>JN Zhao, SF Yu, YJ Ding, B Li, L Chen, ZH Wu…</td><td>Fitoterapia</td><td><a href="https://www.sciencedirect.com/science/article/pii/S0367326X26003217">Link</a></td></tr>
<tr><td>90</td><td>2026</td><td>Computational Design of a Broad-Spectrum Multi-Epitope mRNA Vaccine Candidate for Mammarenaviruses</td><td>D Zhang, R Li, X Fang, Z Chen, J Lu</td><td>Applied Biochemistry and Biotechnology</td><td><a href="https://doi.org/10.1007/s12010-026-05832-5">DOI</a></td></tr>
<tr><td>91</td><td>2026</td><td>AlphaFold3 assisted screening strategy identifying novel coagulation factor XIa inhibitory peptides from deep-sea mussel Gigantidas platifrons</td><td>Y Ouyang, Y Yue, Q Suo, H Chen, J Wang, N Wu…</td><td>Bioresource Technology</td><td><a href="https://www.sciencedirect.com/science/article/pii/S0960852426015798">Link</a></td></tr>
<tr><td>92</td><td>2026</td><td>Spirodiclofen exposure disturbs zebrafish swim bladder formation: Statistical analysis and molecular modeling insights</td><td>LH Suo, XJ Yang, XT Su, Y Wang, L Dong, QY Wang…</td><td>… and Environmental Safety</td><td><a href="https://www.sciencedirect.com/science/article/pii/S0147651326009140">Link</a></td></tr>
<tr><td>93</td><td>2026</td><td>Distribution and Evolutionary Signatures of a Broad‐Spectrum Pesticide‐Degrading Carboxylesterase TriS From Strain S113</td><td>Y Tian, L Lai, W Wang, Y Ma, X Huang</td><td>Environmental Microbiology</td><td><a href="https://pmc.ncbi.nlm.nih.gov/articles/PMC13437134/">Link</a></td></tr>
<tr><td>94</td><td>2026</td><td>Targeting DDAH II with Puerarin ameliorates doxorubicin-induced endothelial damage and ferroptosis through ADMA/NOS dysregulation rescue</td><td>L Guan, X Cheng, Y Hu, J Huang, Z Zhang, B Wu, M He…</td><td>Journal of Advanced …</td><td><a href="https://www.sciencedirect.com/science/article/pii/S2090123226006223">Link</a></td></tr>
<tr><td>95</td><td>2026</td><td>Deciphering the Potential Mechanism of Cordycepin in Alleviating Ulcerative Colitis via the AKT1 Signaling Pathway: An Integrated Approach Combining Network …</td><td>W Zhang, M Qian, W Jiang, J Chen, N Hu, J Jiang</td><td>Journal of Inflammation Research</td><td><a href="https://doi.org/10.2147/JIR.S599071">DOI</a></td></tr>
<tr><td>96</td><td>2026</td><td>Novel C3‐Aminated Galantamine Derivatives as Selective Butyrylcholinesterase Inhibitors With Neuroprotective Effects</td><td>FL Tang, LJ Huang, YX Wang, SM Wang, WS Ji, F Gao…</td><td>ChemMedChem</td><td><a href="https://pmc.ncbi.nlm.nih.gov/articles/PMC13477430/">Link</a></td></tr>
<tr><td>97</td><td>2026</td><td>Ginsenoside Rb1 Alleviates Isoproterenol-and Transverse Aortic Constriction–Induced Cardiac Fibrosis by Suppressing Monocyte Recruitment via Targeting Raf1</td><td>BY Zhao, FK Chen, DZ Weng, AQ Li, CS Pan, L Yan…</td><td>Phytomedicine</td><td><a href="https://www.sciencedirect.com/science/article/pii/S0944711326009694">Link</a></td></tr>
<tr><td>98</td><td>2026</td><td>Multi-omics and machine learning uncover anti-IBS-C mechanism of Tiaoqi Daozhi decoction via immune-neuro-epithelial remodeling and VIP–PKA–AQP3 axis …</td><td>L Huang, Y Xu, Y Huang, X Yang, M Duan</td><td>Journal of Radiation Research and …</td><td><a href="https://www.sciencedirect.com/science/article/pii/S1687850726004735">Link</a></td></tr>
<tr><td>99</td><td>2026</td><td>Identification of a candidate PRODH allosteric inhibitor MBTP-15324: modulation of proline metabolite profiles and ECM-associated gene-expression changes in lung …</td><td>Y Zhou, D Bai, Z Li, C Li, C Li, M Chen, C Guo, J Yan…</td><td>Journal of Enzyme Inhibition …</td><td><a href="https://doi.org/10.1080/14756366.2026.2719719">DOI</a></td></tr>
<tr><td>100</td><td>—</td><td>Schinortriterpenoids with an Unprecedented Oxatricyclo [4.2. 1.04, 8] nonane Bridged System from Schisandra chinensis</td><td>P Jiang, YM Luo, FY Deng, SJ Zhang, YQ Zhang…</td><td>Journal of Natural Products</td><td><a href="https://doi.org/10.1021/acs.jnatprod.6c00640">DOI</a></td></tr>
<tr><td>101</td><td>2026</td><td>De novo generation and computational screening of dual-targeting short peptide inhibitors against PBP2b and PBP2x in drug-resistant Streptococcus Pneumoniae</td><td>Z Li, F Tian, S Jiang, S Dong, F Tian</td><td>Molecular Diversity</td><td><a href="https://doi.org/10.1007/s11030-026-11714-z">DOI</a></td></tr>
<tr><td>102</td><td>2026</td><td>Exploring the pharmacological potential of Bohe (Mentha canadensis) in treating allergic rhinitis based on network pharmacology, machine learning, molecular …</td><td>F Qi, K Ma, J Li, Y Li, Y Zhu</td><td>Results in Chemistry</td><td><a href="https://www.sciencedirect.com/science/article/pii/S2211715626007721">Link</a></td></tr>
<tr><td>103</td><td>2026</td><td>Human milk-derived disialyllacto-N-tetraose protects against necrotizing enterocolitis by suppressing PI3K/AKT-mediated macrophage pro-inflammatory activation</td><td>W Jiang, M Qian, J Mo, J Dong, D Wang, D Zhou…</td><td>Journal of Functional Foods</td><td><a href="https://www.sciencedirect.com/science/article/pii/S1756464626003579">Link</a></td></tr>
<tr><td>104</td><td>2026</td><td>Chronic PPDs/6PPDQ exposure triggers lung injury via MDM2 binding-mediated p53 accumulation and PI3K-AKT signaling repression</td><td>C Zhao, J Zhang, X Wang, R Dong, X Xu, S Sun, Z Guo…</td><td>… and Environmental Safety</td><td><a href="https://www.sciencedirect.com/science/article/pii/S0147651326011255">Link</a></td></tr>
<tr><td>105</td><td>2026</td><td>Picroside II-mediated mitophagy activation inhibits ischemia-reperfusion-induced pyroptosis and apoptosis to promote ischemic flap survival</td><td>J Yang, W Song, K Chen, J Deng, A Wang, P Xu, H Pan…</td><td>Phytomedicine</td><td><a href="https://www.sciencedirect.com/science/article/pii/S094471132601041X">Link</a></td></tr>
<tr><td>106</td><td>2026</td><td>Development of an ultra-sensitive and broadly applicable high-throughput screening platform for nitrilase engineering toward aromatic carboxylic acid synthesis</td><td>XT Zhou, ZY Chen, HJ Li, Q Shen, YP Xue, YG Zheng</td><td>Process Biochemistry</td><td><a href="https://www.sciencedirect.com/science/article/pii/S1359511326002503">Link</a></td></tr>
<tr><td>107</td><td>2026</td><td>Structure-Guided Evolution of Marinobacter subterrani Deacetylase for Enhanced Herbicide Precursor Synthesis by Substrate-Binding Pocket and Channels …</td><td>Y Huang, D Wei, H Wen, Y Cui, S Zou, Y Xue, Y Zheng</td><td>Enzyme and Microbial …</td><td><a href="https://www.sciencedirect.com/science/article/pii/S0141022926001614">Link</a></td></tr>
<tr><td>108</td><td>—</td><td>Designing a DeepPCD Strategy for Efficient Engineering Nitrilases toward Industrial Bioconversion</td><td>XT Zhou, Q Guo, YF Ding, Q Shen, YP Xue, YG Zheng</td><td>ACS Synthetic Biology</td><td><a href="https://doi.org/10.1021/acssynbio.6c00038">DOI</a></td></tr>
<tr><td>109</td><td>—</td><td>Efficient Production of 14-Membered Macrolides by the Endophytic Fungus Colletotrichum gloeosporioides GLL-7 and Their Insecticidal Activity against Diaphorina …</td><td>M You, Y Liang, J Zhang, Q Xiong, J Zhang</td><td>Journal of Agricultural and Food Chemistry</td><td><a href="https://doi.org/10.1021/acs.jafc.6c13466">DOI</a></td></tr>
<tr><td>110</td><td>2026</td><td>Huperzine A Attenuates Oxidative Stress-Induced H9c2 Cardiomyoblast Injury Through AKT-Associated Survival Signaling</td><td>Y Zhang, H Long, L Qiao, H Zhang, D Chen, J Chen…</td><td>Antioxidants</td><td><a href="https://www.mdpi.com/2076-3921/15/10/1333/pdf">Link</a></td></tr>
<tr><td>111</td><td>2026</td><td>Identification of Transcriptome-Derived Candidate Genes Associated with Post-Translational Modification Gene Sets in Neonatal Hypoxic-Ischemic Encephalopathy</td><td>B Zhang, X Ding, Y Hu, Y Wei, Y Tang, M Chen, J Xu</td><td>Journal of Molecular …</td><td><a href="https://doi.org/10.1007/s12031-026-02611-z">DOI</a></td></tr>
<tr><td>112</td><td>—</td><td>Ameliorative Effects of Casein Peptides on Constipation-Predominant Irritable Bowel Syndrome: Involvement of the GC-C/cGMP Signaling Pathway</td><td>Z Lin, Y Wang, Y Su, J Li, J He, S Duan, W Zhang, X Liu…</td><td>Journal of Agricultural and Food …</td><td><a href="https://doi.org/10.1021/acs.jafc.6c00778">DOI</a></td></tr>
<tr><td>113</td><td>2026</td><td>CmedCSP18 mediates resistance to chlorantraniliprole and tetraniliprole in Cnaphalocrocis medinalis</td><td>Y Yuan, R Li, D Zhang, J Fang, W Duan, X Zhao, D Ma…</td><td>Pesticide Biochemistry and …</td><td><a href="https://www.sciencedirect.com/science/article/pii/S0048357526004438">Link</a></td></tr>
<tr><td>114</td><td>—</td><td>Synergistic Pairwise Residues Identification for Efficient Evolution of Candida antarctica Lipase B for Synthesis of γ-and δ-Lactones</td><td>Q Zhang, L Tang, Y Zhao, Z Li, Y Ran, Z Tan, H Chen…</td><td>Journal of Agricultural and Food …</td><td><a href="https://doi.org/10.1021/acs.jafc.6c02612">DOI</a></td></tr>
<tr><td>115</td><td>2026</td><td>Computer-aided design of halohydrin dehalogenase for simultaneous improvement of thermostability and activity</td><td>S Cai, JQ Jin, XL Tang, RC Zheng</td><td>Biochemical Engineering Journal</td><td><a href="https://www.sciencedirect.com/science/article/pii/S1369703X26003761">Link</a></td></tr>
<tr><td>116</td><td>2026</td><td>Bioactive constituents from Eclipta prostrata with dual inhibitory activities against α-glucosidase and pancreatic lipase</td><td>Y Yang, Y Guo, K Zhang, X Chen, H Wang, X Zhao…</td><td>South African Journal of …</td><td><a href="https://www.sciencedirect.com/science/article/pii/S0254629926005922">Link</a></td></tr>
<tr><td>117</td><td>2026</td><td>Computational Structural Dynamics and Preliminary Heterologous Expression Suggest a&quot; Rigid-Anchor, Flexible-Melting&quot; RNA Chaperone Mechanism for Rice …</td><td>Y Liang, J Zhang, X An, Y Kong, L Xu, J Liu, F Zhao…</td><td>Protein Expression and …</td><td><a href="https://www.sciencedirect.com/science/article/pii/S1046592826001543">Link</a></td></tr>
<tr><td>118</td><td>2026</td><td>Sanguinarine-curcumin self-assembled nanoparticles for effective inflammatory tissue repair via antibacterial and anti-inflammatory</td><td>Z Yang, C Yin, M Li, K Wang, M Liu, J Zeng, B Liu…</td><td>Chemical Engineering …</td><td><a href="https://www.sciencedirect.com/science/article/pii/S1385894726114661">Link</a></td></tr>
<tr><td>119</td><td>2026</td><td>Multi-omics indicating the risk of organochlorines to liver cancer</td><td>J Xie, H Bai, Z Yang, L Song, Y Xie, Y Chao, Y Xie…</td><td>… -Schmiedeberg&#x27;s Archives of …</td><td><a href="https://doi.org/10.1007/s00210-026-06033-x">DOI</a></td></tr>
<tr><td>120</td><td>2026</td><td>Costunolide-Mediated Modulation of the P2X7–NLRP3 Complex Suppresses Oligodendrocyte Precursor Cell Pyroptosis and Rescues Perinatal White Matter Injury</td><td>F Zhang, Q Wang, T Li, X Li, M Sun, L Li, M Qin, S Ma…</td><td>CNS: Neuroscience &amp; …</td><td><a href="https://doi.org/10.1002/cns.71263">DOI</a></td></tr>
<tr><td>121</td><td>2026</td><td>Single‐Cell RNA Sequencing and Spatial Multiomics Unveil Microglia–Mural Interactions Underlying Notoginsenoside R1 Against Ischemic Stroke</td><td>Q Zhao, W Guo, Y Zheng, G Cui, B Wan, S Deng…</td><td>iMetaMed</td><td><a href="https://doi.org/10.1002/imm3.70070">DOI</a></td></tr>
<tr><td>122</td><td>—</td><td>A Critical Single-Point Mutation Enhancing the Catalytic Performance of Flavin-Dependent Halogenase RebH for Chlorination of Aminoquinolines</td><td>JT Shi, C Peng, XL Tang, RC Zheng, YG Zheng</td><td>ACS Synthetic Biology</td><td><a href="https://doi.org/10.1021/acssynbio.6c00639">DOI</a></td></tr>
<tr><td>123</td><td>2026</td><td>Peptidomic profiling of cold-seep mussel Gigantidas haimaensis hydrolysate identifies novel anticoagulant oligopeptide through AI-aided virtual screening and …</td><td>Y Ouyang, Y Leng, H Chen, J Wang, N Wu, L Geng…</td><td>Food Chemistry</td><td><a href="https://www.sciencedirect.com/science/article/pii/S0308814626042676">Link</a></td></tr>
<tr><td>124</td><td>2026</td><td>Astragaloside IV Attenuates Arsenic-Induced Myocardial Injury and Reduces Galectin-3 Expression: A Network Toxicology and In Vivo Study</td><td>X Liu, R Dong, Y Xie, L Zhan, X Zhu, S Chen, T Lu…</td><td>International Journal of …</td><td><a href="https://www.mdpi.com/1422-0067/27/22/10142">Link</a></td></tr>
<tr><td>125</td><td>2026</td><td>The relationship between DP3/DP4 ratio of cereal β-glucan and its modulatory effects on rice starch gelatinization and digestibility</td><td>M Zhang, B Liu, S Xu, T Li, X Zhang, L Wang</td><td>Food Research International</td><td><a href="https://www.sciencedirect.com/science/article/pii/S096399692602925X">Link</a></td></tr>
<tr><td>126</td><td>2026</td><td>Pharmacological Mechanisms of Action and Therapeutic Basis of Qihuang Jianpi Zishen Granules in Systemic Lupus Erythematosus: A Study Integrating Molecular …</td><td>H Li, S Li, Q Ye, J Li, Y Li, F Chu, S Xue, C Yu, N Wang…</td><td>Chemistry &amp; Biodiversity</td><td><a href="https://doi.org/10.1002/cbdv.71896">DOI</a></td></tr>
<tr><td>127</td><td>2026</td><td>Cabbage-derived bioactive peptides with multi-target potential against preeclampsia: computational discovery and human placental hub gene expression analysis</td><td>L Gao, X Wang, Y Dong, L Lv, X Liu, J Liu</td><td>Journal of Functional Foods</td><td><a href="https://www.sciencedirect.com/science/article/pii/S1756464626004639">Link</a></td></tr>
</tbody>
</table>


## Reward

A lot of time and money have been spent for developing DuIvyTools and improve it. If possible, **REWARD** to help me improve it. 

![reward](static/reward.png)
