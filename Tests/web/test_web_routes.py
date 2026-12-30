"""
Test cases for web/app.py, the transport layer of the DIT web interface.

The interface is a three column workbench, so the tests here pin down the
contract of that shape:

* the left column lists the exposed commands flat; each entry carries its
  summary and example for the hover tip instead of a caption under the name;
* the middle column is one dropzone of absolute paths the user browsed, dropped
  or typed; it starts empty (the big hint, no path row) and keeps no server side
  file state -- the web layer never parses an input file;
* the right column renders the visible tiers only, keeps the advanced ones
  collapsed, starts on the argparse defaults, and picks ``-c`` in a dedicated
  panel of one checkbox group per file (one shared group for ``xvg_ave_bar``);
* drawing is explicit: the page carries one Draw button, and no GET ever starts
  a job -- ``POST /api/render`` resolves the absolute paths, validates through
  ``core`` and starts one job with ``replace=True``; ``GET /chart/{id}`` serves
  that job's first image with ``no-store``;
* ``DIT_web_run`` lives in the directory ``dit web`` was started in, is cleared on
  start up, receives every run, and is removed again when the application shuts
  down; nothing else is written anywhere (no home directory, no workspace);
* no GET -- page or static asset -- starts a process or writes a file (INV-5), and
  the sandboxing / caching headers are unchanged.

Every run is driven by a `FakeProcess` injected into ``JobManager``, so no DIT
command is ever started for real. Scratch directories come from
``tempfile.mkdtemp()`` rather than pytest's ``tmp_path`` for the shared fixtures:
the latter needs delete permission when it prunes its base directory, which
restricted environments do not grant. The few tests that need a real tmp tree
(home / cwd) use ``tmp_path`` and ``monkeypatch``, so the tracked directory is the
one pytest owns.

Written for DuIvyTools unit testing.
"""

import importlib
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import types
from pathlib import Path

import pytest

# --------------------------------------------------------------------------- #
# Module loading: the real ``web`` package under a private alias
# --------------------------------------------------------------------------- #

SRC_PATH = os.path.realpath(
    os.path.join(os.path.dirname(__file__), "..", "..", "DuIvyTools", "DuIvyTools")
)
if SRC_PATH not in sys.path:
    sys.path.insert(0, SRC_PATH)

from cli_schema import COMMANDS  # noqa: E402  (after the path setup)

# ``Tests/web`` must never shadow the DIT ``web`` package, so the real package is
# registered under a private alias whose ``__path__`` points at the source
# directory; ``app.py`` keeps its ordinary relative imports.
PACKAGE = "dit_web_transport"
_package = types.ModuleType(PACKAGE)
_package.__path__ = [os.path.join(SRC_PATH, "web")]
sys.modules.setdefault(PACKAGE, _package)

from fastapi.testclient import TestClient  # noqa: E402  (after the path setup)

app_module = importlib.import_module(f"{PACKAGE}.app")
core = importlib.import_module(f"{PACKAGE}.core")
mplstyle = importlib.import_module(f"{PACKAGE}.mplstyle")

FIXTURES = os.path.realpath(os.path.join(os.path.dirname(__file__), "..", "fixtures"))

#: The commands of the left column, in ``core.COMMAND_ORDER``: every plotting
#: command first, then every plain one, each half keeping the catalogue order.
COMMAND_ORDER = (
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
    "xpm2csv",
    "xpm2dat",
    "xpm_diff",
    "xpm_merge",
    "xvg_ave",
    "xvg_combine",
    "xvg_energy_compute",
    "ndx_show",
    "find_center",
    "dssp",
    "dccm_ascii",
    "ndx_add",
    "ndx_split",
    "mdp_gen",
    "show_style",
)

SECURITY_HEADER_EXPECTATIONS = {
    "content-security-policy": (
        "default-src 'self'; img-src 'self' data:; "
        "style-src 'self' 'unsafe-inline'; script-src 'self'"
    ),
    "x-frame-options": "DENY",
    "x-content-type-options": "nosniff",
    "referrer-policy": "no-referrer",
}

CMD_ITEM = re.compile(r'<a class="cmd-item[^"]*"[^>]*data-command="([^"]+)"')
CMD_ITEM_TAG = re.compile(r'<a class="cmd-item[^"]*"[^>]*>')
WIDGET = re.compile(r"<(?:input|select|textarea)\b")
CJK = re.compile(r"[\u4e00-\u9fff]")


# --------------------------------------------------------------------------- #
# Process stand-ins: never run a DIT command
# --------------------------------------------------------------------------- #


class FakeProcess:
    """Stand-in for ``subprocess.Popen``: replays canned output and exits 0."""

    LINES = ("Info -> fake run", "Info -> done")

    def __init__(self, argv, **kwargs):
        self.argv = list(argv)
        self.kwargs = dict(kwargs)
        self.returncode = 0
        self.terminated = False
        self.killed = False
        self.stdout = iter(self.LINES)

    def wait(self, timeout=None):
        """Return the exit code the fake process reports."""
        return self.returncode

    def poll(self):
        """Report the exit code at once, so no grace period is waited out."""
        return self.returncode

    def terminate(self):
        """Record that the runner asked this job to stop."""
        self.terminated = True

    def kill(self):
        """Record that the runner had to kill this job."""
        self.killed = True


class BlockingProcess(FakeProcess):
    """A process that keeps its job in ``running`` until it is released."""

    BLOCK_SECONDS = 10.0

    def __init__(self, argv, **kwargs):
        super().__init__(argv, **kwargs)
        self._gate = threading.Event()
        self.stdout = self._stream()

    def _stream(self):
        """Emit one line, then hold the job open like a real long run."""
        yield "Info -> long run"
        self._gate.wait(self.BLOCK_SECONDS)
        yield "Info -> done"

    def release(self):
        """Let the stream finish (called by the test, never by the app)."""
        self._gate.set()


class FakeSpawn:
    """Records every spawned argv and hands out ``FakeProcess`` instances."""

    def __init__(self, factory=FakeProcess):
        self.calls = []
        self.processes = []
        self.factory = factory

    def __call__(self, argv, **kwargs):
        self.calls.append((list(argv), dict(kwargs)))
        process = self.factory(argv, **kwargs)
        self.processes.append(process)
        return process


# --------------------------------------------------------------------------- #
# Harness
# --------------------------------------------------------------------------- #


class Harness:
    """One application, one client and the stubbed process runner."""

    def __init__(self, runs_dir=None, browse_start="", browse_root="", spawn=None):
        self.spawn = spawn or FakeSpawn()
        self.app = app_module.create_app(
            runs_dir=runs_dir,
            browse_start=browse_start,
            browse_root=browse_root,
            spawn=self.spawn,
        )
        self.client = TestClient(self.app)

    def __enter__(self):
        self.client.__enter__()
        return self

    def __exit__(self, *exc_info):
        return self.client.__exit__(*exc_info)

    @property
    def store(self):
        """The server side state dict of the application."""
        return self.app.state.store

    @property
    def runs_dir(self):
        """The scratch root every run directory is created under."""
        return self.app.state.runs_root

    def page(self, query=""):
        """Get the workbench page and insist it rendered."""
        response = self.client.get("/" + query)
        assert response.status_code == 200, response.text
        return response

    def render(self, payload):
        """Post one render request without raising on a 4xx."""
        return self.client.post("/api/render", json=payload)

    def job(self, job_id):
        """The job object kept by the runner (``None`` when unknown)."""
        return self.store["jobs"].get(job_id)

    def settle(self, job_id, statuses=("done", "failed", "cancelled"), timeout=15.0):
        """Wait for one job to reach a terminal status."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            job = self.job(job_id)
            if job is not None and job.status in statuses:
                return job
            time.sleep(0.01)
        raise AssertionError(f"job {job_id} did not settle within {timeout}s")

    def render_and_wait(self, payload):
        """Post a render request and wait for the job it started."""
        response = self.render(payload)
        assert response.status_code == 200, response.text
        return self.settle(response.json()["job_id"])


# --------------------------------------------------------------------------- #
# Fixtures
# --------------------------------------------------------------------------- #


def _fixture(*parts):
    """Absolute path of one repository fixture file."""
    return os.path.join(FIXTURES, *parts)


#: The fixture tree every render payload points at. The rows are absolute paths
#: now, so the tree is created once at import time; ``_xvg_render`` (defined
#: below) resolves its relative defaults against it, and ``workspace`` only hands
#: the same directory to the tests that snapshot it.
_WORKSPACE = tempfile.mkdtemp(prefix="dit-web-routes-ws-")
for _name in ("xvg", "xpm"):
    os.makedirs(os.path.join(_WORKSPACE, _name), exist_ok=True)
shutil.copy2(_fixture("xvg", "gyrate.xvg"), os.path.join(_WORKSPACE, "xvg", "gyrate.xvg"))
shutil.copy2(_fixture("xvg", "rmsd.xvg"), os.path.join(_WORKSPACE, "xvg", "rmsd.xvg"))
shutil.copy2(_fixture("xvg", "rama.xvg"), os.path.join(_WORKSPACE, "xvg", "rama.xvg"))
shutil.copy2(_fixture("xpm", "gibbs.xpm"), os.path.join(_WORKSPACE, "xpm", "gibbs.xpm"))
# The .ndx fixture is consumed by ndx_show; the .mdp fixture still stays unlisted.
shutil.copy2(_fixture("ndx", "hbond.ndx"), os.path.join(_WORKSPACE, "hbond.ndx"))
shutil.copy2(_fixture("mdp", "test.mdp"), os.path.join(_WORKSPACE, "test.mdp"))


@pytest.fixture(scope="module")
def workspace():
    """The module level fixture tree, addressed by absolute paths."""
    return _WORKSPACE


@pytest.fixture
def runs_dir():
    """A throwaway root for the per-job scratch directories."""
    return tempfile.mkdtemp(prefix="dit-web-routes-runs-")


@pytest.fixture
def harness(runs_dir):
    """An application with its own throwaway runs root."""
    with Harness(runs_dir) as created:
        yield created


@pytest.fixture
def mounted(harness):
    """The application: the file rows are absolute paths, nothing is mounted."""
    return harness


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #


def _commands(html):
    """The command names of the left column, in document order."""
    return CMD_ITEM.findall(html)


def _panel(html):
    """The command parameter markup of a rendered page.

    The right column carries two tabs now: ``#commandPanel`` (the options of the
    selected command) and ``#stylePanel`` (the mplstyle sheet of the session).
    Every assertion about parameters addresses the command view, so the helper
    stops where the style view begins.
    """
    marker = 'id="params"'
    assert marker in html, "the parameter panel is missing"
    panel = html.split(marker, 1)[1]
    return panel.split('id="stylePanel"', 1)[0]


def _field(panel, name):
    """The markup of one ``.field`` block, up to the next field."""
    marker = f'data-param="{name}"'
    assert marker in panel, name
    return panel.split(marker, 1)[1].split('data-param="', 1)[0]


def _input_value(panel, name):
    """The ``value`` attribute of the widget carrying ``id="f_<name>"``."""
    tag = re.search(rf'<input[^>]*id="f_{name}"[^>]*>', panel)
    assert tag, name
    value = re.search(r'value="([^"]*)"', tag.group(0))
    assert value, name
    return value.group(1)


def _style_panel(html):
    """The Plot style markup of a rendered page."""
    marker = 'id="stylePanel"'
    assert marker in html, "the style panel is missing"
    return html.split(marker, 1)[1]


def _style_field(html, key):
    """The markup of one style field, up to the next style field."""
    marker = f'data-style-key="{key}"'
    assert marker in html, key
    return html.split(marker, 1)[1].split('data-style-key="', 1)[0]


def _style_input_value(html, key):
    """The ``value`` of the plain widget of one style field."""
    tag = re.search(r"<input[^>]*data-style-input[^>]*>", _style_field(html, key))
    assert tag, key
    value = re.search(r'value="([^"]*)"', tag.group(0))
    assert value, key
    return value.group(1)


def _style_selected_preset(html):
    """The option the preset selector is rendered on."""
    select = re.search(r'<select id="stylePreset">(.*?)</select>', html, re.S)
    assert select, "the preset selector is missing"
    return re.findall(r'<option value="([^"]+)" selected>', select.group(1))


def _style_files(run_dir):
    """The names of the mplstyle sheets one run directory holds."""
    return sorted(
        path.name for path in Path(run_dir).iterdir() if path.suffix == ".mplstyle"
    )


def _post_style(harness, preset, values=None):
    """Post one style sheet without raising on a 4xx."""
    payload = {"preset": preset}
    if values is not None:
        payload["values"] = values
    return harness.client.post("/api/style", json=payload)


def _css_rule(css, selector):
    """The declaration block of one CSS rule, matched by its exact selector."""
    start = css.index(selector + " {")
    return css[start:css.index("}", start)]


def _function_body(script, name):
    """The body of one JS function, found by brace matching (indent agnostic)."""
    start = script.index(f"function {name}(")
    opening = script.index("{", start)
    depth = 0
    for index in range(opening, len(script)):
        if script[index] == "{":
            depth += 1
        elif script[index] == "}":
            depth -= 1
            if depth == 0:
                return script[opening + 1:index]
    raise AssertionError(f"unbalanced function: {name}")


def _visible_panel(html):
    """The parameter panel without the collapsed advanced block."""
    return _panel(html).split('<details class="advanced">', 1)[0]


def _widget_count(fragment):
    """Number of form widgets in a fragment of markup."""
    return len(WIDGET.findall(fragment))


def _tree_snapshot(root):
    """``{relative path: (size, mtime_ns)}`` for every entry below ``root``."""
    snapshot = {}
    for dirpath, dirnames, filenames in os.walk(root):
        for name in dirnames + filenames:
            full = os.path.join(dirpath, name)
            stat = os.stat(full)
            snapshot[os.path.relpath(full, root)] = (stat.st_size, stat.st_mtime_ns)
    return snapshot


def _inside(path, parent):
    """Independent re-implementation of "is this path below that directory?"."""
    child = os.path.normcase(os.path.realpath(str(path)))
    base = os.path.normcase(os.path.realpath(str(parent)))
    try:
        return os.path.commonpath([child, base]) == base
    except ValueError:
        return False


def _xvg_render(files=("xvg/gyrate.xvg",), command="xvg_show", root=None, **extra):
    """A minimal valid render payload; relative rows are made absolute."""
    base = root or _WORKSPACE
    resolved = [
        item if os.path.isabs(item) else os.path.join(base, item) for item in files
    ]
    payload = {"command": command, "files": resolved, "values": {}}
    payload.update(extra)
    return payload


def _write_png(job, name="xvg_show.png", content=b"\x89PNG\r\n\x1a\nbody"):
    """Drop a fake image artifact into a finished job's run directory."""
    (job.run_dir / name).write_bytes(content)
    return job.run_dir / name


# --------------------------------------------------------------------------- #
# The workbench page and its left column
# --------------------------------------------------------------------------- #


def test_index_renders_the_three_column_workbench(mounted):
    """The page carries the design system and the three fixed columns."""
    page = mounted.page()

    assert "text/html" in page.headers["content-type"]
    assert 'class="workbench"' in page.text
    for column in ("column-commands", "column-workspace", "column-params"):
        assert column in page.text, column
    assert "/static/app.css" in page.text
    assert "/static/app.js" in page.text


def test_index_lists_the_commands_flat(mounted):
    """The left column is the catalogue, in ``core`` order, no grouping."""
    html = mounted.page().text

    assert _commands(html) == list(COMMAND_ORDER)
    assert set(_commands(html)) == set(core.COMMANDS)


def test_every_command_exposes_its_summary_and_example_for_the_hover_tip(mounted):
    """The caption is gone: each command carries both hover strings instead."""
    html = mounted.page().text
    tags = CMD_ITEM_TAG.findall(html)

    assert len(tags) == len(COMMAND_ORDER)
    for tag in tags:
        name = re.search(r'data-command="([^"]+)"', tag).group(1)
        summary = re.search(r'data-summary="([^"]*)"', tag)
        example = re.search(r'data-example="([^"]*)"', tag)
        assert summary and summary.group(1).strip(), name
        assert example and example.group(1).strip(), name
    assert 'class="cmd-label"' not in html


def test_index_marks_the_selected_command(mounted):
    """``?command=`` decides which left column entry is highlighted."""
    html = mounted.page("?command=xvg_compare").text

    assert re.search(r'class="cmd-item active"[^>]*data-command="xvg_compare"', html)
    assert len(re.findall(r'class="cmd-item active"', html)) == 1


def test_index_defaults_to_xvg_show(mounted):
    """Without ``?command=`` the workbench opens on ``xvg_show``."""
    html = mounted.page().text

    assert re.search(r'class="cmd-item active"[^>]*data-command="xvg_show"', html)


def test_the_chrome_stays_english_and_chinese_lives_in_the_docs(mounted):
    """The interface chrome is English; Chinese only appears in the doc cards.

    The command guide block is JSON data rather than chrome, so it is removed
    before the check. Every remaining CJK character must sit inside an element
    whose class is ``doc-zh`` -- the Chinese half of a parameter card or of a
    command guide. Anything else would mean Chinese leaked into the interface.
    """
    assert len(core.COMMANDS) == 27
    for name in core.COMMANDS:
        html = mounted.page(f"?command={name}").text
        cleaned = re.sub(
            r'<script type="application/json" id="commandGuides">.*?</script>',
            "",
            html,
            flags=re.S,
        )
        documented = re.findall(r'class="doc-zh"[^>]*>([^<]*)<', cleaned)
        documented_cjk = sum(len(CJK.findall(text)) for text in documented)
        page_cjk = len(CJK.findall(cleaned))
        if page_cjk != documented_cjk:
            without_docs = re.sub(r'class="doc-zh"[^>]*>[^<]*<', "", cleaned)
            offender = CJK.search(without_docs)
            start = offender.start() if offender else 0
            snippet = without_docs[max(0, start - 80):start + 80]
            pytest.fail(
                f"{name}: {page_cjk - documented_cjk} CJK character(s) outside "
                f'class="doc-zh": ...{snippet}...'
            )


