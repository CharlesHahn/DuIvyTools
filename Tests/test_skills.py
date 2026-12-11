"""Consistency tests between the in-repo agent skill and the DIT CLI.

The skill is documentation, so these tests only check that its command
inventory still matches ``DIT().cmds`` and that stale command/engine claims do
not sneak back in.  No test needs a network connection or an input data file.
"""

import os
import re
import sys
from pathlib import Path

try:
    import yaml
except ImportError:  # PyYAML is optional; keep the test runnable without it.
    yaml = None

SRC_PATH = os.path.realpath(
    os.path.join(os.path.dirname(__file__), "..", "DuIvyTools", "DuIvyTools")
)
if SRC_PATH not in sys.path:
    sys.path.insert(0, SRC_PATH)

from DIT import DIT

REPO_ROOT = Path(__file__).resolve().parents[1]
SKILL_DIR = REPO_ROOT / "skills" / "duivytools-skills"
SKILL_FILE = SKILL_DIR / "SKILL.md"
COMMANDS_REFERENCE = SKILL_DIR / "references" / "commands-reference.md"
EXAMPLES = SKILL_DIR / "references" / "examples.md"

#: `dit web` is a special CLI entry, deliberately not listed in ``DIT.cmds``.
WEB_COMMAND = "web"
EXPECTED_VERSION_MARKER = "Target: DuIvyTools v0.7.x"
OLD_ENGINE_LIST = "matplotlib,plotly,gnuplot,plotext"
ALLOWED_FRONTMATTER_KEYS = {
    "name",
    "description",
    "license",
    "allowed-tools",
    "metadata",
    "compatibility",
}


def _cli_commands():
    """Return the command names registered by the DIT CLI."""
    return set(DIT().cmds)


def _table_cells(line):
    """Split one Markdown table row into stripped cells, or return None.

    The parser tolerates alignment markers and optional spaces around pipes;
    it only needs the first cell of a command row.
    """
    stripped = line.strip()
    if not stripped.startswith("|") or not stripped.endswith("|"):
        return None

    cells = [cell.strip() for cell in stripped[1:-1].split("|")]
    if not cells:
        return None
    if set("".join(cells)) <= set("-: "):
        return None
    return cells


def _skill_table_commands(text):
    """Extract command names from the command tables of SKILL.md.

    Only tables under headings that mention "命令" or "入口" are read, so the
    plot-engine table (whose first cell is an engine name) is never treated as
    a command list.
    """
    commands = set()
    section = ""

    for line in text.splitlines():
        heading = re.match(r"^#{2,6}\s+(.*?)\s*$", line)
        if heading:
            section = heading.group(1)
            continue

        if "命令" not in section and "入口" not in section:
            continue

        cells = _table_cells(line)
        if not cells:
            continue

        first = cells[0].strip().strip("`*_ ").strip()
        if re.fullmatch(r"[a-z][a-z0-9_]*", first):
            commands.add(first)

    return commands


def _reference_headings(text):
    """Extract ``### <command>`` headings from commands-reference.md."""
    commands = set()
    for line in text.splitlines():
        match = re.match(r"^###\s+([a-z][a-z0-9_]*)\s*$", line)
        if match:
            commands.add(match.group(1))
    return commands


def _read(path):
    assert path.is_file(), f"expected skill file is missing: {path}"
    return path.read_text(encoding="utf-8")


def _skill_frontmatter(text):
    """Parse the YAML front matter without any external skill-creator path."""
    match = re.match(r"^---\n(.*?)\n---", text, re.DOTALL)
    assert match, "SKILL.md must start with YAML front matter"

    if yaml is not None:
        return yaml.safe_load(match.group(1))

    # Minimal fallback for environments without PyYAML.  The skill keeps its
    # metadata on one line per key, which is all this parser needs.
    frontmatter = {}
    for line in match.group(1).splitlines():
        key, separator, value = line.partition(":")
        if not separator:
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        frontmatter[key.strip()] = value
    return frontmatter


def test_skill_files_exist():
    """The skill directory must keep its SKILL.md and both references."""
    assert _read(SKILL_FILE)
    assert _read(COMMANDS_REFERENCE)
    assert _read(EXAMPLES)


def test_skill_frontmatter_follows_spec():
    """Front matter must stay within the Agent Skill schema."""
    frontmatter = _skill_frontmatter(_read(SKILL_FILE))
    assert isinstance(frontmatter, dict)
    assert set(frontmatter) <= ALLOWED_FRONTMATTER_KEYS

    name = frontmatter.get("name")
    description = frontmatter.get("description")
    assert isinstance(name, str) and name
    assert re.fullmatch(r"[a-z0-9-]+", name), f"invalid skill name: {name!r}"
    assert not name.startswith("-") and not name.endswith("-")
    assert "--" not in name
    assert name == SKILL_DIR.name, (
        "skill directory and frontmatter name must agree: "
        f"directory={SKILL_DIR.name!r}, name={name!r}"
    )

    assert isinstance(description, str) and description
    assert len(description) <= 1024
    assert "<" not in description and ">" not in description


def test_skill_declares_target_version():
    """The skill front matter/body must name the DIT line it documents."""
    assert EXPECTED_VERSION_MARKER in _read(SKILL_FILE)


def test_skill_command_table_matches_cli():
    """SKILL.md command tables must list every CLI command plus ``web``."""
    documented = _skill_table_commands(_read(SKILL_FILE))
    expected = _cli_commands() | {WEB_COMMAND}

    assert documented == expected, (
        "SKILL.md command tables and DIT().cmds disagree: "
        f"missing={sorted(expected - documented)}, "
        f"unexpected={sorted(documented - expected)}"
    )


def test_commands_reference_headings_match_cli():
    """commands-reference.md must have one ``### <command>`` section per CLI command."""
    documented = _reference_headings(_read(COMMANDS_REFERENCE))
    expected = _cli_commands() | {WEB_COMMAND}

    assert documented == expected, (
        "commands-reference.md sections and DIT().cmds disagree: "
        f"missing={sorted(expected - documented)}, "
        f"unexpected={sorted(documented - expected)}"
    )


def test_skill_mentions_term_engine_and_drops_stale_claims():
    """The skill must describe the term engine and no removed commands."""
    skill_text = "\n".join(
        _read(path) for path in (SKILL_FILE, COMMANDS_REFERENCE, EXAMPLES)
    )

    assert "term" in skill_text
    assert "ndx_rm_dup" not in skill_text
    assert OLD_ENGINE_LIST not in skill_text
