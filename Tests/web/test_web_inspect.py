"""
Test cases for web/inspect.py, the header reader behind ``POST /api/inspect``.

The module is pure: every parser takes an iterable of lines, so the tests feed it
fixture text instead of reaching a real file wherever the parser itself is under
test. ``inspection_payload`` is exercised against the repository fixtures, the
same way the route calls it.

``Tests/web/__init__.py`` makes this directory the ``web`` package under pytest,
which shadows the DIT ``web`` package, so the module is loaded by path under a
private alias -- the same trick ``test_web_core.py`` uses. ``inspect.py`` only
uses absolute imports, so it loads standalone.

Written for DuIvyTools unit testing.
"""

import importlib.util
import os
import sys

# --------------------------------------------------------------------------- #
# Module loading: the real ``web/inspect.py`` under a private alias
# --------------------------------------------------------------------------- #

SRC_PATH = os.path.realpath(
    os.path.join(os.path.dirname(__file__), "..", "..", "DuIvyTools", "DuIvyTools")
)
if SRC_PATH not in sys.path:
    sys.path.insert(0, SRC_PATH)

INSPECT_PATH = os.path.join(SRC_PATH, "web", "inspect.py")
_spec = importlib.util.spec_from_file_location("dit_web_inspect", INSPECT_PATH)
inspect = importlib.util.module_from_spec(_spec)
sys.modules["dit_web_inspect"] = inspect
_spec.loader.exec_module(inspect)

FIXTURES = os.path.realpath(os.path.join(os.path.dirname(__file__), "..", "fixtures"))


def _fixture(*parts):
    """Absolute path of one repository fixture file."""
    return os.path.join(FIXTURES, *parts)


def _lines(*parts):
    """The lines of one fixture file, decoded like the module reads them."""
    with open(_fixture(*parts), "r", encoding=inspect.READ_ENCODING) as handle:
        return handle.readlines()


# --------------------------------------------------------------------------- #
# Pure parsers
# --------------------------------------------------------------------------- #


def test_xvg_header_yields_the_labels_legends_and_shape():
    """The ``@`` fields, the legend order and the first data line are read."""
    header = inspect._parse_xvg(_lines("xvg", "gyrate.xvg"))

    assert header.kind == "xvg"
    assert header.title == "Radius of gyration (total and around axes)"
    assert header.xlabel == "Time (ps)"
    assert header.ylabel == "Rg (nm)"
    assert header.legends == ("Rg", r"Rg\sX\N", r"Rg\sY\N", r"Rg\sZ\N")
    assert header.rows == 4001
    assert header.column_count == 5


def test_a_column_without_a_legend_is_named_by_its_number():
    """Column 0 is x, so the first tickable y column is reported as ``Column 2``."""
    header = inspect._parse_xvg(["@ title \"bare\"\n", "0 1 2\n"])

    assert header.legends == ()
    columns = inspect._columns_payload(header, ())
    assert [column["index"] for column in columns] == [1, 2]
    assert [column["label"] for column in columns] == ["Column 2", "Column 3"]


def test_repeated_legends_are_made_unique():
    """Two columns with the same legend stay distinguishable in the panel."""
    header = inspect._parse_xvg(
        ['@ s0 legend "Rg"\n', '@ s1 legend "Rg"\n', "0 1 2\n"]
    )

    labels = [column["label"] for column in inspect._columns_payload(header, ())]
    assert labels == ["Rg", "Rg (2)"]


def test_xpm_header_yields_the_title_legend_and_height():
    """The xpm comments provide the labels; ``rows`` is the matrix height."""
    header = inspect._parse_xpm(_lines("xpm", "gibbs.xpm"))

    assert header.kind == "xpm"
    assert header.title == "Gibbs Energy Landscape"
    assert header.xlabel == "PC1"
    assert header.ylabel == "PC2"
    assert header.legends == ("G (kJ/mol)",)
    assert header.rows == 32


def test_a_single_column_xvg_has_no_tickable_columns():
    """With x only there is no y column, so the panel has nothing to tick."""
    header = inspect._parse_xvg(["@ title \"x only\"\n", "0\n", "5\n"])

    assert header.column_count == 1
    assert inspect._columns_payload(header, ()) == []


# --------------------------------------------------------------------------- #
# Payload assembly
# --------------------------------------------------------------------------- #