def test_index_rejects_an_unknown_command(mounted):
    """A name outside ``core.COMMANDS`` is refused, not silently ignored."""
    response = mounted.client.get("/?command=rm_the_workspace")

    assert response.status_code == 404
    assert "text/html" in response.headers["content-type"]
    assert "unknown command" in response.text
    assert "rm_the_workspace" in response.text


def test_the_dropzone_starts_empty_with_one_big_hint(mounted):
    """The file area is one dropzone card: no path row, no server listing."""
    html = mounted.page().text

    assert 'class="dropzone is-empty" id="dropzone"' in html
    assert 'id="pathRows"' in html
    assert 'id="dropzoneEmpty"' in html
    assert "Drop .xvg files here" in html
    assert "click the card" in html
    assert 'id="fileList"' not in html


def test_every_path_row_carries_its_own_picker_button(mounted):
    """The row's folder opens that row's picker; the card still opens the picker.

    A text field has to keep its caret for a typed path, so the click target the
    user expects is a button inside the row instead of the field itself.

    ``Add file`` only belongs to a multi-file command; a single-file command
    hides it because the second row could never be rendered.
    """
    html = mounted.page("?command=xvg_compare").text

    assert 'class="path-browse"' in html
    assert 'aria-label="Choose a file"' in html
    assert 'id="browseAll"' not in html
    assert 'id="addFile"' in html
    assert "Add file" in html


def test_a_fixed_count_command_gets_one_picker_button_per_role(mounted):
    """A role row is not a removable row, but it still needs a pick target."""
    html = mounted.page("?command=xpm_diff").text

    assert html.count('class="path-browse"') == 2
    assert "minuend" in html and "subtrahend" in html


def test_a_single_file_command_hides_the_add_file_tile(mounted):
    """``xvg_show`` takes one file, so the page offers no second row."""
    html = mounted.page("?command=xvg_show").text

    assert 'data-multi-file="0"' in html
    assert 'id="addFile"' not in html
    assert "Add file" not in html
    assert "This command takes one file." in html


def test_a_multi_file_command_keeps_the_add_file_tile(mounted):
    html = mounted.page("?command=xvg_show_scatter").text

    assert 'data-multi-file="1"' in html
    assert 'id="addFile"' in html
    assert "This command takes one file." not in html


def test_xvg_ave_bar_explains_that_a_row_is_a_group(mounted):
    """The file area states the grouping rule the command line uses."""
    html = mounted.page("?command=xvg_ave_bar").text

    assert "One row = one group" in html
    assert "Separate files of a group with commas." in html
    assert 'data-multi-file="1"' in html


def test_the_script_builds_one_scatter_group_per_file():
    """The browser half of the scatter contract: no shared ``colX`` id."""
    script = (app_module.STATIC_DIR / "app.js").read_text(encoding="utf-8")

    render = _function_body(script, "renderXyColumns")
    assert "data-file-index" in render
    assert "columns-group-title" in render
    payload = _function_body(script, "columnsPayload")
    assert "qsa('.columns-group'" in payload
    assert "node('colX')" not in payload
    assert "node('colY')" not in payload


def test_a_restored_form_pins_only_what_the_user_typed():
    """A saved form records the edited names; a header filled value is not one.

    Pinning every restored field froze the title and the axis labels on whichever
    file happened to be loaded first, because applyDefaults skips a pinned field.
    """
    script = (app_module.STATIC_DIR / "app.js").read_text(encoding="utf-8")

    collect = _function_body(script, "collectFormState")
    assert "edited: []" in collect
    assert "data.edited.push(name)" in collect

    restore = _function_body(script, "restoreFormState")
    assert "Array.isArray(data.edited) ? data.edited : []" in restore
    assert "markFieldEdited" in restore


def test_the_script_clamps_a_single_file_command_to_one_row():
    script = (app_module.STATIC_DIR / "app.js").read_text(encoding="utf-8")

    assert "allowsMultipleFiles" in script
    assert "SINGLE_FILE_TEXT" in _function_body(script, "fillPaths")


def test_the_draw_button_rides_a_sticky_topbar(mounted):
    """Draw stays at the top of the parameter column while it scrolls."""
    html = mounted.page().text
    topbar = html.split('class="params-topbar"', 1)[1].split("</div>", 1)[0]

    assert 'id="renderBtn"' in topbar
    assert "Draw" in topbar
    assert "params-foot" not in html
    css = (app_module.STATIC_DIR / "app.css").read_text(encoding="utf-8")
    assert ".params-topbar" in css
    assert "position: sticky" in css.split(".params-topbar", 1)[1][:400]


def test_the_legend_field_offers_a_hide_switch(mounted):
    """Hide legend is a switch, because an empty box means "use the file's"."""
    html = mounted.page("?command=xvg_compare").text

    assert 'id="hideLegend"' in html
    assert "Hide legend" in html
    assert 'data-param="legends"' in html


def test_every_parameter_explains_itself_on_hover(mounted):
    """Each field carries the flag, the help text and the default source."""
    html = mounted.page("?command=xvg_compare").text

    assert 'class="param-tip"' in html
    assert "--windowsize" in html
    assert "Default: 50" in html
    assert '<span class="field-note">Auto</span>' in html
    assert '<span class="field-note">From file</span>' in html


# --------------------------------------------------------------------------- #
# The chart area
# --------------------------------------------------------------------------- #


def test_the_empty_chart_area_invites_a_selection(harness):
    """The figure area is a hint, never a run: no image is requested."""
    html = harness.page().text

    assert "Choose files, then press Draw." in html
    assert '<img class="chart-img"' in html
    assert 'src="/chart/' not in html


def test_the_chart_area_carries_the_gallery_strip(harness):
    """The hidden strip is where the client puts the thumbnails of a run."""
    html = harness.page().text

    assert (
        '<div class="chart-gallery" id="chartGallery" hidden '
        'aria-label="All figures of this run"></div>'
    ) in html


# --------------------------------------------------------------------------- #
# The right column: parameters
# --------------------------------------------------------------------------- #


def test_the_page_has_one_explicit_draw_button(mounted):
    """The only way to start a run is the Draw button in the parameter panel."""
    html = mounted.page("?command=xvg_show").text
    panel = _panel(html)

    assert 'id="renderBtn"' in panel
    assert re.search(r'<button class="btn btn-primary" type="submit" id="renderBtn"', panel)
    assert 'data-label="Draw"' in panel
    assert ">Draw</button>" in panel
    assert panel.count('id="renderBtn"') == 1


def test_visible_parameters_are_few_and_never_advanced(mounted):
    """``xvg_show`` keeps the panel short: four widgets, all visible tiers."""
    html = mounted.page("?command=xvg_show").text
    visible = _visible_panel(html)

    assert _widget_count(visible) <= 6
    for name in (
        "x_precision",
        "y_precision",
        "x_numticks",
        "y_numticks",
        "xshrink",
        "yshrink",
        "xmin",
        "xmax",
        "begin",
        "dt",
    ):
        assert f'data-param="{name}"' not in visible, name


def test_advanced_parameters_are_collapsed(mounted):
    """Micro tuning lives in a closed ``details`` element."""
    html = mounted.page("?command=xvg_show").text
    panel = _panel(html)
    advanced = panel.split('<details class="advanced">', 1)[1]

    assert '<summary>Advanced</summary>' in advanced
    assert 'data-param="x_precision"' in advanced
    assert 'data-param="begin"' in advanced
    # ``hidden`` and ``open`` are what a browser uses; the block starts closed.
    head = panel.split("<summary>Advanced</summary>", 1)[0].rsplit("<details", 1)[1]
    assert "open" not in head.split(">", 1)[0]


def test_nothing_is_prefilled_from_the_file(mounted):
    """Nothing is prefilled: the page never reads an input file."""
    html = mounted.page("?command=xvg_show").text

    assert 'value="Time (ps)"' not in html
    assert 'value="Rg (nm)"' not in html
    assert 'value="Radius of gyration' not in html
    assert 'name="title" value=""' in html
    assert 'name="xlabel" value=""' in html
    assert 'name="legends" value=""' in html


def test_data_tier_comes_before_the_label_tier(mounted):
    """``-cmap`` (what the figure is) precedes ``-t`` (how it is annotated)."""
    html = mounted.page("?command=xvg_show_scatter").text
    visible = _visible_panel(html)

    assert visible.index('data-param="colormap"') < visible.index(
        'data-param="title"'
    )


def test_columns_are_chosen_in_a_dedicated_panel(mounted):
    """``-c`` moved out of the fields into the checkbox panel above them."""
    html = mounted.page("?command=xvg_compare").text
    panel = _panel(html)

    assert 'id="columnsPanel"' in panel
    assert re.search(r'<section class="columns-panel"[^>]*data-supported="1"', panel)
    assert 'name="columns"' not in panel
    assert 'id="f_columns_0"' not in panel


def test_xvg_ave_bar_shares_one_column_panel(mounted):
    """``xvg_ave_bar`` reads ``columns[0]``: one shared group for all files."""
    panel = _panel(mounted.page("?command=xvg_ave_bar").text)
    tag = re.search(r'<section class="columns-panel"[^>]*>', panel)

    assert tag
    assert 'data-supported="1"' in tag.group(0)
    assert 'data-shared="1"' in tag.group(0)
    assert 'name="columns"' not in panel


def test_xvg_ave_bar_mounts_the_shared_column_notice(mounted):
    """The page carries the warning and reject slots the shared model fills."""
    html = mounted.page("?command=xvg_ave_bar").text

    assert 'id="columnsWarning"' in html
    assert 'id="columnsMixedHint"' in html


def test_commands_without_columns_have_no_column_panel(mounted):
    """Only the commands declaring ``-c`` show the column panel."""
    for command in ("xvg_show", "xvg_rama", "xpm_show"):
        panel = _panel(mounted.page(f"?command={command}").text)
        tag = re.search(r'<section class="columns-panel"[^>]*>', panel)
        assert tag, command
        assert 'data-supported="0"' in tag.group(0), command
        assert "hidden" in tag.group(0), command


def test_the_parameter_panel_renders_the_argparse_defaults(mounted):
    """Fields start on the CLI defaults, not on blanks."""
    panel = _panel(mounted.page("?command=xvg_compare").text)

    assert _input_value(panel, "windowsize") == "50"
    assert _input_value(panel, "confidence") == "0.95"
    assert _input_value(panel, "dt") == "1"


def test_parameters_are_rendered_as_the_declared_widgets(mounted):
    """A choice of at most four options is a radio group; more stays a select."""
    distribution = _panel(mounted.page("?command=xvg_show_distribution").text)
    scatter = _panel(mounted.page("?command=xvg_show_scatter").text)
    xpm = _panel(mounted.page("?command=xpm_show").text)

    mode = _field(distribution, "mode")
    assert 'type="radio"' in mode
    assert 'value="pdf"' in mode
    assert "<select" not in mode

    xpm_mode = _field(xpm, "mode")
    assert 'type="radio"' in xpm_mode
    assert 'value="contour"' in xpm_mode
    assert "<select" not in xpm_mode

    assert 'type="radio"' in _field(scatter, "colorbar_location")
    # The colormap is a closed list now, with a strip showing the real gradient.
    cmap = _field(scatter, "colormap")
    assert "<select" in cmap
    assert 'value="coolwarm"' in cmap
    assert 'id="cmapCurrent"' in scatter
    assert 'data-multi="1"' in _field(distribution, "additional_list")

    for command, spec in core.COMMANDS.items():
        panel = _panel(mounted.page(f"?command={command}").text)
        for param in spec.params:
            if param.kind != "choice" or not param.choices:
                continue
            if param.name in app_module.HIDDEN_PARAMS:
                continue
            widget = _field(panel, param.name)
            if len(param.choices) <= 4:
                assert 'type="radio"' in widget, (command, param.name)
                assert "<select" not in widget, (command, param.name)
            else:
                assert "<select" in widget, (command, param.name)


# --------------------------------------------------------------------------- #
# The right column: the Plot style tab
# --------------------------------------------------------------------------- #


def test_the_right_column_has_a_command_tab_and_a_style_tab(mounted):
    """The whole right column switches between two views, without a request."""
    html = mounted.page().text

    assert 'data-tab="command"' in html
    assert 'data-tab="style"' in html
    assert 'id="commandPanel"' in html
    assert 'id="stylePanel"' in html
    assert "Command options" in html
    assert "Plot style" in html
    assert html.count('data-style-key="') == 41
    for param in mplstyle.STYLE_PARAMS:
        assert f'data-style-key="{param.key}"' in html, param.key


def test_the_style_panel_starts_on_the_dit_preset(mounted):
    """A fresh session opens on the DIT sheet, so custom starts equal to DIT."""
    html = mounted.page().text

    assert _style_selected_preset(html) == ["DIT"]


def test_the_preset_selector_lists_the_discovered_presets(mounted):
    """The selector follows ``PRESET_NAMES`` in order and keeps custom last."""
    html = mounted.page("?command=xvg_show").text
    select = re.search(r'<select id="stylePreset">(.*?)</select>', html, re.S)
    assert select, "the preset selector is missing"

    assert re.findall(r'<option value="([^"]+)"', select.group(1)) == (
        list(mplstyle.PRESET_NAMES) + ["custom"]
    )


def test_the_style_panel_renders_the_dit_values(mounted):
    """The sheet of the session is rendered into the controls, not left blank."""
    html = mounted.page().text

    assert _style_input_value(html, "font.size") == "16"
    assert _style_input_value(html, "font.family") == "Arial"
    assert _style_input_value(html, "legend.fontsize") == "14"
    colors = _style_field(html, "axes.prop_cycle")
    assert 'value="#38A7D0"' in colors
    assert "cycler(" in colors
    # The colormap reuses the strip selector of the command panel.
    assert 'id="styleCmapCurrent"' in _style_panel(html)
    assert 'id="styleCmapGrid"' in _style_panel(html)
    assert "/api/colormap/" in _style_panel(html)


def test_the_draw_button_stays_in_the_topbar_next_to_the_tabs(mounted):
    """The tabs never move the one button that draws, nor add a second one."""
    html = mounted.page().text
    topbar = html.split('class="params-topbar"', 1)[1].split("</div>", 1)[0]
    style_panel = _style_panel(html)

    assert topbar.count('id="renderBtn"') == 1
    assert ">Draw</button>" in topbar
    assert html.count('id="renderBtn"') == 1
    assert 'id="renderBtn"' not in style_panel
    assert "Reset" not in style_panel
    assert "Restore" not in style_panel


def test_style_post_updates_the_session_sheet(mounted):
    """A saved sheet shows up on the next page the server renders."""
    response = _post_style(
        mounted,
        "custom",
        {"font.size": "20", "xtick.direction": "in", "legend.loc": "upper left"},
    )

    assert response.status_code == 200, response.text
    assert response.json() == {"ok": True}
    html = mounted.page().text
    assert _style_selected_preset(html) == ["custom"]
    assert _style_input_value(html, "font.size") == "20"
    assert re.search(r'value="in"[^>]*checked', _style_field(html, "xtick.direction"))
    assert '<option value="upper left" selected>' in _style_field(html, "legend.loc")


def test_style_post_rejects_an_unknown_preset(mounted):
    """A preset outside the shipped names and custom is a 400 on the JSON channel."""
    response = _post_style(mounted, "fancy", {})

    assert response.status_code == 400
    assert "unknown style preset" in response.json()["error"]


def test_style_post_reports_a_bad_value(mounted):
    """An invalid value keeps the field name, so the browser can place it."""
    response = _post_style(mounted, "custom", {"font.size": "abc"})

    assert response.status_code == 400
    errors = response.json()["errors"]
    assert errors[0]["field"] == "font.size"
    assert errors[0]["message"]


def test_style_post_drops_the_unknown_keys(mounted):
    """Only the keys of the panel enter the session sheet."""
    response = _post_style(
        mounted, "custom", {"not.a.key": "1", "font.size": "18"}
    )

    assert response.status_code == 200, response.text
    assert "not.a.key" not in mounted.app.state.ctx.style_values
    assert mounted.app.state.ctx.style_values["font.size"] == "18"


def test_style_post_never_starts_a_render_and_writes_nothing(mounted):
    """Saving the sheet is pure state: no process, no file, no run log."""
    before = _tree_snapshot(str(mounted.runs_dir))

    response = _post_style(mounted, "custom", {"font.size": "18"})

    assert response.status_code == 200
    assert mounted.spawn.calls == []
    assert _tree_snapshot(str(mounted.runs_dir)) == before


def test_style_post_rejects_a_non_json_body(mounted):
    """A body that is not JSON is a 400, not a traceback."""
    response = mounted.client.post(
        "/api/style", content=b"not json", headers={"content-type": "text/plain"}
    )

    assert response.status_code == 400
    assert "error" in response.json()


def test_a_run_directory_receives_exactly_one_sheet(mounted):
    """DIT reads ``os.listdir()[0]``, so one run carries one mplstyle file."""
    job = mounted.render_and_wait(_xvg_render())

    assert _style_files(job.run_dir) == ["DIT.mplstyle"]
    content = (job.run_dir / "DIT.mplstyle").read_text(encoding="utf-8")
    assert mplstyle.parse(content) == mplstyle.load_preset("DIT")
    panel_value = _style_input_value(mounted.page().text, "font.size")
    assert f"font.size: {panel_value}" in content


