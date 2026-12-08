"""
inspect module is part of DuIvyTools. This module reads the header of one input
file for the web interface and derives the defaults the form should show.

It is the only part of the web layer that opens a user file, and it never opens
one the way the CLI does: only the header and the shape are read, so a malformed
body costs one error entry instead of the process. The module is stdlib only and
free of FastAPI; all parsers are pure functions over an iterable of lines.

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
from dataclasses import dataclass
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

#: Every suffix the web layer can inspect. Only ``xvg`` / ``xpm`` are parsed:
#: an ``ndx`` / ``gro`` / ``dat`` input has no column concept, so it is accepted
#: without touching the file and contributes no metadata or columns.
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
COLUMN_SEPARATOR = ","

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
)
_XPM_SHAPE_RE = re.compile(r'^"(?P<width>\d+)\s+(?P<height>\d+)')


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
    """

    kind: str = ""
    title: str = ""
    xlabel: str = ""
    ylabel: str = ""
    rows: int = 0
    column_count: int = 0
    legends: tuple[str, ...] = ()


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
        if not text or text.startswith("#"):
            continue
        if text.startswith("@"):
            _xvg_header(text, meta, legends)
            continue
        rows += 1
        column_count = column_count or len(text.split())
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
    rows = _xpm_body(lines, meta)
    legend = meta.get("legend", "")
    return FileHeader(
        kind="xpm",
        title=meta.get("title", ""),
        xlabel=meta.get("xlabel", ""),
        ylabel=meta.get("ylabel", ""),
        rows=rows,
        legends=(legend,) if legend else (),
    )


def _xpm_body(lines: Iterable[str], meta: dict[str, str]) -> int:
    """Fill the ``/* field: "value" */`` metadata and return the matrix height.

    The dimension line follows the ``static char`` declaration, so reading stops
    there: the pixel rows of a large matrix are never touched.

    Args:
        lines (Iterable[str]): the decoded lines of the file head.
        meta (dict[str, str]): the metadata map to update in place.

    Returns:
        int: the height of the matrix, or 0 when the shape line is missing.
    """
    for line in lines:
        text = line.strip()
        _xpm_header(text, meta)
        shape = _XPM_SHAPE_RE.match(text)
        if shape:
            return int(shape.group("height"))
    return 0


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


# --------------------------------------------------------------------------- #
# File reading
# --------------------------------------------------------------------------- #

_PARSERS_BY_KIND = {"xvg": _parse_xvg, "xpm": _parse_xpm}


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

    An input kind without a header parser (``ndx``, ``gro``, ``dat``) is accepted
    as-is: those files have no columns, so the module must not read them at all
    and cannot fail on a format it does not understand. ``FileHeader.kind`` still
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
        return available
    if mode == XY_MODE:
        return available[:XY_COLUMN_COUNT]
    if command in SHARED_COLUMN_COMMANDS and position:
        return ()
    return available[:1]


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
    targeted = selections[:1] if mode == XY_MODE else selections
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


# --------------------------------------------------------------------------- #
# Payload assembly
# --------------------------------------------------------------------------- #


def inspection_payload(
    command: str,
    paths: Sequence[str],
    param_defaults: Mapping[str, str],
    errors: Sequence[Mapping[str, str]] = (),
) -> dict[str, Any]:
    """Build the ``POST /api/inspect`` body of one command and its resolved files.

    Args:
        command (str): the DIT command name, already checked by the route.
        paths (Sequence[str]): the resolved absolute file paths, in order.
        param_defaults (Mapping[str, str]): every declared parameter name mapped
            to its stringified argparse default; ``""`` means "no default".
        errors (Sequence[Mapping[str, str]]): failures of path resolution, which
            the route collected before this call.

    Returns:
        dict[str, Any]: ``kind``, ``columns_mode``, ``files``, ``defaults`` and
        ``errors``, as documented for the route.
    """
    mode = columns_mode(command)
    headers, selections, files, failures, readable_paths = _inspect_all(
        paths, command, mode, errors
    )
    metadata = _metadata(
        command, mode, headers, readable_paths, selections, param_defaults
    )
    defaults = _defaults_payload(
        command, param_defaults, metadata, _column_defaults(command, mode, selections)
    )
    return _body(command, mode, files, defaults, failures)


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
    mode: str,
    headers: Sequence[FileHeader],
    paths: Sequence[str],
    selections: Sequence[tuple[int, ...]],
) -> list[str]:
    """Return the labels of the selected columns, in the order ``-l`` takes them.

    A scatter takes one legend per file, not per column: DIT refuses any other
    count and defaults each legend to the input path it was given. The basename
    without its suffix is the readable part of that default, since the web layer
    always passes absolute paths.

    ``xvg_combine`` copies the ticked columns into a new xvg file. Its first file
    also ticks column 0, the time column that becomes the new x axis, and DIT
    expects one legend per *data* column, i.e. one less than the ticked columns.
    That time column therefore contributes no legend.

    Args:
        command (str): the DIT command name.
        mode (str): the column mode of the command.
        headers (Sequence[FileHeader]): the parsed headers, in file order.
        paths (Sequence[str]): the absolute paths of the readable files, in the
            same order as ``headers``.
        selections (Sequence[tuple[int, ...]]): selected indices per file.

    Returns:
        list[str]: the selected labels; empty when the command has no columns.
    """
    if mode == NONE_MODE:
        return []
    if mode == XY_MODE:
        return [_file_legend(path) for path in paths]
    pairs = list(zip(headers, selections))
    if command in SHARED_COLUMN_COMMANDS:
        pairs = pairs[:1]
    drop_time = command in TIME_COLUMN_COMMANDS
    return [
        _column_label(header, index)
        for position, (header, selected) in enumerate(pairs)
        for index in selected
        if not (drop_time and not position and index == TIME_COLUMN_INDEX)
    ]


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
    mode: str,
    headers: Sequence[FileHeader],
    paths: Sequence[str],
    selections: Sequence[tuple[int, ...]],
    declared: Mapping[str, str],
) -> dict[str, Any]:
    """Collect the file derived defaults the command actually declares.

    Args:
        command (str): the DIT command name.
        mode (str): the column mode of the command.
        headers (Sequence[FileHeader]): the parsed headers, in file order.
        paths (Sequence[str]): the absolute paths of the readable files, in the
            same order as ``headers``.
        selections (Sequence[tuple[int, ...]]): selected indices per file.
        declared (Mapping[str, str]): every declared parameter name.

    Returns:
        dict[str, Any]: non-empty ``title`` / ``xlabel`` / ``ylabel`` /
        ``legends`` entries of the first readable file.
    """
    if not headers:
        return {}
    first = headers[0]
    found: dict[str, Any] = {
        "title": first.title,
        "xlabel": first.xlabel,
        "ylabel": first.ylabel,
    }
    legends = _legends(command, mode, headers, paths, selections)
    if legends:
        found["legends"] = legends
    return {key: value for key, value in found.items() if value and key in declared}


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
) -> dict[str, Any]:
    """Assemble the response members in the order the contract lists them.

    Args:
        command (str): the DIT command name.
        mode (str): the column mode of the command.
        files (Sequence[dict[str, Any]]): the readable file entries.
        defaults (Mapping[str, Any]): the default values of the form.
        errors (Sequence[Mapping[str, str]]): the failures, in path order.

    Returns:
        dict[str, Any]: the JSON body of ``POST /api/inspect``.
    """
    return {
        "kind": command_kind(command),
        "columns_mode": mode,
        "files": list(files),
        "defaults": dict(defaults),
        "errors": [dict(error) for error in errors],
    }
