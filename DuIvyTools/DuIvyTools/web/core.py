"""
core module is part of DuIvyTools. This module provides the pure functions that
back the local web interface: the declarative schema of the 9 plotting commands,
the tiered parameters of their forms, argv assembly and validation, input path
resolution, and read-only artifact scanning.

The left column lists DIT commands themselves, each with a one line Chinese label
underneath: a command *is* the feature the user picks, so the interface never
invents a second name for it. The file area is a list of absolute input paths,
the right column the parameters of the selected command.

Every parameter declares a *tier*: ``data`` options define what the figure is,
``label`` options only annotate it, and ``advanced`` options are micro tuning the
form keeps collapsed. Nothing here reads a file: ``inspect.py`` reads only the
header of an input to pre-fill the form, and the command line stays the only
thing that parses one.

Only commands that end in a matplotlib figure are exposed here. The rest of the
CLI — the commands that merely print numbers or write a converted file — is
deliberately kept out of the web interface: a command that cannot show a figure
only adds another form to the page. Those commands stay fully available on the
command line (``dit <command> -h``).

Nothing in this module starts a process, installs a dependency, or writes into a
user workspace. Every path that the web layer may write is rebuilt inside the
per-job run directory before it reaches the CLI.

Written by DuIvy and provided to you by GPLv3 license.
"""

from __future__ import annotations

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

#: Order of the file kinds in the sidebar: only the two kinds a plotting command
#: reads. ``.ndx``/``.gro`` are gone because nothing in the web layer consumes one.
SUPPORTED_INPUT_KINDS: tuple[str, ...] = ("xvg", "xpm")

#: Suffix -> kind for every file DIT can read. ``.ndx``/``.gro`` stay known but
#: ``scan_workspace`` only indexes ``SUPPORTED_INPUT_KINDS``.
_WORKSPACE_KIND_BY_SUFFIX: dict[str, str] = {
    ".xvg": "xvg",
    ".xpm": "xpm",
    ".ndx": "ndx",
    ".gro": "gro",
}

#: ``FileEntry.kind`` of a file collected in ``WorkspaceIndex.others``. Nothing
#: fills that tuple any more, so the constant only names the field's intent.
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

    ``slots`` marks a multi-value field whose count and order are meaningful. No
    web command needs one any more (the plotting commands take a variable list),
    so the field is always empty; ``validate`` still enforces it when set.

    ``default`` is the value the field starts on: the ``default=`` of the
    matching argparse option, or the value the command substitutes itself when
    the flag is omitted. ``None`` means there is no value to show up front:
    either DIT or matplotlib decides at run time (``note="Auto"``) or
    ``/api/inspect`` fills the field from the file header (``note="From file"``).
    ``build_argv`` still skips empty values, so a default is never passed to the
    CLI unless the form really carries it.

    ``tier`` says which layer of the form the option belongs to. ``"data"``
    options define what the figure *is* (the selected columns, the mode, the
    colormap) and are always shown; ``"label"`` options only annotate the figure;
    ``"advanced"`` is micro tuning that the form keeps collapsed.

    ``note`` explains a field that cannot show a value up front. ``"Auto"``
    means omitting the flag lets DIT or matplotlib choose (the form stays empty
    and shows the Auto badge); ``"From file"`` means ``/api/inspect`` fills the
    value from the input header; ``""`` means ``default`` already states the
    effective value.

    ``-f`` is a ``"data"`` option like the others, but the parameter panel never
    renders it: the input path rows of the file area own it.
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
    tier: str = "advanced"
    note: str = ""


