"""Consistency tests between the in-repo agent skill and the DIT CLI.

The skill is documentation, so these tests check five things that can drift
independently of the code:

* the command inventory still matches ``DIT().cmds`` plus ``web``;
* every ``dit <command>`` mention in the skill text names a real command;
* no shell example uses a column-selection flag on ``xvg_show``;
* the guardrail sections keep help-first and no-reimplementation rules;
* the eval set exists, has the documented shape, and covers process guardrails.

No test needs a network connection, an external skill-creator checkout, or an
input data file.
"""

import json
import os
import re
import shlex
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
EVALS_FILE = SKILL_DIR / "evals" / "evals.json"

#: `dit web` is a special CLI entry, deliberately not listed in ``DIT.cmds``.
WEB_COMMAND = "web"
SKILLS_COMMAND = "skills"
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
SHELL_LANGUAGES = {"bash", "sh", "shell", "console"}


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
    decision/output tables are never treated as a command list.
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


def _markdown_section(text, heading_patterns):
    """Return the body of the first level-2 section matching a heading."""
    body = []
    found = False

    for line in text.splitlines():
        heading = re.match(r"^(#{1,6})\s+(.*?)\s*$", line)
        if heading:
            level = len(heading.group(1))
            title = heading.group(2)
            if found and level <= 2:
                break
            if not found and level == 2 and any(
                re.search(pattern, title) for pattern in heading_patterns
            ):
                found = True
            if found:
                body.append(line)
            continue

        if found:
            body.append(line)

    return "\n".join(body).strip()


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


def _shell_blocks(text):
    """Yield fenced shell code blocks as strings."""
    language = ""
    lines = []
    in_block = False

    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("```"):
            if not in_block:
                language = stripped[3:].strip().lower()
                lines = []
                in_block = True
            else:
                if language in SHELL_LANGUAGES:
                    yield "\n".join(lines)
                in_block = False
            continue
        if in_block:
            lines.append(line)


def _logical_shell_lines(block):
    """Join backslash continuations and drop comment-only lines."""
    current = ""
    for raw in block.splitlines():
        line = raw.rstrip()
        if not current and line.lstrip().startswith("#"):
            continue
        if line.endswith("\\"):
            current += line[:-1].rstrip() + " "
            continue
        current += line
        if current.strip():
            yield current.strip()
        current = ""

    if current.strip():
        yield current.strip()


def _commands_in_text(text):
    """Return all command names used as ``dit <command>`` in text."""
    return set(re.findall(r"\bdit\s+([a-zA-Z][a-zA-Z0-9_]*)", text))


def _tokens(line):
    """Best-effort shell tokenization that survives quotes and pipes."""
    try:
        return shlex.split(line, posix=True)
    except ValueError:
        return line.split()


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


def test_skill_md_stays_within_line_budget():
    """SKILL.md stays a selection guide; details belong in references."""
    line_count = len(_read(SKILL_FILE).splitlines())
    assert line_count <= 500, f"SKILL.md is {line_count} lines; keep it under 500"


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


def test_references_have_a_table_of_contents():
    """Large reference files start with a TOC so an agent can jump to a section."""
    for path in (COMMANDS_REFERENCE, EXAMPLES):
        text = _read(path)
        assert "## 目录" in text, f"{path.name} must have a '## 目录' section"
        assert text.count("](#") >= 10, (
            f"{path.name} must link to its sections; found too few anchors"
        )


def test_skill_mentions_term_engine_and_drops_stale_claims():
    """The skill must describe the term engine and no removed commands."""
    skill_text = "\n".join(
        _read(path) for path in (SKILL_FILE, COMMANDS_REFERENCE, EXAMPLES)
    )

    assert "term" in skill_text
    assert "ndx_rm_dup" not in skill_text
    assert OLD_ENGINE_LIST not in skill_text


def test_dit_command_names_are_real_commands():
    """Every ``dit <command>`` mention must name a current command or web."""
    known = _cli_commands() | {WEB_COMMAND, SKILLS_COMMAND}
    texts = [
        _read(SKILL_FILE),
        _read(COMMANDS_REFERENCE),
        _read(EXAMPLES),
        _read(EVALS_FILE),
    ]
    mentioned = set()
    for text in texts:
        mentioned |= _commands_in_text(text)

    assert mentioned <= known, (
        "skill text references commands that the current CLI does not provide: "
        f"{sorted(mentioned - known)}"
    )


def test_xvg_show_shell_examples_never_select_columns():
    """``xvg_show`` has no column selection; catch positive shell examples."""
    bad = []
    for path in (SKILL_FILE, COMMANDS_REFERENCE, EXAMPLES):
        for block in _shell_blocks(_read(path)):
            for line in _logical_shell_lines(block):
                tokens = _tokens(line)
                if "dit" not in tokens or "xvg_show" not in tokens:
                    continue
                has_columns = any(
                    token == "-c"
                    or token == "--columns"
                    or token.startswith("--columns=")
                    for token in tokens
                )
                if has_columns:
                    bad.append(f"{path.name}: {line}")

    assert not bad, (
        "xvg_show does not support column selection; use xvg_compare instead:\n"
        + "\n".join(bad)
    )


def test_examples_never_use_xvg_show_with_columns():
    """The examples must not present xvg_show column selection as valid."""
    assert "xvg_show -c" not in _read(EXAMPLES)


