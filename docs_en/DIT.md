# DuIvyTools v0.8.0

![](../docs/static/cover.png)


Welcome to DuIvyTools documentation! DuIvyTools (DIT) is a command-line based tool for quick visualization and analysis of MD result files, including GROMACS `.xvg`/`.xpm`, cpptraj `.dat`, and Grace `.agr`.


## What's New in v0.8.0

Compared to v0.7.0, v0.8.0 includes the following updates and improvements:

1. Clear exit-code contract: success exits `0`; command-level runtime errors (missing files, out-of-range columns, unsupported engines, and similar) exit `1` with `Error -> ...` on `stderr`; usage/parameter errors exit `2`, including unknown commands, options a command does not accept (including attached short forms such as `-c1`), unknown options, `invalid choice`, extra arguments after `--version`/`-V`, and parameter validation errors such as `-c abc` and `--x_precision -1`. An exit status of `2` may print `Error -> ...` (pre-dispatch rejection or parameter validation) or argparse's `error: ...`.
2. Per-command option validation: each command accepts only the options it actually reads, so parent-only options no longer leak into commands such as `xvg_box_compare` and `xvg_show_distribution`; `-eg` is available only to plotting commands and `show_style`; unknown or irrelevant options fail with a usage error that points to the right usage, and pre-dispatch rejection precedes value conversion instead of being silently ignored.
3. Added `dit --version` / `dit -V`, which prints the current version.
4. `dssp -o` preserves dots in file names: `-o run.1.xpm` produces `run.1.xpm`, `run.1_sc.xvg`, and `run.1_residue.xvg`; when outputs collide, all three files share one timestamped `<base>_<timestamp>` base name.
5. Updated runtime requirements to Python >=3.11, matplotlib>=3.10, and plotext<6.
6. The wheel no longer ships `.pyc` caches or deleted legacy templates; package data is listed explicitly.
7. Added a CI workflow that runs the test suite on Python 3.11/3.12/3.13 and verifies wheel contents and `dit --version`.


## What's New in v0.7.0

Compared to v0.6.0, v0.7.0 includes the following updates and improvements:

1. Added the local web workbench `dit web`: operate every command in the browser, with local path browsing and file upload, per-command parameter forms, editable matplotlib styles, a gallery of every figure a run produced, and plotly interactive figures.
2. Added Amber support: `dat_show`, `dat_matrix`, and `agr_show` read cpptraj `.dat` and Grace `.agr` files.
3. Added the `-eg term` inline terminal image engine: Kitty graphics, iTerm2 OSC 1337, and Sixel (including Windows Terminal 1.22+), detected from the terminal's own identity.
4. The plotly engine can write a self-contained HTML file: `-o figure.html` embeds plotly.js, so the result opens offline and can be shared as a single file.
5. Web dependencies are now part of the base install, with no `[viz]` extra; the bilingual web guides and screenshots are included.
6. The legacy v0.4.8 package is no longer bundled and the `dito` entry point is no longer provided; the legacy documentation is kept as historical reference only.


## What's New in v0.6.0

Compared to v0.5.0, v0.6.0 includes the following updates and improvements:

1. Added `-xp`, `-yp`, `-zp` parameters for data addition/subtraction operations, allowing custom axis tick labels.
2. Added `--legend_ncol` parameter to specify the number of legend columns (matplotlib only).
3. Added `figure.figsize` parameter in DIT.mplstyle for custom figure size.
4. Added `--x_numticks`, `--y_numticks`, `--z_numticks` parameters to specify the number of axis tick labels (matplotlib only).
5. Improved support for xvg files without column names; DIT now automatically processes them as numeric data.
6. Fixed confidence interval calculation bugs; `-smv` now accepts parameters to show original data as background by default, or confidence interval with `-smv CI`.
7. Fixed various minor issues.


If you encounter any problems or have questions while using DIT, please create a new topic in the DuIvy Feishu (Lark) group for discussion. For urgent issues, you can also contact the author through the DuIvy WeChat official account.

You can also scan the QR code below to join the DuIvy Feishu (Lark) group:

![DuIvy Feishu group QR code](../docs/static/feishu_qr.png)

The QR code is permanent.

You can also scan the QR code below to follow the DuIvy WeChat official account:

![DuIvy WeChat official account QR code](../docs/static/wechat_qr.jpg)



## Installation

