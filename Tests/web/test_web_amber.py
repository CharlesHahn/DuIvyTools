"""Tests for the three Amber commands the dev branch added to the web layer.

``dat_show`` (cpptraj dat lines), ``dat_matrix`` (cpptraj dat heatmap) and
``agr_show`` (Grace agr lines) are real CLI commands, so the web schema exposes
them like every other plotting command. These tests pin the parts that are
specific to them and that the xvg / xpm tests cannot cover:

* the ``amber`` sidebar group and the three ``CommandSpec`` contracts;
* the dat column model: 0-based original indices, non numeric columns skipped
  without shifting the legends, a hbond table using the row index as X, and a
  matrix refused by ``dat_show`` / required by ``dat_matrix``;
* the Grace model: one ``-c`` unit per set, counted from 1, with the legend of
  each set read from the file;
* the render argv (``-c`` / ``-csv`` / ``-m`` / ``-ip`` / ``-ipf`` / ``-eg`` /
  ``-o``) and the real page / inspect routes.

Every parser is a pure function over fixture lines, so ``_parse_dat`` and
``_parse_agr`` are exercised without opening a file; the payload tests use the
repository fixtures and the real ``inspection_payload`` call the route makes.

No DIT process is started: the routes are driven through ``TestClient`` and the
invalid layouts are read by the tolerant header reader, which must report them as
errors instead of exiting the server.

Written for DuIvyTools unit testing.
"""

from __future__ import annotations

import importlib
import os
import sys
import tempfile
import types

import pytest

# --------------------------------------------------------------------------- #
# Module loading: the real ``web`` package under a private alias
# --------------------------------------------------------------------------- #

SRC_PATH = os.path.realpath(
    os.path.join(os.path.dirname(__file__), "..", "..", "DuIvyTools", "DuIvyTools")
)
if SRC_PATH not in sys.path:
    sys.path.insert(0, SRC_PATH)

# ``Tests/web`` must not shadow the DIT ``web`` package, so the real package is
# registered under a private alias whose ``__path__`` points at the sources.
PACKAGE = "dit_web_amber"
_package = types.ModuleType(PACKAGE)
_package.__path__ = [os.path.join(SRC_PATH, "web")]
sys.modules.setdefault(PACKAGE, _package)

from fastapi.testclient import TestClient  # noqa: E402  (after the path setup)

app_module = importlib.import_module(f"{PACKAGE}.app")
core = importlib.import_module(f"{PACKAGE}.core")
inspect = importlib.import_module(f"{PACKAGE}.inspect")

FIXTURES = os.path.realpath(os.path.join(os.path.dirname(__file__), "..", "fixtures"))
AMBER_FIXTURES = os.path.join(FIXTURES, "amber", "cpptraj")
AMBER_COMMANDS = ("dat_show", "dat_matrix", "agr_show")


def _amber(name):
    """Absolute path of one cpptraj / Grace fixture."""
    return os.path.join(AMBER_FIXTURES, name)


def _declared(command):
    """The declared defaults the route hands to ``inspection_payload``."""
    return {
        param.name: "" if param.default is None else str(param.default)
        for param in core.COMMANDS[command].params
    }


def _payload(command, files):
    """Call ``inspection_payload`` exactly like ``app._inspect_payload``."""
    return inspect.inspection_payload(
        command,
        list(files),
        _declared(command),
        spec=core.COMMANDS[command],
    )


def _lines(path):
    """The lines of one fixture, decoded like the module reads them."""
    with open(path, "r", encoding=inspect.READ_ENCODING) as handle:
        return handle.readlines()


def _columns(entry):
    """``[(index, label, selected)]`` of one payload file entry."""
    return [
        (column["index"], column["label"], column["selected"])
        for column in entry["columns"]
    ]


@pytest.fixture(scope="module")
def mounted():
    """One application and client; every run lands in a throwaway runs root."""
    runs_dir = tempfile.mkdtemp(prefix="dit-web-amber-runs-")
    application = app_module.create_app(runs_dir=runs_dir)
    with TestClient(application) as client:
        yield types.SimpleNamespace(
            client=client, app=application, runs_dir=runs_dir
        )


