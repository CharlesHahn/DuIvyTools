"""
core module is part of DuIvyTools. This module provides the pure functions that
back the local web interface: the declarative schema of the DIT commands it
exposes, the tiered parameters of their forms, argv assembly and validation, input
path resolution, and read-only artifact scanning.

The left column lists DIT commands themselves, each with a one line Chinese label
underneath: a command *is* the feature the user picks, so the interface never
invents a second name for it. The file area is a list of absolute input paths,
the right column the parameters of the selected command.

Every parameter declares a *tier*: ``data`` options define what the result is,
``label`` options only annotate a figure, and ``advanced`` options are micro
tuning the form keeps collapsed. Nothing here reads a file: ``inspect.py`` reads
only the header of an input to pre-fill the form, and the command line stays the
only thing that parses one.

Commands are grouped for the sidebar by input family: ``xvg``, ``xpm``,
``amber`` (the cpptraj ``dat`` and Grace ``agr`` files the dev branch added) and
``other``. Plotting commands end in a figure, drawn by matplotlib (the default
engine, saved as an image) or by plotly (one interactive HTML file). Plain commands (``figure=False``) produce text on stdout
or a file instead, so the page shows their log and offers the produced files for
download.
A command carries the input families it reads in ``input_kinds`` (one or more of
``xvg``, ``xpm``, ``dat``, ``agr``, ``ndx``, ``gro``, or ``none``); ``input_kind``
stays as the primary family for the pages that need a single name. ``input_required``
says whether the file area may be left empty, and a command that must write a
file carries a server owned ``output_name`` and ``requires_output`` flag.
``INPUT_SUFFIXES`` is the single table every input suffix in the web layer is
derived from. ``stdin_text`` is the one place a command reads its standard input
(``find_center`` selects an index group there); every other run gets EOF.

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
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Mapping, Sequence

base = os.path.dirname(os.path.realpath(os.path.join(__file__, "..")))
if base not in sys.path:
    sys.path.insert(0, base)

# --------------------------------------------------------------------------- #
# Constants
# --------------------------------------------------------------------------- #

#: Engine a figure command runs on when a render does not name one, and the one
#: the page opens on. ``plotly`` is the second engine: it writes one interactive
#: HTML file instead of a raster/vector image.
DEFAULT_ENGINE = "matplotlib"
FIGURE_ENGINES: tuple[str, ...] = ("matplotlib", "plotly")

#: The one input suffix table of the web layer. Every command declares its
#: ``accepts`` from it, and the upload list, the browser filter and the native
#: picker file types are derived from the same mapping. ``"none"`` means the
#: command takes no input file, which is why its tuple is empty.
INPUT_SUFFIXES: dict[str, tuple[str, ...]] = {
    "xvg": (".xvg",),
    "xpm": (".xpm",),
    "dat": (".dat",),
    "agr": (".agr", ".xmgr"),
    "ndx": (".ndx",),
    "gro": (".gro",),
    "none": (),
}

#: Order of the file kinds in the legacy workspace sidebar: the kinds the
#: plotting commands read, the two GROMACS families first. ``scan_workspace`` and
#: ``picker_files`` keep this scope; the path-driven file area, the browse dialog
#: and the native picker use the per-command ``input_kinds`` /
#: ``INPUT_SUFFIXES`` instead.
SUPPORTED_INPUT_KINDS: tuple[str, ...] = ("xvg", "xpm", "dat", "agr")

#: Suffix -> kind for every file DIT can read. ``scan_workspace`` still indexes
#: only ``SUPPORTED_INPUT_KINDS``, so the extra entries stay unused here.
_WORKSPACE_KIND_BY_SUFFIX: dict[str, str] = {
    suffix: kind
    for kind, suffixes in INPUT_SUFFIXES.items()
    for suffix in suffixes
}

#: ``FileEntry.kind`` of a file collected in ``WorkspaceIndex.others``. Nothing
#: fills that tuple any more, so the constant only names the field's intent.
OTHER_KIND = "other"

#: Upper bound of files taken from a single directory, to survive a pathological
#: workspace (a directory with 10^6 siblings) without freezing the request thread.
MAX_FILES_PER_DIR = 5000

#: Separator that joins the files of one input group. ``xvg_ave_bar`` is the only
#: command whose ``-f`` list is a list of groups; ``Parameters.__check_convert``
#: splits every item on it and the command makes one bar per list.
FILE_GROUP_SEPARATOR = ","

#: Commands whose ``-f`` list is a list of comma joined file groups instead of a
#: flat list of files. Keep it a set: the render route switches on it, not on a
#: command name repeated at each call site.
FILE_GROUP_COMMANDS: frozenset[str] = frozenset({"xvg_ave_bar"})

#: Extensions used for the file pickers of the "ascii input" commands. Their
#: input is a gmx ascii dump, so no single suffix can be required.
_ASCII_INPUT_SUFFIXES: tuple[str, ...] = (".dat", ".txt", ".xvg", ".ascii")

#: Every figure format a matplotlib build may offer, in display order. Which of
#: them a given installation can really write is probed from matplotlib itself
#: (``web/formats.py``); this tuple is the candidate set the request layer
#: validates against, so a format the probe missed is still a field error rather
#: than a run that dies inside savefig.
FIGURE_FORMATS: tuple[str, ...] = (
    "png", "svg", "webp", "jpg", "jpeg", "gif", "avif",
    "pdf", "eps", "ps", "svgz", "tif", "tiff", "pgf",
)
DEFAULT_FIGURE_FORMAT = "png"

#: Suffixes a browser renders itself, so the figure appears in the chart area.
#: Every other suffix is a document: the chart area offers it as a download.
ARTIFACT_IMAGE_SUFFIXES: frozenset[str] = frozenset(
    {".png", ".svg", ".webp", ".jpg", ".jpeg", ".gif", ".avif"}
)
ARTIFACT_DOCUMENT_SUFFIXES: frozenset[str] = frozenset(
    {".pdf", ".eps", ".ps", ".svgz", ".tif", ".tiff", ".pgf"}
)
#: A plotly figure is one self-contained HTML page, so it is neither an image nor
#: a plain text artifact: the page mounts it as its own interactive view.
ARTIFACT_HTML_SUFFIXES: frozenset[str] = frozenset({".html"})
ARTIFACT_TEXT_SUFFIXES: frozenset[str] = frozenset(
    {".csv", ".dat", ".xvg", ".xpm", ".ndx", ".mdp", ".style", ".mplstyle",
     ".gpstyle", ".json", ".txt", ".dit"}
)

#: Name of the log file the web layer itself writes into the run directory, so it
#: must not be advertised as a command artifact.
RUN_LOG_NAME = "run.log"

_PATH_SEPARATOR_RE = re.compile(r"[\\/]+")

#: Commands whose ``-o`` value is *not* a free path: DIT matches it against its
#: own bundled catalogs (mdp_gen / show_style) or derives the three output names
#: from it around ``os.path.splitext`` (dssp keeps other dots in the stem but
#: writes the three artifacts relative to the current directory). An absolute
#: path would either disable the catalog lookup or place the derived files
#: outside the run directory, so these three keep a bare file name and
#: ``cwd=<run_dir>`` (plan D4) supplies the isolation.
_BARE_OUTPUT_COMMANDS: frozenset[str] = frozenset({"mdp_gen", "show_style", "dssp"})

#: Directory of the bundled GROMACS mdp templates. ``mdp_gen`` offers exactly the
#: ``*.mdp`` files found here at import time.
MDP_DIR = Path(__file__).resolve().parent.parent / "data" / "mdps"


def mdp_templates(directory: str | os.PathLike[str] | None = None) -> tuple[str, ...]:
    """List the ``*.mdp`` template names of one directory, sorted.

    Args:
        directory: directory to scan; ``None`` means the packaged ``data/mdps``.

    Returns:
        tuple[str, ...]: the file names, sorted case sensitively; ``()`` when the
        directory is missing or cannot be listed.
    """
    root = Path(directory) if directory is not None else MDP_DIR
    try:
        names = [
            entry.name
            for entry in root.iterdir()
            if entry.suffix == ".mdp" and entry.is_file()
        ]
    except OSError:
        return ()
    return tuple(sorted(names))


#: ``mdp_gen`` templates, scanned once at import time like the page requires.
MDP_TEMPLATES: tuple[str, ...] = mdp_templates()


#: Directory of the bundled plot style sheets. ``show_style`` copies one of these
#: files, so the web form offers exactly the names the CLI can find.
STYLE_DIR = Path(__file__).resolve().parent.parent / "data"

#: The three engines ``show_style`` really distinguishes. The CLI accepts
#: ``plotext`` too, but ``show_style.__call__`` treats everything except
#: ``plotly`` and ``gnuplot`` as matplotlib, so offering ``plotext`` would lie.
STYLE_ENGINES: tuple[str, ...] = ("matplotlib", "plotly", "gnuplot")

#: Engine -> subdirectory and suffix of its bundled style sheets, from
#: ``show_style.__call__``.
STYLE_DIRS: dict[str, str] = {
    "matplotlib": "mplstyle",
    "plotly": "plotlystyle",
    "gnuplot": "gnuplotstyle",
}
STYLE_SUFFIXES: dict[str, str] = {
    "matplotlib": ".mplstyle",
    "plotly": ".json",
    "gnuplot": ".gpstyle",
}

#: Default file name ``show_style`` writes when ``-o`` is omitted, per engine.
STYLE_DEFAULTS: dict[str, str] = {
    "matplotlib": "DIT.mplstyle",
    "plotly": "DIT.json",
    "gnuplot": "DIT.gpstyle",
}


def style_templates(
    engine: str,
    directory: str | os.PathLike[str] | None = None,
) -> tuple[str, ...]:
    """List the bundled style sheets of one engine, sorted.

    Args:
        engine: ``"matplotlib"``, ``"plotly"`` or ``"gnuplot"``.
        directory: directory to scan; ``None`` means the packaged directory of
            the engine.

    Returns:
        tuple[str, ...]: the file names, sorted; ``()`` for an unknown engine or
        a directory that is missing or cannot be listed.
    """
    suffix = STYLE_SUFFIXES.get(engine)
    if suffix is None:
        return ()
    root = (
        Path(directory)
        if directory is not None
        else STYLE_DIR / STYLE_DIRS[engine]
    )
    try:
        names = [
            entry.name
            for entry in root.iterdir()
            if entry.suffix == suffix and entry.is_file()
        ]
    except OSError:
        return ()
    return tuple(sorted(names))


#: ``show_style`` choices per engine, scanned once at import time.
STYLE_TEMPLATES: dict[str, tuple[str, ...]] = {
    engine: style_templates(engine) for engine in STYLE_ENGINES
}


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

    ``choices_source`` names another parameter whose submitted value selects the
    allowed ``choices``: ``show_style`` lists the style sheets of the chosen
    engine, so its ``output`` offers ``choices`` for the default engine and
    ``choices_map`` for every engine. ``choice_defaults`` is the CLI default
    output name per source value, used by the page when the engine changes.

    ``filename_only`` marks a user supplied ``-o`` that must stay a name inside
    the run directory: a path separator or a ``..`` is a validation error, not
    something the server silently strips.

    ``web_only`` marks a field that has no flag in ``utils.Parameters`` because
    the web layer consumes it itself instead of forwarding it: ``find_center``
    reads its index group from stdin, so the field feeds ``stdin_text`` and
    ``build_argv`` never emits it.

    ``split_whitespace`` makes a text field carry several argv tokens in one
    line: ``ndx_split -al`` reads ``Protein 2`` as the two arguments DIT's
    ``nargs="+"`` expects, so the browser edits them as one line and
    ``build_argv`` splits them again on whitespace. ``minimum`` is the lower
    bound of a numeric field, enforced by both ``validate`` and ``build_argv``;
    it is ``None`` for a field without a bound.
    """

    name: str
    flag: str
    long_flag: str
    kind: str
    help: str
    required: bool = False
    choices: tuple[str, ...] = ()
    choices_source: str = ""
    choices_map: tuple[tuple[str, tuple[str, ...]], ...] = ()
    choice_defaults: tuple[tuple[str, str], ...] = ()
    filename_only: bool = False
    web_only: bool = False
    default: object = None
    accepts: tuple[str, ...] = ()
    nargs: object = None
    slots: tuple[str, ...] = ()
    tier: str = "advanced"
    note: str = ""
    split_whitespace: bool = False
    minimum: float | None = None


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
    ``multi_file=True``; its file list is rendered as checkboxes. A command with
    several ``input_kinds`` also grows the file list, one row per family
    (``find_center`` takes a gro file plus an optional ndx file). Every other
    command takes exactly one file and is rendered as a radio, which is also what
    the render route enforces before building the argv.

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
      avoids the warning;
    * ``"free"`` -- the ``-c`` rows are command specific expressions forwarded
      verbatim, unrelated to the selected files (``ndx_add`` index syntax and
      ``dssp`` residue numbers). The page therefore renders a plain text field
      per row instead of the inspected column checkboxes.

    ``figure`` is ``True`` for a command whose result is a figure and ``False``
    for a plain command whose result is text or a file. ``build_argv`` only adds
    ``-ns`` / ``-eg`` / an output ``-o`` to a figure command, and ``app.py``
    only writes the matplotlib style sheet for one.

    ``input_kinds`` names every input family the command reads, in the order the
    file area lists them; each entry is one key of ``INPUT_SUFFIXES``. The first
    family is the required one, so a command that reads a gro file plus an
    optional index file declares ``("gro", "ndx")``: the run must contain one
    .gro file, may contain one .ndx file, and ``input`` accepts the union of the
    two suffix lists. ``input_kind`` is the primary family derived from the tuple
    for the pages that still need one name, and ``"none"`` means the command
    reads no file at all. ``input_required`` says whether at least one file must
    be submitted; ``False`` is what lets ``ndx_add`` start from an empty index
    file. ``input_count`` is the exact number of files a command requires when it
    is not a variable list (``xpm_diff`` / ``xpm_merge`` take two,
    ``xvg_energy_compute`` three); zero means the usual required-but-unbounded
    list. It is checked by ``validate`` and ``build_argv``, so the render route
    refuses a wrong count instead of letting DIT warn and use its first files.
    ``requires_output`` tells the server to append ``-o <run_dir>/<output_name>``
    itself; the matching ``output`` parameter is then not rendered. ``output_name``
    is that default artifact name and empty for every other command.
    ``output_template`` refines that name when it contains ``{stem}``: the server
    replaces the placeholder with the stem of the first input file, which is how
    ``xpm2csv`` follows DIT's own ``dit_<stem>.csv`` default. An empty template
    means ``output_name`` is used verbatim.

    The remaining fields describe how a *figure* command labels and legends its
    result; they are metadata for the client, never another argparse flag.
    ``legend_scope`` says how ``-l`` is meant to be read (``per_column``,
    ``per_file``, ``per_group``, ``per_layer`` or ``none``) and ``legend_suffix``
    tells whether a legend should append ``" - <file basename>"``.
    ``auto_title`` / ``auto_xlabel`` / ``auto_ylabel`` say whether
    ``POST /api/inspect`` may fill that label from the file header, while
    ``label_mode`` chooses the source of those labels: the header (``"file"``),
    the selected columns (``"columns"``) or nowhere (``"none"``, leaving the
    value to DIT's own defaults). ``input_roles`` names the role of each file row
    of a fixed-count command (``xpm_diff`` is ``("minuend", "subtrahend")``), so
    the file area can label the rows instead of saying "input 1". ``formats`` is
    the closed set of image formats the command may write; a request for any
    other format is a field error. ``engines`` is the closed set of plotting
    engines the command may run on: every figure command offers ``matplotlib``
    and ``plotly``, while a plain command keeps the default and never reads the
    field. ``param_modes`` maps a parameter name to the ``-m`` values it applies
    to (an empty tuple at a parameter means "always available"); the page passes
    it to the client for the mode driven fields.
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
    figure: bool = True
    input_kinds: tuple[str, ...] = ("xvg",)
    input_required: bool = True
    input_count: int = 0
    requires_output: bool = False
    output_name: str = ""
    legend_scope: str = "per_column"
    legend_suffix: bool = False
    auto_title: bool = True
    auto_xlabel: bool = True
    auto_ylabel: bool = True
    label_mode: str = "file"
    input_roles: tuple[str, ...] = ()
    formats: tuple[str, ...] = FIGURE_FORMATS
    #: One sentence about the file a command expects, shown above the input rows
    #: in place of the generic "this command takes one file" line. Only a command
    #: whose input is a produced artifact needs it (``dccm_ascii`` reads the
    #: covariance dump of ``gmx covar -ascii``).
    input_note: str = ""
    engines: tuple[str, ...] = (DEFAULT_ENGINE,)
    output_template: str = ""
    param_modes: dict[str, tuple[str, ...]] = field(default_factory=dict)

    @property
    def input_kind(self) -> str:
        """The primary input family, i.e. the first of ``input_kinds``."""
        return self.input_kinds[0] if self.input_kinds else "none"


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

    ``groups`` holds exactly the kinds the legacy sidebar shows, i.e.
    ``SUPPORTED_INPUT_KINDS``. ``others`` is a retained, always empty field: the
    plain commands read their ``.dat`` / ``.ndx`` / ``.gro`` inputs from the
    path-driven file area, so no workspace index fills it any more. Keeping the
    field (defaulted) leaves existing construction sites valid.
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
          default=1, minimum=1),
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
          " the moving averages with confidence interval; 'SD' for showing the"
          " moving averages with standard deviation band; 'SE' for showing the"
          " moving averages with standard error band",
          choices=("origin", "CI", "SD", "SE"), nargs="?", default=""),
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
          "specify the colormap applied for figures, available for 'matplotlib',"
          " 'term' and 'plotly' engine", choices=COLORMAPS, tier="data"),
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
          " 'xvg_box_compare'; for 'xpm_show' command, 'imshow' is the default"
          " mode when '-m' is omitted and is not accepted as a '-m' value, while"
          " 'pcolormesh', '3d', 'contour' are accepted by '-m'; 'AllAtoms' were"
          " used for 'find_center' command; 'cdf' and 'pdf' are for"
          " 'xvg_show_distribution' command;",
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