def test_inspection_payload_overlays_the_file_metadata_on_the_defaults():
    """File values win over the declared defaults; unrelated defaults survive."""
    payload = inspect.inspection_payload(
        "xvg_show",
        [_fixture("xvg", "gyrate.xvg")],
        {"title": "cli title", "xlabel": "cli xlabel", "ylabel": "", "begin": "5"},
    )

    assert payload["kind"] == "xvg"
    assert payload["columns_mode"] == "none"
    assert payload["errors"] == []
    assert payload["defaults"]["title"] == (
        "Radius of gyration (total and around axes)"
    )
    assert payload["defaults"]["xlabel"] == "Time (ps)"
    # The empty declared default is filled from the file header.
    assert payload["defaults"]["ylabel"] == "Rg (nm)"
    # A declared default with no metadata counterpart is kept untouched.
    assert payload["defaults"]["begin"] == "5"
    assert "columns" not in payload["defaults"]


#: The declared defaults the route hands to ``inspection_payload``: the names the
#: inspectable file metadata may fill, all empty because argparse declares none.
DECLARED = {"title": "", "xlabel": "", "ylabel": "", "legends": ""}


def test_xvg_combine_offers_the_time_column_and_ticks_it_for_the_first_file():
    """``xvg_combine`` reads ``-c`` per file; file 0 also copies the time axis."""
    files = [_fixture("xvg", "gyrate.xvg"), _fixture("xvg", "rmsd.xvg")]

    payload = inspect.inspection_payload("xvg_combine", files, DECLARED)

    assert payload["columns_mode"] == "series"
    first, second = payload["files"]
    assert first["name"] == "gyrate.xvg"
    assert second["name"] == "rmsd.xvg"
    assert [column["index"] for column in first["columns"]] == [0, 1, 2, 3, 4]
    assert first["columns"][0] == {
        "index": 0,
        "label": "Time (ps)",
        "selected": True,
    }
    assert [column["index"] for column in second["columns"]] == [0, 1]
    assert second["columns"][0]["label"] == "Time (ps)"
    assert second["columns"][0]["selected"] is False
    assert second["columns"][1]["selected"] is True
    assert payload["defaults"]["columns"] == [["0,1"], ["1"]]
    # DIT expects one legend per copied data column, i.e. the ticked count minus
    # the time column of the first file.
    assert payload["defaults"]["legends"] == ["Rg", "RMSD (nm)"]


def test_xvg_show_scatter_defaults_to_one_legend_per_file():
    """A scatter legend names a file (DIT's count), not one of its columns."""
    single = inspect.inspection_payload(
        "xvg_show_scatter", [_fixture("xvg", "gyrate.xvg")], DECLARED
    )
    assert single["defaults"]["legends"] == ["gyrate"]

    both = inspect.inspection_payload(
        "xvg_show_scatter",
        [_fixture("xvg", "gyrate.xvg"), _fixture("xvg", "rmsd.xvg")],
        DECLARED,
    )
    assert len(both["defaults"]["legends"]) == len(both["files"]) == 2
    assert both["defaults"]["legends"] == ["gyrate", "rmsd"]


def test_the_plotting_commands_keep_their_inspect_columns_and_modes():
    """The combine branch must not disturb the established plotting payloads."""
    files = [_fixture("xvg", "gyrate.xvg"), _fixture("xvg", "rmsd.xvg")]

    compare = inspect.inspection_payload("xvg_compare", files, DECLARED)
    assert compare["columns_mode"] == "series"
    assert [
        column["index"] for column in compare["files"][0]["columns"]
    ] == [1, 2, 3, 4]
    assert compare["defaults"]["columns"] == [["1"], ["1"]]
    assert compare["defaults"]["legends"] == ["Rg", "RMSD (nm)"]

    scatter = inspect.inspection_payload("xvg_show_scatter", files, DECLARED)
    assert scatter["columns_mode"] == "xy"
    assert scatter["defaults"]["columns"] == [["1,2"]]
    assert scatter["files"][0]["columns"][0] == {
        "index": 0,
        "label": "Time (ps)",
        "selected": False,
    }
    assert scatter["defaults"]["legends"] == ["gyrate", "rmsd"]

    show = inspect.inspection_payload("xvg_show", files[:1], DECLARED)
    assert show["columns_mode"] == "none"
    assert [column["index"] for column in show["files"][0]["columns"]] == [1, 2, 3, 4]
    assert "columns" not in show["defaults"]
    assert "legends" not in show["defaults"]
    assert show["defaults"]["title"] == (
        "Radius of gyration (total and around axes)"
    )
