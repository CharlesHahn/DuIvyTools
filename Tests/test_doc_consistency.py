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
import subprocess
import sys
from pathlib import Path

SRC_PATH = os.path.realpath(
    os.path.join(os.path.dirname(__file__), "..", "DuIvyTools", "DuIvyTools")
)
if SRC_PATH not in sys.path:
    sys.path.insert(0, SRC_PATH)

from DIT import DIT
from cli_schema import COMMAND_FLAGS, format_command_index
from version import __version__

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
AGENT_SKILLS_LINE = "skills : install the bundled agent skill into ./.agents/skills"
#: Ordinary English words that can follow ``dit`` in prose (e.g. "dit is").
_MENTION_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "been", "being", "but", "by",
    "can", "could", "did", "do", "does", "done", "for", "from", "had", "has",
    "have", "he", "her", "here", "him", "his", "how", "i", "if", "in", "into",
    "is", "it", "its", "may", "might", "more", "most", "must", "no", "not",
    "of", "on", "one", "only", "or", "other", "our", "out", "over", "same",
    "she", "should", "so", "some", "such", "than", "that", "the", "their",
    "them", "then", "there", "these", "they", "this", "those", "through", "to",
    "too", "under", "until", "up", "very", "was", "we", "were", "what", "when",
    "where", "which", "while", "who", "whom", "why", "will", "with", "would",
    "you", "your",
}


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
    mentions = set(re.findall(r"\bdit\s+([a-zA-Z][a-zA-Z0-9_]*)", "\n".join(lines)))
    return mentions - _MENTION_STOPWORDS


def _normalized_block(text):
    """Strip trailing whitespace per line and surrounding blank lines."""
    lines = [line.rstrip() for line in text.splitlines()]
    while lines and not lines[0]:
        lines.pop(0)
    while lines and not lines[-1]:
        lines.pop()
    return "\n".join(lines)


def _command_index_block(text):
    """Extract the printed command index block (from XVG: through Agent/skills)."""
    match = re.search(
        r"All commands are shown below:\s*\n(.*?)You can type `dit <command> -h`",
        text,
        re.S,
    )
    assert match, "missing 'All commands are shown below:' command index block"
    return _normalized_block(match.group(1))


def _expected_command_index_block():
    return _normalized_block(
        format_command_index() + f"\nAgent:\n    {AGENT_SKILLS_LINE}"
    )


def _fenced_block_after(text, prompt):
    """Extract the body of the first bash block whose first line is ``prompt``."""
    match = re.search(
        r"```bash\n" + re.escape(prompt) + r"\n(.*?)\n```", text, re.S
    )
    assert match, f"missing fenced block starting with {prompt!r}"
    return match.group(1)


def _collapse_whitespace(text):
    return " ".join(text.split())


_OPTION_START_RE = re.compile(r"^  (?=-)")
_OPTION_FLAG_RE = re.compile(r"(?<![\w-])(--?[A-Za-z][A-Za-z0-9_-]*)")


def _help_signature(text):
    """Parse argparse help into (usage, preamble, {flags: description}).

    Python 3.13 dedents ``__doc__`` and formats options as ``-f, --input``
    instead of 3.12's ``-f INPUT [INPUT ...], --input INPUT [INPUT ...]``.
    Comparing only normalized usage text, the preamble, and each option's
    flag set plus description avoids those formatting differences while still
    catching option or wording drift.
    """
    lines = text.strip("\n").splitlines()
    assert lines and lines[0].startswith("usage:"), (
        "help excerpt must start with 'usage:'"
    )
    index = 1
    while index < len(lines) and lines[index].strip():
        index += 1
    usage = _collapse_whitespace("\n".join(lines[:index]))

    try:
        options_index = next(
            i for i, line in enumerate(lines) if line.strip() == "options:"
        )
    except StopIteration:
        raise AssertionError("help output is missing the 'options:' section")
    preamble = _collapse_whitespace("\n".join(lines[index:options_index]))

    entries = []
    current = None
    for line in lines[options_index + 1:]:
        if _OPTION_START_RE.match(line):
            if current is not None:
                entries.append(current)
            match = re.match(
                r"^(?P<spec>-.*?)(?:\s{2,}(?P<desc>.*))?$", line[2:]
            )
            assert match, f"cannot parse option line: {line!r}"
            flags = frozenset(_OPTION_FLAG_RE.findall(match.group("spec")))
            assert flags, f"no option flags found in: {line!r}"
            current = (flags, [match.group("desc") or ""])
        elif line.strip():
            assert current is not None, f"unexpected help line: {line!r}"
            current[1].append(line.strip())
    if current is not None:
        entries.append(current)

    options = {}
    for flags, description in entries:
        assert flags not in options, f"duplicate option entry: {sorted(flags)}"
        options[flags] = _collapse_whitespace(" ".join(description))
    return usage, preamble, options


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


