# -*- coding: utf-8 -*-
"""The grouped file editor of ``xvg_ave_bar``.

``xvg_ave_bar`` is the one command whose ``-f`` is a list of comma joined file
groups: one argv token per bar, and the files of a token are the replicates
averaged together. The page therefore renders one group card per path row while
the row itself stays the source of truth the form, inspect and sessionStorage
all read. These tests pin the server rendered mount points, the injected policy
flag, the script contract and the unchanged render argv.
"""

from __future__ import annotations

import importlib
import json
import os
import re
import sys
import tempfile
import types

import pytest

SRC_PATH = os.path.realpath(
    os.path.join(os.path.dirname(__file__), "..", "..", "DuIvyTools", "DuIvyTools")
)
if SRC_PATH not in sys.path:
    sys.path.insert(0, SRC_PATH)

# ``Tests/web`` must not shadow the DIT ``web`` package, so the real package is
# registered under a private alias whose ``__path__`` points at the sources.
PACKAGE = "dit_web_ui_groups"
_package = types.ModuleType(PACKAGE)
_package.__path__ = [os.path.join(SRC_PATH, "web")]
sys.modules.setdefault(PACKAGE, _package)

from fastapi.testclient import TestClient  # noqa: E402  (after the path setup)

app_module = importlib.import_module(f"{PACKAGE}.app")

ROOT = os.path.realpath(os.path.join(os.path.dirname(__file__), "..", ".."))
TEMPLATE_DIR = os.path.join(ROOT, "DuIvyTools", "DuIvyTools", "web", "templates")
STATIC_DIR = os.path.join(ROOT, "DuIvyTools", "DuIvyTools", "web", "static")
WORKBENCH = os.path.join(TEMPLATE_DIR, "workbench.html")
SCRIPT = os.path.join(STATIC_DIR, "app.js")
STYLES = os.path.join(STATIC_DIR, "app.css")
FIXTURES = os.path.realpath(os.path.join(os.path.dirname(__file__), "..", "fixtures"))

#: The hint the grouped file area must carry above the cards.
GROUP_HINT = "Each group is averaged; a group's files are its replicates."


def _read(path):
    """Read one asset as UTF-8 text."""
    with open(path, "r", encoding="utf-8") as stream:
        return stream.read()


def _fixture(*parts):
    """Absolute path of one repository fixture file."""
    return os.path.realpath(os.path.join(FIXTURES, *parts))


def _form_policy(html):
    """Parse the ``#formPolicy`` JSON block of one rendered page."""
    match = re.search(
        r'<script type="application/json" id="formPolicy">(.*?)</script>',
        html,
        re.S,
    )
    assert match, "the page carries no #formPolicy JSON block"
    return json.loads(match.group(1))


def _function_body(script, name):
    """The body of one JS function, found by brace matching."""
    start = script.index("function %s(" % name)
    opening = script.index("{", start)
    depth = 0
    for index in range(opening, len(script)):
        if script[index] == "{":
            depth += 1
        elif script[index] == "}":
            depth -= 1
            if depth == 0:
                return script[opening + 1 : index]
    raise AssertionError("unbalanced function: %s" % name)


class _FakeProcess:
    """Stand-in for ``subprocess.Popen``: exits 0 without running DIT."""

    def __init__(self, argv, **kwargs):
        self.argv = list(argv)
        self.kwargs = dict(kwargs)
        self.returncode = 0
        self.stdout = iter(())

    def wait(self, timeout=None):
        return self.returncode

    def poll(self):
        return self.returncode

    def terminate(self):
        pass

    def kill(self):
        pass


class _FakeSpawn:
    """Record every spawned argv and hand out a finished process."""

    def __init__(self):
        self.calls = []

    def __call__(self, argv, **kwargs):
        self.calls.append(list(argv))
        return _FakeProcess(argv, **kwargs)


@pytest.fixture(scope="module")
def mounted():
    """One application and client; the file rows are absolute fixture paths."""
    runs_dir = tempfile.mkdtemp(prefix="dit-web-groups-runs-")
    spawn = _FakeSpawn()
    application = app_module.create_app(runs_dir=runs_dir, spawn=spawn)
    with TestClient(application) as client:
        yield types.SimpleNamespace(
            client=client, app=application, spawn=spawn, runs_dir=runs_dir
        )


def _page(mounted, command):
    """Render one command page and insist it succeeded."""
    response = mounted.client.get("/?command=" + command)
    assert response.status_code == 200, response.text
    return response.text


# --------------------------------------------------------------------------- #
# The server rendered file area
# --------------------------------------------------------------------------- #


def test_ave_bar_mounts_the_group_editor(mounted):
    """``xvg_ave_bar`` gets the group list, its hint and the add group button."""
    html = _page(mounted, "xvg_ave_bar")

    assert 'id="groupList"' in html
    assert 'id="groupAdd"' in html
    assert "+ Add group" in html
    assert GROUP_HINT in html
    # The editor is a grouped area, not the plain one.
    assert 'class="dropzone is-empty is-grouped" id="dropzone"' in html


