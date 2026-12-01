"""
core module is part of DuIvyTools. This module provides the pure functions that
back the local web interface: the declarative schema of the 24 DIT commands,
argv assembly and validation, and read-only workspace / artifact scanning.

Nothing in this module starts a process, installs a dependency, or writes into a
user workspace. Every path that the web layer may write is rebuilt inside the
per-job run directory before it reaches the CLI.

Written by DuIvy and provided to you by GPLv3 license.
"""

from __future__ import annotations

import contextlib
import io
import json
import logging
import os
import re
import shlex
import sys
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Mapping, Sequence

base = os.path.dirname(os.path.realpath(os.path.join(__file__, "..")))
if base not in sys.path:
    sys.path.insert(0, base)

# --------------------------------------------------------------------------- #
# Constants
# --------------------------------------------------------------------------- #

FIGURE_ENGINE = "matplotlib"

#: Order of the four file kinds in the sidebar (ui-design §3).
SUPPORTED_INPUT_KINDS: tuple[str, ...] = ("xvg", "xpm", "ndx", "gro")

_WORKSPACE_KIND_BY_SUFFIX: dict[str, str] = {
    ".xvg": "xvg",
    ".xpm": "xpm",
    ".ndx": "ndx",
    ".gro": "gro",
}

#: Files no sidebar section lists, but a form picker must still offer: the ascii
#: dumps consumed by ``dssp`` and ``dccm_ascii``. They are collected apart from
#: ``groups`` so that the sidebar keeps showing exactly the four command kinds
#: (ui-design §3/§4) while the pickers can still autocomplete a real file.
_OTHER_INPUT_SUFFIXES: tuple[str, ...] = (".dat", ".txt", ".ascii")

#: ``FileEntry.kind`` of a file collected in ``WorkspaceIndex.others``.
OTHER_KIND = "other"

#: Upper bound of files taken from a single directory, to survive a pathological
#: workspace (a directory with 10^6 siblings) without freezing the request thread.
MAX_FILES_PER_DIR = 5000

#: Extensions used for the file pickers of the "ascii input" commands. Their
#: input is a gmx ascii dump, so no single suffix can be required.
_ASCII_INPUT_SUFFIXES: tuple[str, ...] = (".dat", ".txt", ".xvg", ".ascii")

ARTIFACT_IMAGE_SUFFIXES: frozenset[str] = frozenset({".png", ".svg", ".pdf"})
ARTIFACT_TEXT_SUFFIXES: frozenset[str] = frozenset(
    {".csv", ".dat", ".xvg", ".xpm", ".ndx", ".mdp", ".style", ".mplstyle",
     ".gpstyle", ".json", ".txt"}
)

#: Name of the log file the web layer itself writes into the run directory, so it
#: must not be advertised as a command artifact.
RUN_LOG_NAME = "run.log"

RECENT_WORKSPACES_LIMIT = 10
CACHE_DIR_ENV = "DIT_WEB_CACHE_DIR"

_ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")
_PATH_SEPARATOR_RE = re.compile(r"[\\/]+")

#: Commands whose ``-o`` value is *not* a free path: DIT matches it against its
#: own bundled catalogs (mdp_gen / show_style) or derives the three output names
#: from it with ``output.split(".")[0]`` (dssp). An absolute path would either
#: disable the copy or be truncated at the first dot of the *directory* name, so
#: these three keep a bare file name and ``cwd=<run_dir>`` (plan D4) supplies the
#: isolation.
_BARE_OUTPUT_COMMANDS: frozenset[str] = frozenset({"mdp_gen", "show_style", "dssp"})

#: Output name injected for every write command, so that no run can fall back on a
#: DIT default name. Those defaults are built as
#: ``f"dit_{input.split('.')[0]}.csv"``, i.e. from the *absolute* input path, and
#: produce names such as ``dit_D:\data\gibbs.csv`` that cannot even be opened.
#: The three bare-output commands list the catalog name DIT expects instead.
_DEFAULT_OUTPUT_NAMES: dict[str, str] = {
    "xvg_energy_compute": "xvg_energy_compute.xvg",
    "xvg_combine": "xvg_combine.xvg",
    "xpm2csv": "xpm2csv.csv",
    "xpm2dat": "xpm2dat.dat",
    "xpm_diff": "xpm_diff.xpm",
    "xpm_merge": "xpm_merge.xpm",
    "mdp_gen": "blank.mdp",
    "show_style": "DIT.mplstyle",
    "dccm_ascii": "dccm_ascii.xpm",
    "dssp": "dssp.xpm",
    "ndx_add": "ndx_add.ndx",
    "ndx_split": "ndx_split.ndx",
}

_MDP_TEMPLATES: tuple[str, ...] = (
    "blank.mdp",
    "em.mdp",
    "ions.mdp",
    "md.mdp",
    "npt.mdp",
    "nvt.mdp",
)


# --------------------------------------------------------------------------- #
# Data classes
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class ParamSpec:
    """One command line option, declared for the web form.

    ``flag`` is the short form that is passed to the CLI (``-f``); ``long_flag``
    is the long form (``--input``). Flags without a short form carry the long
    form in both fields, exactly like argparse does.

    ``kind`` drives the widget and the value handling, and is one of ``flag``
    (boolean switch), ``text``, ``int``, ``float``, ``choice``, ``multi_text``,
    ``file`` or ``file_multi``.

    ``nargs`` mirrors the CLI arity: ``"+"`` means one or more values, an ``int``
    means exactly that many, ``None`` means exactly one.

    ``slots`` marks a multi-value field whose count and order are meaningful
    (``xvg_energy_compute`` needs prolig/pro/lig by order); empty means the field
    is a variable length list the user may grow or shrink.

    ``default`` is only a form prefill hint; ``None`` leaves the value to the CLI
    defaults so that the generated argv stays free of redundant options.
    """

    name: str
    flag: str
    long_flag: str
    kind: str
    help: str
    required: bool = False
    choices: tuple[str, ...] = ()
    default: object = None
    accepts: tuple[str, ...] = ()
    nargs: object = None
    slots: tuple[str, ...] = ()


@dataclass(frozen=True)
class CommandSpec:
    """One DIT command and everything the web layer needs to render and run it."""

    name: str
    summary: str
    group: str
    output_kind: str
    writes_files: bool
    params: tuple[ParamSpec, ...]
    example: str = ""


@dataclass(frozen=True)
class FieldError:
    """A field level validation error, addressed by ``ParamSpec.name``."""

    field: str
    message: str


@dataclass(frozen=True)
class FileEntry:
    """One workspace file, addressed by its posix style path relative to the root."""

    path: str
    name: str
    kind: str
    size: int
    mtime_ns: int


@dataclass(frozen=True)
class WorkspaceIndex:
    """The workspace tree grouped by file kind; every supported kind is present.

    ``groups`` holds the four kinds the sidebar shows. ``others`` holds the ascii
    dumps that no sidebar section lists but a form picker may offer; it defaults
    to empty so existing construction sites stay valid.
    """

    root: str
    groups: dict[str, tuple[FileEntry, ...]]
    others: tuple[FileEntry, ...] = ()


@dataclass(frozen=True)
class Artifact:
    """One file produced by a finished job."""

    name: str
    rel_path: str
    size: int
    kind: str


