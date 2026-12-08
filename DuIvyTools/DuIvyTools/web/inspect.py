"""
inspect module is part of DuIvyTools. This module reads the headers of the input
files for the web interface and derives the defaults the form should show. For
most commands that is one file per row; for ``xvg_ave_bar``, whose single ``-c``
list applies to every file of every group, it is the flattened selection of all
groups, so one column index can be checked against every file it will name.

It is the only part of the web layer that opens a user file, and it never opens
one the way the CLI does: only the header and the shape are read, so a malformed
body costs one error entry instead of the process. An index file contributes its
group names and atom counts, and a dssp / dccm ``dat`` file its matrix shape, as
part of that same cheap pass. The module is stdlib only and free of FastAPI; all
parsers are pure functions over an iterable of lines.

The parser classes of ``FileParser`` are *not* reused. They report a broken file
by calling ``sys.exit()``, which would take the whole web server down, so a
tolerant reader that returns an empty header is the only safe choice inside a
request.

Written by DuIvy and provided to you by GPLv3 license.
"""

from __future__ import annotations

import itertools
import os
import re
from collections import Counter
from dataclasses import dataclass, replace
from typing import Any, Iterable, Iterator, Mapping, Sequence

# --------------------------------------------------------------------------- #
# Constants
# --------------------------------------------------------------------------- #

#: A request never parses more than this many files; the rest is ignored.
MAX_INSPECT_FILES = 20

#: A file larger than this is only read up to ``HEAD_LINE_LIMIT`` lines, so an
#: overgrown matrix cannot make one request read a gigabyte.
BIG_FILE_BYTES = 50 * 1024 * 1024
HEAD_LINE_LIMIT = 2000

READ_ENCODING = "utf-8"
READ_ERRORS = "replace"

UNREADABLE_FILE = "cannot read file"
UNSUPPORTED_FILE = "unsupported file type"

SERIES_MODE = "series"
XY_MODE = "xy"
NONE_MODE = "none"

#: How each column command reads ``-c``. ``series`` ticks one y column per file,
#: ``xy`` one x/y pair, ``none`` has no column selection at all.
COLUMNS_MODE_BY_COMMAND: dict[str, str] = {
    "xvg_compare": SERIES_MODE,
    "xvg_show_distribution": SERIES_MODE,
    "xvg_show_stack": SERIES_MODE,
    "xvg_box_compare": SERIES_MODE,
    "xvg_ave_bar": SERIES_MODE,
    "xvg_show_scatter": XY_MODE,
    "xvg_combine": SERIES_MODE,
    "xvg_show": NONE_MODE,
    "xvg_rama": NONE_MODE,
    "xpm_show": NONE_MODE,
}
DEFAULT_COLUMNS_MODE = NONE_MODE

#: Commands whose single ``-c`` value applies to the whole file selection.
SHARED_COLUMN_COMMANDS: frozenset[str] = frozenset({"xvg_ave_bar"})

#: Warning of a shared column list whose files disagree. The same index means a
#: different quantity in at least one file, or one file simply lacks it, so the
#: form must not let the user mistake one quantity for another.
COLUMN_HEADER_WARNING = (
    "Selected files do not share the same column headers. The same column "
    "index means different quantities in different files; check the column "
    "list before drawing."
)

#: Series commands whose ``-c`` also accepts column 0. ``xvg_combine`` is the
#: only one: it copies every ticked column into its output, so the time column of
#: the first file becomes the x axis of the combined file. A plotting command
#: draws its own x axis and keeps ``-c`` for y columns only.
TIME_COLUMN_COMMANDS: frozenset[str] = frozenset({"xvg_combine"})

#: Defaults a command applies in its own body instead of declaring them on the
#: argparse option. They are only a fallback: a value already present in the
#: declared defaults keeps precedence. ``xvg_show_distribution`` hard codes
#: ``bin = 100`` and reads the bin from the first ``-al`` value, so 100 is what
#: the form must show when the field is left blank.
COMMAND_DEFAULTS: dict[str, dict[str, str]] = {
    "xvg_show_distribution": {"additional_list": "100"},
}

#: Commands that tick every y column by default (a stack shows all layers).
STACK_COLUMN_COMMANDS: frozenset[str] = frozenset({"xvg_show_stack"})

#: Every suffix the web layer can inspect. ``xvg`` / ``xpm`` / ``ndx`` are
#: parsed; a ``gro`` / ``dat`` input has no column concept and no metadata the
#: form declares, so it is accepted without touching the file. ``dat`` gets a
#: shape only for the two commands that read one (``dssp`` / ``dccm_ascii``).
KIND_BY_SUFFIX: dict[str, str] = {
    ".xvg": "xvg",
    ".xpm": "xpm",
    ".dat": "dat",
    ".ndx": "ndx",
    ".gro": "gro",
}
COMMAND_KIND_BY_PREFIX: dict[str, str] = {
    "xvg": "xvg",
    "xpm": "xpm",
    "ndx": "ndx",
}
DEFAULT_COMMAND_KIND = "xvg"

#: Column 0 is the x axis, so the first tickable y column is index 1.
TIME_COLUMN_INDEX = 0
FIRST_COLUMN_INDEX = 1
XY_COLUMN_COUNT = 2
XPM_PAIR_COUNT = 2
COLUMN_SEPARATOR = ","

#: How one command reads ``-l``. It is the ``legend_scope`` contract of
#: ``core.CommandSpec`` spelled out here as the fallback the module uses when it
#: is called without a spec (the parser tests do that).
LEGEND_SCOPE_PER_COLUMN = "per_column"
LEGEND_SCOPE_PER_FILE = "per_file"
LEGEND_SCOPE_PER_GROUP = "per_group"
LEGEND_SCOPE_PER_LAYER = "per_layer"
LEGEND_SCOPE_NONE = "none"
LEGEND_SCOPES: frozenset[str] = frozenset(
    {
        LEGEND_SCOPE_PER_COLUMN,
        LEGEND_SCOPE_PER_FILE,
        LEGEND_SCOPE_PER_GROUP,
        LEGEND_SCOPE_PER_LAYER,
        LEGEND_SCOPE_NONE,
    }
)

#: Where the auto-filled title / axis labels come from: the file header
#: (``file``), the ticked columns (``columns``), or nowhere (``none``).
LABEL_MODE_FILE = "file"
LABEL_MODE_COLUMNS = "columns"
LABEL_MODE_NONE = "none"
LABEL_MODES: frozenset[str] = frozenset(
    {LABEL_MODE_FILE, LABEL_MODE_COLUMNS, LABEL_MODE_NONE}
)

#: A ``do_dssp`` stack carries two bookkeeping columns next to the structure
#: fractions. Both are excluded from the default tick, because stacking them
#: would draw the total and a separator as if they were structure types. The
#: match is by column name so any other file simply keeps every column.
STACK_EXCLUDED_LABELS: frozenset[str] = frozenset({"Structure", "Chain_Separator"})

#: Commands whose defaults must not fill a title, because the CLI supplies its
#: own caption (``XVG Comparison``, ``XVG box comparison``, ...) and an empty
#: form field is what lets that caption through.
NO_AUTO_TITLE_COMMANDS: frozenset[str] = frozenset(
    {
        "xvg_compare",
        "xvg_show_distribution",
        "xvg_show_stack",
        "xvg_box_compare",
        "xvg_ave_bar",
        "xvg_rama",
        "xvg_combine",
        "xpm_diff",
        "xpm_merge",
    }
)

#: Commands whose own body derives the x label (distribution, stack) or has no
#: file-derived one at all (Rama's phi/psi).
NO_AUTO_XLABEL_COMMANDS: frozenset[str] = frozenset(
    {"xvg_show_distribution", "xvg_show_stack", "xvg_rama"}
)

#: Commands whose own body derives the y label (distribution, stack, ave bar) or
#: keeps the plotted quantity as the legend only (combine, Rama).
NO_AUTO_YLABEL_COMMANDS: frozenset[str] = frozenset(
    {
        "xvg_show_distribution",
        "xvg_show_stack",
        "xvg_ave_bar",
        "xvg_combine",
        "xvg_rama",
    }
)

#: The xpm commands whose labels come from the first xpm header and whose title
#: does not: the conversion commands have no title field, and diff / merge give
#: the result their own caption.
XPM_FIRST_HEADER_LABEL_COMMANDS: frozenset[str] = frozenset(
    {"xpm_show", "xpm2csv", "xpm2dat", "xpm_diff", "xpm_merge"}
)
XPM_PAIR_COMMANDS: frozenset[str] = frozenset({"xpm_diff", "xpm_merge"})
CONTINUOUS_XPM_TYPE = "Continuous"

#: Commands whose dat input has a shape the form can describe: ``dssp`` reads
#: one symbol line per frame and ``dccm_ascii`` one square matrix as triplets.
DAT_SHAPE_COMMANDS: frozenset[str] = frozenset({"dssp", "dccm_ascii"})

#: Placeholder of a y column whose xvg header carries no legend, and the suffix
#: that tells two identically labelled columns apart. ``index + 1`` is the column
#: number DIT users count with (column 0 is x, so column 1 is "Column 1").
MISSING_LABEL = "Column {}"

_XVG_TITLE_RE = re.compile(r"^@\s+title\s+(?P<value>.*)$")
_XVG_AXIS_RE = re.compile(r"^@\s+(?P<axis>xaxis|yaxis)\s+label\s+(?P<value>.*)$")
_XVG_LEGEND_RE = re.compile(r"^@\s+s(?P<series>\d+)\s+legend\s+(?P<value>.*)$")
_AXIS_FIELD: dict[str, str] = {"xaxis": "xlabel", "yaxis": "ylabel"}