@dataclass(frozen=True)
class CommandSpec:
    """One DIT command and everything the web layer needs to render and run it.

    ``label`` is the one line Chinese caption the command list shows under the
    command name; ``summary`` is the longer English text of the CLI help.

    ``multi_file`` tells whether ``-f`` really means "several files in one
    figure". It is *not* the same question as argparse's ``nargs="+"``:
    ``xvg_show`` accepts a whole list but loops over it, drawing and saving one
    figure per file. DIT's ``final()`` refuses to overwrite the first figure and
    appends a timestamp instead, so ``-f a.xvg b.xvg -o out.png`` really writes
    ``out.png`` *and* ``out_<timestamp>.png``. The chart route serves the first
    image only, so the second file would become an artifact the interface can
    never show. A command whose single figure covers every input declares
    ``multi_file=True``; its file list is rendered as checkboxes. The others take
    exactly one file and are rendered as radios, which is also what the render
    route enforces before building the argv.

    ``columns_scope`` says how the ``-c`` option is meant to be read:

    * ``"none"`` -- the command has no ``-c`` at all;
    * ``"per_file"`` -- one column list per input file. DIT compares the counts
      (``len(columns) == len(input)``) and refuses the run otherwise, so the
      panel renders one text row per selected file and the render route sends one
      comma joined token per file (``-c 1,2 1``);
    * ``"shared"`` -- one column list for the whole selection. ``xvg_ave_bar``
      is the only one: its input is a list of *file groups* and every group is
      one bar, but ``xvg_ave_bar.__call__`` keeps ``columns[0]`` and warns that
      any further list is ignored. The panel therefore renders a single row and
      the render route sends exactly one ``-c`` value (``-c 1,2``), which also
      avoids the warning.
    """

    name: str
    summary: str
    group: str
    output_kind: str
    writes_files: bool
    params: tuple[ParamSpec, ...]
    label: str = ""
    example: str = ""
    multi_file: bool = False
    columns_scope: str = "none"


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

    ``groups`` holds exactly the kinds the sidebar shows, i.e.
    ``SUPPORTED_INPUT_KINDS``. ``others`` used to hold the ascii dumps offered to
    the file pickers of ``dssp``/``dccm_ascii``; no web command consumes such a
    file any more, so the tuple is always empty. The field is kept (defaulted) so
    that existing construction sites stay valid.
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


#: Every colormap matplotlib registers, reversed variants included (the
#: ``_r`` suffix is a real name there, not a suffix we synthesize). The list
#: mirrors matplotlib 3.10.8; ``test_the_colormap_whitelist_is_complete``
#: fails when a newer matplotlib adds or renames one, so the panel cannot
#: silently fall behind.
COLORMAPS: tuple[str, ...] = (
              "Accent", "Accent_r", "afmhot", "afmhot_r", "autumn", "autumn_r",
              "berlin", "berlin_r", "binary", "binary_r", "Blues", "Blues_r",
              "bone", "bone_r", "BrBG", "BrBG_r", "brg", "brg_r",
              "BuGn", "BuGn_r", "BuPu", "BuPu_r", "bwr", "bwr_r",
              "cividis", "cividis_r", "CMRmap", "CMRmap_r", "cool", "cool_r",
              "coolwarm", "coolwarm_r", "copper", "copper_r", "cubehelix", "cubehelix_r",
              "Dark2", "Dark2_r", "flag", "flag_r", "gist_earth", "gist_earth_r",
              "gist_gray", "gist_gray_r", "gist_grey", "gist_grey_r", "gist_heat", "gist_heat_r",
              "gist_ncar", "gist_ncar_r", "gist_rainbow", "gist_rainbow_r", "gist_stern", "gist_stern_r",
              "gist_yarg", "gist_yarg_r", "gist_yerg", "gist_yerg_r", "GnBu", "GnBu_r",
              "gnuplot", "gnuplot2", "gnuplot2_r", "gnuplot_r", "gray", "gray_r",
              "Grays", "Grays_r", "Greens", "Greens_r", "grey", "grey_r",
              "Greys", "Greys_r", "hot", "hot_r", "hsv", "hsv_r",
              "inferno", "inferno_r", "jet", "jet_r", "magma", "magma_r",
              "managua", "managua_r", "nipy_spectral", "nipy_spectral_r", "ocean", "ocean_r",
              "Oranges", "Oranges_r", "OrRd", "OrRd_r", "Paired", "Paired_r",
              "Pastel1", "Pastel1_r", "Pastel2", "Pastel2_r", "pink", "pink_r",
              "PiYG", "PiYG_r", "plasma", "plasma_r", "PRGn", "PRGn_r",
              "prism", "prism_r", "PuBu", "PuBu_r", "PuBuGn", "PuBuGn_r",
              "PuOr", "PuOr_r", "PuRd", "PuRd_r", "Purples", "Purples_r",
              "rainbow", "rainbow_r", "RdBu", "RdBu_r", "RdGy", "RdGy_r",
              "RdPu", "RdPu_r", "RdYlBu", "RdYlBu_r", "RdYlGn", "RdYlGn_r",
              "Reds", "Reds_r", "seismic", "seismic_r", "Set1", "Set1_r",
              "Set2", "Set2_r", "Set3", "Set3_r", "Spectral", "Spectral_r",
              "spring", "spring_r", "summer", "summer_r", "tab10", "tab10_r",
              "tab20", "tab20_r", "tab20b", "tab20b_r", "tab20c", "tab20c_r",
              "terrain", "terrain_r", "turbo", "turbo_r", "twilight", "twilight_r",
              "twilight_shifted", "twilight_shifted_r", "vanimo", "vanimo_r", "viridis", "viridis_r",
              "winter", "winter_r", "Wistia", "Wistia_r", "YlGn", "YlGn_r",
              "YlGnBu", "YlGnBu_r", "YlOrBr", "YlOrBr_r", "YlOrRd", "YlOrRd_r",
)