class OutOfRoot(ValueError):
    """Raised when a user supplied path would leave the workspace root."""


# --------------------------------------------------------------------------- #
# The flag table: one entry per real ``Parameters`` flag
# --------------------------------------------------------------------------- #


def _flag(
    name: str,
    flag: str,
    long_flag: str,
    kind: str,
    help_text: str,
    **kwargs: Any,
) -> ParamSpec:
    """Build one canonical flag entry, kept short so the table below stays readable."""
    return ParamSpec(
        name=name,
        flag=flag,
        long_flag=long_flag,
        kind=kind,
        help=help_text,
        **kwargs,
    )


_FLAG_SPECS: tuple[ParamSpec, ...] = (
    _flag("input", "-f", "--input", "file_multi",
          "specify the input file or files", nargs="+"),
    _flag("output", "-o", "--output", "text", "specify the output file"),
    _flag("columns", "-c", "--columns", "multi_text",
          "select the column indexs for visualization or calculation,"
          " or input numerical list", nargs="+"),
    _flag("legends", "-l", "--legends", "multi_text",
          "specify the legends of figure or data", nargs="+"),
    _flag("begin", "-b", "--begin", "int",
          "specify the index for beginning (include)"),
    _flag("end", "-e", "--end", "int",
          "specify the index for ending (not include)"),
    _flag("dt", "-dt", "--dt", "int", "specify the index step, default to 1"),
    _flag("xlabel", "-x", "--xlabel", "text",
          "specify the xlabel of figure or data"),
    _flag("ylabel", "-y", "--ylabel", "text",
          "specify the ylabel of figure or data"),
    _flag("zlabel", "-z", "--zlabel", "text",
          "specify the zlabel of figure or data"),
    _flag("title", "-t", "--title", "text",
          "specify the title of figure or data"),
    _flag("xmin", "-xmin", "--xmin", "float",
          "specify the X value limitation, x_min"),
    _flag("xmax", "-xmax", "--xmax", "float",
          "specify the X value limitation, x_max"),
    _flag("ymin", "-ymin", "--ymin", "float",
          "specify the Y value limitation, y_min"),
    _flag("ymax", "-ymax", "--ymax", "float",
          "specify the Y value limitation, y_max"),
    _flag("zmin", "-zmin", "--zmin", "float",
          "specify the Z value limitation, z_min"),
    _flag("zmax", "-zmax", "--zmax", "float",
          "specify the Z value limitation, z_max"),
    _flag("x_precision", "--x_precision", "--x_precision", "int",
          "specify the precision of X values for visualization"),
    _flag("y_precision", "--y_precision", "--y_precision", "int",
          "specify the precision of Y values for visualization"),
    _flag("z_precision", "--z_precision", "--z_precision", "int",
          "specify the precision of Z values for visualization"),
    _flag("xshrink", "-xs", "--xshrink", "float",
          "modify X values by multipling xshrink, default to 1.0"),
    _flag("yshrink", "-ys", "--yshrink", "float",
          "modify Y values by multipling yshrink, default to 1.0"),
    _flag("zshrink", "-zs", "--zshrink", "float",
          "modify Z values by multipling zshrink, default to 1.0"),
    _flag("xplus", "-xp", "--xplus", "float",
          "modify X values by plusing xplus, default to 0.0"),
    _flag("yplus", "-yp", "--yplus", "float",
          "modify Y values by plusing yplus, default to 0.0"),
    _flag("zplus", "-zp", "--zplus", "float",
          "modify Z values by plusing zplus, default to 0.0"),
    _flag("x_numticks", "--x_numticks", "--x_numticks", "int",
          "specify the xtick number for visualization"),
    _flag("y_numticks", "--y_numticks", "--y_numticks", "int",
          "specify the ytick number for visualization"),
    _flag("z_numticks", "--z_numticks", "--z_numticks", "int",
          "specify the ztick number for visualization"),
    _flag("showMV", "-smv", "--showMV", "choice",
          "whether to show moving averages of data, default is no; if -smv is"
          " set, the original data will be shown as background; 'CI' for showing"
          " the moving averages with confidence interval",
          choices=("origin", "CI"), nargs="?"),
    _flag("windowsize", "-ws", "--windowsize", "int",
          "window size for moving average calculation, default to 50"),
    _flag("confidence", "-cf", "--confidence", "float",
          "confidence for confidence interval calculation, default to 0.95"),
    _flag("alpha", "--alpha", "--alpha", "float", "the alpha of figure items"),
    _flag("csv", "-csv", "--csv", "text", "store data into csv file"),
    _flag("engine", "-eg", "--engine", "choice",
          "specify the engine for plotting: 'matplotlib', 'plotext', 'plotly',"
          " 'gnuplot'",
          choices=("matplotlib", "plotext", "plotly", "gnuplot")),
    _flag("colormap", "-cmap", "--colormap", "text",
          "specify the colormap applied for figures, available for 'matplotlib'"
          " and 'plotly' engine"),
    _flag("colorbar_location", "--colorbar_location", "--colorbar_location",
          "choice",
          "the location of colorbar, also determining the orientation of"
          " colorbar, ['left', 'top', 'bottom', 'right'], available for"
          " 'matplotlib'",
          choices=("left", "top", "bottom", "right")),
    _flag("legend_location", "--legend_location", "--legend_location", "choice",
          "the location of legend box, ['inside', 'outside'], available for"
          " 'matplotlib' and 'gnuplot'",
          choices=("inside", "outside")),
    _flag("legend_ncol", "--legend_ncol", "--legend_ncol", "int",
          "the number of columns of legend, default to 1, available for"
          " 'matplotlib'"),
    _flag("mode", "-m", "--mode", "choice",
          "additional parameter: 'withoutScatter' will NOT show scatter plot for"
          " 'xvg_box_compare'; 'imshow', 'pcolormesh', '3d', 'contour' were used"
          " for 'xpm_show' command; 'AllAtoms' were used for 'find_center'"
          " command; 'cdf' and 'pdf' are for 'xvg_show_distribution' command;",
          choices=("withoutScatter", "pcolormesh", "3d", "contour", "AllAtoms",
                   "pdf", "cdf")),
    _flag("additional_list", "-al", "--additional_list", "multi_text",
          "additional parameters. Used to set xtitles for 'xvg_ave_bar'",
          nargs="+"),
    _flag("interpolation", "-ip", "--interpolation", "text",
          "specify the interpolation method, default to None"),
    _flag("interpolation_fold", "-ipf", "--interpolation_fold", "int",
          "specify the interpolation fold, default to 10"),
)

_FLAGS: dict[str, ParamSpec] = {spec.name: spec for spec in _FLAG_SPECS}


def _P(name: str, **overrides: Any) -> ParamSpec:
    """Return the canonical flag spec, specialised for one command.

    Only the fields a given command actually narrows (accepted suffixes,
    requiredness, the relevant slice of the choices, the arity) are overridden,
    so that flag names and help texts can never drift between commands.
    """
    return replace(_FLAGS[name], **overrides)


# --------------------------------------------------------------------------- #
# The 24 command specifications
# --------------------------------------------------------------------------- #