_XPM_META_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("title", re.compile(r'^/\*\s*title:\s*"?(?P<value>.*?)"?\s*\*/', re.I)),
    ("xlabel", re.compile(r'^/\*\s*x-label:\s*"?(?P<value>.*?)"?\s*\*/', re.I)),
    ("ylabel", re.compile(r'^/\*\s*y-label:\s*"?(?P<value>.*?)"?\s*\*/', re.I)),
    ("legend", re.compile(r'^/\*\s*legend:\s*"?(?P<value>.*?)"?\s*\*/', re.I)),
    ("type", re.compile(r'^/\*\s*type:\s*"?(?P<value>.*?)"?\s*\*/', re.I)),
)
_XPM_SHAPE_RE = re.compile(r'^"(?P<width>\d+)\s+(?P<height>\d+)')
_NDX_GROUP_RE = re.compile(r"^\[\s*(?P<name>.*?)\s*\]$")


# --------------------------------------------------------------------------- #
# Data classes
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class FileHeader:
    """The metadata one input file contributes to the form.

    ``legends`` is indexed by series, i.e. ``legends[0]`` belongs to column index
    1; a series without a legend keeps the empty string so that the positions
    stay aligned. ``rows`` is the number of data lines read (the matrix height
    for an xpm) and ``column_count`` the fields of the first data line.

    An xpm also carries its matrix shape and its type, which ``xpm_diff`` and
    ``xpm_merge`` compare before the CLI would refuse the run. An ndx carries its
    parsed groups, and an xvg keeps the first and last x value so that
    ``xvg_energy_compute`` can warn when the three time axes differ without
    parsing three whole files again.
    """

    kind: str = ""
    title: str = ""
    xlabel: str = ""
    ylabel: str = ""
    rows: int = 0
    column_count: int = 0
    legends: tuple[str, ...] = ()
    xpm_type: str = ""
    xpm_width: int = 0
    first_x: str = ""
    last_x: str = ""
    ndx_groups: tuple[tuple[str, int], ...] = ()


@dataclass(frozen=True)
class CommandPolicy:
    """The fallback auto-fill policy of one command.

    ``core.CommandSpec`` carries the same fields for the running application; the
    defaults here keep ``inspection_payload`` usable without a spec (the parser
    tests call it that way) and are deliberately the same values, so a test can
    pin the contract either way. The explicit rules of the task always win over
    the spec where they overlap: a command listed in ``NO_AUTO_TITLE_COMMANDS``
    never gets a title, whatever its spec says.
    """

    legend_scope: str = LEGEND_SCOPE_NONE
    legend_suffix: bool = False
    auto_title: bool = False
    auto_xlabel: bool = False
    auto_ylabel: bool = False
    label_mode: str = LABEL_MODE_NONE


#: The per-command fallback table. A command that is absent fills nothing: the
#: conversion and analysis commands without a matching parameter have no label
#: to fill, and staying out of the table is how that is said.
COMMAND_POLICIES: dict[str, CommandPolicy] = {
    "xvg_show": CommandPolicy(
        legend_scope=LEGEND_SCOPE_PER_COLUMN,
        auto_title=True,
        auto_xlabel=True,
        auto_ylabel=True,
        label_mode=LABEL_MODE_FILE,
    ),
    "xvg_compare": CommandPolicy(
        legend_scope=LEGEND_SCOPE_PER_COLUMN,
        legend_suffix=True,
        auto_xlabel=True,
        auto_ylabel=True,
        label_mode=LABEL_MODE_FILE,
    ),
    "xvg_show_distribution": CommandPolicy(
        legend_scope=LEGEND_SCOPE_PER_COLUMN,
        legend_suffix=True,
        label_mode=LABEL_MODE_NONE,
    ),
    "xvg_show_scatter": CommandPolicy(
        legend_scope=LEGEND_SCOPE_PER_FILE,
        auto_title=True,
        auto_xlabel=True,
        auto_ylabel=True,
        label_mode=LABEL_MODE_COLUMNS,
    ),
    "xvg_show_stack": CommandPolicy(
        legend_scope=LEGEND_SCOPE_PER_LAYER,
        label_mode=LABEL_MODE_NONE,
    ),
    "xvg_box_compare": CommandPolicy(
        legend_scope=LEGEND_SCOPE_PER_COLUMN,
        legend_suffix=True,
        auto_xlabel=True,
        auto_ylabel=True,
        label_mode=LABEL_MODE_FILE,
    ),
    "xvg_ave_bar": CommandPolicy(
        legend_scope=LEGEND_SCOPE_PER_GROUP,
        auto_xlabel=True,
        label_mode=LABEL_MODE_FILE,
    ),
    "xvg_combine": CommandPolicy(
        legend_scope=LEGEND_SCOPE_PER_COLUMN,
        auto_xlabel=True,
        label_mode=LABEL_MODE_COLUMNS,
    ),
    "xpm_show": CommandPolicy(
        auto_title=True,
        auto_xlabel=True,
        auto_ylabel=True,
        label_mode=LABEL_MODE_FILE,
    ),
    "xpm2csv": CommandPolicy(
        auto_title=True,
        auto_xlabel=True,
        auto_ylabel=True,
        label_mode=LABEL_MODE_FILE,
    ),
    "xpm2dat": CommandPolicy(
        auto_title=True,
        auto_xlabel=True,
        auto_ylabel=True,
        label_mode=LABEL_MODE_FILE,
    ),
    "xpm_diff": CommandPolicy(
        auto_xlabel=True,
        auto_ylabel=True,
        label_mode=LABEL_MODE_FILE,
    ),
    "xpm_merge": CommandPolicy(
        auto_xlabel=True,
        auto_ylabel=True,
        label_mode=LABEL_MODE_FILE,
    ),
}


# --------------------------------------------------------------------------- #
# Schema lookups
# --------------------------------------------------------------------------- #


def columns_mode(command: str) -> str:
    """Return how one command reads ``-c``: ``series``, ``xy`` or ``none``.

    Args:
        command (str): the DIT command name.

    Returns:
        str: one of the three column modes; ``none`` for an unknown name.
    """
    return COLUMNS_MODE_BY_COMMAND.get(command, DEFAULT_COLUMNS_MODE)


def command_kind(command: str) -> str:
    """Return the input kind a command reads, taken from its name prefix.

    Args:
        command (str): the DIT command name.

    Returns:
        str: one of the ``KIND_BY_SUFFIX`` values.
    """
    prefix = command.split("_", 1)[0]
    return COMMAND_KIND_BY_PREFIX.get(prefix, DEFAULT_COMMAND_KIND)


# --------------------------------------------------------------------------- #
# Header parsers (pure: they read the given lines, never a file)
# --------------------------------------------------------------------------- #


def _parse_xvg(lines: Iterable[str]) -> FileHeader:
    """Read the labels, the legends and the shape of one xvg stream.

    Args:
        lines (Iterable[str]): the decoded lines of the file head.

    Returns:
        FileHeader: the metadata; missing fields stay empty.
    """
    meta: dict[str, str] = {}
    legends: dict[int, str] = {}
    rows, column_count = _xvg_body(lines, meta, legends)
    return FileHeader(
        kind="xvg",
        title=meta.get("title", ""),
        xlabel=meta.get("xlabel", ""),
        ylabel=meta.get("ylabel", ""),
        rows=rows,
        column_count=column_count,
        legends=_legend_tuple(legends),
        first_x=meta.get("first_x", ""),
        last_x=meta.get("last_x", ""),
    )


def _xvg_body(
    lines: Iterable[str], meta: dict[str, str], legends: dict[int, str]
) -> tuple[int, int]:
    """Count data rows and columns while filling the ``@`` header fields.

    Args:
        lines (Iterable[str]): the decoded lines of the file head.
        meta (dict[str, str]): filled with ``title`` / ``xlabel`` / ``ylabel``.
        legends (dict[int, str]): filled with series index -> legend text.

    Returns:
        tuple[int, int]: the data row count and the first data line's field count.
    """
    rows = 0
    column_count = 0
    for line in lines:
        text = line.strip()
        if not text or text.startswith("#") or text.startswith("&"):
            continue
        if text.startswith("@"):
            _xvg_header(text, meta, legends)
            continue
        fields = text.split()
        rows += 1
        column_count = column_count or len(fields)
        meta["last_x"] = fields[0]
        if rows == 1:
            meta["first_x"] = fields[0]
    return rows, column_count


def _xvg_header(
    text: str, meta: dict[str, str], legends: dict[int, str]
) -> None:
    """Record one ``@`` line, ignoring every keyword this form does not use.

    Args:
        text (str): one stripped header line.
        meta (dict[str, str]): the label map to update in place.
        legends (dict[int, str]): the legend map to update in place.
    """
    legend = _XVG_LEGEND_RE.match(text)
    if legend:
        legends[int(legend.group("series"))] = _text(legend.group("value"))
        return
    axis = _XVG_AXIS_RE.match(text)
    if axis:
        meta[_AXIS_FIELD[axis.group("axis")]] = _text(axis.group("value"))
        return
    title = _XVG_TITLE_RE.match(text)
    if title:
        meta["title"] = _text(title.group("value"))


def _parse_xpm(lines: Iterable[str]) -> FileHeader:
    """Read the labels and the matrix shape of one xpm stream.

    Args:
        lines (Iterable[str]): the decoded lines of the file head.

    Returns:
        FileHeader: the metadata; ``rows`` is the matrix height.
    """
    meta: dict[str, str] = {}
    width, height = _xpm_body(lines, meta)
    legend = meta.get("legend", "")
    return FileHeader(
        kind="xpm",
        title=meta.get("title", ""),
        xlabel=meta.get("xlabel", ""),
        ylabel=meta.get("ylabel", ""),
        rows=height,
        legends=(legend,) if legend else (),
        xpm_type=meta.get("type", ""),
        xpm_width=width,
    )