_FLAG_SPECS: tuple[ParamSpec, ...] = (
    # The input rows of the file area render -f, not the parameter panel;
    # it still counts as a data option because it decides what the figure shows.
    _flag("input", "-f", "--input", "file_multi",
          "specify the input file or files", nargs="+", tier="data"),
    _flag("output", "-o", "--output", "text", "specify the output file"),
    _flag("columns", "-c", "--columns", "multi_text",
          "select the column indexs for visualization or calculation,"
          " or input numerical list", nargs="+", tier="data"),
    _flag("legends", "-l", "--legends", "multi_text",
          "specify the legends of figure or data", nargs="+",
          tier="label", note="From file"),
    _flag("begin", "-b", "--begin", "int",
          "specify the index for beginning (include)", note="Auto"),
    _flag("end", "-e", "--end", "int",
          "specify the index for ending (not include)", note="Auto"),
    _flag("dt", "-dt", "--dt", "int", "specify the index step, default to 1",
          default=1),
    _flag("xlabel", "-x", "--xlabel", "text",
          "specify the xlabel of figure or data", tier="label",
          note="From file"),
    _flag("ylabel", "-y", "--ylabel", "text",
          "specify the ylabel of figure or data", tier="label",
          note="From file"),
    _flag("zlabel", "-z", "--zlabel", "text",
          "specify the zlabel of figure or data", note="From file"),
    _flag("title", "-t", "--title", "text",
          "specify the title of figure or data", tier="label",
          note="From file"),
    _flag("xmin", "-xmin", "--xmin", "float",
          "specify the X value limitation, x_min", note="Auto"),
    _flag("xmax", "-xmax", "--xmax", "float",
          "specify the X value limitation, x_max", note="Auto"),
    _flag("ymin", "-ymin", "--ymin", "float",
          "specify the Y value limitation, y_min", note="Auto"),
    _flag("ymax", "-ymax", "--ymax", "float",
          "specify the Y value limitation, y_max", note="Auto"),
    _flag("zmin", "-zmin", "--zmin", "float",
          "specify the Z value limitation, z_min", note="Auto"),
    _flag("zmax", "-zmax", "--zmax", "float",
          "specify the Z value limitation, z_max", note="Auto"),
    _flag("x_precision", "--x_precision", "--x_precision", "int",
          "specify the precision of X values for visualization", note="Auto"),
    _flag("y_precision", "--y_precision", "--y_precision", "int",
          "specify the precision of Y values for visualization", note="Auto"),
    _flag("z_precision", "--z_precision", "--z_precision", "int",
          "specify the precision of Z values for visualization", note="Auto"),
    _flag("xshrink", "-xs", "--xshrink", "float",
          "modify X values by multipling xshrink, default to 1.0", default=1.0),
    _flag("yshrink", "-ys", "--yshrink", "float",
          "modify Y values by multipling yshrink, default to 1.0", default=1.0),
    _flag("zshrink", "-zs", "--zshrink", "float",
          "modify Z values by multipling zshrink, default to 1.0", default=1.0),
    _flag("xplus", "-xp", "--xplus", "float",
          "modify X values by plusing xplus, default to 0.0", default=0.0),
    _flag("yplus", "-yp", "--yplus", "float",
          "modify Y values by plusing yplus, default to 0.0", default=0.0),
    _flag("zplus", "-zp", "--zplus", "float",
          "modify Z values by plusing zplus, default to 0.0", default=0.0),
    _flag("x_numticks", "--x_numticks", "--x_numticks", "int",
          "specify the xtick number for visualization", note="Auto"),
    _flag("y_numticks", "--y_numticks", "--y_numticks", "int",
          "specify the ytick number for visualization", note="Auto"),
    _flag("z_numticks", "--z_numticks", "--z_numticks", "int",
          "specify the ztick number for visualization", note="Auto"),
    _flag("showMV", "-smv", "--showMV", "choice",
          "whether to show moving averages of data, default is no; if -smv is"
          " set, the original data will be shown as background; 'CI' for showing"
          " the moving averages with confidence interval",
          choices=("origin", "CI"), nargs="?", default=""),
    _flag("windowsize", "-ws", "--windowsize", "int",
          "window size for moving average calculation, default to 50", default=50),
    _flag("confidence", "-cf", "--confidence", "float",
          "confidence for confidence interval calculation, default to 0.95",
          default=0.95),
    _flag("alpha", "--alpha", "--alpha", "float", "the alpha of figure items"),
    _flag("csv", "-csv", "--csv", "text", "store data into csv file"),
    _flag("engine", "-eg", "--engine", "choice",
          "specify the engine for plotting: 'matplotlib', 'plotext', 'plotly',"
          " 'gnuplot'",
          choices=("matplotlib", "plotext", "plotly", "gnuplot"),
          default="matplotlib"),
    _flag("colormap", "-cmap", "--colormap", "choice",
          "specify the colormap applied for figures, available for 'matplotlib'"
          " and 'plotly' engine", choices=COLORMAPS, tier="data"),
    _flag("colorbar_location", "--colorbar_location", "--colorbar_location",
          "choice",
          "the location of colorbar, also determining the orientation of"
          " colorbar, ['left', 'top', 'bottom', 'right'], available for"
          " 'matplotlib'",
          choices=("left", "top", "bottom", "right"), note="Auto"),
    _flag("legend_location", "--legend_location", "--legend_location", "choice",
          "the location of legend box, ['inside', 'outside'], available for"
          " 'matplotlib' and 'gnuplot'",
          choices=("inside", "outside")),
    _flag("legend_ncol", "--legend_ncol", "--legend_ncol", "int",
          "the number of columns of legend, default to 1, available for"
          " 'matplotlib'", default=1),
    _flag("mode", "-m", "--mode", "choice",
          "additional parameter: 'withoutScatter' will NOT show scatter plot for"
          " 'xvg_box_compare'; 'imshow', 'pcolormesh', '3d', 'contour' were used"
          " for 'xpm_show' command; 'AllAtoms' were used for 'find_center'"
          " command; 'cdf' and 'pdf' are for 'xvg_show_distribution' command;",
          choices=("withoutScatter", "pcolormesh", "3d", "contour", "AllAtoms",
                   "pdf", "cdf"), tier="data", note="Auto"),
    _flag("additional_list", "-al", "--additional_list", "multi_text",
          "additional parameters. Used to set xtitles for 'xvg_ave_bar'",
          nargs="+", tier="data"),
    _flag("interpolation", "-ip", "--interpolation", "text",
          "specify the interpolation method, default to None", note="Auto"),
    _flag("interpolation_fold", "-ipf", "--interpolation_fold", "int",
          "specify the interpolation fold, default to 10", default=10),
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
# The 9 plotting commands
# --------------------------------------------------------------------------- #

_COMMAND_SPECS: tuple[CommandSpec, ...] = (
    # ---------------------------------------------------------------- xvg ---
    CommandSpec(
        name="xvg_show",
        summary="Visualize all data columns of xvg files.",
        label="画出 xvg 的所有数据列",
        group="xvg",
        output_kind="figure",
        writes_files=False,
        multi_file=False,
        columns_scope="none",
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
            _P("legend_location", default="inside"),
            _P("legend_ncol"),
        ),
        example="dit xvg_show -f RMSD.xvg",
    ),
    CommandSpec(
        name="xvg_compare",
        summary="Compare selected data columns of several xvg files.",
        label="对比多个 xvg 的指定列",
        group="xvg",
        output_kind="figure+file",
        writes_files=True,
        multi_file=True,
        columns_scope="per_file",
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
            _P("alpha", default=0.4),
            _P("csv"),
            _P("legend_location", default="inside"),
            _P("legend_ncol"),
        ),
        example="dit xvg_compare -f RMSD.xvg Gyrate.xvg -c 1 1 -l RMSD(nm) Gyrate(nm)",
    ),
    CommandSpec(
        name="xvg_show_distribution",
        summary="Show the distribution, or the kernel density estimate (pdf/cdf),"
                " of selected xvg columns.",
        label="看所选列的分布或密度曲线",
        group="xvg",
        output_kind="figure+file",
        writes_files=True,
        multi_file=True,
        columns_scope="per_file",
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
            _P("alpha", default=0.4),
            _P("csv"),
            _P("legend_location", default="inside"),
            _P("legend_ncol"),
            _P("mode", choices=("pdf", "cdf")),
            _P("additional_list", default="100"),
        ),
        example="dit xvg_show_distribution -f RMSD.xvg Gyrate.xvg -c 1 1",
    ),
    CommandSpec(
        name="xvg_show_scatter",
        summary="Show selected xvg data as a scatter plot, optionally colored by"
                " a third column.",
        label="用散点看两列的关系",
        group="xvg",
        output_kind="figure",
        writes_files=False,
        multi_file=True,
        columns_scope="per_file",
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
            _P("alpha", default=1.0),
            _P("colormap", default="coolwarm"),
            _P("colorbar_location"),
            _P("legend_location", default="inside"),
            _P("legend_ncol"),
        ),
        example="dit xvg_show_scatter -f Gyrate.xvg -c 1,2",
    ),
    CommandSpec(
        name="xvg_show_stack",
        summary="Show selected xvg data as a stack area plot.",
        label="把所选列堆叠成面积图",
        group="xvg",
        output_kind="figure",
        writes_files=False,
        multi_file=True,
        columns_scope="per_file",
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
            _P("ymin", default=0.0, note=""),
            _P("ymax"),
            _P("x_precision"),
            _P("y_precision"),
            _P("xshrink"),
            _P("yshrink"),
            _P("xplus"),
            _P("yplus"),
            _P("x_numticks"),
            _P("y_numticks"),
            _P("alpha", default=1.0),
            _P("legend_location", default="outside"),
            _P("legend_ncol"),
        ),
        example="dit xvg_show_stack -f dssp_sc.xvg -c 2-7",
    ),
    CommandSpec(
        name="xvg_box_compare",
        summary="Compare xvg data by violin plots, with scatters colored by the"
                " first column.",
        label="用小提琴图对比多组数据",
        group="xvg",
        output_kind="figure",
        writes_files=False,
        multi_file=True,
        columns_scope="per_file",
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
            _P("alpha", default=0.4),
            _P("colormap", default="coolwarm"),
            _P("colorbar_location"),
            _P("mode", choices=("withoutScatter",)),
        ),
        example="dit xvg_box_compare -f RMSD.xvg -c 1 -cmap jet --alpha 1.0",
    ),
    CommandSpec(
        name="xvg_ave_bar",
        summary="Compare the averages of groups of xvg files by bar plot;"
                " a group is written as files joined by commas.",
        label="把各组均值画成柱状图",
        group="xvg",
        output_kind="figure+file",
        writes_files=True,
        multi_file=True,
        columns_scope="shared",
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
            _P("legend_location", default="inside"),
            _P("legend_ncol"),
            _P("additional_list", note="Auto"),
        ),
        example="dit xvg_ave_bar -f 0_0.xvg,0_1.xvg,0_2.xvg 1_0.xvg,1_1.xvg,1_2.xvg"
                " -c 1,2 -l MD_0 MD_1 -al data_1 data_2 -csv ave_bar.csv",
    ),
    CommandSpec(
        name="xvg_rama",
        summary="Draw a Ramachandran plot from an xvg file generated by `gmx rama`.",
        label="画 Ramachandran 图",
        group="xvg",
        output_kind="figure",
        writes_files=False,
        multi_file=False,
        columns_scope="none",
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
        label="把 xpm 矩阵画成热图",
        group="xpm",
        output_kind="figure",
        writes_files=False,
        multi_file=False,
        columns_scope="none",
        params=(
            _P("input", accepts=(".xpm",), required=True),
            _P("xlabel"),
            _P("ylabel"),
            _P("zlabel"),
            _P("title"),
            _P("xmin", default=0.0, note=""),
            _P("xmax"),
            _P("ymin", default=0.0, note=""),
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
            _P("alpha", note="Auto"),
            _P("colormap", default="coolwarm"),
            _P("colorbar_location"),
            _P("legend_location", default="outside"),
            _P("legend_ncol"),
            _P("mode", choices=("pcolormesh", "3d", "contour")),
            _P("interpolation"),
            _P("interpolation_fold"),
        ),
        example="dit xpm_show -f FEL.xpm",
    ),
)