def test_ave_bar_hides_the_raw_rows_and_their_own_add_tile(mounted):
    """The comma joined rows stay in the DOM but are never shown as text boxes."""
    html = _page(mounted, "xvg_ave_bar")
    styles = _read(STYLES)

    rows = re.search(r'<div class="path-rows" id="pathRows"[^>]*>', html)
    assert rows and "hidden" in rows.group(0)
    assert 'id="addFile"' not in html
    hidden = styles.split(".dropzone.is-grouped .path-rows", 1)[1].split("}", 1)[0]
    assert "display: none" in hidden
    # The dashed empty card would compete with the group cards for the drop.
    assert ".dropzone.is-grouped .dropzone-empty" in styles


def test_a_plain_command_keeps_the_old_file_area(mounted):
    """The editor is opt in: the other commands render no group mount point."""
    for command in ("xvg_show", "xvg_show_stack", "xvg_compare"):
        html = _page(mounted, command)
        assert 'id="groupList"' not in html, command
        assert 'id="groupAdd"' not in html, command
        assert GROUP_HINT not in html, command
        assert "is-grouped" not in html, command
        assert 'id="pathRows"' in html, command


# --------------------------------------------------------------------------- #
# The injected policy and the page context
# --------------------------------------------------------------------------- #


def test_only_ave_bar_publishes_grouped_input(mounted):
    """The form policy tells the script which file area to render."""
    assert _form_policy(_page(mounted, "xvg_ave_bar"))["grouped_input"] is True
    for command in ("xvg_show", "xvg_show_stack", "xvg_compare"):
        policy = _form_policy(_page(mounted, command))
        assert policy["grouped_input"] is False, command


def test_the_page_context_exposes_grouped_input(mounted, monkeypatch):
    """The template context carries the same flag the policy publishes."""
    captured = {}
    templates = mounted.app.state.ctx.templates
    original = templates.TemplateResponse

    def capture(request, name, context=None, *args, **kwargs):
        captured.update(context or {})
        return original(request, name, context, *args, **kwargs)

    monkeypatch.setattr(templates, "TemplateResponse", capture)
    assert _page(mounted, "xvg_ave_bar")
    assert captured["grouped_input"] is True
    captured.clear()
    assert _page(mounted, "xvg_show")
    assert captured["grouped_input"] is False


# --------------------------------------------------------------------------- #
# The script contract
# --------------------------------------------------------------------------- #


def test_the_script_builds_the_group_cards():
    """The cards, their chips and both buttons are owned by ``app.js``."""
    script = _read(SCRIPT)
    render = _function_body(script, "renderGroups")
    card = _function_body(script, "groupCard")
    chip = _function_body(script, "groupChip")

    assert "groupList" in render
    for marker in (
        "renderGroups",
        "group-add-files",
        "group-remove",
        "data-group-index",
        "group-chip-remove",
    ):
        assert marker in script, marker
    assert "data-group-index" in card
    assert "Remove group" in card
    assert "+ Add files" in card
    assert "chip.title = path" in chip
    assert "basenameOf(path)" in chip
    assert "✕" in chip


def test_a_row_edit_refreshes_the_cards():
    """Every row mutation funnels through the dropzone state and re-renders."""
    script = _read(SCRIPT)
    assert "renderGroups()" in _function_body(script, "syncDropzoneState")
    for name in ("appendFilesToGroup", "appendGroupPaths"):
        assert name in script, name
    changed = _function_body(script, "groupChanged")
    assert "scheduleInspect()" in changed
    assert "scheduleFormStateSave()" in changed
    assert "syncLegendsFromFiles()" in changed


def test_the_add_files_button_reuses_the_browse_flow():
    """A card's button targets that group; the picker result is appended."""
    script = _read(SCRIPT)
    browse = _function_body(script, "browseGroupFiles")
    use = _function_body(script, "useChoice")

    assert "browsePick(index, 'group')" in browse
    assert "mode === 'group'" in use
    assert "appendFilesToGroup(start, paths)" in use


def test_drops_append_to_one_card_or_open_one_new_group():
    """A card drop appends there; a drop on blank space makes one new group."""
    script = _read(SCRIPT)
    card_drop = _function_body(script, "dropGroupFiles")
    zone_drop = _function_body(script, "handleDrop")
    editor = _function_body(script, "initGroupEditor")

    assert "appendFilesToGroup(index, paths)" in card_drop
    assert "groupedInput()" in zone_drop
    assert "addGroup(paths)" in zone_drop
    assert "{ mode: 'new' }" in zone_drop
    assert "node('groupList')" in editor
    assert "dropGroupFiles(card, event)" in editor


def test_restoring_the_session_rerenders_the_groups():
    """Rows restored from sessionStorage are the same rows the cards show."""
    script = _read(SCRIPT)

    assert "resetPathRows" in _function_body(script, "restoreFormState")
    assert "syncDropzoneState" in _function_body(script, "resetPathRows")
    assert "renderGroups" in _function_body(script, "syncDropzoneState")


# --------------------------------------------------------------------------- #
# Pure logic: append dedupe and empty group filtering
# --------------------------------------------------------------------------- #