_COMMAND_SPECS: tuple[CommandSpec, ...] = (
    # ---------------------------------------------------------------- xvg ---
    CommandSpec(
        name="xvg_show",
        summary="Visualize all data columns of xvg files.",
        group="xvg",
        output_kind="figure",
        writes_files=False,
        params=(
            _P("input", accepts=(".xvg",), required=True),
            _P("legends"),
            _P("begin"),
            _P("end"),
            _P("dt"),
            _P("xlabel"),
            _P("ylabel"),
            _P("title"),
            _P("xmin"),
            _P("xmax"),
            _P("ymin"),
            _P("ymax"),
            _P("x_precision"),
            _P("y_precision"),
            _P("xshrink"),
            _P("yshrink"),
            _P("xplus"),
            _P("yplus"),
            _P("x_numticks"),
            _P("y_numticks"),
            _P("legend_location"),
            _P("legend_ncol"),
        ),
        example="dit xvg_show -f RMSD.xvg",
    ),
    CommandSpec(
        name="xvg_compare",
        summary="Compare selected data columns of several xvg files.",
        group="xvg",
        output_kind="figure+file",
        writes_files=True,
        params=(
            _P("input", accepts=(".xvg",), required=True),
            _P("columns", required=True),
            _P("legends"),
            _P("begin"),
            _P("end"),
            _P("dt"),
            _P("xlabel"),
            _P("ylabel"),
            _P("title"),
            _P("xmin"),
            _P("xmax"),
            _P("ymin"),
            _P("ymax"),
            _P("x_precision"),
            _P("y_precision"),
            _P("xshrink"),
            _P("yshrink"),
            _P("xplus"),
            _P("yplus"),
            _P("x_numticks"),
            _P("y_numticks"),
            _P("showMV"),
            _P("windowsize"),
            _P("confidence"),
            _P("alpha"),
            _P("csv"),
            _P("legend_location"),
            _P("legend_ncol"),
        ),
        example="dit xvg_compare -f RMSD.xvg Gyrate.xvg -c 1 1 -l RMSD(nm) Gyrate(nm)",
    ),
    CommandSpec(
        name="xvg_ave",
        summary="Print the averages, standard deviations and standard errors"
                " of the data columns of xvg files.",
        group="xvg",
        output_kind="text",
        writes_files=False,
        params=(
            _P("input", accepts=(".xvg",), required=True),
            _P("output"),
            _P("begin"),
            _P("end"),
            _P("dt"),
        ),
        example="dit xvg_ave -f RMSD.xvg -b 1000 -e 2001 -o RMSD_ave.dat",
    ),
    CommandSpec(
        name="xvg_energy_compute",
        summary="Compute the binding energy (prolig - pro - lig) from three"
                " energy xvg files; the order is fixed.",
        group="xvg",
        output_kind="file",
        writes_files=True,
        params=(
            _P("input", accepts=(".xvg",), required=True,
               slots=("prolig.xvg", "pro.xvg", "lig.xvg")),
            _P("output"),
        ),
        example="dit xvg_energy_compute -f prolig.xvg pro.xvg lig.xvg",
    ),
    CommandSpec(
        name="xvg_combine",
        summary="Combine selected data columns of xvg files into one xvg file.",
        group="xvg",
        output_kind="file",
        writes_files=True,
        params=(
            _P("input", accepts=(".xvg",), required=True),
            _P("output"),
            _P("columns", required=True),
            _P("legends"),
            _P("begin"),
            _P("end"),
            _P("dt"),
            _P("xlabel"),
            _P("ylabel"),
            _P("title"),
            _P("yshrink"),
            _P("yplus"),
        ),
        example="dit xvg_combine -f RMSD.xvg Gyrate.xvg -c 0,1 1 -l RMSD Gyrate -x Time(ps)",
    ),
    CommandSpec(
        name="xvg_show_distribution",
        summary="Show the distribution, or the kernel density estimate (pdf/cdf),"
                " of selected xvg columns.",
        group="xvg",
        output_kind="figure+file",
        writes_files=True,
        params=(
            _P("input", accepts=(".xvg",), required=True),
            _P("columns", required=True),
            _P("legends"),
            _P("begin"),
            _P("end"),
            _P("dt"),
            _P("xlabel"),
            _P("ylabel"),
            _P("title"),
            _P("xmin"),
            _P("xmax"),
            _P("ymin"),
            _P("ymax"),
            _P("x_precision"),
            _P("y_precision"),
            _P("x_numticks"),
            _P("y_numticks"),
            _P("alpha"),
            _P("csv"),
            _P("legend_location"),
            _P("legend_ncol"),
            _P("mode", choices=("pdf", "cdf")),
            _P("additional_list"),
        ),
        example="dit xvg_show_distribution -f RMSD.xvg Gyrate.xvg -c 1 1",
    ),
    CommandSpec(
        name="xvg_show_scatter",
        summary="Show selected xvg data as a scatter plot, optionally colored by"
                " a third column.",
        group="xvg",
        output_kind="figure",
        writes_files=False,
        params=(
            _P("input", accepts=(".xvg",), required=True),
            _P("columns", required=True),
            _P("legends"),
            _P("begin"),
            _P("end"),
            _P("dt"),
            _P("xlabel"),
            _P("ylabel"),
            _P("zlabel"),
            _P("title"),
            _P("xmin"),
            _P("xmax"),
            _P("ymin"),
            _P("ymax"),
            _P("zmin"),
            _P("zmax"),
            _P("x_precision"),
            _P("y_precision"),
            _P("z_precision"),
            _P("xshrink"),
            _P("yshrink"),
            _P("zshrink"),
            _P("xplus"),
            _P("yplus"),
            _P("zplus"),
            _P("x_numticks"),
            _P("y_numticks"),
            _P("z_numticks"),
            _P("alpha"),
            _P("colormap"),
            _P("colorbar_location"),
            _P("legend_location"),
            _P("legend_ncol"),
        ),
        example="dit xvg_show_scatter -f Gyrate.xvg -c 1,2",
    ),
    CommandSpec(
        name="xvg_show_stack",
        summary="Show selected xvg data as a stack area plot.",
        group="xvg",
        output_kind="figure",
        writes_files=False,
        params=(
            _P("input", accepts=(".xvg",), required=True),
            _P("columns", required=True),
            _P("legends"),
            _P("begin"),
            _P("end"),
            _P("dt"),
            _P("xlabel"),
            _P("ylabel"),
            _P("title"),
            _P("xmin"),
            _P("xmax"),
            _P("ymin"),
            _P("ymax"),
            _P("x_precision"),
            _P("y_precision"),
            _P("xshrink"),
            _P("yshrink"),
            _P("xplus"),
            _P("yplus"),
            _P("x_numticks"),
            _P("y_numticks"),
            _P("alpha"),
            _P("legend_location"),
            _P("legend_ncol"),
        ),
        example="dit xvg_show_stack -f dssp_sc.xvg -c 2-7",
    ),
    CommandSpec(
        name="xvg_box_compare",
        summary="Compare xvg data by violin plots, with scatters colored by the"
                " first column.",
        group="xvg",
        output_kind="figure",
        writes_files=False,
        params=(
            _P("input", accepts=(".xvg",), required=True),
            _P("columns", required=True),
            _P("legends"),
            _P("begin"),
            _P("end"),
            _P("dt"),
            _P("xlabel"),
            _P("ylabel"),
            _P("zlabel"),
            _P("title"),
            _P("xmin"),
            _P("xmax"),
            _P("ymin"),
            _P("ymax"),
            _P("zmin"),
            _P("zmax"),
            _P("x_precision"),
            _P("y_precision"),
            _P("z_precision"),
            _P("yshrink"),
            _P("zshrink"),
            _P("yplus"),
            _P("zplus"),
            _P("y_numticks"),
            _P("z_numticks"),
            _P("alpha"),
            _P("colormap"),
            _P("colorbar_location"),
            _P("mode", choices=("withoutScatter",)),
        ),
        example="dit xvg_box_compare -f RMSD.xvg -c 1 -cmap jet --alpha 1.0",
    ),
    CommandSpec(
        name="xvg_ave_bar",
        summary="Compare the averages of groups of xvg files by bar plot;"
                " a group is written as files joined by commas.",
        group="xvg",
        output_kind="figure+file",
        writes_files=True,
        params=(
            _P("input", accepts=(".xvg",), required=True),
            _P("columns", required=True),
            _P("legends"),
            _P("begin"),
            _P("end"),
            _P("dt"),
            _P("xlabel"),
            _P("ylabel"),
            _P("title"),
            _P("xmin"),
            _P("xmax"),
            _P("ymin"),
            _P("ymax"),
            _P("x_precision"),
            _P("y_precision"),
            _P("x_numticks"),
            _P("y_numticks"),
            _P("csv"),
            _P("legend_location"),
            _P("legend_ncol"),
            _P("additional_list"),
        ),
        example="dit xvg_ave_bar -f 0_0.xvg,0_1.xvg,0_2.xvg 1_0.xvg,1_1.xvg,1_2.xvg"
                " -c 1,2 -l MD_0 MD_1 -al data_1 data_2 -csv ave_bar.csv",
    ),
    CommandSpec(
        name="xvg_rama",
        summary="Draw a Ramachandran plot from an xvg file generated by `gmx rama`.",
        group="xvg",
        output_kind="figure",
        writes_files=False,
        params=(
            _P("input", accepts=(".xvg",), required=True),
            _P("xlabel"),
            _P("ylabel"),
            _P("title"),
            _P("x_precision"),
            _P("y_precision"),
        ),
        example="dit xvg_rama -f rama.xvg",
    ),
    # ---------------------------------------------------------------- xpm ---
    CommandSpec(
        name="xpm_show",
        summary="Visualize an xpm matrix: imshow by default, pcolormesh / 3d /"
                " contour via `-m`.",
        group="xpm",
        output_kind="figure",
        writes_files=False,
        params=(
            _P("input", accepts=(".xpm",), required=True),
            _P("xlabel"),
            _P("ylabel"),
            _P("zlabel"),
            _P("title"),
            _P("xmin"),
            _P("xmax"),
            _P("ymin"),
            _P("ymax"),
            _P("zmin"),
            _P("zmax"),
            _P("x_precision"),
            _P("y_precision"),
            _P("z_precision"),
            _P("xshrink"),
            _P("yshrink"),
            _P("zshrink"),
            _P("xplus"),
            _P("yplus"),
            _P("zplus"),
            _P("x_numticks"),
            _P("y_numticks"),
            _P("z_numticks"),
            _P("alpha"),
            _P("colormap"),
            _P("colorbar_location"),
            _P("legend_location"),
            _P("legend_ncol"),
            _P("mode", choices=("pcolormesh", "3d", "contour")),
            _P("interpolation"),
            _P("interpolation_fold"),
        ),
        example="dit xpm_show -f FEL.xpm",
    ),
    CommandSpec(
        name="xpm2csv",
        summary="Convert xpm data into a csv file in (x, y, z) form.",
        group="xpm",
        output_kind="file",
        writes_files=True,
        params=(
            _P("input", accepts=(".xpm",), required=True),
            _P("output"),
            _P("xlabel"),
            _P("ylabel"),
            _P("zlabel"),
            _P("xshrink"),
            _P("yshrink"),
            _P("zshrink"),
            _P("xplus"),
            _P("yplus"),
            _P("zplus"),
        ),
        example="dit xpm2csv -f FEL.xpm -o fel.csv",
    ),
    CommandSpec(
        name="xpm2dat",
        summary="Convert xpm data into a dat file in matrix form.",
        group="xpm",
        output_kind="file",
        writes_files=True,
        params=(
            _P("input", accepts=(".xpm",), required=True),
            _P("output"),
            _P("xlabel"),
            _P("ylabel"),
            _P("zlabel"),
            _P("xshrink"),
            _P("yshrink"),
            _P("zshrink"),
            _P("xplus"),
            _P("yplus"),
            _P("zplus"),
        ),
        example="dit xpm2dat -f FEL.xpm -o fel.dat",
    ),
    CommandSpec(
        name="xpm_diff",
        summary="Subtract the second xpm from the first and save the difference xpm.",
        group="xpm",
        output_kind="file",
        writes_files=True,
        params=(
            _P("input", accepts=(".xpm",), required=True,
               slots=("文件 A", "文件 B")),
            _P("output"),
            _P("xlabel"),
            _P("ylabel"),
            _P("zlabel"),
            _P("xshrink"),
            _P("yshrink"),
            _P("zshrink"),
            _P("xplus"),
            _P("yplus"),
            _P("zplus"),
        ),
        example="dit xpm_diff -f DCCM0.xpm DCCM1.xpm -o DCCM0-1.xpm",
    ),
    CommandSpec(
        name="xpm_merge",
        summary="Merge two xpm files half by half; the first one fills the left"
                " top corner.",
        group="xpm",
        output_kind="file",
        writes_files=True,
        params=(
            _P("input", accepts=(".xpm",), required=True,
               slots=("文件 A", "文件 B")),
            _P("output"),
            _P("xlabel"),
            _P("ylabel"),
            _P("zlabel"),
            _P("xshrink"),
            _P("yshrink"),
            _P("zshrink"),
            _P("xplus"),
            _P("yplus"),
            _P("zplus"),
        ),
        example="dit xpm_merge -f DCCM0.xpm DCCM1.xpm -o DCCM0-1.xpm",
    ),
    # ---------------------------------------------------------------- ndx ---
    CommandSpec(
        name="ndx_show",
        summary="Print the group names and atom numbers of an index file.",
        group="ndx",
        output_kind="text",
        writes_files=False,
        params=(_P("input", accepts=(".ndx",), required=True),),
        example="dit ndx_show -f index.ndx",
    ),
    CommandSpec(
        name="ndx_add",
        summary="Append new index groups (atom indices given by `-c`) to an"
                " index file.",
        group="ndx",
        output_kind="file",
        writes_files=True,
        params=(
            _P("input", accepts=(".ndx",)),
            _P("output"),
            _P("columns", required=True),
            _P("additional_list", required=True),
        ),
        example="dit ndx_add -al lig mol -c 1-10-3,11-21 21-42",
    ),
    CommandSpec(
        name="ndx_split",
        summary="Equally split one index group into N groups.",
        group="ndx",
        output_kind="file",
        writes_files=True,
        params=(
            _P("input", accepts=(".ndx",), required=True),
            _P("output"),
            _P("additional_list", required=True, nargs=2),
        ),
        example="dit ndx_split -f index.ndx -al 1 2",
    ),
    # ---------------------------------------------------------------- gro ---
    CommandSpec(
        name="find_center",
        summary="Find the geometric center of a gro file and the atom nearest to"
                " it. Web version accepts a single .gro only: the interactive"
                " group selection that needs an .ndx file is not supported.",
        group="gro",
        output_kind="text",
        writes_files=False,
        params=(
            _P("input", accepts=(".gro",), required=True, kind="file",
               nargs=None, slots=()),
            _P("mode", choices=("AllAtoms",)),
        ),
        example="dit find_center -f test.gro",
    ),
    # --------------------------------------------------------------- tool ---
    CommandSpec(
        name="mdp_gen",
        summary="Generate one of the bundled mdp templates next to the run log.",
        group="tool",
        output_kind="file",
        writes_files=True,
        params=(_P("output", kind="choice", choices=_MDP_TEMPLATES),),
        example="dit mdp_gen -o nvt.mdp",
    ),
    CommandSpec(
        name="show_style",
        summary="Generate one of the bundled style files for the selected engine.",
        group="tool",
        output_kind="file",
        writes_files=True,
        params=(
            _P("output"),
            _P("engine", choices=("matplotlib", "plotly", "gnuplot")),
        ),
        example="dit show_style -o science.mplstyle",
    ),
    CommandSpec(
        name="dccm_ascii",
        summary="Convert a covariance ascii dump (`gmx covar -ascii`) into a"
                " DCCM xpm.",
        group="tool",
        output_kind="file",
        writes_files=True,
        params=(
            _P("input", accepts=_ASCII_INPUT_SUFFIXES, required=True, kind="file",
               nargs=None, slots=()),
            _P("output", required=True),
            _P("z_precision"),
        ),
        example="dit dccm_ascii -f covar.dat -o dccm.xpm",
    ),
    CommandSpec(
        name="dssp",
        summary="Convert the symbol matrix of `gmx2023 dssp` into one xpm and two"
                " xvg files.",
        group="tool",
        output_kind="file",
        writes_files=True,
        params=(
            _P("input", accepts=_ASCII_INPUT_SUFFIXES, required=True, kind="file",
               nargs=None, slots=()),
            _P("output"),
            _P("columns"),
            _P("begin"),
            _P("end"),
            _P("dt"),
            _P("xlabel"),
            _P("ylabel"),
            _P("title"),
        ),
        example="dit dssp -f dssp.dat",
    ),
)