def _xpm_body(lines: Iterable[str], meta: dict[str, str]) -> tuple[int, int]:
    """Fill the ``/* field: "value" */`` metadata and return the matrix shape.

    The dimension line follows the ``static char`` declaration, so reading stops
    there: the pixel rows of a large matrix are never touched.

    Args:
        lines (Iterable[str]): the decoded lines of the file head.
        meta (dict[str, str]): the metadata map to update in place.

    Returns:
        tuple[int, int]: the matrix width and height, both 0 when the shape line
        is missing.
    """
    for line in lines:
        text = line.strip()
        _xpm_header(text, meta)
        shape = _XPM_SHAPE_RE.match(text)
        if shape:
            return int(shape.group("width")), int(shape.group("height"))
    return 0, 0


def _xpm_header(text: str, meta: dict[str, str]) -> None:
    """Record one xpm comment field, ignoring every unknown comment.

    Args:
        text (str): one stripped xpm line.
        meta (dict[str, str]): the metadata map to update in place.
    """
    for field, pattern in _XPM_META_PATTERNS:
        match = pattern.match(text)
        if match:
            meta[field] = _text(match.group("value"))
            return


def _text(raw: str) -> str:
    """Return one header value without the surrounding quotes, when present.

    Args:
        raw (str): the captured right hand side of a header field.

    Returns:
        str: the value without quotes and surrounding whitespace.
    """
    text = raw.strip()
    if len(text) >= 2 and text[0] == '"' and text[-1] == '"':
        return text[1:-1].strip()
    return text


def _legend_tuple(legends: dict[int, str]) -> tuple[str, ...]:
    """Order a legend map by series index, filling each gap with an empty string.

    Args:
        legends (dict[int, str]): series index -> legend text.

    Returns:
        tuple[str, ...]: legends indexed from series 0.
    """
    if not legends:
        return ()
    return tuple(legends.get(index, "") for index in range(max(legends) + 1))


def _parse_ndx(lines: Iterable[str]) -> FileHeader:
    """Read the group names and atom counts of one index file.

    GROMACS writes one group as a bracketed name followed by as many integer
    lines as the group needs. A token that is not an integer cannot be an atom
    index, so it is ignored instead of failing the whole inspection: the web
    layer offers the group list, it does not rebuild the file.

    Args:
        lines (Iterable[str]): the decoded lines of the file.

    Returns:
        FileHeader: ``kind`` ``"ndx"`` and one ``(name, count)`` pair per group.
    """
    groups: list[tuple[str, int]] = []
    name: str | None = None
    count = 0
    for line in lines:
        text = line.strip()
        if not text:
            continue
        group = _NDX_GROUP_RE.match(text)
        if group:
            if name is not None:
                groups.append((name, count))
            name = group.group("name")
            count = 0
            continue
        if name is None:
            continue
        count += sum(1 for token in text.split() if _is_integer(token))
    if name is not None:
        groups.append((name, count))
    return FileHeader(kind="ndx", ndx_groups=tuple(groups))


def _is_integer(token: str) -> bool:
    """Return whether one token is an integer atom index.

    Args:
        token (str): one whitespace separated field of an ndx data line.

    Returns:
        bool: ``True`` for ``"12"`` and ``"-3"``; ``False`` for anything else.
    """
    return token.lstrip("+-").isdigit()


# --------------------------------------------------------------------------- #
# File reading
# --------------------------------------------------------------------------- #

_PARSERS_BY_KIND = {"xvg": _parse_xvg, "xpm": _parse_xpm, "ndx": _parse_ndx}


def _iter_lines(path: str) -> Iterator[str]:
    """Yield a file's lines, stopping at the head limit of an oversized file.

    Args:
        path (str): the absolute path of the file.

    Yields:
        str: decoded lines; undecodable bytes are replaced instead of raising.

    Raises:
        OSError: the file cannot be measured or opened.
    """
    capped = os.path.getsize(path) > BIG_FILE_BYTES
    with open(path, "r", encoding=READ_ENCODING, errors=READ_ERRORS) as stream:
        source = itertools.islice(stream, HEAD_LINE_LIMIT) if capped else stream
        yield from source


def _inspect_file(path: str) -> tuple[FileHeader | None, str]:
    """Parse one file's header, turning every failure into an error message.

    An input kind without a header parser (``gro``, ``dat``) is accepted as-is:
    those files have no columns, so the module must not read them at all and
    cannot fail on a format it does not understand. ``FileHeader.kind`` still
    names the family, so the payload stays truthful.

    Args:
        path (str): the absolute path of the file.

    Returns:
        tuple[FileHeader | None, str]: the header, or ``None`` and the message.
    """
    kind = _kind_of(path)
    if not kind:
        return None, UNSUPPORTED_FILE
    parser = _PARSERS_BY_KIND.get(kind)
    if parser is None:
        return FileHeader(kind=kind), ""
    try:
        return parser(_iter_lines(path)), ""
    except OSError:
        return None, UNREADABLE_FILE


def _kind_of(path: str) -> str:
    """Return the kind of one path, or ``""`` when its suffix is unsupported.

    Args:
        path (str): the absolute path of the file.

    Returns:
        str: one of the ``KIND_BY_SUFFIX`` values, or ``""``.
    """
    return KIND_BY_SUFFIX.get(os.path.splitext(path)[1].lower(), "")


# --------------------------------------------------------------------------- #
# Column selection
# --------------------------------------------------------------------------- #


def _selected_indices(
    command: str, mode: str, header: FileHeader, position: int
) -> tuple[int, ...]:
    """Return the column indices one file ticks by default.

    Args:
        command (str): the DIT command name.
        mode (str): the column mode of the command.
        header (FileHeader): the parsed header of the file.
        position (int): index of the file among the readable ones.

    Returns:
        tuple[int, ...]: the selected column indices, empty when none is ticked.
    """
    if command in TIME_COLUMN_COMMANDS:
        return _combined_indices(header, position)
    available = tuple(range(FIRST_COLUMN_INDEX, header.column_count))
    if not available or mode == NONE_MODE:
        return ()
    if command in STACK_COLUMN_COMMANDS:
        return _stack_indices(header, available)
    if mode == XY_MODE:
        return _scatter_indices(header)
    if command in SHARED_COLUMN_COMMANDS and position:
        return ()
    return available[:1]


def _stack_indices(
    header: FileHeader, available: Sequence[int]
) -> tuple[int, ...]:
    """Return the layers one stack ticks by default.

    A structure file labels its total (``Structure``) and the break between
    chains (``Chain_Separator``) as ordinary series, but stacking either would
    draw a bookkeeping row as a structure type. Every other name is kept, and a
    file without such a name keeps all its columns (the generic fallback).

    Args:
        header (FileHeader): the parsed header of the file.
        available (Sequence[int]): every tickable y column index.

    Returns:
        tuple[int, ...]: the layer indices, never empty when ``available`` is not.
    """
    kept = tuple(
        index
        for index in available
        if _column_label(header, index) not in STACK_EXCLUDED_LABELS
    )
    return kept or tuple(available)


def _scatter_indices(header: FileHeader) -> tuple[int, ...]:
    """Return the two columns one scatter plots by default.

    DIT requires two or three *different* columns per file. A single data column
    can only be paired with its own x axis (``0,1``); a file with more than one
    data column pairs the first two of them (``1,2``) and leaves the optional
    color column for the user. A file that has only an x axis cannot be plotted
    at all and stays unselected.

    Args:
        header (FileHeader): the parsed header of the file.

    Returns:
        tuple[int, ...]: the two distinct default indices, or ``()``.
    """
    if header.column_count < XY_COLUMN_COUNT:
        return ()
    if header.column_count == XY_COLUMN_COUNT:
        return (TIME_COLUMN_INDEX, FIRST_COLUMN_INDEX)
    return tuple(range(FIRST_COLUMN_INDEX, FIRST_COLUMN_INDEX + XY_COLUMN_COUNT))


def _combined_indices(header: FileHeader, position: int) -> tuple[int, ...]:
    """Return the default columns of one ``xvg_combine`` input.

    The command copies the ticked columns into the output, and the first data
    column becomes its x axis, so the first file contributes its time column
    (0) plus the first y column. Every later file contributes the first y column
    only: its time column would be a second x axis, which the output cannot hold.
    A file without any data line has nothing to tick.

    Args:
        header (FileHeader): the parsed header of the file.
        position (int): index of the file among the readable ones.

    Returns:
        tuple[int, ...]: the ticked indices in ascending order.
    """
    if not header.column_count:
        return ()
    y_columns = tuple(range(FIRST_COLUMN_INDEX, header.column_count))[:1]
    if position:
        return y_columns
    return (TIME_COLUMN_INDEX,) + y_columns


def _column_defaults(
    command: str, mode: str, selections: Sequence[tuple[int, ...]]
) -> list[list[str]] | None:
    """Build ``defaults.columns``: one row per group, each holding one token.

    Args:
        command (str): the DIT command name.
        mode (str): the column mode of the command.
        selections (Sequence[tuple[int, ...]]): selected indices per file.

    Returns:
        list[list[str]] | None: the rows, or ``None`` when the command has no
        column selection at all.
    """
    if mode == NONE_MODE:
        return None
    targeted = selections
    if command in SHARED_COLUMN_COMMANDS:
        targeted = targeted[:1]
    return [[_token(selected)] for selected in targeted]