# --------------------------------------------------------------------------- #
# The catalogue
# --------------------------------------------------------------------------- #


class TestAmberCatalogue:
    """The amber group is a real group in the left column, not a special case."""

    def test_the_group_holds_the_three_commands_in_order(self):
        assert core.COMMANDS_FOR_INPUT["amber"] == AMBER_COMMANDS
        assert core.COMMAND_GROUPS == ("xvg", "xpm", "amber", "other")

    @pytest.mark.parametrize("name", AMBER_COMMANDS)
    def test_every_command_is_a_figure_command_in_the_amber_group(self, name):
        spec = core.COMMANDS[name]

        assert spec.group == "amber"
        assert spec.figure is True
        assert spec.output_kind == "figure+file"
        assert spec.writes_files is True
        assert spec.engines == core.FIGURE_ENGINES
        assert spec.label.strip()
        assert any("\u4e00" <= char <= "\u9fff" for char in spec.label)
        assert spec.example.startswith("dit " + name)

    def test_dat_show_contract(self):
        spec = core.COMMANDS["dat_show"]

        assert spec.input_kinds == ("dat",)
        assert core.input_suffixes_of(spec) == (".dat",)
        assert spec.multi_file is True
        assert spec.columns_scope == "per_file"
        assert spec.legend_scope == "per_column"
        assert spec.legend_suffix is True
        assert spec.auto_title is False
        assert spec.auto_xlabel is True
        assert spec.auto_ylabel is False
        assert spec.label_mode == "file"

    def test_dat_matrix_contract(self):
        spec = core.COMMANDS["dat_matrix"]

        assert spec.input_kinds == ("dat",)
        assert spec.multi_file is False
        assert spec.columns_scope == "none"
        assert spec.legend_scope == "none"
        assert spec.auto_title is False
        assert spec.auto_xlabel is True
        assert spec.auto_ylabel is True
        assert spec.param_modes == {
            "interpolation_fold": ("pcolormesh", "3d", "contour")
        }
        # The CLI does not accept ``imshow`` explicitly: it is the matplotlib
        # default and is selected by leaving the field blank.
        assert set(core._FLAGS["mode"].choices) >= {"pcolormesh", "3d", "contour"}
        mode = next(param for param in spec.params if param.name == "mode")
        assert mode.choices == ("pcolormesh", "3d", "contour")

    def test_agr_show_contract(self):
        spec = core.COMMANDS["agr_show"]

        assert spec.input_kinds == ("agr",)
        assert core.input_suffixes_of(spec) == (".agr", ".xmgr")
        assert spec.multi_file is True
        assert spec.columns_scope == "per_file"
        assert spec.legend_scope == "per_column"
        assert spec.legend_suffix is True
        assert spec.auto_title is True
        assert spec.auto_xlabel is True
        assert spec.auto_ylabel is True

    def test_the_new_suffixes_and_default_commands(self):
        assert core.INPUT_SUFFIXES["agr"] == (".agr", ".xmgr")
        assert core.SUPPORTED_INPUT_KINDS == ("xvg", "xpm", "dat", "agr")
        assert core.default_command("dat") == "dat_show"
        assert core.default_command("agr") == "agr_show"


# --------------------------------------------------------------------------- #
# The dat reader
# --------------------------------------------------------------------------- #


