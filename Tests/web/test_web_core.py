"""
Test cases for web/core.py, the pure function layer of the DIT web interface.

The tests pin down the two things the web UI cannot get wrong:

* the command catalogue (ui-design §4): 24 commands, each appearing exactly once,
  every declared flag really existing in ``utils.Parameters``;
* the argv contract (plan D1/D5): figure commands always get ``-ns`` and
  ``-eg matplotlib``, and no output path can leave the per-job run directory.

They also cover validation, path confinement, workspace / artifact scanning and
``file_metadata``, which must survive DIT's ``sys.exit()`` style of error
reporting instead of letting it escape into a request thread.

No subprocess is started and nothing is written outside ``tmp_path``.
"""

import ast
import importlib.util
import json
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


def _detail(metadata, key):
    """Read one entry out of ``file_metadata``'s ordered details."""
    return dict(metadata["details"])[key]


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
    "xvg_ave": {"input": [_fixture("xvg", "gyrate.xvg")]},
    "xvg_energy_compute": {
        "input": [
            _fixture("xvg", "prolig_energy.xvg"),
            _fixture("xvg", "pro_energy.xvg"),
            _fixture("xvg", "lig_energy.xvg"),
        ]
    },
    "xvg_combine": {
        "input": [_fixture("xvg", "gyrate.xvg")],
        "columns": ["1"],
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
    "xpm2csv": {
        "input": [_fixture("xpm", "gibbs.xpm")],
        "output": "gibbs.csv",
    },
    "xpm2dat": {
        "input": [_fixture("xpm", "gibbs.xpm")],
        "output": "gibbs.dat",
    },
    "xpm_diff": {
        "input": [_fixture("xpm", "gibbs.xpm"), _fixture("xpm", "gibbs.xpm")],
        "output": "diff.xpm",
    },
    "xpm_merge": {
        "input": [_fixture("xpm", "gibbs.xpm"), _fixture("xpm", "gibbs.xpm")],
        "output": "merge.xpm",
    },
    "ndx_show": {"input": [_fixture("ndx", "hbond.ndx")]},
    "ndx_add": {
        "input": [_fixture("ndx", "index.ndx")],
        "columns": ["1-10"],
        "additional_list": ["lig"],
    },
    "ndx_split": {
        "input": [_fixture("ndx", "index.ndx")],
        "additional_list": ["1", "2"],
    },
    "find_center": {"input": [_fixture("gro", "test.gro")]},
    "mdp_gen": {"output": "nvt.mdp"},
    "show_style": {"output": "DIT.mplstyle"},
    "dccm_ascii": {
        "input": [_fixture("dccm", "covapic.dat")],
        "output": "dccm.xpm",
    },
    "dssp": {"input": [_fixture("dssp", "2023dssp.dat")]},
}

REQUIRED_FIELDS = {
    "xvg_show": {"input"},
    "xvg_compare": {"input", "columns"},
    "xvg_ave": {"input"},
    "xvg_energy_compute": {"input"},
    "xvg_combine": {"input", "columns"},
    "xvg_show_distribution": {"input", "columns"},
    "xvg_show_scatter": {"input", "columns"},
    "xvg_show_stack": {"input", "columns"},
    "xvg_box_compare": {"input", "columns"},
    "xvg_ave_bar": {"input", "columns"},
    "xvg_rama": {"input"},
    "xpm_show": {"input"},
    "xpm2csv": {"input"},
    "xpm2dat": {"input"},
    "xpm_diff": {"input"},
    "xpm_merge": {"input"},
    "ndx_show": {"input"},
    "ndx_add": {"columns", "additional_list"},
    "ndx_split": {"input", "additional_list"},
    "find_center": {"input"},
    "mdp_gen": set(),
    "show_style": set(),
    "dccm_ascii": {"input", "output"},
    "dssp": {"input"},
}

EXPECTED_INPUT_GROUPS = {    "xvg": (
        "xvg_show",
        "xvg_compare",
        "xvg_ave",
        "xvg_energy_compute",
        "xvg_combine",
        "xvg_show_distribution",
        "xvg_show_scatter",
        "xvg_show_stack",
        "xvg_box_compare",
        "xvg_ave_bar",
        "xvg_rama",
    ),
    "xpm": ("xpm_show", "xpm2csv", "xpm2dat", "xpm_diff", "xpm_merge"),
    "ndx": ("ndx_show", "ndx_add", "ndx_split"),
    "gro": ("find_center",),
}