def _token(selected: Sequence[int]) -> str:
    """Render one selection as the comma joined token DIT's ``-c`` expects.

    Args:
        selected (Sequence[int]): the selected column indices.

    Returns:
        str: e.g. ``"1,2"``; the empty string when nothing is selected.
    """
    return COLUMN_SEPARATOR.join(str(index) for index in selected)


def _shared_columns(
    entries: Sequence[tuple[str, FileHeader]],
) -> list[dict[str, Any]]:
    """Build the one column list every file of a shared ``-c`` command feeds.

    The ``-c`` option of ``xvg_ave_bar`` is one list of indices, applied to the
    same columns of every file of every group. An index therefore names one bar
    category across the whole selection, and it is only safe to tick when every
    file carries that index under the same name (ignoring case and spacing).
    A column missing from a file, or named differently there, is reported as
    mixed so the form can disable it instead of drawing mismatched quantities.

    Args:
        entries (Sequence[tuple[str, FileHeader]]): path and header of every
            selected file, in group order.

    Returns:
        list[dict[str, Any]]: one entry per data column index present in at
        least one file, in ascending index order. Each entry carries ``index``,
        ``label`` (the first file's name), ``present_in`` / ``total``, the
        ``consistent`` flag, the per-file ``labels`` and the ``files`` that have
        the column.
    """
    total = len(entries)
    if not total:
        return []
    deepest = max(header.column_count for _path, header in entries)
    columns: list[dict[str, Any]] = []
    for index in range(FIRST_COLUMN_INDEX, deepest):
        labels: dict[str, str] = {}
        files: list[str] = []
        normalised: list[str] = []
        present = 0
        for path, header in entries:
            if index >= header.column_count:
                continue
            present += 1
            label = _column_label(header, index)
            normalised.append(_normalised_label(label))
            name = os.path.basename(path) or path
            if name not in labels:
                labels[name] = label
                files.append(name)
        if not present:
            continue
        first = next(iter(labels.values()), "")
        columns.append(
            {
                "index": index,
                "label": first or f"#{index}",
                "present_in": present,
                "total": total,
                "consistent": len(set(normalised)) <= 1,
                "labels": labels,
                "files": files,
            }
        )
    return columns


def _normalised_label(label: str) -> str:
    """Compare column names ignoring case and surrounding / repeated spaces."""
    return " ".join(label.split()).casefold()


def _shared_column_selection(
    columns: Sequence[Mapping[str, Any]],
) -> tuple[int, ...]:
    """Return the columns a shared command may tick by default.

    Files with identical headers keep the long standing default: the first data
    column of the first file. If the headers disagree, only columns that every
    file has under the same name are safe; when there is no such column the
    answer is empty and the form asks the user instead of guessing.

    Args:
        columns (Sequence[Mapping[str, Any]]): the model from ``_shared_columns``.

    Returns:
        tuple[int, ...]: the default indices, in ascending order.
    """
    if not columns:
        return ()
    uniform = all(
        column["present_in"] == column["total"] and column["consistent"]
        for column in columns
    )
    if uniform:
        return (columns[0]["index"],)
    return tuple(
        column["index"]
        for column in columns
        if column["present_in"] == column["total"] and column["consistent"]
    )


def _shared_column_titles(
    columns: Sequence[Mapping[str, Any]], selected: Sequence[int]
) -> list[str]:
    """Return the ``-al`` labels of a shared selection, only when they are safe.

    ``-al`` names the bar categories, i.e. the selected columns. A label from a
    differing header would name the wrong quantity, so the whole list is left
    empty as soon as one selected column is not shared by every file under the
    same name.

    Args:
        columns (Sequence[Mapping[str, Any]]): the model from ``_shared_columns``.
        selected (Sequence[int]): the selected column indices.

    Returns:
        list[str]: one label per selected index, or ``[]`` when any is unsafe.
    """
    by_index = {column["index"]: column for column in columns}
    titles: list[str] = []
    for index in selected:
        column = by_index.get(index)
        if (
            column is None
            or not column["consistent"]
            or column["present_in"] != column["total"]
        ):
            return []
        titles.append(column["label"])
    return titles


def _column_warnings(
    command: str,
    columns: Sequence[Mapping[str, Any]] | None,
    complete: bool,
) -> list[dict[str, str]]:
    """Return the non blocking warning of disagreeing shared column headers.

    The files can still be drawn, but the same index will mean a different
    quantity in different files. A partial scan cannot prove a disagreement, so
    it says nothing rather than raising a false alarm.

    Args:
        command (str): the DIT command name.
        columns (Sequence[Mapping[str, Any]] | None): the shared column model;
            ``None`` for a command whose ``-c`` is not shared.
        complete (bool): whether every selected file could be inspected.

    Returns:
        list[dict[str, str]]: one ``message`` entry when the headers disagree.
    """
    if command not in SHARED_COLUMN_COMMANDS or columns is None or not complete:
        return []
    mixed = any(
        column["present_in"] != column["total"] or not column["consistent"]
        for column in columns
    )
    return [{"message": COLUMN_HEADER_WARNING}] if mixed else []


def _apply_shared_selection(
    files: Sequence[dict[str, Any]], selected: Sequence[int]
) -> None:
    """Mark the shared default columns in every ``files`` entry.

    The ``files`` array of a shared command describes one file each, but the
    ticked indices are the same for all of them. Keeping that mark in sync with
    ``shared_columns`` lets the browser fall back to ``files[0]`` on an older
    payload without showing a stale default.

    Args:
        files (Sequence[dict[str, Any]]): the response's file entries.
        selected (Sequence[int]): the default column indices of the selection.
    """
    chosen = set(selected)
    for entry in files:
        for column in entry.get("columns", []):
            column["selected"] = column["index"] in chosen


# --------------------------------------------------------------------------- #
# Payload assembly
# --------------------------------------------------------------------------- #


def inspection_payload(
    command: str,
    paths: Sequence[str],
    param_defaults: Mapping[str, str],
    errors: Sequence[Mapping[str, str]] = (),
    spec: Any = None,
    groups: Sequence[Sequence[str]] | None = None,
) -> dict[str, Any]:
    """Build the ``POST /api/inspect`` body of one command and its resolved files.

    The command's own rules decide what is filled: a plotting command never
    inherits the first file's title when its CLI derives one (distribution,
    stack, comparison), a scatter names its selected columns, an average bar
    names its file groups, and a conversion command takes the xpm header. The
    declared parameters still decide *which* members may appear in ``defaults``:
    a value with no matching field is dropped instead of leaking into the form.

    Args:
        command (str): the DIT command name, already checked by the route.
        paths (Sequence[str]): the resolved absolute file paths, in order. For
            ``xvg_ave_bar`` the route flattens every group into this list, so
            the shared column list sees every file the run will read.
        param_defaults (Mapping[str, str]): every declared parameter name mapped
            to its stringified argparse default; ``""`` means "no default".
        errors (Sequence[Mapping[str, str]]): failures of path resolution, which
            the route collected before this call.
        spec (Any): the ``core.CommandSpec`` of the command, or ``None`` when the
            caller has none. Its ``legend_scope`` / ``legend_suffix`` /
            ``auto_*`` / ``label_mode`` fields override the fallback table.
        groups (Sequence[Sequence[str]] | None): for ``xvg_ave_bar``, every input
            row resolved to its files, so the legend list can name each group
            and a direct caller that passed only one file can still cover them.
            ``None`` for every other command.

    Returns:
        dict[str, Any]: ``kind``, ``columns_mode``, ``files``, ``defaults`` and
        ``errors``, plus ``shared_columns`` for a shared ``-c`` command, and
        ``ndx_groups`` / ``dat_shape`` / ``warnings`` when the inspected files
        provide them.
    """
    mode = columns_mode(command)
    policy = _command_policy(command, spec)
    headers, selections, files, failures, readable_paths = _inspect_all(
        paths, command, mode, errors
    )
    entries, entries_complete = _column_entries(
        command, headers, readable_paths, groups, failures
    )
    shared_columns = (
        _shared_columns(entries) if command in SHARED_COLUMN_COMMANDS else None
    )
    shared_selection = (
        _shared_column_selection(shared_columns)
        if shared_columns is not None and entries_complete
        else ()
    )
    label_headers = [header for _path, header in entries]
    incompatible = _validate_command(command, headers, readable_paths, failures)
    metadata = (
        {}
        if incompatible
        else _metadata(
            command,
            policy,
            headers,
            readable_paths,
            selections,
            param_defaults,
            label_headers if entries_complete else [],
            groups,
            shared_columns=shared_columns,
            shared_selection=shared_selection,
        )
    )
    columns = _column_defaults(command, mode, selections)
    if shared_columns is not None:
        columns = [[_token(shared_selection)]] if shared_selection else []
        _apply_shared_selection(files, shared_selection)
    defaults = _defaults_payload(command, param_defaults, metadata, columns)
    has_ndx = any(header.kind == "ndx" for header in headers)
    ndx_groups = _ndx_groups(headers) if has_ndx else None
    dat_shape = _dat_shape(command, readable_paths, failures)
    warnings = _energy_warnings(command, headers, readable_paths)
    warnings.extend(_column_warnings(command, shared_columns, entries_complete))
    return _body(
        command,
        mode,
        files,
        defaults,
        failures,
        ndx_groups=ndx_groups,
        dat_shape=dat_shape,
        warnings=warnings,
        shared_columns=shared_columns,
    )


