"""
Test cases for web/app.py, the transport layer of the DIT web interface.

The interface is a three column workbench, so the tests here pin down the
contract of that shape:

* the left column lists the nine plotting commands flat; each entry carries its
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

#: The nine commands of the left column, in ``core`` order (flat, no grouping).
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
# Kinds no web command consumes any more: they stay in the tree, unlisted.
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


def test_index_lists_the_nine_commands_flat(mounted):
    """The left column is the nine commands, in ``core`` order, no grouping."""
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
    assert len(core.COMMANDS) == 9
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


def test_the_card_is_the_only_way_to_open_the_picker(mounted):
    """The card itself is the button: no separate browse button is left."""
    html = mounted.page().text

    assert "path-browse" not in html
    assert 'id="browseAll"' not in html
    assert 'id="addFile"' in html
    assert "Add file" in html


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


def test_inspect_drops_columns_for_a_command_without_them(mounted):
    """A command with no ``-c`` gets no column member at all."""
    response = _inspect(mounted, "xvg_show", [_fixture("xvg", "gyrate.xvg")])

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["columns_mode"] == "none"
    assert "columns" not in payload["defaults"]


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


def test_render_keeps_one_file_for_xvg_show(mounted):
    """``xvg_show`` would save a timestamped second figure, so one file only."""
    response = mounted.render(
        _xvg_render(files=("xvg/gyrate.xvg", "xvg/rmsd.xvg"))
    )

    assert response.status_code == 200, response.text
    argv = response.json()["argv"]
    assert argv.count("-f") == 1
    assert os.path.basename(argv[argv.index("-f") + 1]) == "gyrate.xvg"


def test_render_keeps_one_file_for_a_single_file_command(mounted):
    """Extra files on a single file command are dropped server side too."""
    response = mounted.render(
        _xvg_render(files=("xvg/gyrate.xvg", "xvg/rmsd.xvg"), command="xvg_rama")
    )

    assert response.status_code == 200
    argv = response.json()["argv"]
    assert argv.count("-f") == 1
    assert os.path.basename(argv[argv.index("-f") + 1]) == "gyrate.xvg"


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
    """A kind outside the two suffixes is a 400 on the JSON channel."""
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

    with Harness(browse_start=str(root), browse_root=str(root)) as app:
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


def test_api_pick_returns_the_chosen_path(mounted, tmp_path, monkeypatch):
    """The native dialog answers with one real absolute path."""
    chosen = tmp_path / "picked.xvg"
    chosen.write_text("@title \"picked\"\n0 1\n", encoding="utf-8")
    monkeypatch.setattr(app_module, "pick_file", lambda kind: str(chosen))

    response = mounted.client.post("/api/pick", json={"kind": "xvg"})

    assert response.status_code == 200
    assert response.json() == {"path": os.path.realpath(chosen)}


def test_api_pick_reports_a_failed_dialog(mounted, monkeypatch):
    """A headless host is a 400 on the JSON channel, not a hung request."""

    def unavailable(kind):
        raise RuntimeError("no display")

    monkeypatch.setattr(app_module, "pick_file", unavailable)

    response = mounted.client.post("/api/pick", json={"kind": "xvg"})

    assert response.status_code == 400
    assert response.json()["error"] == "no display"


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
    """Only the two suffixes a plotting command reads are accepted."""
    response = mounted.client.post(
        "/api/upload", files={"file": ("a.txt", b"x", "text/plain")}
    )

    assert response.status_code == 400
    assert ".xvg" in response.json()["error"]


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


def test_web_is_not_a_dit_command():
    """``web`` stays out of ``DIT.cmds``, which lists the 24 CLI commands."""
    with open(os.path.join(SRC_PATH, "DIT.py"), "r", encoding="utf-8") as handle:
        text = handle.read()

    assert 'if len(sys.argv) > 1 and sys.argv[1] == "web":' in text
    listed = text.split("self.cmds = [", 1)[1].split("]", 1)[0]
    assert '"web"' not in listed


def test_port_probe_reports_a_busy_port():
    """The port scanner skips a port that is already bound."""
    with socket.socket() as busy:
        busy.bind(("127.0.0.1", 0))
        busy.listen(1)
        port = busy.getsockname()[1]

        assert app_module._port_free("127.0.0.1", port) is False
        assert app_module._free_port("127.0.0.1", port) > port


def test_loopback_detection_matches_the_bind_names():
    """Only the loopback spellings skip the token requirement."""
    for host in ("127.0.0.1", "localhost", "::1"):
        assert app_module._is_loopback(host) is True
    for host in ("0.0.0.0", "192.168.1.5"):
        assert app_module._is_loopback(host) is False