class TestDatHeader:
    """The tolerant header reader mirrors the CLI's four table layouts."""

    def test_standard_1d_reads_its_single_y_column(self):
        header = inspect._parse_dat(_lines(_amber("standard_1d.dat")))

        assert header.kind == "dat"
        assert header.dat_kind == inspect.DAT_KIND_SERIES
        assert header.xlabel == "Frame"
        assert header.rows == 213
        assert header.column_count == 2
        assert header.legends == ("r1",)
        assert header.selectable_columns == (1,)

    def test_a_multi_column_table_offers_every_numeric_y_column(self):
        header = inspect._parse_dat(_lines(_amber("multi_column.dat")))

        assert header.selectable_columns == (1, 2, 3)
        assert header.legends == ("EndToEnd", "ToRef", "Point")
        assert header.dat_kind == inspect.DAT_KIND_SERIES

    def test_a_hbond_string_table_keeps_the_column_slots_and_uses_an_index_x(self):
        header = inspect._parse_dat(_lines(_amber("hbond_table.dat")))

        assert header.dat_kind == inspect.DAT_KIND_TABLE
        assert header.xlabel == "Index"
        assert header.selectable_columns == (3, 4, 5, 6)
        # The string columns keep their slots, so index 3 reads the 4th head.
        assert header.legends == (
            "DonorH",
            "Donor",
            "Frames",
            "Frac",
            "AvgDist",
            "AvgAng",
        )
        assert inspect._column_label(header, 3) == "Frames"
        assert inspect._column_label(header, 6) == "AvgAng"

    def test_the_column_payload_maps_a_gappy_index_to_the_right_label(self):
        header = inspect._parse_dat(_lines(_amber("hbond_table.dat")))
        columns = inspect._columns_payload(header, (3,))

        assert [(column["index"], column["label"]) for column in columns] == [
            (3, "Frames"),
            (4, "Frac"),
            (5, "AvgDist"),
            (6, "AvgAng"),
        ]
        assert [column["selected"] for column in columns] == [True, False, False, False]

    def test_a_fortran_d_exponent_is_numeric(self):
        lines = ["#Frame rmsd\n", "1 1.0D+00\n", "2 2.0D+00\n"]
        header = inspect._parse_dat(lines)

        assert header.selectable_columns == (1,)

    def test_the_dense_and_long_matrices_are_recognised(self):
        dense = inspect._parse_dat(_lines(_amber("matrix_2d.dat")))
        long = inspect._parse_dat(_lines(_amber("matrix_long.dat")))

        assert dense.dat_kind == inspect.DAT_KIND_MATRIX
        assert dense.xlabel == "Frame"
        assert dense.selectable_columns == ()
        assert long.dat_kind == inspect.DAT_KIND_LONG_MATRIX
        assert long.xlabel == "Res"
        assert long.rows == 484
        assert long.legends == ("Res", "HB[UUresmat]")
        assert long.selectable_columns == ()

    @pytest.mark.parametrize(
        "text, fragment",
        [
            ("#F1 F2\n1 2\n3 4\n", "F1/F2"),
            ("#Foo Bar\n1 2\n3 4\n", "noxcol"),
        ],
    )
    def test_a_layout_the_cli_refuses_is_a_web_error(self, tmp_path, text, fragment):
        """A bad dat file becomes an error entry, never a process exit."""
        path = tmp_path / "bad.dat"
        path.write_text(text, encoding="utf-8")

        header, message = inspect._inspect_file(str(path))

        assert header is None
        assert fragment in message

    def test_a_file_without_data_is_an_error(self, tmp_path):
        path = tmp_path / "empty.dat"
        path.write_text("#Frame rmsd\n", encoding="utf-8")

        header, message = inspect._inspect_file(str(path))

        assert header is None
        assert "no data line" in message


class TestDatWithoutNumericColumns:
    """An all-text dat table must not pretend to have a selectable column."""

    TEXT_TABLE = ["#Name Label\n", "a b\n", "c d\n"]

    def test_the_parser_offers_no_selectable_column(self):
        header = inspect._parse_dat(self.TEXT_TABLE)

        assert header.dat_kind == inspect.DAT_KIND_TABLE
        assert header.selectable_columns == ()

    def test_the_column_payload_and_the_default_selection_are_empty(self):
        header = inspect._parse_dat(self.TEXT_TABLE)

        assert inspect._columns_payload(header, ()) == []
        assert inspect._selected_indices("dat_show", "series", header, 0) == ()

    def test_dat_show_reports_the_missing_numeric_y_column(self, tmp_path):
        path = tmp_path / "texts.dat"
        path.write_text("".join(self.TEXT_TABLE), encoding="utf-8")

        payload = _payload("dat_show", [str(path)])

        assert len(payload["errors"]) == 1
        assert "texts.dat" in payload["errors"][0]["message"]
        assert "no numeric Y column" in payload["errors"][0]["message"]
        assert payload["files"][0]["columns"] == []
        defaults = payload["defaults"]
        for member in ("columns", "legends", "title", "xlabel", "ylabel"):
            assert member not in defaults, member