def _command_policy(command: str, spec: Any) -> CommandPolicy:
    """Resolve the auto-fill policy of one command.

    A spec wins over the fallback table, because the same values drive the page
    on the server. The explicit rules of the task are applied last, so a stale
    spec can never make the form show a title the CLI is about to replace.

    Args:
        command (str): the DIT command name.
        spec (Any): the command spec, or ``None``.

    Returns:
        CommandPolicy: the resolved policy.
    """
    policy = COMMAND_POLICIES.get(command, CommandPolicy())
    if spec is not None:
        scope = getattr(spec, "legend_scope", "")
        if scope in LEGEND_SCOPES:
            policy = replace(policy, legend_scope=scope)
        for field in ("legend_suffix", "auto_title", "auto_xlabel", "auto_ylabel"):
            value = getattr(spec, field, None)
            if isinstance(value, bool):
                policy = replace(policy, **{field: value})
        label_mode = getattr(spec, "label_mode", "")
        if label_mode in LABEL_MODES:
            policy = replace(policy, label_mode=label_mode)
    if command in NO_AUTO_TITLE_COMMANDS:
        policy = replace(policy, auto_title=False)
    if command in NO_AUTO_XLABEL_COMMANDS:
        policy = replace(policy, auto_xlabel=False)
    if command in NO_AUTO_YLABEL_COMMANDS:
        policy = replace(policy, auto_ylabel=False)
    return policy


# --------------------------------------------------------------------------- #
# Command specific inspection
# --------------------------------------------------------------------------- #

RAMA_COLUMN_MESSAGE = (
    "xvg_rama needs exactly 3 columns (Phi, Psi, residue name): "
    "{name} has {count} column(s)"
)
RAMA_LABEL_MESSAGE = (
    'xvg_rama needs the first two column titles to be "Phi" and "Psi": '
    '{name} has "{first}" and "{second}"'
)
XPM_CONTINUOUS_MESSAGE = (
    "xpm_diff only supports two Continuous xpm files: {first} is {first_type}, "
    "{second} is {second_type}"
)
XPM_TYPE_MESSAGE = (
    "xpm_merge needs two xpm files of the same type: {first} is {first_type}, "
    "{second} is {second_type}"
)
XPM_SHAPE_MESSAGE = (
    "{command} needs two xpm files of the same shape: {first} is "
    "{first_width}x{first_height}, {second} is {second_width}x{second_height}"
)
ENERGY_FILES_MESSAGE = (
    "xvg_energy_compute needs three xvg files (prolig, pro, lig): {count} "
    "readable file(s) given"
)
ENERGY_HEADER_MESSAGE = (
    "xvg_energy_compute needs the same five column titles in all three files: "
    "Time, LJ(SR), Disper.corr., Coulomb(SR), Coul.recip."
)
ENERGY_ROWS_MESSAGE = (
    "xvg_energy_compute needs the same number of rows in all three files"
)
ENERGY_TIME_MESSAGE = (
    "xvg_energy_compute needs the same time axis in all three files"
)


def _column_entries(
    command: str,
    headers: Sequence[FileHeader],
    paths: Sequence[str],
    groups: Sequence[Sequence[str]] | None,
    failures: list[dict[str, str]],
) -> tuple[list[tuple[str, FileHeader]], bool]:
    """Return the ordered ``(path, header)`` pairs the shared checks read.

    For a normal command this is just the inspected files. ``xvg_ave_bar`` is
    the only command whose ``-c`` list is shared by every file of every group,
    so the labels and the shared column model must see all of them. The route
    already resolves every group; a direct caller may still hand in only the
    first file, so the remaining group files are read here, within the same
    request cap.

    Args:
        command (str): the DIT command name.
        headers (Sequence[FileHeader]): the headers already parsed from ``paths``.
        paths (Sequence[str]): the paths those headers belong to, in order.
        groups (Sequence[Sequence[str]] | None): grouped rows, for ``xvg_ave_bar``.
        failures (list[dict[str, str]]): error list to extend in place.

    Returns:
        tuple[list[tuple[str, FileHeader]], bool]: every file header the shared
        checks may use, in group order, and whether all of them could be read.
        A capped or unreadable scan returns ``False`` so that no shared default
        is filled from a partial comparison.
    """
    known = dict(zip(paths, headers))
    if command not in SHARED_COLUMN_COMMANDS or not groups:
        return list(zip(paths, headers)), True
    attempted = set(paths)
    budget = MAX_INSPECT_FILES
    entries: list[tuple[str, FileHeader]] = []
    complete = True
    for group in groups:
        for path in group:
            header = known.get(path)
            if header is not None:
                entries.append((path, header))
                continue
            if path in attempted or not path:
                complete = False
                continue
            if budget <= 0:
                complete = False
                break
            header, message = _inspect_file(path)
            budget -= 1
            attempted.add(path)
            if header is None:
                failures.append({"path": path, "message": message})
                complete = False
                continue
            known[path] = header
            entries.append((path, header))
        if not complete:
            break
    return entries, complete


def _validate_command(
    command: str,
    headers: Sequence[FileHeader],
    paths: Sequence[str],
    failures: list[dict[str, str]],
) -> bool:
    """Check the command specific constraints no single header can report.

    A failed check is appended to ``failures`` and returns ``True``: the labels
    derived from the files would describe a run the CLI is about to refuse, so
    the payload must not offer them as defaults.

    Args:
        command (str): the DIT command name.
        headers (Sequence[FileHeader]): the parsed headers, in file order.
        paths (Sequence[str]): the paths those headers belong to, in order.
        failures (list[dict[str, str]]): error list to extend in place.

    Returns:
        bool: ``True`` when the command cannot run with this selection.
    """
    if command == "xvg_rama":
        return _validate_rama(headers, paths, failures)
    if command in XPM_PAIR_COMMANDS:
        return _validate_xpm_pair(command, headers, paths, failures)
    return False


def _validate_rama(
    headers: Sequence[FileHeader],
    paths: Sequence[str],
    failures: list[dict[str, str]],
) -> bool:
    """Check that the first rama input is a three column Phi/Psi file.

    The CLI reads only the first file of the selection and refuses anything but
    ``gmx rama`` output: exactly three columns whose first two titles are
    ``Phi`` and ``Psi``. A tolerant web reader must not pre-fill a figure the
    command will not draw, so the mismatch is reported as an error.

    Args:
        headers (Sequence[FileHeader]): the parsed headers, in file order.
        paths (Sequence[str]): the paths those headers belong to, in order.
        failures (list[dict[str, str]]): error list to extend in place.

    Returns:
        bool: ``True`` when the file cannot be drawn by ``xvg_rama``.
    """
    if not headers or headers[0].kind != "xvg":
        return False
    header, path = headers[0], paths[0]
    name = os.path.basename(path)
    if header.column_count != 3:
        failures.append(
            {
                "path": path,
                "message": RAMA_COLUMN_MESSAGE.format(
                    name=name, count=header.column_count
                ),
            }
        )
        return True
    heads = _data_heads(header)
    first = heads[0] if heads else ""
    second = heads[1] if len(heads) > 1 else ""
    if first != "Phi" or second != "Psi":
        failures.append(
            {
                "path": path,
                "message": RAMA_LABEL_MESSAGE.format(
                    name=name, first=first, second=second
                ),
            }
        )
        return True
    return False


def _validate_xpm_pair(
    command: str,
    headers: Sequence[FileHeader],
    paths: Sequence[str],
    failures: list[dict[str, str]],
) -> bool:
    """Check that two xpm inputs have the type and shape the command needs.

    ``xpm_diff`` subtracts the value matrices, which exists only for Continuous
    files of the same shape. ``xpm_merge`` also works for Discrete matrices, but
    both inputs must share a type and therefore a shape. The CLI uses the first
    two files; a shorter selection is left alone here so that adding the second
    file does not flash an error before the user can choose it.

    Args:
        command (str): ``xpm_diff`` or ``xpm_merge``.
        headers (Sequence[FileHeader]): the parsed headers, in file order.
        paths (Sequence[str]): the paths those headers belong to, in order.
        failures (list[dict[str, str]]): error list to extend in place.

    Returns:
        bool: ``True`` when the pair cannot be combined.
    """
    if len(headers) < XPM_PAIR_COUNT:
        return False
    first, second = headers[0], headers[1]
    first_name = os.path.basename(paths[0])
    second_name = os.path.basename(paths[1])
    if command == "xpm_diff":
        if (
            first.xpm_type != CONTINUOUS_XPM_TYPE
            or second.xpm_type != CONTINUOUS_XPM_TYPE
        ):
            failures.append(
                {
                    "path": paths[1],
                    "message": XPM_CONTINUOUS_MESSAGE.format(
                        first=first_name,
                        first_type=first.xpm_type or "unknown",
                        second=second_name,
                        second_type=second.xpm_type or "unknown",
                    ),
                }
            )
            return True
        if not _same_xpm_shape(first, second):
            failures.append(
                {
                    "path": paths[1],
                    "message": XPM_SHAPE_MESSAGE.format(
                        command=command,
                        first=first_name,
                        first_width=first.xpm_width,
                        first_height=first.rows,
                        second=second_name,
                        second_width=second.xpm_width,
                        second_height=second.rows,
                    ),
                }
            )
            return True
        return False
    failed = False
    if first.xpm_type != second.xpm_type:
        failures.append(
            {
                "path": paths[1],
                "message": XPM_TYPE_MESSAGE.format(
                    first=first_name,
                    first_type=first.xpm_type or "unknown",
                    second=second_name,
                    second_type=second.xpm_type or "unknown",
                ),
            }
        )
        failed = True
    if not _same_xpm_shape(first, second):
        failures.append(
            {
                "path": paths[1],
                "message": XPM_SHAPE_MESSAGE.format(
                    command=command,
                    first=first_name,
                    first_width=first.xpm_width,
                    first_height=first.rows,
                    second=second_name,
                    second_width=second.xpm_width,
                    second_height=second.rows,
                ),
            }
        )
        failed = True
    return failed