COMMANDS: dict[str, CommandSpec] = {spec.name: spec for spec in _COMMAND_SPECS}

#: Commands bound to one input kind, in the order the sidebar shows them.
COMMANDS_FOR_INPUT: dict[str, tuple[str, ...]] = {
    "xvg": (
        "xvg_show",
        "xvg_compare",
        "xvg_show_distribution",
        "xvg_show_scatter",
        "xvg_show_stack",
        "xvg_box_compare",
        "xvg_ave_bar",
        "xvg_rama",
    ),
    "xpm": ("xpm_show",),
}

#: Commands bound to no standard input. The web layer exposes none of them: they
#: all wrote a file or printed text instead of drawing a figure. The constant
#: stays because the sidebar uses it to decide whether to render the toolbox
#: section at all, so an empty tuple is a meaningful value.
TOOLBOX_COMMANDS: tuple[str, ...] = ()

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

#: Commands whose result is at least one written data file and no figure. Every
#: such command is excluded from the web layer, so the set is empty. The three
#: figure commands that can also dump a ``-csv`` table stay in ``FIGURE_COMMANDS``:
#: they do draw a figure, the table is an extra.
WRITE_COMMANDS: frozenset[str] = frozenset()

#: Commands whose result is text printed to stdout. Excluded from the web layer.
TEXT_COMMANDS: frozenset[str] = frozenset()