# --------------------------------------------------------------------------- #
# The Grace reader
# --------------------------------------------------------------------------- #


class TestAgrHeader:
    """The Grace reader counts sets, not rows, and reads their legends."""

    def test_grace_single_has_four_sets_in_file_order(self):
        header = inspect._parse_agr(_lines(_amber("grace_single.agr")))

        assert header.kind == "agr"
        assert header.column_count == 4
        assert header.legends == ("d1-13", "d3-11", "d5-9", "v1")
        assert header.selectable_columns == (1, 2, 3, 4)
        assert header.xlabel == "Frame"
        assert header.rows == 50

    def test_grace_multi_counts_its_three_curves(self):
        header = inspect._parse_agr(_lines(_amber("grace_multi.agr")))

        assert header.column_count == 3
        assert header.legends == ("curve:1", "curve:2", "curve:3")
        assert header.rows == 566

    def test_a_set_without_a_legend_keeps_the_cli_fallback(self, tmp_path):
        path = tmp_path / "bare.agr"
        path.write_text(
            '@target G0.S0\n@type xy\n1 2\n3 4\n', encoding="utf-8"
        )

        header = inspect._parse_agr(_lines(str(path)))

        assert header.legends == ("set 1",)

    def test_a_grace_file_without_sets_is_an_error(self, tmp_path):
        path = tmp_path / "empty.agr"
        path.write_text('@with g0\n@title "nothing"\n', encoding="utf-8")

        header, message = inspect._inspect_file(str(path))

        assert header is None
        assert "no data line" in message


# --------------------------------------------------------------------------- #
# inspection_payload: the form defaults
# --------------------------------------------------------------------------- #


