"""
Tests for the tolerant, pure header parser API of ``FileParser.headers``.

The header API was moved out of ``web/inspect.py`` unchanged. These tests pin
two things that must survive the move:

* parity with the strict ``FileParser`` classes (``XVG``, ``XPM``, ``DAT``,
  ``AGR``, ``NDX``) on every repository fixture, so the form the web layer
  pre-fills agrees with the parser the CLI will run;
* tolerance: the header functions accept an iterable of lines, return a
  ``FileHeader`` with empty fields or raise ``ValueError`` on bad content, and
  never trigger the CLI's ``error()`` / ``sys.exit()`` path.

Both the ``FileParser.headers`` and the ``web.inspect`` import paths must expose
the same objects, because existing callers and tests use the latter.

Written for DuIvyTools unit testing.
"""

from __future__ import annotations

import dataclasses
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

# Ensure source path is in sys.path, like the other parser tests.
SRC_PATH = os.path.realpath(
    os.path.join(os.path.dirname(__file__), "..", "DuIvyTools", "DuIvyTools")
)
if SRC_PATH not in sys.path:
    sys.path.insert(0, SRC_PATH)

import FileParser.headers as headers
from FileParser.agrParser import AGR
from FileParser.datParser import DAT
from FileParser.headers import (
    FileHeader,
    parse_agr_header,
    parse_dat_header,
    parse_ndx_header,
    parse_xpm_header,
    parse_xvg_header,
)
from FileParser.ndxParser import NDX
from FileParser.xpmParser import XPM
from FileParser.xvgParser import XVG
from web import inspect as web_inspect

FIXTURES = Path(__file__).resolve().parent / "fixtures"
REPO_ROOT = Path(__file__).resolve().parents[1]

XVG_FIXTURES = sorted(FIXTURES.rglob("*.xvg"))
XPM_FIXTURES = sorted(FIXTURES.rglob("*.xpm"))
DAT_FIXTURES = sorted(FIXTURES.rglob("*.dat"))
AGR_FIXTURES = sorted(FIXTURES.rglob("*.agr"))
NDX_FIXTURES = sorted(FIXTURES.rglob("*.ndx"))


def _fixture_id(path: Path) -> str:
    return str(path.relative_to(FIXTURES))


def _lines(path: Path) -> list[str]:
    with open(path, "r", encoding="utf-8") as handle:
        return handle.readlines()


def _call_header(parser, lines):
    """Call a header parser; return None when it reports a layout by ValueError."""
    try:
        return parser(lines)
    except ValueError:
        return None
    except BaseException as error:  # SystemExit/DITError must never escape
        raise AssertionError(
            f"{parser.__name__} raised {type(error).__name__}: {error}"
        ) from error


# --------------------------------------------------------------------------- #
# Fixture parity with the strict CLI parsers
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("path", XVG_FIXTURES, ids=_fixture_id)
def test_xvg_header_matches_strict_xvg_parser(path):
    """title/xlabel/ylabel/legends/rows/column_count agree with ``XVG``."""
    header = parse_xvg_header(_lines(path))
    parsed = XVG(str(path))

    assert header.kind == "xvg"
    assert header.title == parsed.title
    assert header.xlabel == parsed.xlabel
    assert header.ylabel == parsed.ylabel
    assert header.legends == tuple(parsed.legends)
    assert header.rows == parsed.row_num
    assert header.column_count == parsed.column_num


@pytest.mark.parametrize("path", XPM_FIXTURES, ids=_fixture_id)
def test_xpm_header_matches_strict_xpm_parser(path):
    """width/height/type/title/xlabel/ylabel/legend agree with ``XPM``."""
    header = parse_xpm_header(_lines(path))
    parsed = XPM(str(path))
    expected_legends = (parsed.legend,) if parsed.legend else ()

    assert header.kind == "xpm"
    assert header.title == parsed.title
    assert header.xlabel == parsed.xlabel
    assert header.ylabel == parsed.ylabel
    assert header.xpm_width == parsed.width
    assert header.rows == parsed.height
    assert header.xpm_type == parsed.type
    assert header.legends == expected_legends