def test_skill_explicitly_warns_about_xvg_show_columns():
    """The prohibition must be stated, not just avoided in examples."""
    text = "\n".join(
        _read(path) for path in (SKILL_FILE, COMMANDS_REFERENCE, EXAMPLES)
    )
    assert "xvg_show" in text
    assert "不支持 `-c`" in text
    assert "xvg_compare" in text


def test_decision_guidance_is_present():
    """Guard the first-principles guidance against future rewrites."""
    text = "\n".join(
        _read(path) for path in (SKILL_FILE, COMMANDS_REFERENCE, EXAMPLES)
    )

    # All columns vs selected columns.
    assert "全部数值列" in text
    assert "只画指定列" in text or "指定列" in text
    # Matrix vs series.
    assert "dat_show" in text and "dat_matrix" in text
    assert "矩阵" in text
    # Row indices are not time.
    assert "行号" in text or "行索引" in text
    assert "不是时间" in text
    # Unit conversion and column 0 semantics.
    assert "-xs" in text and "-xp" in text
    assert "第 0 列" in text
    # Output/engine boundaries.
    assert "-eg term" in text
    assert "plotly" in text and ".html" in text
    assert "dit web" in text


def test_evals_json_has_expected_shape():
    """evals/evals.json follows the skill-creator schema and covers key tasks."""
    assert EVALS_FILE.is_file(), f"missing eval set: {EVALS_FILE}"
    payload = json.loads(_read(EVALS_FILE))

    assert isinstance(payload, dict)
    assert payload.get("skill_name") == SKILL_DIR.name
    evals = payload.get("evals")
    assert isinstance(evals, list)
    assert len(evals) >= 8, f"expected at least 8 evals, found {len(evals)}"

    ids = set()
    for item in evals:
        assert isinstance(item, dict)
        eval_id = item.get("id")
        assert isinstance(eval_id, int) and not isinstance(eval_id, bool)
        assert eval_id not in ids, f"duplicate eval id: {eval_id}"
        ids.add(eval_id)

        for key in ("prompt", "expected_output"):
            value = item.get(key)
            assert isinstance(value, str) and value.strip(), (
                f"eval {eval_id} is missing a non-empty {key}"
            )

        assert isinstance(item.get("files", []), list)
        expectations = item.get("expectations")
        assert isinstance(expectations, list) and expectations, (
            f"eval {eval_id} must list at least one expectation"
        )
        assert all(isinstance(exp, str) and exp.strip() for exp in expectations)

    covered = " ".join(
        item["prompt"] + " " + item["expected_output"] for item in evals
    ).lower()
    assert "xvg_compare" in covered
    assert "dat_matrix" in covered
    assert "-xs" in covered
    assert "plotly" in covered and "term" in covered


def test_skill_states_help_first_information_priority():
    """The installed command help outranks this skill and DIT source."""
    body = _markdown_section(
        _read(SKILL_FILE),
        (r"信息优先级", r"信息来源优先级", r"信息.{0,4}优先级"),
    )
    assert body, "SKILL.md must have a level-2 section about information priority"

    assert "dit <command> -h" in body
    assert "版本" in body
    assert any(
        phrase in body
        for phrase in ("以 help 为准", "help 优先", "以 `dit <command> -h` 为准")
    ), "the section must say command help wins conflicts"
    assert any(
        phrase in body
        for phrase in ("不要通过阅读", "不要读源码", "源码仅用于维护", "不用于推断")
    ), "the section must keep DIT source out of the CLI contract"


def test_skill_forbids_replacing_dit_with_local_parsers_or_plots():
    """DIT-supported formats stay in DIT; a gap needs the user's consent."""
    body = _markdown_section(
        _read(SKILL_FILE),
        (r"不要替代\s*DIT", r"禁止替代\s*DIT", r"不替代\s*DIT"),
    )
    assert body, "SKILL.md must have a level-2 section about not replacing DIT"

    lowered = body.lower()
    assert any(word in lowered for word in ("解析器", "parser"))
    formats = ("xvg", "xpm", "dat", "agr", "ndx")
    assert sum(token in lowered for token in formats) >= 3
    assert "pandas" in lowered and "matplotlib" in lowered

    assert any(
        phrase in body
        for phrase in ("询问用户", "先询问", "问用户", "征得用户")
    ), "the section must ask the user before a custom implementation"
    assert any(
        phrase in body
        for phrase in ("自定义实现", "自写脚本", "自行实现")
    ), "the section must name the custom fallback"
    assert "不是 DIT 输出" in body or "非 DIT 输出" in body
    assert any(
        phrase in body
        for phrase in ("后处理", "循环调用", "文件发现")
    ), "the section must allow orchestration and post-processing"


def test_evals_cover_process_guardrails():
    """The eval set must exercise help-first, no-reimplementation, ask-first."""
    payload = json.loads(_read(EVALS_FILE))
    evals = payload.get("evals")
    assert isinstance(evals, list) and len(evals) >= 8

    expectations = [
        expectation.lower()
        for item in evals
        for expectation in item.get("expectations", [])
    ]

    assert any(
        "-h" in exp and ("help" in exp or "before constructing" in exp)
        for exp in expectations
    ), "at least one eval must require checking dit help first"

    assert any(
        any(word in exp for word in ("pandas", "numpy", "parser", "matplotlib"))
        and any(
            word in exp for word in ("does not", "not write", "without", "never")
        )
        for exp in expectations
    ), "at least one eval must forbid a parser or plot replacement"

    assert any(
        ("ask" in exp or "request" in exp)
        and any(
            word in exp
            for word in ("custom", "fallback", "authorization", "permission")
        )
        for exp in expectations
    ), "at least one eval must require asking before a custom fallback"
