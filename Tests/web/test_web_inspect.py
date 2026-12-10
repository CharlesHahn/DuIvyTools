"""
Test cases for web/inspect.py, the header reader behind ``POST /api/inspect``.

The module is pure: every parser takes an iterable of lines, so the tests feed it
fixture text instead of reaching a real file wherever the parser itself is under
test. ``inspection_payload`` is exercised against the repository fixtures, the
same way the route calls it, with the real ``CommandSpec`` and the real declared
defaults of ``core.COMMANDS`` so that the auto-fill contract cannot drift from
the form.

``Tests/web/__init__.py`` makes this directory the ``web`` package under pytest,
which shadows the DIT ``web`` package, so the two modules are loaded by path
under private aliases -- the same trick ``test_web_core.py`` uses. Both only use
absolute imports, so they load standalone.

Written for DuIvyTools unit testing.
"""

import importlib.util
import os
import shutil
import sys
from types import SimpleNamespace

# --------------------------------------------------------------------------- #
# Module loading: the real ``web/inspect.py`` and ``web/core.py`` by path
# --------------------------------------------------------------------------- #

SRC_PATH = os.path.realpath(
    os.path.join(os.path.dirname(__file__), "..", "..", "DuIvyTools", "DuIvyTools")
)
if SRC_PATH not in sys.path:
    sys.path.insert(0, SRC_PATH)