@pytest.mark.parametrize("path", DAT_FIXTURES, ids=_fixture_id)
def test_dat_header_matches_strict_dat_parser(path):
    """dat_kind/rows/column_count/legends agree with ``DAT``."""
    header = parse_dat_header(_lines(path))
    parsed = DAT(str(path))

    assert header.kind == "dat"
    assert header.dat_kind == parsed.table_kind
    assert header.rows == parsed.row_num
    assert header.column_count == parsed.column_num
    assert header.legends == tuple(parsed.data_heads[1:])


@pytest.mark.parametrize("path", AGR_FIXTURES, ids=_fixture_id)
def test_agr_header_matches_strict_agr_parser(path):
    """selectable_columns/legends agree with ``AGR`` sets."""
    header = parse_agr_header(_lines(path))
    parsed = AGR(str(path))

    assert header.kind == "agr"
    assert header.column_count == parsed.column_num
    assert header.selectable_columns == tuple(range(1, parsed.column_num + 1))
    assert header.legends == tuple(one_set.legend for one_set in parsed.sets)


@pytest.mark.parametrize("path", NDX_FIXTURES, ids=_fixture_id)
def test_ndx_header_matches_strict_ndx_parser(path):
    """group names and atom counts agree with ``NDX``."""
    header = parse_ndx_header(_lines(path))
    parsed = NDX(str(path))
    expected = tuple(
        (name, len(index)) for name, index in zip(parsed.names, parsed.indexs)
    )

    assert header.kind == "ndx"
    assert header.ndx_groups == expected


def test_fixture_sets_are_not_empty():
    """Guard against a fixture path change silently skipping the parity tests."""
    assert XVG_FIXTURES
    assert XPM_FIXTURES
    assert DAT_FIXTURES
    assert AGR_FIXTURES
    assert NDX_FIXTURES


# --------------------------------------------------------------------------- #
# Known differences between the tolerant header and the strict parser
# --------------------------------------------------------------------------- #


def test_agr_rows_contract_difference_is_recorded():
    """Known difference (unchanged): header.rows is the longest set, AGR.row_num
    is the total number of data rows across all sets."""
    multi = FIXTURES / "amber" / "cpptraj" / "grace_multi.agr"
    multi_header = parse_agr_header(_lines(multi))
    multi_parsed = AGR(str(multi))
    assert multi_header.rows == 566
    assert multi_parsed.row_num == 960

    single = FIXTURES / "amber" / "cpptraj" / "grace_single.agr"
    single_header = parse_agr_header(_lines(single))
    single_parsed = AGR(str(single))
    assert single_header.rows == 50
    assert single_parsed.row_num == 200


def test_dat_label_differences_are_recorded():
    """Known differences (unchanged) in xlabel/ylabel, which are not part of
    the dat parity fields above; both sides keep their historical behaviour."""
    hbond = FIXTURES / "amber" / "cpptraj" / "hbond_table.dat"
    hbond_header = parse_dat_header(_lines(hbond))
    hbond_parsed = DAT(str(hbond))
    assert hbond_header.xlabel == "Index"
    assert hbond_parsed.xlabel == "Acceptor"

    dense = FIXTURES / "amber" / "cpptraj" / "matrix_2d.dat"
    dense_header = parse_dat_header(_lines(dense))
    dense_parsed = DAT(str(dense))
    assert (dense_header.xlabel, dense_header.ylabel) == ("Frame", "Frame")
    assert (dense_parsed.xlabel, dense_parsed.ylabel) == ("Frame", "")

    long_matrix = FIXTURES / "amber" / "cpptraj" / "matrix_long.dat"
    long_header = parse_dat_header(_lines(long_matrix))
    long_parsed = DAT(str(long_matrix))
    assert (long_header.xlabel, long_header.ylabel) == ("Res", "Res")
    assert (long_parsed.xlabel, long_parsed.ylabel) == ("Res", "")

    dssp = FIXTURES / "dssp" / "2023dssp.dat"
    dssp_header = parse_dat_header(_lines(dssp))
    dssp_parsed = DAT(str(dssp))
    assert dssp_header.xlabel == "Index"
    assert dssp_parsed.xlabel == ""