#: Figure commands that also dump their data into a csv (plan: class A + `-csv`).
CSV_COMMANDS = frozenset(
    name
    for name, spec in core.COMMANDS.items()
    if any(param.name == "csv" for param in spec.params)
)


# ============================================================================
# INV-1: the command catalogue
# ============================================================================


class TestCommandCatalogue:
    """The 24 commands must live exactly once in the ownership table."""

    def test_command_count(self):
        assert len(core.COMMANDS) == 24

    def test_dit_exports_the_same_commands(self):
        assert len(DIT_CMDS) == 24
        assert set(core.COMMANDS) == set(DIT_CMDS)

    def test_every_command_appears_exactly_once(self):
        owned = [
            name for names in core.COMMANDS_FOR_INPUT.values() for name in names
        ] + list(core.TOOLBOX_COMMANDS)
        assert len(owned) == 24
        assert len(set(owned)) == 24
        assert set(owned) == set(DIT_CMDS)

    def test_input_groups_match_the_contract(self):
        assert core.COMMANDS_FOR_INPUT == EXPECTED_INPUT_GROUPS

    def test_group_sizes(self):
        sizes = {
            kind: len(names) for kind, names in core.COMMANDS_FOR_INPUT.items()
        }
        assert sizes == {"xvg": 11, "xpm": 5, "ndx": 3, "gro": 1}
        assert len(core.TOOLBOX_COMMANDS) == 4

    def test_toolbox_order_is_fixed(self):
        assert core.TOOLBOX_COMMANDS == (
            "mdp_gen",
            "show_style",
            "dssp",
            "dccm_ascii",
        )

    def test_supported_input_kinds(self):
        assert core.SUPPORTED_INPUT_KINDS == ("xvg", "xpm", "ndx", "gro")
        assert tuple(core.COMMANDS_FOR_INPUT) == core.SUPPORTED_INPUT_KINDS

    @pytest.mark.parametrize("kind,command", sorted(EXPECTED_INPUT_GROUPS.items()))
    def test_default_command_per_kind(self, kind, command):
        assert core.default_command(kind) == command[0]

    def test_default_command_rejects_unknown_kind(self):
        with pytest.raises(ValueError):
            core.default_command("pdb")

    @pytest.mark.parametrize("name", sorted(core.COMMANDS))
    def test_group_field_matches_ownership(self, name):
        spec = core.COMMANDS[name]
        if name in core.TOOLBOX_COMMANDS:
            assert spec.group == "tool"
        else:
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