#: ``find_center`` selects its index group by reading a line from stdin, so the
#: field is not a command line option: it is a web-only value that ``stdin_text``
#: turns into the line the child reads. ``build_argv`` skips it.
_GROUP_PARAM = ParamSpec(
    name="group",
    flag="--group",
    long_flag="--group",
    kind="text",
    help="index group DIT should read from stdin: a group name or group number",
    tier="data",
    web_only=True,
)


# --------------------------------------------------------------------------- #
# The command catalogue
# --------------------------------------------------------------------------- #


def mdp_gen_spec(
    templates: Sequence[str] = MDP_TEMPLATES,
) -> CommandSpec:
    """Build the ``mdp_gen`` command for one template catalogue.

    The output of ``mdp_gen`` is not a free path: DIT copies a bundled template
    and matches ``-o`` against its own file list, so the parameter is a closed
    choice instead of a text field. The factory keeps "scan at start up" honest:
    an empty catalogue produces a valid spec whose choice has no options.

    Args:
        templates (Sequence[str]): the ``*.mdp`` names to offer.

    Returns:
        CommandSpec: the plain command; ``requires_output`` stays ``False``
        because the chosen template name *is* the output name and the process
        writes it in its own working directory (the run directory).
    """
    return CommandSpec(
        name="mdp_gen",
        summary="Generate one GROMACS mdp template in the run directory.",
        label="生成 GROMACS mdp 模板",
        group="other",
        output_kind="file",
        writes_files=True,
        multi_file=False,
        columns_scope="none",
        figure=False,
        input_kinds=("none",),
        params=(
            _P(
                "output",
                kind="choice",
                choices=tuple(templates),
                required=True,
                default=templates[0] if templates else None,
                tier="data",
                help="the built-in GROMACS mdp template to copy into the run"
                " directory, e.g. nvt.mdp",
            ),
        ),
        example="dit mdp_gen -o nvt.mdp",
    )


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
        legend_scope="per_column",
        label_mode="file",
        params=(
            _P("input", accepts=INPUT_SUFFIXES["xvg"], required=True),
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
        engines=FIGURE_ENGINES,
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
        legend_scope="per_column",
        legend_suffix=True,
        auto_title=False,
        params=(
            _P("input", accepts=INPUT_SUFFIXES["xvg"], required=True),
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
            _P(
                "showMV",
                tier="data",
                help="draw a moving average: 'origin' draws it over the raw data,"
                " 'CI' adds the confidence interval, 'SD' adds a standard"
                " deviation band, 'SE' adds a standard error band",
            ),
            _P("windowsize"),
            _P("confidence"),
            _P("alpha", default=0.4),
            _P("csv"),
            _P("legend_location", default="inside"),
            _P("legend_ncol"),
        ),
        engines=FIGURE_ENGINES,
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
        legend_scope="per_column",
        legend_suffix=True,
        auto_title=False,
        auto_xlabel=False,
        auto_ylabel=False,
        label_mode="none",
        param_modes={"additional_list": ("",)},
        params=(
            _P("input", accepts=INPUT_SUFFIXES["xvg"], required=True),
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
            _P(
                "additional_list",
                default="100",
                help="the number of bins of the histogram; ignored for the pdf/cdf"
                " modes, which use a kernel density estimate",
            ),
        ),
        engines=FIGURE_ENGINES,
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
        legend_scope="per_file",
        label_mode="columns",
        params=(
            _P("input", accepts=INPUT_SUFFIXES["xvg"], required=True),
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
            _P("colormap"),
            _P("colorbar_location"),
            _P("legend_location", default="inside"),
            _P("legend_ncol"),
        ),
        engines=FIGURE_ENGINES,
        example="dit xvg_show_scatter -f Gyrate.xvg -c 1,2",
    ),
    CommandSpec(
        name="xvg_show_stack",
        summary="Show selected xvg data as a stack area plot.",
        label="把所选列堆叠成面积图",
        group="xvg",
        output_kind="figure",
        writes_files=False,
        multi_file=False,
        columns_scope="per_file",
        legend_scope="per_layer",
        auto_title=False,
        auto_xlabel=False,
        auto_ylabel=False,
        label_mode="none",
        params=(
            _P("input", accepts=INPUT_SUFFIXES["xvg"], required=True),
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
        engines=FIGURE_ENGINES,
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
        legend_scope="per_column",
        legend_suffix=True,
        auto_title=False,
        label_mode="file",
        params=(
            _P("input", accepts=INPUT_SUFFIXES["xvg"], required=True),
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
            _P("colormap"),
            _P("colorbar_location"),
            _P("mode", choices=("withoutScatter",)),
        ),
        engines=FIGURE_ENGINES,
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
        legend_scope="per_group",
        legend_suffix=True,
        auto_title=False,
        auto_ylabel=False,
        label_mode="file",
        params=(
            _P("input", accepts=INPUT_SUFFIXES["xvg"], required=True),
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
        engines=FIGURE_ENGINES,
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
        legend_scope="none",
        label_mode="none",
        formats=("png",),
        params=(
            _P("input", accepts=INPUT_SUFFIXES["xvg"], required=True),
            _P("xlabel"),
            _P("ylabel"),
            _P("title"),
            _P("x_precision"),
            _P("y_precision"),
        ),
        engines=FIGURE_ENGINES,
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
        legend_scope="none",
        label_mode="file",
        input_kinds=("xpm",),
        param_modes={"interpolation_fold": ("pcolormesh", "3d", "contour")},
        params=(
            _P("input", accepts=INPUT_SUFFIXES["xpm"], required=True),
            _P("xlabel"),
            _P("ylabel"),
            _P("zlabel"),
            _P("title"),
            _P("xmin", kind="int", default=0, note=""),
            _P("xmax", kind="int"),
            _P("ymin", kind="int", default=0, note=""),
            _P("ymax", kind="int"),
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
            _P("colormap"),
            _P("colorbar_location"),
            _P("legend_location", default="outside"),
            _P("legend_ncol"),
            _P("mode", choices=("pcolormesh", "3d", "contour")),
            _P("interpolation"),
            _P("interpolation_fold"),
        ),
        engines=FIGURE_ENGINES,
        example="dit xpm_show -f FEL.xpm",
    ),
    # -------------------------------------------------------------- amber ---
    CommandSpec(
        name="dat_show",
        summary="Show the data columns of cpptraj .dat files as line curves.",
        label="画 cpptraj dat 折线",
        group="amber",
        output_kind="figure+file",
        writes_files=True,
        multi_file=True,
        columns_scope="per_file",
        legend_scope="per_column",
        legend_suffix=True,
        auto_title=False,
        auto_ylabel=False,
        input_kinds=("dat",),
        params=(
            _P("input", accepts=INPUT_SUFFIXES["dat"], required=True),
            _P("columns"),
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
            _P("showMV", tier="data"),
            _P("windowsize"),
            _P("confidence"),
            _P("alpha", default=0.4),
            _P("csv"),
            _P("legend_location", default="inside"),
            _P("legend_ncol"),
        ),
        engines=FIGURE_ENGINES,
        example="dit dat_show -f rmsd.dat -c 1 -smv CI",
    ),
    CommandSpec(
        name="dat_matrix",
        summary="Show a cpptraj .dat matrix (dense or long format) as a heatmap.",
        label="把 dat 矩阵画成热图",
        group="amber",
        output_kind="figure+file",
        writes_files=True,
        multi_file=False,
        columns_scope="none",
        legend_scope="none",
        auto_title=False,
        input_kinds=("dat",),
        param_modes={"interpolation_fold": ("pcolormesh", "3d", "contour")},
        params=(
            _P("input", accepts=INPUT_SUFFIXES["dat"], required=True),
            _P("xlabel"),
            _P("ylabel"),
            _P("zlabel"),
            _P("title"),
            _P("xmin", kind="int", default=0, note=""),
            _P("xmax", kind="int"),
            _P("ymin", kind="int", default=0, note=""),
            _P("ymax", kind="int"),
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
            _P("csv"),
            _P("colormap"),
            _P("colorbar_location"),
            _P("legend_location", default="outside"),
            _P("legend_ncol"),
            _P("mode", choices=("pcolormesh", "3d", "contour")),
            _P("interpolation"),
            _P("interpolation_fold"),
        ),
        engines=FIGURE_ENGINES,
        example="dit dat_matrix -f matrix.dat -m pcolormesh -cmap jet",
    ),
    CommandSpec(
        name="agr_show",
        summary="Show the datasets of Grace .agr / .xmgr files as line curves.",
        label="画 Grace agr 折线",
        group="amber",
        output_kind="figure+file",
        writes_files=True,
        multi_file=True,
        columns_scope="per_file",
        legend_scope="per_column",
        legend_suffix=True,
        auto_title=True,
        auto_xlabel=True,
        auto_ylabel=True,
        input_kinds=("agr",),
        params=(
            _P("input", accepts=INPUT_SUFFIXES["agr"], required=True),
            _P("columns"),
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
            _P("showMV", tier="data"),
            _P("windowsize"),
            _P("confidence"),
            _P("alpha", default=0.4),
            _P("csv"),
            _P("legend_location", default="inside"),
            _P("legend_ncol"),
        ),
        engines=FIGURE_ENGINES,
        example="dit agr_show -f ac.agr -c 1,3",
    ),
    # -------------------------------------------------------------- plain ---
    CommandSpec(
        name="xpm2csv",
        summary="Convert one xpm matrix into a csv table of (X, Y, Z) rows.",
        label="把 xpm 矩阵导出成 csv",
        group="xpm",
        output_kind="file",
        writes_files=True,
        multi_file=False,
        columns_scope="none",
        figure=False,
        input_kinds=("xpm",),
        legend_scope="none",
        label_mode="file",
        requires_output=True,
        output_name="xpm2csv.csv",
        output_template="dit_{stem}.csv",
        params=(
            _P("input", accepts=INPUT_SUFFIXES["xpm"], required=True),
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
        example="dit xpm2csv -f FEL.xpm -x Time(ns) -xs 0.001",
    ),
    CommandSpec(
        name="xpm2dat",
        summary="Convert one xpm matrix into a dat file in matrix layout.",
        label="把 xpm 矩阵导出成 dat",
        group="xpm",
        output_kind="file",
        writes_files=True,
        multi_file=False,
        columns_scope="none",
        figure=False,
        input_kinds=("xpm",),
        legend_scope="none",
        label_mode="file",
        requires_output=True,
        output_name="xpm2dat.dat",
        output_template="dit_{stem}.dat",
        params=(
            _P("input", accepts=INPUT_SUFFIXES["xpm"], required=True),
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
        example="dit xpm2dat -f FEL.xpm -x Time(ns) -xs 0.001",
    ),
    CommandSpec(
        name="xpm_diff",
        summary="Subtract the value matrix of the second xpm from the first one.",
        label="两个 xpm 矩阵相减",
        group="xpm",
        output_kind="file",
        writes_files=True,
        multi_file=False,
        columns_scope="none",
        figure=False,
        input_kinds=("xpm",),
        input_count=2,
        input_roles=("minuend", "subtrahend"),
        label_mode="file",
        auto_title=False,
        requires_output=True,
        output_name="dit_xpm_diff.xpm",
        params=(
            _P("input", accepts=INPUT_SUFFIXES["xpm"], required=True),
            _P("xlabel"),
            _P("ylabel"),
            _P("zlabel"),
            _P("title"),
            _P("xshrink"),
            _P("yshrink"),
            _P("zshrink"),
            _P("xplus"),
            _P("yplus"),
            _P("zplus"),
        ),
        example="dit xpm_diff -f DCCM0.xpm DCCM1.xpm",
    ),
    CommandSpec(
        name="xpm_merge",
        summary="Merge two xpm matrices half by half into one new matrix.",
        label="两个 xpm 矩阵拼成一张",
        group="xpm",
        output_kind="file",
        writes_files=True,
        multi_file=False,
        columns_scope="none",
        figure=False,
        input_kinds=("xpm",),
        input_count=2,
        input_roles=("left-top", "right-bottom"),
        label_mode="file",
        auto_title=False,
        requires_output=True,
        output_name="dit_xpm_merge.xpm",
        params=(
            _P("input", accepts=INPUT_SUFFIXES["xpm"], required=True),
            _P("xlabel"),
            _P("ylabel"),
            _P("zlabel"),
            _P("title"),
            _P("xshrink"),
            _P("yshrink"),
            _P("zshrink"),
            _P("xplus"),
            _P("yplus"),
            _P("zplus"),
        ),
        example="dit xpm_merge -f DCCM0.xpm DCCM1.xpm",
    ),
    CommandSpec(
        name="xvg_ave",
        summary="Compute the average, standard deviation and standard error of"
                " every data column of one or more xvg files.",
        label="算 xvg 各列的平均值",
        group="xvg",
        output_kind="text",
        writes_files=False,
        multi_file=True,
        columns_scope="none",
        figure=False,
        input_kinds=("xvg",),
        legend_scope="none",
        label_mode="none",
        params=(
            _P("input", accepts=INPUT_SUFFIXES["xvg"], required=True),
            _P("output", filename_only=True),
            _P("begin"),
            _P("end"),
            _P("dt"),
        ),
        example="dit xvg_ave -f RMSD.xvg -b 1000 -e 2001",
    ),
    CommandSpec(
        name="xvg_combine",
        summary="Combine the selected data columns of several xvg files into one"
                " new xvg file.",
        label="把多个 xvg 的列拼成一个",
        group="xvg",
        output_kind="file",
        writes_files=True,
        multi_file=True,
        columns_scope="per_file",
        figure=False,
        input_kinds=("xvg",),
        legend_scope="per_column",
        auto_title=False,
        auto_ylabel=False,
        label_mode="columns",
        requires_output=True,
        output_name="dit_xvg_combine.xvg",
        params=(
            _P("input", accepts=INPUT_SUFFIXES["xvg"], required=True),
            _P("output", filename_only=True),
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
        example="dit xvg_combine -f RMSD.xvg Gyrate.xvg -c 0,1 1 -l RMSD Gyrate",
    ),
    CommandSpec(
        name="xvg_energy_compute",
        summary="Compute the protein-ligand binding energy from three GROMACS"
                " energy xvg files.",
        label="由三个能量 xvg 算结合能",
        group="xvg",
        output_kind="file",
        writes_files=True,
        multi_file=False,
        columns_scope="none",
        figure=False,
        input_kinds=("xvg",),
        input_count=3,
        input_roles=("prolig", "pro", "lig"),
        requires_output=True,
        output_name="dit_energy_compute.xvg",
        params=(
            _P("input", accepts=INPUT_SUFFIXES["xvg"], required=True),
        ),
        example="dit xvg_energy_compute -f prolig.xvg pro.xvg lig.xvg",
    ),
    CommandSpec(
        name="ndx_show",
        summary="List the group names and atom numbers of one or more index files.",
        label="列出 ndx 的组名",
        group="other",
        output_kind="text",
        writes_files=False,
        multi_file=True,
        columns_scope="none",
        figure=False,
        input_kinds=("ndx",),
        params=(
            _P("input", accepts=INPUT_SUFFIXES["ndx"], required=True),
        ),
        example="dit ndx_show -f index.ndx",
    ),
    CommandSpec(
        name="find_center",
        summary="Find the atom nearest the geometric center of a gro file, or of"
                " one index group, and print it.",
        label="找离几何中心最近的原子",
        group="other",
        output_kind="text",
        writes_files=False,
        multi_file=False,
        columns_scope="none",
        figure=False,
        # Two families means two rows at most: one gro file and one optional
        # ndx file, which core.validate then checks one file apiece.
        input_kinds=("gro", "ndx"),
        params=(
            _P(
                "input",
                accepts=INPUT_SUFFIXES["gro"] + INPUT_SUFFIXES["ndx"],
                required=True,
            ),
            _P(
                "mode",
                choices=("AllAtoms",),
                help="'AllAtoms' only widens the nearest atom search to the whole"
                " gro file; the geometric center is still computed from the"
                " selected index group",
            ),
            _GROUP_PARAM,
        ),
        example="dit find_center -f test.gro index.ndx -m AllAtoms",
    ),
    CommandSpec(
        name="dssp",
        summary="Convert the symbol matrix of `gmx2023 dssp` into one dssp xpm"
                " and the two xvg series of `gmx2022 do_dssp`.",
        label="dssp 矩阵转 xpm 和两个 xvg",
        group="other",
        output_kind="file",
        writes_files=True,
        multi_file=False,
        columns_scope="free",
        figure=False,
        input_kinds=("dat",),
        auto_title=False,
        auto_xlabel=False,
        auto_ylabel=False,
        requires_output=True,
        output_name="dssp.xpm",
        params=(
            _P("input", accepts=INPUT_SUFFIXES["dat"], required=True),
            _P(
                "columns",
                kind="text",
                nargs=None,
                help="one residue range expression for the y axis, e.g. 1-43;"
                " it must hold exactly one number per residue",
            ),
            _P("begin"),
            _P("end"),
            _P("dt"),
            _P("xlabel", default="Frame", note=""),
            _P("ylabel", default="Residue", note=""),
            _P("title", default="Secondary Structure", note=""),
        ),
        example="dit dssp -f 2023dssp.dat -x 'Time (ps)' -y Residue",
    ),
    CommandSpec(
        name="dccm_ascii",
        summary="Convert the covariance ascii dump of `gmx covar -ascii` into a"
                " dynamic cross-correlation matrix xpm.",
        label="协方差矩阵转 DCCM xpm",
        group="other",
        output_kind="file",
        writes_files=True,
        multi_file=False,
        columns_scope="none",
        figure=False,
        input_kinds=("dat",),
        requires_output=True,
        output_name="dccm.xpm",
        params=(
            _P("input", accepts=INPUT_SUFFIXES["dat"], required=True),
            _P(
                "z_precision",
                default=3,
                note="",
                help="the number of decimal places kept in the DCCM values,"
                " default 3",
            ),
        ),
        example="dit dccm_ascii -f covapic.dat --z_precision 3",
        input_note="Input: the covariance matrix that gmx covar -ascii writes"
                   " (a .dat file, e.g. covapic.dat).",
    ),
    CommandSpec(
        name="ndx_add",
        summary="Generate one or more atom groups from index syntax and append"
                " them to an index file, or start a new one.",
        label="往 ndx 里加一个组",
        group="other",
        output_kind="file",
        writes_files=True,
        multi_file=False,
        # `-c` here is one index expression per group name, not a list of data
        # columns, so it must reach DIT exactly as typed.
        columns_scope="free",
        figure=False,
        input_kinds=("ndx",),
        input_required=False,
        requires_output=True,
        output_name="index.ndx",
        params=(
            _P("input", accepts=INPUT_SUFFIXES["ndx"], required=False),
            _P(
                "columns",
                required=True,
                help="atom index expressions, one per line, one line paired with"
                " one group name in additional_list, e.g. 1-10-3,11-21",
            ),
            _P(
                "additional_list",
                required=True,
                help="group names, one per line, one name paired with one atom"
                " index expression in columns, e.g. lig",
            ),
        ),
        example="dit ndx_add -al lig mol -c 1-10-3,11-21 21-42",
    ),
    CommandSpec(
        name="ndx_split",
        summary="Split one index group into N equally sized groups.",
        label="把 ndx 组等分成 N 份",
        group="other",
        output_kind="file",
        writes_files=True,
        multi_file=False,
        columns_scope="none",
        figure=False,
        input_kinds=("ndx",),
        requires_output=True,
        output_name="index.ndx",
        params=(
            _P("input", accepts=INPUT_SUFFIXES["ndx"], required=True),
            _P(
                "additional_list",
                required=True,
                kind="text",
                split_whitespace=True,
                nargs=2,
                help="the group name or group number and the number of pieces,"
                " separated by a space, e.g. Protein 2",
            ),
        ),
        example="dit ndx_split -f index.ndx -al Protein 2",
    ),
    mdp_gen_spec(),
    CommandSpec(
        name="show_style",
        summary="Copy one of the bundled plot style sheets of an engine into the"
                " run directory.",
        label="导出内置绘图样式表",
        group="other",
        output_kind="file",
        writes_files=True,
        multi_file=False,
        columns_scope="none",
        figure=False,
        input_kinds=("none",),
        params=(
            _P(
                "engine",
                choices=STYLE_ENGINES,
                default="matplotlib",
                tier="data",
                help="the style engine: matplotlib, plotly or gnuplot; the output"
                " list follows this choice",
            ),
            _P(
                "output",
                kind="choice",
                choices=STYLE_TEMPLATES["matplotlib"],
                choices_source="engine",
                choices_map=tuple(STYLE_TEMPLATES.items()),
                choice_defaults=tuple(STYLE_DEFAULTS.items()),
                default=STYLE_DEFAULTS["matplotlib"],
                tier="data",
                help="the bundled style sheet of the selected engine to copy into"
                " the run directory, e.g. DIT.mplstyle for matplotlib",
            ),
        ),
        example="dit show_style -eg plotly -o DIT.json",
    ),
)


COMMANDS: dict[str, CommandSpec] = {spec.name: spec for spec in _COMMAND_SPECS}

#: The one stable render order of the left column: every command that draws a
#: figure first, then every plain command, each half keeping the declared
#: ``_COMMAND_SPECS`` / ``COMMANDS`` order. ``COMMAND_GROUPS`` still classifies a
#: command (the entry's ``data-group``), but it no longer decides where the entry
#: sits, so a plain command of one family never appears between two plotting
#: commands of another. The index in the sorted key is what makes the sort
#: stable without repeating the declared list.
COMMAND_ORDER: tuple[str, ...] = tuple(
    name
    for _position, (name, _spec) in sorted(
        enumerate(COMMANDS.items()),
        key=lambda entry: (not entry[1][1].figure, entry[0]),
    )
)

#: Commands bound to one sidebar group, in the order the sidebar shows them.
#: ``"amber"`` collects the cpptraj / Grace commands the dev branch added;
#: ``"other"`` collects the plain commands that read neither an xvg, an xpm nor a
#: dat / agr (``ndx_show``) or no file at all (``mdp_gen``, ``show_style``).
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
        "xvg_ave",
        "xvg_combine",
        "xvg_energy_compute",
    ),
    "xpm": (
        "xpm_show",
        "xpm2csv",
        "xpm2dat",
        "xpm_diff",
        "xpm_merge",
    ),
    "amber": (
        "dat_show",
        "dat_matrix",
        "agr_show",
    ),
    "other": (
        "ndx_show",
        "ndx_add",
        "ndx_split",
        "find_center",
        "dssp",
        "dccm_ascii",
        "mdp_gen",
        "show_style",
    ),
}

#: Sidebar groups in render order. The plotting commands stay in ``xvg`` /
#: ``xpm``; the cpptraj / Grace plotting commands form ``amber``; a plain command
#: joins its input group or ``other``.
COMMAND_GROUPS: tuple[str, ...] = tuple(COMMANDS_FOR_INPUT)

#: Commands bound to no standard input. An empty tuple keeps the sidebar loop
#: from rendering a toolbox section that does not exist.
TOOLBOX_COMMANDS: tuple[str, ...] = ()

#: Commands whose result is a figure the web layer can embed. Derived from the
#: per command ``figure`` flag, so the two cannot drift apart.
FIGURE_COMMANDS: frozenset[str] = frozenset(
    name for name, spec in COMMANDS.items() if spec.figure
)

#: Plain commands whose result is at least one written data file and no figure.
#: The three figure commands that can also dump a ``-csv`` table stay in
#: ``FIGURE_COMMANDS``: they do draw a figure, the table is an extra.
WRITE_COMMANDS: frozenset[str] = frozenset(
    name
    for name, spec in COMMANDS.items()
    if not spec.figure and spec.output_kind == "file"
)

#: Plain commands whose result is text printed to stdout.
TEXT_COMMANDS: frozenset[str] = frozenset(
    name
    for name, spec in COMMANDS.items()
    if not spec.figure and spec.output_kind == "text"
)

_DEFAULT_COMMANDS: dict[str, str] = {
    "xvg": "xvg_show",
    "xpm": "xpm_show",
    "dat": "dat_show",
    "agr": "agr_show",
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


def input_kinds_of(spec: CommandSpec) -> tuple[str, ...]:
    """Return every input family a command consumes, in declared order.

    The file area accepts the union of these suffix lists, and a command with
    more than one family owns exactly one file of each family (the first one is
    required, the others optional). The check lives here instead of at each call
    site so an unknown family fails loudly.

    Args:
        spec (CommandSpec): the selected command.

    Returns:
        tuple[str, ...]: one or more keys of ``INPUT_SUFFIXES``.

    Raises:
        ValueError: if the command declares an unknown input family.
    """
    for kind in spec.input_kinds:
        if kind not in INPUT_SUFFIXES:
            raise ValueError(f"unsupported input kind: {kind!r}")
    return tuple(spec.input_kinds)


def input_kind_of(spec: CommandSpec) -> str:
    """Return the primary input family of a command (a key of ``INPUT_SUFFIXES``).

    The left column lists the commands themselves, and the file area must only
    accept files the selected command can read; the app asks this for the single
    name its widgets still use. ``group`` is the sidebar section, which is
    ``"other"`` for a plain command that reads no xvg or xpm.

    Args:
        spec (CommandSpec): the selected command.

    Returns:
        str: the first of ``input_kinds``.

    Raises:
        ValueError: if the command declares an unknown input family.
    """
    kinds = input_kinds_of(spec)
    return kinds[0] if kinds else "none"


def input_suffixes_of(spec: CommandSpec) -> tuple[str, ...]:
    """Return the union of the suffix lists of every input family of a command.

    This is what the file area, the upload filter and the native picker offer for
    one command, so ``find_center`` shows both ``.gro`` and ``.ndx``.
    """
    return tuple(
        suffix
        for kind in input_kinds_of(spec)
        for suffix in INPUT_SUFFIXES[kind]
    )


def allows_columns(spec: CommandSpec) -> bool:
    """Tell whether a command reads ``-c`` at all.

    The parameter panel keys the whole column area off this instead of searching
    ``params`` for the flag, so a command cannot declare the flag without also
    declaring how it reads it.

    Args:
        spec (CommandSpec): the selected command.

    Returns:
        bool: ``True`` for ``"per_file"``, ``"shared"`` and ``"free"``,
        ``False`` for ``"none"``.
    """
    return spec.columns_scope != "none"


def shares_columns(spec: CommandSpec) -> bool:
    """Tell whether the whole file selection shares a single ``-c`` list.

    ``xvg_ave_bar`` does: DIT keeps ``columns[0]`` for every file group and warns
    about the rest, so the interface must send one list and render one group of
    checkboxes.

    Args:
        spec (CommandSpec): the selected command.

    Returns:
        bool: ``True`` only for ``columns_scope == "shared"``.
    """
    return spec.columns_scope == "shared"


def free_columns(spec: CommandSpec) -> bool:
    """Tell whether ``-c`` is a free list of command specific expressions.

    ``ndx_add`` (index syntax such as ``1-10-3,11-21``) and ``dssp`` (the residue
    numbers of the xpm y axis) read ``-c`` tokens verbatim, so the page renders a
    plain text row per token instead of the inspected column checkboxes and the
    count is never tied to the number of files.

    Args:
        spec (CommandSpec): the selected command.

    Returns:
        bool: ``True`` only for ``columns_scope == "free"``.
    """
    return spec.columns_scope == "free"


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


def _split_tokens(value: object) -> list[str]:
    """The argv tokens of a ``split_whitespace`` field.

    The browser edits one line, so the normal input is a string split on
    whitespace. A JSON caller may still hand over the old ``multi_text`` list;
    both shapes give the same tokens instead of a stringified list.
    """
    if isinstance(value, (list, tuple)):
        return [str(item) for item in value]
    return str(value).split()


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
    return [
        part.strip()
        for part in text.split(FILE_GROUP_SEPARATOR)
        if part.strip()
    ]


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


def takes_file_groups(spec: CommandSpec) -> bool:
    """Tell whether ``-f`` of ``spec`` is a list of comma joined file groups.

    ``xvg_ave_bar`` reads ``-f a1.xvg,a2.xvg b1.xvg,b2.xvg``: one group per
    argument, one bar per group. Every other command reads one file per row, so
    the render route resolves their rows with ``resolve_inputs`` instead.

    Args:
        spec (CommandSpec): the selected command.

    Returns:
        bool: ``True`` only for the commands in ``FILE_GROUP_COMMANDS``.
    """
    return spec.name in FILE_GROUP_COMMANDS


def resolve_grouped_inputs(
    raw_values: Sequence[object], accepts: tuple[str, ...]
) -> list[str]:
    """Resolve the rows of a grouped ``-f`` list, one token per row.

    The file area still shows one row per group, so the browser submits
    ``["a1.xvg,a2.xvg", "b1.xvg"]``. DIT must receive each row as one ``-f``
    argument and splits it on commas itself, so every part is resolved like a
    single input and the row is rebuilt from the real absolute paths with the
    commas kept: ``"<abs a1>,<abs a2>"`` and ``"<abs b1>"``. Whitespace around a
    comma is dropped; an empty part (``a,,b``) is a client error.

    Args:
        raw_values (Sequence[object]): submitted rows, one group per row.
        accepts (tuple[str, ...]): suffixes the command reads.

    Returns:
        list[str]: comma joined absolute paths, one token per row.

    Raises:
        ValueError: an empty row or group part, or the first file that cannot
            be resolved. The message starts with the submitted row, so the form
            can show which row is wrong.
    """
    tokens: list[str] = []
    for value in raw_values:
        row = "" if value is None else str(value).strip()
        if not row:
            raise ValueError("path is empty")
        parts = [part.strip() for part in row.split(FILE_GROUP_SEPARATOR)]
        if any(not part for part in parts):
            raise ValueError(f"{row}: empty file in group")
        try:
            resolved = [resolve_input(part, accepts) for part in parts]
        except ValueError as error:
            raise ValueError(f"{row}: {error}") from None
        tokens.append(FILE_GROUP_SEPARATOR.join(resolved))
    return tokens


def _lowered(accepts: tuple[str, ...]) -> frozenset[str]:
    """The accepted suffixes as a lowercase set for a case insensitive match."""
    return frozenset(suffix.lower() for suffix in accepts)


# --------------------------------------------------------------------------- #
# stdin selection
# --------------------------------------------------------------------------- #


def _input_param(spec: CommandSpec) -> ParamSpec | None:
    """Return the ``-f`` parameter of a command, if it declares one."""
    for param in spec.params:
        if param.name == "input":
            return param
    return None


def submitted_inputs(
    spec: CommandSpec, form: Mapping[str, object]
) -> list[str]:
    """The input paths of one form, non-empty and in submission order.

    ``validate`` and ``stdin_text`` both read the file list through this helper
    so that a raw string, a one item list and a comma joined group row cannot be
    interpreted differently by two call sites.
    """
    param = _input_param(spec)
    value = _form_value(form, param) if param is not None else None
    if _is_empty(value):
        return []
    return [str(item) for item in _as_sequence(value)]


def _input_suffixes(spec: CommandSpec, form: Mapping[str, object]) -> list[str]:
    """The lower-cased suffixes of the submitted inputs, in order."""
    return [
        os.path.splitext(os.path.basename(name))[1].lower()
        for name in submitted_inputs(spec, form)
    ]


def _ndx_supplied(spec: CommandSpec, form: Mapping[str, object]) -> bool:
    """Tell whether an index file is among the submitted inputs."""
    return ".ndx" in _input_suffixes(spec, form)


def stdin_text(spec: CommandSpec, form: Mapping[str, object]) -> str | None:
    """Return the line the child should read from stdin, or ``None``.

    ``find_center`` reads ``input()`` once whenever an index file is among its
    inputs, whatever ``-m`` says: ``AllAtoms`` only widens the search for the
    nearest atom, the group still picks the atoms whose center is computed. The
    web form therefore forwards the selected group as one line and leaves every
    other run on an empty stdin (which gives DIT EOF instead of a hang).
    """
    param = next((item for item in spec.params if item.web_only), None)
    if param is None or ".ndx" not in _input_suffixes(spec, form):
        return None
    selection = str(_form_value(form, param) or "").strip()
    return f"{selection}\n" if selection else None


# --------------------------------------------------------------------------- #
# Validation
# --------------------------------------------------------------------------- #


def resolved_choices(
    param: ParamSpec, form: Mapping[str, object]
) -> tuple[str, ...]:
    """Return the choices of ``param`` for the source value in ``form``.

    A plain choice has a fixed tuple. A mapped choice (``show_style.output``)
    depends on another field of the same form (``show_style.engine``): the map
    holds one option list per source value, and an unknown source keeps the
    default list so that the source field itself reports the first error.
    """
    if not param.choices_map or not param.choices_source:
        return param.choices
    source = form.get(param.choices_source)
    key = "" if source is None else str(source).strip()
    return dict(param.choices_map).get(key, param.choices)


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
        value = _form_value(form, param)
        error = _validate_param(param, value, form)
        if (
            error is None
            and param.web_only
            and _is_empty(value)
            and _ndx_supplied(spec, form)
        ):
            # The stdin selection is only meaningful when an index file is read;
            # a gro-only run leaves DIT on the all-atoms branch and needs none.
            error = FieldError(
                param.name, "required when an .ndx file is given"
            )
        if error is not None:
            errors.append(error)
    input_failed = any(error.field == "input" for error in errors)
    if spec.input_count and not input_failed:
        # A fixed-count command (two xpm files, three energy xvg files) is not a
        # variable file list: DIT would only warn and use the files it got.
        count = len(submitted_inputs(spec, form))
        if count != spec.input_count:
            errors.append(
                FieldError(
                    "input",
                    f"exactly {spec.input_count} files are required",
                )
            )
    elif len(spec.input_kinds) > 1 and not input_failed:
        error = _validate_input_kinds(spec, form)
        if error is not None:
            errors.append(error)
    errors.extend(_validate_command_rules(spec, form))
    return errors


def _field_value(
    spec: CommandSpec, form: Mapping[str, object], name: str
) -> object:
    """Read one declared field of ``spec`` by its field id; ``None`` if absent."""
    for param in spec.params:
        if param.name == name:
            return _form_value(form, param)
    return None


def _validate_command_rules(
    spec: CommandSpec, form: Mapping[str, object]
) -> list[FieldError]:
    """Check the cross-field rules argparse cannot express.

    ``ndx_add`` pairs one group name with one atom expression, so both lists must
    have the same length; ``ndx_split`` reads ``<group> <N>`` as two whitespace
    separated tokens and needs ``N`` to be a positive integer. Every other
    command has no such rule, so the list stays empty.
    """
    if spec.name == "ndx_add":
        raw_names = _field_value(spec, form, "additional_list")
        raw_expressions = _field_value(spec, form, "columns")
        if _is_empty(raw_names) or _is_empty(raw_expressions):
            return []
        names = _as_sequence(raw_names)
        expressions = _as_sequence(raw_expressions)
        if len(names) != len(expressions):
            message = (
                "additional_list and columns must have the same number of"
                f" entries: {len(names)} group names vs {len(expressions)}"
                " expressions"
            )
            return [
                FieldError("additional_list", message),
                FieldError("columns", message),
            ]
        return []
    if spec.name == "ndx_split":
        raw = _field_value(spec, form, "additional_list")
        if _is_empty(raw):
            return []
        tokens = _split_tokens(raw)
        if len(tokens) == 2 and not (tokens[1].isdigit() and int(tokens[1]) > 0):
            return [
                FieldError(
                    "additional_list",
                    "the second value must be a positive integer, e.g. Protein 2",
                )
            ]
        return []
    return []


def _validate_input_kinds(
    spec: CommandSpec, form: Mapping[str, object]
) -> FieldError | None:
    """Check the one-file-per-family rule of a multi-family command.

    ``find_center`` reads exactly one gro file and at most one index file: the
    command uses the first file of each suffix and silently ignores a duplicated
    one, so the server refuses the ambiguity instead. The first declared family
    is the required one.
    """
    files = submitted_inputs(spec, form)
    if not files:
        return None
    counts: dict[str, int] = {}
    for suffix in _input_suffixes(spec, form):
        counts[suffix] = counts.get(suffix, 0) + 1
    declared = tuple(INPUT_SUFFIXES[kind][0] for kind in spec.input_kinds)
    required = declared[0]
    if counts.get(required, 0) < 1:
        return FieldError("input", f"a {required} file is required")
    for suffix in declared:
        if counts.get(suffix, 0) > 1:
            return FieldError(
                "input", f"at most one {suffix} file is allowed"
            )
    return None


def _validate_param(
    param: ParamSpec,
    value: object,
    form: Mapping[str, object],
) -> FieldError | None:
    """Validate a single field; return at most one error so the UI stays readable."""
    if _is_empty(value):
        if param.required:
            return FieldError(param.name, "required")
        return None
    if param.filename_only:
        text = str(value).strip()
        if "/" in text or "\\" in text or ".." in text or text == ".":
            return FieldError(
                param.name, "use a plain file name without a directory"
            )
    if param.kind == "flag":
        return None
    if param.kind == "int":
        try:
            number = _coerce_int(value)
        except (TypeError, ValueError):
            return FieldError(param.name, "must be an integer")
        return _validate_minimum(param, number)
    if param.kind == "float":
        try:
            number = _coerce_float(value)
        except (TypeError, ValueError):
            return FieldError(param.name, "must be a number")
        return _validate_minimum(param, number)
    if param.kind == "choice":
        choices = resolved_choices(param, form)
        if str(value) not in choices:
            return FieldError(
                param.name, "choose one of: " + " / ".join(choices)
            )
        return None
    if param.kind in ("file", "file_multi"):
        return _validate_files(param, value)
    if param.kind == "text" and param.split_whitespace:
        items = _split_tokens(value)
        if isinstance(param.nargs, int) and len(items) != param.nargs:
            return FieldError(
                param.name,
                f"exactly {param.nargs} whitespace separated values are required",
            )
        return None
    if param.kind == "multi_text":
        items = _as_sequence(value)
        if isinstance(param.nargs, int) and len(items) != param.nargs:
            return FieldError(
                param.name, f"exactly {param.nargs} values are required"
            )
        return None
    return None


def _validate_minimum(
    param: ParamSpec, number: float
) -> FieldError | None:
    """Reject a numeric value below the declared lower bound of its field."""
    if param.minimum is not None and number < param.minimum:
        return FieldError(
            param.name, f"must be at least {_minimum_text(param.minimum)}"
        )
    return None


def _minimum_text(minimum: float) -> str:
    """Render a bound the way a user writes it (``1`` rather than ``1.0``)."""
    return str(int(minimum)) if float(minimum).is_integer() else str(minimum)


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
# Figure engines and formats
# --------------------------------------------------------------------------- #


def engines_for(spec: CommandSpec) -> tuple[str, ...]:
    """Return the plotting engines one command can run on.

    Every figure command offers ``FIGURE_ENGINES``; a plain command keeps the
    default tuple because it has no engine concept at all.
    """
    return spec.engines


def formats_for(spec: CommandSpec, engine: str) -> tuple[str, ...]:
    """Return the output formats one engine can write for one command.

    ``matplotlib`` keeps the per command ``formats`` (``xvg_rama`` is PNG only);
    ``plotly`` always writes one interactive HTML file, whatever the command's
    image formats are.

    Raises:
        ValueError: if the engine is not one of ``spec.engines``.
    """
    if engine not in spec.engines:
        raise ValueError(
            f"{spec.name}: engine must be one of: "
            + " / ".join(spec.engines)
        )
    if engine == "plotly":
        return ("html",)
    return spec.formats


def figure_format(raw: object = None) -> str:
    """Validate one requested figure format; a blank value means ``png``.

    Args:
        raw (object): the ``format`` member of a render request, or ``None``.

    Returns:
        str: one of ``FIGURE_FORMATS``.

    Raises:
        ValueError: if the value is not a supported format name.
    """
    text = "" if raw is None else str(raw).strip()
    if not text:
        return DEFAULT_FIGURE_FORMAT
    if text not in FIGURE_FORMATS:
        raise ValueError("format must be one of: " + " / ".join(FIGURE_FORMATS))
    return text


def command_format(
    spec: CommandSpec,
    format_name: object = None,
    engine: str = DEFAULT_ENGINE,
    available: Sequence[str] | None = None,
) -> str:
    """Validate a figure format against the engine and format list of a command.

    ``matplotlib`` keeps the historical rules: ``xvg_rama`` only ever writes PNG
    (``Visualizer_matplotlib`` hardcodes the suffix), so its ``formats`` is
    ``("png",)`` while every other figure command offers the full
    ``FIGURE_FORMATS``. A blank value still means ``png``.

    ``available`` narrows the command list to what the installed matplotlib can
    really write (see ``web/formats.py``): a format the probe did not report is a
    field error, not a run that dies inside savefig. ``None`` skips that check,
    so a caller without a probe keeps the historical behaviour.

    ``plotly`` writes one interactive HTML file: a blank value means ``html`` and
    every other value is refused instead of reaching the CLI as an image suffix.

    Args:
        spec (CommandSpec): the command the request is for.
        format_name (object): the ``format`` member of a render request, or ``None``.
        engine (str): ``matplotlib`` or ``plotly``; both only for a figure command.
        available (Sequence[str] | None): the formats the probe reported.

    Returns:
        str: the format name to build the ``-o`` from.

    Raises:
        ValueError: if the engine is not declared by ``spec``, the format is
            unknown, or known but not allowed by that engine.
    """
    if engine not in spec.engines:
        raise ValueError(
            f"{spec.name}: engine must be one of: "
            + " / ".join(spec.engines)
        )
    if engine == "plotly":
        text = "" if format_name is None else str(format_name).strip()
        if text and text != "html":
            raise ValueError(
                f"{spec.name}: the plotly engine writes html, not {text!r}"
            )
        return "html"
    text = figure_format(format_name)
    allowed = tuple(spec.formats)
    if available is not None:
        writable = set(available)
        narrowed = tuple(name for name in allowed if name in writable)
        if narrowed:
            allowed = narrowed
    if text not in allowed:
        raise ValueError(
            f"{spec.name}: figure format must be one of: "
            + " / ".join(allowed)
        )
    return text


# --------------------------------------------------------------------------- #
# argv assembly
# --------------------------------------------------------------------------- #


def build_argv(
    spec: CommandSpec,
    form: Mapping[str, object],
    run_dir: str | os.PathLike[str],
    format_name: object = None,
    engine: str = DEFAULT_ENGINE,
) -> list[str]:
    """Build the argv of one run, with every output path forced into ``run_dir``.

    The returned list starts with the command name and carries no interpreter and
    no module name: ``jobs.py`` prepends ``[sys.executable, "<DIT.py>"]`` and runs
    the result with ``cwd=run_dir``.

    A figure command gets ``-ns`` (never open a window), ``-eg <engine>`` and an
    ``-o`` inside ``run_dir``. In ``matplotlib`` the suffix of that ``-o`` is the
    requested figure format, ``png`` by default; ``plotly`` always writes one
    interactive HTML file, so its suffix is ``html`` and ``-eg plotly`` reaches
    the CLI. The three that can also dump a table get an explicit ``-csv``.

    A plain command gets none of the figure flags: the engine never reaches its
    argv, so its argv is exactly what it was before plotly existed. When it declares
    ``requires_output`` the server appends ``-o <run_dir>/<name>`` itself, where
    ``name`` is ``output_template`` expanded from the stem of the first input
    file (``xpm2csv`` writes ``dit_<stem>.csv`` exactly like DIT's own default)
    or ``output_name`` when there is no template. That keeps the run from
    falling back on DIT's defaults (built from the absolute input path and
    therefore unusable) and from writing outside the run directory; ``dssp`` is
    the exception that keeps a bare name because DIT derives the three artifact
    names from the ``-o`` value via ``os.path.splitext`` (preserving other dots)
    and writes them relative to the current directory, so ``cwd=run_dir`` still
    places the three files inside the run directory. An ``output`` field that
    the form *does* render (``xvg_ave``)
    still goes through ``_output_token``, which refuses a directory and keeps
    the file inside ``run_dir``; ``show_style`` is also a bare name command
    because DIT matches ``-o`` against its bundled catalog, so ``cwd=run_dir``
    supplies the isolation.

    Args:
        spec (CommandSpec): the command to run.
        form (Mapping[str, object]): field id -> submitted value.
        run_dir (str | os.PathLike[str]): the per-job scratch directory.
        format_name (object): ``"png"``, ``"svg"`` or ``"pdf"`` for matplotlib
            and ``"html"`` for plotly; omitted (``None``) means the engine's own
            default, i.e. ``png`` or ``html``. Ignored for a plain command.
        engine (str): ``matplotlib`` or ``plotly``; it must be one of
            ``spec.engines``. A plain command never passes it to the CLI.

    Returns:
        list[str]: the argv, ready to be prefixed by the interpreter.

    Raises:
        ValueError: if the engine is not declared by ``spec``, ``format_name`` is
            not supported by that engine, a fixed input count is not met, a
            rendered output is a path rather than a name, or ``requires_output``
            names no usable artifact name.
    """
    if engine not in spec.engines:
        raise ValueError(
            f"{spec.name}: engine must be one of: "
            + " / ".join(spec.engines)
        )
    suffix = command_format(spec, format_name, engine) if spec.figure else ""
    target_dir = Path(os.path.realpath(str(run_dir)))
    if spec.input_count:
        count = len(submitted_inputs(spec, form))
        if count != spec.input_count:
            raise ValueError(
                f"{spec.name}: exactly {spec.input_count} files are required"
            )
    argv: list[str] = [spec.name]
    for param in spec.params:
        if param.web_only:
            # The web layer consumes this field itself (stdin selection); it has
            # no flag in Parameters and must never reach the argv.
            continue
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
        if param.name == "output" and (spec.figure or spec.requires_output):
            # A figure lands in <run_dir>/<command>.<format> and a requires_output
            # plain command in <run_dir>/<output_name>; both are appended below.
            # A user supplied path must not leak a second -o into the argv.
            continue
        tokens = _value_tokens(spec, param, value)
        if param.name in ("output", "csv"):
            tokens = [_output_token(spec, param, tokens[0], target_dir)]
        argv.append(param.flag)
        argv.extend(tokens)
    if spec.figure:
        argv.extend(
            [
                "-ns",
                "-eg",
                engine,
                "-o",
                str(target_dir / f"{spec.name}.{suffix}"),
            ]
        )
    elif spec.requires_output:
        raw_name = _artifact_name(spec, form)
        if (
            raw_name in ("", ".", "..")
            or "/" in raw_name
            or "\\" in raw_name
            or ".." in raw_name
        ):
            raise ValueError(
                f"{spec.name}: requires_output without a usable output name"
            )
        if spec.name in _BARE_OUTPUT_COMMANDS:
            # DIT derives the artifact names from `-o` itself (dssp uses
            # os.path.splitext on the name), so a directory component would
            # place the derived files outside run_dir;
            # cwd=run_dir keeps the bare name inside the run directory.
            argv.extend(["-o", raw_name])
        else:
            argv.extend(["-o", str(target_dir / raw_name)])
    return argv


def _implicit_output(spec: CommandSpec, param: ParamSpec) -> str | None:
    """Return the output name a command must be given even when the form is blank.

    ``-csv`` is not among them: a blank csv field means "no table", so the run
    writes exactly the figure the user asked for. Leaving the extra file out is
    the default because a table nobody asked for is noise in the run directory.
    A ``requires_output`` command normally does not declare ``output`` at all (the
    server appends it); ``xvg_combine`` declares it for flag fidelity, and the
    form value is ignored, so this is a defensive fallback for a future schema.
    """
    if param.name == "output" and spec.requires_output:
        return spec.output_name
    return None


def _artifact_name(spec: CommandSpec, form: Mapping[str, object]) -> str:
    """The artifact name the server hands to ``-o`` for a plain command.

    ``output_template`` is used when it is non-empty: every ``{stem}`` becomes
    the stem of the first submitted input file, which reproduces DIT's own
    ``dit_<stem>.csv`` / ``dit_<stem>.dat`` defaults instead of a fixed name.
    A command without a template keeps its static ``output_name``.
    """
    template = str(spec.output_template).strip()
    if not template:
        return str(spec.output_name).strip()
    inputs = submitted_inputs(spec, form)
    stem = Path(inputs[0]).stem if inputs else ""
    return template.replace("{stem}", stem).strip()


def _value_tokens(
    spec: CommandSpec, param: ParamSpec, value: object
) -> list[str]:
    """Render one non-empty form value as the argv tokens that follow its flag.

    A ``file_multi`` value is a list of rows, and one row is one argv token.
    ``xvg_ave_bar`` therefore reaches the CLI unchanged: its row already holds
    the comma joined files of one group (``a,b``), and DIT splits that argument
    itself instead of receiving one token per file. A text field marked
    ``split_whitespace`` expands to one token per whitespace separated word, and
    a numeric field below its declared ``minimum`` is refused here as well as in
    ``validate`` so a direct caller cannot build an invalid argv.
    """
    if param.kind in ("multi_text", "file_multi"):
        items = _as_sequence(value)
        if param.kind == "file_multi":
            return [str(item).strip() for item in items]
        return [str(item) for item in items]
    if param.kind == "file":
        return [str(_as_sequence(value)[0]).strip()]
    if param.kind == "int":
        number = _coerce_int(value)
        _check_minimum(spec, param, number)
        return [str(number)]
    if param.kind == "float":
        number = _coerce_float(value)
        _check_minimum(spec, param, number)
        return [str(number)]
    if param.kind == "choice":
        return [str(value).strip()]
    if param.kind == "text" and param.split_whitespace:
        return _split_tokens(value)
    return [str(value)]


def _check_minimum(spec: CommandSpec, param: ParamSpec, number: float) -> None:
    """Raise when ``number`` is below the lower bound of its field."""
    if param.minimum is not None and number < param.minimum:
        raise ValueError(
            f"{spec.name}: {param.name} must be at least"
            f" {_minimum_text(param.minimum)}"
        )


def _output_token(
    spec: CommandSpec,
    param: ParamSpec,
    raw: str,
    target_dir: Path,
) -> str:
    """Rebuild one output argument so that it cannot leave ``target_dir``."""
    text = str(raw).strip()
    if param.filename_only and (
        "/" in text or "\\" in text or ".." in text or text == "."
    ):
        raise ValueError(
            f"{spec.name}: output must be a plain file name: {raw!r}"
        )
    name = os.path.basename(text.replace("\\", "/")).strip()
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
    """Index the files of a workspace, one group per supported input kind.

    The four plotting families reach ``groups``: ``.xvg`` / ``.xpm`` and the
    cpptraj / Grace ``.dat`` / ``.agr`` (``.xmgr``). Every other suffix is
    skipped; commands that read a ``.ndx`` or ``.gro`` take their paths straight
    from the path-driven file area. ``others`` is consequently always empty.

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

    Only the indexed kinds (``.xvg`` / ``.xpm`` / ``.dat`` / ``.agr`` /
    ``.xmgr``) are offered, deduplicated by absolute path and sorted by the
    workspace relative name (the same key the groups use).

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
    """Classify one produced file for the result panel.

    ``.png`` / ``.svg`` stay ``"image"`` because a browser can render them in an
    ``<img>``; a ``.pdf`` is a ``"document"``, offered as a download instead; a
    ``.html`` is the interactive figure of the plotly engine, which the page
    embeds on its own.
    """
    suffix = os.path.splitext(filename)[1].lower()
    if suffix in ARTIFACT_IMAGE_SUFFIXES:
        return "image"
    if suffix in ARTIFACT_DOCUMENT_SUFFIXES:
        return "document"
    if suffix in ARTIFACT_HTML_SUFFIXES:
        return "html"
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
        in ``{"image", "document", "html", "text", "other"}``.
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
