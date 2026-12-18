"""
headers module is part of DuIvyTools. It holds the tolerant, pure header readers
shared by the web interface and other callers: each function reads an iterable
of decoded lines and reports the metadata of one input file without ever calling
``error()`` or ``sys.exit()``.

The strict parser classes of ``FileParser`` keep their own behaviour; these
helpers only read the header and the shape of a file and raise ``ValueError``
for a layout they cannot represent.

Import convention:
    Import this module flat as ``FileParser.headers`` with
    ``DuIvyTools/DuIvyTools`` on ``sys.path``; that is what the repository and
    the FastAPI layer use, consistent with the other ``FileParser`` modules.
    Importing it package-qualified (``DuIvyTools.DuIvyTools.FileParser.headers``)
    creates a separate module object, so ``FileHeader`` and parser class
    identities must not be compared across the two import paths; the parsed
    payloads are equal.

Written by DuIvy and provided to you by GPLv3 license.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable, Sequence

__all__ = [
    "DAT_KIND_LONG_MATRIX",
    "DAT_KIND_MATRIX",
    "DAT_KIND_SERIES",
    "DAT_KIND_TABLE",
    "DAT_MATRIX_KINDS",
    "FileHeader",
    "parse_agr_header",
    "parse_dat_header",
    "parse_ndx_header",
    "parse_xpm_header",
    "parse_xvg_header",
]


# --------------------------------------------------------------------------- #
# Constants
# --------------------------------------------------------------------------- #

#: The four layouts the cpptraj dat parser distinguishes. ``series`` (every
#: column numeric) and ``table`` (a string column such as the hbond table) are
#: what ``dat_show`` accepts; ``matrix`` (a dense row-labelled matrix) and
#: ``long_matrix`` (the three i, j, value columns) belong to ``dat_matrix``.
DAT_KIND_SERIES = "series"
DAT_KIND_TABLE = "table"
DAT_KIND_MATRIX = "matrix"
DAT_KIND_LONG_MATRIX = "long_matrix"
DAT_MATRIX_KINDS: frozenset[str] = frozenset(
    {DAT_KIND_MATRIX, DAT_KIND_LONG_MATRIX}
)

#: Token names cpptraj uses for the X column. A dat file whose every column is
#: numeric and whose first column is not one of them was written with
#: ``write noxcol``; the CLI refuses it, so the web reader reports it instead of
#: guessing a column model the run would reject.
KNOWN_X_HEADS: frozenset[str] = frozenset(
    {
        "frame",
        "frames",
        "time",
        "residue",
        "res",
        "point",
        "bin",
        "index",
        "step",
        "atom",
        "x",
        "window",
        "lag",
    }
)

#: A cpptraj dat value may carry a Fortran ``D`` exponent (``1.0D+03``).
_FORTRAN_EXPONENT_RE = re.compile(r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)[dD][+-]?\d+$")

#: Grace header fields. The value of a legend, title or axis label is quoted in
#: a cpptraj written file; ``_text`` removes the quotes when they are present.
_AGR_TARGET_RE = re.compile(r"^@\s*target\s+\S*?\.S(\d+)", re.I)
_AGR_LEGEND_RE = re.compile(r"^@\s*s(\d+)\s+legend\s+(?P<value>.*)$", re.I)
_AGR_TITLE_RE = re.compile(r"^@\s*title\s+(?P<value>.*)$", re.I)
_AGR_XLABEL_RE = re.compile(r"^@\s*xaxis\s+label\s+(?P<value>.*)$", re.I)
_AGR_YLABEL_RE = re.compile(r"^@\s*yaxis\s+label\s+(?P<value>.*)$", re.I)
_AGR_TYPE_RE = re.compile(r"^@\s*type\s+(?P<value>\S+)", re.I)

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

    A cpptraj dat file also carries its ``dat_kind`` (``series``, ``table``,
    ``matrix`` or ``long_matrix``) and, for the first two, the original column
    indices whose values are numeric, column 0 excluded; ``dat_show`` selects
    from that tuple. A Grace agr file counts its datasets in
    ``selectable_columns`` (1-based, the unit of its ``-c``) and names them in
    ``legends`` in set order. ``legends`` always pairs with the *original*
    column index: the xvg / dat form is ``legends[index - 1]``, so a non-numeric
    dat column keeps its slot and does not shift the labels that follow it.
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
    selectable_columns: tuple[int, ...] = ()
    dat_kind: str = ""


# --------------------------------------------------------------------------- #
# Header parsers (pure: they read the given lines, never a file)
# --------------------------------------------------------------------------- #


def parse_xvg_header(lines: Iterable[str]) -> FileHeader:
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


def parse_xpm_header(lines: Iterable[str]) -> FileHeader:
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


def parse_ndx_header(lines: Iterable[str]) -> FileHeader:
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


def _dat_number(token: str) -> float | None:
    """Parse one cpptraj dat token, accepting a Fortran ``D`` exponent.

    Args:
        token (str): one whitespace separated field of a dat line.

    Returns:
        float | None: the value, or ``None`` when the token is not numeric.
    """
    if _FORTRAN_EXPONENT_RE.match(token):
        token = token.replace("D", "E").replace("d", "e")
    try:
        return float(token)
    except ValueError:
        return None


def parse_dat_header(lines: Iterable[str]) -> FileHeader:
    """Read the column model of one cpptraj dat stream.

    The reader mirrors ``FileParser.datParser.DAT`` closely enough that the form
    and the command agree on what the file is: the leading ``#`` header, the
    numeric columns (Fortran exponents included), the four table layouts, and the
    two layouts the CLI refuses (pairwise ``#F1 F2`` and ``write noxcol``). It
    intentionally does not import the parser class, which reports a bad file with
    ``sys.exit()`` and would take the web server down.

    Args:
        lines (Iterable[str]): the decoded lines of the file head.

    Returns:
        FileHeader: the labels, the original column indices a user may select and
        the detected layout.

    Raises:
        ValueError: the file has no data, mismatched columns, or a layout the CLI
            refuses; the message is what the form shows.
    """
    leading: list[list[str]] = []
    data: list[tuple[int, list[str]]] = []
    for lineno, raw in enumerate(lines, 1):
        text = raw.strip()
        if not text:
            continue
        if text.startswith("#"):
            if not data:
                leading.append(text[1:].strip().split())
            continue
        data.append((lineno, text.split()))
    if not data:
        raise ValueError("no data line detected")
    column_count = len(data[0][1])
    for lineno, tokens in data:
        if len(tokens) != column_count:
            raise ValueError(
                f"the number of columns is not equal at line {lineno}"
            )
    header = _dat_header_tokens(leading, column_count)
    heads = header if header is not None else [
        f"col{index}" for index in range(column_count)
    ]
    values, numeric_columns = _dat_columns(data, column_count)
    _check_dat_layout(heads, header, numeric_columns, column_count)
    kind = _dat_kind(
        heads, header, data, values, numeric_columns, column_count
    )
    return _dat_file_header(
        heads, header, kind, len(data), column_count, numeric_columns
    )


def _dat_header_tokens(
    leading: Sequence[Sequence[str]], column_count: int
) -> list[str] | None:
    """Pick the leading comment whose tokens pair with the data columns.

    A free-text comment may precede the real header, so the first comment whose
    token count matches the data wins; when none matches, the first one is
    returned so that the mismatch is reported instead of silently ignored.

    Args:
        leading (Sequence[Sequence[str]]): the tokenised leading comments.
        column_count (int): the number of columns of the first data line.

    Returns:
        list[str] | None: the header tokens, or ``None`` when there is no comment.

    Raises:
        ValueError: the selected header does not pair with the data columns.
    """
    if not leading:
        return None
    header = next(
        (comment for comment in leading if len(comment) == column_count),
        leading[0],
    )
    if len(header) != column_count:
        raise ValueError(
            f"the header has {len(header)} columns but the data has"
            f" {column_count}"
        )
    return list(header)


def _dat_columns(
    data: Sequence[tuple[int, Sequence[str]]], column_count: int
) -> tuple[list[list[float]], list[int]]:
    """Split one dat table into its numeric columns.

    Args:
        data (Sequence[tuple[int, Sequence[str]]]): ``(line number, tokens)``.
        column_count (int): the number of columns of every row.

    Returns:
        tuple[list[list[float]], list[int]]: the converted values of every
        numeric column, and the original indices of those columns.
    """
    values: list[list[float]] = []
    numeric_columns: list[int] = []
    for column in range(column_count):
        converted = [_dat_number(tokens[column]) for _lineno, tokens in data]
        if all(value is not None for value in converted):
            values.append([float(value) for value in converted])
            numeric_columns.append(column)
        else:
            values.append([])
    return values, numeric_columns


def _check_dat_layout(
    heads: Sequence[str],
    header: Sequence[str] | None,
    numeric_columns: Sequence[int],
    column_count: int,
) -> None:
    """Reject the two cpptraj layouts the CLI refuses before it parses values.

    Args:
        heads (Sequence[str]): the column names (synthesised when headerless).
        header (Sequence[str] | None): the real header, or ``None``.
        numeric_columns (Sequence[int]): the original indices of numeric columns.
        column_count (int): the number of data columns.

    Raises:
        ValueError: the file is a pairwise F1/F2 file, or a noxcol file whose
            first column is not a recognised X column.
    """
    if header is None:
        return
    lowered = [head.strip().lower() for head in heads]
    if len(lowered) >= 2 and lowered[0] == "f1" and lowered[1] == "f2":
        raise ValueError("pairwise (F1/F2) data files are not supported yet")
    if len(numeric_columns) != column_count:
        return
    if lowered[0] not in KNOWN_X_HEADS:
        raise ValueError(
            f"first column '{heads[0]}' is not a recognized X column;"
            " files written with 'write noxcol' are not supported"
        )


def _dat_kind(
    heads: Sequence[str],
    header: Sequence[str] | None,
    data: Sequence[tuple[int, Sequence[str]]],
    values: Sequence[Sequence[float]],
    numeric_columns: Sequence[int],
    column_count: int,
) -> str:
    """Classify one dat table into series, table, matrix or long matrix.

    Args:
        heads (Sequence[str]): the column names (synthesised when headerless).
        header (Sequence[str] | None): the real header, or ``None``.
        data (Sequence[tuple[int, Sequence[str]]]): the data rows.
        values (Sequence[Sequence[float]]): the values of every numeric column.
        numeric_columns (Sequence[int]): the original indices of those columns.
        column_count (int): the number of data columns.

    Returns:
        str: one of the four ``DAT_KIND_*`` constants.
    """
    if _is_dat_matrix(header, data, values, numeric_columns, column_count):
        return DAT_KIND_MATRIX
    if _is_dat_long_matrix(
        header, data, values, numeric_columns, column_count
    ):
        return DAT_KIND_LONG_MATRIX
    if len(numeric_columns) != column_count:
        return DAT_KIND_TABLE
    return DAT_KIND_SERIES


def _is_dat_matrix(
    header: Sequence[str] | None,
    data: Sequence[tuple[int, Sequence[str]]],
    values: Sequence[Sequence[float]],
    numeric_columns: Sequence[int],
    column_count: int,
) -> bool:
    """Tell whether one dat table is a dense row-labelled matrix.

    The rule is the CLI's: the header names the numeric X values after the row
    label column, and the row label column counts the rows (``1..n`` or
    ``0..n-1``).

    Args:
        header (Sequence[str] | None): the real header, or ``None``.
        data (Sequence[tuple[int, Sequence[str]]]): the data rows.
        values (Sequence[Sequence[float]]): the values of every numeric column.
        numeric_columns (Sequence[int]): the original indices of those columns.
        column_count (int): the number of data columns.

    Returns:
        bool: ``True`` for a dense matrix.
    """
    if header is None or len(header) < 2:
        return False
    if len(numeric_columns) != column_count:
        return False
    if not all(_dat_number(token) is not None for token in header[1:]):
        return False
    if len(data) == column_count - 1:
        return True
    first = values[0]
    return first == [float(index) for index in range(1, len(data) + 1)] or (
        first == [float(index) for index in range(len(data))]
    )


def _is_dat_long_matrix(
    header: Sequence[str] | None,
    data: Sequence[tuple[int, Sequence[str]]],
    values: Sequence[Sequence[float]],
    numeric_columns: Sequence[int],
    column_count: int,
) -> bool:
    """Tell whether one dat table is a long-format (i, j, value) matrix.

    Args:
        header (Sequence[str] | None): the real header, or ``None``.
        data (Sequence[tuple[int, Sequence[str]]]): the data rows.
        values (Sequence[Sequence[float]]): the values of every numeric column.
        numeric_columns (Sequence[int]): the original indices of those columns.
        column_count (int): the number of data columns.

    Returns:
        bool: ``True`` for a long matrix.
    """
    if column_count != 3 or len(numeric_columns) != 3:
        return False
    first, second = values[0], values[1]
    if not all(
        value.is_integer() and value >= 0 for value in list(first) + list(second)
    ):
        return False
    if header is not None and len(header) == 3:
        names = [token.lower() for token in header]
        if names[0] == names[1] or any(
            "res" in name or "atom" in name for name in names
        ):
            return True
    pairs = {(int(i), int(j)) for i, j in zip(first, second)}
    if len(pairs) < len(data):
        return True
    max_i, max_j = int(max(first)), int(max(second))
    return len(data) > 0.5 * max_i * max_j


def _dat_file_header(
    heads: Sequence[str],
    header: Sequence[str] | None,
    kind: str,
    rows: int,
    column_count: int,
    numeric_columns: Sequence[int],
) -> FileHeader:
    """Assemble the metadata one parsed dat table contributes to the form.

    The x label follows the CLI: a dense/long matrix and a series with a numeric
    first column take the first header token, a hbond-style table whose row label
    is text falls back to ``Index``, and a headerless numeric file leaves the
    label to the CLI (empty). A matrix also names its y axis after that first
    token, because ``dat_matrix`` uses the row label column for both axes.

    Args:
        heads (Sequence[str]): the column names (synthesised when headerless).
        header (Sequence[str] | None): the real header, or ``None``.
        kind (str): the detected layout.
        rows (int): the number of data rows.
        column_count (int): the number of data columns.
        numeric_columns (Sequence[int]): the original indices of numeric columns.

    Returns:
        FileHeader: the dat metadata; ``legends`` pairs with the original index.
    """
    if kind in DAT_MATRIX_KINDS:
        xlabel = heads[0]
        # ``dat_matrix`` names both axes after the row label column, so the form
        # starts on the same caption the CLI would fall back to.
        ylabel = heads[0]
    elif header is None:
        xlabel = "" if 0 in numeric_columns else "Index"
        ylabel = ""
    elif 0 in numeric_columns:
        xlabel = heads[0]
        ylabel = ""
    else:
        xlabel = "Index"
        ylabel = ""
    selectable = (
        ()
        if kind in DAT_MATRIX_KINDS
        else tuple(index for index in numeric_columns if index != 0)
    )
    return FileHeader(
        kind="dat",
        xlabel=xlabel,
        ylabel=ylabel,
        rows=rows,
        column_count=column_count,
        legends=tuple(heads[1:]),
        selectable_columns=selectable,
        dat_kind=kind,
    )


def parse_agr_header(lines: Iterable[str]) -> FileHeader:
    """Read the datasets and the labels of one Grace agr stream.

    Only the header is needed: the count of ``@target`` blocks (the 1-based unit
    of ``-c``), the legend of each set, and the three labels Grace writes. A data
    block that has no ``@target`` (old-style xmgr) opens a set as well, exactly
    like the CLI parser; ``&`` closes the current block and an empty one is
    dropped again.

    Args:
        lines (Iterable[str]): the decoded lines of the file.

    Returns:
        FileHeader: ``column_count`` sets, ``rows`` the longest set, and one
        legend per set.

    Raises:
        ValueError: the file has no data set, or a data line does not pair with
            the ``@type`` of its set; the message is what the form shows.
    """
    meta: dict[str, str] = {}
    legends: dict[int, str] = {}
    indexes: list[int | None] = []
    rows: list[int] = []
    types: list[str] = []
    pending_labels: list[str] = []
    pending: str = ""
    current: int | None = None

    def _open(index: int | None, label: str = "") -> int:
        indexes.append(index)
        rows.append(0)
        types.append("xy")
        pending_labels.append(label)
        return len(rows) - 1

    for lineno, raw in enumerate(lines, 1):
        text = raw.strip()
        if not text:
            continue
        if text.startswith("@"):
            target = _AGR_TARGET_RE.match(text)
            if target:
                current = _open(int(target.group(1)))
                pending = ""
                continue
            legend = _AGR_LEGEND_RE.match(text)
            if legend:
                legends[int(legend.group(1))] = _text(legend.group("value"))
                pending = _text(legend.group("value"))
                continue
            title = _AGR_TITLE_RE.match(text)
            if title:
                meta["title"] = _text(title.group("value"))
                continue
            axis = _AGR_XLABEL_RE.match(text)
            if axis:
                meta["xlabel"] = _text(axis.group("value"))
                continue
            axis = _AGR_YLABEL_RE.match(text)
            if axis:
                meta["ylabel"] = _text(axis.group("value"))
                continue
            set_type = _AGR_TYPE_RE.match(text)
            if set_type and current is not None:
                types[current] = set_type.group("value").lower()
            continue
        if text.startswith("#"):
            continue
        if text.startswith("&"):
            if current is not None and rows[current] == 0:
                for column in (indexes, rows, types, pending_labels):
                    column.pop()
            current = None
            continue
        tokens = text.split()
        if len(tokens) not in (2, 3):
            raise ValueError(
                f"wrong number of columns at line {lineno}: expected 2 or 3,"
                f" got {len(tokens)}"
            )
        if current is None:
            current = _open(None, pending)
            pending = ""
        if types[current] == "xydy" and len(tokens) != 3:
            raise ValueError(
                f"@type xydy needs 3 columns, but line {lineno} has"
                f" {len(tokens)}"
            )
        for token in tokens:
            if _dat_number(token) is None:
                raise ValueError(
                    f"invalid data token '{token}' at line {lineno}"
                )
        rows[current] += 1
    if not indexes:
        raise ValueError("no data line detected")
    for position, index in enumerate(indexes):
        if rows[position] == 0:
            label = f"S{index}" if index is not None else "default"
            raise ValueError(f"no data line detected in {label} set")
    labels = []
    for position, index in enumerate(indexes):
        legend = legends.get(index, "") if index is not None else pending_labels[position]
        labels.append(legend or f"set {position + 1}")
    return FileHeader(
        kind="agr",
        title=meta.get("title", ""),
        xlabel=meta.get("xlabel", ""),
        ylabel=meta.get("ylabel", ""),
        rows=max(rows),
        column_count=len(indexes),
        legends=tuple(labels),
        selectable_columns=tuple(range(1, len(indexes) + 1)),
    )
