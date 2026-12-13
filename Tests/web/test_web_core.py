"""
Test cases for web/core.py, the pure function layer of the DIT web interface.

The tests pin down the things the web UI cannot get wrong:

* the command catalogue: the 12 commands that draw a figure plus the 15 plain
  commands are exposed, each appearing exactly once, and every declared flag
  really exists in ``utils.Parameters`` (the web-only stdin field is the one
  exception, and it never reaches the argv);
* the parameter tiers: every flag is exactly one of ``data`` / ``label`` /
  ``advanced``, and no form shows more than 10 non-advanced fields;
* the argv contract (plan D1/D5): figure commands always get ``-ns`` and
  ``-eg matplotlib``, and no output path can leave the per-job run directory;
* the file and column semantics of the CLI: which commands really draw one figure
  from a file list (``multi_file``) and how many ``-c`` lists they read
  (``columns_scope``), both pinned per command against a hand written table;
* input resolution: a row is one path -- absolute, or resolved against the cwd --
  that must exist and carry the suffix its command reads; there is no root
  boundary to confine it to.

They also cover validation, path confinement, workspace / artifact scanning, and
the tombstone that keeps the parsing helpers out of the module: the web layer does
not open an input file, so ``file_metadata`` / ``columns_for`` / ``prefill_labels``
/ the recent workspace store must never come back.

No subprocess is started and nothing is written outside ``tmp_path``.
"""

import ast
import dataclasses
import importlib.util
import os
import sys

import pytest

# Ensure source path is in sys.path
SRC_PATH = os.path.realpath(
    os.path.join(os.path.dirname(__file__), "..", "..", "DuIvyTools", "DuIvyTools")
)
REPO_ROOT = os.path.realpath(os.path.join(os.path.dirname(__file__), "..", ".."))
if SRC_PATH not in sys.path:
    sys.path.insert(0, SRC_PATH)

# Tests/web/__init__.py makes this directory the ``web`` package under pytest,
# which shadows the DIT ``web`` package, so core.py is loaded by path instead of
# by name. The module only uses absolute imports, so it loads fine standalone.
CORE_PATH = os.path.join(SRC_PATH, "web", "core.py")
_spec = importlib.util.spec_from_file_location("dit_web_core", CORE_PATH)
core = importlib.util.module_from_spec(_spec)
sys.modules["dit_web_core"] = core
_spec.loader.exec_module(core)

UTILS_PATH = os.path.join(SRC_PATH, "utils.py")
DIT_PATH = os.path.join(SRC_PATH, "DIT.py")
FIXTURES = os.path.realpath(os.path.join(os.path.dirname(__file__), "..", "fixtures"))


# ============================================================================
# Helpers: read the real flag set / command list out of the DIT sources
# ============================================================================


def _fixture(*parts):
    """Return the absolute path of one file under Tests/fixtures."""
    return os.path.join(FIXTURES, *parts)


def _read(path):
    """Read a source file as UTF-8 text."""
    with open(path, "r", encoding="utf-8") as handle:
        return handle.read()


def _argparse_table():
    """Extract every ``parser.add_argument`` option from utils.py, by AST.

    Instantiating ``Parameters`` is not an option: it parses ``sys.argv`` at the
    end of ``__init__``, which under pytest would exit the process. Reading the
    source gives the same ground truth without side effects.
    """
    tree = ast.parse(_read(UTILS_PATH))
    table = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if not (isinstance(func, ast.Attribute) and func.attr == "add_argument"):
            continue
        flags = [
            arg.value
            for arg in node.args
            if isinstance(arg, ast.Constant) and isinstance(arg.value, str)
        ]
        if not flags or not all(flag.startswith("-") for flag in flags):
            continue
        entry = {"flags": flags, "help": "", "choices": (), "nargs": None}
        for keyword in node.keywords:
            if keyword.arg == "help" and isinstance(keyword.value, ast.Constant):
                entry["help"] = keyword.value.value
            elif keyword.arg == "choices" and isinstance(
                keyword.value, (ast.List, ast.Tuple)
            ):
                entry["choices"] = tuple(
                    element.value
                    for element in keyword.value.elts
                    if isinstance(element, ast.Constant)
                    and isinstance(element.value, str)
                )
            elif keyword.arg == "nargs" and isinstance(keyword.value, ast.Constant):
                entry["nargs"] = keyword.value.value
        for flag in flags:
            table[flag] = entry
    return table


def _dit_command_list():
    """Extract ``DIT.cmds`` from DIT.py, by AST (no heavy imports)."""
    tree = ast.parse(_read(DIT_PATH))
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assign):
            continue
        targets = node.targets
        if len(targets) != 1:
            continue
        target = targets[0]
        if not (isinstance(target, ast.Attribute) and target.attr == "cmds"):
            continue
        if isinstance(node.value, ast.List):
            return tuple(
                element.value
                for element in node.value.elts
                if isinstance(element, ast.Constant)
            )
    raise AssertionError("DIT.cmds not found in DIT.py")


ARGPARSE_TABLE = _argparse_table()
ARGPARSE_FLAGS = set(ARGPARSE_TABLE)
DIT_CMDS = _dit_command_list()

#: ``(command, parameter)`` pairs whose web help deliberately differs from the
#: argparse text: the generic CLI line is ambiguous or plain wrong for that
#: command (``-o`` is a template name, ``-al`` is a bin count, ...). Every other
#: field must keep the argparse help verbatim, so the schema cannot drift.
HELP_OVERRIDES = frozenset(
    {
        ("dccm_ascii", "z_precision"),
        ("dssp", "columns"),
        ("find_center", "mode"),
        ("mdp_gen", "output"),
        ("ndx_add", "additional_list"),
        ("ndx_add", "columns"),
        ("ndx_split", "additional_list"),
        ("show_style", "engine"),
        ("show_style", "output"),
        ("xvg_compare", "showMV"),
        ("xvg_show_distribution", "additional_list"),
    }
)


def _source_order_table():
    """Order the parsed flags by their position in utils.py (canonical order)."""
    tree = ast.parse(_read(UTILS_PATH))
    ordered = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if not (isinstance(func, ast.Attribute) and func.attr == "add_argument"):
            continue
        flags = [
            arg.value
            for arg in node.args
            if isinstance(arg, ast.Constant) and isinstance(arg.value, str)
        ]
        if flags and all(flag.startswith("-") for flag in flags):
            ordered.append((node.lineno, flags[0]))
    return {flag: index for index, (_, flag) in enumerate(sorted(ordered))}


CANONICAL_INDEX = _source_order_table()


# ============================================================================
# Helpers: assertions shared by several tests
# ============================================================================


def _inside(child, parent):
    """Independent re-implementation of "is this path under that directory?"."""
    child_norm = os.path.normcase(os.path.realpath(str(child)))
    parent_norm = os.path.normcase(os.path.realpath(str(parent)))
    try:
        common = os.path.commonpath([child_norm, parent_norm])
    except ValueError:
        return False
    return common == parent_norm


def _output_tokens(argv):
    """Yield ``(flag, value)`` for every output argument in an argv."""
    for index, token in enumerate(argv[:-1]):
        if token in ("-o", "-csv"):
            yield token, argv[index + 1]


def _param(spec, name):
    """Return one ParamSpec of a command by its field id."""
    for param in spec.params:
        if param.name == name:
            return param
    raise AssertionError(f"{spec.name} has no parameter named {name!r}")


# ============================================================================
# One valid form per command, used by several parametrized tests
# ============================================================================

FORM_SAMPLES = {
    "xvg_show": {"input": [_fixture("xvg", "gyrate.xvg")]},
    "xvg_compare": {
        "input": [_fixture("xvg", "gyrate.xvg"), _fixture("xvg", "rmsd.xvg")],
        "columns": ["1", "1"],
    },
    "xvg_show_distribution": {
        "input": [_fixture("xvg", "gyrate.xvg")],
        "columns": ["1"],
    },
    "xvg_show_scatter": {
        "input": [_fixture("xvg", "gyrate.xvg")],
        "columns": ["1,2"],
    },
    "xvg_show_stack": {
        "input": [_fixture("xvg", "dssp_sc.xvg")],
        "columns": ["2-7"],
    },
    "xvg_box_compare": {
        "input": [_fixture("xvg", "rmsd.xvg")],
        "columns": ["1"],
    },
    "xvg_ave_bar": {
        "input": [_fixture("xvg", "bar_0_0.xvg"), _fixture("xvg", "bar_1_0.xvg")],
        "columns": ["1"],
    },
    "xvg_rama": {"input": [_fixture("xvg", "rama.xvg")]},
    "xpm_show": {"input": [_fixture("xpm", "gibbs.xpm")]},
    "xpm2csv": {"input": [_fixture("xpm", "gibbs.xpm")]},
    "xpm2dat": {"input": [_fixture("xpm", "gibbs.xpm")]},
    "xvg_ave": {"input": [_fixture("xvg", "gyrate.xvg")]},
    "xvg_combine": {
        "input": [_fixture("xvg", "gyrate.xvg"), _fixture("xvg", "rmsd.xvg")],
        "columns": ["1", "1"],
    },
    "xvg_energy_compute": {
        "input": [
            _fixture("xvg", "prolig_energy.xvg"),
            _fixture("xvg", "pro_energy.xvg"),
            _fixture("xvg", "lig_energy.xvg"),
        ]
    },
    "ndx_show": {"input": [_fixture("ndx", "hbond.ndx")]},
    "mdp_gen": {"output": "nvt.mdp"},
    "xpm_diff": {
        "input": [_fixture("xpm", "gibbs.xpm"), _fixture("xpm", "dccm.xpm")]
    },
    "xpm_merge": {
        "input": [_fixture("xpm", "gibbs.xpm"), _fixture("xpm", "dccm.xpm")]
    },
    "show_style": {"output": "DIT.mplstyle", "engine": "matplotlib"},
    "find_center": {
        "input": [_fixture("gro", "test.gro"), _fixture("ndx", "index.ndx")],
        "group": "Protein",
    },
    "dssp": {"input": [_fixture("dssp", "2023dssp.dat")], "columns": "1-43"},
    "dccm_ascii": {"input": [_fixture("dccm", "covapic.dat")]},
    "ndx_add": {
        "columns": ["1-10-2,20-23"],
        "additional_list": ["lig"],
    },
    "ndx_split": {
        "input": [_fixture("ndx", "index.ndx")],
        "additional_list": "Protein 3",
    },
    "dat_show": {
        "input": [_fixture("amber", "cpptraj", "multi_column.dat")],
        "columns": ["1,2"],
    },
    "dat_matrix": {
        "input": [_fixture("amber", "cpptraj", "matrix_2d.dat")],
        "mode": "pcolormesh",
        "interpolation_fold": "5",
    },
    "agr_show": {
        "input": [_fixture("amber", "cpptraj", "grace_single.agr")],
        "columns": ["1,3"],
    },
}

REQUIRED_FIELDS = {
    "xvg_show": {"input"},
    "xvg_compare": {"input", "columns"},
    "xvg_show_distribution": {"input", "columns"},
    "xvg_show_scatter": {"input", "columns"},
    "xvg_show_stack": {"input", "columns"},
    "xvg_box_compare": {"input", "columns"},
    "xvg_ave_bar": {"input", "columns"},
    "xvg_rama": {"input"},
    "xpm_show": {"input"},
    "xpm2csv": {"input"},
    "xpm2dat": {"input"},
    "xvg_ave": {"input"},
    "xvg_combine": {"input", "columns"},
    "xvg_energy_compute": {"input"},
    "ndx_show": {"input"},
    "mdp_gen": {"output"},
    "xpm_diff": {"input"},
    "xpm_merge": {"input"},
    "show_style": set(),
    "find_center": {"input"},
    "dssp": {"input"},
    "dccm_ascii": {"input"},
    "ndx_add": {"columns", "additional_list"},
    "ndx_split": {"input", "additional_list"},
    "dat_show": {"input"},
    "dat_matrix": {"input"},
    "agr_show": {"input"},
}

EXPECTED_INPUT_GROUPS = {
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

#: The command a freshly selected file of each supported kind opens on: the
#: first of its own group, except ``dat`` whose first command (``dat_show``) is
#: the series view while ``dat_matrix`` follows it in the same ``amber`` group.
DEFAULT_COMMAND_BY_KIND = {
    "xvg": "xvg_show",
    "xpm": "xpm_show",
    "dat": "dat_show",
    "agr": "agr_show",
}

#: The plain commands of the first batch: a result that is text or a file, not
#: a figure. They are exposed with ``figure=False`` and either an ``input_kind``
#: or no input at all.
EXPECTED_PLAIN_COMMANDS = frozenset(
    {
        "xpm2csv",
        "xpm2dat",
        "xvg_ave",
        "ndx_show",
        "mdp_gen",
        "xpm_diff",
        "xpm_merge",
        "xvg_combine",
        "xvg_energy_compute",
        "show_style",
        "find_center",
        "dssp",
        "dccm_ascii",
        "ndx_add",
        "ndx_split",
    }
)

#: The commands the web layer may expose: the ones whose ``__call__`` ends in a
#: matplotlib figure (``Commands/xvgCommands.py``, ``Commands/xpmCommands.py``).
EXPECTED_PLOTTING_COMMANDS = frozenset(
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
        "dat_show",
        "dat_matrix",
        "agr_show",
    }
)

#: The CLI commands still deliberately absent from the web schema. Every CLI
#: command is exposed now, so the set is empty; the name stays so the catalogue
#: test keeps checking that the two lists really are complements.
EXCLUDED_COMMANDS = frozenset()

#: Figure commands that also dump their data into a csv (plan: class A + `-csv`).
CSV_COMMANDS = frozenset(
    name
    for name, spec in core.COMMANDS.items()
    if any(param.name == "csv" for param in spec.params)
)

#: The three layers of a form, in the order the UI renders them.
PARAM_TIERS = ("data", "label", "advanced")