def _same_xpm_shape(first: FileHeader, second: FileHeader) -> bool:
    """Return whether two xpm headers describe matrices of one shape.

    Args:
        first (FileHeader): the first xpm header.
        second (FileHeader): the second xpm header.

    Returns:
        bool: ``True`` when width and height match.
    """
    return (first.xpm_width, first.rows) == (second.xpm_width, second.rows)


def _ndx_groups(headers: Sequence[FileHeader]) -> list[dict[str, Any]]:
    """Flatten every parsed index group into the response's ``ndx_groups``.

    Ids are renumbered across the whole selection, so two index files never
    report the same id twice. The form reads one flat list; the group's file is
    already named by the inspected ``files`` entry next to it.

    Args:
        headers (Sequence[FileHeader]): the parsed headers, in file order.

    Returns:
        list[dict[str, Any]]: ``id``, ``name`` and ``count`` per group.
    """
    groups: list[dict[str, Any]] = []
    for header in headers:
        for name, count in header.ndx_groups:
            groups.append({"id": len(groups), "name": name, "count": count})
    return groups


def _dat_shape(
    command: str, paths: Sequence[str], failures: list[dict[str, str]]
) -> dict[str, int]:
    """Return the matrix shape of the dat file a command reads, when it has one.

    ``dssp`` reads one line per frame whose length is the residue count;
    ``dccm_ascii`` reads a square matrix dumped as three numbers per row, so the
    side is ``sqrt(rows / 3)``. No other command declares a shape, and a ``dat``
    format is otherwise opaque to the web layer.

    Args:
        command (str): the DIT command name.
        paths (Sequence[str]): the readable paths, in file order.
        failures (list[dict[str, str]]): error list to extend in place.

    Returns:
        dict[str, int]: the shape members, empty when there is nothing to report.
    """
    if command not in DAT_SHAPE_COMMANDS:
        return {}
    path = next((item for item in paths if _kind_of(item) == "dat"), "")
    if not path:
        return {}
    try:
        return _read_dat_shape(command, path)
    except OSError:
        failures.append({"path": path, "message": UNREADABLE_FILE})
        return {}


def _read_dat_shape(command: str, path: str) -> dict[str, int]:
    """Read one dat file and return its shape.

    Args:
        command (str): the DIT command name.
        path (str): the absolute path of the dat file.

    Returns:
        dict[str, int]: ``frames`` / ``residues`` for ``dssp``, ``rows`` /
        ``residues`` for ``dccm_ascii``; empty when the file has no data line or
        is too large to count honestly inside one request.
    """
    if os.path.getsize(path) > BIG_FILE_BYTES:
        # ``_iter_lines`` would stop at the head limit, and a shape counted from
        # that prefix would be a lie about the whole matrix. Reporting nothing
        # is the honest choice for an overgrown file.
        return {}
    rows = 0
    residues = 0
    for line in _iter_lines(path):
        text = line.strip()
        if not text:
            continue
        rows += 1
        if command == "dssp" and not residues:
            residues = len(text)
    if not rows:
        return {}
    if command == "dssp":
        return {"frames": rows, "residues": residues}
    return {"rows": rows, "residues": int(round((rows / 3) ** 0.5))}


def _energy_warnings(
    command: str,
    headers: Sequence[FileHeader],
    paths: Sequence[str],
) -> list[dict[str, str]]:
    """Return the non blocking consistency warnings of ``xvg_energy_compute``.

    The command subtracts three energy columns row by row, so the CLI refuses
    files whose headers, row counts or time axes differ. Inspecting happens while
    the user is still adding files, so the mismatches are reported as warnings
    that do not stop the form instead of as errors that block it.

    Args:
        command (str): the DIT command name.
        headers (Sequence[FileHeader]): the parsed headers, in file order.
        paths (Sequence[str]): the paths those headers belong to, in order.

    Returns:
        list[dict[str, str]]: one ``path`` / ``message`` entry per mismatch.
    """
    if command != "xvg_energy_compute":
        return []
    if len(headers) < 3:
        return [
            {
                "path": paths[0] if paths else "",
                "message": ENERGY_FILES_MESSAGE.format(count=len(headers)),
            }
        ]
    selected = headers[:3]
    first_path = paths[0]
    warnings: list[dict[str, str]] = []
    if len({tuple(_data_heads(header)) for header in selected}) != 1:
        warnings.append({"path": first_path, "message": ENERGY_HEADER_MESSAGE})
    elif len(_data_heads(selected[0])) != 5:
        warnings.append({"path": first_path, "message": ENERGY_HEADER_MESSAGE})
    if len({header.rows for header in selected}) != 1:
        warnings.append({"path": first_path, "message": ENERGY_ROWS_MESSAGE})
    elif len({_x_value(header.first_x) for header in selected}) != 1 or len(
        {_x_value(header.last_x) for header in selected}
    ) != 1:
        warnings.append({"path": first_path, "message": ENERGY_TIME_MESSAGE})
    return warnings


def _data_heads(header: FileHeader) -> list[str]:
    """Reproduce the column titles the CLI derives from one xvg header.

    The parity matters for ``xvg_energy_compute``: its check compares the head
    lists the CLI builds, including the y axis label the parser appends to every
    legend when it can pair one label with the whole y axis (``(kJ/mol)`` in a
    GROMACS energy file). Reimplementing the same rule here keeps a warning from
    being raised (or missed) for a reason the run would not agree with.

    Args:
        header (FileHeader): the parsed xvg header.

    Returns:
        list[str]: ``[xlabel]`` followed by the legends, or by the ylabel when
        the file carries no legend at all.
    """
    heads = [header.xlabel]
    if not header.legends:
        if header.column_count > 1:
            heads.append(header.ylabel)
        return heads
    labels = list(header.legends)
    if header.column_count > len(labels):
        items = [item.strip() for item in header.ylabel.split(",")]
        if len(items) == len(labels):
            labels = [f"{label} {item}" for label, item in zip(labels, items)]
        elif (
            len(items) == 1
            and items[0]
            and items[0][0] == "("
            and items[0][-1] == ")"
        ):
            labels = [f"{label} {items[0]}" for label in labels]
    heads.extend(labels)
    return heads


def _x_value(text: str) -> Any:
    """Return one x value as a float when it is numeric, else as its text.

    Args:
        text (str): the first field of a data line.

    Returns:
        Any: the comparable value; the raw text when it cannot be parsed.
    """
    try:
        return float(text)
    except (TypeError, ValueError):
        return text


def _inspect_all(
    paths: Sequence[str],
    command: str,
    mode: str,
    errors: Sequence[Mapping[str, str]],
) -> tuple[
    list[FileHeader],
    list[tuple[int, ...]],
    list[dict[str, Any]],
    list[dict[str, str]],
    list[str],
]:
    """Inspect the first files of one request, skipping the unreadable ones.

    Args:
        paths (Sequence[str]): the resolved absolute file paths, in order.
        command (str): the DIT command name.
        mode (str): the column mode of the command.
        errors (Sequence[Mapping[str, str]]): failures collected by the route.

    Returns:
        tuple[list[FileHeader], list[tuple[int, ...]], list[dict[str, Any]],
        list[dict[str, str]], list[str]]: headers, selections, file entries,
        errors and the paths of the readable files, in file order.
    """
    headers: list[FileHeader] = []
    selections: list[tuple[int, ...]] = []
    files: list[dict[str, Any]] = []
    readable_paths: list[str] = []
    failures = [dict(error) for error in errors]
    include_x = command in TIME_COLUMN_COMMANDS
    for path in list(paths)[:MAX_INSPECT_FILES]:
        header, message = _inspect_file(path)
        if header is None:
            failures.append({"path": path, "message": message})
            continue
        selected = _selected_indices(command, mode, header, len(headers))
        headers.append(header)
        selections.append(selected)
        readable_paths.append(path)
        files.append(_file_payload(path, header, selected, mode, include_x))
    return headers, selections, files, failures, readable_paths


def _file_payload(
    path: str,
    header: FileHeader,
    selected: tuple[int, ...],
    mode: str = "series",
    include_x: bool = False,
) -> dict[str, Any]:
    """Build one entry of the ``files`` array.

    Args:
        path (str): the absolute path of the file.
        header (FileHeader): the parsed header of the file.
        selected (tuple[int, ...]): the y column indices ticked by default.
        mode (str): the column mode of the command.
        include_x (bool): offer column 0 (the x axis) as a tickable column.

    Returns:
        dict[str, Any]: the file entry, with its tickable y columns.
    """
    return {
        "path": path,
        "name": os.path.basename(path),
        "title": header.title,
        "xlabel": header.xlabel,
        "ylabel": header.ylabel,
        "rows": header.rows,
        "columns": _columns_payload(header, selected, mode, include_x),
    }


def _columns_payload(
    header: FileHeader,
    selected: tuple[int, ...],
    mode: str = "series",
    include_x: bool = False,
) -> list[dict[str, Any]]:
    """Build the tickable columns of one file, in column order.

    Args:
        header (FileHeader): the parsed header of the file.
        selected (tuple[int, ...]): the column indices ticked by default.
        mode (str): the column mode of the command.
        include_x (bool): offer column 0 (the x axis) as a tickable column.

    Returns:
        list[dict[str, Any]]: ``index`` (0-based, x is 0), ``label`` and
        ``selected`` entries; empty when the file has no column to offer.
    """
    first = 0 if mode == "xy" or include_x else FIRST_COLUMN_INDEX
    indices = range(first, header.column_count)
    labels = _unique_labels([_column_label(header, index) for index in indices])
    return [
        {"index": index, "label": labels[index - first], "selected": index in selected}
        for index in indices
    ]