class TestCommandClasses:
    """The figure / write / text split must stay exhaustive and disjoint."""

    def test_class_partition(self):
        figure = core.FIGURE_COMMANDS
        write = core.WRITE_COMMANDS
        text = core.TEXT_COMMANDS
        assert len(figure) == 9
        assert len(write) == 12
        assert len(text) == 3
        assert not (figure & write)
        assert not (figure & text)
        assert not (write & text)
        assert figure | write | text == set(core.COMMANDS)

    def test_expected_figure_commands(self):
        assert core.FIGURE_COMMANDS == frozenset(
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

    def test_expected_write_commands(self):
        assert core.WRITE_COMMANDS == frozenset(
            {
                "xvg_energy_compute",
                "xvg_combine",
                "xpm2csv",
                "xpm2dat",
                "xpm_diff",
                "xpm_merge",
                "mdp_gen",
                "show_style",
                "dccm_ascii",
                "dssp",
                "ndx_add",
                "ndx_split",
            }
        )

    def test_expected_text_commands(self):
        assert core.TEXT_COMMANDS == frozenset({"xvg_ave", "find_center", "ndx_show"})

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
                # `mdp_gen -o` is free text for the CLI but has to be one of the
                # bundled template names for the copy to happen, so the web layer
                # narrows that one flag itself.
                if param.choices:
                    assert name == "mdp_gen" and param.name == "output", param.name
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

    @pytest.mark.parametrize("name", sorted(core.WRITE_COMMANDS))
    def test_write_commands_expose_an_output_field(self, name):
        assert "output" in {param.name for param in core.COMMANDS[name].params}

    def test_input_accepts_match_the_owner_kind(self):
        for kind, names in core.COMMANDS_FOR_INPUT.items():
            for name in names:
                param = _param(core.COMMANDS[name], "input")
                assert param.accepts, name
                if name in ("dssp", "dccm_ascii"):
                    # ascii dumps of gmx: several suffixes are legitimate
                    continue
                assert param.accepts == ("." + kind,), name


class TestSlots:
    """Fixed-slot file fields keep their order and their exact arity."""

    def test_energy_compute_slots(self):
        param = _param(core.COMMANDS["xvg_energy_compute"], "input")
        assert param.slots == ("prolig.xvg", "pro.xvg", "lig.xvg")
        assert param.kind == "file_multi"

    @pytest.mark.parametrize("name", ["xpm_diff", "xpm_merge"])
    def test_two_slot_commands(self, name):
        param = _param(core.COMMANDS[name], "input")
        assert len(param.slots) == 2
        assert param.kind == "file_multi"

    @pytest.mark.parametrize("name", sorted(core.COMMANDS))
    def test_other_fields_are_variable_length(self, name):
        for param in core.COMMANDS[name].params:
            if param.slots:
                assert param.kind == "file_multi", param.name
                assert name in {"xvg_energy_compute", "xpm_diff", "xpm_merge"}

    def test_find_center_takes_a_single_gro(self):
        param = _param(core.COMMANDS["find_center"], "input")
        assert param.kind == "file"
        assert param.accepts == (".gro",)
        assert param.slots == ()
        assert param.nargs is None
        assert param.required is True

    def test_ascii_commands_accept_several_suffixes(self):
        for name in ("dssp", "dccm_ascii"):
            param = _param(core.COMMANDS[name], "input")
            assert ".dat" in param.accepts
            assert param.kind == "file"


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

    def test_ndx_add_requires_group_names_and_columns(self):
        errors = core.validate(core.COMMANDS["ndx_add"], {})
        assert {error.field for error in errors} == {"columns", "additional_list"}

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
        assert "不存在" in errors[0].message

    def test_wrong_suffix_is_reported(self):
        errors = core.validate(
            core.COMMANDS["xpm_show"], {"input": [_fixture("xvg", "gyrate.xvg")]}
        )
        assert [error.field for error in errors] == ["input"]
        assert ".xpm" in errors[0].message

    def test_single_file_field_rejects_a_list(self):
        errors = core.validate(
            core.COMMANDS["find_center"],
            {"input": [_fixture("gro", "test.gro"), _fixture("gro", "test.gro")]},
        )
        assert [error.field for error in errors] == ["input"]

    def test_slots_require_the_exact_count(self):
        source = FORM_SAMPLES["xvg_energy_compute"]["input"]
        errors = core.validate(
            core.COMMANDS["xvg_energy_compute"], {"input": source[:2]}
        )
        assert [error.field for error in errors] == ["input"]
        assert "3" in errors[0].message

    def test_slots_accept_the_exact_count(self):
        errors = core.validate(
            core.COMMANDS["xvg_energy_compute"], FORM_SAMPLES["xvg_energy_compute"]
        )
        assert errors == []

    @pytest.mark.parametrize("name", ["xpm_diff", "xpm_merge"])
    def test_two_slots_require_two_files(self, name):
        source = FORM_SAMPLES[name]["input"]
        assert core.validate(core.COMMANDS[name], {"input": source[:1]}) != []
        assert core.validate(core.COMMANDS[name], {"input": source * 2}) != []
        assert core.validate(core.COMMANDS[name], {"input": source}) == []

    def test_multi_text_arity(self):
        base = FORM_SAMPLES["ndx_split"]
        assert core.validate(core.COMMANDS["ndx_split"], {**base, "additional_list": ["1"]})
        assert (
            core.validate(
                core.COMMANDS["ndx_split"],
                {**base, "additional_list": ["1", "2", "3"]},
            )
            != []
        )
        assert (
            core.validate(
                core.COMMANDS["ndx_split"], {**base, "additional_list": ["1", "2"]}
            )
            == []
        )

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

    @pytest.mark.parametrize("name", sorted(core.WRITE_COMMANDS))
    def test_write_command_has_exactly_one_output(self, name, tmp_path):
        """INV-4: a write command carries one -o, and it cannot leave the run dir."""
        argv = core.build_argv(core.COMMANDS[name], FORM_SAMPLES[name], tmp_path)
        outputs = [value for flag, value in _output_tokens(argv) if flag == "-o"]
        assert len(outputs) == 1, (name, argv)
        value = outputs[0]
        assert ".." not in value.replace("\\", "/").split("/")
        if name in core._BARE_OUTPUT_COMMANDS:
            # DIT matches this string against its own catalog, cwd isolates it
            assert os.path.basename(value) == value
        else:
            assert _inside(value, tmp_path), (name, argv)

    @pytest.mark.parametrize("name", sorted(core.WRITE_COMMANDS))
    def test_default_output_name_is_injected(self, name, tmp_path):
        """Regression: DIT's own defaults are built from the absolute input path."""
        form = {
            key: value for key, value in FORM_SAMPLES[name].items() if key != "output"
        }
        argv = core.build_argv(core.COMMANDS[name], form, tmp_path)
        assert "-o" in argv, (name, argv)
        value = argv[argv.index("-o") + 1]
        expected = core._DEFAULT_OUTPUT_NAMES[name]
        assert os.path.basename(value) == expected
        if name in core._BARE_OUTPUT_COMMANDS:
            assert value == expected
        else:
            assert _inside(value, tmp_path)

    def test_xpm2csv_without_output_names_the_file_explicitly(self, tmp_path):
        """DIT would build `dit_<absolute path>.csv`, which cannot even be opened."""
        argv = core.build_argv(
            core.COMMANDS["xpm2csv"],
            {"input": [_fixture("xpm", "gibbs.xpm")]},
            tmp_path,
        )
        value = argv[argv.index("-o") + 1]
        assert value == os.path.join(
            os.path.realpath(str(tmp_path)), "xpm2csv.csv"
        )
        assert "gibbs.xpm" not in value

    def test_user_output_basename_is_preserved(self, tmp_path):
        argv = core.build_argv(
            core.COMMANDS["xpm2dat"],
            {"input": [_fixture("xpm", "gibbs.xpm")], "output": "mine.dat"},
            tmp_path,
        )
        assert os.path.basename(argv[argv.index("-o") + 1]) == "mine.dat"

    @pytest.mark.parametrize("name", sorted(CSV_COMMANDS))
    def test_csv_is_always_injected(self, name, tmp_path):
        form = {key: value for key, value in FORM_SAMPLES[name].items() if key != "csv"}
        argv = core.build_argv(core.COMMANDS[name], form, tmp_path)
        values = [value for flag, value in _output_tokens(argv) if flag == "-csv"]
        assert len(values) == 1, (name, argv)
        assert _inside(values[0], tmp_path)
        assert os.path.basename(values[0]) == f"{name}.csv"

    @pytest.mark.parametrize(
        "name",
        sorted(set(core.COMMANDS) - CSV_COMMANDS),
    )
    def test_no_csv_for_commands_without_the_option(self, name, tmp_path):
        argv = core.build_argv(core.COMMANDS[name], FORM_SAMPLES[name], tmp_path)
        assert "-csv" not in argv

    @pytest.mark.parametrize(
        "name,field",
        [
            ("xvg_combine", "output"),
            ("xpm2csv", "output"),
            ("ndx_add", "output"),
            ("dccm_ascii", "output"),
        ],
    )
    def test_output_traversal_is_neutralised(self, name, field, tmp_path):
        argv = core.build_argv(
            core.COMMANDS[name],
            {**FORM_SAMPLES[name], field: "../../../escape.dat"},
            tmp_path,
        )
        values = [value for flag, value in _output_tokens(argv)]
        assert values
        assert _inside(values[0], tmp_path)
        assert os.path.basename(values[0]) == "escape.dat"

    def test_mdp_gen_keeps_the_template_name_bare(self, tmp_path):
        argv = core.build_argv(core.COMMANDS["mdp_gen"], FORM_SAMPLES["mdp_gen"], tmp_path)
        assert argv == ["mdp_gen", "-o", "nvt.mdp"]

    def test_show_style_keeps_the_style_name_bare(self, tmp_path):
        argv = core.build_argv(
            core.COMMANDS["show_style"], FORM_SAMPLES["show_style"], tmp_path
        )
        assert argv == ["show_style", "-o", "DIT.mplstyle"]

    def test_dssp_keeps_the_stem_bare(self, tmp_path):
        argv = core.build_argv(
            core.COMMANDS["dssp"],
            {**FORM_SAMPLES["dssp"], "output": "dssp"},
            tmp_path,
        )
        assert argv[argv.index("-o") + 1] == "dssp"

    def test_no_interpreter_or_module_in_the_argv(self, tmp_path):
        for name, form in FORM_SAMPLES.items():
            argv = core.build_argv(core.COMMANDS[name], form, tmp_path)
            assert argv[0] == name
            assert sys.executable not in argv
            assert all("DuIvyTools.DuIvyTools" not in token for token in argv)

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
        assert core.preview(["ndx_show", "-f", "index.ndx"]) == "ndx_show -f index.ndx"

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
# scan_workspace()
# ============================================================================


class TestScanWorkspace:
    """Only the four consumable suffixes are listed."""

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
        return root

    def test_groups_cover_every_supported_kind(self, workspace):
        index = core.scan_workspace(workspace)
        assert isinstance(index, core.WorkspaceIndex)
        assert set(index.groups) == set(core.SUPPORTED_INPUT_KINDS)

    def test_entries_are_classified_by_suffix(self, workspace):
        index = core.scan_workspace(workspace)
        assert {entry.name for entry in index.groups["xvg"]} == {
            "a.xvg",
            "g.xvg",
        }
        assert [entry.name for entry in index.groups["xpm"]] == ["b.xpm"]
        assert {entry.name for entry in index.groups["ndx"]} == {"c.ndx", "h.ndx"}
        assert [entry.name for entry in index.groups["gro"]] == ["d.gro"]

    def test_pdb_and_mdp_are_not_listed(self, workspace):
        index = core.scan_workspace(workspace)
        listed = {entry.name for entries in index.groups.values() for entry in entries}
        listed |= {entry.name for entry in index.others}
        assert "e.pdb" not in listed
        assert "f.mdp" not in listed
        assert "k.bin" not in listed

    def test_other_files_are_indexed_separately(self, workspace):
        """The ascii dumps feed the pickers only; the groups stay untouched."""
        index = core.scan_workspace(workspace)
        in_groups = {
            entry.path for entries in index.groups.values() for entry in entries
        }
        others = {entry.path for entry in index.others}
        assert others == {
            "covar.ascii",
            "note.dat",
            "readme.txt",
            "sub/nested.dat",
        }
        assert not (others & in_groups)

    def test_other_files_carry_the_other_kind(self, workspace):
        index = core.scan_workspace(workspace)
        assert index.others
        for entry in index.others:
            assert entry.kind == core.OTHER_KIND
            assert entry.size > 0
            assert entry.mtime_ns > 0
            assert not os.path.isabs(entry.path)
            assert "\\" not in entry.path

    def test_other_files_are_sorted_like_the_groups(self, workspace):
        index = core.scan_workspace(workspace)
        assert list(index.others) == sorted(
            index.others, key=lambda entry: (entry.path.lower(), entry.path)
        )

    def test_hidden_entries_are_skipped_for_others(self, workspace):
        index = core.scan_workspace(workspace)
        paths = {entry.path for entry in index.others}
        assert ".hidden.txt" not in paths
        assert not any(path.startswith(".hidden_dir/") for path in paths)

    def test_others_defaults_to_empty(self):
        """The new field keeps old two-argument construction working."""
        index = core.WorkspaceIndex(root="/tmp", groups={})
        assert index.others == ()

    def test_missing_root_yields_no_others(self, tmp_path):
        index = core.scan_workspace(tmp_path / "does_not_exist")
        assert index.others == ()

    def test_per_directory_cap_covers_both_buckets(self, tmp_path, monkeypatch):
        monkeypatch.setattr(core, "MAX_FILES_PER_DIR", 2)
        root = tmp_path / "cap"
        root.mkdir()
        for index in range(5):
            (root / f"f{index}.xvg").write_text("x", encoding="utf-8")
            (root / f"o{index}.dat").write_text("x", encoding="utf-8")
        scanned = core.scan_workspace(root)
        total = sum(len(entries) for entries in scanned.groups.values())
        total += len(scanned.others)
        assert total == 2

    def test_picker_files_cover_all_five_kinds(self, workspace):
        index = core.scan_workspace(workspace)
        picked = core.picker_files(index)
        kinds = {item["kind"] for item in picked}
        assert kinds == {"xvg", "xpm", "ndx", "gro", "other"}
        names = {item["name"] for item in picked}
        assert "note.dat" in names
        assert "a.xvg" in names
        assert "sub/nested.dat" in names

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
        paths = {entry.path for entry in index.groups["xvg"]}
        assert paths == {"a.xvg", "sub/g.xvg"}
        ndx_paths = {entry.path for entry in index.groups["ndx"]}
        assert ndx_paths == {"c.ndx", "sub/deep/h.ndx"}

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
        assert index.groups["ndx"]
        assert index.groups["gro"]
        # the two ascii dumps of dssp / dccm_ascii live here, not in the groups
        assert {entry.name for entry in index.others} == {
            "2023dssp.dat",
            "covapic.dat",
        }
        names = {item["name"] for item in core.picker_files(index)}
        assert "dssp/2023dssp.dat" in names
        assert "dccm/covapic.dat" in names
        assert "xvg/gyrate.xvg" in names


# ============================================================================
# file_metadata()
# ============================================================================


class TestFileMetadata:
    """Metadata comes from DIT's own parsers, and failures are values, not raises."""

    def test_xvg_metadata(self):
        info = core.file_metadata(_fixture("xvg", "gyrate.xvg"))
        assert info["ok"] is True
        assert info["kind"] == "xvg"
        assert info["name"] == "gyrate.xvg"
        assert info["size"] > 0
        assert info["mtime_ns"] > 0
        assert info["summary"]
        assert _detail(info, "rows") > 100
        assert len(_detail(info, "columns")) == _detail(info, "column_num")
        assert _detail(info, "columns")[0]

    def test_xpm_metadata(self):
        info = core.file_metadata(_fixture("xpm", "gibbs.xpm"))
        assert info["ok"] is True
        assert info["kind"] == "xpm"
        assert _detail(info, "type") == "Continuous"
        assert _detail(info, "width") == _detail(info, "height") > 0
        low, high = _detail(info, "value_range")
        assert low <= high
        assert _detail(info, "legend")

    def test_ndx_metadata(self):
        info = core.file_metadata(_fixture("ndx", "hbond.ndx"))
        assert info["ok"] is True
        assert info["kind"] == "ndx"
        group_num = _detail(info, "group_num")
        assert group_num == len(_detail(info, "groups"))
        assert group_num == len(_detail(info, "atom_counts"))
        assert group_num > 0
        assert all(count > 0 for count in _detail(info, "atom_counts"))

    def test_gro_metadata(self):
        info = core.file_metadata(_fixture("gro", "test.gro"))
        assert info["ok"] is True
        assert info["kind"] == "gro"
        assert _detail(info, "atom_number") > 0
        assert _detail(info, "frame_num") >= 1

    def test_missing_file_returns_an_error(self, tmp_path):
        info = core.file_metadata(tmp_path / "nope.xvg")
        assert info["ok"] is False
        assert info["error"]
        assert info["name"] == "nope.xvg"

    def test_unsupported_suffix_returns_an_error(self):
        info = core.file_metadata(_fixture("gro", "test.pdb"))
        assert info["ok"] is False
        assert "不支持" in info["error"]

    def test_directory_returns_an_error(self, tmp_path):
        info = core.file_metadata(tmp_path / "folder.xvg")
        assert info["ok"] is False
        assert info["error"]

    def test_parse_error_does_not_escape_system_exit(self, tmp_path):
        """DIT's parsers call sys.exit() on bad input; that must become a value."""
        broken = tmp_path / "broken.xvg"
        broken.write_text(
            '@title "broken"\n@ xaxis label "t"\n0 1\n0 1 2\n', encoding="utf-8"
        )
        info = core.file_metadata(broken)
        assert info["ok"] is False
        assert info["error"]
        # the captured message is DIT's own text, not the generic fallback
        assert "columns" in info["error"].lower()

    def test_empty_file_returns_an_error(self, tmp_path):
        empty = tmp_path / "empty.xvg"
        empty.write_text("", encoding="utf-8")
        info = core.file_metadata(empty)
        assert info["ok"] is False
        assert info["error"]

    def test_garbage_xpm_returns_an_error(self, tmp_path):
        garbage = tmp_path / "garbage.xpm"
        garbage.write_text("this is not an xpm\n", encoding="utf-8")
        info = core.file_metadata(garbage)
        assert info["ok"] is False
        assert info["error"]

    def test_metadata_never_writes_into_the_source_directory(self):
        """INV-5/INV-6: reading metadata must not touch the file it reads."""
        path = _fixture("xvg", "rmsd.xvg")
        before = os.stat(path)
        core.file_metadata(path)
        after = os.stat(path)
        assert (before.st_size, before.st_mtime_ns) == (after.st_size, after.st_mtime_ns)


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


# ============================================================================
# recent_workspaces() / remember_workspace()
# ============================================================================


class TestRecentWorkspaces:
    """The recent workspace store stays small and survives a corrupt file."""

    @pytest.fixture(autouse=True)
    def cache_dir(self, tmp_path, monkeypatch):
        target = tmp_path / "cache"
        monkeypatch.setenv(core.CACHE_DIR_ENV, str(target))
        return target

    def test_empty_when_missing(self):
        assert core.recent_workspaces() == []

    def test_remember_puts_the_latest_first(self, tmp_path):
        first = tmp_path / "a"
        second = tmp_path / "b"
        core.remember_workspace(first)
        core.remember_workspace(second)
        stored = core.recent_workspaces()
        assert stored[0] == os.path.realpath(str(second))
        assert stored[1] == os.path.realpath(str(first))

    def test_remember_deduplicates(self, tmp_path):
        root = tmp_path / "a"
        core.remember_workspace(root)
        core.remember_workspace(root)
        assert core.recent_workspaces() == [os.path.realpath(str(root))]

    def test_remember_is_capped(self, tmp_path):
        for index in range(core.RECENT_WORKSPACES_LIMIT + 5):
            core.remember_workspace(tmp_path / f"ws{index}")
        stored = core.recent_workspaces()
        assert len(stored) == core.RECENT_WORKSPACES_LIMIT
        assert stored[0] == os.path.realpath(
            str(tmp_path / f"ws{core.RECENT_WORKSPACES_LIMIT + 4}")
        )

    def test_corrupt_store_is_read_as_empty(self, cache_dir):
        cache_dir.mkdir(parents=True, exist_ok=True)
        (cache_dir / "web_recent.json").write_text("{not json", encoding="utf-8")
        assert core.recent_workspaces() == []

    def test_corrupt_store_is_rebuilt_on_the_next_remember(self, cache_dir, tmp_path):
        cache_dir.mkdir(parents=True, exist_ok=True)
        (cache_dir / "web_recent.json").write_text("{not json", encoding="utf-8")
        root = tmp_path / "ws"
        core.remember_workspace(root)
        assert core.recent_workspaces() == [os.path.realpath(str(root))]

    def test_non_list_payload_is_read_as_empty(self, cache_dir):
        cache_dir.mkdir(parents=True, exist_ok=True)
        (cache_dir / "web_recent.json").write_text(
            json.dumps({"root": "/x"}), encoding="utf-8"
        )
        assert core.recent_workspaces() == []

    def test_store_keeps_only_strings(self, cache_dir):
        cache_dir.mkdir(parents=True, exist_ok=True)
        (cache_dir / "web_recent.json").write_text(
            json.dumps(["/a", 3, None, "  ", "/b"]), encoding="utf-8"
        )
        assert core.recent_workspaces() == ["/a", "/b"]