COMMANDS: dict[str, CommandSpec] = {spec.name: spec for spec in _COMMAND_SPECS}

#: Commands bound to one input kind, in the order the sidebar shows them.
COMMANDS_FOR_INPUT: dict[str, tuple[str, ...]] = {
    "xvg": (
        "xvg_show",
        "xvg_compare",
        "xvg_ave",
        "xvg_energy_compute",
        "xvg_combine",
        "xvg_show_distribution",
        "xvg_show_scatter",
        "xvg_show_stack",
        "xvg_box_compare",
        "xvg_ave_bar",
        "xvg_rama",
    ),
    "xpm": ("xpm_show", "xpm2csv", "xpm2dat", "xpm_diff", "xpm_merge"),
    "ndx": ("ndx_show", "ndx_add", "ndx_split"),
    "gro": ("find_center",),
}

#: Commands bound to no standard input; the toolbox list is fixed (ui-design §3).
TOOLBOX_COMMANDS: tuple[str, ...] = (
    "mdp_gen",
    "show_style",
    "dssp",
    "dccm_ascii",
)

#: Commands whose result is a figure the web layer can embed.
FIGURE_COMMANDS: frozenset[str] = frozenset(
    {
        "xvg_show",
        "xvg_compare",
        "xvg_show_distribution",
        "xvg_show_scatter",
        "xvg_show_stack",
        "xvg_box_compare",
        "xvg_ave_bar",
        "xvg_rama",
        "xpm_show",
    }
)