def test_command_index_blocks_match_cli_output():
    """README and both manuals must match the printed command index line by line."""
    expected = _expected_command_index_block()
    for path in (README, *DOCS):
        actual = _command_index_block(_read(path))
        assert actual == expected, (
            f"{path.relative_to(REPO_ROOT)} command index differs from "
            "format_command_index() + Agent/skills line"
        )


def test_documentation_titles_carry_current_version():
    """Manual titles, README what's-new, and CHANGELOG name the current version."""
    for path in DOCS:
        assert f"v{__version__}" in _read(path).splitlines()[0], (
            f"{path.relative_to(REPO_ROOT)} title does not mention v{__version__}"
        )
    assert f"what's new in v{__version__}" in _read(README)
    assert f"## [{__version__}]" in _read(REPO_ROOT / "CHANGELOG.md")


def test_docs_xpm_show_help_excerpt_matches_command_docstring():
    """The pasted ``$ dit xpm_show -h`` output must match the command help."""
    excerpt = _fenced_block_after(_read(DOCS[0]), "$ dit xpm_show -h")
    expected = "====== command: xpm_show ======\n" + DIT().classes["xpm_show"].__doc__
    assert _collapse_whitespace(excerpt) == _collapse_whitespace(expected)


def test_docs_dit_help_excerpt_matches_actual_output():
    """Both manuals' ``$ dit -h`` excerpt must match the real CLI help text."""
    env = dict(os.environ, COLUMNS="80")
    proc = subprocess.run(
        [sys.executable, str(Path(SRC_PATH) / "DIT.py"), "-h"],
        capture_output=True,
        text=True,
        env=env,
        timeout=60,
    )
    assert proc.returncode == 0, proc.stderr
    actual = _help_signature(proc.stdout)
    assert actual[0].startswith("usage: dit ")
    for path in DOCS:
        excerpt = _fenced_block_after(_read(path), "$ dit -h")
        documented = _help_signature(excerpt)
        source = f"{path.relative_to(REPO_ROOT)} $ dit -h excerpt"
        assert documented[0] == actual[0], f"{source} usage line drifted"
        assert documented[1] == actual[1], f"{source} description drifted"
        missing = set(actual[2]) - set(documented[2])
        unexpected = set(documented[2]) - set(actual[2])
        assert not missing and not unexpected, (
            f"{source} option list drifted: "
            f"missing={sorted(map(sorted, missing))}, "
            f"unexpected={sorted(map(sorted, unexpected))}"
        )
        for flags, description in actual[2].items():
            assert documented[2][flags] == description, (
                f"{source} help text drifted for {sorted(flags)}: "
                f"docs={documented[2][flags]!r}, actual={description!r}"
            )


def test_help_comparison_detects_manual_drift():
    """Synthetic wording, option, and usage edits must change the signature."""
    excerpt = _fenced_block_after(_read(DOCS[0]), "$ dit -h")
    baseline = _help_signature(excerpt)

    changed_word = excerpt.replace(
        "specify the input file or files", "specify the output file", 1
    )
    assert changed_word != excerpt
    assert _help_signature(changed_word) != baseline

    missing_option = re.sub(
        r"^  -ns, --noshow[^\n]*\n", "", excerpt, count=1, flags=re.M
    )
    assert missing_option != excerpt
    assert _help_signature(missing_option) != baseline

    changed_usage = excerpt.replace("[-ns]", "[-nosh]", 1)
    assert changed_usage != excerpt
    assert _help_signature(changed_usage)[0] != baseline[0]


def test_dit_mentions_ignore_ordinary_words():
    """Prose such as 'dit is' is not mistaken for a command mention."""
    assert _dit_mentions("This dit is a tool; run dit xvg_show.") == {"xvg_show"}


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