def _column_label(header: FileHeader, index: int) -> str:
    """Return the label a user reads for one y column.

    The legend is what the file calls the column, but xvg legends carry DIT's
    mathtext escapes (``Rg\\sX\\N`` means Rg with X as a subscript), which read
    as noise inside a checkbox. ``_plain_legend`` flattens them instead of
    handing the raw markup to the browser.

    A file without legends still describes itself through the y axis label, and
    a single data column is exactly the quantity named there, so that label is
    reused before falling back to a bare column number.

    Args:
        header (FileHeader): the parsed header of the file.
        index (int): the 0-based column index (x is 0).

    Returns:
        str: the legend, the y axis label, or ``Column <index + 1>``.
    """
    if index == 0:
        # The scatter form may pick the x column itself, and the file already
        # names it in the x axis label.
        return header.xlabel.strip() or "Column 0"
    position = index - FIRST_COLUMN_INDEX
    legend = header.legends[position].strip() if position < len(header.legends) else ""
    if legend:
        return _plain_legend(legend)
    ylabel = header.ylabel.strip()
    if ylabel and index == FIRST_COLUMN_INDEX:
        return ylabel
    return MISSING_LABEL.format(index + 1)


def _plain_legend(text: str) -> str:
    """Flatten one xvg legend's mathtext escapes into plain readable text.

    ``Rg\\sX\\N`` becomes ``Rg_X``: the subscript mark keeps its meaning as an
    underscore, the superscript one becomes ``^``, and the "normal" mark simply
    disappears. Braces around a single character are dropped with it.
    """
    value = text.strip().replace("\\N", "")
    value = value.replace("\\s", "_").replace("\\S", "^")
    value = value.replace("{", "").replace("}", "")
    value = value.replace("\\\\", "\\")
    return " ".join(value.split())


def _unique_labels(labels: Sequence[str]) -> list[str]:
    """Make repeated labels unique by appending ``(2)``, ``(3)`` and so on.

    Args:
        labels (Sequence[str]): the labels in column order.

    Returns:
        list[str]: the same order, with a numeric suffix on every repeat.
    """
    seen: dict[str, int] = {}
    unique: list[str] = []
    for label in labels:
        count = seen.get(label, 0) + 1
        seen[label] = count
        unique.append(label if count == 1 else f"{label} ({count})")
    return unique


def _legends(
    command: str,
    policy: CommandPolicy,
    headers: Sequence[FileHeader],
    paths: Sequence[str],
    selections: Sequence[tuple[int, ...]],
    groups: Sequence[Sequence[str]] | None = None,
) -> list[str]:
    """Return the labels of the selected columns, in the order ``-l`` takes them.

    The scope of ``-l`` differs per command and is what ``CommandPolicy``
    carries: one label per drawn column (compare, distribution, box and
    ``xvg_show``), one per stack layer, one per file (scatter), one per input
    group (ave bar), or none at all. A command whose form has no ``legends``
    field keeps no legend even when a scope is computed, because ``_metadata``
    drops every value whose name is not declared.

    ``xvg_combine`` copies the ticked columns into a new xvg file. Its first file
    also ticks column 0, the time column that becomes the new x axis, and DIT
    expects one legend per *data* column, i.e. one less than the ticked columns.
    That time column therefore contributes no legend.

    Args:
        command (str): the DIT command name.
        policy (CommandPolicy): the resolved auto-fill policy.
        headers (Sequence[FileHeader]): the parsed headers, in file order.
        paths (Sequence[str]): the absolute paths of the readable files, in the
            same order as ``headers``.
        selections (Sequence[tuple[int, ...]]): selected indices per file.
        groups (Sequence[Sequence[str]] | None): grouped rows, for ``xvg_ave_bar``.

    Returns:
        list[str]: the default legends; empty when the command has none.
    """
    if not headers or policy.legend_scope == LEGEND_SCOPE_NONE:
        return []
    if policy.legend_scope == LEGEND_SCOPE_PER_FILE:
        if command == "xvg_show_scatter":
            return _scatter_legends(paths)
        return [_file_legend(path) for path in paths]
    if policy.legend_scope == LEGEND_SCOPE_PER_GROUP:
        return _group_legends(groups, paths)
    if policy.legend_scope == LEGEND_SCOPE_PER_LAYER:
        return _layer_legends(headers, selections)
    return _column_legends(command, policy, headers, paths, selections)


def _column_legends(
    command: str,
    policy: CommandPolicy,
    headers: Sequence[FileHeader],
    paths: Sequence[str],
    selections: Sequence[tuple[int, ...]],
) -> list[str]:
    """Build the per-column legend list of one command.

    Args:
        command (str): the DIT command name.
        policy (CommandPolicy): the resolved auto-fill policy.
        headers (Sequence[FileHeader]): the parsed headers, in file order.
        paths (Sequence[str]): the absolute paths of the readable files.
        selections (Sequence[tuple[int, ...]]): selected indices per file.

    Returns:
        list[str]: one label per selected column, suffixed when the CLI does.
    """
    if command == "xvg_show":
        header, path = headers[0], paths[0]
        labels = [
            _column_label(header, index)
            for index in range(FIRST_COLUMN_INDEX, header.column_count)
        ]
        if policy.legend_suffix:
            labels = [_with_suffix(label, path) for label in labels]
        return labels
    pairs = list(zip(headers, selections, paths))
    if command in SHARED_COLUMN_COMMANDS:
        pairs = pairs[:1]
    drop_time = command in TIME_COLUMN_COMMANDS
    legends: list[str] = []
    for position, (header, selected, path) in enumerate(pairs):
        for index in selected:
            if drop_time and position == 0 and index == TIME_COLUMN_INDEX:
                continue
            label = _column_label(header, index)
            legends.append(_with_suffix(label, path) if policy.legend_suffix else label)
    return legends


def _layer_legends(
    headers: Sequence[FileHeader], selections: Sequence[tuple[int, ...]]
) -> list[str]:
    """Build the legend list of one stack figure.

    A stack reverses the ticked columns and the supplied legends together, so
    the default list is in column order; the first readable file describes the
    layers, because one flat ``-l`` list cannot describe figures with different
    layer counts anyway.

    Args:
        headers (Sequence[FileHeader]): the parsed headers, in file order.
        selections (Sequence[tuple[int, ...]]): selected indices per file.

    Returns:
        list[str]: one label per selected layer.
    """
    if not selections:
        return []
    return [_column_label(headers[0], index) for index in selections[0]]


def _scatter_legends(paths: Sequence[str]) -> list[str]:
    """Build the one-legend-per-file list of a scatter plot.

    DIT's own default is the path as written on the command line. The web layer
    passes absolute paths, so the basename without its suffix is the readable
    part. Two files can share a basename in different directories; the parent
    directory name is then prepended so the legend still tells them apart.

    Args:
        paths (Sequence[str]): the absolute paths of the readable files.

    Returns:
        list[str]: one unique legend per file, in file order.
    """
    stems = [_file_legend(path) for path in paths]
    repeated = Counter(stems)
    labels = []
    for path, stem in zip(paths, stems):
        if repeated[stem] > 1:
            parent = os.path.basename(os.path.dirname(path)) or "root"
            labels.append(f"{parent}/{stem}")
        else:
            labels.append(stem)
    return _unique_labels(labels)


def _group_legends(
    groups: Sequence[Sequence[str]] | None, paths: Sequence[str]
) -> list[str]:
    """Build the one-legend-per-group list of ``xvg_ave_bar``.

    Each group is one bar, so its label is the basename of its first file; an
    empty group falls back to ``Group N``. Without the grouped rows (a direct
    caller that only passed the inspected files) the single known file still
    supplies a truthful first legend.

    Args:
        groups (Sequence[Sequence[str]] | None): every resolved input row.
        paths (Sequence[str]): the inspected absolute paths, in file order.

    Returns:
        list[str]: one label per input group.
    """
    if groups:
        labels = []
        for position, group in enumerate(groups):
            first = group[0] if group else ""
            labels.append(os.path.basename(first) if first else f"Group {position + 1}")
        return labels
    return [os.path.basename(paths[0])] if paths else []


def _with_suffix(label: str, path: str) -> str:
    """Append the ``" - <basename>"`` suffix the CLI uses for one file.

    Args:
        label (str): the column label.
        path (str): the absolute path of its file.

    Returns:
        str: the legend the CLI would derive from its default.
    """
    return f"{label} - {os.path.basename(path)}"


def _file_legend(path: str) -> str:
    """Return the legend a scatter shows for one file.

    DIT's own default is ``xvg.xvgfile``, the path exactly as written on the
    command line. The web layer passes absolute paths, so the file name is the
    readable part of that default; the suffix is dropped because a legend names
    the data, not the container.

    Args:
        path (str): the absolute path of one input file.

    Returns:
        str: the basename without its suffix.
    """
    name = os.path.basename(path)
    stem, _suffix = os.path.splitext(name)
    return stem or name