def test_the_science_preset_lands_as_science_mplstyle(mounted):
    """The file name follows the preset the session carries."""
    values = mplstyle.load_preset("science")
    assert _post_style(mounted, "science", values).status_code == 200

    job = mounted.render_and_wait(_xvg_render())

    assert _style_files(job.run_dir) == ["science.mplstyle"]
    content = (job.run_dir / "science.mplstyle").read_text(encoding="utf-8")
    assert "figure.figsize: 3.5, 2.625" in content


def test_the_custom_preset_lands_as_custom_mplstyle(mounted):
    """An edited sheet is written under the custom name."""
    values = dict(mplstyle.load_preset("DIT"))
    values["font.size"] = "20"
    assert _post_style(mounted, "custom", values).status_code == 200

    job = mounted.render_and_wait(_xvg_render())

    assert _style_files(job.run_dir) == ["custom.mplstyle"]
    content = (job.run_dir / "custom.mplstyle").read_text(encoding="utf-8")
    assert "font.size: 20" in content


def test_a_shipped_preset_loads_its_panel_foreign_keys(mounted):
    """A preset is loaded whole: a key the panel never renders is kept, and the
    submitted values of a shipped preset are ignored."""
    response = _post_style(
        mounted, "colorblind", {"font.size": "not-a-number", "not.a.key": "1"}
    )

    assert response.status_code == 200, response.text
    context = mounted.app.state.ctx
    assert context.style_preset == "colorblind"
    assert context.style_values["font.size"] == "14"
    assert context.style_values["axes.formatter.limits"] == "-3, 4"
    assert "not.a.key" not in context.style_values


def test_a_custom_save_keeps_the_presets_panel_foreign_keys(mounted):
    """The panel save merges, so a key it cannot show reaches the run sheet."""
    assert _post_style(mounted, "colorblind").status_code == 200
    submitted = {
        param.key: mounted.app.state.ctx.style_values.get(param.key, "")
        for param in mplstyle.STYLE_PARAMS
    }
    submitted["font.size"] = "15"
    assert _post_style(mounted, "custom", submitted).status_code == 200

    job = mounted.render_and_wait(_xvg_render())

    assert _style_files(job.run_dir) == ["custom.mplstyle"]
    content = (job.run_dir / "custom.mplstyle").read_text(encoding="utf-8")
    written = mplstyle.parse(content)
    assert written["axes.formatter.limits"] == "-3, 4"
    assert written["font.size"] == "15"


# --------------------------------------------------------------------------- #
# There is no parameter fragment route any more
# --------------------------------------------------------------------------- #


def test_the_params_fragment_route_is_gone(mounted):
    """The right column is rendered with the page, not fetched separately."""
    response = mounted.client.get("/x/params?command=xvg_show")

    assert response.status_code == 404


# --------------------------------------------------------------------------- #
# POST /api/inspect
# --------------------------------------------------------------------------- #


def _inspect(harness, command, files):
    """Post one inspect request without raising on a 4xx."""
    return harness.client.post(
        "/api/inspect", json={"command": command, "files": list(files)}
    )


def test_inspect_reports_the_series_columns_of_xvg_compare(mounted):
    """One y column per file: ``-c`` starts as ``[["1"], ["1"]]``."""
    files = [_fixture("xvg", "gyrate.xvg"), _fixture("xvg", "rmsd.xvg")]

    response = _inspect(mounted, "xvg_compare", files)

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["kind"] == "xvg"
    assert payload["columns_mode"] == "series"
    assert payload["errors"] == []
    assert [entry["path"] for entry in payload["files"]] == files
    assert len(payload["files"]) == 2
    assert payload["defaults"]["columns"] == [["1"], ["1"]]
    for entry in payload["files"]:
        first = entry["columns"][0]
        assert first["index"] == 1
        assert first["label"]


def test_inspect_reports_the_xy_column_pair(mounted):
    """``xvg_show_scatter`` ticks the first two y columns as one token."""
    response = _inspect(
        mounted, "xvg_show_scatter", [_fixture("xvg", "gyrate.xvg")]
    )

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["columns_mode"] == "xy"
    assert payload["defaults"]["columns"] == [["1,2"]]
    # A scatter may plot the x column itself, so column 0 is offered too and is
    # named after the file's x axis label.
    columns = payload["files"][0]["columns"]
    assert columns[0]["index"] == 0
    assert columns[0]["label"] == "Time (ps)"


def test_inspect_reads_every_file_of_every_ave_bar_group(mounted):
    """The groups share one ``-c`` list, so every file describes the columns."""
    first = os.path.realpath(_fixture("xvg", "bar_0_0.xvg"))
    second = os.path.realpath(_fixture("xvg", "bar_0_1.xvg"))

    response = _inspect(mounted, "xvg_ave_bar", [first + "," + second])

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["columns_mode"] == "series"
    assert [entry["path"] for entry in payload["files"]] == [first, second]
    assert payload["defaults"]["columns"] == [["1"]]
    assert [column["index"] for column in payload["shared_columns"]] == [1, 2]
    assert all(
        column["consistent"]
        and column["present_in"] == 2
        and column["total"] == 2
        for column in payload["shared_columns"]
    )
    assert "warnings" not in payload


def test_inspect_marks_mixed_ave_bar_columns_between_groups(mounted):
    """``-c 1`` names Rg in one file and RMSD in another, so it is unsafe."""
    gyrate = os.path.realpath(_fixture("xvg", "gyrate.xvg"))
    rmsd = os.path.realpath(_fixture("xvg", "rmsd.xvg"))

    response = _inspect(
        mounted, "xvg_ave_bar", [gyrate + "," + rmsd, rmsd]
    )

    assert response.status_code == 200, response.text
    payload = response.json()
    shared = {column["index"]: column for column in payload["shared_columns"]}
    assert shared[1]["consistent"] is False
    assert shared[1]["present_in"] == 3
    assert shared[1]["total"] == 3
    assert shared[1]["labels"] == {
        "gyrate.xvg": "Rg",
        "rmsd.xvg": "RMSD (nm)",
    }
    assert payload["defaults"]["columns"] == []
    assert "additional_list" not in payload["defaults"]
    messages = [warning["message"] for warning in payload["warnings"]]
    assert any("do not share the same column headers" in text for text in messages)


def test_inspect_reports_a_bad_part_of_a_later_ave_bar_group(mounted):
    """A broken row stays visible even when an earlier group was readable."""
    good = os.path.realpath(_fixture("xvg", "bar_0_0.xvg"))
    missing = _fixture("xvg", "absent.xvg")

    response = _inspect(
        mounted, "xvg_ave_bar", [good, good + "," + missing]
    )

    assert response.status_code == 200, response.text
    payload = response.json()
    assert [entry["path"] for entry in payload["files"]] == [good]
    assert len(payload["errors"]) == 1
    assert "file not found" in payload["errors"][0]["message"]
    assert payload["errors"][0]["path"] == good + "," + missing


def test_inspect_drops_columns_for_a_command_without_them(mounted):
    """A command with no ``-c`` gets no column member at all."""
    response = _inspect(mounted, "xvg_show", [_fixture("xvg", "gyrate.xvg")])

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["columns_mode"] == "none"
    assert "columns" not in payload["defaults"]


def test_inspect_reports_xvg_combine_columns_including_the_time_column(mounted):
    """``xvg_combine`` gets the series panel and may copy column 0 as its x axis."""
    files = [_fixture("xvg", "gyrate.xvg"), _fixture("xvg", "rmsd.xvg")]

    response = _inspect(mounted, "xvg_combine", files)

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["kind"] == "xvg"
    assert payload["columns_mode"] == "series"
    assert payload["errors"] == []
    assert [entry["name"] for entry in payload["files"]] == [
        "gyrate.xvg",
        "rmsd.xvg",
    ]
    first = payload["files"][0]["columns"]
    assert first[0] == {"index": 0, "label": "Time (ps)", "selected": True}
    assert payload["files"][1]["columns"][0] == {
        "index": 0,
        "label": "Time (ps)",
        "selected": False,
    }
    assert payload["files"][1]["columns"][1]["selected"] is True
    # One ``-c`` token per file; file 0 carries the time column.
    assert payload["defaults"]["columns"] == [["0,1"], ["1"]]
    # DIT wants one legend per copied data column, i.e. without that time column.
    assert payload["defaults"]["legends"] == ["Rg", "RMSD (nm)"]


def test_inspect_uses_one_scatter_legend_per_file(mounted):
    """A scatter legend counts files, not columns: DIT refuses any other count."""
    single = _inspect(
        mounted, "xvg_show_scatter", [_fixture("xvg", "gyrate.xvg")]
    )
    assert single.status_code == 200, single.text
    assert single.json()["defaults"]["legends"] == ["gyrate"]

    files = [_fixture("xvg", "gyrate.xvg"), _fixture("xvg", "rmsd.xvg")]
    double = _inspect(mounted, "xvg_show_scatter", files)
    assert double.status_code == 200, double.text
    legends = double.json()["defaults"]["legends"]
    assert len(legends) == 2
    assert legends == ["gyrate", "rmsd"]


def test_inspect_keeps_the_readable_files_when_one_path_is_bad(mounted):
    """A bad row lands in ``errors`` with a 200; the good file is still read."""
    readable = _fixture("xvg", "gyrate.xvg")
    missing = _fixture("xvg", "absent.xvg")

    response = _inspect(mounted, "xvg_compare", [readable, missing])

    assert response.status_code == 200, response.text
    payload = response.json()
    assert [entry["path"] for entry in payload["files"]] == [readable]
    assert len(payload["errors"]) == 1
    assert payload["errors"][0]["path"] == missing
    assert payload["errors"][0]["message"]


def test_inspect_rejects_an_unknown_command(mounted):
    """A command outside ``core.COMMANDS`` is a 400 on the JSON channel."""
    response = _inspect(mounted, "nope", [])

    assert response.status_code == 400
    assert "unknown command" in response.json()["error"]


def test_inspect_offloads_the_file_reads_to_the_threadpool(mounted, monkeypatch):
    """The synchronous header reader must not run on the event loop thread."""
    calls = []
    original = app_module.run_in_threadpool

    async def spy(function, *args, **kwargs):
        calls.append(function.__name__)
        return await original(function, *args, **kwargs)

    monkeypatch.setattr(app_module, "run_in_threadpool", spy)
    response = _inspect(mounted, "xvg_show", [_fixture("xvg", "gyrate.xvg")])

    assert response.status_code == 200, response.text
    assert calls == ["_inspect_payload"]


# --------------------------------------------------------------------------- #
# POST /api/render
# --------------------------------------------------------------------------- #


def test_render_rejects_an_empty_file_list(mounted):
    """``-f`` is required, so the render is refused with a field error."""
    response = mounted.render(_xvg_render(files=()))

    assert response.status_code == 400
    payload = response.json()
    assert payload["errors"]
    assert payload["errors"][0]["field"] == "input"


def test_render_reports_a_missing_required_column(mounted):
    """``xvg_compare`` needs ``-c``; the error names the field."""
    response = mounted.render(
        _xvg_render(files=("xvg/gyrate.xvg",), command="xvg_compare")
    )

    assert response.status_code == 400
    assert [error["field"] for error in response.json()["errors"]] == ["columns"]


def test_render_accepts_a_path_outside_the_workspace(mounted, tmp_path):
    """There is no root any more: any absolute path the user browsed is valid."""
    outside = tmp_path / "outside.xvg"
    outside.write_text('@title "outside"\n0 1\n', encoding="utf-8")
    assert not _inside(outside, _WORKSPACE)

    response = mounted.render(_xvg_render(files=(str(outside),)))

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["job_id"]
    argv = payload["argv"]
    assert argv[argv.index("-f") + 1] == os.path.realpath(outside)


def test_render_rejects_a_missing_file(mounted):
    """A resolved row must name an existing file; the error names ``input``."""
    response = mounted.render(_xvg_render(files=("xvg/absent.xvg",)))

    assert response.status_code == 400
    assert response.json()["errors"][0]["field"] == "input"
    assert "file not found" in response.json()["errors"][0]["message"]
    assert mounted.spawn.calls == []


def test_render_resolves_a_relative_path_against_the_cwd(
    mounted, tmp_path, monkeypatch
):
    """A hand typed relative path is resolved where ``dit web`` runs."""
    target = tmp_path / "typed.xvg"
    target.write_text('@title "typed"\n0 1\n', encoding="utf-8")
    monkeypatch.chdir(tmp_path)

    response = mounted.render(
        {"command": "xvg_show", "files": ["typed.xvg"], "values": {}}
    )

    assert response.status_code == 200, response.text
    argv = response.json()["argv"]
    assert argv[argv.index("-f") + 1] == os.path.realpath(target)


def test_render_rejects_a_wrong_file_suffix(mounted):
    """An ``.xpm`` is not accepted by an xvg command."""
    response = mounted.render(_xvg_render(files=("xpm/gibbs.xpm",)))

    assert response.status_code == 400
    assert response.json()["errors"][0]["field"] == "input"
    assert ".xvg" in response.json()["errors"][0]["message"]


def test_render_rejects_an_unknown_command(mounted):
    """An unknown command is a 400 in the JSON channel."""
    response = mounted.render({"command": "nope", "files": [], "values": {}})

    assert response.status_code == 400
    assert response.json()["error"]


def test_render_rejects_a_non_json_body(mounted):
    """A body that is not JSON is a 400, not a traceback."""
    response = mounted.client.post(
        "/api/render", content=b"not json", headers={"content-type": "text/plain"}
    )

    assert response.status_code == 400
    assert "error" in response.json()