# --------------------------------------------------------------------------- #
# Public API identity between FileParser.headers and web.inspect
# --------------------------------------------------------------------------- #


def test_header_api_is_shared_by_fileparser_and_web_inspect():
    """Both import paths yield the same FileHeader and parser objects."""
    assert web_inspect.FileHeader is headers.FileHeader is FileHeader
    assert isinstance(FileHeader(), FileHeader)

    for public, alias in (
        ("parse_xvg_header", "_parse_xvg"),
        ("parse_xpm_header", "_parse_xpm"),
        ("parse_ndx_header", "_parse_ndx"),
        ("parse_dat_header", "_parse_dat"),
        ("parse_agr_header", "_parse_agr"),
    ):
        function = getattr(headers, public)
        assert getattr(web_inspect, public) is function
        assert getattr(web_inspect, alias) is function
        assert public in headers.__all__

    assert "FileHeader" in headers.__all__
    assert web_inspect.DAT_KIND_SERIES == headers.DAT_KIND_SERIES == "series"
    assert web_inspect.DAT_KIND_TABLE == headers.DAT_KIND_TABLE == "table"
    assert web_inspect.DAT_KIND_MATRIX == headers.DAT_KIND_MATRIX == "matrix"
    assert (
        web_inspect.DAT_KIND_LONG_MATRIX
        == headers.DAT_KIND_LONG_MATRIX
        == "long_matrix"
    )
    assert web_inspect.DAT_MATRIX_KINDS == headers.DAT_MATRIX_KINDS


# --------------------------------------------------------------------------- #
# Flat import convention vs package-qualified import
# --------------------------------------------------------------------------- #

HEADER_IMPORT_PROBE = """
import dataclasses
import json
import sys

mode, source_root, *paths = sys.argv[1:]
sys.path.insert(0, source_root)
if mode == "flat":
    import FileParser.headers as headers
else:
    import DuIvyTools.DuIvyTools.FileParser.headers as headers

parsers = {
    ".xvg": headers.parse_xvg_header,
    ".xpm": headers.parse_xpm_header,
}
payloads = {}
for path in paths:
    with open(path, "r", encoding="utf-8") as handle:
        lines = handle.readlines()
    payloads[path] = dataclasses.asdict(parsers[path[-4:]](lines))
print(json.dumps({
    "module": headers.__name__,
    "file_header_module": headers.FileHeader.__module__,
    "payloads": payloads,
}, sort_keys=True))
"""


def _json_payload(header):
    """Normalize a FileHeader to the JSON shape the probe subprocess emits."""
    return json.loads(json.dumps(dataclasses.asdict(header), sort_keys=True))


def _probe_header_import(mode, fixtures):
    """Import the header module one way in a fresh interpreter and parse fixtures."""
    source_root = SRC_PATH if mode == "flat" else str(REPO_ROOT)
    completed = subprocess.run(
        [
            sys.executable,
            "-c",
            HEADER_IMPORT_PROBE,
            mode,
            source_root,
            *[str(path) for path in fixtures],
        ],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    )
    return json.loads(completed.stdout)


def test_flat_and_package_import_paths_parse_the_same_payload():
    """The canonical flat import and the package-qualified import are distinct
    module objects, but parsing the same fixtures yields equal FileHeader payloads."""
    fixtures = [
        FIXTURES / "xvg" / "gyrate.xvg",
        FIXTURES / "xpm" / "gibbs.xpm",
    ]
    flat = _probe_header_import("flat", fixtures)
    package = _probe_header_import("package", fixtures)

    assert flat["module"] == "FileParser.headers"
    assert package["module"] == "DuIvyTools.DuIvyTools.FileParser.headers"
    assert flat["file_header_module"] == "FileParser.headers"
    assert package["file_header_module"] == "DuIvyTools.DuIvyTools.FileParser.headers"
    assert flat["payloads"] == package["payloads"]

    expected = {
        str(fixtures[0]): _json_payload(parse_xvg_header(_lines(fixtures[0]))),
        str(fixtures[1]): _json_payload(parse_xpm_header(_lines(fixtures[1]))),
    }
    assert flat["payloads"] == expected


# --------------------------------------------------------------------------- #
# Tolerance: empty input, bad content, partial headers, odd lines
# --------------------------------------------------------------------------- #