class TestAmberInspection:
    """The defaults the browser receives for the three commands."""

    def test_dat_show_fills_the_xlabel_and_the_first_numeric_column(self):
        payload = _payload("dat_show", [_amber("standard_1d.dat")])

        assert payload["kind"] == "dat"
        assert payload["columns_mode"] == "series"
        assert payload["errors"] == []
        entry = payload["files"][0]
        assert entry["rows"] == 213
        assert _columns(entry) == [(1, "r1", True)]
        defaults = payload["defaults"]
        assert defaults["xlabel"] == "Frame"
        assert defaults["legends"] == ["r1 - standard_1d.dat"]
        assert defaults["columns"] == [["1"]]
        assert "title" not in defaults
        assert "ylabel" not in defaults

    def test_dat_show_reports_a_string_table_by_the_row_index(self):
        payload = _payload("dat_show", [_amber("hbond_table.dat")])

        assert payload["errors"] == []
        defaults = payload["defaults"]
        assert defaults["xlabel"] == "Index"
        assert defaults["columns"] == [["3"]]
        assert defaults["legends"] == ["Frames - hbond_table.dat"]
        assert _columns(payload["files"][0]) == [
            (3, "Frames", True),
            (4, "Frac", False),
            (5, "AvgDist", False),
            (6, "AvgAng", False),
        ]

    def test_dat_show_gives_every_file_its_own_column_row(self):
        payload = _payload(
            "dat_show",
            [_amber("standard_1d.dat"), _amber("multi_column.dat")],
        )

        assert payload["errors"] == []
        assert payload["defaults"]["columns"] == [["1"], ["1"]]
        assert [entry["name"] for entry in payload["files"]] == [
            "standard_1d.dat",
            "multi_column.dat",
        ]

    def test_dat_show_refuses_a_matrix_and_suppresses_its_labels(self):
        payload = _payload("dat_show", [_amber("matrix_2d.dat")])

        assert len(payload["errors"]) == 1
        message = payload["errors"][0]["message"]
        assert "matrix_2d.dat" in message
        assert "matrix" in message and "dat_matrix" in message
        assert payload["files"][0]["columns"] == []
        defaults = payload["defaults"]
        for member in ("title", "xlabel", "ylabel", "legends", "columns"):
            assert member not in defaults, member

    def test_dat_matrix_accepts_a_dense_matrix(self):
        payload = _payload("dat_matrix", [_amber("matrix_2d.dat")])

        assert payload["kind"] == "dat"
        assert payload["columns_mode"] == "none"
        assert payload["errors"] == []
        entry = payload["files"][0]
        assert entry["rows"] == 10
        assert entry["columns"] == []
        defaults = payload["defaults"]
        assert defaults["xlabel"] == "Frame"
        assert defaults["ylabel"] == "Frame"
        assert "zlabel" not in defaults
        assert "legends" not in defaults
        assert "columns" not in defaults

    def test_dat_matrix_accepts_a_long_matrix_and_names_the_colorbar(self):
        payload = _payload("dat_matrix", [_amber("matrix_long.dat")])

        assert payload["errors"] == []
        defaults = payload["defaults"]
        assert defaults["xlabel"] == "Res"
        assert defaults["ylabel"] == "Res"
        assert defaults["zlabel"] == "HB[UUresmat]"

    def test_dat_matrix_refuses_a_series_file(self):
        payload = _payload("dat_matrix", [_amber("standard_1d.dat")])

        assert len(payload["errors"]) == 1
        message = payload["errors"][0]["message"]
        assert "standard_1d.dat" in message
        assert "not a matrix" in message and "dat_show" in message
        assert "xlabel" not in payload["defaults"]

    def test_agr_show_offers_every_set_from_one(self):
        payload = _payload("agr_show", [_amber("grace_single.agr")])

        assert payload["kind"] == "agr"
        assert payload["columns_mode"] == "series"
        assert payload["errors"] == []
        entry = payload["files"][0]
        assert entry["rows"] == 50
        assert _columns(entry) == [
            (1, "d1-13", True),
            (2, "d3-11", False),
            (3, "d5-9", False),
            (4, "v1", False),
        ]
        defaults = payload["defaults"]
        assert defaults["columns"] == [["1"]]
        assert defaults["legends"] == ["d1-13 - grace_single.agr"]
        assert defaults["xlabel"] == "Frame"

    def test_agr_show_gives_every_file_its_own_column_row(self):
        payload = _payload(
            "agr_show",
            [_amber("grace_single.agr"), _amber("grace_multi.agr")],
        )

        assert payload["defaults"]["columns"] == [["1"], ["1"]]
        assert payload["files"][1]["rows"] == 566

    def test_agr_show_refuses_a_file_without_a_set(self, tmp_path):
        path = tmp_path / "empty.agr"
        path.write_text('@with g0\n@title "nothing"\n', encoding="utf-8")

        payload = _payload("agr_show", [str(path)])

        assert len(payload["errors"]) == 1
        assert "no data line" in payload["errors"][0]["message"]
        assert payload["files"] == []


# --------------------------------------------------------------------------- #
# The page and the inspect route
# --------------------------------------------------------------------------- #