#: Options that define what the figure is: always visible.
EXPECTED_DATA_FIELDS = {
    "xvg_show": {"input"},
    "xvg_compare": {"input", "columns", "showMV"},
    "xvg_show_distribution": {"input", "columns", "mode", "additional_list"},
    "xvg_show_scatter": {"input", "columns", "colormap"},
    "xvg_show_stack": {"input", "columns"},
    "xvg_box_compare": {"input", "columns", "colormap", "mode"},
    "xvg_ave_bar": {"input", "columns", "additional_list"},
    "xvg_rama": {"input"},
    "xpm_show": {"input", "colormap", "mode"},
    "xpm2csv": {"input"},
    "xpm2dat": {"input"},
    "xvg_ave": {"input"},
    "xvg_combine": {"input", "columns"},
    "xvg_energy_compute": {"input"},
    "ndx_show": {"input"},
    "mdp_gen": {"output"},
    "xpm_diff": {"input"},
    "xpm_merge": {"input"},
    "show_style": {"output", "engine"},
    "find_center": {"input", "mode", "group"},
    "dssp": {"input", "columns"},
    "dccm_ascii": {"input"},
    "ndx_add": {"input", "columns", "additional_list"},
    "ndx_split": {"input", "additional_list"},
    "dat_show": {"input", "columns", "showMV"},
    "dat_matrix": {"input", "colormap", "mode"},
    "agr_show": {"input", "columns", "showMV"},
}

#: Options that only annotate the figure.
LABELLED_COMMANDS = (
    "xvg_show",
    "xvg_compare",
    "xvg_show_distribution",
    "xvg_show_scatter",
    "xvg_show_stack",
    "xvg_box_compare",
    "xvg_ave_bar",
)
EXPECTED_LABEL_FIELDS = {
    **{
        name: {"legends", "xlabel", "ylabel", "title"}
        for name in LABELLED_COMMANDS
    },
    "xvg_rama": {"xlabel", "ylabel", "title"},
    "xpm_show": {"xlabel", "ylabel", "title"},
    "xpm2csv": {"xlabel", "ylabel"},
    "xpm2dat": {"xlabel", "ylabel"},
    "xvg_ave": set(),
    "xvg_combine": {"legends", "xlabel", "ylabel", "title"},
    "xvg_energy_compute": set(),
    "ndx_show": set(),
    "mdp_gen": set(),
    "xpm_diff": {"xlabel", "ylabel", "title"},
    "xpm_merge": {"xlabel", "ylabel", "title"},
    "show_style": set(),
    "find_center": set(),
    "dssp": {"xlabel", "ylabel", "title"},
    "dccm_ascii": set(),
    "ndx_add": set(),
    "ndx_split": set(),
    "dat_show": {"legends", "xlabel", "ylabel", "title"},
    "dat_matrix": {"xlabel", "ylabel", "title"},
    "agr_show": {"legends", "xlabel", "ylabel", "title"},
}

# ============================================================================
# INV-1: the command catalogue
# ============================================================================


class TestCommandCatalogue:
    """The plotting family plus the plain pilots, each exactly once."""

    def test_command_count(self):
        assert len(core.COMMANDS) == 27

    def test_web_commands_are_a_subset_of_the_cli(self):
        """INV-1: the web layer exposes real CLI commands, not new ones."""
        assert len(core.COMMANDS) == 27
        assert set(core.COMMANDS) == EXPECTED_PLOTTING_COMMANDS | EXPECTED_PLAIN_COMMANDS
        assert set(core.COMMANDS) <= set(DIT_CMDS)
        # the CLI itself is untouched: all 27 commands still exist there
        assert len(DIT_CMDS) == 27

    def test_the_two_curve_commands_stay_apart(self):
        """A command is the unit of the left column, so the two curve commands
        are two entries: ``xvg_show`` needs no column choice, ``xvg_compare``
        does. Merging them would hide one of them behind the other."""
        assert "xvg_show" in core.COMMANDS
        assert "xvg_compare" in core.COMMANDS
        assert core.COMMANDS_FOR_INPUT["xvg"][:2] == ("xvg_show", "xvg_compare")

    def test_only_the_plotting_commands_are_figure_commands(self):
        assert core.FIGURE_COMMANDS == EXPECTED_PLOTTING_COMMANDS

    def test_the_remaining_cli_commands_are_excluded(self):
        """Every CLI command is exposed, so no exclusion is left."""
        assert EXCLUDED_COMMANDS == frozenset()
        assert not (set(core.COMMANDS) & EXCLUDED_COMMANDS)
        assert EXCLUDED_COMMANDS | set(core.COMMANDS) == set(DIT_CMDS)

    def test_every_command_appears_exactly_once(self):
        owned = [
            name for names in core.COMMANDS_FOR_INPUT.values() for name in names
        ] + list(core.TOOLBOX_COMMANDS)
        assert len(owned) == 27
        assert len(set(owned)) == 27
        assert set(owned) == set(core.COMMANDS)

    def test_input_groups_match_the_contract(self):
        assert core.COMMANDS_FOR_INPUT == EXPECTED_INPUT_GROUPS

    def test_group_sizes(self):
        sizes = {
            kind: len(names) for kind, names in core.COMMANDS_FOR_INPUT.items()
        }
        assert sizes == {"xvg": 11, "xpm": 5, "amber": 3, "other": 8}

    def test_toolbox_is_empty(self):
        """No toolbox command draws a figure, so the section has nothing to list."""
        assert core.TOOLBOX_COMMANDS == ()

    def test_supported_input_kinds(self):
        assert core.SUPPORTED_INPUT_KINDS == ("xvg", "xpm", "dat", "agr")
        assert core.COMMAND_GROUPS == ("xvg", "xpm", "amber", "other")
        assert tuple(core.COMMANDS_FOR_INPUT) == core.COMMAND_GROUPS

    def test_command_order_is_every_command_exactly_once(self):
        """The left column is one flat list, so it must cover the catalogue."""
        assert len(core.COMMAND_ORDER) == 27
        assert len(set(core.COMMAND_ORDER)) == 27
        assert set(core.COMMAND_ORDER) == set(core.COMMANDS)
        assert all(name in core.COMMANDS for name in core.COMMAND_ORDER)

    def test_command_order_puts_every_figure_command_first(self):
        """All plotting commands precede every plain command."""
        order = core.COMMAND_ORDER
        figure_positions = [order.index(name) for name in core.FIGURE_COMMANDS]
        plain = set(order) - core.FIGURE_COMMANDS
        plain_positions = [order.index(name) for name in plain]

        assert figure_positions, "no figure command in the sidebar"
        assert plain_positions, "no plain command in the sidebar"
        assert max(figure_positions) < min(plain_positions)
        assert order[: len(core.FIGURE_COMMANDS)] == tuple(
            name for name in order if core.COMMANDS[name].figure
        )
        assert order[len(core.FIGURE_COMMANDS):] == tuple(
            name for name in order if not core.COMMANDS[name].figure
        )

    def test_command_order_is_stable_inside_each_half(self):
        """The sort only moves commands across the figure / plain boundary."""
        declared = list(core.COMMANDS)
        figures = [name for name in declared if core.COMMANDS[name].figure]
        plains = [name for name in declared if not core.COMMANDS[name].figure]

        assert list(core.COMMAND_ORDER) == figures + plains

    def test_the_input_suffixes_table(self):
        assert core.INPUT_SUFFIXES == {
            "xvg": (".xvg",),
            "xpm": (".xpm",),
            "dat": (".dat",),
            "agr": (".agr", ".xmgr"),
            "ndx": (".ndx",),
            "gro": (".gro",),
            "none": (),
        }

    @pytest.mark.parametrize("kind", core.SUPPORTED_INPUT_KINDS)
    def test_default_command_per_kind(self, kind):
        assert core.default_command(kind) == DEFAULT_COMMAND_BY_KIND[kind]

    @pytest.mark.parametrize("kind", ["pdb", "ndx", "gro"])
    def test_default_command_rejects_unknown_kind(self, kind):
        with pytest.raises(ValueError):
            core.default_command(kind)

    @pytest.mark.parametrize("name", sorted(core.COMMANDS))
    def test_group_field_matches_ownership(self, name):
        spec = core.COMMANDS[name]
        owning = [
            kind
            for kind, names in core.COMMANDS_FOR_INPUT.items()
            if name in names
        ]
        assert owning == [spec.group]

    @pytest.mark.parametrize("name", sorted(core.COMMANDS))
    def test_summary_and_example_are_filled(self, name):
        spec = core.COMMANDS[name]
        assert spec.summary.strip()
        assert spec.example.startswith("dit " + name)

    @pytest.mark.parametrize("name", sorted(core.COMMANDS))
    def test_label_is_a_short_chinese_caption(self, name):
        """The command name is shown as is; `label` is the line under it."""
        label = core.COMMANDS[name].label
        assert label
        assert label.strip() == label
        assert len(label) <= 20, (name, label)
        assert any("\u4e00" <= char <= "\u9fff" for char in label), (name, label)

    @pytest.mark.parametrize("name", sorted(core.COMMANDS))
    def test_input_kind_of_a_command(self, name):
        kind = core.input_kind_of(core.COMMANDS[name])
        assert kind in core.INPUT_SUFFIXES
        assert kind == core.COMMANDS[name].input_kind

    def test_input_kind_of_every_command(self):
        kinds = {
            kind
            for spec in core.COMMANDS.values()
            for kind in core.input_kinds_of(spec)
        }
        assert kinds == {"xvg", "xpm", "dat", "agr", "ndx", "gro", "none"}
        assert kinds <= set(core.INPUT_SUFFIXES)

    def test_input_kind_of_rejects_an_unknown_family(self):
        spec = core.CommandSpec(
            name="not_a_command",
            summary="",
            group="pdb",
            output_kind="figure",
            writes_files=False,
            params=(),
            input_kinds=("pdb",),
        )
        with pytest.raises(ValueError):
            core.input_kind_of(spec)


#: Colormaps matplotlib registered after the sheet list was curated. The list is
#: fixed on purpose: every user must see the same options whatever matplotlib is
#: installed, so a newer release adding a name is not a reason to change it.
NEWER_COLORMAPS = frozenset({"okabe_ito", "okabe_ito_r"})


def test_the_colormap_whitelist_is_complete():
    """Every colormap the curated list covers is offered, reversed variants too.

    A matplotlib newer than the list adds names to ``colormaps`` that the sheet
    deliberately does not offer, so those are excluded before comparing.
    """
    matplotlib = pytest.importorskip("matplotlib")
    offered = set(core._FLAGS["colormap"].choices)
    available = set(matplotlib.colormaps)
    missing = available - offered - NEWER_COLORMAPS
    assert not missing, f"missing colormaps: {sorted(missing)}"
    assert offered <= available
    assert "Blues_r" in offered


class TestCommandClasses:
    """The figure / write / text split must stay exhaustive and disjoint."""

    def test_class_partition(self):
        figure = core.FIGURE_COMMANDS
        write = core.WRITE_COMMANDS
        text = core.TEXT_COMMANDS
        assert len(figure) == 12
        assert len(write) == 12
        assert len(text) == 3
        assert not (figure & write)
        assert not (figure & text)
        assert not (write & text)
        assert figure | write | text == set(core.COMMANDS)

    def test_expected_figure_commands(self):
        assert core.FIGURE_COMMANDS == EXPECTED_PLOTTING_COMMANDS

    def test_expected_write_commands(self):
        assert core.WRITE_COMMANDS == frozenset(
            {
                "xpm2csv",
                "xpm2dat",
                "mdp_gen",
                "xpm_diff",
                "xpm_merge",
                "xvg_combine",
                "xvg_energy_compute",
                "show_style",
                "dssp",
                "dccm_ascii",
                "ndx_add",
                "ndx_split",
            }
        )

    def test_expected_text_commands(self):
        assert core.TEXT_COMMANDS == frozenset({"xvg_ave", "ndx_show", "find_center"})

    def test_csv_commands(self):
        assert CSV_COMMANDS == frozenset(
            {
                "xvg_compare",
                "xvg_show_distribution",
                "xvg_ave_bar",
                "dat_show",
                "dat_matrix",
                "agr_show",
            }
        )

    @pytest.mark.parametrize("name", sorted(core.COMMANDS))
    def test_output_kind_is_consistent(self, name):
        spec = core.COMMANDS[name]
        assert spec.output_kind in {"figure", "file", "text", "figure+file"}
        is_figure = spec.output_kind in {"figure", "figure+file"}
        writes = spec.output_kind in {"file", "figure+file"}
        assert is_figure == (name in core.FIGURE_COMMANDS)
        # WRITE_COMMANDS is the plan's class B: files but no figure. The three
        # figure commands that also dump a table are class A with an extra `-csv`.
        assert writes == spec.writes_files
        assert (name in core.WRITE_COMMANDS) == (spec.output_kind == "file")


# ============================================================================
# INV-2: every declared flag exists in Parameters
# ============================================================================


