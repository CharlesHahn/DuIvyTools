"""The command line contract: failure status and rejected options.

Two properties are checked here because a user cannot see them in a figure:

* a command that fails leaves a non zero exit status, so ``set -e``, CI and an
  agent can tell success from failure;
* an option the chosen command never reads is a usage error instead of a
  silently ignored argument that changes nothing in the output.

``COMMAND_FLAGS`` is compared with a fresh scan of the command sources, and with
the option names the web layer submits, so a new parameter read cannot make the
table silently reject a legitimate invocation.
"""

import ast
import os
import pathlib
import sys

import pytest

from DIT import DIT
from cli_schema import COMMAND_FLAGS, COMMANDS
from version import __version__

COMMANDS_DIR = (
    pathlib.Path(__file__).resolve().parents[1]
    / "DuIvyTools"
    / "DuIvyTools"
    / "Commands"
)


def run(argv, capsys=None):
    """Run the dispatcher with ``argv`` and return its exit status."""
    old = sys.argv
    sys.argv = ["dit", *argv]
    try:
        with pytest.raises(SystemExit) as caught:
            DIT().run()
    finally:
        sys.argv = old
    return caught.value.code


def test_command_failure_exits_non_zero(capsys):
    assert run(["xvg_ave", "-f", "/nonexistent/absent.xvg"]) == 1


def test_unknown_option_is_a_usage_error(capsys):
    assert run(["xvg_show", "-c", "1"]) == 2
    assert "does not accept" in capsys.readouterr().err


def test_accepted_option_reaches_the_command(capsys):
    # No -f: the command's own error, not the option check, decides the status.
    assert run(["xvg_show"]) == 1


# --------------------------------------------------------------------------- #
# The table against the sources
# --------------------------------------------------------------------------- #


def _is_parm(node):
    if isinstance(node, ast.Attribute):
        value = node.value
        if (
            isinstance(value, ast.Attribute)
            and isinstance(value.value, ast.Name)
            and value.value.id == "self"
            and value.attr == "parm"
        ):
            return True
        if isinstance(value, ast.Name) and value.id == "parm":
            return True
    return False


def _collect_reads(node, sink):
    for sub in ast.walk(node):
        if _is_parm(sub):
            sink.add(sub.attr)
        if (
            isinstance(sub, ast.Call)
            and isinstance(sub.func, ast.Attribute)
            and sub.func.attr == "get_parm"
            and sub.args
            and isinstance(sub.args[0], ast.Constant)
        ):
            sink.add(sub.args[0].value)


def _passes_parm(call):
    for argument in call.args:
        if (
            isinstance(argument, ast.Attribute)
            and argument.attr == "parm"
            and isinstance(argument.value, ast.Name)
            and argument.value.id == "self"
        ):
            return True
        if isinstance(argument, ast.Name) and argument.id == "parm":
            return True
    return False


def _scan_command_flags():
    """Re-derive the table from each command's reachable methods."""
    helper_reads, helper_calls = {}, {}
    class_methods, parents = {}, {}

    for source in sorted(COMMANDS_DIR.glob("*.py")):
        tree = ast.parse(source.read_text(encoding="utf-8"))
        for node in tree.body:
            if isinstance(node, ast.FunctionDef):
                reads = set()
                _collect_reads(node, reads)
                helper_reads[node.name] = reads
                calls = set()
                for sub in ast.walk(node):
                    if (
                        isinstance(sub, ast.Call)
                        and isinstance(sub.func, ast.Name)
                        and _passes_parm(sub)
                    ):
                        calls.add(sub.func.id)
                helper_calls[node.name] = calls
            elif isinstance(node, ast.ClassDef):
                parents[node.name] = [
                    base.id for base in node.bases if isinstance(base, ast.Name)
                ]
                class_methods[node.name] = {
                    item.name: item
                    for item in node.body
                    if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
                }

    changed = True
    while changed:
        changed = False
        for name, callees in helper_calls.items():
            for callee in callees:
                new = helper_reads.get(callee, set()) - helper_reads[name]
                if new:
                    helper_reads[name] |= new
                    changed = True

    def lookup(cls, name):
        method = class_methods.get(cls, {}).get(name)
        if method is not None:
            return method
        for base in parents.get(cls, ()):
            found = lookup(base, name)
            if found is not None:
                return found
        return None

    def resolve(cls):
        reads = set()
        visited = set()
        pending = ["__init__", "__call__"]
        while pending:
            name = pending.pop()
            if name in visited:
                continue
            method = lookup(cls, name)
            if method is None:
                continue
            visited.add(name)
            _collect_reads(method, reads)
            for sub in ast.walk(method):
                if (
                    isinstance(sub, ast.Call)
                    and isinstance(sub.func, ast.Attribute)
                    and isinstance(sub.func.value, ast.Name)
                    and sub.func.value.id == "self"
                ):
                    pending.append(sub.func.attr)
                if (
                    isinstance(sub, ast.Call)
                    and isinstance(sub.func, ast.Name)
                    and _passes_parm(sub)
                ):
                    reads |= helper_reads.get(sub.func.id, set())
        return reads - {"__dict__"}

    return {name: resolve(name) for name in COMMAND_FLAGS}