#: Commands whose result is at least one written data file.
WRITE_COMMANDS: frozenset[str] = frozenset(
    {
        "xvg_energy_compute",
        "xvg_combine",
        "xpm2csv",
        "xpm2dat",
        "xpm_diff",
        "xpm_merge",
        "mdp_gen",
        "show_style",
        "dccm_ascii",
        "dssp",
        "ndx_add",
        "ndx_split",
    }
)

#: Commands whose result is text printed to stdout.
TEXT_COMMANDS: frozenset[str] = frozenset({"xvg_ave", "find_center", "ndx_show"})

_DEFAULT_COMMANDS: dict[str, str] = {
    "xvg": "xvg_show",
    "xpm": "xpm_show",
    "ndx": "ndx_show",
    "gro": "find_center",
}


# --------------------------------------------------------------------------- #
# Schema lookups
# --------------------------------------------------------------------------- #


def default_command(input_kind: str) -> str:
    """Return the command a freshly selected file of ``input_kind`` runs first.

    Args:
        input_kind (str): one of ``SUPPORTED_INPUT_KINDS``.

    Returns:
        str: the command name.

    Raises:
        ValueError: if the input kind is not supported.
    """
    try:
        return _DEFAULT_COMMANDS[input_kind]
    except KeyError:
        raise ValueError(f"unsupported input kind: {input_kind!r}") from None


# --------------------------------------------------------------------------- #
# Form value helpers
# --------------------------------------------------------------------------- #


def _form_value(form: Mapping[str, object], param: ParamSpec) -> object:
    """Read one field from the submitted form.

    The field id is ``ParamSpec.name``; the flag spellings are accepted as a
    fallback so that a form built straight from the HTML element names still
    works.
    """
    for key in (param.name, param.long_flag, param.flag):
        if key in form:
            return form[key]
    return None


def _is_empty(value: object) -> bool:
    """Tell whether a submitted value means "option not used".

    ``0``, ``0.0`` and ``False`` for a *numeric* field are real values (``-b 0``
    is meaningful), so only ``False`` itself and blank text count as empty.
    """
    if value is None or value is False:
        return True
    if isinstance(value, str):
        return value.strip() == ""
    if isinstance(value, (list, tuple, set, frozenset)):
        return all(_is_empty(item) for item in value)
    return False


def _as_sequence(value: object) -> list[object]:
    """Normalise a multi-value field into a list of non-empty items."""
    if isinstance(value, (list, tuple, set, frozenset)):
        return [item for item in value if not _is_empty(item)]
    return [value]


def _coerce_int(value: object) -> int:
    """Convert a form value into an int the way argparse would."""
    if isinstance(value, bool):
        raise ValueError("boolean is not an integer")
    text = str(value).strip()
    return int(text) if not isinstance(value, int) else int(value)


def _coerce_float(value: object) -> float:
    """Convert a form value into a float the way argparse would."""
    if isinstance(value, bool):
        raise ValueError("boolean is not a number")
    return float(str(value).strip())


def _split_file_token(token: object) -> list[str]:
    """Split one file argument into the files DIT will actually open.

    ``Parameters.__check_convert`` splits every ``-f`` item on commas, which is
    how ``xvg_ave_bar`` groups files, so validation has to look at the parts.
    """
    text = str(token).strip()
    return [part.strip() for part in text.split(",") if part.strip()]


# --------------------------------------------------------------------------- #
# Validation
# --------------------------------------------------------------------------- #