class TestFlagFidelity:
    """A schema flag that the CLI does not know would be a silent 400 at runtime."""

    @pytest.mark.parametrize("name", sorted(core.COMMANDS))
    def test_declared_flags_exist_in_parameters(self, name):
        for param in core.COMMANDS[name].params:
            if param.web_only:
                continue
            assert param.flag in ARGPARSE_FLAGS, f"{name}: {param.flag} not in Parameters"

    @pytest.mark.parametrize("name", sorted(core.COMMANDS))
    def test_long_flag_matches_argparse(self, name):
        for param in core.COMMANDS[name].params:
            if param.web_only:
                continue
            expected = ARGPARSE_TABLE[param.flag]["flags"][-1]
            assert param.long_flag == expected, f"{name}: {param.name}"

    @pytest.mark.parametrize("name", sorted(core.COMMANDS))
    def test_help_text_is_the_argparse_help_verbatim(self, name):
        for param in core.COMMANDS[name].params:
            if param.web_only:
                continue
            if (name, param.name) in HELP_OVERRIDES:
                # A command specific help is the whole point of the override.
                assert param.help.strip(), param.name
                assert param.help != ARGPARSE_TABLE[param.flag]["help"], param.name
                continue
            assert param.help == ARGPARSE_TABLE[param.flag]["help"], param.name

    def test_the_declared_help_overrides_are_all_present_and_specific(self):
        for command, param_name in HELP_OVERRIDES:
            spec = core.COMMANDS[command]
            param = _param(spec, param_name)
            assert param.help.strip(), (command, param_name)
            assert param.help != ARGPARSE_TABLE[param.flag]["help"], (command, param_name)

    @pytest.mark.parametrize("name", sorted(core.COMMANDS))
    def test_choices_are_a_subset_of_argparse_choices(self, name):
        for param in core.COMMANDS[name].params:
            if param.web_only:
                continue
            allowed = ARGPARSE_TABLE[param.flag]["choices"]
            if not allowed:
                # The CLI takes any string here. The form may still narrow that
                # to a curated list (colormap), and every value it offers is one
                # the CLI would accept, so the subset rule holds by definition.
                continue
            assert set(param.choices) <= set(allowed), param.name

    @pytest.mark.parametrize("name", sorted(core.COMMANDS))
    def test_kind_is_supported(self, name):
        allowed = {
            "flag",
            "text",
            "int",
            "float",
            "choice",
            "multi_text",
            "file",
            "file_multi",
        }
        for param in core.COMMANDS[name].params:
            assert param.kind in allowed, param.name
            if param.kind == "choice" and name != "mdp_gen":
                assert param.choices, param.name

    @pytest.mark.parametrize("name", sorted(core.COMMANDS))
    def test_params_follow_the_parameters_order(self, name):
        if name == "show_style":
            # The engine selects the output catalogue, so it is rendered first
            # even though argparse declares -o before -eg.
            assert [p.name for p in core.COMMANDS[name].params] == [
                "engine",
                "output",
            ]
            return
        indexes = [
            CANONICAL_INDEX[param.flag]
            for param in core.COMMANDS[name].params
            if not param.web_only
        ]
        assert indexes == sorted(indexes)
        assert len(set(indexes)) == len(indexes)

    @pytest.mark.parametrize("name", sorted(core.COMMANDS))
    def test_field_ids_are_unique(self, name):
        names = [param.name for param in core.COMMANDS[name].params]
        assert len(names) == len(set(names))

    @pytest.mark.parametrize("name", sorted(core.COMMANDS))
    def test_required_fields_match_the_cli(self, name):
        required = {
            param.name for param in core.COMMANDS[name].params if param.required
        }
        assert required == REQUIRED_FIELDS[name]

    @pytest.mark.parametrize("name", sorted(core.FIGURE_COMMANDS))
    def test_figure_commands_hide_web_owned_flags(self, name):
        fields = {param.name for param in core.COMMANDS[name].params}
        # The web layer owns the engine, the show flag and the figure path.
        assert "engine" not in fields
        assert "output" not in fields
        assert "noshow" not in fields

    @pytest.mark.parametrize("name", sorted(core.COMMANDS))
    def test_no_command_declares_noshow(self, name):
        assert "noshow" not in {param.name for param in core.COMMANDS[name].params}

    def test_input_accepts_match_the_input_kind(self):
        """The file area accepts the union of every declared input family."""
        for name, spec in core.COMMANDS.items():
            if spec.input_kind == "none":
                continue
            param = _param(spec, "input")
            assert param.accepts == core.input_suffixes_of(spec), name


# ============================================================================
# File and column semantics: `multi_file` / `columns_scope`
# ============================================================================

#: The semantics of every command, by hand, from the CLI source:
#:
#: * ``multi_file`` is ``False`` for ``xvg_show`` because it loops over ``-f``
#:   and saves one figure per file (``out.png`` plus ``out_<timestamp>.png``),
#:   while ``/chart/{job_id}`` serves the first image only;
#: * ``columns_scope`` is ``"shared"`` for ``xvg_ave_bar`` because it keeps
#:   ``columns[0]`` and warns that any further list is ignored;
#: * ``"free"`` is for the plain commands whose ``-c`` rows are command specific
#:   expressions (``dssp`` residue numbers, ``ndx_add`` index syntax), so they
#:   are unrelated to the selected files;
#: * every other multi-file command compares the column list count to the file
#:   count and refuses a mismatch, i.e. ``"per_file"``.
EXPECTED_FILE_SEMANTICS = {
    "xvg_show": (False, "none"),
    "xvg_compare": (True, "per_file"),
    "xvg_show_distribution": (True, "per_file"),
    "xvg_show_scatter": (True, "per_file"),
    "xvg_show_stack": (False, "per_file"),
    "xvg_box_compare": (True, "per_file"),
    "xvg_ave_bar": (True, "shared"),
    "xvg_rama": (False, "none"),
    "xpm_show": (False, "none"),
    "xpm2csv": (False, "none"),
    "xpm2dat": (False, "none"),
    "xvg_ave": (True, "none"),
    "xvg_combine": (True, "per_file"),
    "xvg_energy_compute": (False, "none"),
    "ndx_show": (True, "none"),
    "mdp_gen": (False, "none"),
    "xpm_diff": (False, "none"),
    "xpm_merge": (False, "none"),
    "show_style": (False, "none"),
    "find_center": (False, "none"),
    "dssp": (False, "free"),
    "dccm_ascii": (False, "none"),
    "ndx_add": (False, "free"),
    "ndx_split": (False, "none"),
    "dat_show": (True, "per_file"),
    "dat_matrix": (False, "none"),
    "agr_show": (True, "per_file"),
}


class TestFileAndColumnSemantics:
    """The two command semantics argparse alone cannot express."""

    def test_the_table_covers_every_command(self):
        assert set(EXPECTED_FILE_SEMANTICS) == set(core.COMMANDS)

    @pytest.mark.parametrize("name", sorted(core.COMMANDS))
    def test_multi_file(self, name):
        assert core.COMMANDS[name].multi_file is EXPECTED_FILE_SEMANTICS[name][0]

    @pytest.mark.parametrize("name", sorted(core.COMMANDS))
    def test_columns_scope(self, name):
        assert core.COMMANDS[name].columns_scope == EXPECTED_FILE_SEMANTICS[name][1]

    @pytest.mark.parametrize("name", sorted(core.COMMANDS))
    def test_allows_columns(self, name):
        expected = EXPECTED_FILE_SEMANTICS[name][1] != "none"
        assert core.allows_columns(core.COMMANDS[name]) is expected

    @pytest.mark.parametrize("name", sorted(core.COMMANDS))
    def test_shares_columns(self, name):
        expected = EXPECTED_FILE_SEMANTICS[name][1] == "shared"
        assert core.shares_columns(core.COMMANDS[name]) is expected

    @pytest.mark.parametrize("name", sorted(core.COMMANDS))
    def test_columns_scope_matches_the_columns_flag(self, name):
        """A command reads ``-c`` exactly when its scope is not ``"none"``."""
        flags = {param.flag for param in core.COMMANDS[name].params}
        assert ("-c" in flags) is (EXPECTED_FILE_SEMANTICS[name][1] != "none"), name
        assert ("-c" in flags) is core.allows_columns(core.COMMANDS[name]), name

    @pytest.mark.parametrize(
        "name",
        sorted(
            name
            for name, (_, scope) in EXPECTED_FILE_SEMANTICS.items()
            if scope == "none"
        ),
    )
    def test_the_columnless_commands_do_not_declare_the_flag(self, name):
        flags = {param.flag for param in core.COMMANDS[name].params}
        assert "-c" not in flags, name

    def test_the_new_fields_default_to_the_single_file_case(self):
        """Older construction sites stay valid: both fields carry a default."""
        spec = core.CommandSpec(
            name="not_a_command",
            summary="",
            group="xvg",
            output_kind="figure",
            writes_files=False,
            params=(),
        )
        assert spec.multi_file is False
        assert spec.columns_scope == "none"
        assert spec.figure is True
        assert spec.input_kinds == ("xvg",)
        assert spec.input_kind == "xvg"
        assert spec.input_required is True
        assert spec.input_count == 0
        assert spec.requires_output is False
        assert spec.output_name == ""
        assert core.allows_columns(spec) is False
        assert core.shares_columns(spec) is False


class TestSlots:
    """Fixed-slot file fields keep their order and their exact arity."""

    @pytest.mark.parametrize("name", sorted(core.COMMANDS))
    def test_no_command_declares_slots(self, name):
        """Every remaining multi-file field is a variable length list."""
        for param in core.COMMANDS[name].params:
            assert param.slots == (), param.name


# ============================================================================
# Parameter tiers
# ============================================================================


class TestParameterTiers:
    """Three layers, and the hard budget on how much the form may show."""

    @pytest.mark.parametrize("name", sorted(core.COMMANDS))
    def test_every_param_is_tiered(self, name):
        """No option may be left untiered; the panel groups by this field."""
        for param in core.COMMANDS[name].params:
            assert param.tier in PARAM_TIERS, (name, param.name)

    @pytest.mark.parametrize("name", sorted(core.COMMANDS))
    def test_data_tier_defines_the_figure(self, name):
        fields = {p.name for p in core.COMMANDS[name].params if p.tier == "data"}
        assert fields == EXPECTED_DATA_FIELDS[name]

    @pytest.mark.parametrize("name", sorted(core.COMMANDS))
    def test_label_tier_is_the_annotation(self, name):
        fields = {p.name for p in core.COMMANDS[name].params if p.tier == "label"}
        assert fields == EXPECTED_LABEL_FIELDS[name]

    @pytest.mark.parametrize("name", sorted(core.COMMANDS))
    def test_flag_tiers_follow_the_rules(self, name):
        """The tier rules by flag, independently of the per-command tables."""
        by_flag = {param.flag: param for param in core.COMMANDS[name].params}
        for flag in ("-c", "-m", "-cmap", "-al"):
            if flag in by_flag:
                assert by_flag[flag].tier == "data", (name, flag)
        for flag in ("-t", "-x", "-y", "-l"):
            if flag in by_flag:
                assert by_flag[flag].tier == "label", (name, flag)

    @pytest.mark.parametrize("name", sorted(core.COMMANDS))
    def test_each_file_command_has_exactly_one_input_flag(self, name):
        """`-f` is a data option rendered by the file area, never by the panel."""
        spec = core.COMMANDS[name]
        inputs = [p for p in spec.params if p.flag == "-f"]
        if spec.input_kind == "none":
            assert inputs == []
            return
        assert len(inputs) == 1
        assert inputs[0].name == "input"
        assert inputs[0].tier == "data"

    @pytest.mark.parametrize("name", sorted(core.COMMANDS))
    def test_visible_field_budget(self, name):
        """Hard rule: the always-visible part of a form stays under 10 fields."""
        visible = [
            p.name for p in core.COMMANDS[name].params if p.tier != "advanced"
        ]
        assert 0 < len(visible) <= 10, (name, visible)

    @pytest.mark.parametrize("name", sorted(core.COMMANDS))
    def test_visible_fields_are_exactly_data_plus_label(self, name):
        visible = {
            p.name for p in core.COMMANDS[name].params if p.tier != "advanced"
        }
        assert visible == EXPECTED_DATA_FIELDS[name] | EXPECTED_LABEL_FIELDS[name]


# ============================================================================
# validate()
# ============================================================================


class TestValidate:
    """Field level validation: required, type, choices, files, arity."""

    @pytest.mark.parametrize("name", sorted(core.COMMANDS))
    def test_sample_form_is_valid(self, name):
        assert core.validate(core.COMMANDS[name], FORM_SAMPLES[name]) == []

    @pytest.mark.parametrize("name", sorted(core.COMMANDS))
    def test_empty_form_reports_exactly_the_required_fields(self, name):
        errors = core.validate(core.COMMANDS[name], {})
        assert {error.field for error in errors} == REQUIRED_FIELDS[name]

    def test_missing_required_field_message(self):
        errors = core.validate(core.COMMANDS["xvg_show"], {})
        assert len(errors) == 1
        assert errors[0].field == "input"
        assert errors[0].message

    def test_int_field_rejects_text(self):
        errors = core.validate(
            core.COMMANDS["xvg_show"], {"input": FORM_SAMPLES["xvg_show"]["input"],
                                        "begin": "abc"}
        )
        assert [error.field for error in errors] == ["begin"]

    def test_int_field_accepts_numeric_text(self):
        errors = core.validate(
            core.COMMANDS["xvg_show"], {"input": FORM_SAMPLES["xvg_show"]["input"],
                                        "begin": "100", "end": 200, "dt": 2}
        )
        assert errors == []

    def test_int_field_rejects_float_text(self):
        errors = core.validate(
            core.COMMANDS["xvg_show"], {"input": FORM_SAMPLES["xvg_show"]["input"],
                                        "begin": "1.5"}
        )
        assert [error.field for error in errors] == ["begin"]

    def test_float_field_rejects_text(self):
        errors = core.validate(
            core.COMMANDS["xvg_show"], {"input": FORM_SAMPLES["xvg_show"]["input"],
                                        "xmin": "left"}
        )
        assert [error.field for error in errors] == ["xmin"]

    def test_float_field_accepts_numeric_text(self):
        errors = core.validate(
            core.COMMANDS["xvg_show"], {"input": FORM_SAMPLES["xvg_show"]["input"],
                                        "xmin": "0", "xmax": 12.5}
        )
        assert errors == []

    def test_choice_field_rejects_unknown_value(self):
        errors = core.validate(
            core.COMMANDS["xvg_compare"],
            {**FORM_SAMPLES["xvg_compare"], "showMV": "median"},
        )
        assert [error.field for error in errors] == ["showMV"]

    def test_choice_field_accepts_known_value(self):
        errors = core.validate(
            core.COMMANDS["xvg_compare"],
            {**FORM_SAMPLES["xvg_compare"], "showMV": "CI"},
        )
        assert errors == []

    def test_xpm_show_rejects_imshow_mode(self):
        """`imshow` is reachable only by leaving `-m` unset, it is not a choice."""
        errors = core.validate(
            core.COMMANDS["xpm_show"],
            {**FORM_SAMPLES["xpm_show"], "mode": "imshow"},
        )
        assert [error.field for error in errors] == ["mode"]

    def test_missing_file_is_reported(self):
        errors = core.validate(
            core.COMMANDS["xvg_show"], {"input": [os.path.join(FIXTURES, "nope.xvg")]}
        )
        assert [error.field for error in errors] == ["input"]
        assert "file not found" in errors[0].message

    def test_wrong_suffix_is_reported(self):
        errors = core.validate(
            core.COMMANDS["xpm_show"], {"input": [_fixture("xvg", "gyrate.xvg")]}
        )
        assert [error.field for error in errors] == ["input"]
        assert ".xpm" in errors[0].message

    def test_grouped_files_are_validated_part_by_part(self):
        """`xvg_ave_bar` writes a group as comma joined files (Parameters splits it)."""
        errors = core.validate(
            core.COMMANDS["xvg_ave_bar"],
            {
                "input": [
                    _fixture("xvg", "bar_0_0.xvg") + "," + _fixture("xvg", "bar_0_1.xvg")
                ],
                "columns": ["1"],
            },
        )
        assert errors == []

    def test_grouped_files_report_the_missing_part(self):
        errors = core.validate(
            core.COMMANDS["xvg_ave_bar"],
            {
                "input": [_fixture("xvg", "bar_0_0.xvg") + ",/nope/missing.xvg"],
                "columns": ["1"],
            },
        )
        assert [error.field for error in errors] == ["input"]

    def test_zero_is_a_real_value(self):
        errors = core.validate(
            core.COMMANDS["xvg_show"], {"input": FORM_SAMPLES["xvg_show"]["input"],
                                        "begin": 0, "xmin": 0.0}
        )
        assert errors == []

    def test_blank_optional_values_are_not_errors(self):
        errors = core.validate(
            core.COMMANDS["xvg_show"],
            {"input": FORM_SAMPLES["xvg_show"]["input"], "title": "  ",
             "legends": [], "begin": None},
        )
        assert errors == []