def test_empty_inputs_are_tolerated_or_value_error():
    assert parse_xvg_header([]) == FileHeader(kind="xvg")
    assert parse_xpm_header([]) == FileHeader(kind="xpm")
    assert parse_ndx_header([]) == FileHeader(kind="ndx")
    with pytest.raises(ValueError, match="no data line"):
        parse_dat_header([])
    with pytest.raises(ValueError, match="no data line"):
        parse_agr_header([])


def test_xvg_header_tolerates_gaps_and_unknown_lines():
    lines = [
        "# comment\n",
        "&\n",
        '@ title "t"\n',
        '@ s2 legend "c"\n',
        "@ world xmin 0\n",
        "0.5 1\n",
        "\n",
        "1.5 2 3\n",
    ]

    header = parse_xvg_header(lines)

    assert header.kind == "xvg"
    assert header.title == "t"
    assert header.xlabel == ""
    assert header.ylabel == ""
    assert header.legends == ("", "", "c")
    assert header.rows == 2
    assert header.column_count == 2
    assert header.first_x == "0.5"
    assert header.last_x == "1.5"


def test_xpm_header_tolerates_missing_shape_and_unknown_comments():
    lines = [
        "/* XPM */\n",
        '/* title: "only title" */\n',
        "/* unknown: x */\n",
        "static char *x[] = {\n",
        '"nonsense"\n',
    ]

    header = parse_xpm_header(lines)

    assert header.kind == "xpm"
    assert header.title == "only title"
    assert header.rows == 0
    assert header.xpm_width == 0
    assert header.legends == ()


def test_xpm_header_reads_unquoted_fields_and_matrix_shape():
    lines = [
        "/* x-label: Time */\n",
        '/* legend: "L" */\n',
        "static char *x[] = {\n",
        '"10 20 3 1",\n',
    ]

    header = parse_xpm_header(lines)

    assert header.xlabel == "Time"
    assert header.legends == ("L",)
    assert header.xpm_width == 10
    assert header.rows == 20


def test_ndx_header_ignores_non_integer_tokens_and_pre_group_lines():
    lines = [
        "stray text\n",
        "[ Alpha ]\n",
        "1 2 bad 3.5 -4\n",
        "[ Beta ]\n",
        "\n",
        "5\n",
    ]

    header = parse_ndx_header(lines)

    assert header.kind == "ndx"
    assert header.ndx_groups == (("Alpha", 3), ("Beta", 1))


def test_dat_header_tolerates_a_free_text_comment_before_the_header():
    lines = [
        "# free text comment\n",
        "#Frame value\n",
        "1 0.5\n",
        "# trailing comment\n",
        "2 1.5\n",
    ]

    header = parse_dat_header(lines)

    assert header.kind == "dat"
    assert header.dat_kind == headers.DAT_KIND_SERIES
    assert header.rows == 2
    assert header.column_count == 2
    assert header.xlabel == "Frame"
    assert header.legends == ("value",)
    assert header.selectable_columns == (1,)


def test_dat_header_without_header_synthesises_columns():
    header = parse_dat_header(["1 2\n", "2 3\n"])

    assert header.dat_kind == headers.DAT_KIND_SERIES
    assert header.xlabel == ""
    assert header.legends == ("col1",)
    assert header.selectable_columns == (1,)


def test_dat_header_all_text_table_has_no_selectable_columns():
    header = parse_dat_header(["#Name Label\n", "a b\n", "c d\n"])

    assert header.dat_kind == headers.DAT_KIND_TABLE
    assert header.xlabel == "Index"
    assert header.selectable_columns == ()


def test_agr_header_handles_old_style_sets_without_target():
    lines = [
        '@ title "T"\n',
        '@ xaxis label "X"\n',
        '@ yaxis label "Y"\n',
        "1 2\n",
        "2 3\n",
        "&\n",
        "3 4\n",
    ]

    header = parse_agr_header(lines)

    assert header.kind == "agr"
    assert (header.title, header.xlabel, header.ylabel) == ("T", "X", "Y")
    assert header.column_count == 2
    assert header.rows == 2
    assert header.legends == ("set 1", "set 2")
    assert header.selectable_columns == (1, 2)