def validate(spec: CommandSpec, form: Mapping[str, object]) -> list[FieldError]:
    """Check one submitted form against its command schema.

    This is the authoritative version of the rules the frontend repeats: required
    fields, numeric formats, allowed choices, file suffixes and existence, and the
    exact arity of fixed-slot fields.

    Args:
        spec (CommandSpec): the command being submitted.
        form (Mapping[str, object]): field id -> submitted value.

    Returns:
        list[FieldError]: one error per offending field, empty when valid.
    """
    errors: list[FieldError] = []
    for param in spec.params:
        error = _validate_param(param, _form_value(form, param))
        if error is not None:
            errors.append(error)
    return errors


def _validate_param(param: ParamSpec, value: object) -> FieldError | None:
    """Validate a single field; return at most one error so the UI stays readable."""
    if _is_empty(value):
        if param.required:
            return FieldError(param.name, "必填项")
        return None
    if param.kind == "flag":
        return None
    if param.kind == "int":
        try:
            _coerce_int(value)
        except (TypeError, ValueError):
            return FieldError(param.name, "必须是整数")
        return None
    if param.kind == "float":
        try:
            _coerce_float(value)
        except (TypeError, ValueError):
            return FieldError(param.name, "必须是数字")
        return None
    if param.kind == "choice":
        if str(value) not in param.choices:
            return FieldError(
                param.name, "可选值：" + " / ".join(param.choices)
            )
        return None
    if param.kind in ("file", "file_multi"):
        return _validate_files(param, value)
    if param.kind == "multi_text":
        items = _as_sequence(value)
        if isinstance(param.nargs, int) and len(items) != param.nargs:
            return FieldError(param.name, f"必须提供 {param.nargs} 个值")
        return None
    return None


def _validate_files(param: ParamSpec, value: object) -> FieldError | None:
    """Validate a file (or fixed-slot file list) field."""
    tokens = _as_sequence(value)
    if param.kind == "file" and len(tokens) != 1:
        return FieldError(param.name, "只接受一个文件")
    if param.slots and len(tokens) != len(param.slots):
        return FieldError(
            param.name,
            f"必须按顺序提供 {len(param.slots)} 个文件：" + "、".join(param.slots),
        )
    for token in tokens:
        for candidate in _split_file_token(token):
            suffix = os.path.splitext(candidate)[1].lower()
            if param.accepts and suffix not in param.accepts:
                return FieldError(
                    param.name, "文件类型必须是：" + " ".join(param.accepts)
                )
            if not os.path.isfile(candidate):
                return FieldError(param.name, f"文件不存在：{candidate}")
    return None


# --------------------------------------------------------------------------- #
# argv assembly
# --------------------------------------------------------------------------- #


def build_argv(
    spec: CommandSpec,
    form: Mapping[str, object],
    run_dir: str | os.PathLike[str],
) -> list[str]:
    """Build the argv of one run, with every output path forced into ``run_dir``.

    The returned list starts with the command name and carries no interpreter and
    no module name: ``jobs.py`` prepends ``[sys.executable, "-m", "…DIT"]`` and
    runs the result with ``cwd=run_dir``.

    Figure commands get ``-ns`` (never open a window), ``-eg matplotlib`` (the only
    engine whose ``final()`` saves) and an ``-o`` inside ``run_dir``.

    Write commands always get an explicit ``-o``; the commands that also dump a
    table always get an explicit ``-csv``. DIT's own default names are derived
    from the absolute input path (``f"dit_{input.split('.')[0]}.csv"``) and are
    unusable, so the web layer never relies on them.

    Args:
        spec (CommandSpec): the command to run.
        form (Mapping[str, object]): field id -> submitted value.
        run_dir (str | os.PathLike[str]): the per-job scratch directory.

    Returns:
        list[str]: the argv, ready to be prefixed by the interpreter.
    """
    target_dir = Path(os.path.realpath(str(run_dir)))
    argv: list[str] = [spec.name]
    for param in spec.params:
        value = _form_value(form, param)
        if _is_empty(value):
            value = _implicit_output(spec, param)
            if value is None:
                continue
        if param.kind == "flag":
            argv.append(param.flag)
            continue
        if spec.name in FIGURE_COMMANDS and param.name == "output":
            # A figure always lands in <run_dir>/<command>.png, so a user supplied
            # path must not leak a second -o into the argv.
            continue
        tokens = _value_tokens(param, value)
        if param.name in ("output", "csv"):
            tokens = [_output_token(spec, param, tokens[0], target_dir)]
        argv.append(param.flag)
        argv.extend(tokens)
    if spec.name in FIGURE_COMMANDS:
        argv.extend(
            ["-ns", "-eg", FIGURE_ENGINE, "-o", str(target_dir / f"{spec.name}.png")]
        )
    return argv


def _implicit_output(spec: CommandSpec, param: ParamSpec) -> str | None:
    """Return the output name a command must be given even when the form is blank."""
    if param.name == "csv":
        return f"{spec.name}.csv"
    if param.name == "output" and spec.name in WRITE_COMMANDS:
        return _DEFAULT_OUTPUT_NAMES[spec.name]
    return None


def _value_tokens(param: ParamSpec, value: object) -> list[str]:
    """Render one non-empty form value as the argv tokens that follow its flag."""
    if param.kind in ("multi_text", "file_multi"):
        items = _as_sequence(value)
        if param.kind == "file_multi":
            return [str(item).strip() for item in items]
        return [str(item) for item in items]
    if param.kind == "file":
        return [str(_as_sequence(value)[0]).strip()]
    if param.kind == "int":
        return [str(_coerce_int(value))]
    if param.kind == "float":
        return [str(_coerce_float(value))]
    if param.kind == "choice":
        return [str(value).strip()]
    return [str(value)]


def _output_token(
    spec: CommandSpec,
    param: ParamSpec,
    raw: str,
    target_dir: Path,
) -> str:
    """Rebuild one output argument so that it cannot leave ``target_dir``."""
    name = os.path.basename(str(raw).strip().replace("\\", "/")).strip()
    if name in ("", ".", ".."):
        # A name with only path junk would otherwise resolve outside the run dir.
        name = f"{spec.name}.{'csv' if param.name == 'csv' else 'dat'}"
    if spec.name in _BARE_OUTPUT_COMMANDS:
        # DIT compares this string against its bundled catalogs, so a directory
        # component would make the command refuse to write anything; cwd=run_dir
        # is what keeps the file inside the run directory.
        return name
    candidate = Path(os.path.realpath(target_dir / name))
    if not _is_within(candidate, target_dir):
        raise ValueError(f"output path escapes the run directory: {raw!r}")
    return str(candidate)


def preview(argv: Sequence[str]) -> str:
    """Render an argv as one shell quoted line, for the read-only preview block."""
    return " ".join(shlex.quote(str(item)) for item in argv)


# --------------------------------------------------------------------------- #
# Path confinement
# --------------------------------------------------------------------------- #


def _norm_path(path: str | os.PathLike[str]) -> str:
    """Normalise a path for reliable comparison (Windows is case insensitive)."""
    return os.path.normcase(os.path.normpath(str(path)))