def test_appending_a_file_never_duplicates_it_inside_a_group():
    """A path already present in the group keeps its one chip."""
    script = _read(SCRIPT)
    append = _function_body(script, "appendGroupPaths")

    assert "current.indexOf(text) >= 0" in append
    assert "current.push(text)" in append
    assert "return current.join(',')" in append


def test_an_empty_group_is_rendered_but_never_submitted():
    """Empty rows stay visible as empty cards and are dropped by ``pathRows``."""
    script = _read(SCRIPT)
    render = _function_body(script, "renderGroups")
    values = _function_body(script, "groupRowValues")
    rows = _function_body(script, "pathRows")
    payload = _function_body(script, "payload")

    # Rendering walks every row, empty ones included.
    assert "groupRowValues()" in render
    assert ".filter" not in values
    # Submitting walks the filtered list: no empty string reaches ``-f``.
    assert "filter" in rows
    assert "!== ''" in rows
    assert "files: pathRows()" in payload


# --------------------------------------------------------------------------- #
# The server keeps the CLI semantics of ``-f``
# --------------------------------------------------------------------------- #


def test_render_keeps_one_f_minus_token_per_group(mounted):
    """Two rows are two ``-f`` tokens; a group is never split into files."""
    first = ",".join(
        [_fixture("xvg", "bar_0_0.xvg"), _fixture("xvg", "bar_0_1.xvg")]
    )
    second = ",".join(
        [_fixture("xvg", "bar_1_0.xvg"), _fixture("xvg", "bar_1_1.xvg")]
    )

    response = mounted.client.post(
        "/api/render",
        json={
            "command": "xvg_ave_bar",
            "files": [first, second],
            "values": {"columns": ["1"]},
        },
    )

    assert response.status_code == 200, response.text
    argv = response.json()["argv"]
    start = argv.index("-f")
    assert argv[start + 1:start + 3] == [first, second]
    # The token after the two groups is another option, not a third group.
    assert argv[start + 3].startswith("-")
    assert mounted.spawn.calls[0][2:] == argv


# --------------------------------------------------------------------------- #
# A card is a dropzone of its own: drop, click and keyboard on the card
# --------------------------------------------------------------------------- #

EMPTY_GROUP_TEXT = "Drop .xvg files here, or click to add"


def test_an_empty_group_looks_and_reads_like_the_main_dropzone():
    """An empty group carries the drop/click hint instead of a bare status."""
    script = _read(SCRIPT)
    card = _function_body(script, "groupCard")

    assert EMPTY_GROUP_TEXT in card
    assert "group-empty" in card
    assert "No files yet" not in card


def test_a_click_on_blank_card_space_browses_that_group_only():
    """Buttons and chips keep their own click; the card itself adds files."""
    editor = _function_body(_read(SCRIPT), "initGroupEditor")

    assert "closest(event.target, '.group-card')" in editor
    assert "closest(event.target, 'button, .group-chip')" in editor
    assert "browseGroupFiles(index)" in editor


def test_a_card_is_a_keyboard_reachable_add_files_button():
    """``tabindex``/``role``/``aria-label`` make the click reachable by keyboard."""
    card = _function_body(_read(SCRIPT), "groupCard")
    editor = _function_body(_read(SCRIPT), "initGroupEditor")

    assert "setAttribute('tabindex', '0')" in card
    assert "setAttribute('role', 'button')" in card
    assert "setAttribute('aria-label'" in card
    assert "': add files'" in card
    assert "event.target !== card" in editor
    assert "browseGroupFiles(index)" in editor


def test_the_card_keeps_the_dropzone_border_and_highlight():
    """The card is always dashed and turns into the accent drop target."""
    styles = _read(STYLES)
    card = re.search(r"\.group-card\s*\{(.*?)\}", styles, re.S)
    assert card, ".group-card block is missing"
    assert "dashed" in card.group(1)
    assert "var(--border-strong)" in card.group(1)
    assert "cursor: pointer" in card.group(1)

    hover = re.search(r"\.group-card:hover\s*\{(.*?)\}", styles, re.S)
    assert hover, ".group-card:hover block is missing"
    assert "var(--accent)" in hover.group(1)

    target = re.search(r"\.group-card\.is-drop-target\s*\{(.*?)\}", styles, re.S)
    assert target, ".group-card.is-drop-target block is missing"
    assert "var(--accent)" in target.group(1)
    assert "var(--accent-soft)" in target.group(1)


def test_each_card_handles_its_own_drag_events():
    """Entering a card (chips, header or blank) highlights and consumes the drag."""
    editor = _function_body(_read(SCRIPT), "initGroupEditor")

    for event_name in ("dragenter", "dragover"):
        handler = editor.split(
            "list.addEventListener('%s'" % event_name, 1
        )[1].split("});", 1)[0]
        assert "event.preventDefault()" in handler, event_name
        assert "card.classList.add('is-drop-target')" in handler, event_name
    assert "card.classList.remove('is-drop-target')" in editor
    assert "card.contains(event.relatedTarget)" in editor