def test_render_starts_one_job_inside_the_run_root(mounted, runs_dir):
    """A valid request spawns the DIT entry with the argv ``core`` built."""
    response = mounted.render(
        _xvg_render(values={"title": "my title", "xlabel": "Time (ps)"})
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["job_id"]
    argv = payload["argv"]
    assert argv[0] == "xvg_show"
    assert "-ns" in argv and "matplotlib" in argv
    assert "-f" in argv
    inputs = argv[argv.index("-f") + 1]
    assert os.path.isabs(inputs) and inputs.endswith("gyrate.xvg")
    output = argv[argv.index("-o") + 1]
    assert _inside(output, runs_dir)
    assert "-t" in argv and "my title" in argv

    job = mounted.job(payload["job_id"])
    assert job is not None
    assert _inside(job.run_dir, runs_dir)
    assert _inside(mounted.spawn.calls[0][1]["cwd"], runs_dir)
    assert mounted.spawn.calls[0][0][2] == "xvg_show"


def test_render_defaults_to_a_png_figure(mounted):
    """An absent ``format`` keeps the historical PNG output."""
    response = mounted.render(_xvg_render())

    assert response.status_code == 200, response.text
    argv = response.json()["argv"]
    assert os.path.basename(argv[argv.index("-o") + 1]) == "xvg_show.png"


@pytest.mark.parametrize("format_name", ("png", "svg", "pdf"))
def test_render_suffixes_the_figure_with_the_requested_format(
    mounted, format_name
):
    """``format`` decides the ``-o`` suffix of the figure command."""
    response = mounted.render(_xvg_render(format=format_name))

    assert response.status_code == 200, response.text
    argv = response.json()["argv"]
    assert os.path.basename(argv[argv.index("-o") + 1]) == (
        f"xvg_show.{format_name}"
    )


def test_render_rejects_an_unknown_format(mounted):
    """Only the advertised formats are accepted; the error names one of them."""
    response = mounted.render(_xvg_render(format="bmp"))

    assert response.status_code == 400
    errors = response.json()["errors"]
    assert [error["field"] for error in errors] == ["format"]
    assert "png" in errors[0]["message"]
    assert mounted.spawn.calls == []


def test_a_pdf_figure_is_a_document_and_never_reaches_the_chart(mounted):
    """A PDF cannot be shown in an ``<img>``: it is downloaded, not charted."""
    response = mounted.render(_xvg_render(format="pdf"))
    assert response.status_code == 200, response.text
    job = mounted.settle(response.json()["job_id"])
    (job.run_dir / "xvg_show.pdf").write_bytes(b"%PDF-1.4\n")

    payload = mounted.client.get(f"/api/job/{job.id}").json()
    kinds = {item["name"]: item["kind"] for item in payload["artifacts"]}
    assert kinds["xvg_show.pdf"] == "document"

    assert mounted.client.get(f"/chart/{job.id}").status_code == 404
    download = mounted.client.get(f"/download/{job.id}/xvg_show.pdf")
    assert download.status_code == 200
    assert download.headers["content-type"] == "application/pdf"


def test_an_svg_figure_stays_an_image(mounted):
    """SVG is renderable in an ``<img>``, so ``/chart`` keeps serving it."""
    response = mounted.render(_xvg_render(format="svg"))
    assert response.status_code == 200, response.text
    job = mounted.settle(response.json()["job_id"])
    (job.run_dir / "xvg_show.svg").write_bytes(
        b"<svg xmlns='http://www.w3.org/2000/svg'/>"
    )

    payload = mounted.client.get(f"/api/job/{job.id}").json()
    kinds = {item["name"]: item["kind"] for item in payload["artifacts"]}
    assert kinds["xvg_show.svg"] == "image"

    chart = mounted.client.get(f"/chart/{job.id}")
    assert chart.status_code == 200
    assert chart.headers["content-type"] == "image/svg+xml"


def test_a_webp_figure_stays_an_image(mounted):
    """WebP is renderable in an ``<img>``, so the chart route serves it."""
    response = mounted.render(_xvg_render(format="webp"))
    assert response.status_code == 200, response.text
    job = mounted.settle(response.json()["job_id"])
    (job.run_dir / "xvg_show.webp").write_bytes(b"RIFF\x00\x00\x00\x00WEBP")

    payload = mounted.client.get(f"/api/job/{job.id}").json()
    kinds = {item["name"]: item["kind"] for item in payload["artifacts"]}
    assert kinds["xvg_show.webp"] == "image"

    chart = mounted.client.get(f"/chart/{job.id}")
    assert chart.status_code == 200
    # Python's mimetypes table does not know .webp everywhere, so the route
    # carries its own mapping: octets would make the browser download the image.
    assert chart.headers["content-type"] == "image/webp"


def test_a_tiff_figure_is_a_document(mounted):
    """No browser renders TIFF, so it is downloaded instead of charted."""
    response = mounted.render(_xvg_render(format="tif"))
    assert response.status_code == 200, response.text
    job = mounted.settle(response.json()["job_id"])
    (job.run_dir / "xvg_show.tif").write_bytes(b"II*\x00")

    payload = mounted.client.get(f"/api/job/{job.id}").json()
    kinds = {item["name"]: item["kind"] for item in payload["artifacts"]}
    assert kinds["xvg_show.tif"] == "document"

    assert mounted.client.get(f"/chart/{job.id}").status_code == 404
    download = mounted.client.get(f"/download/{job.id}/xvg_show.tif")
    assert download.status_code == 200
    assert download.headers["content-type"] == "image/tiff"


def test_a_dit_sidecar_is_listed_as_text_and_served_as_json(mounted):
    """The trace sidecar appears in Files and downloads with a JSON type."""
    response = mounted.render(_xvg_render())
    assert response.status_code == 200, response.text
    job = mounted.settle(response.json()["job_id"])
    (job.run_dir / "xvg_show.png.dit").write_text(
        '{"schema_version": 1, "kind": "dit.trace"}\n', encoding="utf-8"
    )

    payload = mounted.client.get(f"/api/job/{job.id}").json()
    kinds = {item["name"]: item["kind"] for item in payload["artifacts"]}
    assert kinds["xvg_show.png.dit"] == "text"

    download = mounted.client.get(f"/download/{job.id}/xvg_show.png.dit")
    assert download.status_code == 200
    assert download.headers["content-type"] == "application/json"


def test_render_runs_plotly_with_an_html_output(mounted):
    """``engine=plotly`` reaches the CLI and writes ``<command>.html``."""
    response = mounted.render(_xvg_render(engine="plotly"))

    assert response.status_code == 200, response.text
    payload = response.json()
    argv = payload["argv"]
    assert argv.count("-eg") == 1
    assert argv[argv.index("-eg") + 1] == "plotly"
    output = argv[argv.index("-o") + 1]
    assert os.path.basename(output) == "xvg_show.html"

    job = mounted.settle(payload["job_id"])
    assert list(job.run_dir.glob("*.mplstyle")) == []


def test_render_rejects_an_engine_the_command_does_not_declare(mounted):
    """An engine outside ``spec.engines`` is a field error, before any spawn."""
    response = mounted.render(_xvg_render(engine="gnuplot"))

    assert response.status_code == 400
    errors = response.json()["errors"]
    assert [error["field"] for error in errors] == ["engine"]
    assert mounted.spawn.calls == []


def test_render_rejects_plotly_on_a_plain_command(mounted):
    """A plain command has no engine concept: plotly is a field error there."""
    response = mounted.render(
        _xvg_render(
            files=("xpm/gibbs.xpm",), command="xpm2csv", engine="plotly"
        )
    )

    assert response.status_code == 400
    assert [error["field"] for error in response.json()["errors"]] == ["engine"]
    assert mounted.spawn.calls == []


def test_render_rejects_an_image_format_on_plotly(mounted):
    """plotly writes HTML only; asking for PNG is a field error on ``format``."""
    response = mounted.render(_xvg_render(engine="plotly", format="png"))

    assert response.status_code == 400
    errors = response.json()["errors"]
    assert [error["field"] for error in errors] == ["format"]
    assert "plotly" in errors[0]["message"]
    assert "html" in errors[0]["message"]
    assert mounted.spawn.calls == []


def test_render_rejects_imshow_for_xpm_show_on_plotly(mounted):
    """plotly has no imshow; the page offers the other three modes instead."""
    response = mounted.render(
        _xvg_render(
            files=("xpm/gibbs.xpm",),
            command="xpm_show",
            engine="plotly",
            values={"mode": "imshow"},
        )
    )

    assert response.status_code == 400
    errors = response.json()["errors"]
    assert [error["field"] for error in errors] == ["mode"]
    message = errors[0]["message"]
    assert "plotly" in message and "imshow" in message
    assert "pcolormesh" in message
    assert mounted.spawn.calls == []


def test_an_html_job_is_served_with_a_sandbox_and_no_cache(mounted):
    """A plotly artifact is one sandboxed ``text/html`` page, never cached."""
    response = mounted.render(_xvg_render(engine="plotly"))
    assert response.status_code == 200, response.text
    job = mounted.settle(response.json()["job_id"])
    body = b"<html><script>Plotly.newPlot('x', [], {})</script></html>"
    (job.run_dir / "xvg_show.html").write_bytes(body)

    chart = mounted.client.get(f"/chart/{job.id}")

    assert chart.status_code == 200
    assert chart.content == body
    assert chart.headers["content-type"].startswith("text/html")
    assert chart.headers["content-security-policy"] == (
        "sandbox allow-scripts; default-src 'none'; "
        "script-src 'unsafe-inline' 'unsafe-eval'; "
        "style-src 'unsafe-inline'; img-src data: blob:; font-src data:"
    )
    assert chart.headers["x-content-type-options"] == "nosniff"
    assert chart.headers["x-frame-options"] == "SAMEORIGIN"
    assert chart.headers["cache-control"] == "no-store"

    download = mounted.client.get(f"/download/{job.id}/xvg_show.html")
    assert download.status_code == 200
    assert download.headers["content-type"].startswith("text/html")


def test_chart_still_prefers_an_image_and_can_name_the_html(mounted):
    """An image job keeps its historical default; ``?name=`` can pick the HTML."""
    response = mounted.render(_xvg_render(engine="plotly"))
    job = mounted.settle(response.json()["job_id"])
    _write_png(job)
    (job.run_dir / "xvg_show.html").write_text("<html/>", encoding="utf-8")

    default = mounted.client.get(f"/chart/{job.id}")
    named = mounted.client.get(
        f"/chart/{job.id}", params={"name": "xvg_show.html"}
    )

    assert default.status_code == 200
    assert default.headers["content-type"] == "image/png"
    assert named.status_code == 200
    assert named.headers["content-type"].startswith("text/html")


def test_chart_by_name_is_a_404_for_an_unknown_html_name(mounted):
    """Only an artifact of this job can be fetched: an unknown name is a 404."""
    response = mounted.render(_xvg_render(engine="plotly"))
    job = mounted.settle(response.json()["job_id"])
    (job.run_dir / "xvg_show.html").write_text("<html/>", encoding="utf-8")

    response = mounted.client.get(
        f"/chart/{job.id}", params={"name": "missing.html"}
    )

    assert response.status_code == 404


def test_workbench_model_exposes_the_engine_contract(mounted):
    """The page context carries the engine list, its formats and the modes."""
    model = app_module._workbench_model(core.COMMANDS["xvg_show"])
    assert model["engines"] == ["matplotlib", "plotly"]
    assert model["engine_formats"] == {
        "matplotlib": list(app_module._probed_formats()),
        "plotly": ["html"],
    }
    assert model["default_engine"] == "matplotlib"
    assert model["mode_options"] == {}

    xpm = app_module._workbench_model(core.COMMANDS["xpm_show"])
    assert xpm["mode_options"] == {
        "matplotlib": ["", "pcolormesh", "3d", "contour"],
        "plotly": ["", "pcolormesh", "3d", "contour"],
    }


def test_render_turns_the_rows_into_column_tokens(mounted):
    """``["1,2", "1"]`` reaches DIT as ``-c 1,2 1``."""
    response = mounted.render(
        _xvg_render(
            files=("xvg/gyrate.xvg", "xvg/rmsd.xvg"),
            command="xvg_compare",
            values={"columns": ["1,2", "1"]},
        )
    )

    assert response.status_code == 200, response.text
    argv = response.json()["argv"]
    assert argv[argv.index("-c") + 1] == "1,2"
    assert argv[argv.index("-c") + 2] == "1"


def test_render_keeps_a_column_token_verbatim(mounted):
    """``2-7`` is a valid DIT column list and must not be normalised away."""
    response = mounted.render(
        _xvg_render(
            files=("xvg/gyrate.xvg",),
            command="xvg_show_stack",
            values={"columns": ["2-7"]},
        )
    )

    assert response.status_code == 200, response.text
    argv = response.json()["argv"]
    assert argv[argv.index("-c") + 1] == "2-7"


def test_render_refuses_a_missing_column_row(mounted):
    """The rows must match the file list, or DIT would fail later."""
    response = mounted.render(
        _xvg_render(
            files=("xvg/gyrate.xvg", "xvg/rmsd.xvg"),
            command="xvg_compare",
            values={"columns": ["1"]},
        )
    )

    assert response.status_code == 400
    assert response.json()["errors"][0]["field"] == "columns"


def test_render_scatter_sends_one_column_row_per_file(mounted):
    """A two-file scatter submits (and reaches DIT as) two ``-c`` rows."""
    files = ("xvg/gyrate.xvg", "xvg/rmsd.xvg")
    response = mounted.render(
        _xvg_render(
            files=files,
            command="xvg_show_scatter",
            values={"columns": ["1,2", "1,2"]},
        )
    )

    assert response.status_code == 200, response.text
    argv = response.json()["argv"]
    start = argv.index("-c")
    assert argv[start + 1:start + 3] == ["1,2", "1,2"]
    assert argv[start + 3].startswith("-")
    fstart = argv.index("-f")
    assert argv[fstart + 1:fstart + 3] == [
        os.path.realpath(os.path.join(_WORKSPACE, name)) for name in files
    ]
    # The job got exactly the argv the response echoes.
    assert mounted.spawn.calls[0][0][2:] == argv


def test_render_ave_bar_treats_every_row_as_one_group(mounted):
    """``["a,b", "c"]`` reaches DIT as ``-f a,b c``: three files, two groups."""
    a = os.path.realpath(_fixture("xvg", "bar_0_0.xvg"))
    b = os.path.realpath(_fixture("xvg", "bar_0_1.xvg"))
    c = os.path.realpath(_fixture("xvg", "bar_1_0.xvg"))
    group = a + "," + b

    response = mounted.render(
        _xvg_render(
            files=(group, c),
            command="xvg_ave_bar",
            values={"columns": ["1"]},
        )
    )

    assert response.status_code == 200, response.text
    argv = response.json()["argv"]
    start = argv.index("-f")
    assert argv[start + 1:start + 3] == [group, c]
    columns = argv.index("-c")
    assert argv[columns + 1] == "1"
    assert argv[columns + 2].startswith("-")
    assert mounted.spawn.calls[0][0][2:] == argv


def test_render_ave_bar_reports_a_bad_part_with_its_row(mounted):
    """The 400 names the group row, not just the missing absolute path."""
    good = os.path.realpath(_fixture("xvg", "bar_0_0.xvg"))
    missing = _fixture("xvg", "absent.xvg")
    row = good + "," + missing

    response = mounted.render(
        _xvg_render(
            files=(row,),
            command="xvg_ave_bar",
            values={"columns": ["1"]},
        )
    )

    assert response.status_code == 400
    errors = response.json()["errors"]
    assert [error["field"] for error in errors] == ["input"]
    assert row in errors[0]["message"]
    assert "file not found" in errors[0]["message"]
    assert mounted.spawn.calls == []


def test_render_ave_bar_rejects_an_empty_group_part(mounted):
    good = os.path.realpath(_fixture("xvg", "bar_0_0.xvg"))
    row = good + ",," + good

    response = mounted.render(
        _xvg_render(
            files=(row,),
            command="xvg_ave_bar",
            values={"columns": ["1"]},
        )
    )

    assert response.status_code == 400
    assert response.json()["errors"][0]["field"] == "input"
    assert "empty file in group" in response.json()["errors"][0]["message"]
    assert mounted.spawn.calls == []


@pytest.mark.parametrize("columns", (["1,2"], ["1,2", "3"]))
def test_render_sends_one_shared_column_list(mounted, columns):
    """``xvg_ave_bar`` reads only ``columns[0]``, so ``-c`` carries one value."""
    response = mounted.render(
        _xvg_render(
            files=("xvg/gyrate.xvg", "xvg/rmsd.xvg"),
            command="xvg_ave_bar",
            values={"columns": columns},
        )
    )

    assert response.status_code == 200, response.text
    argv = response.json()["argv"]
    assert argv.count("-c") == 1
    start = argv.index("-c")
    assert argv[start + 1] == "1,2"
    # exactly one list: the next token is another option, not a second group
    assert argv[start + 2].startswith("-")


def test_render_ignores_columns_for_a_command_without_the_flag(mounted):
    """``xvg_show`` has no ``-c``, so a submitted column row is dropped."""
    response = mounted.render(_xvg_render(values={"columns": ["1,2"]}))

    assert response.status_code == 200, response.text
    assert "-c" not in response.json()["argv"]


def test_render_refuses_several_files_for_xvg_show(mounted):
    """``xvg_show`` takes one file; silently dropping the rest would lie."""
    response = mounted.render(
        _xvg_render(files=("xvg/gyrate.xvg", "xvg/rmsd.xvg"))
    )

    assert response.status_code == 400
    errors = response.json()["errors"]
    assert [error["field"] for error in errors] == ["input"]
    assert "one file" in errors[0]["message"]
    assert "2 were given" in errors[0]["message"]
    assert mounted.spawn.calls == []


def test_render_refuses_several_files_for_a_single_file_command(mounted):
    """The one-file rule comes from ``multi_file``, not from the command name."""
    response = mounted.render(
        _xvg_render(files=("xvg/gyrate.xvg", "xvg/rmsd.xvg"), command="xvg_rama")
    )

    assert response.status_code == 400
    assert response.json()["errors"][0]["field"] == "input"
    assert mounted.spawn.calls == []


def test_render_supersedes_the_running_job(mounted):
    """``replace=True`` retires the previous run instead of refusing the click."""
    mounted.spawn.factory = BlockingProcess
    first = mounted.render(_xvg_render())
    assert first.status_code == 200
    first_id = first.json()["job_id"]

    second = mounted.render(_xvg_render(values={"title": "second"}))
    mounted.spawn.processes[0].release()

    assert second.status_code == 200
    assert mounted.job(first_id).status == "cancelled"
    assert mounted.job(second.json()["job_id"]).status in (
        "running",
        "pending",
        "done",
        "failed",
    )
    mounted.spawn.processes[1].release()


# --------------------------------------------------------------------------- #
# GET /api/list, POST /api/pick, POST /api/upload
# --------------------------------------------------------------------------- #


def _browse_tree(tmp_path):
    """One directory with a subdirectory and one file per browse kind."""
    root = tmp_path / "browse"
    (root / "a").mkdir(parents=True)
    (root / "b.xvg").write_text("@title \"b\"\n0 1\n", encoding="utf-8")
    (root / "c.xpm").write_text("/* xpm */\n", encoding="utf-8")
    return root


def test_api_list_shows_only_the_requested_kind(mounted, tmp_path):
    """``kind`` selects the file suffix; directories are always listed."""
    root = _browse_tree(tmp_path)

    xvg = mounted.client.get(
        "/api/list", params={"path": str(root), "kind": "xvg"}
    ).json()
    xpm = mounted.client.get(
        "/api/list", params={"path": str(root), "kind": "xpm"}
    ).json()

    assert set(xvg) == {
        "path",
        "parent",
        "root",
        "rel",
        "dirs",
        "files",
        "truncated",
    }
    assert xvg["path"] == os.path.realpath(root)
    assert xvg["parent"] == os.path.dirname(os.path.realpath(root))
    assert xvg["root"] == ""
    assert xvg["rel"] == "."
    assert xvg["dirs"] == ["a"]
    assert [item["name"] for item in xvg["files"]] == ["b.xvg"]
    assert [item["name"] for item in xpm["files"]] == ["c.xpm"]


def test_api_list_rejects_an_unknown_kind(mounted, tmp_path):
    """A kind outside ``INPUT_SUFFIXES`` is a 400 on the JSON channel."""
    root = _browse_tree(tmp_path)

    response = mounted.client.get(
        "/api/list", params={"path": str(root), "kind": "pdf"}
    )

    assert response.status_code == 400
    assert response.json()["error"]


def test_a_network_binding_does_not_steal_the_desktop(monkeypatch):
    """Only a loopback bind opens a browser, like the reference project."""
    assert app_module._auto_open_browser("127.0.0.1", False) is True
    assert app_module._auto_open_browser("::1", False) is True
    assert app_module._auto_open_browser("0.0.0.0", False) is False
    assert app_module._auto_open_browser("192.168.1.7", False) is False
    assert app_module._auto_open_browser("127.0.0.1", True) is False


def test_the_browse_root_stops_the_dialog_at_its_boundary(tmp_path):
    """--root confines browsing; above it the parent link disappears."""
    root = tmp_path / "root"
    (root / "inner").mkdir(parents=True)
    (root / "a.xvg").write_text("@ title \"a\"\n0 1\n", encoding="utf-8")

    # This test is about browsing, not about the run directory: keep its runs
    # root inside pytest's tmp tree so a leftover DIT_web_run in the process
    # working directory cannot interfere with the assertion.
    with Harness(
        runs_dir=str(tmp_path / "runs"),
        browse_start=str(root),
        browse_root=str(root),
    ) as app:
        inside = app.client.get("/api/list", params={"path": str(root / "inner"), "kind": "xvg"})
        assert inside.status_code == 200, inside.text
        assert inside.json()["root"] == str(root)
        assert inside.json()["rel"] == "inner"

        top = app.client.get("/api/list", params={"path": str(root), "kind": "xvg"})
        assert top.status_code == 200
        assert top.json()["parent"] is None
        assert [f["name"] for f in top.json()["files"]] == ["a.xvg"]

        outside = app.client.get("/api/list", params={"path": str(tmp_path), "kind": "xvg"})
        assert outside.status_code == 400
        assert "outside root" in outside.json()["error"]


def test_api_list_rejects_a_missing_directory(mounted, tmp_path):
    """A path that is not a directory is refused before any listing."""
    response = mounted.client.get(
        "/api/list", params={"path": str(tmp_path / "gone"), "kind": "xvg"}
    )

    assert response.status_code == 400
    assert response.json()["error"]


def test_an_empty_list_opens_on_the_directory_browsed_last(tmp_path):
    """The server dialog remembers the last directory instead of the start."""
    start = tmp_path / "start"
    last = tmp_path / "last"
    start.mkdir()
    last.mkdir()

    with Harness(runs_dir=str(tmp_path / "runs"), browse_start=str(start)) as app:
        first = app.client.get("/api/list", params={"path": "", "kind": "xvg"})
        assert first.status_code == 200, first.text
        assert first.json()["path"] == os.path.realpath(start)

        browsed = app.client.get("/api/list", params={"path": str(last), "kind": "xvg"})
        assert browsed.status_code == 200, browsed.text

        remembered = app.client.get("/api/list", params={"path": "", "kind": "xvg"})
        assert remembered.status_code == 200
        assert remembered.json()["path"] == os.path.realpath(last)


def test_the_remembered_directory_stays_inside_the_browse_root(tmp_path):
    """--root confines the memory too: an outside directory is ignored."""
    root = tmp_path / "root"
    inner = root / "inner"
    outside = tmp_path / "outside"
    inner.mkdir(parents=True)
    outside.mkdir()

    with Harness(
        runs_dir=str(tmp_path / "runs"),
        browse_start=str(root),
        browse_root=str(root),
    ) as app:
        inside = app.client.get(
            "/api/list", params={"path": str(inner), "kind": "xvg"}
        )
        assert inside.status_code == 200, inside.text
        remembered = app.client.get("/api/list", params={"path": "", "kind": "xvg"})
        assert remembered.json()["path"] == os.path.realpath(inner)

        context = app.app.state.ctx
        app_module._remember_browse_dir(context, str(outside))
        assert context.last_browse_dir == os.path.realpath(inner)

        context.last_browse_dir = os.path.realpath(outside)
        fallback = app.client.get("/api/list", params={"path": "", "kind": "xvg"})
        assert fallback.json()["path"] == os.path.realpath(root)


def test_api_pick_returns_the_chosen_path(mounted, tmp_path, monkeypatch):
    """The native dialog answers with one real absolute path."""
    chosen = tmp_path / "picked.xvg"
    chosen.write_text("@title \"picked\"\n0 1\n", encoding="utf-8")
    monkeypatch.setattr(
        app_module, "pick_file", lambda kind, *, initialdir="": str(chosen)
    )

    response = mounted.client.post("/api/pick", json={"kind": "xvg"})

    assert response.status_code == 200
    assert response.json() == {"path": os.path.realpath(chosen)}


def test_api_pick_reports_a_failed_dialog(mounted, monkeypatch):
    """A headless host is a 400 on the JSON channel, not a hung request."""

    def unavailable(kind, *, initialdir=""):
        raise RuntimeError("no display")

    monkeypatch.setattr(app_module, "pick_file", unavailable)

    response = mounted.client.post("/api/pick", json={"kind": "xvg"})

    assert response.status_code == 400
    assert response.json()["error"] == "no display"


def test_api_pick_opens_on_the_last_directory_and_remembers_the_parent(
    tmp_path, monkeypatch
):
    """The native dialog starts where the user was and remembers a pick."""
    start = tmp_path / "start"
    deep = start / "deep"
    deep.mkdir(parents=True)
    chosen = deep / "picked.xvg"
    chosen.write_text("@title\n0 1\n", encoding="utf-8")
    seen = []

    def fake_pick(kind, *, initialdir=""):
        seen.append(initialdir)
        return str(chosen)

    monkeypatch.setattr(app_module, "pick_file", fake_pick)
    with Harness(runs_dir=str(tmp_path / "runs"), browse_start=str(start)) as app:
        first = app.client.post("/api/pick", json={"kind": "xvg"})
        assert first.status_code == 200
        assert first.json() == {"path": os.path.realpath(chosen)}
        second = app.client.post("/api/pick", json={"kind": "xvg"})
        assert second.status_code == 200

    assert seen == [os.path.realpath(start), os.path.realpath(deep)]


def test_a_cancelled_pick_keeps_the_remembered_directory(tmp_path, monkeypatch):
    """Cancelling the dialog returns no path and does not move the memory."""
    start = tmp_path / "start"
    picked_dir = tmp_path / "picked"
    start.mkdir()
    picked_dir.mkdir()
    chosen = picked_dir / "a.xvg"
    chosen.write_text("@title\n0 1\n", encoding="utf-8")
    answers = [str(chosen), "", ""]
    seen = []

    def fake_pick(kind, *, initialdir=""):
        seen.append(initialdir)
        return answers.pop(0)

    monkeypatch.setattr(app_module, "pick_file", fake_pick)
    with Harness(runs_dir=str(tmp_path / "runs"), browse_start=str(start)) as app:
        app.client.post("/api/pick", json={"kind": "xvg"})
        cancelled = app.client.post("/api/pick", json={"kind": "xvg"})
        assert cancelled.status_code == 200
        assert cancelled.json() == {"path": ""}
        app.client.post("/api/pick", json={"kind": "xvg"})

    assert seen == [
        os.path.realpath(start),
        os.path.realpath(picked_dir),
        os.path.realpath(picked_dir),
    ]


def test_api_pick_never_opens_outside_the_browse_root(tmp_path, monkeypatch):
    """A remembered directory outside --root is neither opened nor recorded."""
    root = tmp_path / "root"
    (root / "inner").mkdir(parents=True)
    outside = tmp_path / "outside"
    outside.mkdir()
    seen = []

    def fake_pick(kind, *, initialdir=""):
        seen.append(initialdir)
        return ""

    monkeypatch.setattr(app_module, "pick_file", fake_pick)
    with Harness(
        runs_dir=str(tmp_path / "runs"),
        browse_start=str(root),
        browse_root=str(root),
    ) as app:
        context = app.app.state.ctx
        context.last_browse_dir = os.path.realpath(outside)
        app.client.post("/api/pick", json={"kind": "xvg"})
        app_module._remember_browse_dir(context, str(outside))
        app.client.post("/api/pick", json={"kind": "xvg"})

    assert seen == [os.path.realpath(root), os.path.realpath(root)]


def _record_picker_run(monkeypatch, stdout=""):
    """Stub the dialog child process and return the argv of every call."""
    calls = []

    def fake_run(argv, **kwargs):
        calls.append(argv)
        return types.SimpleNamespace(returncode=0, stdout=stdout, stderr="")

    monkeypatch.setattr(app_module.picker.subprocess, "run", fake_run)
    return calls


def test_the_picker_script_quotes_the_opening_directory(tmp_path, monkeypatch):
    """A real directory with spaces and a quote stays a valid string literal."""
    odd = tmp_path / "it's a  odd dir"
    odd.mkdir()
    calls = _record_picker_run(monkeypatch, stdout=str(tmp_path / "picked.xvg"))

    picked = app_module.picker.pick_file("xvg", initialdir=str(odd))

    assert picked == str(tmp_path / "picked.xvg")
    script = calls[0][2]
    assert "initialdir=" + repr(str(odd)) in script
    compile(script, "<dialog>", "exec")


def test_the_picker_script_escapes_a_backslash_in_the_directory(monkeypatch):
    """A backslash in the name stays escaped in the generated source.

    POSIX allows a backslash in a file name and Windows does not, so the quoting
    is checked without touching the disk: only the generated source matters.
    """
    odd = "it's a \\ odd dir"
    monkeypatch.setattr(app_module.picker.os.path, "isdir", lambda _path: True)

    script = app_module.picker._script("xvg", initialdir=odd)

    assert "initialdir=" + repr(odd) in script
    compile(script, "<dialog>", "exec")


def test_the_picker_keeps_tk_default_without_a_usable_directory(tmp_path, monkeypatch):
    """No directory, or a missing one, leaves the dialog to Tk's default."""
    calls = _record_picker_run(monkeypatch)

    app_module.picker.pick_file("xvg")
    app_module.picker.pick_file("xvg", initialdir=str(tmp_path / "gone"))

    assert len(calls) == 2
    for argv in calls:
        assert "initialdir" not in argv[2]


def test_upload_stores_a_copy_below_the_runs_root(mounted):
    """The uploaded bytes land under ``<runs>/uploads`` and come back absolute."""
    response = mounted.client.post(
        "/api/upload", files={"file": ("a.xvg", b"@title\n0 1\n", "text/plain")}
    )

    assert response.status_code == 200, response.text
    uploaded = response.json()["paths"][0]
    assert _inside(uploaded, Path(mounted.runs_dir) / app_module.UPLOAD_DIR_NAME)
    assert Path(uploaded).read_bytes() == b"@title\n0 1\n"


def test_upload_rejects_an_unsupported_suffix(mounted):
    """Only the suffix families a web command reads are accepted."""
    response = mounted.client.post(
        "/api/upload", files={"file": ("a.txt", b"x", "text/plain")}
    )

    assert response.status_code == 400
    assert ".xvg" in response.json()["error"]


def test_upload_is_refused_before_the_multipart_is_parsed(mounted, monkeypatch):
    """An oversized Content-Length answers 413 before any part is buffered."""
    monkeypatch.setattr(app_module, "MAX_UPLOAD_BYTES", 16)
    response = mounted.client.post(
        "/api/upload",
        files={"file": ("a.xvg", b"@title\n0 1\n" * 10, "text/plain")},
    )

    assert response.status_code == 413
    assert response.json()["error"]
    assert not (
        Path(mounted.runs_dir) / app_module.UPLOAD_DIR_NAME
    ).exists()


def test_uploaded_copies_disappear_with_the_runs_root(runs_dir):
    """The upload directory is inside the tree the lifespan removes."""
    with Harness(runs_dir) as harness:
        response = harness.client.post(
            "/api/upload", files={"file": ("a.xvg", b"x", "text/plain")}
        )
        uploaded = response.json()["paths"][0]
        runs = Path(harness.runs_dir)
        assert _inside(uploaded, runs / app_module.UPLOAD_DIR_NAME)
        assert Path(uploaded).is_file()

    assert not Path(uploaded).exists()
    assert not runs.exists()


# --------------------------------------------------------------------------- #
# GET /chart/{job_id}
# --------------------------------------------------------------------------- #


def test_chart_serves_the_first_image_of_a_job(mounted):
    """The figure lands on ``/chart`` with ``no-store`` and the PNG type."""
    job = mounted.render_and_wait(_xvg_render())
    _write_png(job)

    response = mounted.client.get(f"/chart/{job.id}")

    assert response.status_code == 200
    assert response.content.startswith(b"\x89PNG\r\n\x1a\n")
    assert response.headers["content-type"] == "image/png"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["cache-control"] == "no-store"


def test_chart_is_a_404_without_an_image(mounted):
    """A job that produced no image has nothing to serve."""
    job = mounted.render_and_wait(_xvg_render())

    response = mounted.client.get(f"/chart/{job.id}")

    assert response.status_code == 404


def test_chart_of_an_unknown_job_is_a_404(mounted):
    """A stale job id never reaches the file system."""
    response = mounted.client.get("/chart/deadbeef")

    assert response.status_code == 404


def test_chart_ignores_text_artifacts(mounted):
    """A ``-csv`` table is not a figure, so it is not served on ``/chart``."""
    job = mounted.render_and_wait(_xvg_render())
    (job.run_dir / "xvg_show.csv").write_text("a,b\n", encoding="utf-8")

    assert mounted.client.get(f"/chart/{job.id}").status_code == 404


def test_chart_serves_the_first_of_several_images(mounted):
    """Without ``name`` the first image in path order stays the default."""
    job = mounted.render_and_wait(_xvg_render())
    first = _write_png(job)
    _write_png(job, "xvg_show_2.png", b"\x89PNG\r\n\x1a\nsecond")

    response = mounted.client.get(f"/chart/{job.id}")

    assert response.status_code == 200
    assert response.content == first.read_bytes()
    assert response.headers["content-type"] == "image/png"
    assert response.headers["cache-control"] == "no-store"


def test_chart_serves_an_image_by_its_relative_path(mounted):
    """``?name=`` serves exactly the named image of this job."""
    job = mounted.render_and_wait(_xvg_render())
    _write_png(job)
    second = b"\x89PNG\r\n\x1a\nsecond"
    _write_png(job, "xvg_show_2.png", second)

    response = mounted.client.get(
        f"/chart/{job.id}", params={"name": "xvg_show_2.png"}
    )

    assert response.status_code == 200
    assert response.content == second
    assert response.headers["content-type"] == "image/png"
    assert response.headers["cache-control"] == "no-store"


def test_chart_by_name_is_a_404_for_an_unknown_name(mounted):
    """Only an artifact of this job can be fetched: an unknown name is a 404."""
    job = mounted.render_and_wait(_xvg_render())
    _write_png(job)

    response = mounted.client.get(
        f"/chart/{job.id}", params={"name": "missing.png"}
    )

    assert response.status_code == 404


def test_chart_by_name_rejects_traversal(mounted):
    """``..`` is not an artifact name, so it never reaches the file system."""
    job = mounted.render_and_wait(_xvg_render())
    _write_png(job)

    response = mounted.client.get(
        f"/chart/{job.id}", params={"name": "../secret.png"}
    )

    assert response.status_code == 404


def test_chart_by_name_rejects_a_text_artifact(mounted):
    """``run.log`` exists but is not an image, so the whitelist excludes it."""
    job = mounted.render_and_wait(_xvg_render())
    _write_png(job)
    assert (job.run_dir / "run.log").is_file()

    response = mounted.client.get(
        f"/chart/{job.id}", params={"name": "run.log"}
    )

    assert response.status_code == 404


# --------------------------------------------------------------------------- #
# Job API, cancel and download
# --------------------------------------------------------------------------- #


def test_job_api_keeps_its_response_shape(mounted):
    """The polling client relies on these seven keys."""
    job = mounted.render_and_wait(_xvg_render())

    payload = mounted.client.get(f"/api/job/{job.id}?since=0").json()

    assert set(payload) == {
        "status",
        "returncode",
        "elapsed",
        "lines",
        "next",
        "artifacts",
        "error",
    }
    assert payload["status"] in ("done", "failed")
    assert "Info -> fake run" in payload["lines"]


def test_job_api_returns_only_the_new_lines(mounted):
    """``since`` yields the delta and the cursor to poll with next time."""
    job = mounted.render_and_wait(_xvg_render())

    first = mounted.client.get(f"/api/job/{job.id}?since=0").json()
    second = mounted.client.get(f"/api/job/{job.id}?since={first['next']}").json()

    assert second["lines"] == []
    assert second["next"] == first["next"]


def test_job_api_unknown_job_is_json(mounted):
    """The API prefix always answers JSON, even for a missing job."""
    response = mounted.client.get("/api/job/deadbeef")

    assert response.status_code == 404
    assert response.json()["error"]


def test_jobs_api_is_empty_before_the_first_run(mounted):
    """The history starts empty, and the list itself is never cached."""
    response = mounted.client.get("/api/jobs")

    assert response.status_code == 200
    assert response.json() == {"jobs": []}
    assert response.headers["cache-control"] == "no-store"


def test_jobs_api_lists_two_runs_newest_first(mounted):
    """Two kept jobs come back newest first with their state and timing."""
    first = mounted.render_and_wait(_xvg_render())
    second = mounted.render_and_wait(_xvg_render(values={"title": "second"}))

    payload = mounted.client.get("/api/jobs").json()

    assert [entry["job_id"] for entry in payload["jobs"]] == [second.id, first.id]
    for entry in payload["jobs"]:
        assert set(entry) == {
            "job_id",
            "command",
            "status",
            "started",
            "elapsed",
            "returncode",
            "images",
            "interactives",
            "artifacts",
        }
        assert entry["interactives"] == []
        assert entry["command"] == "xvg_show"
        assert entry["status"] == "done"
        assert entry["returncode"] == 0
        # ``started`` is Unix seconds; ``elapsed`` is the measured duration.
        assert isinstance(entry["started"], float)
        assert 0 < entry["started"] <= time.time()
        assert isinstance(entry["elapsed"], float)


def test_jobs_api_filters_images_out_of_the_scanned_artifacts(mounted):
    """Images and artifacts are read from the run directory, never from a path."""
    job = mounted.render_and_wait(_xvg_render())
    _write_png(job)
    (job.run_dir / "notes.txt").write_text("hello", encoding="utf-8")

    entry = mounted.client.get("/api/jobs").json()["jobs"][0]

    assert entry["job_id"] == job.id
    assert entry["images"] == [
        {"name": "xvg_show.png", "rel_path": "xvg_show.png"}
    ]
    kinds = {item["name"]: item["kind"] for item in entry["artifacts"]}
    assert kinds["xvg_show.png"] == "image"
    assert kinds["notes.txt"] == "text"
    assert core.RUN_LOG_NAME not in kinds
    for item in entry["artifacts"]:
        assert set(item) == {"name", "rel_path", "size", "kind"}
        assert item["size"] > 0


def test_jobs_api_lists_html_artifacts_as_interactives(mounted):
    """The history exposes the plotly pages separately from the images."""
    response = mounted.render(_xvg_render(engine="plotly"))
    assert response.status_code == 200, response.text
    job = mounted.settle(response.json()["job_id"])
    (job.run_dir / "xvg_show.html").write_text("<html/>", encoding="utf-8")

    entry = mounted.client.get("/api/jobs").json()["jobs"][0]

    assert entry["job_id"] == job.id
    assert entry["images"] == []
    assert entry["interactives"] == [
        {"name": "xvg_show.html", "rel_path": "xvg_show.html"}
    ]
    kinds = {item["name"]: item["kind"] for item in entry["artifacts"]}
    assert kinds["xvg_show.html"] == "html"


def test_job_log_serves_the_full_run_log(mounted):
    """``/log`` returns run.log as uncached plain text."""
    job = mounted.render_and_wait(_xvg_render())
    log_path = job.run_dir / core.RUN_LOG_NAME
    for _ in range(500):
        if "# exit:" in log_path.read_text(encoding="utf-8"):
            break
        time.sleep(0.01)

    response = mounted.client.get(f"/api/job/{job.id}/log")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/plain")
    assert response.headers["cache-control"] == "no-store"
    text = response.text
    assert "# command: xvg_show" in text
    assert "Info -> fake run" in text
    assert "# exit: 0 status: done" in text
    assert text == log_path.read_text(encoding="utf-8")


def test_job_log_of_an_unknown_job_is_a_404(mounted):
    """An unknown id never reaches the file system."""
    response = mounted.client.get("/api/job/deadbeef/log")

    assert response.status_code == 404
    assert response.json()["error"]


def test_job_log_is_a_404_when_the_file_is_missing(mounted):
    """A job whose run directory lost its log has nothing to serve."""
    job = mounted.render_and_wait(_xvg_render())
    (job.run_dir / core.RUN_LOG_NAME).unlink()

    response = mounted.client.get(f"/api/job/{job.id}/log")

    assert response.status_code == 404


def test_cancel_stops_the_running_job(runs_dir):
    """The cancel route still retires an active job (the UI has no button)."""
    with Harness(runs_dir, spawn=FakeSpawn(BlockingProcess)) as harness:
        job_id = harness.render(_xvg_render()).json()["job_id"]
        process = harness.spawn.processes[0]

        payload = harness.client.post(f"/api/job/{job_id}/cancel").json()
        process.release()

        assert payload["ok"] is True
        assert harness.job(job_id).status == "cancelled"
        assert process.terminated is True


def test_download_serves_an_artifact_immutably(mounted):
    """Produced files stay downloadable, with the immutable cache policy."""
    job = mounted.render_and_wait(_xvg_render())
    (job.run_dir / "table.csv").write_bytes(b"a,b\n1,2\n")

    response = mounted.client.get(f"/download/{job.id}/table.csv")

    assert response.status_code == 200
    assert response.content == b"a,b\n1,2\n"
    assert "attachment" in response.headers["content-disposition"]
    assert response.headers["cache-control"] == (
        "private, max-age=31536000, immutable"
    )


def test_download_rejects_traversal(mounted):
    """``..`` never reaches the file system: plain text channel refuses it."""
    job = mounted.render_and_wait(_xvg_render())

    response = mounted.client.get(f"/download/{job.id}/%2E%2E%2Frun.log")

    assert response.status_code == 400
    assert "text/plain" in response.headers["content-type"]


# --------------------------------------------------------------------------- #
# Headers and error channels
# --------------------------------------------------------------------------- #


def test_security_headers_are_present(mounted):
    """Every response carries the sandboxing headers, byte for byte."""
    for path in ("/", "/api/job/deadbeef"):
        response = mounted.client.get(path)
        for name, value in SECURITY_HEADER_EXPECTATIONS.items():
            assert response.headers[name] == value, (path, name)


def test_cache_control_depends_on_the_prefix(mounted):
    """Assets revalidate, pages never cache, artifacts are immutable."""
    page = mounted.client.get("/")
    api = mounted.client.get("/api/job/deadbeef")
    asset = mounted.client.get("/static/app.css")
    job = mounted.render_and_wait(_xvg_render())
    _write_png(job)
    chart = mounted.client.get(f"/chart/{job.id}")

    assert page.headers["cache-control"] == "no-store"
    assert api.headers["cache-control"] == "no-store"
    assert asset.headers["cache-control"] == "no-cache"
    assert chart.headers["cache-control"] == "no-store"


def test_page_404_uses_the_html_channel(mounted):
    """An unknown page renders the error template."""
    response = mounted.client.get("/nope")

    assert response.status_code == 404
    assert "text/html" in response.headers["content-type"]


def test_api_404_uses_the_json_channel(mounted):
    """An unknown API path answers JSON with an ``error`` key."""
    response = mounted.client.get("/api/nope")

    assert response.status_code == 404
    assert response.json()["error"] == "Not Found"
    assert "text/html" not in response.headers["content-type"]


def test_download_404_uses_the_plain_text_channel(mounted):
    """A missing artifact stays in the plain text channel."""
    job = mounted.render_and_wait(_xvg_render())

    response = mounted.client.get(f"/download/{job.id}/absent.png")

    assert response.status_code == 404
    assert "text/plain" in response.headers["content-type"]


def test_unexpected_error_uses_the_page_channel(runs_dir):
    """A crashing page handler answers the error template, without a traceback."""

    def boom():
        raise RuntimeError("boom")

    application = app_module.create_app(runs_dir=runs_dir, spawn=FakeSpawn())
    application.add_api_route("/boom", boom)

    with TestClient(application, raise_server_exceptions=False) as client:
        response = client.get("/boom")

    assert response.status_code == 500
    assert "text/html" in response.headers["content-type"]
    assert "internal error" in response.text
    assert "Traceback" not in response.text


def test_token_guard_requires_the_token(runs_dir):
    """A token protected application refuses requests that do not carry it."""
    application = app_module.create_app(
        runs_dir=runs_dir, spawn=FakeSpawn(), token="s3cret"
    )

    with TestClient(application) as client:
        refused = client.get("/")
        allowed = client.get("/?token=s3cret")

    assert refused.status_code == 401
    assert allowed.status_code == 200


# --------------------------------------------------------------------------- #
# Invariants
# --------------------------------------------------------------------------- #


def test_get_pages_start_no_process_and_write_nothing(mounted, workspace):
    """INV-5: browsing never spawns a job and never touches the workspace."""
    before = _tree_snapshot(workspace)
    pages = (
        "/",
        "/?command=xvg_show",
        "/?command=xpm_show",
        "/?command=xvg_compare",
        "/static/app.css",
        "/static/app.js",
    )

    for path in pages:
        assert mounted.client.get(path).status_code == 200, path

    assert mounted.spawn.calls == []
    assert _tree_snapshot(workspace) == before


def test_a_page_load_never_draws_anything(mounted):
    """Switching command is not a request to draw: only the button draws."""
    before = _tree_snapshot(str(mounted.runs_dir))

    for query in (
        "?command=xvg_show",
        "?command=xvg_compare",
        "?command=xvg_ave_bar",
        "?command=xpm_show",
    ):
        assert mounted.page(query).status_code == 200, query

    assert mounted.spawn.calls == []
    assert _tree_snapshot(str(mounted.runs_dir)) == before


def test_a_finished_run_leaves_the_workspace_untouched(mounted, workspace):
    """Output of a run goes to its run directory, never to the workspace."""
    before = _tree_snapshot(workspace)

    mounted.render_and_wait(_xvg_render())

    assert _tree_snapshot(workspace) == before


def test_the_old_console_template_is_not_a_required_asset():
    """``console.html`` is no longer loaded, required or referenced."""
    source = Path(app_module.__file__).read_text(encoding="utf-8")

    assert "console.html" not in source
    assert "console.html" not in app_module.REQUIRED_TEMPLATES
    assert (app_module.TEMPLATE_DIR / "workbench.html").is_file()


def test_the_console_route_shape_is_gone(mounted):
    """The three state wizard routes are removed and answer 404."""
    for path in ("/f/xvg/gyrate.xvg", "/j/deadbeef", "/x/form?command=xvg_show",
                 "/templates/console.html"):
        response = mounted.client.get(path)
        assert response.status_code == 404, path


def test_app_module_ships_no_markup_of_its_own(mounted):
    """HTML lives in the templates only; the transport renders, never defines."""
    source = Path(app_module.__file__).read_text(encoding="utf-8")

    assert "{% extends" not in source
    assert "<aside" not in source
    assert "<pre" not in source
    assert "<img" not in source


def test_missing_template_is_reported_as_a_broken_install(runs_dir, monkeypatch):
    """A template-less install fails loudly instead of falling back to a UI."""
    empty = tempfile.mkdtemp(prefix="dit-web-no-templates-")
    monkeypatch.setattr(app_module, "TEMPLATE_DIR", Path(empty))

    with pytest.raises(RuntimeError, match="missing template"):
        app_module.create_app(runs_dir=runs_dir, spawn=FakeSpawn())


# --------------------------------------------------------------------------- #
# Assets: the design system survives the rewrite
# --------------------------------------------------------------------------- #


def test_stylesheet_keeps_the_design_tokens():
    """The three column layout reuses the design tokens, not a new palette."""
    css = (app_module.STATIC_DIR / "app.css").read_text(encoding="utf-8")

    for token in (
        "--bg: #f6f7f9",
        "--accent: #4f46e5",
        "--accent-soft: #eef2ff",
        "--radius: 12px",
        "--surface-2: #fbfbfd",
    ):
        assert token in css, token
    assert "grid-template-columns: 170px minmax(0, 1fr) 320px" in css


def test_the_chart_image_fits_inside_a_fixed_height_card():
    """A large figure scales down instead of stretching the page."""
    css = (app_module.STATIC_DIR / "app.css").read_text(encoding="utf-8")
    image = _css_rule(css, ".chart-img")
    card = _css_rule(css, ".chart-card")

    assert "max-height" in image
    assert "object-fit: contain" in image
    assert "height: clamp(" in card


def test_stylesheet_falls_back_to_one_column_on_narrow_screens():
    """≤1100px stacks the three columns instead of hiding one behind a drawer."""
    css = (app_module.STATIC_DIR / "app.css").read_text(encoding="utf-8")

    assert "@media (max-width: 1100px)" in css
    assert ".workbench { display: block; }" in css


def test_script_draws_only_on_click():
    """The client has no queue and no render on page load."""
    script = (app_module.STATIC_DIR / "app.js").read_text(encoding="utf-8")

    assert "function draw" in script
    assert "renderBtn" in script
    assert re.search(r"button\.addEventListener\('click', draw\)", script)
    assert "/api/render" in script
    assert "/api/job/" in script
    assert "/chart/" in script
    assert "/x/params" not in script
    # the inspect debounce is not a redraw timer: loading the page never draws.
    assert "setTimeout(draw" not in script
    assert "draw(" not in _function_body(script, "boot")


# --------------------------------------------------------------------------- #
# The DIT_web_run lifecycle
# --------------------------------------------------------------------------- #


def test_runs_root_lives_in_the_start_up_directory(tmp_path, monkeypatch):
    """The scratch root is ``<cwd>/DIT_web_run``, created when the app is built."""
    start = tmp_path / "start"
    start.mkdir()
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.chdir(start)

    application = app_module.create_app(browse_start=str(work), spawn=FakeSpawn())

    runs = Path(application.state.runs_root)
    assert runs == Path(os.path.realpath(str(start / app_module.RUNS_DIR_NAME)))
    assert runs.is_dir()
    assert (runs / app_module.RUN_MARKER_NAME).is_file()


def test_a_second_app_reuses_the_same_cwd(tmp_path, monkeypatch):
    """``Path.cwd()`` is read once per application, never at request time."""
    start = tmp_path / "start"
    start.mkdir()
    monkeypatch.chdir(start)
    first = app_module.create_app(spawn=FakeSpawn())
    monkeypatch.chdir(tmp_path)

    second = app_module.create_app(spawn=FakeSpawn())

    assert Path(first.state.runs_root) != Path(second.state.runs_root)
    assert Path(second.state.runs_root) == Path(
        os.path.realpath(str(tmp_path / app_module.RUNS_DIR_NAME))
    )


def test_start_up_clears_the_leftovers_of_an_interrupted_session(tmp_path, monkeypatch):
    """A leftover of a crashed session is wiped before anything renders."""
    start = tmp_path / "start"
    start.mkdir()
    monkeypatch.chdir(start)
    runs = start / app_module.RUNS_DIR_NAME
    (runs / "deadbeef").mkdir(parents=True)
    (runs / app_module.RUN_MARKER_NAME).write_text("0\n", encoding="utf-8")
    (runs / "deadbeef" / "xvg_show.png").write_bytes(b"old")

    application = app_module.create_app(spawn=FakeSpawn())

    assert not (runs / "deadbeef").exists()
    assert (runs / app_module.RUN_MARKER_NAME).is_file()
    assert Path(application.state.runs_root) == Path(
        os.path.realpath(str(runs))
    )


def test_start_up_refuses_a_directory_it_did_not_create(tmp_path, monkeypatch):
    """A non-empty ``--runs`` target without the marker is never wiped."""
    start = tmp_path / "start"
    start.mkdir()
    monkeypatch.chdir(start)
    foreign = start / app_module.RUNS_DIR_NAME
    foreign.mkdir()
    keep = foreign / "precious.txt"
    keep.write_text("do not delete", encoding="utf-8")

    with pytest.raises(RuntimeError, match="marker"):
        app_module.create_app(spawn=FakeSpawn())

    assert keep.read_text(encoding="utf-8") == "do not delete"


def test_shutdown_removes_the_whole_runs_tree(tmp_path, monkeypatch):
    """The lifespan exits with no DIT_web_run left behind, runs and all."""
    start = tmp_path / "start"
    start.mkdir()
    monkeypatch.chdir(start)

    with Harness(None) as harness:
        runs = Path(harness.runs_dir)
        assert runs.is_dir()
        (runs / "leftover").mkdir()
        (runs / "leftover" / "table.csv").write_text("a,b\n", encoding="utf-8")

    assert not runs.exists()


def test_start_up_fails_when_the_directory_cannot_be_written(
    tmp_path, monkeypatch
):
    """Not writable is reported at start up, not when the user clicks Draw."""
    start = tmp_path / "start"
    start.mkdir()
    monkeypatch.chdir(start)

    def denied(*_args, **_kwargs):
        raise OSError("denied by the test")

    monkeypatch.setattr(Path, "write_text", denied)

    with pytest.raises(RuntimeError, match="current directory is not writable"):
        app_module.create_app(spawn=FakeSpawn())


def test_serve_exits_non_zero_when_the_runs_root_is_unusable(
    tmp_path, monkeypatch
):
    """`dit web` prints the reason and leaves with a non zero status."""
    start = tmp_path / "start"
    start.mkdir()
    monkeypatch.chdir(start)
    foreign = start / app_module.RUNS_DIR_NAME
    foreign.mkdir()
    (foreign / "precious.txt").write_text("do not delete", encoding="utf-8")

    with pytest.raises(SystemExit) as exit_info:
        app_module.serve(["--no-browser", "--port", "0"])

    assert exit_info.value.code != 0
    assert "dit web:" in str(exit_info.value.code)
    assert (foreign / "precious.txt").is_file()


def test_shutdown_refuses_to_remove_an_unmarked_directory(tmp_path):
    """The marker guard is the last line of defence before ``rmtree``."""
    foreign = tmp_path / "not-ours"
    foreign.mkdir()
    keep = foreign / "precious.txt"
    keep.write_text("do not delete", encoding="utf-8")

    app_module._remove_runs_root(foreign)

    assert keep.read_text(encoding="utf-8") == "do not delete"


def test_nothing_is_written_outside_the_runs_root(tmp_path, monkeypatch, workspace):
    """Zero spill: no home directory entry, no workspace entry, only DIT_web_run."""
    home = tmp_path / "home"
    home.mkdir()
    start = tmp_path / "start"
    start.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.chdir(start)
    before_home = _tree_snapshot(home)
    before_workspace = _tree_snapshot(workspace)

    with Harness(None, browse_start=workspace) as harness:
        runs = Path(harness.runs_dir)
        assert runs == Path(
            os.path.realpath(str(start / app_module.RUNS_DIR_NAME))
        )
        job = harness.render_and_wait(_xvg_render())
        _write_png(job)
        assert harness.client.get(f"/chart/{job.id}").status_code == 200
        assert _inside(job.run_dir, runs)
        assert (runs / app_module.RUN_MARKER_NAME).is_file()

    assert not runs.exists()
    assert _tree_snapshot(home) == before_home
    assert _tree_snapshot(workspace) == before_workspace


# --------------------------------------------------------------------------- #
# Lifespan and `dit web` wiring
# --------------------------------------------------------------------------- #


def test_lifespan_stops_a_running_job(runs_dir):
    """Leaving the application context terminates the active job."""
    with Harness(runs_dir, spawn=FakeSpawn(BlockingProcess)) as harness:
        job_id = harness.render(_xvg_render()).json()["job_id"]
        process = harness.spawn.processes[0]

    process.release()

    assert harness.job(job_id).status == "cancelled"
    assert process.terminated is True


def test_web_help_is_parsed_by_the_app_module(capsys):
    """`dit web -h` is parsed by the app module, not by ``Parameters``."""
    with pytest.raises(SystemExit) as exit_info:
        app_module.serve(["-h"])

    assert exit_info.value.code == 0
    printed = capsys.readouterr().out
    assert "--port" in printed
    assert "--root" in printed
    assert "--runs" in printed


def test_web_help_says_root_only_confines_the_browser(capsys):
    """``--root`` is a browser boundary, not a restriction on typed paths."""
    with pytest.raises(SystemExit):
        app_module.serve(["-h"])

    printed = capsys.readouterr().out
    flat = " ".join(printed.split())
    assert "hand typed or pasted absolute paths are not restricted" in flat


def test_web_is_not_a_dit_command():
    """``web`` stays out of ``COMMANDS``, which lists the 27 CLI commands."""
    with open(os.path.join(SRC_PATH, "DIT.py"), "r", encoding="utf-8") as handle:
        text = handle.read()

    assert 'if len(sys.argv) > 1 and sys.argv[1] == "web":' in text
    assert len(COMMANDS) == 27
    assert "web" not in COMMANDS


def test_web_dependencies_check_the_upload_parser():
    """``dit web`` must also verify python-multipart (import name ``multipart``)."""
    with open(os.path.join(SRC_PATH, "DIT.py"), "r", encoding="utf-8") as handle:
        text = handle.read()

    declared = text.split("WEB_DEPENDENCIES = ", 1)[1].split("\n", 1)[0]
    assert '"multipart"' in declared
    assert 'importlib.util.find_spec(name)' in text


def test_port_probe_reports_a_busy_port():
    """The port scanner skips a port that is already bound."""
    with socket.socket() as busy:
        busy.bind(("127.0.0.1", 0))
        busy.listen(1)
        port = busy.getsockname()[1]

        assert app_module._port_free("127.0.0.1", port) is False
        assert app_module._free_port("127.0.0.1", port) > port


def test_an_ephemeral_port_is_reported_as_a_real_number():
    """``--port 0`` announces a URL that actually listens, not ``:0``."""
    port = app_module._free_port("127.0.0.1", 0)

    assert port > 0
    assert app_module._port_free("127.0.0.1", port) is True


def test_loopback_detection_matches_the_bind_names():
    """Only the loopback spellings skip the token requirement."""
    for host in ("127.0.0.1", "localhost", "::1"):
        assert app_module._is_loopback(host) is True
    for host in ("0.0.0.0", "192.168.1.5"):
        assert app_module._is_loopback(host) is False


# --------------------------------------------------------------------------- #
# Plain commands: page shape, render path and the new input kinds
# --------------------------------------------------------------------------- #

PLAIN_COMMANDS = (
    "xpm2csv",
    "xpm2dat",
    "xvg_ave",
    "xvg_combine",
    "xvg_energy_compute",
    "xpm_diff",
    "xpm_merge",
    "ndx_show",
    "find_center",
    "dssp",
    "dccm_ascii",
    "ndx_add",
    "ndx_split",
    "mdp_gen",
    "show_style",
)


@pytest.mark.parametrize("command", PLAIN_COMMANDS)
def test_every_plain_command_renders_a_workbench_page(mounted, command):
    """Every plain command is a real page, never a 404 or a template error."""
    response = mounted.client.get("/?command=" + command)

    assert response.status_code == 200, response.text


@pytest.mark.parametrize(
    "command",
    (
        "xvg_ave",
        "xvg_combine",
        "xvg_energy_compute",
        "xpm_diff",
        "xpm_merge",
        "ndx_show",
        "xpm2csv",
        "xpm2dat",
        "show_style",
        "find_center",
        "dssp",
        "dccm_ascii",
        "ndx_add",
        "ndx_split",
    ),
)
def test_a_text_command_shows_text_output_and_no_chart(mounted, command):
    """A plain command hides the chart card and shows the log pane instead."""
    html = mounted.page("?command=" + command).text

    assert 'id="textOutput"' in html
    assert 'id="textEmpty"' in html
    assert 'id="chartCard"' not in html
    assert 'id="chartImg"' not in html
    assert 'id="chartGallery"' not in html
    assert 'id="formatSelect"' not in html


def test_ndx_show_accepts_several_index_files(mounted):
    """``ndx_show`` loops over ``-f``, so the page grows multiple rows."""
    html = mounted.page("?command=ndx_show").text

    assert 'data-kind="ndx"' in html
    assert 'data-multi-file="1"' in html
    assert 'id="addFile"' in html
    assert "Drop .ndx files here" in html
    assert 'id="columnsPanel"' in html


def test_mdp_gen_has_no_file_area_and_lists_the_templates(mounted):
    """``input_kind="none"``: no path rows, and ``-o`` is the template choice."""
    html = mounted.page("?command=mdp_gen").text

    assert 'id="dropzone"' not in html
    assert 'id="pathRows"' not in html
    assert 'data-needs-files="0"' in html
    assert 'id="textOutput"' in html
    assert 'name="output"' in html
    assert 'value="nvt.mdp"' in html
    assert "<select" in html


def test_mdp_gen_reports_an_empty_template_catalogue(mounted, monkeypatch):
    """A missing data/mdps tree becomes a page level notice, not a silent select."""
    monkeypatch.setitem(core.COMMANDS, "mdp_gen", core.mdp_gen_spec(()))
    html = mounted.page("?command=mdp_gen").text

    assert 'id="pageNotice"' in html
    assert app_module.NO_MDP_TEMPLATES in html
    assert 'value="nvt.mdp"' not in html


def test_xpm2csv_render_builds_the_server_owned_output(mounted, runs_dir):
    """The fake runner records the argv; the output stays inside the run dir."""
    response = mounted.render(
        {
            "command": "xpm2csv",
            "files": [_fixture("xpm", "gibbs.xpm")],
            "values": {"xlabel": "PC1", "xshrink": "0.001"},
        }
    )

    assert response.status_code == 200, response.text
    payload = response.json()
    argv = payload["argv"]
    assert argv[0] == "xpm2csv"
    assert "-ns" not in argv and "-eg" not in argv
    assert argv[argv.index("-x") + 1] == "PC1"
    assert argv[argv.index("-xs") + 1] == "0.001"
    assert argv.count("-o") == 1
    target = argv[argv.index("-o") + 1]
    assert os.path.basename(target) == "dit_gibbs.csv"
    assert _inside(target, runs_dir)

    job = mounted.settle(payload["job_id"])
    assert _inside(target, job.run_dir)
    assert list(Path(job.run_dir).glob("*.mplstyle")) == []
    assert _inside(mounted.spawn.calls[0][1]["cwd"], runs_dir)

    (job.run_dir / "dit_gibbs.csv").write_text("x,y,z\n1,2,3\n", encoding="utf-8")
    artifacts = mounted.client.get(f"/api/job/{job.id}").json()["artifacts"]
    kinds = {item["name"]: item["kind"] for item in artifacts}
    assert kinds["dit_gibbs.csv"] == "text"
    download = mounted.client.get(f"/download/{job.id}/dit_gibbs.csv")
    assert download.status_code == 200
    assert download.text.startswith("x,y,z")


def test_xvg_ave_render_keeps_the_result_on_stdout(mounted, runs_dir):
    """No ``-o`` is invented: the table stays in the job log."""
    files = [_fixture("xvg", "gyrate.xvg"), _fixture("xvg", "rmsd.xvg")]
    response = mounted.render(
        {"command": "xvg_ave", "files": files, "values": {"begin": "10"}}
    )

    assert response.status_code == 200, response.text
    argv = response.json()["argv"]
    assert argv[0] == "xvg_ave"
    assert "-ns" not in argv and "-eg" not in argv
    assert argv[argv.index("-f") + 1: argv.index("-f") + 3] == files
    assert argv[argv.index("-b") + 1] == "10"
    assert "-o" not in argv

    job = mounted.settle(response.json()["job_id"])
    assert list(Path(job.run_dir).glob("*.mplstyle")) == []
    assert mounted.client.get(f"/api/job/{job.id}").json()["artifacts"] == []


def test_ndx_show_render_accepts_the_ndx_suffix(mounted):
    response = mounted.render(
        {
            "command": "ndx_show",
            "files": [_fixture("ndx", "hbond.ndx")],
            "values": {},
        }
    )

    assert response.status_code == 200, response.text
    argv = response.json()["argv"]
    assert argv[0] == "ndx_show"
    assert argv[1] == "-f"
    assert argv[2] == os.path.realpath(_fixture("ndx", "hbond.ndx"))
    assert "-ns" not in argv and "-eg" not in argv and "-o" not in argv


def test_mdp_gen_render_needs_no_input_file(mounted):
    """The empty file list is valid for an ``input_kind="none"`` command."""
    response = mounted.render(
        {"command": "mdp_gen", "files": [], "values": {"output": "nvt.mdp"}}
    )

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["argv"] == ["mdp_gen", "-o", "nvt.mdp"]

    job = mounted.settle(payload["job_id"])
    assert list(Path(job.run_dir).glob("*.mplstyle")) == []
    (job.run_dir / "nvt.mdp").write_text("integrator = md\n", encoding="utf-8")
    artifacts = mounted.client.get(f"/api/job/{job.id}").json()["artifacts"]
    assert {item["name"] for item in artifacts} == {"nvt.mdp"}


def test_mdp_gen_rejects_a_template_it_did_not_offer(mounted):
    response = mounted.render(
        {"command": "mdp_gen", "files": [], "values": {"output": "nope.mdp"}}
    )

    assert response.status_code == 400
    errors = response.json()["errors"]
    assert [error["field"] for error in errors] == ["output"]
    assert mounted.spawn.calls == []


def test_a_plain_command_ignores_the_unused_format_member(mounted):
    """``format`` only describes an image; it must not reject a text run."""
    response = mounted.render(
        {
            "command": "xvg_ave",
            "files": [_fixture("xvg", "gyrate.xvg")],
            "format": "jpeg",
            "values": {},
        }
    )

    assert response.status_code == 200, response.text


def test_inspect_accepts_an_ndx_file_without_reading_columns(mounted):
    """``inspect.py`` does not parse an ndx; it reports the kind and no error."""
    response = mounted.client.post(
        "/api/inspect",
        json={"command": "ndx_show", "files": [_fixture("ndx", "hbond.ndx")]},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["kind"] == "ndx"
    assert payload["columns_mode"] == "none"
    assert payload["errors"] == []
    assert payload["files"][0]["columns"] == []
    assert payload["files"][0]["name"] == "hbond.ndx"


def test_api_list_offers_ndx_files(mounted, tmp_path):
    """The browse dialog kind filter follows ``INPUT_SUFFIXES``."""
    root = tmp_path / "browse-ndx"
    root.mkdir()
    (root / "index.ndx").write_text("[ system ]\n1 2 3\n", encoding="utf-8")
    (root / "b.xvg").write_text("@title \"b\"\n0 1\n", encoding="utf-8")

    payload = mounted.client.get(
        "/api/list", params={"path": str(root), "kind": "ndx"}
    ).json()

    assert [item["name"] for item in payload["files"]] == ["index.ndx"]


def test_upload_accepts_an_ndx_file(mounted):
    response = mounted.client.post(
        "/api/upload",
        files={"file": ("index.ndx", b"[ system ]\n1 2\n", "text/plain")},
    )

    assert response.status_code == 200, response.text
    uploaded = response.json()["paths"][0]
    assert uploaded.endswith(".ndx")
    assert Path(uploaded).read_text(encoding="utf-8").startswith("[ system ]")


# --------------------------------------------------------------------------- #
# Phase 3B: the remaining plain commands
# --------------------------------------------------------------------------- #


def test_xpm_diff_render_uses_two_real_fixtures_and_keeps_the_output_inside(
    mounted, runs_dir
):
    """``xpm_diff`` needs exactly two files and writes dit_xpm_diff.xpm in the run dir."""
    files = [_fixture("xpm", "gibbs.xpm"), _fixture("xpm", "dccm.xpm")]
    response = mounted.render(
        {
            "command": "xpm_diff",
            "files": files,
            "values": {"xlabel": "PC1", "xshrink": "0.001"},
        }
    )

    assert response.status_code == 200, response.text
    payload = response.json()
    argv = payload["argv"]
    assert argv[0] == "xpm_diff"
    start = argv.index("-f")
    assert argv[start + 1:start + 3] == [os.path.realpath(f) for f in files]
    assert argv[argv.index("-x") + 1] == "PC1"
    assert argv[argv.index("-xs") + 1] == "0.001"
    assert argv.count("-o") == 1
    target = argv[argv.index("-o") + 1]
    assert os.path.basename(target) == "dit_xpm_diff.xpm"
    assert _inside(target, runs_dir)

    job = mounted.settle(payload["job_id"])
    assert _inside(target, job.run_dir)
    assert _inside(mounted.spawn.calls[0][1]["cwd"], runs_dir)

    (job.run_dir / "dit_xpm_diff.xpm").write_text("/* XPM */\n", encoding="utf-8")
    artifacts = mounted.client.get(f"/api/job/{job.id}").json()["artifacts"]
    kinds = {item["name"]: item["kind"] for item in artifacts}
    assert kinds["dit_xpm_diff.xpm"] == "text"


def test_xvg_combine_render_sends_one_column_row_per_file(mounted, runs_dir):
    """``xvg_combine`` reads ``-c`` per file and writes dit_xvg_combine.xvg."""
    files = [_fixture("xvg", "gyrate.xvg"), _fixture("xvg", "rmsd.xvg")]
    response = mounted.render(
        {
            "command": "xvg_combine",
            "files": files,
            "values": {"columns": ["1", "1"], "legends": ["Rg", "RMSD"]},
        }
    )

    assert response.status_code == 200, response.text
    argv = response.json()["argv"]
    assert argv[0] == "xvg_combine"
    start = argv.index("-c")
    assert argv[start + 1:start + 3] == ["1", "1"]
    target = argv[argv.index("-o") + 1]
    assert os.path.basename(target) == "dit_xvg_combine.xvg"
    assert _inside(target, runs_dir)


@pytest.mark.parametrize(
    ("command", "files", "count"),
    (
        (
            "xpm_diff",
            [_fixture("xpm", "gibbs.xpm")],
            2,
        ),
        (
            "xpm_diff",
            [
                _fixture("xpm", "gibbs.xpm"),
                _fixture("xpm", "dccm.xpm"),
                _fixture("xpm", "hbond.xpm"),
            ],
            2,
        ),
        (
            "xvg_energy_compute",
            [_fixture("xvg", "prolig_energy.xvg"), _fixture("xvg", "pro_energy.xvg")],
            3,
        ),
    ),
)
def test_a_fixed_file_count_is_refused_before_spawning(
    mounted, command, files, count
):
    response = mounted.render({"command": command, "files": files, "values": {}})

    assert response.status_code == 400
    errors = response.json()["errors"]
    assert [error["field"] for error in errors] == ["input"]
    assert f"exactly {count} files" in errors[0]["message"]
    assert mounted.spawn.calls == []


def test_xvg_ave_rejects_an_output_path(mounted):
    """A user supplied -o must be a bare name, not a path into the run root."""
    response = mounted.render(
        _xvg_render(command="xvg_ave", values={"output": "../../evil.dat"})
    )

    assert response.status_code == 400
    errors = response.json()["errors"]
    assert [error["field"] for error in errors] == ["output"]
    assert mounted.spawn.calls == []


def test_xvg_ave_points_a_plain_output_name_into_the_run_dir(mounted, runs_dir):
    response = mounted.render(_xvg_render(command="xvg_ave", values={"output": "ok.xvg"}))

    assert response.status_code == 200, response.text
    payload = response.json()
    argv = payload["argv"]
    job = mounted.job(payload["job_id"])
    assert target_of(argv) == os.path.join(
        os.path.realpath(str(job.run_dir)), "ok.xvg"
    )
    assert _inside(target_of(argv), runs_dir)


def test_show_style_output_options_follow_the_engine(mounted):
    """The page paints the default engine list and embeds the engine -> list map."""
    panel = _panel(mounted.page("?command=show_style").text)
    field = _field(panel, "output")
    select = re.search(r'<select[^>]*id="f_output"[^>]*>(.*?)</select>', field, re.S)
    assert select, "show_style.output is not a select"
    options = re.findall(r'<option value="([^"]*)"', select.group(1))
    assert options == [""] + list(core.STYLE_TEMPLATES["matplotlib"])

    assert 'data-choice-source="engine"' in field
    assert 'data-choice-map=' in field
    assert '"DIT.json"' in field
    assert '"DIT.gpstyle"' in field
    assert 'id="dropzone"' not in mounted.page("?command=show_style").text


def test_show_style_render_validates_engine_and_output_as_a_pair(mounted):
    accepted = mounted.render(
        {
            "command": "show_style",
            "files": [],
            "values": {"engine": "gnuplot", "output": "DIT.gpstyle"},
        }
    )
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["argv"] == [
        "show_style",
        "-eg",
        "gnuplot",
        "-o",
        "DIT.gpstyle",
    ]

    refused = mounted.render(
        {
            "command": "show_style",
            "files": [],
            "values": {"engine": "plotly", "output": "DIT.mplstyle"},
        }
    )
    assert refused.status_code == 400
    errors = refused.json()["errors"]
    assert [error["field"] for error in errors] == ["output"]
    # The message is built from the plotly list, so the engine->choices map is
    # what the server validated against.
    assert "DIT.json" in errors[0]["message"]
    assert "DIT.mplstyle" not in errors[0]["message"]


def test_the_fixed_count_commands_show_the_add_file_tile(mounted):
    for command, count in (("xpm_diff", 2), ("xpm_merge", 2), ("xvg_energy_compute", 3)):
        html = mounted.page("?command=" + command).text
        assert 'id="addFile"' in html, command
        assert f"This command takes exactly {count} files." in html, command


def target_of(argv):
    """The ``-o`` value of an argv built by the server."""
    return argv[argv.index("-o") + 1]


# --------------------------------------------------------------------------- #
# Phase 3C: the last five CLI commands
# --------------------------------------------------------------------------- #


def test_find_center_page_explains_the_group_and_the_index_file(mounted):
    html = mounted.page("?command=find_center").text

    assert 'data-kind="gro,ndx"' in html
    assert 'data-input-required="1"' in html
    assert "Drop .gro / .ndx files here" in html
    assert app_module.FIND_CENTER_GROUP_NOTICE in html
    assert 'id="f_group"' in html
    assert 'name="group"' in html
    assert 'id="addFile"' in html
    assert "One file per type: .gro / .ndx." in html
    assert "This command takes one file." not in html


def test_find_center_needs_the_group_only_with_an_index_file(mounted):
    gro = _fixture("gro", "test.gro")
    ndx = _fixture("ndx", "index.ndx")

    refused = mounted.render(
        {"command": "find_center", "files": [gro, ndx], "values": {}}
    )
    assert refused.status_code == 400
    assert [error["field"] for error in refused.json()["errors"]] == ["group"]
    assert mounted.spawn.calls == []

    accepted = mounted.render(
        {
            "command": "find_center",
            "files": [gro, ndx],
            "values": {"group": "Protein"},
        }
    )
    assert accepted.status_code == 200, accepted.text
    argv = accepted.json()["argv"]
    assert argv[:2] == ["find_center", "-f"]
    assert "Protein" not in argv
    _, kwargs = mounted.spawn.calls[0]
    assert kwargs["stdin"] is subprocess.PIPE
    assert kwargs["cwd"] == str(mounted.job(accepted.json()["job_id"]).run_dir)


def test_find_center_accepts_a_group_name_of_the_index_file(mounted):
    """A name the stdin lookup resolves is a valid group, as DIT reads it."""
    response = mounted.render(
        {
            "command": "find_center",
            "files": [_fixture("gro", "test.gro"), _fixture("ndx", "index.ndx")],
            "values": {"group": "Protein-H"},
        }
    )

    assert response.status_code == 200, response.text
    assert mounted.spawn.calls


def test_find_center_accepts_a_group_number_of_the_index_file(mounted):
    """DIT turns a numeric stdin line into the group id, so the form does too."""
    response = mounted.render(
        {
            "command": "find_center",
            "files": [_fixture("gro", "test.gro"), _fixture("ndx", "index.ndx")],
            "values": {"group": "1"},
        }
    )

    assert response.status_code == 200, response.text
    argv = response.json()["argv"]
    assert argv[:2] == ["find_center", "-f"]
    assert "1" not in argv


@pytest.mark.parametrize("group", ("Nope", "99"))
def test_find_center_rejects_a_group_the_index_file_does_not_have(
    mounted, group
):
    response = mounted.render(
        {
            "command": "find_center",
            "files": [_fixture("gro", "test.gro"), _fixture("ndx", "index.ndx")],
            "values": {"group": group},
        }
    )

    assert response.status_code == 400
    errors = response.json()["errors"]
    assert [error["field"] for error in errors] == ["group"]
    message = errors[0]["message"]
    assert "available groups" in message
    assert "Protein" in message
    assert mounted.spawn.calls == []


def test_find_center_gro_only_uses_an_empty_stdin(mounted):
    response = mounted.render(
        {
            "command": "find_center",
            "files": [_fixture("gro", "test.gro")],
            "values": {},
        }
    )

    assert response.status_code == 200, response.text
    _, kwargs = mounted.spawn.calls[0]
    assert kwargs["stdin"] is subprocess.DEVNULL


def test_ndx_add_page_marks_the_file_area_optional(mounted):
    html = mounted.page("?command=ndx_add").text

    assert 'data-kind="ndx"' in html
    assert 'data-input-required="0"' in html
    assert "input is optional" in html
    assert 'name="columns"' in html
    assert 'name="additional_list"' in html
    assert 'data-supported="0"' in html
    assert 'data-multi-file="0"' in html


def test_ndx_add_render_starts_from_an_empty_index(mounted, runs_dir):
    response = mounted.render(
        {
            "command": "ndx_add",
            "files": [],
            "values": {
                "columns": ["1-10-2,20-23"],
                "additional_list": ["lig"],
            },
        }
    )

    assert response.status_code == 200, response.text
    argv = response.json()["argv"]
    assert argv[0] == "ndx_add"
    assert "-f" not in argv
    assert argv[argv.index("-c") + 1] == "1-10-2,20-23"
    assert argv[argv.index("-al") + 1] == "lig"
    job = mounted.settle(response.json()["job_id"])
    target = target_of(argv)
    assert os.path.basename(target) == "index.ndx"
    assert _inside(target, job.run_dir)


def test_dssp_render_keeps_the_prefix_inside_the_run_dir(mounted, runs_dir):
    response = mounted.render(
        {
            "command": "dssp",
            "files": [_fixture("dssp", "2023dssp.dat")],
            # The fixture matrix is 932 residues wide, so 1-933 is 932 labels.
            "values": {"columns": ["1-933"], "xlabel": "Time (ps)"},
        }
    )

    assert response.status_code == 200, response.text
    argv = response.json()["argv"]
    assert argv[argv.index("-x") + 1] == "Time (ps)"
    assert argv[argv.index("-c") + 1] == "1-933"
    assert target_of(argv) == "dssp.xpm"
    assert "-ns" not in argv and "-eg" not in argv

    job = mounted.settle(response.json()["job_id"])
    assert _inside(mounted.spawn.calls[0][1]["cwd"], runs_dir)
    assert mounted.spawn.calls[0][1]["cwd"] == str(job.run_dir)
    for name in ("dssp.xpm", "dssp_sc.xvg", "dssp_residue.xvg"):
        (job.run_dir / name).write_text("x", encoding="utf-8")
    artifacts = mounted.client.get(f"/api/job/{job.id}").json()["artifacts"]
    assert [item["name"] for item in artifacts] == [
        "dssp.xpm",
        "dssp_residue.xvg",
        "dssp_sc.xvg",
    ]


def test_dssp_accepts_the_dit_index_spellings_with_the_matrix_count(mounted):
    """``1-933``, a comma list and a stepped range all expand to 932 labels."""
    for expression in ("1-933", "1-100,100-933", "1-1865-2"):
        response = mounted.render(
            {
                "command": "dssp",
                "files": [_fixture("dssp", "2023dssp.dat")],
                "values": {"columns": [expression]},
            }
        )
        assert response.status_code == 200, (expression, response.text)
        argv = response.json()["argv"]
        assert argv[argv.index("-c") + 1] == expression


def test_dssp_rejects_a_column_count_that_does_not_match_the_matrix(mounted):
    """The form must not start a run whose y axis has the wrong length."""
    response = mounted.render(
        {
            "command": "dssp",
            "files": [_fixture("dssp", "2023dssp.dat")],
            "values": {"columns": ["1-43"]},
        }
    )

    assert response.status_code == 400
    errors = response.json()["errors"]
    assert [error["field"] for error in errors] == ["columns"]
    assert "expected 932 residue labels" in errors[0]["message"]
    assert "got 42" in errors[0]["message"]
    assert mounted.spawn.calls == []


def test_dssp_accepts_one_residue_label_for_a_one_residue_matrix(
    mounted, tmp_path
):
    """A single value is the third DIT spelling; N comes from the chosen file."""
    dat = tmp_path / "one_residue.dat"
    dat.write_text("H\n", encoding="utf-8")

    response = mounted.render(
        {"command": "dssp", "files": [str(dat)], "values": {"columns": ["7"]}}
    )

    assert response.status_code == 200, response.text
    argv = response.json()["argv"]
    assert argv[argv.index("-c") + 1] == "7"


def test_dccm_ascii_render_names_its_own_output(mounted, runs_dir):
    response = mounted.render(
        {
            "command": "dccm_ascii",
            "files": [_fixture("dccm", "covapic.dat")],
            "values": {"z_precision": "3"},
        }
    )

    assert response.status_code == 200, response.text
    argv = response.json()["argv"]
    assert argv[argv.index("--z_precision") + 1] == "3"
    target = target_of(argv)
    assert os.path.basename(target) == "dccm.xpm"
    assert _inside(target, mounted.job(response.json()["job_id"]).run_dir)


def test_ndx_split_render_passes_the_group_and_the_count(mounted):
    response = mounted.render(
        {
            "command": "ndx_split",
            "files": [_fixture("ndx", "index.ndx")],
            "values": {"additional_list": "Protein 3"},
        }
    )

    assert response.status_code == 200, response.text
    argv = response.json()["argv"]
    assert argv[argv.index("-al") + 1: argv.index("-al") + 3] == ["Protein", "3"]
    assert os.path.basename(target_of(argv)) == "index.ndx"


def test_ndx_split_render_refuses_a_missing_count(mounted):
    response = mounted.render(
        {
            "command": "ndx_split",
            "files": [_fixture("ndx", "index.ndx")],
            "values": {"additional_list": "Protein"},
        }
    )

    assert response.status_code == 400
    assert [error["field"] for error in response.json()["errors"]] == [
        "additional_list"
    ]
    assert mounted.spawn.calls == []


def test_api_list_offers_the_union_of_a_multi_family_command(mounted, tmp_path):
    root = tmp_path / "union"
    root.mkdir()
    (root / "a.gro").write_text("x\n", encoding="utf-8")
    (root / "b.ndx").write_text("[ system ]\n1 2 3\n", encoding="utf-8")
    (root / "c.xvg").write_text("@title\n0 1\n", encoding="utf-8")

    payload = mounted.client.get(
        "/api/list", params={"path": str(root), "kind": "gro,ndx"}
    ).json()

    assert [item["name"] for item in payload["files"]] == ["a.gro", "b.ndx"]


def test_api_pick_offers_both_suffixes_of_a_multi_family_command(
    mounted, monkeypatch
):
    seen = {}

    def fake_pick(kind, *, initialdir=""):
        seen["kind"] = kind
        return ""

    monkeypatch.setattr(app_module, "pick_file", fake_pick)

    response = mounted.client.post("/api/pick", json={"kind": "gro,ndx"})

    assert response.status_code == 200
    kind = seen["kind"]
    assert kind == "gro+ndx"
    patterns = [pattern for _label, pattern in app_module.picker.FILE_TYPES[kind]]
    assert "*.gro" in patterns[0]
    assert "*.ndx" in patterns[0]


@pytest.mark.parametrize("name", ("a.gro", "b.ndx", "c.dat", "d.agr", "e.xmgr"))
def test_upload_accepts_every_input_suffix_of_a_plain_command(mounted, name):
    """The upload filter is the union of ``INPUT_SUFFIXES``, not xvg/xpm only."""
    response = mounted.client.post(
        "/api/upload",
        files={"file": (name, b"data\n", "text/plain")},
    )

    assert response.status_code == 200, response.text
    uploaded = response.json()["paths"][0]
    assert os.path.basename(uploaded) == name


# --------------------------------------------------------------------------- #
# The per-command contract on the page and on the render route
# --------------------------------------------------------------------------- #


def _capture_page(mounted, monkeypatch, query):
    """GET a page and capture the template context the route really built.

    The template response itself is reused, so the HTML is the real page; only
    the final (request, name, context) call is intercepted to read the model.
    """
    captured = {}
    templates = mounted.app.state.ctx.templates
    original = templates.TemplateResponse

    def capture(request, name, context=None, *args, **kwargs):
        captured.update(context or {})
        return original(request, name, context, *args, **kwargs)

    monkeypatch.setattr(templates, "TemplateResponse", capture)
    html = mounted.page(query).text
    return html, captured


def test_mdp_gen_page_requires_a_template_and_starts_on_the_first(mounted):
    html = mounted.page("?command=mdp_gen").text
    field = _field(_panel(html), "output")
    assert 'id="f_output"' in field

    select = re.search(r'<select[^>]*id="f_output"[^>]*>(.*?)</select>', field, re.S)
    assert select, "mdp_gen.output is not a select"
    assert "required" in re.search(r"<select[^>]*>", field).group(0)
    options = re.findall(r'<option value="([^"]*)"', select.group(1))
    assert options == [""] + list(core.MDP_TEMPLATES)
    first = core.MDP_TEMPLATES[0]
    assert (
        f'<option value="{first}" selected' in select.group(1)
    ), "the first template is not pre-selected"

    missing = mounted.render(
        {"command": "mdp_gen", "files": [], "values": {"output": ""}}
    )
    assert missing.status_code == 400
    assert [error["field"] for error in missing.json()["errors"]] == ["output"]


def test_ndx_split_page_is_one_line_with_the_pair_placeholder(mounted):
    html = mounted.page("?command=ndx_split").text
    field = _field(_panel(html), "additional_list")
    tag = re.search(r'<input[^>]*id="f_additional_list"[^>]*>', field)
    assert tag, "ndx_split.additional_list is not a single line input"
    assert 'type="text"' in tag.group(0)
    assert 'placeholder="Protein 2"' in tag.group(0)
    assert "data-multi" not in tag.group(0)


def test_xvg_rama_refuses_a_non_png_format(mounted, runs_dir):
    png = mounted.render(
        {
            "command": "xvg_rama",
            "files": [_fixture("xvg", "rama.xvg")],
            "format": "png",
        }
    )
    assert png.status_code == 200, png.text
    target = target_of(png.json()["argv"])
    assert target.endswith("xvg_rama.png")
    assert _inside(target, runs_dir)

    started = len(mounted.spawn.calls)
    for format_name in ("svg", "pdf"):
        refused = mounted.render(
            {
                "command": "xvg_rama",
                "files": [_fixture("xvg", "rama.xvg")],
                "format": format_name,
            }
        )
        assert refused.status_code == 400, format_name
        errors = refused.json()["errors"]
        assert [error["field"] for error in errors] == ["format"]
        assert "png" in errors[0]["message"]
        assert len(mounted.spawn.calls) == started


def test_the_other_figure_commands_still_take_every_format(mounted):
    accepted = mounted.render(
        {
            "command": "xvg_show",
            "files": [_fixture("xvg", "gyrate.xvg")],
            "format": "svg",
        }
    )
    assert accepted.status_code == 200, accepted.text
    assert target_of(accepted.json()["argv"]).endswith("xvg_show.svg")


def test_xvg_energy_compute_page_context_exposes_the_row_roles(mounted, monkeypatch):
    _html, context = _capture_page(
        mounted, monkeypatch, "?command=xvg_energy_compute"
    )
    assert context["input_roles"] == ["prolig", "pro", "lig"]
    assert context["spec"].input_count == 3
    assert len(context["input_roles"]) == context["spec"].input_count


def test_the_page_context_exposes_param_modes_and_mode_dependencies(
    mounted, monkeypatch
):
    _html, context = _capture_page(mounted, monkeypatch, "?command=xpm_show")
    assert context["param_modes"] == {
        "interpolation_fold": ["pcolormesh", "3d", "contour"]
    }
    assert context["mode_dependencies"] == {
        "xvg_compare": {
            "windowsize": ["origin", "CI", "SD", "SE"],
            "confidence": ["CI"],
            "alpha": ["CI", "SD", "SE"],
        },
        "xvg_show_distribution": {"additional_list": [""]},
        "xpm_show": {
            "interpolation_fold": ["pcolormesh", "3d", "contour"]
        },
    }
    assert context["formats"] == list(app_module._probed_formats())

    _html, rama = _capture_page(mounted, monkeypatch, "?command=xvg_rama")
    assert rama["formats"] == ["png"]
    assert rama["param_modes"] == {}


def test_the_page_context_exposes_the_output_template(mounted, monkeypatch):
    _html, context = _capture_page(mounted, monkeypatch, "?command=xpm2csv")
    assert context["output_template"] == "dit_{stem}.csv"
    _html, plain = _capture_page(mounted, monkeypatch, "?command=xvg_show")
    assert plain["output_template"] == ""


def test_the_dccm_page_names_the_file_it_reads(mounted, monkeypatch):
    """The covariance dump of gmx covar is not a file a user can guess."""
    html, context = _capture_page(mounted, monkeypatch, "?command=dccm_ascii")

    assert context["input_note"].startswith("Input: the covariance matrix")
    assert "gmx covar -ascii" in context["input_note"]
    assert "gmx covar -ascii" in html
    assert "covapic.dat" in html

    other, other_context = _capture_page(mounted, monkeypatch, "?command=xvg_show")
    assert other_context["input_note"] == ""
    other_note = other.split('id="dropzone"', 1)[1].split('id="pathRows"', 1)[0]
    assert "gmx covar" not in other_note


def test_ndx_split_render_still_accepts_the_old_two_item_list(mounted):
    """A JSON caller may still reuse the old ``multi_text`` shape."""
    response = mounted.render(
        {
            "command": "ndx_split",
            "files": [_fixture("ndx", "index.ndx")],
            "values": {"additional_list": ["Protein", "2"]},
        }
    )
    assert response.status_code == 200, response.text
    argv = response.json()["argv"]
    assert argv[argv.index("-al") + 1: argv.index("-al") + 3] == [
        "Protein",
        "2",
    ]