# ============================================================================
# build_argv() / INV-3 / INV-4
# ============================================================================


class TestBuildArgv:
    """argv assembly and the output isolation rules."""

    def test_basic_argv_starts_with_the_command(self, tmp_path):
        argv = core.build_argv(
            core.COMMANDS["xvg_show"], FORM_SAMPLES["xvg_show"], tmp_path
        )
        assert argv[0] == "xvg_show"
        assert argv[1] == "-f"
        assert argv[2] == _fixture("xvg", "gyrate.xvg")
        assert "-ns" in argv
        assert argv[argv.index("-eg") + 1] == "matplotlib"

    def test_empty_values_are_skipped(self, tmp_path):
        argv = core.build_argv(
            core.COMMANDS["xvg_show"],
            {"input": FORM_SAMPLES["xvg_show"]["input"], "title": "",
             "legends": [], "begin": None, "xmin": ""},
            tmp_path,
        )
        assert "-t" not in argv
        assert "-l" not in argv
        assert "-b" not in argv
        assert "-xmin" not in argv

    def test_zero_and_false_like_values_are_kept(self, tmp_path):
        argv = core.build_argv(
            core.COMMANDS["xvg_show"],
            {"input": FORM_SAMPLES["xvg_show"]["input"], "begin": 0, "xmin": 0.0},
            tmp_path,
        )
        assert argv[argv.index("-b") + 1] == "0"
        assert argv[argv.index("-xmin") + 1] == "0.0"

    def test_multi_text_is_expanded(self, tmp_path):
        argv = core.build_argv(
            core.COMMANDS["xvg_compare"],
            {**FORM_SAMPLES["xvg_compare"], "legends": ["RMSD", "Gyrate"]},
            tmp_path,
        )
        start = argv.index("-l")
        assert argv[start:start + 3] == ["-l", "RMSD", "Gyrate"]

    def test_groups_of_xvg_ave_bar_stay_one_token_each(self, tmp_path):
        """One row is one group: ``-f a1,a2 b`` must not be flattened to files."""
        argv = core.build_argv(
            core.COMMANDS["xvg_ave_bar"],
            {"input": ["a1.xvg,a2.xvg", "b.xvg"], "columns": ["1"]},
            tmp_path,
        )

        start = argv.index("-f")
        assert argv[start:start + 3] == ["-f", "a1.xvg,a2.xvg", "b.xvg"]
        columns = argv.index("-c")
        assert argv[columns + 1] == "1"
        assert argv[columns + 2].startswith("-")

    def test_choice_value_is_passed_as_one_token(self, tmp_path):
        argv = core.build_argv(
            core.COMMANDS["xvg_compare"],
            {**FORM_SAMPLES["xvg_compare"], "showMV": "CI"},
            tmp_path,
        )
        assert argv[argv.index("-smv") + 1] == "CI"

    def test_numbers_are_rendered_from_text(self, tmp_path):
        argv = core.build_argv(
            core.COMMANDS["xvg_show"],
            {"input": FORM_SAMPLES["xvg_show"]["input"], "begin": "100",
             "xmin": "0.5"},
            tmp_path,
        )
        assert argv[argv.index("-b") + 1] == "100"
        assert argv[argv.index("-xmin") + 1] == "0.5"

    def test_invalid_number_is_rejected(self, tmp_path):
        with pytest.raises(ValueError):
            core.build_argv(
                core.COMMANDS["xvg_show"],
                {"input": FORM_SAMPLES["xvg_show"]["input"], "begin": "abc"},
                tmp_path,
            )

    @pytest.mark.parametrize("name", sorted(core.FIGURE_COMMANDS))
    def test_figure_argv_is_headless_and_isolated(self, name, tmp_path):
        """INV-3: every figure argv carries -ns, -eg matplotlib and a run dir -o."""
        argv = core.build_argv(core.COMMANDS[name], FORM_SAMPLES[name], tmp_path)
        assert "-ns" in argv
        assert argv.count("-eg") == 1
        assert argv[argv.index("-eg") + 1] == "matplotlib"
        outputs = list(_output_tokens(argv))
        figure_outputs = [value for flag, value in outputs if flag == "-o"]
        assert len(figure_outputs) == 1
        assert _inside(figure_outputs[0], tmp_path)
        assert os.path.basename(figure_outputs[0]) == f"{name}.png"

    def test_figure_output_is_rewritten_even_when_the_form_supplies_one(self, tmp_path):
        argv = core.build_argv(
            core.COMMANDS["xvg_show"],
            {**FORM_SAMPLES["xvg_show"], "output": "../../escape.png"},
            tmp_path,
        )
        assert argv.count("-o") == 1
        expected = os.path.join(os.path.realpath(str(tmp_path)), "xvg_show.png")
        assert argv[argv.index("-o") + 1] == expected

    @pytest.mark.parametrize("format_name", core.FIGURE_FORMATS)
    def test_the_figure_output_uses_the_requested_format(self, format_name, tmp_path):
        """``-o`` carries ``<command>.<format>``; the default stays ``png``."""
        argv = core.build_argv(
            core.COMMANDS["xvg_show"],
            FORM_SAMPLES["xvg_show"],
            tmp_path,
            format_name,
        )
        figure_outputs = [
            value for flag, value in _output_tokens(argv) if flag == "-o"
        ]
        assert len(figure_outputs) == 1
        assert _inside(figure_outputs[0], tmp_path)
        assert os.path.basename(figure_outputs[0]) == f"xvg_show.{format_name}"

    def test_an_unknown_output_format_is_refused(self, tmp_path):
        with pytest.raises(ValueError):
            core.build_argv(
                core.COMMANDS["xvg_show"],
                FORM_SAMPLES["xvg_show"],
                tmp_path,
                "bmp",
            )

    def test_a_blank_format_means_png(self):
        assert core.figure_format(None) == "png"
        assert core.figure_format("") == "png"

    def test_the_format_error_names_every_allowed_value(self):
        with pytest.raises(ValueError) as error:
            core.figure_format("bmp")
        for name in core.FIGURE_FORMATS:
            assert name in str(error.value)

    @pytest.mark.parametrize("name", sorted(CSV_COMMANDS))
    def test_csv_of_a_figure_command_lands_in_the_run_dir(self, name, tmp_path):
        form = {**FORM_SAMPLES[name], "csv": "../../escape.csv"}
        argv = core.build_argv(core.COMMANDS[name], form, tmp_path)
        csv_values = [value for flag, value in _output_tokens(argv) if flag == "-csv"]
        assert len(csv_values) == 1
        assert _inside(csv_values[0], tmp_path)
        assert os.path.basename(csv_values[0]) == "escape.csv"

    @pytest.mark.parametrize("name", sorted(CSV_COMMANDS))
    def test_csv_stays_out_unless_the_form_asks_for_it(self, name, tmp_path):
        """A blank csv field writes no table at all; the option is opt-in."""
        form = {key: value for key, value in FORM_SAMPLES[name].items() if key != "csv"}
        argv = core.build_argv(core.COMMANDS[name], form, tmp_path)

        assert "-csv" not in argv

    @pytest.mark.parametrize(
        "name",
        sorted(set(core.COMMANDS) - CSV_COMMANDS),
    )
    def test_no_csv_for_commands_without_the_option(self, name, tmp_path):
        argv = core.build_argv(core.COMMANDS[name], FORM_SAMPLES[name], tmp_path)
        assert "-csv" not in argv

    @pytest.mark.parametrize("name", sorted(CSV_COMMANDS))
    def test_csv_traversal_is_neutralised(self, name, tmp_path):
        """INV-4: a `..` heavy `-csv` value is rebuilt inside the run directory."""
        argv = core.build_argv(
            core.COMMANDS[name],
            {**FORM_SAMPLES[name], "csv": "..\\..\\..\\escape.csv"},
            tmp_path,
        )
        values = [value for flag, value in _output_tokens(argv) if flag == "-csv"]
        assert len(values) == 1, (name, argv)
        assert ".." not in values[0].replace("\\", "/").split("/")
        assert _inside(values[0], tmp_path)
        assert os.path.basename(values[0]) == "escape.csv"

    def test_no_interpreter_or_module_in_the_argv(self, tmp_path):
        for name, form in FORM_SAMPLES.items():
            argv = core.build_argv(core.COMMANDS[name], form, tmp_path)
            assert argv[0] == name
            assert sys.executable not in argv
            assert all("DuIvyTools.DuIvyTools" not in token for token in argv)

    def test_a_space_survives_as_a_real_legend(self, tmp_path):
        """A blank legend is how DIT hides a legend, so a space is a value."""
        form = dict(FORM_SAMPLES["xvg_show"])
        form["legends"] = [" "]
        argv = core.build_argv(core.COMMANDS["xvg_show"], form, tmp_path)

        assert "-l" in argv
        assert argv[argv.index("-l") + 1] == " "

    def test_a_blank_legend_list_is_passed_as_empty_labels(self, tmp_path):
        """Hide legend submits empty strings: DIT drops them in matplotlib."""
        form = dict(FORM_SAMPLES["xvg_show"])
        form["legends"] = ["", "", ""]
        argv = core.build_argv(core.COMMANDS["xvg_show"], form, tmp_path)

        assert "-l" in argv
        assert argv[argv.index("-l") + 1: argv.index("-l") + 4] == ["", "", ""]

    def test_no_legend_rows_means_the_flag_is_absent(self, tmp_path):
        """No rows at all is "not set": DIT then uses the legends of the file."""
        form = dict(FORM_SAMPLES["xvg_show"])
        form["legends"] = []
        argv = core.build_argv(core.COMMANDS["xvg_show"], form, tmp_path)

        assert "-l" not in argv

    def test_run_dir_may_be_given_as_text(self, tmp_path):
        argv = core.build_argv(
            core.COMMANDS["xvg_show"], FORM_SAMPLES["xvg_show"], str(tmp_path)
        )
        assert _inside(argv[argv.index("-o") + 1], tmp_path)


# ============================================================================
# preview()
# ============================================================================


class TestPreview:
    """The read-only command line preview."""

    def test_preview_quotes_spaces(self):
        text = core.preview(["xvg_show", "-f", "/tmp/a b/c.xvg"])
        assert text == "xvg_show -f '/tmp/a b/c.xvg'"

    def test_preview_keeps_plain_tokens(self):
        assert core.preview(["xvg_rama", "-f", "rama.xvg"]) == "xvg_rama -f rama.xvg"

    def test_preview_of_a_full_figure_argv(self, tmp_path):
        argv = core.build_argv(
            core.COMMANDS["xvg_show"], FORM_SAMPLES["xvg_show"], tmp_path
        )
        text = core.preview(argv)
        assert text.startswith("xvg_show -f ")
        assert "-ns -eg matplotlib" in text
        assert text.count(str(tmp_path)) == 1


# ============================================================================
# confine()
# ============================================================================


class TestConfine:
    """A path may never leave the mounted workspace."""

    @pytest.fixture
    def workspace(self, tmp_path):
        root = tmp_path / "ws"
        (root / "sub").mkdir(parents=True)
        (root / "sub" / "x.xvg").write_text("@title \"t\"\n0 1\n", encoding="utf-8")
        return root

    def test_relative_path_is_accepted(self, workspace):
        resolved = core.confine(workspace, "sub/x.xvg")
        assert resolved == (workspace / "sub" / "x.xvg").resolve()

    def test_absolute_path_inside_is_accepted(self, workspace):
        target = workspace / "sub" / "x.xvg"
        assert core.confine(workspace, str(target)) == target.resolve()

    def test_root_itself_is_accepted(self, workspace):
        assert core.confine(workspace, ".") == workspace.resolve()

    @pytest.mark.parametrize(
        "raw",
        [
            "../escape.xvg",
            "..\\escape.xvg",
            "sub/../../escape.xvg",
            "sub/../sub/../../escape.xvg",
            "..",
        ],
    )
    def test_parent_reference_is_rejected(self, workspace, raw):
        with pytest.raises(core.OutOfRoot):
            core.confine(workspace, raw)

    def test_absolute_path_outside_is_rejected(self, workspace, tmp_path):
        outside = tmp_path / "outside.txt"
        outside.write_text("x", encoding="utf-8")
        with pytest.raises(core.OutOfRoot):
            core.confine(workspace, str(outside))

    def test_empty_path_is_rejected(self, workspace):
        with pytest.raises(core.OutOfRoot):
            core.confine(workspace, "   ")

    def test_out_of_root_is_a_value_error(self):
        assert issubclass(core.OutOfRoot, ValueError)


