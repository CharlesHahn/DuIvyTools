"""Consistency tests between the documentation surfaces and the CLI commands.

The command inventory lives in ``cli_schema.COMMAND_FLAGS`` (mirrored by
``DIT().cmds``). Several user-facing documents list commands independently, so
this module checks that every command has:

* an entry in the command list shown in ``README.md``;
* a ``### <command>`` section in ``docs/DIT.md`` and ``docs_en/DIT.md``;
* a ``### <command>`` section in the agent skill command reference;
* a ``DuIvyTools/DuIvyTools/data/docs/<command>.json`` file.

It also checks that every ``dit <command>`` mention in those documents names a
real command or one of the special entries (``web``, ``skills``).
"""

import json
import os
import re
import sys
from pathlib import Path

SRC_PATH = os.path.realpath(
    os.path.join(os.path.dirname(__file__), "..", "DuIvyTools", "DuIvyTools")
)
if SRC_PATH not in sys.path:
    sys.path.insert(0, SRC_PATH)

from DIT import DIT
from cli_schema import COMMAND_FLAGS

REPO_ROOT = Path(__file__).resolve().parents[1]
README = REPO_ROOT / "README.md"
DOCS = (REPO_ROOT / "docs" / "DIT.md", REPO_ROOT / "docs_en" / "DIT.md")
SKILL_DIR = REPO_ROOT / "skills" / "duivytools-skills"
SKILL_FILE = SKILL_DIR / "SKILL.md"
COMMANDS_REFERENCE = SKILL_DIR / "references" / "commands-reference.md"
EXAMPLES = SKILL_DIR / "references" / "examples.md"
EVALS_FILE = SKILL_DIR / "evals" / "evals.json"
DATA_DOCS_DIR = Path(SRC_PATH) / "data" / "docs"

#: ``web`` and ``skills`` are dispatched before ``Parameters``, not command classes.
SPECIAL_ENTRIES = {"web", "skills"}
#: Headings under ``## 绘图样式`` / ``## Plotting Styles`` that are not commands.
STYLE_HEADINGS = {"matplotlib", "plotly", "gnuplot", "plotext", "term"}


def _commands():
    """Return the command names the CLI documents and dispatches."""
    return set(COMMAND_FLAGS)


def _read(path):
    assert path.is_file(), f"expected file is missing: {path}"
    return path.read_text(encoding="utf-8")


def _command_list_entries(text):
    """Extract command names from the ``All commands are shown below:`` block."""
    match = re.search(r"All commands are shown below:(.*?)(?:```|\Z)", text, re.S)
    assert match, "missing 'All commands are shown below:' block"
    entries = set()
    for line in match.group(1).splitlines():
        entry = re.match(r"^\s+([a-z][a-z0-9_]*)\s*:\s+\S", line)
        if entry:
            entries.add(entry.group(1))
    return entries


def _h3_command_headings(text):
    """Extract ``### <name>`` headings (commands and style-engine headings)."""
    return {
        match.group(1)
        for line in text.splitlines()
        if (match := re.match(r"^###\s+([a-z][a-z0-9_]*)\s*$", line))
    }


def _dit_mentions(text):
    """Return ``dit <name>`` mentions, ignoring Markdown fence delimiter lines."""
    lines = [line for line in text.splitlines() if not re.match(r"^\s*```", line)]
    return set(re.findall(r"\bdit\s+([a-zA-Z][a-zA-Z0-9_]*)", "\n".join(lines)))


def test_command_sources_agree():
    """``DIT.cmds`` and ``COMMAND_FLAGS`` must list the same commands."""
    assert set(DIT().cmds) == set(COMMAND_FLAGS)


def test_readme_command_list_covers_all_commands():
    """The README command list must cover every CLI command plus known entries."""
    entries = _command_list_entries(_read(README))
    expected = _commands()
    missing = expected - entries
    assert not missing, f"README.md command list is missing: {sorted(missing)}"
    unexpected = entries - expected - SPECIAL_ENTRIES
    assert not unexpected, (
        f"README.md command list has unexpected entries: {sorted(unexpected)}"
    )


def test_docs_command_sections_cover_all_commands():
    """Each manual must have a ``### <command>`` section for every command."""
    expected = _commands()
    for path in DOCS:
        headings = _h3_command_headings(_read(path))
        missing = expected - headings
        assert not missing, (
            f"{path.relative_to(REPO_ROOT)} is missing sections for: {sorted(missing)}"
        )
        unexpected = headings - expected - SPECIAL_ENTRIES - STYLE_HEADINGS
        assert not unexpected, (
            f"{path.relative_to(REPO_ROOT)} has unexpected ### headings: "
            f"{sorted(unexpected)}"
        )


def test_commands_reference_covers_all_commands():
    """The skill command reference must have a section for every command."""
    headings = _h3_command_headings(_read(COMMANDS_REFERENCE))
    expected = _commands()
    missing = expected - headings
    assert not missing, (
        f"commands-reference.md is missing sections for: {sorted(missing)}"
    )
    unexpected = headings - expected - SPECIAL_ENTRIES
    assert not unexpected, (
        f"commands-reference.md has unexpected sections: {sorted(unexpected)}"
    )


def test_data_docs_cover_all_commands():
    """Every command must have its ``data/docs/<command>.json`` file."""
    expected = _commands()
    files = {
        path.stem: path
        for path in DATA_DOCS_DIR.glob("*.json")
        if not path.name.startswith("params-")
    }
    missing = expected - set(files)
    assert not missing, f"data/docs is missing JSON files for: {sorted(missing)}"
    unexpected = set(files) - expected
    assert not unexpected, (
        f"data/docs has unexpected command JSON files: {sorted(unexpected)}"
    )
    for name in expected:
        payload = json.loads(files[name].read_text(encoding="utf-8"))
        assert payload.get("command") == name, (
            f"{files[name].name} declares command {payload.get('command')!r}, "
            f"expected {name!r}"
        )


def test_documented_dit_mentions_are_real_commands():
    """Every ``dit <command>`` mention must name a current command or special entry."""
    known = _commands() | SPECIAL_ENTRIES
    texts = [
        _read(README),
        *(_read(path) for path in DOCS),
        _read(SKILL_FILE),
        _read(COMMANDS_REFERENCE),
        _read(EXAMPLES),
        _read(EVALS_FILE),
    ]
    mentioned = set()
    for text in texts:
        mentioned |= _dit_mentions(text)

    unknown = mentioned - known
    assert not unknown, (
        "documentation mentions commands the CLI does not provide: "
        f"{sorted(unknown)}"
    )