def _is_within(
    candidate: str | os.PathLike[str],
    root: str | os.PathLike[str],
) -> bool:
    """Tell whether ``candidate`` is ``root`` itself or lives below it."""
    try:
        common = os.path.commonpath([_norm_path(candidate), _norm_path(root)])
    except ValueError:
        # Different drives on Windows, or a mix of absolute and relative paths.
        return False
    return common == _norm_path(root)


def _has_parent_reference(text: str) -> bool:
    """Tell whether a raw path contains a ``..`` component."""
    return ".." in _PATH_SEPARATOR_RE.split(text)


def confine(
    root: str | os.PathLike[str],
    raw: str | os.PathLike[str],
) -> Path:
    """Resolve ``raw`` inside ``root``, refusing any escape.

    Accepts a workspace relative path (``sub/x.xvg``) or an absolute path that is
    already inside the root. ``..`` components are refused outright, and the
    resolved path is compared with the resolved root, so a symlink cannot be used
    to step outside either.

    Args:
        root (str | os.PathLike[str]): the mounted workspace root.
        raw (str | os.PathLike[str]): the user supplied path.

    Returns:
        Path: the resolved absolute path.

    Raises:
        OutOfRoot: if the path is empty, contains ``..``, or resolves outside.
    """
    root_path = Path(os.path.realpath(str(root)))
    text = str(raw).strip()
    if not text:
        raise OutOfRoot("路径不能为空")
    if _has_parent_reference(text):
        raise OutOfRoot(f"路径不得包含 '..'：{text}")
    candidate = Path(text)
    if not candidate.is_absolute():
        candidate = root_path / candidate
    resolved = Path(os.path.realpath(candidate))
    if not _is_within(resolved, root_path):
        raise OutOfRoot(f"路径不在工作区内：{text}")
    return resolved


# --------------------------------------------------------------------------- #
# Workspace scanning
# --------------------------------------------------------------------------- #


def _entry_sort_key(entry: FileEntry) -> tuple[str, str]:
    """Sort workspace entries by lower-cased path so the sidebar order is stable."""
    return (entry.path.lower(), entry.path)


def _file_entry(full: Path, root_path: Path, kind: str) -> FileEntry | None:
    """Describe one candidate file, or return None if it cannot be measured."""
    try:
        stat = full.stat()
    except OSError:
        return None
    return FileEntry(
        path=os.path.relpath(full, root_path).replace(os.sep, "/"),
        name=full.name,
        kind=kind,
        size=stat.st_size,
        mtime_ns=stat.st_mtime_ns,
    )


def scan_workspace(root: str | os.PathLike[str]) -> WorkspaceIndex:
    """Index the files of a workspace: the four sidebar kinds plus picker extras.

    Only ``.xvg/.xpm/.ndx/.gro`` reach ``groups`` — no command reads ``.pdb`` or
    ``.mdp`` (ui-design §4), and listing what cannot be acted on would break the
    "one entry per command" rule. The ascii dumps consumed by ``dssp`` and
    ``dccm_ascii`` (``.dat/.txt/.ascii``) go to ``others`` instead: the sidebar
    ignores that tuple, but a form picker can still offer a real file rather than
    forcing the user to type an absolute path.

    Directories are walked without following symlinks, hidden entries are skipped,
    and a single directory contributes at most ``MAX_FILES_PER_DIR`` files in
    total (indexed and other files share the budget).

    Args:
        root (str | os.PathLike[str]): the mounted workspace root.

    Returns:
        WorkspaceIndex: one tuple per supported kind (all keys always present)
        plus ``others``. A missing or unreadable root yields an empty index;
        validating the mount path is the caller's job.
    """
    root_path = Path(os.path.realpath(str(root)))
    buckets: dict[str, list[FileEntry]] = {kind: [] for kind in SUPPORTED_INPUT_KINDS}
    others: list[FileEntry] = []
    for dirpath, dirnames, filenames in os.walk(root_path, followlinks=False):
        dirnames[:] = sorted(name for name in dirnames if not name.startswith("."))
        taken = 0
        for filename in sorted(filenames):
            if filename.startswith(".") or taken >= MAX_FILES_PER_DIR:
                continue
            suffix = os.path.splitext(filename)[1].lower()
            kind = _WORKSPACE_KIND_BY_SUFFIX.get(suffix)
            if kind is None:
                if suffix not in _OTHER_INPUT_SUFFIXES:
                    continue
                kind = OTHER_KIND
            taken += 1
            entry = _file_entry(Path(dirpath) / filename, root_path, kind)
            if entry is None:
                continue
            if kind == OTHER_KIND:
                others.append(entry)
            else:
                buckets[kind].append(entry)
    groups = {
        kind: tuple(sorted(entries, key=_entry_sort_key))
        for kind, entries in buckets.items()
    }
    return WorkspaceIndex(
        root=str(root_path),
        groups=groups,
        others=tuple(sorted(others, key=_entry_sort_key)),
    )


def picker_files(index: WorkspaceIndex) -> list[dict[str, str]]:
    """Return every file a form picker may offer, as plain dicts for templates.

    Combines the four indexed kinds with ``others``, deduplicated by absolute path
    and sorted by the workspace relative name (the same key the groups use).

    Returns:
        list[dict[str, str]]: ``{"path": absolute path, "name": relative path,
        "kind": file kind}`` entries.
    """
    items: list[dict[str, str]] = []
    seen: set[str] = set()
    for entries in (*index.groups.values(), index.others):
        for entry in entries:
            absolute = os.path.normpath(
                os.path.join(index.root, *entry.path.split("/"))
            )
            marker = os.path.normcase(absolute)
            if marker in seen:
                continue
            seen.add(marker)
            items.append({"path": absolute, "name": entry.path, "kind": entry.kind})
    return sorted(items, key=lambda item: (item["name"].lower(), item["name"]))


# --------------------------------------------------------------------------- #
# File metadata
# --------------------------------------------------------------------------- #


class _ListHandler(logging.Handler):
    """Collect the rendered text of every log record DIT emits."""

    def __init__(self, sink: list[str]) -> None:
        super().__init__(level=logging.DEBUG)
        self._sink = sink

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self._sink.append(record.getMessage())
        except Exception:  # logging must never break the request
            pass


@contextlib.contextmanager
def _dit_silence(sink: list[str]):
    """Swallow DIT's stdout and tap its logger while a file is parsed.

    DIT reports parse failures through ``log.error()``, which writes to stderr via
    logging and then calls ``sys.exit()``; redirecting stdout alone would lose the
    message, so the logger is tapped as well.
    """
    from utils import log

    handler = _ListHandler(sink)
    logger = log.logger
    logger.addHandler(handler)
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            yield
    finally:
        logger.removeHandler(handler)


def _extract_error(messages: Sequence[str]) -> str:
    """Pull the human readable part out of the last DIT error record."""
    for raw in reversed(messages):
        text = _ANSI_RE.sub("", raw).strip()
        for marker in ("Error ->", "CRITICAL ->"):
            if marker in text:
                return text.split(marker, 1)[1].strip()
        if text:
            return text
    return ""


def _metadata_failure(name: str, path: Path, error: str) -> dict[str, Any]:
    """Build the failure payload; it is always a value, never an exception."""
    return {
        "ok": False,
        "error": error,
        "kind": _WORKSPACE_KIND_BY_SUFFIX.get(path.suffix.lower(), ""),
        "name": name,
        "path": str(path),
    }