# ============================================================================
# resolve_input() / resolve_inputs()
# ============================================================================


class TestResolveInputs:
    """A submitted row is one path: existing and of the suffix the command reads."""

    @pytest.fixture
    def tree(self, tmp_path):
        root = tmp_path / "inputs"
        (root / "xvg").mkdir(parents=True)
        (root / "xvg" / "x.xvg").write_text('@title "x"\n0 1\n', encoding="utf-8")
        (root / "y.xpm").write_text("/* xpm */\n", encoding="utf-8")
        return root

    def test_absolute_path_is_returned(self, tree):
        target = tree / "xvg" / "x.xvg"
        assert core.resolve_input(str(target), (".xvg",)) == os.path.realpath(target)

    def test_relative_path_is_resolved_against_the_cwd(self, tree, monkeypatch):
        monkeypatch.chdir(tree)
        assert core.resolve_input("xvg/x.xvg", (".xvg",)) == os.path.realpath(
            tree / "xvg" / "x.xvg"
        )

    def test_missing_file_raises(self, tree):
        with pytest.raises(ValueError):
            core.resolve_input(str(tree / "xvg" / "absent.xvg"), (".xvg",))

    def test_wrong_suffix_raises(self, tree):
        with pytest.raises(ValueError):
            core.resolve_input(str(tree / "y.xpm"), (".xvg",))

    def test_blank_path_raises(self):
        with pytest.raises(ValueError):
            core.resolve_input("   ", (".xvg",))

    def test_home_is_expanded(self, tree, monkeypatch):
        monkeypatch.setenv("HOME", str(tree))
        monkeypatch.setenv("USERPROFILE", str(tree))
        assert core.resolve_input("~/xvg/x.xvg", (".xvg",)) == os.path.realpath(
            tree / "xvg" / "x.xvg"
        )


class TestGroupedInputs:
    """``xvg_ave_bar`` reads one row as one group: files joined by commas.

    The row stays one argv token; DIT itself splits it on commas and makes one
    bar per token. Every part is resolved like a single input, and an error
    names the row so the form can point at the offending line.
    """

    @pytest.fixture
    def tree(self, tmp_path):
        root = tmp_path / "groups"
        root.mkdir()
        for name in ("a1.xvg", "a2.xvg", "b.xvg"):
            (root / name).write_text('@title "x"\n0 1\n', encoding="utf-8")
        (root / "other.xpm").write_text("/* xpm */\n", encoding="utf-8")
        return root

    def test_only_xvg_ave_bar_reads_groups(self):
        for name, spec in core.COMMANDS.items():
            assert core.takes_file_groups(spec) is (name == "xvg_ave_bar"), name

    def test_a_single_file_row_stays_one_token(self, tree):
        path = os.path.realpath(tree / "a1.xvg")
        assert core.resolve_grouped_inputs([str(path)], (".xvg",)) == [path]

    def test_the_files_of_a_group_are_joined_by_commas(self, tree):
        a1 = os.path.realpath(tree / "a1.xvg")
        a2 = os.path.realpath(tree / "a2.xvg")

        tokens = core.resolve_grouped_inputs([f"  {a1} , {a2}  "], (".xvg",))

        assert tokens == [a1 + "," + a2]

    def test_every_row_becomes_one_token(self, tree):
        a1 = os.path.realpath(tree / "a1.xvg")
        a2 = os.path.realpath(tree / "a2.xvg")
        b = os.path.realpath(tree / "b.xvg")

        tokens = core.resolve_grouped_inputs([f"{a1},{a2}", b], (".xvg",))

        assert tokens == [a1 + "," + a2, b]

    def test_a_missing_part_names_the_row_and_the_path(self, tree):
        a1 = os.path.realpath(tree / "a1.xvg")
        missing = os.path.join(str(tree), "absent.xvg")
        row = a1 + "," + missing

        with pytest.raises(ValueError) as error:
            core.resolve_grouped_inputs([row], (".xvg",))

        message = str(error.value)
        assert message.startswith(row + ":")
        assert "file not found" in message
        assert os.path.realpath(missing) in message

    def test_the_wrong_suffix_names_the_row(self, tree):
        row = str(tree / "other.xpm")

        with pytest.raises(ValueError) as error:
            core.resolve_grouped_inputs([row], (".xvg",))

        assert str(error.value).startswith(row + ":")
        assert ".xvg" in str(error.value)

    def test_an_empty_part_is_rejected(self, tree):
        a1 = os.path.realpath(tree / "a1.xvg")
        a2 = os.path.realpath(tree / "a2.xvg")
        row = f"{a1},,{a2}"

        with pytest.raises(ValueError) as error:
            core.resolve_grouped_inputs([row], (".xvg",))

        assert str(error.value) == row + ": empty file in group"

    def test_a_blank_row_is_rejected(self):
        with pytest.raises(ValueError, match="path is empty"):
            core.resolve_grouped_inputs(["   "], (".xvg",))


# ============================================================================
# scan_workspace()
# ============================================================================


class TestScanWorkspace:
    """Only the four plotting suffixes are listed, one group per family."""

    @pytest.fixture
    def workspace(self, tmp_path):
        root = tmp_path / "ws"
        (root / "sub" / "deep").mkdir(parents=True)
        (root / ".hidden_dir").mkdir()
        (root / "a.xvg").write_text("hello", encoding="utf-8")
        (root / "b.xpm").write_text("hello!", encoding="utf-8")
        (root / "c.ndx").write_text("hi", encoding="utf-8")
        (root / "d.gro").write_text("hey", encoding="utf-8")
        (root / "e.pdb").write_text("ignored", encoding="utf-8")
        (root / "f.mdp").write_text("ignored", encoding="utf-8")
        (root / ".hidden.xvg").write_text("ignored", encoding="utf-8")
        (root / ".hidden_dir" / "z.xvg").write_text("ignored", encoding="utf-8")
        (root / "sub" / "g.xvg").write_text("x", encoding="utf-8")
        (root / "sub" / "deep" / "h.ndx").write_text("y", encoding="utf-8")
        (root / "note.dat").write_text("d", encoding="utf-8")
        (root / "readme.txt").write_text("t", encoding="utf-8")
        (root / "covar.ascii").write_text("a", encoding="utf-8")
        (root / "sub" / "nested.dat").write_text("n", encoding="utf-8")
        (root / ".hidden_dir" / "z.dat").write_text("ignored", encoding="utf-8")
        (root / ".hidden.txt").write_text("ignored", encoding="utf-8")
        (root / "k.bin").write_text("ignored", encoding="utf-8")
        (root / "sub" / "deep" / "matrix.xpm").write_text("y", encoding="utf-8")
        (root / "sub" / "ac.agr").write_text("ac", encoding="utf-8")
        (root / "traj.xmgr").write_text("xmgr", encoding="utf-8")
        return root

    def test_groups_cover_every_supported_kind(self, workspace):
        index = core.scan_workspace(workspace)
        assert isinstance(index, core.WorkspaceIndex)
        assert set(index.groups) == set(core.SUPPORTED_INPUT_KINDS) == {
            "xvg",
            "xpm",
            "dat",
            "agr",
        }

    def test_entries_are_classified_by_suffix(self, workspace):
        index = core.scan_workspace(workspace)
        assert {entry.name for entry in index.groups["xvg"]} == {
            "a.xvg",
            "g.xvg",
        }
        assert {entry.name for entry in index.groups["xpm"]} == {
            "b.xpm",
            "matrix.xpm",
        }
        assert {entry.name for entry in index.groups["dat"]} == {
            "nested.dat",
            "note.dat",
        }
        assert {entry.name for entry in index.groups["agr"]} == {
            "ac.agr",
            "traj.xmgr",
        }

    def test_unconsumable_suffixes_are_not_listed(self, workspace):
        """Only the four plotting families are listed, whatever else is present."""
        index = core.scan_workspace(workspace)
        listed = {entry.name for entries in index.groups.values() for entry in entries}
        for name in (
            "c.ndx",
            "d.gro",
            "e.pdb",
            "f.mdp",
            "readme.txt",
            "covar.ascii",
            "k.bin",
        ):
            assert name not in listed
        # A .dat / .agr is a plotting input now, so it must be listed under its
        # own family instead of being silently dropped.
        assert listed & {"note.dat", "nested.dat"} == {"note.dat", "nested.dat"}
        assert "ac.agr" in listed and "traj.xmgr" in listed
        assert index.others == ()

    def test_others_defaults_to_empty(self):
        """The field keeps old two-argument construction working."""
        index = core.WorkspaceIndex(root="/tmp", groups={})
        assert index.others == ()

    def test_missing_root_yields_no_others(self, tmp_path):
        index = core.scan_workspace(tmp_path / "does_not_exist")
        assert index.others == ()

    def test_per_directory_cap_counts_indexed_files(self, tmp_path, monkeypatch):
        monkeypatch.setattr(core, "MAX_FILES_PER_DIR", 2)
        root = tmp_path / "cap"
        root.mkdir()
        for index in range(5):
            (root / f"f{index}.xvg").write_text("x", encoding="utf-8")
            (root / f"o{index}.dat").write_text("x", encoding="utf-8")
        scanned = core.scan_workspace(root)
        total = sum(len(entries) for entries in scanned.groups.values())
        assert total == 2
        assert scanned.others == ()

    def test_picker_files_cover_the_four_kinds(self, workspace):
        index = core.scan_workspace(workspace)
        picked = core.picker_files(index)
        kinds = {item["kind"] for item in picked}
        assert kinds == {"xvg", "xpm", "dat", "agr"}
        names = {item["name"] for item in picked}
        assert "a.xvg" in names
        assert "b.xpm" in names
        assert "sub/g.xvg" in names
        assert "sub/deep/matrix.xpm" in names
        assert "note.dat" in names
        assert "sub/nested.dat" in names
        assert "sub/ac.agr" in names
        assert "traj.xmgr" in names
        assert "c.ndx" not in names
        assert "d.gro" not in names

    def test_picker_files_are_sorted_and_unique(self, workspace):
        index = core.scan_workspace(workspace)
        picked = core.picker_files(index)
        names = [item["name"] for item in picked]
        assert names == sorted(names, key=lambda name: (name.lower(), name))
        assert len(names) == len(set(names))
        paths = [os.path.normcase(item["path"]) for item in picked]
        assert len(paths) == len(set(paths))

    def test_picker_files_paths_are_absolute_and_inside(self, workspace):
        index = core.scan_workspace(workspace)
        for item in core.picker_files(index):
            assert os.path.isabs(item["path"])
            assert os.path.isfile(item["path"])
            assert os.path.realpath(item["path"]).startswith(
                os.path.realpath(index.root)
            )
            assert set(item) == {"path", "name", "kind"}

    def test_picker_files_of_a_missing_workspace_are_empty(self, tmp_path):
        index = core.scan_workspace(tmp_path / "does_not_exist")
        assert core.picker_files(index) == []

    def test_hidden_entries_are_skipped(self, workspace):
        index = core.scan_workspace(workspace)
        listed = {entry.path for entries in index.groups.values() for entry in entries}
        assert ".hidden.xvg" not in listed
        assert not any(path.startswith(".hidden_dir/") for path in listed)

    def test_paths_are_relative_and_posix(self, workspace):
        index = core.scan_workspace(workspace)
        for entries in index.groups.values():
            for entry in entries:
                assert not os.path.isabs(entry.path)
                assert "\\" not in entry.path
        assert {entry.path for entry in index.groups["xvg"]} == {
            "a.xvg",
            "sub/g.xvg",
        }
        assert {entry.path for entry in index.groups["xpm"]} == {
            "b.xpm",
            "sub/deep/matrix.xpm",
        }

    def test_entries_carry_size_and_mtime(self, workspace):
        index = core.scan_workspace(workspace)
        for entries in index.groups.values():
            for entry in entries:
                assert entry.size > 0
                assert entry.mtime_ns > 0
                assert entry.kind in core.SUPPORTED_INPUT_KINDS

    def test_entries_are_sorted(self, workspace):
        index = core.scan_workspace(workspace)
        for entries in index.groups.values():
            assert list(entries) == sorted(
                entries, key=lambda entry: (entry.path.lower(), entry.path)
            )

    def test_root_is_absolute(self, workspace):
        index = core.scan_workspace(workspace)
        assert os.path.isabs(index.root)
        assert os.path.realpath(index.root) == os.path.realpath(str(workspace))

    def test_missing_root_yields_an_empty_index(self, tmp_path):
        index = core.scan_workspace(tmp_path / "does_not_exist")
        assert set(index.groups) == set(core.SUPPORTED_INPUT_KINDS)
        assert all(entries == () for entries in index.groups.values())

    def test_fixture_tree_is_scannable(self):
        index = core.scan_workspace(FIXTURES)
        assert index.groups["xvg"]
        assert index.groups["xpm"]
        assert index.groups["dat"]
        assert index.groups["agr"]
        assert set(index.groups) == {"xvg", "xpm", "dat", "agr"}
        assert index.others == ()
        names = {item["name"] for item in core.picker_files(index)}
        assert "xvg/gyrate.xvg" in names
        assert "xpm/gibbs.xpm" in names
        # The cpptraj / Grace fixtures are plotting inputs now, so the legacy
        # scan lists them; .ndx / .gro stay out of the indexed families.
        assert "dssp/2023dssp.dat" in names
        assert "amber/cpptraj/standard_1d.dat" in names
        assert "amber/cpptraj/grace_single.agr" in names
        assert not any(name.endswith(".ndx") for name in names)
        assert not any(name.endswith(".gro") for name in names)


# ============================================================================
# The parsing helpers are gone
# ============================================================================