def test_table_matches_the_command_sources():
    derived = _scan_command_flags()
    for command, allowed in COMMAND_FLAGS.items():
        assert derived[command] == set(allowed), (
            f"{command}: table and source disagree; "
            f"source only={sorted(derived[command] - set(allowed))}, "
            f"table only={sorted(set(allowed) - derived[command])}"
        )


def test_table_covers_every_command():
    assert tuple(COMMAND_FLAGS) == COMMANDS
    assert set(COMMAND_FLAGS) == set(DIT().cmds)


def test_web_schema_uses_only_known_options():
    """The browser submits argv: it must never send an option CLI rejects."""
    source = pathlib.Path(__file__).resolve().parents[1] / "DuIvyTools" / "DuIvyTools"
    if str(source) not in sys.path:
        sys.path.insert(0, str(source))
    from web import core

    for command, spec in core.COMMANDS.items():
        submitted = {param.name for param in spec.params if not param.web_only}
        unknown = submitted - COMMAND_FLAGS[command]
        assert not unknown, f"{command}: web submits {sorted(unknown)}"


# --------------------------------------------------------------------------- #
# Method-aware reachability and usage errors
# --------------------------------------------------------------------------- #

NON_PLOT_COMMANDS = (
    "xvg_ave",
    "xvg_energy_compute",
    "xvg_combine",
    "xpm2csv",
    "xpm2dat",
    "xpm_diff",
    "xpm_merge",
    "mdp_gen",
    "find_center",
    "dccm_ascii",
    "dssp",
    "ndx_add",
    "ndx_split",
    "ndx_show",
)
ENGINE_ACCEPTING_COMMANDS = tuple(
    command for command in COMMANDS if command not in NON_PLOT_COMMANDS
)


def test_table_lists_only_reads_reachable_from_the_command():
    """Parent helpers the command never calls must not widen its whitelist."""
    assert "engine" not in COMMAND_FLAGS["xvg_ave"]
    assert "engine" in COMMAND_FLAGS["xvg_show"]
    assert "engine" in COMMAND_FLAGS["show_style"]
    for command in COMMANDS:
        if command in ("xvg_ave", "xvg_ave_bar"):
            assert "json" in COMMAND_FLAGS[command]
        else:
            assert "json" not in COMMAND_FLAGS[command], command
    assert not {
        "confidence",
        "csv",
        "legend_location",
        "legend_ncol",
        "showMV",
        "windowsize",
        "xplus",
        "xshrink",
    } & COMMAND_FLAGS["xvg_box_compare"]
    assert not {
        "confidence",
        "showMV",
        "windowsize",
        "xplus",
        "xshrink",
        "yplus",
        "yshrink",
    } & COMMAND_FLAGS["xvg_show_distribution"]


@pytest.mark.parametrize(
    ("command", "option"),
    [
        ("xvg_box_compare", ["-csv", "out.csv"]),
        ("xvg_box_compare", ["-smv"]),
        ("xvg_show_distribution", ["-smv"]),
        ("xvg_show_distribution", ["-ws", "10"]),
    ],
)
def test_parent_only_options_are_rejected(command, option, capsys):
    assert run([command, *option]) == 2
    assert f"{command} does not accept" in capsys.readouterr().err


def test_removed_csv_option_is_rejected_without_writing(tmp_path, capsys):
    csv_file = tmp_path / "box.csv"
    assert run(["xvg_box_compare", "-csv", str(csv_file)]) == 2
    assert not csv_file.exists()
    assert "does not accept --csv" in capsys.readouterr().err


def test_json_is_rejected_by_commands_that_do_not_support_it(capsys):
    for command in ("xvg_show", "xvg_compare", "dat_show", "agr_show", "mdp_gen"):
        assert run([command, "--json"]) == 2
        err = capsys.readouterr().err
        assert f"{command} does not accept --json." in err
    assert run(["xvg_show", "-f", "input.xvg", "--json"]) == 2
    err = capsys.readouterr().err
    assert "xvg_show does not accept --json." in err


@pytest.mark.parametrize("command", ["xvg_ave", "xvg_ave_bar"])
def test_json_is_accepted_by_stats_commands(command, capsys):
    argv = [command, "--json"]
    if command == "xvg_ave":
        argv += ["-f", "/nonexistent/absent.xvg"]
    else:
        argv += ["-f", "/nonexistent/absent.xvg", "-c", "1", "-ns"]
    assert run(argv) == 1
    err = capsys.readouterr().err
    assert "does not accept" not in err