def _metadata(
    command: str,
    policy: CommandPolicy,
    headers: Sequence[FileHeader],
    paths: Sequence[str],
    selections: Sequence[tuple[int, ...]],
    declared: Mapping[str, str],
    label_headers: Sequence[FileHeader] | None = None,
    groups: Sequence[Sequence[str]] | None = None,
    shared_columns: Sequence[Mapping[str, Any]] | None = None,
    shared_selection: Sequence[int] | None = None,
) -> dict[str, Any]:
    """Collect the file derived defaults the command actually declares.

    Args:
        command (str): the DIT command name.
        policy (CommandPolicy): the resolved auto-fill policy.
        headers (Sequence[FileHeader]): the parsed headers, in file order.
        paths (Sequence[str]): the absolute paths of the readable files, in the
            same order as ``headers``.
        selections (Sequence[tuple[int, ...]]): selected indices per file.
        declared (Mapping[str, str]): every declared parameter name.
        label_headers (Sequence[FileHeader] | None): the headers to compare for
            a shared label; ``headers`` when not given.
        groups (Sequence[Sequence[str]] | None): grouped rows, for ``xvg_ave_bar``.
        shared_columns (Sequence[Mapping[str, Any]] | None): the unified column
            model of a shared ``-c`` command, or ``None``.
        shared_selection (Sequence[int] | None): the selected indices of that
            model, or ``None``.

    Returns:
        dict[str, Any]: non-empty members whose name the command declares.
    """
    if not headers:
        return {}
    shared = list(label_headers) if label_headers is not None else list(headers)
    found = _auto_labels(command, policy, headers, shared, selections)
    legends = _legends(command, policy, headers, paths, selections, groups)
    if legends:
        found["legends"] = legends
    if command == "xvg_ave_bar" and shared_columns is not None:
        titles = _shared_column_titles(shared_columns, shared_selection or ())
        if titles:
            found["additional_list"] = titles
    return {
        key: value
        for key, value in found.items()
        if key in declared and _filled(value)
    }


def _auto_labels(
    command: str,
    policy: CommandPolicy,
    headers: Sequence[FileHeader],
    label_headers: Sequence[FileHeader],
    selections: Sequence[tuple[int, ...]],
) -> dict[str, str]:
    """Derive the title and axis labels the command lets the files fill.

    Args:
        command (str): the DIT command name.
        policy (CommandPolicy): the resolved auto-fill policy.
        headers (Sequence[FileHeader]): the parsed headers of the inspected files.
        label_headers (Sequence[FileHeader]): the headers a shared label compares.
        selections (Sequence[tuple[int, ...]]): selected indices per file.

    Returns:
        dict[str, str]: the non-empty ``title`` / ``xlabel`` / ``ylabel`` /
        ``zlabel`` members the policy allows.
    """
    if policy.label_mode == LABEL_MODE_NONE or not headers:
        return {}
    found: dict[str, str] = {}
    if policy.auto_title:
        title = _shared_label(headers, "title")
        if title:
            found["title"] = title
    if policy.auto_xlabel:
        xlabel = _xlabel(command, policy, headers, label_headers, selections)
        if xlabel:
            found["xlabel"] = xlabel
    if policy.auto_ylabel:
        ylabel = _ylabel(command, headers, label_headers, selections)
        if ylabel:
            found["ylabel"] = ylabel
    zlabel = _zlabel(command, headers, selections)
    if zlabel:
        found["zlabel"] = zlabel
    return found


def _xlabel(
    command: str,
    policy: CommandPolicy,
    headers: Sequence[FileHeader],
    label_headers: Sequence[FileHeader],
    selections: Sequence[tuple[int, ...]],
) -> str:
    """Return the x label one command lets its input fill.

    Args:
        command (str): the DIT command name.
        policy (CommandPolicy): the resolved auto-fill policy.
        headers (Sequence[FileHeader]): the parsed headers of the inspected files.
        label_headers (Sequence[FileHeader]): the headers a shared label compares.
        selections (Sequence[tuple[int, ...]]): selected indices per file.

    Returns:
        str: the label, or ``""`` when the files disagree or the command derives
        its own.
    """
    if policy.label_mode == LABEL_MODE_COLUMNS:
        return _selected_label(headers[0], selections[0], 0)
    if command in XPM_FIRST_HEADER_LABEL_COMMANDS:
        return headers[0].xlabel
    return _shared_label(label_headers, "xlabel")


def _ylabel(
    command: str,
    headers: Sequence[FileHeader],
    label_headers: Sequence[FileHeader],
    selections: Sequence[tuple[int, ...]],
) -> str:
    """Return the y label one command lets its input fill.

    Args:
        command (str): the DIT command name.
        headers (Sequence[FileHeader]): the parsed headers of the inspected files.
        label_headers (Sequence[FileHeader]): the headers a shared label compares.
        selections (Sequence[tuple[int, ...]]): selected indices per file.

    Returns:
        str: the label, or ``""`` when the files disagree or the command derives
        its own.
    """
    if command == "xvg_show_scatter":
        return _selected_label(headers[0], selections[0], 1)
    if command in XPM_FIRST_HEADER_LABEL_COMMANDS:
        return headers[0].ylabel
    return _shared_label(label_headers, "ylabel")


def _zlabel(
    command: str,
    headers: Sequence[FileHeader],
    selections: Sequence[tuple[int, ...]],
) -> str:
    """Return the z label one command lets its input fill.

    ``xpm_show`` and the conversion commands leave ``-z`` blank and let the xpm
    legend become the colorbar title, so that legend is the default. A scatter
    only has a color column when the user ticks a third one; the form's default
    pair leaves it blank.

    Args:
        command (str): the DIT command name.
        headers (Sequence[FileHeader]): the parsed headers of the inspected files.
        selections (Sequence[tuple[int, ...]]): selected indices per file.

    Returns:
        str: the label, or ``""`` when there is no color quantity.
    """
    if command in XPM_FIRST_HEADER_LABEL_COMMANDS:
        return headers[0].legends[0] if headers[0].legends else ""
    if command == "xvg_show_scatter":
        return _selected_label(headers[0], selections[0], 2)
    return ""


def _selected_label(
    header: FileHeader, selected: Sequence[int], position: int
) -> str:
    """Return the label of one selected column.

    Args:
        header (FileHeader): the parsed header of the first file.
        selected (Sequence[int]): the selected column indices.
        position (int): which selected column to name (0 is x).

    Returns:
        str: the column label, or ``""`` when the selection is shorter.
    """
    if position >= len(selected):
        return ""
    return _column_label(header, selected[position])


def _shared_label(headers: Sequence[FileHeader], field: str) -> str:
    """Return one header field only when every file carries the same value.

    A default that is true for the first file but false for the second would
    silently describe the wrong data, so a disagreement leaves the form blank
    instead of guessing.

    Args:
        headers (Sequence[FileHeader]): the headers to compare.
        field (str): the ``FileHeader`` attribute name.

    Returns:
        str: the shared value; ``""`` when the headers disagree or none is set.
    """
    if not headers:
        return ""
    values = [getattr(header, field) for header in headers]
    if any(value != values[0] for value in values):
        return ""
    return values[0]


def _filled(value: Any) -> bool:
    """Return whether one candidate default carries a value.

    Args:
        value (Any): a string, a list of labels, or any other value.

    Returns:
        bool: ``True`` when the value is a non-empty string or sequence.
    """
    if isinstance(value, str):
        return bool(value)
    if isinstance(value, (list, tuple)):
        return bool(value)
    return value is not None


def _defaults_payload(
    command: str,
    declared: Mapping[str, str],
    metadata: Mapping[str, Any],
    columns: list[list[str]] | None,
) -> dict[str, Any]:
    """Overlay the file metadata on the declared and command defaults.

    Args:
        command (str): the DIT command name.
        declared (Mapping[str, str]): parameter name -> stringified default.
        metadata (Mapping[str, Any]): the file derived values.
        columns (list[list[str]] | None): the default ``-c`` rows, ``None`` when
            the command has no column selection.

    Returns:
        dict[str, Any]: the ``defaults`` member of the response.
    """
    defaults: dict[str, Any] = dict(COMMAND_DEFAULTS.get(command, {}))
    defaults.update({name: value for name, value in declared.items() if value})
    defaults.update(metadata)
    if columns is not None:
        defaults["columns"] = columns
    return defaults


def _body(
    command: str,
    mode: str,
    files: Sequence[dict[str, Any]],
    defaults: Mapping[str, Any],
    errors: Sequence[Mapping[str, str]],
    ndx_groups: Sequence[Mapping[str, Any]] | None = None,
    dat_shape: Mapping[str, int] | None = None,
    warnings: Sequence[Mapping[str, str]] = (),
    shared_columns: Sequence[Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """Assemble the response members in the order the contract lists them.

    ``shared_columns``, ``ndx_groups``, ``dat_shape`` and ``warnings`` are
    additive members: they appear only when the inspected files provide them,
    so a command whose form has no group list keeps exactly the shape the
    browser already knows. A shared ``-c`` command always publishes its model,
    even an empty one, because the panel must stop falling back to a single
    file's headers as soon as the server knows the whole selection.

    Args:
        command (str): the DIT command name.
        mode (str): the column mode of the command.
        files (Sequence[dict[str, Any]]): the readable file entries.
        defaults (Mapping[str, Any]): the default values of the form.
        errors (Sequence[Mapping[str, str]]): the failures, in path order.
        ndx_groups (Sequence[Mapping[str, Any]] | None): the index groups of an
            ndx input, or ``None`` when no index file was inspected.
        dat_shape (Mapping[str, int] | None): the matrix shape of a dssp / dccm
            dat file, or ``None``.
        warnings (Sequence[Mapping[str, str]]): non blocking consistency notes.
        shared_columns (Sequence[Mapping[str, Any]] | None): the unified column
            list of a shared ``-c`` command, or ``None``.

    Returns:
        dict[str, Any]: the JSON body of ``POST /api/inspect``.
    """
    body: dict[str, Any] = {
        "kind": command_kind(command),
        "columns_mode": mode,
        "files": list(files),
        "defaults": dict(defaults),
        "errors": [dict(error) for error in errors],
    }
    if shared_columns is not None:
        body["shared_columns"] = [dict(column) for column in shared_columns]
    if ndx_groups is not None:
        body["ndx_groups"] = [dict(group) for group in ndx_groups]
    if dat_shape:
        body["dat_shape"] = dict(dat_shape)
    if warnings:
        body["warnings"] = [dict(warning) for warning in warnings]
    return body