def _load(name, filename):
    """Load one web module under a private alias and return it."""
    spec = importlib.util.spec_from_file_location(
        name, os.path.join(SRC_PATH, "web", filename)
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


inspect = _load("dit_web_inspect", "inspect.py")
core = _load("dit_web_core_inspect_contract", "core.py")

FIXTURES = os.path.realpath(os.path.join(os.path.dirname(__file__), "..", "fixtures"))


def _fixture(*parts):
    """Absolute path of one repository fixture file."""
    return os.path.join(FIXTURES, *parts)


def _lines(*parts):
    """The lines of one fixture file, decoded like the module reads them."""
    with open(_fixture(*parts), "r", encoding=inspect.READ_ENCODING) as handle:
        return handle.readlines()


def _declared(command):
    """The declared defaults the route hands to ``inspection_payload``."""
    return {
        param.name: "" if param.default is None else str(param.default)
        for param in core.COMMANDS[command].params
    }


def _payload(command, files, groups=None, spec=True, param_defaults=None):
    """Call ``inspection_payload`` the same way ``app._inspect_payload`` does.

    ``spec=False`` exercises the module's own fallback policy, which is what a
    direct caller without a command catalogue gets.
    """
    return inspect.inspection_payload(
        command,
        list(files),
        _declared(command) if param_defaults is None else param_defaults,
        spec=core.COMMANDS[command] if spec else None,
        groups=groups,
    )


def _names(payload):
    """The basenames of the readable files, in payload order."""
    return [entry["name"] for entry in payload["files"]]


#: The file derived members a validation error must suppress. Declared defaults
#: such as ``xshrink`` stay: they belong to the argparse schema, not the file.
_LABEL_MEMBERS = frozenset({"title", "xlabel", "ylabel", "zlabel", "legends"})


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
    assert header.first_x == "0"
    assert header.last_x == "40000"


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


def test_xpm_header_yields_the_title_legend_type_and_shape():
    """The xpm comments provide the labels; the shape line the matrix shape."""
    header = inspect._parse_xpm(_lines("xpm", "gibbs.xpm"))

    assert header.kind == "xpm"
    assert header.title == "Gibbs Energy Landscape"
    assert header.xlabel == "PC1"
    assert header.ylabel == "PC2"
    assert header.legends == ("G (kJ/mol)",)
    assert header.rows == 32
    assert header.xpm_width == 32
    assert header.xpm_type == "Continuous"


def test_ndx_header_yields_the_group_names_and_atom_counts():
    """A group name line starts a group; its integer tokens are its atoms."""
    header = inspect._parse_ndx(
        [
            "[ System ]\n",
            "   1    2    3\n",
            "   4\n",
            "\n",
            "[ Protein ]\n",
            "  10   11\n",
        ]
    )

    assert header.kind == "ndx"
    assert header.ndx_groups == (("System", 4), ("Protein", 2))


def test_a_single_column_xvg_has_no_tickable_columns():
    """With x only there is no y column, so the panel has nothing to tick."""
    header = inspect._parse_xvg(["@ title \"x only\"\n", "0\n", "5\n"])

    assert header.column_count == 1
    assert inspect._columns_payload(header, ()) == []


# --------------------------------------------------------------------------- #
# xvg auto-fill contract
# --------------------------------------------------------------------------- #


def test_xvg_show_fills_the_header_and_every_data_column_legend():
    """``xvg_show`` draws all columns, so every data column gets a legend."""
    payload = _payload("xvg_show", [_fixture("xvg", "gyrate.xvg")])

    assert payload["columns_mode"] == "none"
    assert payload["errors"] == []
    defaults = payload["defaults"]
    assert defaults["title"] == "Radius of gyration (total and around axes)"
    assert defaults["xlabel"] == "Time (ps)"
    assert defaults["ylabel"] == "Rg (nm)"
    assert defaults["legends"] == ["Rg", "Rg_X", "Rg_Y", "Rg_Z"]
    assert "columns" not in defaults
    # The panel still offers every data column, even though ``-c`` is absent.
    assert [column["index"] for column in payload["files"][0]["columns"]] == [
        1,
        2,
        3,
        4,
    ]


def test_xvg_show_names_a_legendless_column_after_the_y_label():
    """``rmsd.xvg`` carries no legend, so its single column is the y label."""
    payload = _payload("xvg_show", [_fixture("xvg", "rmsd.xvg")])

    assert payload["defaults"]["legends"] == ["RMSD (nm)"]
    assert payload["defaults"]["title"] == "RMSD"


def test_xvg_compare_fills_one_suffixed_legend_per_selected_column():
    """``-l`` names every drawn series as ``<column> - <basename>``."""
    files = [_fixture("xvg", "gyrate.xvg"), _fixture("xvg", "rmsd.xvg")]

    payload = _payload("xvg_compare", files)

    assert payload["columns_mode"] == "series"
    assert payload["defaults"]["columns"] == [["1"], ["1"]]
    assert [column["index"] for column in payload["files"][0]["columns"]] == [
        1,
        2,
        3,
        4,
    ]
    assert payload["defaults"]["legends"] == [
        "Rg - gyrate.xvg",
        "RMSD (nm) - rmsd.xvg",
    ]
    # The CLI supplies its own title, so the form must leave the field empty.
    assert "title" not in payload["defaults"]
    # A shared x label is filled; the y labels disagree and must stay blank.
    assert payload["defaults"]["xlabel"] == "Time (ps)"
    assert "ylabel" not in payload["defaults"]


def test_xvg_compare_keeps_labels_that_every_file_agrees_on():
    """Two hbond files share their header, so both labels are safe to fill."""
    files = [_fixture("xvg", "bar_0_0.xvg"), _fixture("xvg", "bar_0_1.xvg")]

    defaults = _payload("xvg_compare", files)["defaults"]

    assert defaults["xlabel"] == "Time (ps)"
    assert defaults["ylabel"] == "Number"
    assert defaults["legends"] == [
        "Hydrogen bonds - bar_0_0.xvg",
        "Hydrogen bonds - bar_0_1.xvg",
    ]
    assert "title" not in defaults


def test_xvg_show_distribution_fills_only_the_legends_and_the_bin():
    """The CLI hard codes the distribution labels, so the form keeps them empty."""
    files = [_fixture("xvg", "gyrate.xvg"), _fixture("xvg", "rmsd.xvg")]

    defaults = _payload("xvg_show_distribution", files)["defaults"]

    assert defaults["legends"] == [
        "Rg - gyrate.xvg",
        "RMSD (nm) - rmsd.xvg",
    ]
    assert defaults["additional_list"] == "100"
    assert "title" not in defaults
    assert "xlabel" not in defaults
    assert "ylabel" not in defaults
    assert defaults["columns"] == [["1"], ["1"]]


def test_xvg_box_compare_suffixes_each_selected_column_like_the_cli():
    """``xvg_box_compare`` labels a violin ``<column> - <basename>`` too."""
    files = [_fixture("xvg", "gyrate.xvg"), _fixture("xvg", "rmsd.xvg")]

    payload = _payload("xvg_box_compare", files)
    defaults = payload["defaults"]

    assert defaults["columns"] == [["1"], ["1"]]
    assert defaults["legends"] == [
        "Rg - gyrate.xvg",
        "RMSD (nm) - rmsd.xvg",
    ]
    assert defaults["xlabel"] == "Time (ps)"
    assert "title" not in defaults
    assert "ylabel" not in defaults


def test_xvg_show_stack_ticks_the_layers_not_the_total_or_the_separator():
    """A dssp stack starts on the five structure layers, excluding the bookkeeping."""
    payload = _payload("xvg_show_stack", [_fixture("xvg", "dssp_sc.xvg")])

    defaults = payload["defaults"]
    assert defaults["columns"] == [["2,3,4,5,6"]]
    assert defaults["legends"] == ["Coil", "B-Sheet", "B-Bridge", "Bend", "Turn"]
    # The CLI derives the title and both labels itself.
    assert "title" not in defaults
    assert "xlabel" not in defaults
    assert "ylabel" not in defaults

    columns = payload["files"][0]["columns"]
    selected = {column["index"]: column["selected"] for column in columns}
    assert selected[1] is False  # Structure
    assert selected[7] is False  # Chain_Separator
    assert all(selected[index] for index in range(2, 7))


def test_xvg_show_stack_keeps_every_column_of_a_generic_file():
    """A file with no layer names keeps the generic all-columns fallback."""
    payload = _payload("xvg_show_stack", [_fixture("xvg", "gyrate.xvg")])

    assert payload["defaults"]["columns"] == [["1,2,3,4"]]
    assert payload["defaults"]["legends"] == ["Rg", "Rg_X", "Rg_Y", "Rg_Z"]


def test_xvg_show_scatter_ticks_two_distinct_columns_per_file():
    """A scatter never repeats one column and names its axes after the selection."""
    files = [_fixture("xvg", "gyrate.xvg"), _fixture("xvg", "rmsd.xvg")]

    payload = _payload("xvg_show_scatter", files)

    assert payload["columns_mode"] == "xy"
    assert payload["defaults"]["columns"] == [["1,2"], ["0,1"]]
    assert payload["defaults"]["legends"] == ["gyrate", "rmsd"]
    # Both files carry a different title, so the shared title stays empty.
    assert "title" not in payload["defaults"]
    # The axis labels follow the selection of the first file.
    assert payload["defaults"]["xlabel"] == "Rg"
    assert payload["defaults"]["ylabel"] == "Rg_X"
    assert "zlabel" not in payload["defaults"]
    offered = payload["files"][0]["columns"]
    assert [column["index"] for column in offered] == [0, 1, 2, 3, 4]
    assert [column["selected"] for column in offered] == [
        False,
        True,
        True,
        False,
        False,
    ]


def test_xvg_show_scatter_uses_the_x_axis_for_a_single_data_column():
    """``rmsd.xvg`` has one data column, so its scatter pair is ``0,1``."""
    payload = _payload("xvg_show_scatter", [_fixture("xvg", "rmsd.xvg")])

    assert payload["defaults"]["columns"] == [["0,1"]]
    assert payload["defaults"]["xlabel"] == "Time (ps)"
    assert payload["defaults"]["ylabel"] == "RMSD (nm)"
    assert payload["defaults"]["title"] == "RMSD"
    columns = payload["files"][0]["columns"]
    assert [column["index"] for column in columns] == [0, 1]
    assert all(column["selected"] for column in columns)


def test_xvg_show_scatter_disambiguates_a_repeated_basename(tmp_path):
    """Two same-named files in different directories keep distinct legends."""
    first_dir = tmp_path / "run_a"
    second_dir = tmp_path / "run_b"
    first_dir.mkdir()
    second_dir.mkdir()
    first = first_dir / "same.xvg"
    second = second_dir / "same.xvg"
    shutil.copyfile(_fixture("xvg", "gyrate.xvg"), first)
    shutil.copyfile(_fixture("xvg", "gyrate.xvg"), second)

    payload = _payload("xvg_show_scatter", [str(first), str(second)])

    assert payload["defaults"]["legends"] == ["run_a/same", "run_b/same"]
    assert payload["defaults"]["title"] == (
        "Radius of gyration (total and around axes)"
    )


def test_xvg_ave_bar_names_one_legend_per_file_group():
    """``-l`` is one label per group; the group's first file supplies it."""
    groups = [
        [_fixture("xvg", "bar_0_0.xvg"), _fixture("xvg", "bar_0_1.xvg")],
        [_fixture("xvg", "bar_1_0.xvg"), _fixture("xvg", "bar_1_1.xvg")],
    ]

    payload = _payload("xvg_ave_bar", [groups[0][0]], groups=groups)

    defaults = payload["defaults"]
    assert defaults["legends"] == ["bar_0_0.xvg", "bar_1_0.xvg"]
    # ``-al`` is one X tick label per selected column, not per group.
    assert defaults["additional_list"] == ["Hydrogen bonds"]
    assert defaults["columns"] == [["1"]]
    assert defaults["xlabel"] == "Time (ps)"
    assert "title" not in defaults
    assert "ylabel" not in defaults
    # A direct caller may hand in only the first file; the group scan still
    # proves that every file carries the same headers.
    assert _names(payload) == ["bar_0_0.xvg"]


def test_xvg_ave_bar_shared_columns_are_uniform_for_identical_files():
    """Identical headers keep the first data column as the only default."""
    groups = [
        [_fixture("xvg", "bar_0_0.xvg"), _fixture("xvg", "bar_0_1.xvg")],
        [_fixture("xvg", "bar_1_0.xvg"), _fixture("xvg", "bar_1_1.xvg")],
    ]
    files = [path for group in groups for path in group]

    payload = _payload("xvg_ave_bar", files, groups=groups)
    columns = payload["shared_columns"]

    assert [column["index"] for column in columns] == [1, 2]
    assert all(
        column["consistent"]
        and column["present_in"] == 4
        and column["total"] == 4
        for column in columns
    )
    assert columns[0]["label"] == "Hydrogen bonds"
    assert columns[0]["labels"] == {
        "bar_0_0.xvg": "Hydrogen bonds",
        "bar_0_1.xvg": "Hydrogen bonds",
        "bar_1_0.xvg": "Hydrogen bonds",
        "bar_1_1.xvg": "Hydrogen bonds",
    }
    assert payload["defaults"]["columns"] == [["1"]]
    assert payload["defaults"]["additional_list"] == ["Hydrogen bonds"]
    assert "warnings" not in payload


def test_xvg_ave_bar_shared_columns_flag_different_quantities():
    """Index 1 is Rg in one file and RMSD in another, so it is not ticked."""
    groups = [
        [_fixture("xvg", "gyrate.xvg"), _fixture("xvg", "rmsd.xvg")],
        [_fixture("xvg", "rmsd.xvg")],
    ]
    files = [path for group in groups for path in group]

    payload = _payload("xvg_ave_bar", files, groups=groups)
    shared = {column["index"]: column for column in payload["shared_columns"]}

    assert shared[1]["consistent"] is False
    assert shared[1]["present_in"] == 3
    assert shared[1]["total"] == 3
    assert shared[1]["label"] == "Rg"
    assert shared[1]["labels"] == {
        "gyrate.xvg": "Rg",
        "rmsd.xvg": "RMSD (nm)",
    }
    assert shared[1]["files"] == ["gyrate.xvg", "rmsd.xvg"]
    assert payload["defaults"]["columns"] == []
    assert "additional_list" not in payload["defaults"]
    assert payload["warnings"] == [{"message": inspect.COLUMN_HEADER_WARNING}]


def test_xvg_ave_bar_shared_columns_mark_a_column_missing_from_a_file():
    """A column that only some files carry is disabled, never guessed."""
    groups = [
        [_fixture("xvg", "gyrate.xvg"), _fixture("xvg", "rmsd.xvg")],
        [_fixture("xvg", "rmsd.xvg")],
    ]
    files = [path for group in groups for path in group]

    payload = _payload("xvg_ave_bar", files, groups=groups)
    shared = {column["index"]: column for column in payload["shared_columns"]}

    assert shared[2]["present_in"] == 1
    assert shared[2]["total"] == 3
    assert shared[2]["consistent"] is True
    assert shared[2]["files"] == ["gyrate.xvg"]
    # Only index 1 exists in every file, but it names different quantities, so
    # no safe default exists and the form asks the user instead.
    assert all(
        column["present_in"] < column["total"] or not column["consistent"]
        for column in payload["shared_columns"]
    )
    assert payload["defaults"]["columns"] == []
    assert inspect.COLUMN_HEADER_WARNING in [
        warning["message"] for warning in payload["warnings"]
    ]


def test_xvg_ave_bar_blanks_labels_when_the_group_scan_is_capped(monkeypatch):
    """A partial comparison cannot prove that every file agrees."""
    monkeypatch.setattr(inspect, "MAX_INSPECT_FILES", 1)
    groups = [
        [
            _fixture("xvg", "bar_0_0.xvg"),
            _fixture("xvg", "bar_0_1.xvg"),
            _fixture("xvg", "bar_1_0.xvg"),
        ]
    ]

    payload = _payload("xvg_ave_bar", [groups[0][0]], groups=groups)

    assert payload["defaults"]["legends"] == ["bar_0_0.xvg"]
    assert "xlabel" not in payload["defaults"]


def test_xvg_ave_bar_without_group_rows_still_offers_the_first_group():
    """A direct caller without the grouped rows gets the first group's legend."""
    payload = _payload("xvg_ave_bar", [_fixture("xvg", "bar_0_0.xvg")])

    assert payload["defaults"]["legends"] == ["bar_0_0.xvg"]


def test_xvg_combine_copies_the_first_file_xlabel_and_data_legends():
    """Its output x axis is the first ticked column, here the time column."""
    files = [_fixture("xvg", "gyrate.xvg"), _fixture("xvg", "rmsd.xvg")]

    payload = _payload("xvg_combine", files)
    defaults = payload["defaults"]

    assert defaults["columns"] == [["0,1"], ["1"]]
    assert defaults["legends"] == ["Rg", "RMSD (nm)"]
    assert defaults["xlabel"] == "Time (ps)"
    assert "title" not in defaults
    assert "ylabel" not in defaults
    first = payload["files"][0]["columns"]
    assert [column["index"] for column in first] == [0, 1, 2, 3, 4]
    assert first[0] == {"index": 0, "label": "Time (ps)", "selected": True}
    second = payload["files"][1]["columns"]
    assert [column["index"] for column in second] == [0, 1]
    assert [column["selected"] for column in second] == [False, True]


def test_xvg_rama_fills_no_label_and_accepts_a_real_rama_file():
    """The CLI supplies ``$phi$`` / ``$psi$``, so the form keeps its labels empty."""
    payload = _payload("xvg_rama", [_fixture("xvg", "rama.xvg")])

    assert payload["errors"] == []
    assert payload["columns_mode"] == "none"
    assert payload["defaults"] == {}


# --------------------------------------------------------------------------- #
# xvg validation
# --------------------------------------------------------------------------- #


def test_xvg_rama_rejects_a_file_with_the_wrong_column_count():
    """Five data columns cannot be a ``gmx rama`` file."""
    path = _fixture("xvg", "gyrate.xvg")

    payload = _payload("xvg_rama", [path])

    assert len(payload["errors"]) == 1
    error = payload["errors"][0]
    assert error["path"] == path
    assert "3 columns" in error["message"]
    assert "gyrate.xvg" in error["message"]
    assert payload["defaults"] == {}


def test_xvg_rama_rejects_three_columns_that_are_not_phi_and_psi():
    """Three columns with the wrong titles are a different xvg, not a rama file."""
    path = _fixture("xvg", "bar_0_0.xvg")

    payload = _payload("xvg_rama", [path])

    assert len(payload["errors"]) == 1
    message = payload["errors"][0]["message"]
    assert "Phi" in message and "Psi" in message
    assert "Time (ps)" in message
    assert payload["defaults"] == {}


# --------------------------------------------------------------------------- #
# xpm auto-fill and validation
# --------------------------------------------------------------------------- #


def test_xpm_show_fills_the_xpm_header_and_the_legend_as_zlabel():
    """The xpm header provides all four labels; the legend is the colorbar title."""
    payload = _payload("xpm_show", [_fixture("xpm", "gibbs.xpm")])

    assert payload["kind"] == "xpm"
    defaults = payload["defaults"]
    assert defaults["title"] == "Gibbs Energy Landscape"
    assert defaults["xlabel"] == "PC1"
    assert defaults["ylabel"] == "PC2"
    assert defaults["zlabel"] == "G (kJ/mol)"
    assert "legends" not in defaults


def test_the_xpm_conversion_commands_fill_the_first_header_labels():
    """``xpm2csv`` / ``xpm2dat`` declare no title; the three labels are filled."""
    for command in ("xpm2csv", "xpm2dat"):
        defaults = _payload(command, [_fixture("xpm", "gibbs.xpm")])["defaults"]

        assert defaults["xlabel"] == "PC1"
        assert defaults["ylabel"] == "PC2"
        assert defaults["zlabel"] == "G (kJ/mol)"
        assert "title" not in defaults


def test_xpm_diff_rejects_two_matrices_of_different_shapes():
    """The CLI cannot subtract a 32x32 matrix from a 130x130 one."""
    paths = [_fixture("xpm", "gibbs.xpm"), _fixture("xpm", "dccm.xpm")]

    payload = _payload("xpm_diff", paths)

    assert len(payload["errors"]) == 1
    message = payload["errors"][0]["message"]
    assert "32x32" in message and "130x130" in message
    assert "gibbs.xpm" in message and "dccm.xpm" in message
    assert not _LABEL_MEMBERS & set(payload["defaults"])


def test_xpm_diff_rejects_a_discrete_matrix():
    """Only two Continuous xpm files can be subtracted."""
    paths = [_fixture("xpm", "gibbs.xpm"), _fixture("xpm", "hbond.xpm")]

    payload = _payload("xpm_diff", paths)

    assert len(payload["errors"]) == 1
    message = payload["errors"][0]["message"]
    assert "Continuous" in message
    assert "Discrete" in message


def test_xpm_diff_accepts_two_matching_continuous_matrices():
    """The labels come from the first xpm; the CLI supplies its own title."""
    path = _fixture("xpm", "gibbs.xpm")

    payload = _payload("xpm_diff", [path, path])

    assert payload["errors"] == []
    defaults = payload["defaults"]
    assert defaults["xlabel"] == "PC1"
    assert defaults["ylabel"] == "PC2"
    assert defaults["zlabel"] == "G (kJ/mol)"
    assert "title" not in defaults


def test_xpm_merge_rejects_a_type_mismatch_and_a_shape_mismatch():
    """A Discrete matrix cannot be merged with a Continuous one."""
    mismatch = _payload(
        "xpm_merge", [_fixture("xpm", "gibbs.xpm"), _fixture("xpm", "hbond.xpm")]
    )
    assert any("same type" in error["message"] for error in mismatch["errors"])
    assert not _LABEL_MEMBERS & set(mismatch["defaults"])

    shape = _payload(
        "xpm_merge", [_fixture("xpm", "gibbs.xpm"), _fixture("xpm", "dccm.xpm")]
    )
    assert len(shape["errors"]) == 1
    assert "same shape" in shape["errors"][0]["message"]


def test_xpm_merge_accepts_two_matching_matrices():
    """Two identical inputs are compatible; labels come from the first."""
    path = _fixture("xpm", "gibbs.xpm")

    payload = _payload("xpm_merge", [path, path])

    assert payload["errors"] == []
    assert payload["defaults"]["xlabel"] == "PC1"
    assert payload["defaults"]["zlabel"] == "G (kJ/mol)"
    assert "title" not in payload["defaults"]


# --------------------------------------------------------------------------- #
# ndx / dat extra members
# --------------------------------------------------------------------------- #


def test_inspect_reports_the_ndx_groups_used_by_find_center():
    """The group dropdown needs the name and atom count of every index group."""
    payload = _payload(
        "find_center",
        [_fixture("gro", "test.gro"), _fixture("ndx", "index.ndx")],
    )

    assert payload["errors"] == []
    groups = payload["ndx_groups"]
    assert len(groups) == 26
    assert groups[0] == {"id": 0, "name": "System", "count": 50435}
    assert groups[1] == {"id": 1, "name": "Protein", "count": 1125}
    assert [group["id"] for group in groups] == list(range(len(groups)))


def test_inspect_reports_the_ndx_groups_used_by_ndx_split():
    """``ndx_split`` reads the same group list from one index file."""
    payload = _payload("ndx_split", [_fixture("ndx", "hbond.ndx")])

    assert [group["name"] for group in payload["ndx_groups"]] == [
        "Protein",
        "1ZIN",
        "1ZIN",
        "hbonds_Protein-1ZIN",
    ]
    assert [group["count"] for group in payload["ndx_groups"]] == [
        1125,
        31,
        31,
        12,
    ]


def test_inspect_reports_the_dssp_matrix_shape():
    """``dssp`` reads one symbol line per frame and one residue per character."""
    payload = _payload("dssp", [_fixture("dssp", "2023dssp.dat")])

    assert payload["dat_shape"] == {"frames": 10001, "residues": 932}


def test_the_dssp_ascii_dump_is_not_read_as_a_cpptraj_dat_table():
    """``dssp`` reads a GROMACS ascii dump, not cpptraj columns.

    The cpptraj column reader would see one text token per line and could reject
    the file (or invent a column the form never shows). Only ``dat_shape`` reads
    it, so the file entry carries no column model and no derived legend.
    """
    payload = _payload("dssp", [_fixture("dssp", "2023dssp.dat")])

    assert payload["errors"] == []
    entry = payload["files"][0]
    assert entry["rows"] == 0
    assert entry["columns"] == []
    assert "columns" not in payload["defaults"]
    assert "legends" not in payload["defaults"]


def test_inspect_reports_the_dccm_matrix_shape():
    """``dccm_ascii`` reads a square matrix dumped as three numbers per row."""
    payload = _payload("dccm_ascii", [_fixture("dccm", "covapic.dat")])

    assert payload["dat_shape"] == {"rows": 50700, "residues": 130}


def test_the_dccm_ascii_dump_is_not_read_as_a_cpptraj_dat_table():
    """The three-number dccm dump must not be classified as a cpptraj table."""
    payload = _payload("dccm_ascii", [_fixture("dccm", "covapic.dat")])

    assert payload["errors"] == []
    assert payload["files"][0]["columns"] == []
    assert "columns" not in payload["defaults"]
    assert "legends" not in payload["defaults"]


def test_the_cpptraj_dat_reader_stays_on_for_the_dat_commands(tmp_path):
    """The command decides whether a dat file is parsed as a cpptraj table."""
    path = tmp_path / "series.dat"
    path.write_text("#Frame rmsd\n1 0.1\n2 0.2\n", encoding="utf-8")

    header, message = inspect._inspect_file(str(path), "dat_show")
    assert message == ""
    assert header.dat_kind == inspect.DAT_KIND_SERIES
    # A direct test caller without a command keeps the cpptraj reader.
    assert inspect._inspect_file(str(path))[0].dat_kind == inspect.DAT_KIND_SERIES
    # dssp only reads the shape, so the column reader never runs there.
    header, message = inspect._inspect_file(str(path), "dssp")
    assert message == ""
    assert header.kind == "dat"
    assert header.rows == 0
    assert header.column_count == 0


def test_a_command_without_ndx_or_dat_input_adds_neither_member():
    """The extra members are additive, not a new shape every payload must carry."""
    payload = _payload("xvg_show", [_fixture("xvg", "gyrate.xvg")])

    assert "ndx_groups" not in payload
    assert "dat_shape" not in payload
    assert "warnings" not in payload


# --------------------------------------------------------------------------- #
# xvg_energy_compute warnings
# --------------------------------------------------------------------------- #


def test_xvg_energy_compute_accepts_three_matching_energy_files():
    """The three repository energy files share header, rows and time axis."""
    paths = [
        _fixture("xvg", "prolig_energy.xvg"),
        _fixture("xvg", "pro_energy.xvg"),
        _fixture("xvg", "lig_energy.xvg"),
    ]

    payload = _payload("xvg_energy_compute", paths)

    assert payload["errors"] == []
    assert "warnings" not in payload


def test_xvg_energy_compute_warns_about_mismatched_headers_and_rows():
    """The mismatch is reported as a warning; it does not block adding files."""
    paths = [
        _fixture("xvg", "prolig_energy.xvg"),
        _fixture("xvg", "pro_energy.xvg"),
        _fixture("xvg", "rmsd.xvg"),
    ]

    payload = _payload("xvg_energy_compute", paths)

    assert payload["errors"] == []
    messages = [warning["message"] for warning in payload["warnings"]]
    assert any("column titles" in message for message in messages)
    assert any("number of rows" in message for message in messages)


def test_xvg_energy_compute_warns_while_the_third_file_is_missing():
    """Two files are a warning, not an error: the user is still choosing."""
    paths = [
        _fixture("xvg", "prolig_energy.xvg"),
        _fixture("xvg", "pro_energy.xvg"),
    ]

    payload = _payload("xvg_energy_compute", paths)

    assert payload["errors"] == []
    assert "three xvg files" in payload["warnings"][0]["message"]


def test_xvg_ave_bar_leaves_a_disagreeing_xlabel_blank(tmp_path):
    """Every file of every group must agree before a shared label is filled."""
    copied = tmp_path / "bar_0_1.xvg"
    text = open(_fixture("xvg", "bar_0_1.xvg"), encoding="utf-8").read()
    copied.write_text(text.replace('"Time (ps)"', '"Frame"'), encoding="utf-8")
    groups = [
        [_fixture("xvg", "bar_0_0.xvg"), str(copied)],
        [_fixture("xvg", "bar_1_0.xvg"), _fixture("xvg", "bar_1_1.xvg")],
    ]

    payload = _payload("xvg_ave_bar", [groups[0][0]], groups=groups)

    assert payload["errors"] == []
    assert "xlabel" not in payload["defaults"]


def test_shared_column_names_ignore_case_and_extra_spaces():
    """``Rg`` and `` rg `` are the same name; the first spelling is shown."""
    wide = inspect.FileHeader(kind="xvg", column_count=2, legends=("Rg",))
    other = inspect.FileHeader(kind="xvg", column_count=2, legends=("  rg ",))

    columns = inspect._shared_columns([("a.xvg", wide), ("b.xvg", other)])

    assert columns[0]["consistent"] is True
    assert columns[0]["label"] == "Rg"


def test_shared_headers_with_one_safe_common_column_still_default_it():
    """Only the common, consistent index is a safe default; the rest is missing."""
    wide = inspect.FileHeader(
        kind="xvg", column_count=4, legends=("Rg", "Rg\\sX\\N", "Rg\\sY\\N")
    )
    narrow = inspect.FileHeader(kind="xvg", column_count=2, legends=("Rg",))

    columns = inspect._shared_columns([("wide.xvg", wide), ("narrow.xvg", narrow)])

    assert [column["index"] for column in columns] == [1, 2, 3]
    assert columns[1]["present_in"] == 1
    assert columns[1]["total"] == 2
    assert inspect._shared_column_selection(columns) == (1,)
    assert inspect._shared_column_titles(columns, (1,)) == ["Rg"]


# --------------------------------------------------------------------------- #
# Policy resolution
# --------------------------------------------------------------------------- #

def test_a_spec_without_a_suffix_keeps_the_plain_column_labels():
    """``legend_suffix`` changes the legend without touching the column labels."""
    spec = SimpleNamespace(
        legend_scope="per_column",
        legend_suffix=False,
        auto_title=False,
        auto_xlabel=False,
        auto_ylabel=False,
        label_mode="none",
    )

    payload = inspect.inspection_payload(
        "xvg_compare",
        [_fixture("xvg", "gyrate.xvg"), _fixture("xvg", "rmsd.xvg")],
        _declared("xvg_compare"),
        spec=spec,
    )

    assert payload["defaults"]["legends"] == ["Rg", "RMSD (nm)"]


def test_the_explicit_no_label_rules_win_over_a_permissive_spec():
    """A distribution never shows a file title, even if a spec says it may."""
    spec = SimpleNamespace(
        legend_scope="per_column",
        legend_suffix=True,
        auto_title=True,
        auto_xlabel=True,
        auto_ylabel=True,
        label_mode="file",
    )

    payload = inspect.inspection_payload(
        "xvg_show_distribution",
        [_fixture("xvg", "gyrate.xvg"), _fixture("xvg", "rmsd.xvg")],
        _declared("xvg_show_distribution"),
        spec=spec,
    )

    defaults = payload["defaults"]
    assert defaults["legends"] == [
        "Rg - gyrate.xvg",
        "RMSD (nm) - rmsd.xvg",
    ]
    assert not frozenset({"title", "xlabel", "ylabel", "zlabel"}) & set(defaults)



def test_the_spec_policy_overrides_the_module_fallback():
    """A spec with every auto-fill switch off produces no file derived default."""
    spec = SimpleNamespace(
        legend_scope="none",
        legend_suffix=False,
        auto_title=False,
        auto_xlabel=False,
        auto_ylabel=False,
        label_mode="none",
    )

    payload = inspect.inspection_payload(
        "xvg_show",
        [_fixture("xvg", "gyrate.xvg")],
        _declared("xvg_show"),
        spec=spec,
    )

    assert "title" not in payload["defaults"]
    assert "xlabel" not in payload["defaults"]
    assert "ylabel" not in payload["defaults"]
    assert "legends" not in payload["defaults"]


def test_a_command_without_a_spec_uses_the_fallback_policy():
    """Callers that only know the command name still get the right auto-fill."""
    payload = _payload("xvg_show", [_fixture("xvg", "gyrate.xvg")], spec=False)

    assert payload["defaults"]["legends"] == ["Rg", "Rg_X", "Rg_Y", "Rg_Z"]
    assert payload["defaults"]["title"] == (
        "Radius of gyration (total and around axes)"
    )


def test_the_old_payload_assembly_contract_is_unchanged():
    """File values still win over declared defaults; unrelated defaults survive."""
    payload = inspect.inspection_payload(
        "xvg_show",
        [_fixture("xvg", "gyrate.xvg")],
        {"title": "cli title", "xlabel": "cli xlabel", "ylabel": "", "begin": "5"},
        spec=core.COMMANDS["xvg_show"],
    )

    assert payload["kind"] == "xvg"
    assert payload["defaults"]["title"] == (
        "Radius of gyration (total and around axes)"
    )
    assert payload["defaults"]["xlabel"] == "Time (ps)"
    assert payload["defaults"]["ylabel"] == "Rg (nm)"
    assert payload["defaults"]["begin"] == "5"