def file_metadata(path: str | os.PathLike[str]) -> dict[str, Any]:
    """Describe a file by parsing its header, without ever starting a process.

    Only DIT's own ``FileParser`` classes are used, so the metadata always matches
    what the CLI would read. Every failure mode ends up in the returned dict:
    DIT's parsers call ``sys.exit()`` on bad input, which would otherwise escape
    into the request thread and kill it.

    Args:
        path (str | os.PathLike[str]): the file to inspect.

    Returns:
        dict: ``{"ok": True, "kind", "name", "path", "size", "mtime_ns",
        "summary", "details"}``, or ``{"ok": False, "error", ...}``.
    """
    target = Path(os.path.realpath(str(path)))
    name = target.name
    try:
        stat = target.stat()
    except OSError as exc:
        return _metadata_failure(name, target, f"{type(exc).__name__}: {exc}")
    kind = _WORKSPACE_KIND_BY_SUFFIX.get(target.suffix.lower(), "")
    if not kind:
        return _metadata_failure(name, target, f"不支持的文件类型：{target.suffix or name}")
    messages: list[str] = []
    try:
        with _dit_silence(messages):
            summary, details = _parse_metadata(kind, str(target))
    except SystemExit:
        return _metadata_failure(
            name, target, _extract_error(messages) or f"解析 {name} 失败"
        )
    except Exception as exc:  # noqa: BLE001 - a bad file must never escape
        return _metadata_failure(name, target, f"{type(exc).__name__}: {exc}")
    return {
        "ok": True,
        "kind": kind,
        "name": name,
        "path": str(target),
        "size": stat.st_size,
        "mtime_ns": stat.st_mtime_ns,
        "summary": summary,
        "details": details,
    }


def _parse_metadata(kind: str, file_path: str) -> tuple[str, tuple[tuple[str, Any], ...]]:
    """Parse one file and return its one line summary plus renderable details.

    The parsers are imported lazily so that the schema functions of this module
    stay importable without pulling numpy / scipy / pandas at import time.
    """
    if kind == "xvg":
        from FileParser.xvgParser import XVG

        xvg = XVG(file_path)
        details = (
            ("columns", tuple(xvg.data_heads)),
            ("legends", tuple(xvg.legends)),
            ("rows", xvg.row_num),
            ("column_num", xvg.column_num),
            ("xlabel", xvg.xlabel),
            ("ylabel", xvg.ylabel),
            ("title", xvg.title),
        )
        return f"{xvg.row_num} 行 × {xvg.column_num} 列", details
    if kind == "xpm":
        from FileParser.xpmParser import XPM

        xpm = XPM(file_path)
        values = [value for row in xpm.value_matrix for value in row]
        xaxis = tuple(xpm.xaxis)
        yaxis = tuple(xpm.yaxis)
        details = (
            ("type", xpm.type),
            ("width", xpm.width),
            ("height", xpm.height),
            ("legend", xpm.legend),
            ("xlabel", xpm.xlabel),
            ("ylabel", xpm.ylabel),
            ("title", xpm.title),
            ("xaxis_range", (min(xaxis), max(xaxis)) if xaxis else None),
            ("yaxis_range", (min(yaxis), max(yaxis)) if yaxis else None),
            ("value_range", (min(values), max(values)) if values else None),
            ("notes", tuple(xpm.notes)),
        )
        return f"{xpm.width} × {xpm.height} 矩阵，{xpm.type or '未知'} 类型", details
    if kind == "ndx":
        from FileParser.ndxParser import NDX

        ndx = NDX(file_path)
        details = (
            ("group_num", len(ndx.names)),
            ("groups", tuple(ndx.names)),
            ("atom_counts", tuple(len(indexs) for indexs in ndx.indexs)),
        )
        return f"{len(ndx.names)} 个组", details
    from FileParser.groParser import GRO

    gro = GRO(file_path)
    details = (
        ("atom_number", gro.atom_number),
        ("frame_num", gro.frame_num),
        ("notes", tuple(gro.notes)),
        ("box", gro.box_coors[0] if gro.box_coors else None),
    )
    return f"{gro.atom_number} 个原子，{gro.frame_num} 帧", details


# --------------------------------------------------------------------------- #
# Recent workspaces
# --------------------------------------------------------------------------- #


def _cache_dir() -> Path:
    """Return the cache directory; ``DIT_WEB_CACHE_DIR`` makes it testable."""
    override = os.environ.get(CACHE_DIR_ENV)
    if override:
        return Path(override)
    return Path(os.path.expanduser("~")) / ".cache" / "DuIvyTools"


def _recent_file() -> Path:
    """Return the path of the recent workspaces store."""
    return _cache_dir() / "web_recent.json"


def recent_workspaces() -> list[str]:
    """Return the remembered workspace roots, most recent first.

    A missing or corrupt store reads as an empty list; the file is rebuilt by the
    next ``remember_workspace`` call instead of raising into a request.
    """
    try:
        raw = json.loads(_recent_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(raw, list):
        return []
    return [
        item for item in raw if isinstance(item, str) and item.strip()
    ][:RECENT_WORKSPACES_LIMIT]


def remember_workspace(root: str | os.PathLike[str]) -> None:
    """Move ``root`` to the front of the recent workspaces store.

    The write is best effort: a read-only home directory must not break mounting a
    workspace, so failures are swallowed.
    """
    entry = os.path.realpath(str(root))
    others = [
        item for item in recent_workspaces() if _norm_path(item) != _norm_path(entry)
    ]
    items = [entry, *others][:RECENT_WORKSPACES_LIMIT]
    path = _recent_file()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    except OSError:
        return


# --------------------------------------------------------------------------- #
# Artifact scanning
# --------------------------------------------------------------------------- #


def _artifact_kind(filename: str) -> str:
    """Classify one produced file for the result panel."""
    suffix = os.path.splitext(filename)[1].lower()
    if suffix in ARTIFACT_IMAGE_SUFFIXES:
        return "image"
    if suffix in ARTIFACT_TEXT_SUFFIXES:
        return "text"
    return "other"


def scan_artifacts(run_dir: str | os.PathLike[str]) -> list[Artifact]:
    """List the files a finished job produced inside its run directory.

    ``run.log`` (the web layer's own log) and hidden files are skipped, so the
    result panel only offers what the command wrote.

    Args:
        run_dir (str | os.PathLike[str]): the per-job scratch directory.

    Returns:
        list[Artifact]: artifacts sorted by relative path, each with size and kind
        in ``{"image", "text", "other"}``.
    """
    root = Path(os.path.realpath(str(run_dir)))
    artifacts: list[Artifact] = []
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames[:] = sorted(name for name in dirnames if not name.startswith("."))
        for filename in sorted(filenames):
            if filename.startswith(".") or filename == RUN_LOG_NAME:
                continue
            full = Path(dirpath) / filename
            try:
                stat = full.stat()
            except OSError:
                continue
            relative = os.path.relpath(full, root).replace(os.sep, "/")
            artifacts.append(
                Artifact(
                    name=filename,
                    rel_path=relative,
                    size=stat.st_size,
                    kind=_artifact_kind(filename),
                )
            )
    return sorted(artifacts, key=lambda item: (item.rel_path.lower(), item.rel_path))