_DEFAULT_COMMANDS: dict[str, str] = {
    "xvg": "xvg_show",
    "xpm": "xpm_show",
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


def input_kind_of(spec: CommandSpec) -> str:
    """Return the file kind a command consumes (``"xvg"`` or ``"xpm"``).

    The left column lists the commands themselves, and the file area must only
    accept files the selected command can read; the app asks this instead of
    deriving the kind from the flags.

    Args:
        spec (CommandSpec): the selected command.

    Returns:
        str: one of ``SUPPORTED_INPUT_KINDS``.

    Raises:
        ValueError: if the command declares a group that is not an input kind.
    """
    if spec.group not in SUPPORTED_INPUT_KINDS:
        raise ValueError(f"unsupported input kind: {spec.group!r}")
    return spec.group


def allows_columns(spec: CommandSpec) -> bool:
    """Tell whether a command reads ``-c`` at all.

    The parameter panel keys the whole column area off this instead of searching
    ``params`` for the flag, so a command cannot declare the flag without also
    declaring how it reads it.

    Args:
        spec (CommandSpec): the selected command.

    Returns:
        bool: ``True`` for ``"per_file"`` and ``"shared"``, ``False`` for
        ``"none"``.
    """
    return spec.columns_scope != "none"


def shares_columns(spec: CommandSpec) -> bool:
    """Tell whether the whole file selection shares a single ``-c`` list.

    Only ``xvg_ave_bar`` does: DIT keeps ``columns[0]`` for every file group and
    warns about the rest, so the interface must send one list and render one
    group of checkboxes.

    Args:
        spec (CommandSpec): the selected command.

    Returns:
        bool: ``True`` only for ``columns_scope == "shared"``.
    """
    return spec.columns_scope == "shared"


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


def _is_blank_legend(value: object) -> bool:
    """Tell whether the form asked for "a legend with no text at all".

    A list of empty strings is deliberate (the Hide legend switch submits it);
    a list holding only spaces is not, because a space is a label matplotlib
    still draws. An empty list keeps its old meaning: leave ``-l`` out so DIT
    falls back to the labels of the file.
    """
    if not isinstance(value, (list, tuple)) or not value:
        return False
    return all(str(item) == "" for item in value)


def _is_empty(value: object) -> bool:
    """Tell whether a submitted value means "option not used".

    Only a truly empty string is empty. A space is a real value: DIT reads
    ``-l ""`` as "draw no legend", and a form that strips whitespace would turn
    the user's blank legend into "use the file's legends" instead. ``0``,
    ``0.0`` and ``False`` for a *numeric* field are real values too (``-b 0`` is
    meaningful), so only ``False`` itself and an empty string count as empty.
    """
    if value is None or value is False:
        return True
    if isinstance(value, str):
        return value == ""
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
# Input resolution
# --------------------------------------------------------------------------- #


def resolve_input(raw: str, accepts: tuple[str, ...]) -> str:
    """Resolve one user supplied input path to an existing absolute file.

    The path driven page hands over the absolute path it browsed, dropped or had
    typed. A relative path is resolved against ``os.getcwd()`` -- the directory
    ``dit web`` was started in -- and ``~`` is expanded, so a hand typed
    ``~/data.xvg`` works too. The suffix is checked before the filesystem so the
    message names the type the command wants, and the check is case insensitive
    because the filesystem is. No root restriction is applied here: the tool is
    local and single user, and the render route is the only caller.

    Args:
        raw (str): the submitted path.
        accepts (tuple[str, ...]): suffixes the command reads; empty means any.

    Returns:
        str: the real absolute path of the file.

    Raises:
        ValueError: the path is blank, has a disallowed suffix, or does not name
            an existing regular file.
    """
    text = os.path.expanduser(str(raw).strip())
    if not text:
        raise ValueError("path is empty")
    candidate = Path(text)
    if not candidate.is_absolute():
        candidate = Path(os.getcwd()) / candidate
    if accepts and candidate.suffix.lower() not in _lowered(accepts):
        raise ValueError("file type must be: " + " ".join(accepts))
    if not candidate.is_file():
        raise ValueError(f"file not found: {candidate}")
    return os.path.realpath(candidate)


def resolve_inputs(
    raw_values: Sequence[object], accepts: tuple[str, ...]
) -> list[str]:
    """Resolve every input row of one render request, in submission order.

    The file area is a list of paths now, so ``POST /api/render`` resolves each
    row before it builds the form. Order is preserved because DIT pairs the input
    list with ``-l`` legends and ``-c`` column rows; duplicate paths are kept
    because drawing the same file twice is a legitimate choice.

    Args:
        raw_values (Sequence[object]): submitted rows, one path per row.
        accepts (tuple[str, ...]): suffixes the command reads.

    Returns:
        list[str]: real absolute paths, one per row.

    Raises:
        ValueError: the first row that cannot be resolved.
    """
    return [
        resolve_input("" if value is None else str(value), accepts)
        for value in raw_values
    ]


def _lowered(accepts: tuple[str, ...]) -> frozenset[str]:
    """The accepted suffixes as a lowercase set for a case insensitive match."""
    return frozenset(suffix.lower() for suffix in accepts)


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
            return FieldError(param.name, "required")
        return None
    if param.kind == "flag":
        return None
    if param.kind == "int":
        try:
            _coerce_int(value)
        except (TypeError, ValueError):
            return FieldError(param.name, "must be an integer")
        return None
    if param.kind == "float":
        try:
            _coerce_float(value)
        except (TypeError, ValueError):
            return FieldError(param.name, "must be a number")
        return None
    if param.kind == "choice":
        if str(value) not in param.choices:
            return FieldError(
                param.name, "choose one of: " + " / ".join(param.choices)
            )
        return None
    if param.kind in ("file", "file_multi"):
        return _validate_files(param, value)
    if param.kind == "multi_text":
        items = _as_sequence(value)
        if isinstance(param.nargs, int) and len(items) != param.nargs:
            return FieldError(
                param.name, f"exactly {param.nargs} values are required"
            )
        return None
    return None


def _validate_files(param: ParamSpec, value: object) -> FieldError | None:
    """Validate a file (or fixed-slot file list) field."""
    tokens = _as_sequence(value)
    if param.kind == "file" and len(tokens) != 1:
        return FieldError(param.name, "only one file is accepted")
    if param.slots and len(tokens) != len(param.slots):
        return FieldError(
            param.name,
            f"{len(param.slots)} files are required, in this order: "
            + ", ".join(param.slots),
        )
    for token in tokens:
        for candidate in _split_file_token(token):
            suffix = os.path.splitext(candidate)[1].lower()
            if param.accepts and suffix not in param.accepts:
                return FieldError(
                    param.name, "file type must be: " + " ".join(param.accepts)
                )
            if not os.path.isfile(candidate):
                return FieldError(param.name, f"file not found: {candidate}")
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

    Every command here is a figure command, so it gets ``-ns`` (never open a
    window), ``-eg matplotlib`` (the only engine whose ``final()`` saves) and an
    ``-o`` inside ``run_dir``. The three that can also dump a table get an explicit
    ``-csv``. DIT's own default names are derived from the absolute input path
    (``f"dit_{input.split('.')[0]}.csv"``) and are unusable, so the web layer never
    relies on them.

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
        if param.name == "legends" and _is_blank_legend(value):
            # An explicitly blank legend list is not "unset": DIT hides the
            # legend only when it receives one empty label per drawn series,
            # and matplotlib drops every empty label when it builds the legend.
            argv.append(param.flag)
            argv.extend([""] * len(value))
            continue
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
    """Return the output name a command must be given even when the form is blank.

    ``-csv`` is not among them: a blank csv field means "no table", so the run
    writes exactly the figure the user asked for. Leaving the extra file out is
    the default because a table nobody asked for is noise in the run directory.
    """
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
        raise OutOfRoot("path is empty")
    if _has_parent_reference(text):
        raise OutOfRoot(f"path must not contain '..': {text}")
    candidate = Path(text)
    if not candidate.is_absolute():
        candidate = root_path / candidate
    resolved = Path(os.path.realpath(candidate))
    if not _is_within(resolved, root_path):
        raise OutOfRoot(f"path is outside the allowed root: {text}")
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
    """Index the files of a workspace: the two kinds a plotting command reads.

    Only ``.xvg`` and ``.xpm`` reach ``groups``. Every other suffix is skipped: no
    web command consumes a ``.ndx`` or ``.gro`` any more, no command reads ``.pdb``
    or ``.mdp``, and listing what cannot be acted on would break the "one entry per
    command" rule. ``others`` is consequently always empty — the ascii dump
    commands that used to fill it are not part of the web layer.

    Directories are walked without following symlinks, hidden entries are skipped,
    and a single directory contributes at most ``MAX_FILES_PER_DIR`` indexed files.

    Args:
        root (str | os.PathLike[str]): the mounted workspace root.

    Returns:
        WorkspaceIndex: one tuple per supported kind (all keys always present) and
        an empty ``others``. A missing or unreadable root yields an empty index;
        validating the mount path is the caller's job.
    """
    root_path = Path(os.path.realpath(str(root)))
    buckets: dict[str, list[FileEntry]] = {kind: [] for kind in SUPPORTED_INPUT_KINDS}
    for dirpath, dirnames, filenames in os.walk(root_path, followlinks=False):
        dirnames[:] = sorted(name for name in dirnames if not name.startswith("."))
        taken = 0
        for filename in sorted(filenames):
            if filename.startswith(".") or taken >= MAX_FILES_PER_DIR:
                continue
            kind = _WORKSPACE_KIND_BY_SUFFIX.get(os.path.splitext(filename)[1].lower())
            if kind not in buckets:
                continue
            taken += 1
            entry = _file_entry(Path(dirpath) / filename, root_path, kind)
            if entry is None:
                continue
            buckets[kind].append(entry)
    groups = {
        kind: tuple(sorted(entries, key=_entry_sort_key))
        for kind, entries in buckets.items()
    }
    return WorkspaceIndex(root=str(root_path), groups=groups, others=())


def picker_files(index: WorkspaceIndex) -> list[dict[str, str]]:
    """Return every file a form picker may offer, as plain dicts for templates.

    Only the indexed kinds (``.xvg`` / ``.xpm``) are offered, deduplicated by
    absolute path and sorted by the workspace relative name (the same key the
    groups use).

    Returns:
        list[dict[str, str]]: ``{"path": absolute path, "name": relative path,
        "kind": file kind}`` entries.
    """
    items: list[dict[str, str]] = []
    seen: set[str] = set()
    for entries in index.groups.values():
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