class TestAmberRoutes:
    """The real page and the real inspect route, through ``TestClient``."""

    @pytest.mark.parametrize("command", AMBER_COMMANDS)
    def test_the_page_renders(self, mounted, command):
        response = mounted.client.get("/?command=" + command)

        assert response.status_code == 200, response.text
        assert 'data-command="%s"' % command in response.text
        assert 'class="cmd-item active"' in response.text

    def test_the_page_names_the_input_family(self, mounted):
        page = mounted.client.get("/?command=dat_show").text
        assert ".dat" in page
        assert 'data-kind="dat"' in page

        page = mounted.client.get("/?command=agr_show").text
        assert ".agr" in page
        assert 'data-kind="agr"' in page

    def test_the_amber_group_is_in_the_left_column(self, mounted):
        html = mounted.client.get("/?command=dat_show").text

        assert 'data-group="amber"' in html
        positions = [
            html.index('data-command="%s"' % name) for name in AMBER_COMMANDS
        ]
        assert positions == sorted(positions)

    def test_api_inspect_returns_the_dat_column_model(self, mounted):
        response = mounted.client.post(
            "/api/inspect",
            json={
                "command": "dat_show",
                "files": [_amber("hbond_table.dat")],
            },
        )

        assert response.status_code == 200, response.text
        payload = response.json()
        assert payload["kind"] == "dat"
        assert payload["columns_mode"] == "series"
        assert payload["errors"] == []
        assert payload["defaults"]["columns"] == [["3"]]
        assert payload["defaults"]["xlabel"] == "Index"
        assert [(c["index"], c["label"]) for c in payload["files"][0]["columns"]] == [
            (3, "Frames"),
            (4, "Frac"),
            (5, "AvgDist"),
            (6, "AvgAng"),
        ]

    def test_api_inspect_returns_the_agr_set_model(self, mounted):
        response = mounted.client.post(
            "/api/inspect",
            json={
                "command": "agr_show",
                "files": [_amber("grace_single.agr")],
            },
        )

        assert response.status_code == 200, response.text
        payload = response.json()
        assert payload["kind"] == "agr"
        assert [c["index"] for c in payload["files"][0]["columns"]] == [1, 2, 3, 4]
        assert [c["label"] for c in payload["files"][0]["columns"]] == [
            "d1-13",
            "d3-11",
            "d5-9",
            "v1",
        ]

    def test_api_inspect_reports_a_matrix_as_an_error(self, mounted):
        response = mounted.client.post(
            "/api/inspect",
            json={
                "command": "dat_show",
                "files": [_amber("matrix_2d.dat")],
            },
        )

        assert response.status_code == 200, response.text
        payload = response.json()
        assert len(payload["errors"]) == 1
        assert "use dat_matrix" in payload["errors"][0]["message"]

    def test_api_list_offers_the_dat_and_agr_families(self, mounted, tmp_path):
        root = tmp_path / "amber-browse"
        root.mkdir()
        (root / "a.dat").write_text("#Frame rmsd\n1 1\n", encoding="utf-8")
        (root / "ac.agr").write_text("@target G0.S0\n1 2\n", encoding="utf-8")
        (root / "tr.xmgr").write_text("@target G0.S0\n1 2\n", encoding="utf-8")
        (root / "b.xvg").write_text('@title "b"\n0 1\n', encoding="utf-8")

        dat = mounted.client.get(
            "/api/list", params={"path": str(root), "kind": "dat"}
        ).json()
        agr = mounted.client.get(
            "/api/list", params={"path": str(root), "kind": "agr"}
        ).json()

        assert [item["name"] for item in dat["files"]] == ["a.dat"]
        assert [item["name"] for item in agr["files"]] == ["ac.agr", "tr.xmgr"]

    def test_upload_accepts_an_agr_file(self, mounted):
        response = mounted.client.post(
            "/api/upload",
            files={"file": ("ac.agr", b"@target G0.S0\n1 2\n", "text/plain")},
        )

        assert response.status_code == 200, response.text
        uploaded = response.json()["paths"][0]
        assert uploaded.endswith(".agr")


# --------------------------------------------------------------------------- #
# build_argv
# --------------------------------------------------------------------------- #