DIT can be installed from source (https://github.com/CharlesHahn/DuIvyTools) or via `pip`:

```bash
pip install DuIvyTools
```

The base install also includes the web interface dependencies, so `pip install DuIvyTools` is all you need for both the CLI and `dit web`.

For slower connections, use Chinese mirrors such as Tsinghua:

```bash
pip install DuIvyTools -i https://pypi.tuna.tsinghua.edu.cn/simple
```


### Install the agent skill

DIT ships a dedicated agent skill, `duivytools-skills`, inside the Python wheel. After installing DIT, install it into the current project:

```bash
pip install DuIvyTools
dit skills install
```

The command installs `SKILL.md` and `references/` to `.agents/skills/duivytools-skills/` in the current project; `evals/` is not installed. Existing directories are left untouched unless `--force` is given, and `--project PATH` selects another project. The command never writes to the user's home directory.

From a source checkout, or without running the command, copy the directory manually:

```bash
mkdir -p .agents/skills
cp -r skills/duivytools-skills .agents/skills/duivytools-skills
```


## Help Information

DIT is a command-line based tool. Users enter commands to process and visualize data.

Type `dit` to see all available commands:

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

Use `dit -h` to see all parameters, and `dit <command> -h` for specific command information.



## Command Line Parameters

Type `dit -h` to view all parameters:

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

### Parameter Details

`-f`: Specify input files, mainly xvg and xpm files. Multiple file groups can be separated by spaces, files within a group by commas.

`-o`: Specify output file name; for visualization commands, this is the image filename; for data processing commands, this is the output data file.

`-ns`: Don't show figure. For Gnuplot engine, outputs the gnuplot script.

`-c`: Select data columns, commonly used for xvg operations. Format: `-c 1-7,10 0,1,4` selects columns 1-6 and 10 from the first file group, and columns 0, 1, 4 from the second. **Note: indexing starts from 0.** Range is left-inclusive, right-exclusive. In XVG column-selecting commands, column indexes follow Python indexing and support negative indexes: `-c -1` selects the last column (intentional design). `dat_show` rejects negative indexes and column 0; `agr_show` dataset indexes start from 1.

`-l`: Specify legends for plots. Set to `""` to hide legend. Supports LaTeX syntax like `-l "$nm^2$" "$\Delta G_{energy}$"`.

`-b`, `-e`, `-dt`: Specify which rows to process. Example: `-b 100 -e 201 -dt 2` processes even rows from 100 to 200 inclusive. Row indexing starts from 0. These parameters follow Python slice semantics `[begin:end:dt]`: negative values support reverse or from-the-end slicing (intentional design); a warning for negative values is only informational, not an error; `-dt 0` is invalid.

`-x`, `-y`, `-z`: Specify X, Y, and Z axis labels. Set to `""` to hide. Supports LaTeX syntax.

`-t`: Specify figure title. Set to `""` to hide. Supports LaTeX syntax.

`-xmin`, `-xmax`, `-ymin`, `-ymax`, `-zmin`, `-zmax`: Set axis limits. For xvg data, these set plot boundaries; for xpm data, these crop the matrix.

`--x_precision`, `--y_precision`, `--z_precision`: Set decimal precision for axis labels.

`-xs`, `-ys`, `-zs`: Scale data by multiplication. Example: `-xs 0.001` multiplies all X values by 0.001.

`-xp`, `-yp`, `-zp`: Shift data by addition. Example: `-xp 10` adds 10 to all X values.

`--x_numticks`, `--y_numticks`, `--z_numticks`: Set the number of tick labels (matplotlib only).

`-smv`: Show moving average. Default shows moving average with original data as background. `-smv CI` shows confidence interval as background; `-smv SD` shows a ±1×standard deviation (sample standard deviation, ddof=1) band as background; `-smv SE` shows a ±1×standard error (standard deviation divided by the square root of the window size) band as background. `-smv CI`, `-smv SD`, and `-smv SE` draw only the moving average and its band, without the original data as background; the `-smv SD` and `-smv SE` bands are not affected by `-cf`.

`-ws`: Window size for moving average calculation (default: 50).

`-cf`: Confidence level for `-smv CI` interval calculation (default: 0.95); it has no effect on `-smv SD` or `-smv SE`.

`--alpha`: Set transparency of figure elements.

`-csv`: Export data to CSV file.

`--json` is supported by `xvg_ave` and `xvg_ave_bar` only: it prints the statistics as strict JSON (`schema_version: 1`) on stdout (with a trailing newline) and does not write JSON via `-o`; `-o`, `--csv`, `-ns`, plotting, and the default text tables behave as before; non-finite values (NaN/±Inf) are written as `null`. Other commands reject `--json` with exit code 2.

`-eg`: Specify the plotting engine. DIT provides five: matplotlib (default), term (inline terminal image), plotly, gnuplot, and plotext. Gnuplot must be installed separately and available as `gnuplot` on the command line. This option belongs only to plotting commands and `show_style`; any other command rejects `-eg` with exit code 2.

`-eg term` reuses the matplotlib drawing classes and renders the figure inline in the current terminal. It supports Kitty graphics, iTerm2 OSC 1337 inline images, and Sixel, detected from the terminal's own identity variables: Kitty/WezTerm/Ghostty use Kitty; iTerm2/Warp use the iTerm2 protocol; Windows Terminal 1.22+, foot, mlterm, yaft, and contour use Sixel; a terminal is also treated as Sixel-capable when `TERM` contains `sixel`. A plain `TERM=xterm` is not assumed to support Sixel. Detection sets no `DIT_*` variable and requires no user configuration. With `-o`, term saves the file first and then displays it; with `-ns` it does not display, and `-ns -o` only writes the file. If stdout is not a TTY or no supported protocol is detected, DIT reports an explicit error and suggests another engine or `-o`; there is no ANSI fallback. The iTerm2 and Warp encoders follow the protocol specification and pass protocol-level tests, but have not been verified on real iTerm2/Warp installations. Windows Terminal support currently only does basic cursor handling.

`-cmap`: Specify colormap (matplotlib, term, and plotly).

`--colorbar_location`: Set colorbar position (matplotlib only): left, top, bottom, right.

`--legend_location`: Set legend position: inside or outside (matplotlib and gnuplot).

`--legend_ncol`: Set number of legend columns (default: 1).

`-m`: Set visualization mode, varies by command.

`-al`: Additional parameters for specific commands.

`-ip`: Enable interpolation for xpm files.

`-ipf`: Set interpolation fold (default: 10).

### Exit Codes and Option Validation

`dit` uses explicit exit codes so scripts, CI, and agents can tell success from failure:

| Exit code | Meaning |
| --- | --- |
| `0` | The command succeeded |
| `1` | Command-level runtime error, such as a missing input file, an out-of-range column, or an unsupported plotting engine; `stderr` reports `Error -> ...` |
| `2` | Usage/parameter error: unknown command, an option the command does not accept, an unknown option, `invalid choice`, invalid parameter values (such as `-c abc` or `--x_precision -1`), extra arguments after `--version`/`-V`, etc. |

Exit code `2` can come with two kinds of output: pre-dispatch rejection or `Parameters` value validation prints `Error -> ...` (for example an unknown command, `dit xvg_show -c 1`, `dit xvg_compare -f a.xvg -c abc`), while argparse-level errors print `... error: ...` (for example an invalid choice for `-m imshow`, an unknown option, or usage errors from `dit web`/`dit skills`). Pre-dispatch option rejection precedes value conversion: for example `dit xvg_show -c abc` reports the unsupported `--columns` (exit 2) rather than a column parsing error.

Since v0.8.0, each command accepts only the options it actually reads instead of silently ignoring extra arguments. For example, `xvg_show -c 1` fails with a usage error that suggests `xvg_compare`; attached short-option values (such as `-c1` or `-lfoo`) are recognized by argparse rules and validated like the space-separated forms, so `dit xvg_show -f a.xvg -c1` also exits 2. Long options must be spelled out in full (`allow_abbrev=False`, so `--columns` cannot be abbreviated). `-eg` belongs only to plotting commands and `show_style`; any other command rejects `-eg` with exit code 2. Use `dit <command> -h` to see the options a command accepts; `dit <command> -h`, `dit <command> --help`, and `dit <command> help` print the command help even with extra arguments, while asking for help on an unknown command still exits 2.

`dit web` and `dit skills` follow the same exit-code contract: their argparse usage errors exit `2` (with the `dit web: error:` / `dit skills: error:` prefix), and command-level runtime errors exit `1` with `Error -> ...` on `stderr` (for example `dit web` with missing dependencies or a failed `dit skills install`).

`dit --version` or `dit -V` prints the current version, for example `dit 0.8.0`; extra arguments exit 2.



## Automatic `.dit` Trace Manifest

Whenever a command actually writes at least one output file, DIT automatically writes a trace sidecar named `<primary-output>.dit` in the same directory as the primary output. This requires no new command-line option. On a normal successful run with no colliding output or `.dit` path, the command's stdout, artifact contents, artifact names, and exit code are unchanged. The behavior is identical in the CLI and in the `dit web` workbench (which invokes `DIT.py` in a subprocess); constructing and calling a command class directly from Python is outside this lifecycle and does not generate a `.dit`. Nothing is written when the command writes no output file at all (for example stdout-only commands, `xvg_ave --json` without `-o`, `-ns` without `-o`, plotext with `-o`, `find_center`, or `mdp_gen` without `-o`).

**Primary output and file name**: prefer the `-o` file that was actually written; otherwise the `--csv` file that was actually written; otherwise the first actual output file (for example a default output name). There is no command-name special case: `dssp -o out` actually writes `out.xpm`, `out_sc.xvg`, and `out_residue.xvg`, so its anchor is the first actual output `out.xpm` (`out.xpm.dit`); `dssp -o run.xvg` anchors to `run.xpm.dit`; `dssp -o run.1.xpm` anchors to `run.1.xpm.dit`; without `-o` the anchor is `dit_dssp_gmx2023.xpm.dit`. The `.dit` name appends `.dit` to the complete primary output file name (it does not replace the extension) and lives in the same directory; `-o foo.dit` therefore writes `foo.dit` and its manifest is `foo.dit.dit`. Multi-output commands (such as the three files of `dssp`, a figure plus CSV, or the multiple category plots of `xvg_rama`) list every actual output in order in `outputs[]`, with the primary output first. `xvg_rama` is the only exception anchored to the requested `-o` path: `-o` is only a base prefix and does not itself name a written file, so `<requested -o>.dit` is written in the same directory (`-o sub.run.png` writes `sub_General.png`/`sub_GLY.png` and anchors to `sub.run.png.dit`; `-eg plotly -o rama` without a suffix writes `rama_General.html` etc. and anchors to `rama.dit`, not `rama.html.dit`). A normal plotly command's `-o out` automatically appends `.html` and anchors to `out.html.dit`; matplotlib's `-o fig` gets the implicit `savefig.format` suffix (default `fig.png`, or `fig.ps` when a local style sheet sets `savefig.format: ps`) and anchors to the actual suffixed path.

**Paired collision protection and warnings**: if either the target output or its `.dit` already exists, the output and `.dit` are renamed together with the existing timestamp rule (`%Y%m%d%H%M%S` local time), so an old file or old `.dit` is never overwritten. This is intentionally safer than the old behavior (which could silently overwrite or fail), and the corresponding warning is printed and recorded. The multiple actual outputs of `dssp` share one new base name and keep the existing counter suffix. Without a collision `xvg_rama` keeps its legacy naming (matplotlib `-o sub.run.png` still writes `sub_General.png`/`sub_GLY.png`; a dotted directory `-o sub.dir/run.png` writes `sub.dir/run_General.png`/`sub.dir/run_GLY.png` and keeps the directory, fixing the old write into the current directory), while any collision (including only one derived plot or its `.dit` existing) makes all derived plots share one new timestamped base: when the requested `-o` path or its `.dit` conflicts, the legacy wording `Warning -> <requested> is already in current directory, save to <candidate> for instead.` is kept; when only derived plots conflict, the warning names the first conflicting derived path: `Warning -> <conflict> is already in current directory, save derived plots with base <candidate> for instead.`. An extensionless text output collision uses the same-directory `name_<timestamp>` form (fixing the old `_<timestamp>.<name>` formula that dropped the directory); the `-eg gnuplot -ns` script name already contains a timestamp, so collisions use `_2`/`_3` counters (for example `DIT_gnuplot_script_<ts>_2.gnu`). Failures while hashing inputs/outputs or writing the manifest only print an extra `Warning -> ...` on `stderr` and do not change artifacts or exit codes.

**Manifest contents**: strict JSON (UTF-8, 2-space indent, trailing newline; no NaN/Infinity or non-JSON types) with this fixed field order:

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

- `schema_version` is `1`; `kind` is `dit.trace`; `run_id` is UUID v4; `created_at` is a UTC second-resolution timestamp (for example `2026-12-23T16:51:05Z`); `dit_version` is the DIT version; `git_commit` and `git_dirty` are read (read-only) from a git repository only when the DIT source itself (`DuIvyTools/DuIvyTools/Trace.py`) is tracked by that repository, and are `null` otherwise (a DIT installed inside another project's `.venv` never records the user project's commit; if `git status` fails, the obtained commit is kept and `git_dirty` is `null`).
- `command` is always the real command name (even when options precede the command); `argv` holds the raw `sys.argv[1:]` tokens in their original order (relative path spellings and options written before the command are preserved, and the run can be replayed with `dit <argv>`); `cwd` is the absolute working directory (`os.path.abspath`, symlinks not resolved); every `inputs[].path` and `outputs[].path` is normalized with `os.path.abspath` (relative paths and `..` are resolved, symlinks are not forcibly resolved).
- `inputs` records the data input files the user passed on the command line (deduplicated in first-seen order; `xvg_ave_bar` groups are flattened; `xvg_rama`, `dssp`, `dccm_ascii`, `xpm2csv`, and `xpm2dat` record only the first input actually used, and `xpm_diff`/`xpm_merge` only the first two), plus local style/template files actually loaded from the current directory and affecting output (`.mplstyle`/`.gpstyle`/`.json`; built-in resources are not included; data inputs are registered before style files); each entry has `size` and a streamed lowercase `sha256`; it is `[]` when no file is read. `find_center` records the first gro/ndx file actually used, but writes no output file and therefore generates no `.dit`; `show_style` without `-o` writes the default style file and generates its `.dit`. `outputs` records only files actually written in this run (actual paths, including collision-renamed names, plotly's automatic `.html`, `xvg_rama` derived names, all `dssp` files, and the gnuplot `-ns` script), ordered with the primary output first and excluding the `.dit` itself.
- `result.status` is `success` or `failure`; `exit_code` is the actual exit code; `warnings` and `errors` collect the plain text of `Warning ->` / `Error ->` log messages during command execution (ANSI colors, leading timestamps, and `Warning|Error|CRITICAL|Info|Debug ->` prefixes are stripped line by line, including multi-line messages; order is preserved; an error logged by `log.error` and then raised is recorded once); `errors` is `[]` on success. `errors` comes only from command logs/exceptions; a failure to read an input or output file only prints `Warning -> unable to read input/output file <path>: <exc>` on `stderr` and skips that record without adding to `errors` or flipping `status`; if all outputs are unreadable no manifest is written. When `exit_code` is non-zero and no other error exists, `errors` gets `command exited with status N`. If a command fails after writing at least one output file (command error, uncaught exception, or non-zero exit), the `.dit` is still written with `status` set to `failure`, the actual `exit_code`, and the error text; the exit code and exception propagation are unchanged.
- `environment` records `python` (`platform.python_version()`) and `platform` (`<system>-<machine>`, such as `Linux-x86_64`).
- `-eg gnuplot -ns` writes no image and writes a `DIT_gnuplot_script_<timestamp>.gnu` script instead; that script counts as an actual output but not as a primary output, is listed in `outputs[]`, and participates in primary-output selection (when no actual `-o`/`--csv` file was written, the first actual output is the anchor, and an `-o` image that was not written does not by itself create a `.dit`; `xvg_rama` remains the exception anchored to the requested `-o` path described above).
- `.dit` files are written through a temporary file in the same directory and an atomic replace so no half-written file is left behind; if writing the manifest fails, DIT prints a warning including the exception type to `stderr` (for example `Warning -> unable to write` followed by the `.dit` trace manifest text and `OSError: ...`), leaves no temporary file, and does not change the command's exit code, exception, or artifacts.
- Each `dit web` run directory also receives the `.dit` file from the same command lifecycle, with no Web-specific option; the Web result panel's `Files` lists `.dit` as a text artifact (downloadable), and downloads/serves it with Content-Type `application/json`.



## Command Details

Detailed information, available parameters, and usage examples for each command can be obtained via `dit <command> -h`.



### xvg_show

Plot all data from one or more xvg files.

Since v0.6.0, DIT supports visualization of xvg files containing columns without legend names.

```bash
dit xvg_show -f rmsd.xvg gyrate.xvg
```



### xvg_compare

Compare data from one or more xvg files using line plots. Select columns with `-c` and optionally calculate/show moving averages.

```bash
dit xvg_compare -f energy.xvg -c 1,3 -l "LJ(SR)" "Coulomb(SR)" -xs 0.001 -x "Time(ns)" -smv
```

![xvg_compare matplotlib](../docs/static/dit_xvg_compare_matplotlib.png)

```bash
dit xvg_compare -f energy.xvg -c 1,3 -l "LJ(SR)" "Coulomb(SR)" -xs 0.001 -x "Time(ns)" -smv -eg plotly
```

![xvg_compare matplotlib](../docs/static/dit_xvg_compare_plotly.png)

```bash
dit xvg_compare -f energy.xvg -c 1,3 -l "LJ(SR)" "Coulomb(SR)" -xs 0.001 -x "Time(ns)" -smv -eg gnuplot
```

![xvg_compare matplotlib](../docs/static/dit_xvg_compare_gnuplot.png)

To export data to CSV:

```bash
dit xvg_compare -f energy.xvg -c 1,3 -l "LJ(SR)" "Coulomb(SR)" -xs 0.001 -x "Time(ns)" -ns -csv data.csv
```



### xvg_ave

Calculate average, standard deviation, and standard error for each column in xvg data. Includes column 0 (the time/index X column); numeric columns without a title are skipped; a window containing NaN or a single data point yields nan (normal mathematical behavior, not an error).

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

With `--json`, the default text table is suppressed and only strict JSON is printed on stdout; `-o` still writes the text table and no JSON file is created. `files[].columns[]` reports `column_index`, `legend` (raw header), `average`, `std_dev`, and `std_err`; NaN/±Inf become `null`.

```bash
dit xvg_ave -f rmsd.xvg --json
dit xvg_ave -f rmsd.xvg --json -o rmsd_ave.txt
```



### xvg_show_distribution

Display data distribution. Default shows distribution histogram. Use `-m pdf` for Kernel Density Estimation or `-m cdf` for Cumulative Kernel Density Estimation.

```bash
dit xvg_show_distribution -f gyrate.xvg -c 1,2 
```

![dit_xvg_show_distribution_matplotlib](../docs/static/dit_xvg_show_distribution_matplotlib.png)

```bash
dit xvg_show_distribution -f gyrate.xvg -c 1,2 -m pdf -eg plotly
```

![dit_xvg_show_distribution_plotly](../docs/static/dit_xvg_show_distribution_plotly.png)

```bash
dit xvg_show_distribution -f gyrate.xvg -c 1,2 -m cdf -eg gnuplot
```

![dit_xvg_show_distribution_gnuplot](../docs/static/dit_xvg_show_distribution_gnuplot.png)



### xvg_show_stack

Create stacked area plots for selected data columns.

```bash
dit xvg_show_stack -f dssp_sc.xvg -c 2-7 -xs 0.001 -x "Time (ns)"
```

![dit_xvg_show_stack](../docs/static/dit_xvg_show_stack.png)



### xvg_show_scatter

Create scatter plots from two or three columns (third column for color mapping).

```bash
dit xvg_show_scatter -f gyrate.xvg -c 1,2,0 -zs 0.001 -z "Time(ns)" -eg plotly --x_precision 2 --y_precision 2
```

![dit_xvg_show_scatter_plotly](../docs/static/dit_xvg_show_scatter_plotly.png)

Note: Although column 0 (time) is selected, in scatter plots it's used for color mapping (third dimension), so adjustments use `-zs 0.001 -z Time(ns)`.



### xvg_energy_compute

Calculate intermolecular interaction energies using the interaction principle: Interaction Energy = Complex Energy - Molecule A Energy - Molecule B Energy.

Input three files: complex energy, molecule A energy, molecule B energy. Each file should contain exactly five columns (time, LJ(SR), Disper.corr., Coulomb(SR), Coul.recip.) in order.

```bash
dit xvg_energy_compute -f prolig.xvg pro.xvg lig.xvg -o results.xvg
```

Note: For more accurate results, consider using energy groups with extended cutoff in a rerun simulation.



### xvg_box_compare

Compare data using violin and scatter plots. Similar to `xvg_compare` but with different visualization.

```bash
dit xvg_box_compare -f gyrate.xvg -c 1,2,3,4 -l Gyrate Gx Gy Gz -z "Time(ns)" -zs 0.001
```

![dit_xvg_box_compare_matplotlib](../docs/static/dit_xvg_box_compare_matplotlib.png)

```bash
dit xvg_box_compare -f gyrate.xvg -c 1,2,3,4 -l Gyrate Gx Gy Gz -z "Time(ns)" -zs 0.001 -eg plotly
```

![dit_xvg_box_compare_plotly](../docs/static/dit_xvg_box_compare_plotly.png)

```bash
dit xvg_box_compare -f gyrate.xvg -c 1,2,3,4 -l Gyrate Gx Gy Gz -z "Time(ns)" -zs 0.001 -eg gnuplot -ymin 2
```

![dit_xvg_box_compare_gnuplot](../docs/static/dit_xvg_box_compare_gnuplot.png)

Hide scatter plots with `-m withoutScatter`:

```bash
dit xvg_box_compare -f gyrate.xvg -c 1,2,3,4 -l Gyrate Gx Gy Gz -z "Time(ns)" -zs 0.001 -m withoutScatter 
```

![dit_xvg_box_compare_matplotlib](../docs/static/dit_xvg_box_compare_matplotlib2.png)



### xvg_combine

Read data from multiple xvg files and combine them into a new xvg file.

```bash
dit xvg_combine -f RMSD.xvg Gyrate.xvg -c 0,1 1 -l RMSD Gyrate -x "Time(ps)"
```



### xvg_ave_bar

Scenario: You simulated three different ligands with a protein, each with three parallel simulations (9 trajectories total). You have 9 xvg files of hydrogen bonds over time. You want to calculate average hydrogen bonds for the stable period, then compare between systems.

This command calculates averages for each file, then computes mean and error for parallel simulations within each system.

```bash
dit xvg_ave_bar -f bar_0_0.xvg,bar_0_1.xvg bar_1_0.xvg,bar_1_1.xvg -c 1,2 -l MD_0 MD_1 -al Hbond Pair -csv hhh.csv -y Number
```

![dit_xvg_ave_bar_matplotlib](../docs/static/dit_xvg_ave_bar_matplotlib.png)

`-al` sets X-axis labels, `-csv` exports calculated data.

The error bars / final errors are the standard error across replica means: `std(replica means, ddof=1) / sqrt(number of replicas)`, not the frame-level standard error; a single replica gives nan.

With `--json`, only strict JSON (`schema_version: 1`) is printed on stdout, the two default text tables are suppressed, while `--csv` still writes CSV and `-o`/plotting behave as before (`--json` does not imply `-ns`; pair it with `-ns` in scripts). `groups[]` lists `legend`, `files[].columns[]` (`column_index` as selected, including `-c -1`; plus `legend`, `average`, `std_dev`, `std_err`), and `final[]` (`column_index`, `legend`, `average`, `std_err`); NaN/±Inf become `null`. Multiple `-c` groups still use only the first and warn on stderr.

```bash
dit xvg_ave_bar -f bar_0_0.xvg,bar_0_1.xvg bar_1_0.xvg,bar_1_1.xvg -c 1,2 -l MD_0 MD_1 -al Hbond Pair --json -ns
```



### xvg_rama

Convert phi/psi dihedral angle data from `gmx rama` to Ramachandran plot.

```bash
dit xvg_rama -f rama.xvg
```

![dit_xvg_rama](../docs/static/dit_xvg_rama.png)



### xpm_show

Visualize xpm files with five plotting engines (matplotlib, term, plotly, gnuplot, and plotext) and several modes. Matplotlib and term support four modes (`imshow` as the default when `-m` is omitted, plus `pcolormesh`, `3d`, and `contour`); plotly supports three (`pcolormesh` default, `3d`, and `contour`); gnuplot supports three (`imshow` default, `3d`, and `contour`, and an explicit `-m pcolormesh` is drawn as `imshow`); plotext has no mode choice and can only draw small matrices. For matplotlib and term, `-m` accepts only `pcolormesh`, `3d`, and `contour`, and `-m imshow` is rejected by argparse as an invalid choice with exit code 2.

For **Discrete** type xpm files, matplotlib's imshow and plotly/gnuplot's pcolormesh use original xpm colors. For **Continuous** type, colormap is applied. Colormap can be set via command line or style files.

Interpolation is available. For matplotlib's imshow, uses built-in interpolation. For other modes, uses scipy's RectBivariateSpline with `-ipf` for fold setting.

Use `-xmin`, `-xmax`, `-ymin`, `-ymax` to crop the matrix by pixel index.

```bash
dit xpm_show -f DSSP.xpm -xmin 1000 -xmax 2001
```

![dit_xpm_show_dssp](../docs/static/dit_xpm_show_dssp.png)

```bash
dit xpm_show -f fel.xpm
```

![dit_xpm_show_fel](../docs/static/dit_xpm_show_fel.png)

```bash
dit xpm_show -f fel.xpm -cmap Blues_r -ip bilinear
```

![dit_xpm_show_fel2](../docs/static/dit_xpm_show_fel2.png)

```bash
dit xpm_show -f fel.xpm -m pcolormesh -ip linear -ipf 5 -cmap Greys_r
```

![dit_xpm_show_fel3](../docs/static/dit_xpm_show_fel3.png)

```bash
dit xpm_show -f fel.xpm -m 3d --x_precision 1 --y_precision 2 --z_precision 0 -cmap summer --colorbar_location bottom 
```

![dit_xpm_show_fel4](../docs/static/dit_xpm_show_fel4.png)

```bash
dit xpm_show -f fel.xpm -m contour -cmap jet 
```

![dit_xpm_show_fel5](../docs/static/dit_xpm_show_fel5.png)

```bash
dit xpm_show -f fel.xpm -eg plotly -m 3d -cmap spectral
```

![dit_xpm_show_fel6](../docs/static/dit_xpm_show_fel6.png)

```bash
dit xpm_show -f fel.xpm -eg gnuplot -m 3d
```

![dit_xpm_show_fel7](../docs/static/dit_xpm_show_fel7.png)

Since v0.6.0, custom tick count is supported:

```bash
dit xpm_show -f dccm.xpm --x_numticks 5 --y_numticks 5 --z_numticks 5 -zmin -1
```

![dit_xpm_show_fel7](../docs/static/dit_xpm_show_8.png)


### xpm2csv

Convert xpm data to CSV format (X, Y, Z).

```bash
dit xpm2csv -f fel.xpm -o fel.csv
```



### xpm2dat

Convert xpm data to M*N matrix format.

```bash
dit xpm2dat -f fel.xpm -o fel.dat
```



### xpm_diff

Calculate the difference between two xpm files of the same size and physical meaning. Useful for comparing DCCM or DSSP changes.

```bash
dit xpm_diff -f DCCM0.xpm DCCM1.xpm -o DCCM0-1.xpm
```



### xpm_merge

Merge two xpm files diagonally (half and half). Useful for symmetric matrices where you want to show two different matrices side by side.

```bash
dit xpm_merge -f DCCM0.xpm DCCM1.xpm -o DCCM0-1.xpm
```



### dat_show

Read a cpptraj `.dat` file and plot its data columns as line plots. Supported layouts include one-dimensional numeric series (such as RMSD), multi-column tables (distances, per-residue statistics), and hydrogen-bond average tables containing string columns (such as `hbavg.dat`).

Columns are indexed from 0; column 0 is the X column and cannot be selected with `-c`. Use `-c` to choose columns for each input file, for example `-c 1,2`; each file is one group, and groups are separated by spaces (two files: `-c 1 1,2`). Without `-c`, every numeric Y column in each file is plotted.

Column 0 is usually the frame number and is **not necessarily time**. To get a time axis, scale and shift X with `-xs` and `-xp` (for example `-xs 0.001` for 0.001 ns per frame), or let cpptraj write a time column directly.

DIT does not support cpptraj `write noxcol` (the first column is not a known X column), pairwise `#F1 F2`, or `write invert` output. The first two formats are rejected explicitly during parsing; `write invert` cannot be detected automatically, so do not plot it as ordinary data columns.

When column 0 is not numeric (for example the acceptor and donor string columns of a hydrogen-bond average table), DIT uses 1-based row numbers as X values and labels the X axis `Index` by default. Matrix `.dat` files cannot be drawn with this command; use `dat_matrix` instead.

`-smv` shows moving averages (`-smv CI` adds the confidence interval, `-smv SD` adds a ±1×standard deviation band, `-smv SE` adds a ±1×standard error band, and `-smv origin` adds the original data). `-smv CI`, `-smv SD`, and `-smv SE` do not draw the original data as background. The other parameters, such as `-b`, `-e`, `-dt`, `-xs`, `-ys`, `-xp`, `-yp`, and `-l`, behave as in `xvg_compare`.

```bash
dit dat_show -f rmsd.dat
dit dat_show -f dist.dat -c 1,2 -ns -o dist.png
dit dat_show -f hbavg.dat -c 4
dit dat_show -f rmsd.dat dist.dat -c 1 1 -l RMSD Dist
dit dat_show -f rmsd.dat -c 1 -smv CI -ws 50 -cf 0.90
```

`--csv` exports the plotted data in **long format**. By default the header is `legend,x,y`, with one row per data point; with `-smv CI`, `-smv SD`, or `-smv SE` it is `legend,x,mvave,high,low`, and with `-smv origin` it is `legend,x,mvave,origin`.

```bash
dit dat_show -f rmsd.dat --csv rmsd.csv
```



### dat_matrix

Read a cpptraj `.dat` matrix file and draw it as a heatmap. Two matrix layouts are supported: a dense matrix (a row label header followed by numeric column labels and N*N values), and a long-format matrix (three columns `i j value`, or a header such as `#Res Res value`).

Heatmaps use `imshow` by default; matplotlib and term also support `pcolormesh`, `3d`, and `contour`; plotly supports `pcolormesh` (default), `3d`, and `contour`; gnuplot supports `imshow` (default), `3d`, and `contour`. The plotext engine does not support this command. Note that `imshow` is matplotlib's default, selected by **omitting `-m`**; the CLI does not accept `-m imshow` explicitly.

Set the colormap with `-cmap`, the colorbar range with `-zmin` and `-zmax`, crop the matrix with `-xmin`, `-xmax`, `-ymin`, and `-ymax` (pixel indices), and interpolate with `-ip` and `-ipf`. For matplotlib `imshow`, `-ip` is passed to the built-in imshow interpolation; for other modes and engines, `linear`, `cubic`, and `quintic` are available.

```bash
dit dat_matrix -f matrix.dat
dit dat_matrix -f uumatrix.dat -cmap jet
dit dat_matrix -f rmsd.dat -m pcolormesh -cmap solar
dit dat_matrix -f rmsd.dat -m 3d -x Frame -y Frame -z RMSD
dit dat_matrix -f fel.dat -m contour -ip linear -ipf 5
dit dat_matrix -f rmsd.dat -eg plotly -m 3d -cmap spectral
```

`--csv` exports the matrix in long `x,y,z` format.

```bash
dit dat_matrix -f rmsd.dat --csv matrix.csv
```



### agr_show

Read a cpptraj Grace file (`.agr` or `.xmgr`) and plot its datasets as lines. A Grace file can contain several datasets, each drawn as one line. Dataset numbers start at 1, so `-c 1,3` selects the first and third datasets.

Use `-c` per input file, for example `-c 1,3`; each file is one group, and groups are separated by spaces (two files: `-c 1 1`). Without `-c`, every dataset in each file is drawn. The legend defaults to the dataset legend in the Grace file, or `set N` when it has none; when several files are given, the file name is appended to the legend.

`-smv` shows moving averages (`-smv CI` also shows the confidence interval, `-smv SD` also shows a ±1×standard deviation band, `-smv SE` also shows a ±1×standard error band, and `-smv origin` also shows the original data; `-smv CI`, `-smv SD`, and `-smv SE` do not draw the original data as background). The other parameters, such as `-b`, `-e`, `-dt`, `-xs`, `-ys`, `-xp`, `-yp`, and `-l`, behave as in `dat_show`.

```bash
dit agr_show -f ac.agr
dit agr_show -f ac.agr -c 1,3 -ns -o ac.png
dit agr_show -f ac.agr -x Frame -y ACF -t Autocorrelation
dit agr_show -f ac.agr ac2.agr -c 1 1 -l ACF1 ACF2
dit agr_show -f ac.agr -c 1 -smv CI -ws 10 -cf 0.90
```

`--csv` exports the plotted data in **long format**. By default the header is `legend,x,y`; if a selected dataset carries yerror, the header is `legend,x,y,yerror`, with that column left empty for datasets without yerror. With `-smv CI`, `-smv SD`, or `-smv SE` it is `legend,x,mvave,high,low`, and with `-smv origin` it is `legend,x,mvave,origin`.

```bash
dit agr_show -f ac.agr --csv ac.csv
```



### web

`dit web` starts a browser workbench on your own machine for choosing files, setting parameters, drawing figures, and downloading results. It is a friendly entry point if you do not want to remember CLI flags, and it doubles as a parameter explorer for the command line.

See the [full web guide](web.html) for installation, launch options, the interface, a complete plotting walkthrough, output formats, style editing, run directories, and security notes.



### mdp_gen

Generate GROMACS mdp template files for common simulation types.

```bash
dit mdp_gen 
dit mdp_gen -o nvt.mdp
```



### show_style

Generate style control files for different plotting engines. Place customized files in the current directory and DIT will load them automatically.

```bash
dit show_style
dit show_style -eg plotly
dit show_style -eg gnuplot 
dit show_style -eg plotly -o dit_plotly.json
```



### find_center

Find the geometric center of atom groups in gro files.

```bash
dit find_center -f test.gro
dit find_center -f test.gro index.ndx
dit find_center -f test.gro index.ndx -m AllAtoms
```

`-m AllAtoms` searches for the nearest atom to the center from all atoms, not just the specified group.



### dccm_ascii

Convert covariance matrix ASCII output from `gmx covar` to dynamic cross-correlation matrix (DCCM) xpm file.

```bash
dit dccm_ascii -f covar.dat -o dccm.xpm
```



### dssp

Read the dat file from GROMACS 2023's `dssp` command and convert it to the DSSP outputs from GROMACS 2022 and earlier versions: one `.xpm` file and two `.xvg` files (`<base>_sc.xvg` records the number of residues per secondary structure along time; `<base>_residue.xvg` records frame counts per residue and secondary structure). `-o` sets the output file name: DIT uses its extension-stripped name as `<base>` and preserves other dots in the name, so `-o run.1.xpm` produces `run.1.xpm`, `run.1_sc.xvg`, and `run.1_residue.xvg`; without `-o`, `<base>` is `dit_dssp_gmx2023`. If any of the three outputs already exists, DIT uses one shared `<base>_<timestamp>` base name for all three files (appending a counter if a collision remains) instead of renaming only some of them.

```bash
dit dssp -f dssp.dat -o dssp.xpm
dit dssp -f dssp.dat -c 1-42,1-42,1-42 -b 1000 -e 2001 -dt 10 -x "Time (ps)"
```



### ndx_add

Add a new group to GROMACS index file.

```bash
dit ndx_add -f index.ndx -o test.ndx -al lig -c 1-10
dit ndx_add -al lig mol -c 1-10-3,11-21 21-42
```



### ndx_split

Split an index group evenly into multiple groups.

```bash
dit ndx_split -f index.ndx -al 1 2
dit ndx_split -f index.ndx -al Protein 2
dit ndx_split -f index.ndx -al Protein 2 -o test.ndx
```



### ndx_show

Read one or more GROMACS index files (`.ndx`) and print each group's number, name, and atom count. Group numbers are 0-based; use `-f/--input` to specify the file(s), and when several `.ndx` files are given they are all printed in order. The command only prints the result and writes no files.

```bash
dit ndx_show -f index.ndx
```



## Plotting Styles

Each plotting engine has independent style control. Use `dit show_style` to get default style files, modify them, and place in the current directory for DIT to load.

### matplotlib

matplotlib uses mplstyle files for style control. Reference: https://matplotlib.org/stable/tutorials/introductory/customizing.html#the-matplotlibrc-file

Default DIT mplstyle:

```bash
## Matplotlib style for DuIvyTools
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
image.aspect:       auto
figure.dpi:         100
savefig.dpi:        300
axes.prop_cycle:    cycler('color', ['38A7D0', 'F67088', '66C2A5', 'FC8D62', '8DA0CB', 'E78AC3', 'A6D854', 'FFD92F', 'E5C494', 'B3B3B3', '66C2A5', 'FC8D62'])
```

Key parameters:
- `legend.loc`: Legend position when `--legend_location` is default
- `axes.prop_cycle`: Color cycle for line plots



### plotly

plotly offers extensive customization through JSON template files. Almost all visual elements can be modified.

Resources:
- https://plotly.com/python/reference/index/
- https://github.com/AnnMarieW/dash-bootstrap-templates/tree/main/src/dash_bootstrap_templates/templates

Template structure:
```json
{
  "data": {
    "contour": [...]
  },
  "layout": {
    "legend": {...},
    "colorway": [...],
    "xaxis": {...},
    "yaxis": {...},
    "scene": {...}
  }
}
```

Key parameters:
- `legend`: Legend position and style
- `colorway`: Color cycle for plots
- `xaxis`, `yaxis`: Axis styling
- `scene`: 3D plot axis styling

#### Self-contained HTML

The plotly engine can also save the figure as one self-contained HTML file: plotly.js is embedded, so the file opens offline and can be shared or archived on its own.

```bash
dit xvg_compare -f energy.xvg -c 1,3 -eg plotly -o energy.html
dit xpm_show -f fel.xpm -eg plotly -m 3d -o fel.html
```

Use an `.html` suffix (a missing suffix is completed to `.html`; any other suffix is rejected). The file can be zoomed, panned, and inspected in any modern browser; add `-ns` to skip opening the browser window.



### gnuplot

Gnuplot is a classic scientific plotting tool. All customization is done through input scripts.

Default DIT gnuplot style:
```gnuplot
# define line styles
set style line 1 lt 1 lc rgb "#38A7D0"
set style line 2 lt 1 lc rgb "#F67088"
...
# define palette
set palette defined ( 0 '#2166AC', 1 '#4393C3', 2 '#92C5DE', ...)

set term pngcairo enhanced truecolor font "Arial, 14" fontscale 1 linewidth 2 pointscale 1 size 1400,1000
```

Resources:
- https://github.com/hesstobi/Gnuplot-Templates
- https://github.com/Gnuplotting/gnuplot-palettes



### plotext

Terminal-based plotting with limited customization. Best for quick previews.



### term

`term` is the inline terminal image engine among the five plotting engines. It reuses the matplotlib drawing classes (and therefore the DIT.mplstyle styles), renders the figure directly in the current terminal, and does not open a GUI window. Unlike `plotext`, which draws character art, `term` emits a real image.

```bash
dit xvg_show -f rmsd.xvg -eg term
dit xpm_show -f fel.xpm -eg term
```

Three terminal graphics protocols are supported and detected from the terminal's own identity variables:

- **Kitty graphics**: Kitty, WezTerm, Ghostty
- **iTerm2 OSC 1337 inline image**: iTerm2, Warp
- **Sixel**: Windows Terminal 1.22+, foot, mlterm, yaft, contour, and terminals whose `TERM` contains `sixel`

A plain `TERM=xterm` is not assumed to support Sixel. Detection only reads terminal identity variables; it sets no `DIT_*` variable and requires no user configuration.

With `-o`, `term` saves the figure first and then displays it; with `-ns` it does not display, and `-ns -o` only writes the file. If stdout is not a terminal or the terminal does not implement a supported protocol, DIT reports an explicit error and suggests another engine or `-o`; there is **no ANSI character-art fallback**.

The iTerm2 and Warp encoders follow the protocol specification and pass protocol-level tests, but the maintainer has no real iTerm2/Warp environment, so they are marked **not verified on real hardware**. Windows Terminal support currently only does basic cursor handling.



## Program Modules

DIT v0.5.0+ has improved modularity:

**File Parsers**

Support for xvg, xpm, ndx, mdp, pdb, and gro files:

```python
from DuIvyTools.DuIvyTools.FileParser import xvgParser, xpmParser, groParser, pdbParser, ndxParser, mdpParser
```

**Visualization Engines**

Five plotting engines for line, scatter, heatmap, and other plot types:

```python
from DuIvyTools.DuIvyTools.Visualizer import Visualizer_matplotlib
```

**Command Modules**

Each command is a class handling command logic and calling visualization modules. Direct API usage requires constructing parameter objects.



## Cite DuIvyTools

> DuIvyTools is open-source under GPLv3 license and has obtained software copyright.
>
> Free to use and modify for academic and personal purposes. **Commercial use is prohibited.**

Cite DuIvyTools by:

[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.6339993.svg)](https://doi.org/10.5281/zenodo.6339993)

### Citation records

These records come from Google Scholar citation alert emails. **Statistics are current as of 2026-12-16** (the most recent alert email is dated 2026-12-11): **127 articles** in total. Alerts only cover mentions that Google Scholar indexes, so this is a lower bound rather than a complete citation count.

The chart below is cumulative by the month the alert email arrived (not by publication date):

![Cumulative DuIvyTools citations by alert month](../docs/static/dit_citations_cumulative_by_month.png)

The curated record is available as a [citation CSV](../docs/static/citations/duivytools_citations.csv) (title, authors, journal, publication year, DOI, link and alert month). The full list below matches the CSV; authors and journal names that Google Scholar truncated end in `…`.

**Full citation list (127 records)**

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

A lot of time and effort has been spent developing DuIvyTools. If you find it useful, consider supporting its continued development.

![reward](../docs/static/reward.png)