@pytest.mark.parametrize(
    "lines, fragment",
    [
        ([], "no data line"),
        (["#Frame a b\n", "1 2\n"], "header has"),
        (["1 2\n", "3 4 5\n"], "number of columns"),
        (["#F1 F2\n", "1 2\n"], "F1/F2"),
        (["#Foo Bar\n", "1 2\n"], "noxcol"),
    ],
)
def test_dat_header_reports_bad_layouts_as_value_error(lines, fragment):
    with pytest.raises(ValueError) as excinfo:
        parse_dat_header(lines)
    assert fragment in str(excinfo.value)
    assert not isinstance(excinfo.value, SystemExit)


@pytest.mark.parametrize(
    "lines, fragment",
    [
        ([], "no data line"),
        (["@target G0.S0\n", "1.0\n"], "wrong number of columns"),
        (["@target G0.S0\n", "@type xydy\n", "1.0 2.0\n"], "xydy needs 3"),
        (["@target G0.S0\n", "1.0 abc\n"], "invalid data token"),
        (
            ["@target G0.S0\n", "@target G0.S1\n", "1 2\n"],
            "no data line detected in S0",
        ),
        (["@target G0.S0\n", "&\n"], "no data line detected"),
        (["@with g0\n", '@ title "empty"\n'], "no data line"),
    ],
)
def test_agr_header_reports_bad_layouts_as_value_error(lines, fragment):
    with pytest.raises(ValueError) as excinfo:
        parse_agr_header(lines)
    assert fragment in str(excinfo.value)
    assert not isinstance(excinfo.value, SystemExit)


@pytest.mark.parametrize(
    "parser, lines",
    [
        (parse_xvg_header, ["garbage\n", "\x00\n"]),
        (parse_xvg_header, ["@title\n", "1\n"]),
        (parse_xpm_header, ['/* title: "` */\n', '"bad shape"\n']),
        (parse_ndx_header, ["[\n", "]\n", "x\n"]),
        (parse_dat_header, ["#F1 F2\n", "1 2\n", "3 4\n"]),
        (parse_dat_header, []),
        (parse_agr_header, ["@target G0.S0\n", "1\n"]),
        (parse_agr_header, []),
        (parse_agr_header, ["@with g0\n", '@ title "empty"\n']),
    ],
)
def test_header_api_never_raises_system_exit_or_dit_error(parser, lines):
    result = _call_header(parser, lines)
    assert result is None or isinstance(result, FileHeader)


@pytest.mark.parametrize(
    "parser, lines",
    [
        (parse_xvg_header, ['@ title "t"\n', "0 1\n"]),
        (parse_xpm_header, ['/* title: "t" */\n', '"2 1 1 1",\n']),
        (parse_ndx_header, ["[ A ]\n", "1 2\n"]),
        (parse_dat_header, ["#Frame v\n", "1 2\n"]),
        (parse_agr_header, ["@target G0.S0\n", "1 2\n"]),
    ],
)
def test_header_api_accepts_a_line_iterator(parser, lines):
    expected = parser(list(lines))
    assert parser(iter(lines)) == expected
    assert isinstance(parser(iter(lines)), FileHeader)


# --------------------------------------------------------------------------- #
# The strict CLI parsers keep their historical exit behaviour
# --------------------------------------------------------------------------- #


def test_strict_cli_parsers_still_exit_on_malformed_input(tmp_path):
    """The strict ``FileParser`` classes were not modified and still exit."""
    cases = [
        ("bad.dat", "#Frame a b\n1 2\n", DAT),
        ("bad.xvg", "0 1\n0 1 2\n", XVG),
        ("bad.ndx", "[ A ]\nnot-an-int\n", NDX),
        ("bad.agr", "@target G0.S0\n1.0 abc\n", AGR),
        ("bad.xpm", '/* XPM */\nstatic char *x[] = {\n"1 1 2 1",\n', XPM),
    ]
    for name, text, parser in cases:
        path = tmp_path / name
        path.write_text(text, encoding="utf-8")
        with pytest.raises(SystemExit) as excinfo:
            parser(str(path))
        assert excinfo.value.code == 1