class TestParsingHelpersAreGone:
    """The interface never parses a file, so the parsing helpers are gone.

    These assertions are the tombstone: a well meaning patch that brings a
    parser, a prefill or a recent workspace store back into ``core`` has to
    delete them first, which is exactly the moment to ask why.
    """

    REMOVED = (
        "file_metadata",
        "columns_for",
        "prefill_labels",
        "recent_workspaces",
        "remember_workspace",
        "_parse_metadata",
        "_metadata_failure",
        "_dit_silence",
        "_ListHandler",
        "_extract_error",
        "_cache_dir",
        "_recent_file",
        "RECENT_WORKSPACES_LIMIT",
        "CACHE_DIR_ENV",
        "_ANSI_RE",
    )

    @pytest.mark.parametrize("name", REMOVED)
    def test_the_symbol_is_not_defined(self, name):
        assert hasattr(core, name) is False, name

    def test_no_param_carries_a_meta_key(self):
        """Nothing is prefilled, so a parameter has no header key to prefill from."""
        fields = {field.name for field in dataclasses.fields(core.ParamSpec)}
        assert "meta_key" not in fields

    def test_core_names_no_cache_or_home_directory(self):
        """Writes stay inside the runs root; only inputs may expand ``~``."""
        source = _read(CORE_PATH)
        for needle in (
            ".cache",
            "Path.home",
            "file_metadata",
            "prefill_labels",
            "recent_workspaces",
        ):
            assert needle not in source, needle

    def test_every_param_keeps_its_tier(self):
        """``tier`` survives the deletion: the panel still groups the fields."""
        for name, spec in core.COMMANDS.items():
            for param in spec.params:
                assert param.tier in PARAM_TIERS, (name, param.name)



# ============================================================================
# scan_artifacts()
# ============================================================================


class TestScanArtifacts:
    """Artifact classification for the result panel."""

    @pytest.fixture
    def run_dir(self, tmp_path):
        root = tmp_path / "run"
        (root / "nested").mkdir(parents=True)
        (root / "fig.png").write_bytes(b"\x89PNG\r\n\x1a\n0000")
        (root / "plot.svg").write_text("<svg/>", encoding="utf-8")
        (root / "plot.pdf").write_text("%PDF", encoding="utf-8")
        (root / "plot.html").write_text("<html></html>", encoding="utf-8")
        (root / "out.csv").write_text("a,b\n1,2\n", encoding="utf-8")
        (root / "out.dat").write_text("1 2\n", encoding="utf-8")
        (root / "out.xvg").write_text("@title\n0 1\n", encoding="utf-8")
        (root / "style.mplstyle").write_text("axes.facecolor: white\n", encoding="utf-8")
        (root / "blob.bin").write_bytes(b"\x00\x01")
        (root / "run.log").write_text("log", encoding="utf-8")
        (root / ".data.bin").write_bytes(b"\x00")
        (root / "nested" / "deep.xpm").write_text("x", encoding="utf-8")
        return root

    def test_classification(self, run_dir):
        artifacts = {item.name: item for item in core.scan_artifacts(run_dir)}
        assert artifacts["fig.png"].kind == "image"
        assert artifacts["plot.svg"].kind == "image"
        assert artifacts["plot.pdf"].kind == "document"
        assert artifacts["plot.html"].kind == "html"
        assert artifacts["out.csv"].kind == "text"
        assert artifacts["out.dat"].kind == "text"
        assert artifacts["out.xvg"].kind == "text"
        assert artifacts["style.mplstyle"].kind == "text"
        assert artifacts["blob.bin"].kind == "other"

    def test_run_log_is_not_an_artifact(self, run_dir):
        names = {item.name for item in core.scan_artifacts(run_dir)}
        assert core.RUN_LOG_NAME not in names

    def test_hidden_files_are_skipped(self, run_dir):
        names = {item.name for item in core.scan_artifacts(run_dir)}
        assert ".data.bin" not in names

    def test_nested_files_are_found(self, run_dir):
        artifacts = {item.rel_path: item for item in core.scan_artifacts(run_dir)}
        assert "nested/deep.xpm" in artifacts

    def test_sizes_and_relative_paths(self, run_dir):
        artifacts = core.scan_artifacts(run_dir)
        assert artifacts
        for item in artifacts:
            assert item.size >= 0
            assert not os.path.isabs(item.rel_path)
            assert "\\" not in item.rel_path
            assert item.rel_path.endswith(item.name)

    def test_artifacts_are_sorted(self, run_dir):
        artifacts = core.scan_artifacts(run_dir)
        assert artifacts == sorted(
            artifacts, key=lambda item: (item.rel_path.lower(), item.rel_path)
        )

    def test_missing_run_dir_yields_nothing(self, tmp_path):
        assert core.scan_artifacts(tmp_path / "missing") == []


# ============================================================================
# Packaging: the wheel must ship every subpackage
# ============================================================================


class TestPackaging:
    """``setup.py`` must discover the subpackages ``dit web`` imports."""

    def test_find_packages_covers_every_source_package(self):
        from setuptools import find_packages

        packages = set(find_packages(where=REPO_ROOT))
        assert {
            "DuIvyTools.DuIvyTools.web",
            "DuIvyTools.DuIvyTools.Commands",
            "DuIvyTools.DuIvyTools.Visualizer",
            "DuIvyTools.DuIvyTools.FileParser",
        } <= packages

    def test_setup_py_installs_the_discovered_packages(self):
        """A hand written list would pass the check above while shipping no web."""
        with open(os.path.join(REPO_ROOT, "setup.py"), encoding="utf-8") as handle:
            source = handle.read()

        assert "packages=find_packages(" in source
        # The only package setup.py drops is the legacy tree; dropping web would
        # ship a wheel the browser cannot drive.
        assert "DuIvyTools.DuIvyTools.web" not in source



# ============================================================================
# Plain (non figure) commands: schema, argv and template catalogue
# ============================================================================


class TestPlainCommandSchema:
    """The Phase 3A plain pilots, checked against their real ``__call__`` bodies."""

    def test_the_five_pilots_are_plain_commands(self):
        for name in EXPECTED_PLAIN_COMMANDS:
            spec = core.COMMANDS[name]
            assert spec.figure is False, name
            assert core.input_kind_of(spec) in core.INPUT_SUFFIXES, name

    def test_xpm2csv_and_xpm2dat_write_one_named_file(self):
        for name, output_name in (
            ("xpm2csv", "xpm2csv.csv"),
            ("xpm2dat", "xpm2dat.dat"),
        ):
            spec = core.COMMANDS[name]
            assert spec.input_kind == "xpm"
            assert spec.requires_output is True
            assert spec.output_name == output_name
            assert spec.multi_file is False
            assert {p.name for p in spec.params} == {
                "input",
                "xlabel",
                "ylabel",
                "zlabel",
                "xshrink",
                "yshrink",
                "zshrink",
                "xplus",
                "yplus",
                "zplus",
            }

    def test_xvg_ave_has_no_required_output_and_loops_over_files(self):
        """``xvg_ave.__call__`` has a ``for xvgfile in self.parm.input`` loop."""
        spec = core.COMMANDS["xvg_ave"]
        assert spec.input_kind == "xvg"
        assert spec.multi_file is True
        assert spec.requires_output is False
        assert spec.output_name == ""
        assert {p.name for p in spec.params} == {
            "input",
            "output",
            "begin",
            "end",
            "dt",
        }

    def test_ndx_show_loops_over_files_and_has_no_output(self):
        """``ndx_show.__call__`` prints every index file it is handed."""
        spec = core.COMMANDS["ndx_show"]
        assert spec.input_kind == "ndx"
        assert spec.multi_file is True
        assert spec.requires_output is False
        assert {p.name for p in spec.params} == {"input"}

    def test_mdp_gen_reads_no_file_and_chooses_a_template(self):
        spec = core.COMMANDS["mdp_gen"]
        assert spec.input_kind == "none"
        assert spec.requires_output is False
        assert spec.output_name == ""
        output = _param(spec, "output")
        assert output.kind == "choice"
        assert output.choices == core.MDP_TEMPLATES
        assert "input" not in {p.name for p in spec.params}


class TestPlainCommandArgv:
    """A plain command carries no figure flag and owns its output path."""

    @pytest.mark.parametrize(
        "name", sorted(EXPECTED_PLAIN_COMMANDS - {"show_style"})
    )
    def test_no_figure_flags_reach_a_plain_command(self, name, tmp_path):
        argv = core.build_argv(core.COMMANDS[name], FORM_SAMPLES[name], tmp_path)
        assert "-ns" not in argv
        assert "-eg" not in argv
        assert "matplotlib" not in argv

    def test_show_style_keeps_its_own_engine_flag(self, tmp_path):
        """``show_style`` really reads ``-eg``; it is a form field, not a figure flag."""
        argv = core.build_argv(
            core.COMMANDS["show_style"], FORM_SAMPLES["show_style"], tmp_path
        )
        assert "-ns" not in argv
        assert argv[argv.index("-eg") + 1] == "matplotlib"

    def test_requires_output_appends_the_server_owned_path(self, tmp_path):
        argv = core.build_argv(
            core.COMMANDS["xpm2csv"],
            {"input": FORM_SAMPLES["xpm2csv"]["input"]},
            tmp_path,
        )
        assert argv[0] == "xpm2csv"
        assert argv.count("-o") == 1
        target = argv[argv.index("-o") + 1]
        assert target == os.path.join(
            os.path.realpath(str(tmp_path)), "dit_gibbs.csv"
        )
        assert _inside(target, tmp_path)

    def test_xpm2dat_expands_its_output_template(self, tmp_path):
        argv = core.build_argv(
            core.COMMANDS["xpm2dat"], FORM_SAMPLES["xpm2dat"], tmp_path
        )
        target = argv[argv.index("-o") + 1]
        assert os.path.basename(target) == "dit_gibbs.dat"
        assert _inside(target, tmp_path)

    def test_xvg_ave_keeps_stdout_when_output_is_blank(self, tmp_path):
        argv = core.build_argv(
            core.COMMANDS["xvg_ave"], FORM_SAMPLES["xvg_ave"], tmp_path
        )
        assert "-o" not in argv
        files = argv[argv.index("-f") + 1:]
        assert files == FORM_SAMPLES["xvg_ave"]["input"]

    def test_xvg_ave_keeps_a_plain_output_name_inside_the_run_dir(self, tmp_path):
        argv = core.build_argv(
            core.COMMANDS["xvg_ave"],
            {**FORM_SAMPLES["xvg_ave"], "output": "ok.xvg"},
            tmp_path,
        )
        target = argv[argv.index("-o") + 1]
        assert target == os.path.join(os.path.realpath(str(tmp_path)), "ok.xvg")
        assert _inside(target, tmp_path)

    def test_xvg_ave_refuses_an_output_path(self, tmp_path):
        errors = core.validate(
            core.COMMANDS["xvg_ave"],
            {**FORM_SAMPLES["xvg_ave"], "output": "../../escape.dat"},
        )
        assert [error.field for error in errors] == ["output"]
        with pytest.raises(ValueError):
            core.build_argv(
                core.COMMANDS["xvg_ave"],
                {**FORM_SAMPLES["xvg_ave"], "output": "../../escape.dat"},
                tmp_path,
            )

    def test_ndx_show_passes_every_file(self, tmp_path):
        files = [
            _fixture("ndx", "hbond.ndx"),
            _fixture("ndx", "index.ndx"),
        ]
        argv = core.build_argv(
            core.COMMANDS["ndx_show"], {"input": files}, tmp_path
        )
        assert argv == ["ndx_show", "-f", *files]

    def test_mdp_gen_passes_the_chosen_template_as_a_bare_name(self, tmp_path):
        argv = core.build_argv(
            core.COMMANDS["mdp_gen"], {"output": "nvt.mdp"}, tmp_path
        )
        assert argv == ["mdp_gen", "-o", "nvt.mdp"]


class TestMdpTemplateScan:
    """The mdp catalogue is scanned at start up and degrades to an empty choice."""

    def test_the_shipped_templates_are_listed(self):
        assert core.MDP_TEMPLATES
        assert "nvt.mdp" in core.MDP_TEMPLATES
        assert "blank.mdp" in core.MDP_TEMPLATES
        assert core.MDP_TEMPLATES == tuple(sorted(core.MDP_TEMPLATES))

    def test_the_scan_only_takes_mdp_files(self, tmp_path):
        (tmp_path / "z.mdp").write_text("x", encoding="utf-8")
        (tmp_path / "a.mdp").write_text("x", encoding="utf-8")
        (tmp_path / "note.txt").write_text("x", encoding="utf-8")
        (tmp_path / "dir.mdp").mkdir()
        assert core.mdp_templates(tmp_path) == ("a.mdp", "z.mdp")

    def test_a_missing_directory_yields_an_empty_catalogue(self, tmp_path):
        assert core.mdp_templates(tmp_path / "gone") == ()

    def test_an_empty_catalogue_still_builds_a_valid_spec(self):
        spec = core.mdp_gen_spec(())
        output = _param(spec, "output")
        assert output.kind == "choice"
        assert output.choices == ()
        assert core.build_argv(spec, {}, "/tmp/run") == ["mdp_gen"]

    def test_the_spec_offers_the_scanned_templates(self):
        spec = core.mdp_gen_spec(("a.mdp", "b.mdp"))
        assert _param(spec, "output").choices == ("a.mdp", "b.mdp")


