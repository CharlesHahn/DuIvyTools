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


def _reads(node, sink, key):
    for sub in ast.walk(node):
        if _is_parm(sub):
            sink[key].add(sub.attr)
        if (
            isinstance(sub, ast.Call)
            and isinstance(sub.func, ast.Attribute)
            and sub.func.attr == "get_parm"
            and sub.args
            and isinstance(sub.args[0], ast.Constant)
        ):
            sink[key].add(sub.args[0].value)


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
    """Re-derive the table exactly as cli_schema documents it."""
    helper_reads, helper_calls = {}, {}
    class_reads, class_calls, parents = {}, {}, {}

    def add(mapping, key):
        mapping.setdefault(key, set())

    for source in sorted(COMMANDS_DIR.glob("*.py")):
        tree = ast.parse(source.read_text(encoding="utf-8"))
        for node in tree.body:
            if isinstance(node, ast.FunctionDef):
                add(helper_reads, node.name)
                add(helper_calls, node.name)
                _reads(node, helper_reads, node.name)
                for sub in ast.walk(node):
                    if (
                        isinstance(sub, ast.Call)
                        and isinstance(sub.func, ast.Name)
                        and _passes_parm(sub)
                    ):
                        helper_calls[node.name].add(sub.func.id)
            elif isinstance(node, ast.ClassDef):
                add(class_reads, node.name)
                add(class_calls, node.name)
                for base in node.bases:
                    if isinstance(base, ast.Name):
                        parents[node.name] = base.id
                _reads(node, class_reads, node.name)
                for sub in ast.walk(node):
                    if (
                        isinstance(sub, ast.Call)
                        and isinstance(sub.func, ast.Name)
                        and _passes_parm(sub)
                    ):
                        class_calls[node.name].add(sub.func.id)

    changed = True
    while changed:
        changed = False
        for name, callees in helper_calls.items():
            for callee in callees:
                new = helper_reads[callee] - helper_reads[name]
                if new:
                    helper_reads[name] |= new
                    changed = True

    def resolve(name, seen=None):
        seen = seen or set()
        if name in seen:
            return set()
        seen.add(name)
        found = set(class_reads.get(name, ()))
        for helper in class_calls.get(name, ()):
            found |= helper_reads.get(helper, set())
        parent = parents.get(name)
        if parent:
            found |= resolve(parent, seen)
        return found

    derived = {}
    for name in COMMAND_FLAGS:
        derived[name] = resolve(name) - {"__dict__"}
    return derived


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