def test_non_plot_commands_reject_engine(capsys):
    for command in NON_PLOT_COMMANDS:
        assert run([command, "-eg", "gnuplot"]) == 2, command
        assert f"{command} does not accept --engine." in capsys.readouterr().err


def test_plotting_commands_accept_engine(capsys):
    for command in ENGINE_ACCEPTING_COMMANDS:
        assert (
            run([command, "-eg", "gnuplot", "-o", "__dit_test_invalid_output__"]) == 1
        ), command
        assert "does not accept" not in capsys.readouterr().err


def test_attached_short_option_does_not_bypass_the_whitelist(tmp_path, capsys):
    figure = tmp_path / "attached.png"
    assert run(["xvg_show", "-c1", "-o", str(figure)]) == 2
    captured = capsys.readouterr()
    assert not figure.exists()
    assert "xvg_show does not accept --columns." in captured.err

    assert run(["xvg_ave", "-lfoo"]) == 2
    assert "xvg_ave does not accept --legends." in capsys.readouterr().err


@pytest.mark.parametrize(
    "option",
    [["-c", "1"], ["-c=1"], ["--columns=1"], ["--columns", "1"], ["-c1"]],
)
def test_xvg_show_columns_is_a_usage_error(option, capsys):
    assert run(["xvg_show", *option]) == 2
    err = capsys.readouterr().err
    assert "xvg_show does not accept --columns." in err
    assert "To choose columns, use `dit xvg_compare -f FILE -c ...`." in err


def test_columns_option_reaches_xvg_compare(capsys):
    assert run(["xvg_compare", "-c", "1"]) == 1
    assert "does not accept" not in capsys.readouterr().err
    assert run(["xvg_compare", "-c1"]) == 1
    assert "does not accept" not in capsys.readouterr().err


def test_invalid_parameter_values_are_usage_errors(capsys):
    assert run(["xvg_compare", "-c", "abc"]) == 2
    err = capsys.readouterr().err
    assert "Error ->" in err
    assert "parsing column selections" in err

    assert run(["xvg_show", "--x_precision", "-1"]) == 2
    err = capsys.readouterr().err
    assert "Error ->" in err
    assert "parameter 'x_precision' should not be a minus" in err


def test_unsupported_flag_is_reported_before_column_parsing(capsys):
    assert run(["xvg_show", "-c", "abc"]) == 2
    err = capsys.readouterr().err
    assert "Error -> xvg_show does not accept --columns." in err
    assert "parsing column selections" not in err


def test_column_suggestion_is_only_for_xvg_show(capsys):
    assert run(["mdp_gen", "-c", "1"]) == 2
    err = capsys.readouterr().err
    assert "mdp_gen does not accept --columns." in err
    assert "xvg_compare" not in err


def test_unknown_command_is_a_usage_error(capsys):
    assert run(["not_a_dit_command"]) == 2
    err = capsys.readouterr().err
    assert "Error ->" in err
    assert "not_a_dit_command is not available" in err
    assert "xvg_show" in err


@pytest.mark.parametrize("flag", ["--version", "-V"])
def test_version_flag_without_extra_arguments(flag, capsys):
    assert run([flag]) in (0, None)
    assert capsys.readouterr().out == f"dit {__version__}\n"


@pytest.mark.parametrize("argv", [["--version", "junk"], ["-V", "junk"]])
def test_version_flag_with_extra_arguments_is_a_usage_error(argv, capsys):
    assert run(argv) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "Error ->" in captured.err


@pytest.mark.parametrize(
    "argv",
    [
        ["xvg_show", "-h"],
        ["xvg_show", "-h", "-c", "1"],
        ["xvg_show", "--help", "junk"],
        ["xvg_show", "help", "junk"],
    ],
)
def test_command_help_shortcut_ignores_extra_arguments(argv, capsys):
    assert run(argv) in (0, None)
    assert "command: xvg_show" in capsys.readouterr().out


@pytest.mark.parametrize(
    "argv",
    [["not_a_command", "-h"], ["not_a_command", "help", "extra"]],
)
def test_unknown_command_help_is_a_usage_error(argv, capsys):
    assert run(argv) == 2
    err = capsys.readouterr().err
    assert "Error ->" in err
    assert "Wrong specification of command `not_a_command`" in err


def test_global_help_and_banner_are_unchanged(capsys):
    assert run([]) in (0, None)
    assert "DuIvyTools" in capsys.readouterr().out

    assert run(["-h"]) in (0, None)
    assert "--columns" in capsys.readouterr().out

    assert run(["--help"]) in (0, None)
    assert "--columns" in capsys.readouterr().out


def test_web_and_skills_reject_abbreviated_options(capsys):
    assert run(["web", "--por", "abc"]) == 2
    assert "error:" in capsys.readouterr().err
    assert run(["skills", "--hel"]) == 2
    assert "error:" in capsys.readouterr().err