class TestPhase3BPlainCommands:
    """The five commands added on top of the Phase 3A plain framework."""

    def test_the_new_commands_are_plain_file_commands(self):
        for name in (
            "xpm_diff",
            "xpm_merge",
            "xvg_combine",
            "xvg_energy_compute",
            "show_style",
        ):
            spec = core.COMMANDS[name]
            assert spec.figure is False, name
            assert spec.output_kind == "file", name
            assert spec.writes_files is True, name

    @pytest.mark.parametrize("name", ("xpm_diff", "xpm_merge"))
    def test_the_xpm_binary_commands_require_exactly_two_files(self, name):
        spec = core.COMMANDS[name]
        two = FORM_SAMPLES[name]
        assert spec.input_kind == "xpm"
        assert spec.input_count == 2
        assert spec.requires_output is True
        assert spec.output_name == f"dit_{name}.xpm"
        assert len(spec.input_roles) == 2
        assert core.validate(spec, two) == []

        for wrong in (two["input"][:1], two["input"] + [two["input"][0]]):
            errors = core.validate(spec, {"input": wrong})
            assert [error.field for error in errors] == ["input"]
            assert "exactly 2 files" in errors[0].message

        run_dir = os.path.realpath("/tmp/run")
        argv = core.build_argv(spec, two, run_dir)
        start = argv.index("-f")
        assert argv[start + 1:start + 3] == two["input"]
        target = argv[argv.index("-o") + 1]
        assert target == os.path.join(run_dir, f"dit_{name}.xpm")

    def test_xvg_energy_compute_requires_exactly_three_files(self, tmp_path):
        spec = core.COMMANDS["xvg_energy_compute"]
        three = FORM_SAMPLES["xvg_energy_compute"]
        assert spec.input_count == 3
        assert spec.input_roles == ("prolig", "pro", "lig")
        assert spec.requires_output is True
        assert spec.output_name == "dit_energy_compute.xvg"
        assert core.validate(spec, three) == []

        for wrong in (three["input"][:2], three["input"] + [three["input"][0]]):
            errors = core.validate(spec, {"input": wrong})
            assert [error.field for error in errors] == ["input"]
            assert "exactly 3 files" in errors[0].message

        argv = core.build_argv(spec, three, tmp_path)
        assert argv[:5] == ["xvg_energy_compute", "-f", *three["input"]]
        assert argv[argv.index("-o") + 1] == os.path.join(
            os.path.realpath(str(tmp_path)), "dit_energy_compute.xvg"
        )

    def test_xvg_combine_sends_one_column_row_per_file(self, tmp_path):
        spec = core.COMMANDS["xvg_combine"]
        argv = core.build_argv(spec, FORM_SAMPLES["xvg_combine"], tmp_path)
        assert spec.columns_scope == "per_file"
        start = argv.index("-c")
        assert argv[start + 1:start + 3] == ["1", "1"]
        target = argv[argv.index("-o") + 1]
        assert target == os.path.join(
            os.path.realpath(str(tmp_path)), "dit_xvg_combine.xvg"
        )

    def test_show_style_engine_and_output_are_a_form_pair(self, tmp_path):
        spec = core.COMMANDS["show_style"]
        output = _param(spec, "output")
        engine = _param(spec, "engine")
        assert spec.input_kind == "none"
        assert spec.requires_output is False
        assert engine.choices == core.STYLE_ENGINES
        assert "plotext" not in engine.choices
        assert output.kind == "choice"
        assert output.choices_source == "engine"
        assert dict(output.choices_map) == core.STYLE_TEMPLATES
        assert dict(output.choice_defaults) == core.STYLE_DEFAULTS
        assert output.choices == core.STYLE_TEMPLATES["matplotlib"]

        assert core.validate(
            spec, {"engine": "plotly", "output": "DIT.json"}
        ) == []
        errors = core.validate(
            spec, {"engine": "plotly", "output": "DIT.mplstyle"}
        )
        assert [error.field for error in errors] == ["output"]

        argv = core.build_argv(spec, FORM_SAMPLES["show_style"], tmp_path)
        assert argv == [
            "show_style",
            "-eg",
            "matplotlib",
            "-o",
            "DIT.mplstyle",
        ]

    def test_each_style_engine_has_its_own_scanned_catalogue(self):
        assert set(core.STYLE_TEMPLATES) == set(core.STYLE_ENGINES)
        assert "DIT.mplstyle" in core.STYLE_TEMPLATES["matplotlib"]
        assert "DIT.json" in core.STYLE_TEMPLATES["plotly"]
        assert core.STYLE_TEMPLATES["gnuplot"] == ("DIT.gpstyle",)
        assert core.style_templates("plotext") == ()

    def test_the_style_scan_only_takes_the_engine_suffix(self, tmp_path):
        (tmp_path / "z.mplstyle").write_text("x", encoding="utf-8")
        (tmp_path / "a.mplstyle").write_text("x", encoding="utf-8")
        (tmp_path / "DIT.json").write_text("{}", encoding="utf-8")
        (tmp_path / "dir.mplstyle").mkdir()
        assert core.style_templates("matplotlib", tmp_path) == (
            "a.mplstyle",
            "z.mplstyle",
        )


# ============================================================================
# Phase 3C: the last five CLI commands
# ============================================================================


class TestPhase3CPlainCommands:
    """find_center / dssp / dccm_ascii / ndx_add / ndx_split."""

    NEW_COMMANDS = (
        "find_center",
        "dssp",
        "dccm_ascii",
        "ndx_add",
        "ndx_split",
    )

    @pytest.mark.parametrize("name", NEW_COMMANDS)
    def test_the_new_commands_are_plain_other_commands(self, name):
        spec = core.COMMANDS[name]
        assert spec.figure is False
        assert spec.group == "other"
        assert spec.input_kind in core.INPUT_SUFFIXES

    def test_find_center_reads_gro_and_optional_ndx(self):
        spec = core.COMMANDS["find_center"]
        assert spec.input_kinds == ("gro", "ndx")
        assert spec.input_kind == "gro"
        assert spec.input_required is True
        assert spec.multi_file is False
        assert _param(spec, "input").accepts == (".gro", ".ndx")
        assert _param(spec, "mode").choices == ("AllAtoms",)
        assert _param(spec, "group").web_only is True
        assert core.input_suffixes_of(spec) == (".gro", ".ndx")

    def test_find_center_group_is_required_only_with_an_index_file(self):
        spec = core.COMMANDS["find_center"]
        gro = _fixture("gro", "test.gro")
        ndx = _fixture("ndx", "index.ndx")

        assert core.validate(spec, {"input": [gro]}) == []
        errors = core.validate(spec, {"input": [gro, ndx]})
        assert [error.field for error in errors] == ["group"]
        assert core.validate(spec, {"input": [gro, ndx], "group": "Protein"}) == []

    def test_find_center_requires_one_file_per_kind(self):
        spec = core.COMMANDS["find_center"]
        gro = _fixture("gro", "test.gro")
        ndx = _fixture("ndx", "index.ndx")

        only_ndx = core.validate(spec, {"input": [ndx], "group": "Protein"})
        assert [error.field for error in only_ndx] == ["input"]
        assert ".gro" in only_ndx[0].message
        duplicated = core.validate(
            spec, {"input": [gro, gro], "group": "Protein"}
        )
        assert [error.field for error in duplicated] == ["input"]
        assert ".gro" in duplicated[0].message

    def test_find_center_group_never_reaches_the_argv(self):
        argv = core.build_argv(
            core.COMMANDS["find_center"], FORM_SAMPLES["find_center"], "/tmp/run"
        )
        assert "--group" not in argv
        assert "Protein" not in argv
        assert argv[:2] == ["find_center", "-f"]

    def test_find_center_stdin_is_the_selected_group(self):
        spec = core.COMMANDS["find_center"]
        gro = _fixture("gro", "test.gro")
        ndx = _fixture("ndx", "index.ndx")

        assert core.stdin_text(spec, {"input": [gro]}) is None
        assert core.stdin_text(
            spec, {"input": [gro, ndx], "group": "Protein"}
        ) == "Protein\n"
        assert core.stdin_text(
            spec, {"input": [gro, ndx], "group": " 2 "}
        ) == "2\n"
        # The CLI calls input() for every ndx file, whatever -m says, so the
        # selection is forwarded for AllAtoms too instead of hanging on EOF.
        assert core.stdin_text(
            spec, {"input": [gro, ndx], "group": "Protein", "mode": "AllAtoms"}
        ) == "Protein\n"

    def test_stdin_of_every_other_command_is_empty(self):
        for name, spec in core.COMMANDS.items():
            if name == "find_center":
                continue
            assert core.stdin_text(spec, FORM_SAMPLES[name]) is None, name

    def test_dssp_writes_its_three_artifacts_from_one_prefix(self, tmp_path):
        spec = core.COMMANDS["dssp"]
        argv = core.build_argv(spec, FORM_SAMPLES["dssp"], tmp_path)
        assert argv[0] == "dssp"
        assert argv[argv.index("-c") + 1] == "1-43"
        # DIT splits `-o` at the first dot, so the web layer hands over the bare
        # name and keeps it inside the run directory through cwd=<run_dir>.
        assert argv[argv.index("-o") + 1] == "dssp.xpm"
        assert spec.output_name == "dssp.xpm"
        assert spec.requires_output is True

    def test_dccm_ascii_names_its_own_output(self, tmp_path):
        spec = core.COMMANDS["dccm_ascii"]
        argv = core.build_argv(spec, FORM_SAMPLES["dccm_ascii"], tmp_path)
        target = argv[argv.index("-o") + 1]
        assert os.path.basename(target) == "dccm.xpm"
        assert _inside(target, tmp_path)
        assert argv[argv.index("-f") + 1] == _fixture("dccm", "covapic.dat")

    def test_ndx_add_accepts_an_empty_file_area(self):
        spec = core.COMMANDS["ndx_add"]
        assert spec.input_required is False
        form = {"columns": ["1-10-2,20-23"], "additional_list": ["lig"]}
        assert core.validate(spec, form) == []
        assert core.build_argv(spec, form, "/tmp/run") == [
            "ndx_add",
            "-c",
            "1-10-2,20-23",
            "-al",
            "lig",
            "-o",
            os.path.join(os.path.realpath("/tmp/run"), "index.ndx"),
        ]

    def test_ndx_add_forwards_appended_group_to_its_input(self):
        form = {
            "input": [_fixture("ndx", "index.ndx")],
            "columns": ["1-10"],
            "additional_list": ["lig"],
        }
        argv = core.build_argv(core.COMMANDS["ndx_add"], form, "/tmp/run")
        assert argv[:3] == ["ndx_add", "-f", _fixture("ndx", "index.ndx")]
        assert "-c" in argv and "-al" in argv

    def test_ndx_split_takes_exactly_two_additional_values(self):
        spec = core.COMMANDS["ndx_split"]
        base = {"input": [_fixture("ndx", "index.ndx")]}
        errors = core.validate(spec, {**base, "additional_list": "Protein"})
        assert [error.field for error in errors] == ["additional_list"]
        assert core.validate(spec, FORM_SAMPLES["ndx_split"]) == []
        argv = core.build_argv(spec, FORM_SAMPLES["ndx_split"], "/tmp/run")
        assert argv[argv.index("-al") + 1: argv.index("-al") + 3] == [
            "Protein",
            "3",
        ]

    def test_ndx_split_refuses_a_non_positive_or_non_integer_count(self):
        spec = core.COMMANDS["ndx_split"]
        base = {"input": [_fixture("ndx", "index.ndx")]}
        for raw in ("Protein 0", "Protein -2", "Protein x", "Protein 2.5", "Protein"):
            errors = core.validate(spec, {**base, "additional_list": raw})
            assert [error.field for error in errors] == ["additional_list"], raw

    @pytest.mark.parametrize(
        "name", ("dssp", "dccm_ascii", "ndx_add", "ndx_split")
    )
    def test_requires_output_is_confined_to_the_run_dir(self, name, tmp_path):
        spec = core.COMMANDS[name]
        argv = core.build_argv(spec, FORM_SAMPLES[name], tmp_path)
        target = argv[argv.index("-o") + 1]
        assert os.path.basename(target) == spec.output_name
        if name == "dssp":
            assert os.path.dirname(target) == ""
        else:
            assert target == os.path.join(
                os.path.realpath(str(tmp_path)), spec.output_name
            )
            assert _inside(target, tmp_path)

    @pytest.mark.parametrize(
        "output_name", ("../escape.xpm", "sub/dir.xpm", "sub\\dir.xpm")
    )
    def test_a_requires_output_name_must_be_a_basename(self, output_name, tmp_path):
        spec = dataclasses.replace(
            core.COMMANDS["dccm_ascii"], output_name=output_name
        )
        with pytest.raises(ValueError):
            core.build_argv(spec, FORM_SAMPLES["dccm_ascii"], tmp_path)

    def test_input_required_matches_whether_the_file_area_may_stay_empty(self):
        for name, spec in core.COMMANDS.items():
            if spec.input_kind == "none":
                continue
            fields = {error.field for error in core.validate(spec, {})}
            assert ("input" in fields) is spec.input_required, name


# ============================================================================
# The per-command presentation contract (PERCMD-CORE)
# ============================================================================

#: ``(legend_scope, legend_suffix, auto_title, auto_xlabel, auto_ylabel,
#: label_mode)`` per command, read off the command source. A command absent
#: from the table keeps the dataclass defaults.
DEFAULT_PRESENTATION = (
    "per_column",
    False,
    True,
    True,
    True,
    "file",
)
EXPECTED_PRESENTATION = {
    "xvg_show": DEFAULT_PRESENTATION,
    "xvg_compare": ("per_column", True, False, True, True, "file"),
    "xvg_show_distribution": ("per_column", True, False, False, False, "none"),
    "xvg_show_scatter": ("per_file", False, True, True, True, "columns"),
    "xvg_show_stack": ("per_layer", False, False, False, False, "none"),
    # The CLI appends " - <file>" to the default box legends itself
    # (xvgCommands.py, the ``f"{legend} - {xvg.xvgfile}"`` line), so the web
    # layer must reproduce the basename form rather than drop the suffix.
    "xvg_box_compare": ("per_column", True, False, True, True, "file"),
    "xvg_ave_bar": ("per_group", True, False, True, False, "file"),
    "xvg_rama": ("none", False, True, True, True, "none"),
    "xvg_ave": ("none", False, True, True, True, "none"),
    "xvg_combine": ("per_column", False, False, True, False, "columns"),
    "xpm_show": ("none", False, True, True, True, "file"),
    "xpm2csv": ("none", False, True, True, True, "file"),
    "xpm2dat": ("none", False, True, True, True, "file"),
    "xpm_diff": ("per_column", False, False, True, True, "file"),
    "xpm_merge": ("per_column", False, False, True, True, "file"),
    "dssp": ("per_column", False, False, False, False, "file"),
    # dat_show never takes a title (the CLI has no caption) and never takes a y
    # label (a dat file carries none): only the X label is read from the header.
    "dat_show": ("per_column", True, False, True, False, "file"),
    # A matrix has axes but no series, so it has no legend at all; its title
    # stays empty and both axis labels come from the row label column.
    "dat_matrix": ("none", False, False, True, True, "file"),
    "agr_show": ("per_column", True, True, True, True, "file"),
}


