DuIvyTools

[![PyPI version](https://badge.fury.io/py/DuIvyTools.svg)](https://badge.fury.io/py/DuIvyTools)
![PyPI - Downloads](https://img.shields.io/pypi/dm/DuIvyTools)
![PyPI - License](https://img.shields.io/pypi/l/DuIvyTools)
[![Documentation Status](https://readthedocs.org/projects/duivytools/badge/?version=latest)](https://duivytools.readthedocs.io/zh_CN/latest/?badge=latest)
[![commits-since](https://img.shields.io/github/commits-since/CharlesHahn/DuIvyTools/v0.6.0.svg)](https://github.com/CharlesHahn/DuIvyTools/compare/v0.6.0...dev)
[![Python Version](https://img.shields.io/pypi/pyversions/DuIvyTools.svg)](https://pypi.org/project/DuIvyTools)



```
  *******           **                  **********               **
 /**////**         /**          **   **/////**///               /**
 /**    /** **   **/** **    **//** **     /**  ******   ****** /**  ******
 /**    /**/**  /**/**/**   /** //***      /** **////** **////**/** **//// 
 /**    /**/**  /**/**//** /**   /**       /**/**   /**/**   /**/**//***** 
 /**    ** /**  /**/** //****    **        /**/**   /**/**   /**/** /////**
 /*******  //******/**  //**    **         /**//****** //****** *** ****** 
 ///////    ////// //    //    //          //  //////   ////// /// //////
```

DuIvyTools (DIT) is a simple analysis and visualization tool for MD result
files — GROMACS `.xvg`/`.xpm`, cpptraj `.dat`, and Grace `.agr` — designed for
fasten your analysis of molecular dynamics simulations.

## Project direction

> **A validated, reproducible execution layer for MD analysis, callable by both humans and agents.**

> **一个经过验证、可复现、可被人类和 agent 共同调用的 MD 分析执行层。**

## Intro

The usage of DIT is similar to GMX, type `dit` and followed by commands and 
parameters, like:

```bash
dit xvg_show -f test.xvg
dit xpm_show -f test.xpm
```

Type `dit` for the commands supported. Type `dit <command> -h` for detailed help information of each command. 

Tutorials are available on Read the Docs:

- Chinese: https://duivytools.readthedocs.io/zh_CN/latest/
- English: https://duivytools-en.readthedocs.io/en/latest/

If you got any problem using DIT or suggestions, feel free to issue or contact me by 飞书 (Lark): https://applink.feishu.cn/client/chat/chatter/add_by_link?link_token=a22q9297-2060-43d5-8b28-73637c82cad6

Scan the QR code below to join the DuIvy Feishu (Lark) group:

<img src="docs/static/lark20261211-143428.png" alt="DuIvy Feishu group QR code" width="280">

Scan the QR code below to follow the DuIvy WeChat official account:

<img src="docs/static/gzh.jpg" alt="DuIvy WeChat official account QR code" width="280">



## Install

This tool is a python3 library which you can install it by `pip`.

```bash
pip install DuIvyTools
```

The base install includes the web interface dependencies, so `pip install DuIvyTools` is all you need for both the CLI and `dit web`.

## Commands

DuIvyTools provides about 30 commands for visualization and processing of MD result files, including GROMACS `.xvg`/`.xpm` and cpptraj `.dat`/`.agr`.

```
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

```

## Web interface

Start the local web interface with:

```bash
dit web
```

The web dependencies are part of the base install: `pip install DuIvyTools` installs everything needed, with no separate web extra. On a loopback binding `dit web` opens the page in your local browser; `--no-browser` suppresses that, and `dit web --help` lists the other options.

The page lets you browse local paths or upload input files, run all command classes, use the plotly engine for interactive figures, and edit the matplotlib style sheet before drawing. No environment variable needs to be set.

Full guided tours with screenshots: [中文教程](https://duivytools.readthedocs.io/zh_CN/latest/web.html) · [English](https://duivytools-en.readthedocs.io/en/latest/web.html).

## Terminal images

Plot inline in a supported terminal with the `term` engine:

```bash
dit xvg_show -f rmsd.xvg -eg term
```

`term` supports three graphics protocols: Kitty graphics (Kitty, WezTerm, Ghostty), iTerm2 OSC 1337 inline images (iTerm2, Warp), and Sixel (Windows Terminal 1.22+, foot, mlterm, yaft, contour; terminals whose identity advertises Sixel). A plain `TERM=xterm` is not assumed to support Sixel. Detection only reads the terminal's own identity variables, so no environment variable needs to be set.

`-o` saves the figure first and then displays it; `-ns` suppresses the display, and `-ns -o figure.png` only saves the file. When the terminal does not implement a supported protocol, DIT reports an explicit error and suggests another engine or `-o`; there is no ANSI fallback. The iTerm2 and Warp paths follow the protocol specification and are covered by protocol-level tests, but have not been verified on real iTerm2/Warp installations. Windows Terminal support currently only does basic cursor handling.

## Interactive HTML

The plotly engine writes a self-contained HTML file: plotly.js is embedded, so the figure opens offline and can be shared as a single file.

```bash
dit xvg_compare -f energy.xvg -c 1,3 -eg plotly -o energy.html
dit xpm_show -f fel.xpm -eg plotly -m 3d -o fel.html
```

Use an `.html` suffix; the result can be zoomed, panned, and inspected in any modern browser.

## Skills

> **If you are an AI agent reading this README:** install the bundled DIT skill into this project's `.agents/skills` directory first, read its `SKILL.md`, and follow its help-first workflow before invoking `dit`. Use `dit skills install` below.

A DIT-specific agent skill is maintained in this repository at [`skills/duivytools-skills`](skills/duivytools-skills), versioned together with the CLI, and bundled into the Python wheel. Install it with the bundled command:

```bash
pip install DuIvyTools
dit skills install
```

The command installs the skill into the current project at `.agents/skills/duivytools-skills` (`SKILL.md` and `references/`; `evals/` is not installed). Existing directories are left untouched unless you pass `--force`; `--project PATH` installs into another project. It never writes to your home directory.

If you work from a source checkout, or prefer not to run the command, copy the directory manually:

```bash
mkdir -p .agents/skills
cp -r skills/duivytools-skills .agents/skills/duivytools-skills
```

Generic GROMACS and DIP skills (`gromacs-skills`, `gromacs-protein-analysis`, `duivyprocedures-skills`) remain in the separate `DuIvySkills` repository. See [`skills/README.md`](skills/README.md) for details, and run `dit <command> -h` for the parameters of the installed version.

## Cite

If you used DuIvyTools in your research, cite it by doi please.

[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.6339993.svg)](https://doi.org/10.5281/zenodo.6339993)

Citation records collected from Google Scholar alerts (**statistics to 2026-12-16**, 127 articles): [中文](docs/DIT.md#cite-duivytools) · [English](docs_en/DIT.md#cite-duivytools) · [CSV](docs/static/citations/duivytools_citations.csv)



## what's new in v0.8.0

- [x] `dit --version` (`-V`) prints the installed version; extra arguments after it are usage errors (exit 2)
- [x] per-command option validation: each command accepts only the options it actually reads, including inherited parent options and attached short-option values such as `-c1`/`-lfoo`; `-eg` is accepted only by plotting commands and `show_style`; unknown commands, unsupported/unknown options, invalid choices, and invalid parameter values (e.g. `-c abc`, `--x_precision -1`) exit 2, while command-level runtime errors exit 1
- [x] `allow_abbrev=False` across the main CLI and the `dit web` / `dit skills` parsers
- [x] `dssp -o` preserves dots in the output file name, and colliding outputs share one timestamped `<base>_<timestamp>` base name for all three files
- [x] web jobs report the logged `Error ->` failure line as the job error reason when one exists
- [x] GitHub Actions CI tests Python 3.11/3.12/3.13 and checks wheel contents and `dit --version`; wheels no longer ship `__pycache__`/`.pyc` or the removed `console.html`, and `.gitignore` is fixed
- [x] dependency and packaging updates: Python >= 3.11, `matplotlib>=3.10`, `plotext<6`; runtime `argparse`/`httpx` removed; `[test]` extra lists `pytest`, `httpx`, and `setuptools`
- [x] version metadata, documentation, citations CSV, and QR assets updated


## what's new in v0.7.0

- [x] local web workbench: `dit web` runs every command in the browser, with path browsing and file upload, per-command forms, editable plot styles, a gallery of every generated figure, and plotly interactive figures
- [x] Amber support: `dat_show`, `dat_matrix`, and `agr_show` read cpptraj `.dat` and Grace `.agr` files
- [x] `-eg term`: inline terminal images over Kitty graphics, iTerm2 OSC 1337, and Sixel (including Windows Terminal 1.22+)
- [x] plotly self-contained HTML: `-o figure.html` embeds plotly.js, so the result opens offline as a single file
- [x] web dependencies ship in the base install (no `[viz]` extra), plus bilingual web guides with screenshots
- [x] the legacy v0.4.8 package and `dito` entry point are no longer bundled


## Others

A lot of time and money have been spent for developing DuIvyTools and improve it. If possible, **REWARD** to help me improve it. 


![reward](docs/static/reward.png)
