"""
Test cases for web/core.py, the pure function layer of the DIT web interface.

The tests pin down the things the web UI cannot get wrong:

* the command catalogue: only the 9 commands that really draw a figure are
  exposed, each appearing exactly once, every declared flag really existing in
  ``utils.Parameters``; the other 15 CLI commands stay out of the web layer;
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
    ),
    "xpm": ("xpm_show",),
}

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
    }
)

#: The CLI commands that only print text, only write files, or only rewrite an
#: index / mdp file. They are deliberately absent from the web schema.
EXCLUDED_COMMANDS = frozenset(
    {
        "xvg_ave",
        "xvg_energy_compute",
        "xvg_combine",
        "xpm2csv",
        "xpm2dat",
        "xpm_diff",
        "xpm_merge",
        "ndx_show",
        "ndx_add",
        "ndx_split",
        "find_center",
        "mdp_gen",
        "show_style",
        "dssp",
        "dccm_ascii",
    }
)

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
    "xvg_compare": {"input", "columns"},
    "xvg_show_distribution": {"input", "columns", "mode", "additional_list"},
    "xvg_show_scatter": {"input", "columns", "colormap"},
    "xvg_show_stack": {"input", "columns"},
    "xvg_box_compare": {"input", "columns", "colormap", "mode"},
    "xvg_ave_bar": {"input", "columns", "additional_list"},
    "xvg_rama": {"input"},
    "xpm_show": {"input", "colormap", "mode"},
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
}

# ============================================================================
# INV-1: the command catalogue
# ============================================================================


class TestCommandCatalogue:
    """Only the plotting commands are exposed, each exactly once."""

    def test_command_count(self):
        assert len(core.COMMANDS) == 9

    def test_web_commands_are_a_subset_of_the_cli(self):
        """INV-1: the web layer exposes real CLI commands, not new ones."""
        assert len(core.COMMANDS) == 9
        assert set(core.COMMANDS) == EXPECTED_PLOTTING_COMMANDS
        assert set(core.COMMANDS) <= set(DIT_CMDS)
        # the CLI itself is untouched: all 24 commands still exist there
        assert len(DIT_CMDS) == 24

    def test_the_two_curve_commands_stay_apart(self):
        """A command is the unit of the left column, so the two curve commands
        are two entries: ``xvg_show`` needs no column choice, ``xvg_compare``
        does. Merging them would hide one of them behind the other."""
        assert "xvg_show" in core.COMMANDS
        assert "xvg_compare" in core.COMMANDS
        assert core.COMMANDS_FOR_INPUT["xvg"][:2] == ("xvg_show", "xvg_compare")

    def test_only_the_plotting_commands_are_exposed(self):
        assert set(core.COMMANDS) == EXPECTED_PLOTTING_COMMANDS

    def test_non_plotting_commands_are_excluded(self):
        """The 15 commands that never draw a figure must not be in the schema."""
        assert not (set(core.COMMANDS) & EXCLUDED_COMMANDS)
        # ... and they are still real commands, only hidden from the web layer
        assert EXCLUDED_COMMANDS <= set(DIT_CMDS)
        assert EXCLUDED_COMMANDS | set(core.COMMANDS) == set(DIT_CMDS)

    def test_every_command_appears_exactly_once(self):
        owned = [
            name for names in core.COMMANDS_FOR_INPUT.values() for name in names
        ] + list(core.TOOLBOX_COMMANDS)
        assert len(owned) == 9
        assert len(set(owned)) == 9
        assert set(owned) == set(core.COMMANDS)

    def test_input_groups_match_the_contract(self):
        assert core.COMMANDS_FOR_INPUT == EXPECTED_INPUT_GROUPS

    def test_group_sizes(self):
        sizes = {
            kind: len(names) for kind, names in core.COMMANDS_FOR_INPUT.items()
        }
        assert sizes == {"xvg": 8, "xpm": 1}

    def test_toolbox_is_empty(self):
        """No toolbox command draws a figure, so the section has nothing to list."""
        assert core.TOOLBOX_COMMANDS == ()

    def test_supported_input_kinds(self):
        assert core.SUPPORTED_INPUT_KINDS == ("xvg", "xpm")
        assert tuple(core.COMMANDS_FOR_INPUT) == core.SUPPORTED_INPUT_KINDS

    @pytest.mark.parametrize("kind,command", sorted(EXPECTED_INPUT_GROUPS.items()))
    def test_default_command_per_kind(self, kind, command):
        assert core.default_command(kind) == command[0]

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
        assert kind in core.SUPPORTED_INPUT_KINDS
        assert kind == core.COMMANDS[name].group

    def test_input_kind_of_every_command(self):
        kinds = {core.input_kind_of(spec) for spec in core.COMMANDS.values()}
        assert kinds == set(core.SUPPORTED_INPUT_KINDS)
        assert kinds <= set(core.SUPPORTED_INPUT_KINDS)

    def test_input_kind_of_rejects_an_unknown_group(self):
        spec = core.CommandSpec(
            name="not_a_command",
            summary="",
            group="pdb",
            output_kind="figure",
            writes_files=False,
            params=(),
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
        assert len(figure) == 9
        assert len(write) == 0
        assert len(text) == 0
        assert not (figure & write)
        assert not (figure & text)
        assert not (write & text)
        assert figure | write | text == set(core.COMMANDS)

    def test_expected_figure_commands(self):
        assert core.FIGURE_COMMANDS == EXPECTED_PLOTTING_COMMANDS

    def test_expected_write_commands(self):
        """A command that only writes a file has no place in the web layer."""
        assert core.WRITE_COMMANDS == frozenset()

    def test_expected_text_commands(self):
        """A command that only prints text has no place in the web layer."""
        assert core.TEXT_COMMANDS == frozenset()

    def test_csv_commands(self):
        assert CSV_COMMANDS == frozenset(
            {"xvg_compare", "xvg_show_distribution", "xvg_ave_bar"}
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
            assert param.flag in ARGPARSE_FLAGS, f"{name}: {param.flag} not in Parameters"

    @pytest.mark.parametrize("name", sorted(core.COMMANDS))
    def test_long_flag_matches_argparse(self, name):
        for param in core.COMMANDS[name].params:
            expected = ARGPARSE_TABLE[param.flag]["flags"][-1]
            assert param.long_flag == expected, f"{name}: {param.name}"

    @pytest.mark.parametrize("name", sorted(core.COMMANDS))
    def test_help_text_is_the_argparse_help_verbatim(self, name):
        for param in core.COMMANDS[name].params:
            assert param.help == ARGPARSE_TABLE[param.flag]["help"], param.name

    @pytest.mark.parametrize("name", sorted(core.COMMANDS))
    def test_choices_are_a_subset_of_argparse_choices(self, name):
        for param in core.COMMANDS[name].params:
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
            if param.kind == "choice":
                assert param.choices, param.name

    @pytest.mark.parametrize("name", sorted(core.COMMANDS))
    def test_params_follow_the_parameters_order(self, name):
        indexes = [CANONICAL_INDEX[param.flag] for param in core.COMMANDS[name].params]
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

    def test_input_accepts_match_the_owner_kind(self):
        for kind, names in core.COMMANDS_FOR_INPUT.items():
            for name in names:
                param = _param(core.COMMANDS[name], "input")
                assert param.accepts, name
                assert param.accepts == ("." + kind,), name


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
#: * every other multi-file command compares the column list count to the file
#:   count and refuses a mismatch, i.e. ``"per_file"``.
EXPECTED_FILE_SEMANTICS = {
    "xvg_show": (False, "none"),
    "xvg_compare": (True, "per_file"),
    "xvg_show_distribution": (True, "per_file"),
    "xvg_show_scatter": (True, "per_file"),
    "xvg_show_stack": (True, "per_file"),
    "xvg_box_compare": (True, "per_file"),
    "xvg_ave_bar": (True, "shared"),
    "xvg_rama": (False, "none"),
    "xpm_show": (False, "none"),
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
    def test_each_command_has_exactly_one_input_flag(self, name):
        """`-f` is a data option rendered by the file area, never by the panel."""
        inputs = [p for p in core.COMMANDS[name].params if p.flag == "-f"]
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


# ============================================================================
# scan_workspace()
# ============================================================================


class TestScanWorkspace:
    """Only the two suffixes a plotting command reads are listed."""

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
        return root

    def test_groups_cover_every_supported_kind(self, workspace):
        index = core.scan_workspace(workspace)
        assert isinstance(index, core.WorkspaceIndex)
        assert set(index.groups) == set(core.SUPPORTED_INPUT_KINDS) == {"xvg", "xpm"}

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

    def test_unconsumable_suffixes_are_not_listed(self, workspace):
        """`.ndx`/`.gro`/`.pdb`/`.mdp` and ascii dumps have no web command left."""
        index = core.scan_workspace(workspace)
        listed = {entry.name for entries in index.groups.values() for entry in entries}
        for name in (
            "c.ndx",
            "d.gro",
            "e.pdb",
            "f.mdp",
            "note.dat",
            "readme.txt",
            "covar.ascii",
            "nested.dat",
            "k.bin",
        ):
            assert name not in listed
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

    def test_picker_files_cover_the_two_kinds(self, workspace):
        index = core.scan_workspace(workspace)
        picked = core.picker_files(index)
        kinds = {item["kind"] for item in picked}
        assert kinds == {"xvg", "xpm"}
        names = {item["name"] for item in picked}
        assert "a.xvg" in names
        assert "b.xpm" in names
        assert "sub/g.xvg" in names
        assert "sub/deep/matrix.xpm" in names
        assert "note.dat" not in names
        assert "c.ndx" not in names
        assert "d.gro" not in names
        assert "sub/nested.dat" not in names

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
        assert set(index.groups) == {"xvg", "xpm"}
        assert index.others == ()
        names = {item["name"] for item in core.picker_files(index)}
        assert "xvg/gyrate.xvg" in names
        assert "xpm/gibbs.xpm" in names
        # the fixtures of the removed commands are not offered any more
        assert "dssp/2023dssp.dat" not in names
        assert not any(name.endswith(".ndx") for name in names)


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
        assert artifacts["plot.pdf"].kind == "image"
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