class TestPerCommandPresentationContract:
    """The frozen per-command label/legend table, command by command."""

    def test_the_table_names_every_restricted_command(self):
        assert set(EXPECTED_PRESENTATION) <= set(core.COMMANDS)
        assert {
            name
            for name, spec in core.COMMANDS.items()
            if (spec.legend_scope, spec.legend_suffix, spec.auto_title,
                spec.auto_xlabel, spec.auto_ylabel, spec.label_mode)
            != DEFAULT_PRESENTATION
        } <= set(EXPECTED_PRESENTATION)

    @pytest.mark.parametrize("name", sorted(core.COMMANDS))
    def test_presentation_fields(self, name):
        spec = core.COMMANDS[name]
        expected = EXPECTED_PRESENTATION.get(name, DEFAULT_PRESENTATION)
        observed = (
            spec.legend_scope,
            spec.legend_suffix,
            spec.auto_title,
            spec.auto_xlabel,
            spec.auto_ylabel,
            spec.label_mode,
        )
        assert observed == expected, name

    def test_the_new_command_fields_keep_their_documented_defaults(self):
        spec = core.CommandSpec(
            name="not_a_command",
            summary="",
            group="xvg",
            output_kind="figure",
            writes_files=False,
            params=(),
        )
        assert spec.legend_scope == "per_column"
        assert spec.legend_suffix is False
        assert spec.auto_title is True
        assert spec.auto_xlabel is True
        assert spec.auto_ylabel is True
        assert spec.label_mode == "file"
        assert spec.input_roles == ()
        assert spec.formats == core.FIGURE_FORMATS
        assert spec.input_note == ""
        assert spec.output_template == ""
        assert spec.param_modes == {}

    def test_the_new_param_fields_keep_their_documented_defaults(self):
        spec = core.ParamSpec(
            name="field",
            flag="-f",
            long_flag="--field",
            kind="text",
            help="a field",
        )
        assert spec.split_whitespace is False
        assert spec.minimum is None


class TestPerCommandDetails:
    """The remaining per-command details: roles, templates, formats, defaults."""

    def test_fixed_count_commands_declare_one_role_per_file(self):
        expected = {
            "xpm_diff": ("minuend", "subtrahend"),
            "xpm_merge": ("left-top", "right-bottom"),
            "xvg_energy_compute": ("prolig", "pro", "lig"),
        }
        for name, roles in expected.items():
            spec = core.COMMANDS[name]
            assert spec.input_roles == roles, name
            assert len(spec.input_roles) == spec.input_count, name

    def test_only_the_fixed_count_commands_declare_roles(self):
        with_roles = {
            name for name, spec in core.COMMANDS.items() if spec.input_roles
        }
        assert with_roles == {"xpm_diff", "xpm_merge", "xvg_energy_compute"}

    def test_xvg_rama_is_png_only(self):
        spec = core.COMMANDS["xvg_rama"]
        assert spec.formats == ("png",)
        assert core.command_format(spec, None) == "png"
        with pytest.raises(ValueError):
            core.command_format(spec, "svg")
        with pytest.raises(ValueError):
            core.build_argv(spec, FORM_SAMPLES["xvg_rama"], "/tmp/run", "pdf")
        argv = core.build_argv(spec, FORM_SAMPLES["xvg_rama"], "/tmp/run", "png")
        assert argv[argv.index("-o") + 1].endswith("xvg_rama.png")

    def test_the_other_figure_commands_accept_every_figure_format(self):
        for name in sorted(core.FIGURE_COMMANDS - {"xvg_rama"}):
            spec = core.COMMANDS[name]
            assert spec.formats == core.FIGURE_FORMATS, name
            for format_name in core.FIGURE_FORMATS:
                assert core.command_format(spec, format_name) == format_name

    def test_an_unknown_format_is_still_refused_before_the_command(self):
        with pytest.raises(ValueError):
            core.command_format(core.COMMANDS["xvg_show"], "bmp")

    def test_output_templates_expand_the_first_input_stem(self):
        cases = {
            "xpm2csv": ("gibbs.xpm", "dit_gibbs.csv"),
            "xpm2dat": ("gibbs.xpm", "dit_gibbs.dat"),
        }
        for name, (source, expected) in cases.items():
            spec = core.COMMANDS[name]
            assert spec.output_template, name
            argv = core.build_argv(
                spec, {"input": [_fixture("xpm", source)]}, "/tmp/run"
            )
            target = argv[argv.index("-o") + 1]
            assert os.path.basename(target) == expected, name
            assert os.path.dirname(target) == os.path.realpath("/tmp/run")

    def test_output_template_uses_the_stem_not_the_suffix(self):
        spec = core.COMMANDS["xpm2csv"]
        argv = core.build_argv(
            spec, {"input": [_fixture("xpm", "dccm.xpm")]}, "/tmp/run"
        )
        assert os.path.basename(argv[argv.index("-o") + 1]) == "dit_dccm.csv"

    def test_split_whitespace_sends_one_token_per_word(self):
        spec = core.COMMANDS["ndx_split"]
        param = _param(spec, "additional_list")
        assert param.kind == "text"
        assert param.split_whitespace is True
        assert param.nargs == 2
        argv = core.build_argv(spec, FORM_SAMPLES["ndx_split"], "/tmp/run")
        start = argv.index("-al")
        assert argv[start + 1:start + 3] == ["Protein", "3"]
        # It is one field, not two tokens the browser has to submit.
        assert core.validate(
            spec,
            {
                "input": [_fixture("ndx", "index.ndx")],
                "additional_list": "Protein 3",
            },
        ) == []

    def test_dt_is_never_below_one(self):
        spec = core.COMMANDS["xvg_show"]
        form = {**FORM_SAMPLES["xvg_show"], "dt": "0"}
        errors = core.validate(spec, form)
        assert [error.field for error in errors] == ["dt"]
        assert "at least 1" in errors[0].message
        with pytest.raises(ValueError):
            core.build_argv(spec, form, "/tmp/run")
        assert core.validate(spec, {**FORM_SAMPLES["xvg_show"], "dt": "2"}) == []

    def test_every_dt_field_carries_the_bound(self):
        for name, spec in core.COMMANDS.items():
            for param in spec.params:
                if param.name == "dt":
                    assert param.minimum == 1, name

    def test_dssp_dt_is_bounded_and_columns_is_one_line(self):
        spec = core.COMMANDS["dssp"]
        columns = _param(spec, "columns")
        assert columns.kind == "text"
        assert columns.nargs is None
        assert columns.help.strip()
        assert columns.help != ARGPARSE_TABLE[columns.flag]["help"]
        assert core.validate(
            spec, {**FORM_SAMPLES["dssp"], "dt": "-2"}
        )[0].field == "dt"
        assert _param(spec, "dt").minimum == 1

    def test_dssp_shows_the_real_label_defaults(self):
        spec = core.COMMANDS["dssp"]
        assert _param(spec, "xlabel").default == "Frame"
        assert _param(spec, "ylabel").default == "Residue"
        assert _param(spec, "title").default == "Secondary Structure"
        for name in ("xlabel", "ylabel", "title"):
            assert _param(spec, name).note == "", name
        assert (spec.auto_title, spec.auto_xlabel, spec.auto_ylabel) == (
            False,
            False,
            False,
        )

    def test_xpm_show_limits_are_integers(self):
        spec = core.COMMANDS["xpm_show"]
        for name in ("xmin", "xmax", "ymin", "ymax"):
            assert _param(spec, name).kind == "int", name
        assert core.validate(
            spec, {**FORM_SAMPLES["xpm_show"], "xmin": "0.5"}
        )[0].field == "xmin"
        assert core.validate(
            spec, {**FORM_SAMPLES["xpm_show"], "xmin": "2", "xmax": "8"}
        ) == []

    def test_the_colormap_is_left_to_the_style_sheet(self):
        for name in sorted(core.FIGURE_COMMANDS):
            spec = core.COMMANDS[name]
            for param in spec.params:
                if param.name == "colormap":
                    assert param.default is None, name
                    assert param.note == "", name

    def test_dccm_ascii_precision_defaults_to_three(self):
        spec = core.COMMANDS["dccm_ascii"]
        precision = _param(spec, "z_precision")
        assert precision.default == 3
        assert precision.note == ""
        argv = core.build_argv(
            spec,
            {**FORM_SAMPLES["dccm_ascii"], "z_precision": "3"},
            "/tmp/run",
        )
        assert argv[argv.index("--z_precision") + 1] == "3"

    def test_mdp_gen_requires_a_template_and_starts_on_the_first(self):
        spec = core.COMMANDS["mdp_gen"]
        output = _param(spec, "output")
        assert output.required is True
        assert output.default == core.MDP_TEMPLATES[0]
        assert [error.field for error in core.validate(spec, {})] == ["output"]
        argv = core.build_argv(spec, {"output": output.default}, "/tmp/run")
        assert argv == ["mdp_gen", "-o", core.MDP_TEMPLATES[0]]

    def test_an_empty_template_catalogue_stays_required_without_a_default(self):
        spec = core.mdp_gen_spec(())
        output = _param(spec, "output")
        assert output.required is True
        assert output.default is None
        assert output.choices == ()

    def test_ndx_add_pairs_one_name_with_one_expression(self):
        spec = core.COMMANDS["ndx_add"]
        errors = core.validate(
            spec,
            {
                "columns": ["1-10-2,20-23", "30-40"],
                "additional_list": ["lig"],
            },
        )
        assert {error.field for error in errors} == {"additional_list", "columns"}
        assert "same number of entries" in errors[0].message
        assert core.validate(
            spec,
            {
                "columns": ["1-10-2,20-23", "30-40"],
                "additional_list": ["lig", "pro"],
            },
        ) == []

    def test_only_flat_parameters_use_split_whitespace(self):
        fields = [
            (name, param.name)
            for name, spec in core.COMMANDS.items()
            for param in spec.params
            if param.split_whitespace
        ]
        assert fields == [("ndx_split", "additional_list")]

    def test_param_modes_only_name_the_mode_driven_fields(self):
        expected = {
            "xvg_show_distribution": {"additional_list": ("",)},
            "xpm_show": {
                "interpolation_fold": ("pcolormesh", "3d", "contour")
            },
            "dat_matrix": {
                "interpolation_fold": ("pcolormesh", "3d", "contour")
            },
        }
        for name, spec in core.COMMANDS.items():
            assert dict(spec.param_modes) == expected.get(name, {}), name


# ============================================================================
# Plot engines
# ============================================================================


class TestPlotEngines:
    """matplotlib stays the default; plotly writes one interactive HTML file."""

    def test_the_default_engine_is_matplotlib(self):
        assert core.DEFAULT_ENGINE == "matplotlib"
        assert core.FIGURE_ENGINES == ("matplotlib", "plotly")

    def test_every_figure_command_declares_both_engines(self):
        for name in sorted(core.FIGURE_COMMANDS):
            spec = core.COMMANDS[name]
            assert core.engines_for(spec) == core.FIGURE_ENGINES, name

    def test_every_plain_command_keeps_matplotlib_only(self):
        for name in sorted(set(core.COMMANDS) - core.FIGURE_COMMANDS):
            spec = core.COMMANDS[name]
            assert core.engines_for(spec) == ("matplotlib",), name

    def test_formats_follow_the_engine(self):
        spec = core.COMMANDS["xvg_show"]
        assert core.formats_for(spec, "matplotlib") == core.FIGURE_FORMATS
        assert core.formats_for(spec, "plotly") == ("html",)
        rama = core.COMMANDS["xvg_rama"]
        assert core.formats_for(rama, "matplotlib") == ("png",)
        assert core.formats_for(rama, "plotly") == ("html",)

    def test_an_undeclared_engine_is_refused(self):
        with pytest.raises(ValueError):
            core.formats_for(core.COMMANDS["xvg_show"], "gnuplot")
        with pytest.raises(ValueError):
            core.command_format(core.COMMANDS["xvg_show"], None, "gnuplot")

    def test_plotly_accepts_only_html(self):
        spec = core.COMMANDS["xvg_show"]
        assert core.command_format(spec, None, "plotly") == "html"
        assert core.command_format(spec, "", "plotly") == "html"
        assert core.command_format(spec, "html", "plotly") == "html"
        with pytest.raises(ValueError) as error:
            core.command_format(spec, "png", "plotly")
        message = str(error.value)
        assert "plotly" in message and "html" in message

    def test_plotly_argv_sets_the_engine_and_an_html_output(self, tmp_path):
        spec = core.COMMANDS["xvg_show"]
        argv = core.build_argv(
            spec, FORM_SAMPLES["xvg_show"], tmp_path, engine="plotly"
        )
        assert argv.count("-eg") == 1
        assert argv[argv.index("-eg") + 1] == "plotly"
        assert "-ns" in argv
        output = argv[argv.index("-o") + 1]
        assert _inside(output, tmp_path)
        assert os.path.basename(output) == "xvg_show.html"

    def test_plotly_refuses_an_image_format(self, tmp_path):
        with pytest.raises(ValueError):
            core.build_argv(
                core.COMMANDS["xvg_show"],
                FORM_SAMPLES["xvg_show"],
                tmp_path,
                "png",
                "plotly",
            )

    def test_an_undeclared_engine_is_refused_by_build_argv(self, tmp_path):
        with pytest.raises(ValueError):
            core.build_argv(
                core.COMMANDS["xvg_show"],
                FORM_SAMPLES["xvg_show"],
                tmp_path,
                engine="gnuplot",
            )

    def test_matplotlib_stays_the_default(self, tmp_path):
        argv = core.build_argv(
            core.COMMANDS["xvg_show"], FORM_SAMPLES["xvg_show"], tmp_path
        )
        assert argv[argv.index("-eg") + 1] == "matplotlib"
        assert os.path.basename(argv[argv.index("-o") + 1]) == "xvg_show.png"