class TestAmberArgv:
    """The argv carries the CLI's own spelling for the amber options."""

    def _split(self, argv, flag):
        """The tokens after one flag, up to the next option."""
        start = argv.index(flag) + 1
        tokens = []
        while start < len(argv) and not argv[start].startswith("-"):
            tokens.append(argv[start])
            start += 1
        return tokens

    def test_dat_show_passes_columns_and_csv(self, tmp_path):
        form = {
            "input": [_amber("multi_column.dat")],
            "columns": ["1,2"],
            "csv": "dump.csv",
            "xlabel": "Frame",
        }

        argv = core.build_argv(core.COMMANDS["dat_show"], form, tmp_path)

        assert argv[0] == "dat_show"
        assert argv[argv.index("-f") + 1] == _amber("multi_column.dat")
        assert self._split(argv, "-c") == ["1,2"]
        assert argv[argv.index("-x") + 1] == "Frame"
        csv_path = argv[argv.index("-csv") + 1]
        assert os.path.basename(csv_path) == "dump.csv"
        assert os.path.realpath(csv_path).startswith(
            os.path.realpath(str(tmp_path))
        )
        assert argv[argv.index("-eg") + 1] == "matplotlib"
        assert argv[argv.index("-ns")] == "-ns"
        assert os.path.basename(argv[argv.index("-o") + 1]) == "dat_show.png"

    def test_dat_matrix_omits_the_mode_for_imshow(self, tmp_path):
        form = {"input": [_amber("matrix_2d.dat")]}

        argv = core.build_argv(core.COMMANDS["dat_matrix"], form, tmp_path)

        assert "-m" not in argv
        assert argv[argv.index("-eg") + 1] == "matplotlib"
        assert os.path.basename(argv[argv.index("-o") + 1]) == "dat_matrix.png"

    def test_dat_matrix_passes_the_mode_and_the_interpolation(self, tmp_path):
        form = {
            "input": [_amber("matrix_2d.dat")],
            "mode": "pcolormesh",
            "interpolation": "linear",
            "interpolation_fold": "5",
            "colormap": "jet",
        }

        argv = core.build_argv(core.COMMANDS["dat_matrix"], form, tmp_path)

        assert argv[argv.index("-m") + 1] == "pcolormesh"
        assert argv[argv.index("-ip") + 1] == "linear"
        assert argv[argv.index("-ipf") + 1] == "5"
        assert argv[argv.index("-cmap") + 1] == "jet"

    def test_dat_matrix_runs_on_plotly_as_one_html_file(self, tmp_path):
        form = {"input": [_amber("matrix_2d.dat")], "mode": "3d"}

        argv = core.build_argv(
            core.COMMANDS["dat_matrix"], form, tmp_path, engine="plotly"
        )

        assert argv[argv.index("-eg") + 1] == "plotly"
        assert os.path.basename(argv[argv.index("-o") + 1]) == "dat_matrix.html"

    def test_dat_matrix_refuses_an_engine_it_cannot_use(self, tmp_path):
        with pytest.raises(ValueError):
            core.build_argv(
                core.COMMANDS["dat_matrix"],
                {"input": [_amber("matrix_2d.dat")]},
                tmp_path,
                engine="plotext",
            )

    def test_agr_show_keeps_the_one_shot_column_tokens(self, tmp_path):
        form = {
            "input": [_amber("grace_single.agr"), _amber("grace_multi.agr")],
            "columns": ["1,3", "2"],
            "legends": ["ACF1", "ACF2", "ACF3"],
        }

        argv = core.build_argv(core.COMMANDS["agr_show"], form, tmp_path)

        assert argv[0] == "agr_show"
        columns = argv[argv.index("-c") + 1 : argv.index("-c") + 3]
        assert columns == ["1,3", "2"]
        legends = argv[argv.index("-l") + 1 : argv.index("-l") + 4]
        assert legends == ["ACF1", "ACF2", "ACF3"]
        assert os.path.basename(argv[argv.index("-o") + 1]) == "agr_show.png"

    def test_the_form_defaults_validate_before_a_run(self, tmp_path):
        """A one-file form of every amber command passes the shared validator."""
        for command, files in (
            ("dat_show", [_amber("standard_1d.dat")]),
            ("dat_matrix", [_amber("matrix_2d.dat")]),
            ("agr_show", [_amber("grace_single.agr")]),
        ):
            spec = core.COMMANDS[command]
            assert core.validate(spec, {"input": files}) == [], command

    def test_validate_rejects_a_blank_required_input(self):
        for command in AMBER_COMMANDS:
            errors = core.validate(core.COMMANDS[command], {})
            assert [error.field for error in errors] == ["input"], command
