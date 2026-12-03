"""
Test cases for web/app.py, the transport layer of the DIT web interface.

The interface is a three column workbench, so the tests here pin down the
contract of that shape:

* the left column lists the nine plotting commands flat, each with its label;
* the middle column only offers files the selected command can read, ticks the
  selection carried by the query string, and uses radios for single file
  commands (``xvg_show`` is one of them: it saves one figure per file). A file row
  is nothing but its name: the web layer never parses an input file;
* the right column renders the visible tiers only, keeps the advanced ones
  collapsed, prefills nothing, and renders ``-c`` as ordinary text rows (one row
  per file, a single row for ``xvg_ave_bar``);
* drawing is explicit: the page carries one 绘制 button, and no GET ever starts a
  job -- ``POST /api/render`` confines the files, validates through ``core`` and
  starts one job with ``replace=True``; ``GET /chart/{id}`` serves that job's
  first image with ``no-store``;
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
CMD_LABEL = re.compile(r'<span class="cmd-label">([^<]*)</span>')
WIDGET = re.compile(r"<(?:input|select|textarea)\b")
CLICKED = re.compile(r'<input type="(?:checkbox|radio)" name="file" value="([^"]+)" checked')
FILE_META = re.compile(r'class="file-meta"')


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

    def __init__(self, runs_dir=None, root=None, spawn=None):
        self.spawn = spawn or FakeSpawn()
        self.app = app_module.create_app(
            root=root, runs_dir=runs_dir, spawn=self.spawn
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

    def mount(self, path):
        """Mount a workspace through the route the workbench posts to."""
        response = self.client.post(
            "/workspace", data={"root": str(path)}, follow_redirects=False
        )
        assert response.status_code == 302, response.text
        return response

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


@pytest.fixture(scope="module")
def workspace():
    """A workspace with one directory per kind, plus kinds nothing can read."""
    root = tempfile.mkdtemp(prefix="dit-web-routes-ws-")
    for name in ("xvg", "xpm"):
        os.makedirs(os.path.join(root, name), exist_ok=True)
    shutil.copy2(_fixture("xvg", "gyrate.xvg"), os.path.join(root, "xvg", "gyrate.xvg"))
    shutil.copy2(_fixture("xvg", "rmsd.xvg"), os.path.join(root, "xvg", "rmsd.xvg"))
    shutil.copy2(_fixture("xvg", "rama.xvg"), os.path.join(root, "xvg", "rama.xvg"))
    shutil.copy2(_fixture("xpm", "gibbs.xpm"), os.path.join(root, "xpm", "gibbs.xpm"))
    # Kinds no web command consumes any more: they must stay out of the file
    # list of every command.
    shutil.copy2(_fixture("ndx", "hbond.ndx"), os.path.join(root, "hbond.ndx"))
    shutil.copy2(_fixture("mdp", "test.mdp"), os.path.join(root, "test.mdp"))
    return root


@pytest.fixture
def runs_dir():
    """A throwaway root for the per-job scratch directories."""
    return tempfile.mkdtemp(prefix="dit-web-routes-runs-")


@pytest.fixture
def harness(runs_dir):
    """An application with no workspace mounted yet."""
    with Harness(runs_dir) as created:
        yield created


@pytest.fixture
def mounted(harness, workspace):
    """The application with the fixture workspace mounted."""
    harness.mount(workspace)
    return harness


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #


def _commands(html):
    """The command names of the left column, in document order."""
    return CMD_ITEM.findall(html)


def _labels(html):
    """The Chinese caption under every command name."""
    return CMD_LABEL.findall(html)


def _panel(html):
    """The right column markup of a rendered page."""
    marker = 'id="params"'
    assert marker in html, "the parameter panel is missing"
    return html.split(marker, 1)[1]


def _visible_panel(html):
    """The parameter panel without the collapsed advanced block."""
    return _panel(html).split('<details class="advanced">', 1)[0]


def _widget_count(fragment):
    """Number of form widgets in a fragment of markup."""
    return len(WIDGET.findall(fragment))


def _checked_files(html):
    """The file paths whose input is rendered as checked."""
    return CLICKED.findall(html)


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


def _xvg_render(files=("xvg/gyrate.xvg",), command="xvg_show", **extra):
    """A minimal valid render payload for an xvg command."""
    payload = {"command": command, "files": list(files), "values": {}}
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


def test_index_shows_a_chinese_label_under_every_command(mounted):
    """Every command is rendered as name plus ``CommandSpec.label``."""
    html = mounted.page().text
    labels = _labels(html)

    assert len(labels) == len(COMMAND_ORDER)
    for name in COMMAND_ORDER:
        assert core.COMMANDS[name].label in labels, name


def test_index_marks_the_selected_command(mounted):
    """``?command=`` decides which left column entry is highlighted."""
    html = mounted.page("?command=xvg_compare").text

    assert re.search(r'class="cmd-item active"[^>]*data-command="xvg_compare"', html)
    assert len(re.findall(r'class="cmd-item active"', html)) == 1


def test_index_defaults_to_xvg_show(mounted):
    """Without ``?command=`` the workbench opens on ``xvg_show``."""
    html = mounted.page().text

    assert re.search(r'class="cmd-item active"[^>]*data-command="xvg_show"', html)


def test_index_rejects_an_unknown_command(mounted):
    """A name outside ``core.COMMANDS`` is refused, not silently ignored."""
    response = mounted.client.get("/?command=rm_the_workspace")

    assert response.status_code == 404
    assert "text/html" in response.headers["content-type"]
    assert "未知命令" in response.text


def test_command_links_carry_the_current_selection(mounted):
    """Switching command keeps the selected files (no JavaScript needed)."""
    html = mounted.page("?command=xvg_show&file=xvg/gyrate.xvg").text

    assert 'href="/?command=xvg_compare&amp;file=xvg/gyrate.xvg"' in html


# --------------------------------------------------------------------------- #
# The middle column: file selection
# --------------------------------------------------------------------------- #


def test_file_list_only_offers_xvg_files_to_an_xvg_command(mounted):
    """``xvg_show`` lists the xvg files and nothing else."""
    html = mounted.page("?command=xvg_show").text

    assert "xvg/gyrate.xvg" in html
    assert "xvg/rmsd.xvg" in html
    assert "gibbs.xpm" not in html
    assert "hbond.ndx" not in html


def test_file_list_only_offers_xpm_files_to_the_xpm_command(mounted):
    """``xpm_show`` lists the xpm files and nothing else."""
    html = mounted.page("?command=xpm_show").text

    assert "xpm/gibbs.xpm" in html
    assert "gyrate.xvg" not in html
    assert "rmsd.xvg" not in html


def _file_list(html):
    """The middle column's file picker only (no command labels, no panel)."""
    marker = 'id="fileList"'
    assert marker in html, "the file list is missing"
    return html.split(marker, 1)[1].split('id="chartCard"', 1)[0]


def test_file_rows_show_the_name_and_nothing_else(mounted):
    """No parse, no summary: a row is the file name, full stop."""
    for query in ("?command=xvg_show", "?command=xpm_show"):
        listed = _file_list(mounted.page(query).text)
        assert "行 ×" not in listed, query
        assert "矩阵" not in listed, query
        assert "无法解析" not in listed, query
        assert not FILE_META.findall(listed), query


def test_selected_files_are_rendered_as_checked(mounted):
    """``?file=`` decides the ticked rows of the file list."""
    html = mounted.page("?command=xvg_show&file=xvg/gyrate.xvg").text

    assert _checked_files(html) == ["xvg/gyrate.xvg"]


def test_several_files_can_be_selected_for_a_multi_file_command(mounted):
    """``xvg_compare`` draws one figure from the whole list, so checkboxes."""
    html = mounted.page(
        "?command=xvg_compare&file=xvg/gyrate.xvg&file=xvg/rmsd.xvg"
    ).text

    assert 'type="checkbox" name="file"' in html
    assert set(_checked_files(html)) == {"xvg/gyrate.xvg", "xvg/rmsd.xvg"}


def test_single_file_commands_use_radio_inputs(mounted):
    """``xvg_show``, ``xvg_rama`` and ``xpm_show`` read one file: radios."""
    for command in ("xvg_show", "xvg_rama", "xpm_show"):
        html = mounted.page(f"?command={command}").text
        assert 'type="radio" name="file"' in html, command
        assert 'type="checkbox" name="file"' not in html, command


def test_xvg_show_is_single_file_because_it_saves_one_figure_per_file(mounted):
    """`xvg_show` loops over `-f`, so the second file would be an orphan figure."""
    html = mounted.page(
        "?command=xvg_show&file=xvg/gyrate.xvg&file=xvg/rmsd.xvg"
    ).text

    assert 'type="radio" name="file"' in html
    assert _checked_files(html) == ["xvg/gyrate.xvg"]


def test_single_file_command_keeps_only_the_first_selection(mounted):
    """Ticking a second file replaces the first one instead of adding it."""
    html = mounted.page(
        "?command=xvg_rama&file=xvg/gyrate.xvg&file=xvg/rmsd.xvg"
    ).text

    assert _checked_files(html) == ["xvg/gyrate.xvg"]


def test_a_file_of_another_kind_is_dropped_from_the_selection(mounted):
    """An xvg carried over to ``xpm_show`` must not stay selected."""
    html = mounted.page("?command=xpm_show&file=xvg/gyrate.xvg").text

    assert _checked_files(html) == []


def test_an_absolute_path_selects_the_same_row(mounted, workspace):
    """A hand written absolute path resolves to its workspace relative row."""
    absolute = os.path.join(workspace, "xvg", "gyrate.xvg")
    html = mounted.page(f"?command=xvg_show&file={absolute}").text

    assert _checked_files(html) == ["xvg/gyrate.xvg"]


def test_mount_form_is_offered_without_a_workspace(harness):
    """The middle column offers the mount form until a root exists."""
    html = harness.page().text

    assert 'action="/workspace"' in html
    assert 'name="root"' in html
    assert 'name="command" value="xvg_show"' in html


def test_the_empty_chart_area_invites_a_selection(harness):
    """The figure area is a hint, never a run: no image is requested."""
    html = harness.page().text

    assert "点右下角「绘制」" in html
    assert '<img class="chart-img"' in html
    assert 'src="/chart/' not in html


# --------------------------------------------------------------------------- #
# The right column: parameters
# --------------------------------------------------------------------------- #


def test_the_page_has_one_explicit_draw_button(mounted):
    """The only way to start a run is the 绘制 button in the parameter panel."""
    html = mounted.page("?command=xvg_show&file=xvg/gyrate.xvg").text
    panel = _panel(html)

    assert 'id="renderBtn"' in panel
    assert re.search(r'<button class="btn btn-primary" type="submit" id="renderBtn"', panel)
    assert "绘制" in panel
    assert panel.count('id="renderBtn"') == 1


def test_visible_parameters_are_few_and_never_advanced(mounted):
    """``xvg_show`` keeps the panel short: four widgets, all visible tiers."""
    html = mounted.page("?command=xvg_show&file=xvg/gyrate.xvg").text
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
    html = mounted.page("?command=xvg_show&file=xvg/gyrate.xvg").text
    panel = _panel(html)
    advanced = panel.split('<details class="advanced">', 1)[1]

    assert '<summary>高级参数</summary>' in advanced
    assert 'data-param="x_precision"' in advanced
    assert 'data-param="begin"' in advanced
    # ``hidden`` and ``open`` are what a browser uses; the block starts closed.
    head = panel.split("<summary>高级参数</summary>", 1)[0].rsplit("<details", 1)[1]
    assert "open" not in head.split(">", 1)[0]


def test_nothing_is_prefilled_from_the_file(mounted):
    """The header of the selected file is never read into the form."""
    html = mounted.page("?command=xvg_show&file=xvg/gyrate.xvg").text

    assert 'value="Time (ps)"' not in html
    assert 'value="Rg (nm)"' not in html
    assert 'value="Radius of gyration' not in html
    assert 'name="title" value=""' in html
    assert 'name="xlabel" value=""' in html
    assert 'name="legends" value=""' in html


def test_data_tier_comes_before_the_label_tier(mounted):
    """``-cmap`` (what the figure is) precedes ``-t`` (how it is annotated)."""
    html = mounted.page("?command=xvg_show_scatter&file=xvg/gyrate.xvg").text
    visible = _visible_panel(html)

    assert visible.index('data-param="colormap"') < visible.index(
        'data-param="title"'
    )


def test_columns_are_plain_text_rows(mounted):
    """``-c`` is a text field again: no column names are parsed or ticked."""
    html = mounted.page(
        "?command=xvg_compare&file=xvg/gyrate.xvg&file=xvg/rmsd.xvg"
    ).text
    panel = _panel(html)

    assert 'data-param="columns"' in panel
    assert 'id="f_columns_0"' in panel
    assert 'data-multi="1"' in panel
    assert "data-column-group" not in panel
    assert 'id="f_columns_1"' not in panel
    assert "每行对应一个文件，多列用逗号，如 1,2、3" in panel
    help_text = next(
        param.help
        for param in core.COMMANDS["xvg_compare"].params
        if param.name == "columns"
    )
    assert help_text in panel


def test_xvg_ave_bar_renders_a_single_column_row(mounted):
    """``xvg_ave_bar`` reads ``columns[0]``: one row, no add button."""
    html = mounted.page(
        "?command=xvg_ave_bar&file=xvg/gyrate.xvg&file=xvg/rmsd.xvg"
    ).text

    assert 'id="f_columns_0"' in html
    assert 'id="f_columns_1"' not in html
    assert 'data-rows="rows_columns"' not in html
    assert "每行对应一个文件" in html


def test_commands_without_columns_have_no_column_field(mounted):
    """Only the commands declaring ``-c`` get the column rows."""
    for command in ("xvg_show", "xvg_rama", "xpm_show"):
        html = mounted.page(f"?command={command}&file=" + (
            "xpm/gibbs.xpm" if command == "xpm_show" else "xvg/gyrate.xvg"
        )).text
        panel = _panel(html)
        assert 'data-param="columns"' not in panel, command
        assert "每行对应一个文件" not in panel, command


def test_parameters_are_rendered_as_the_declared_widgets(mounted):
    """Choice -> select, text -> input, multi text -> rows."""
    scatter = mounted.page("?command=xvg_show_scatter&file=xvg/gyrate.xvg").text
    distribution = mounted.page(
        "?command=xvg_show_distribution&file=xvg/gyrate.xvg"
    ).text
    xpm = mounted.page("?command=xpm_show&file=xpm/gibbs.xpm").text

    assert '<select id="f_mode"' in distribution
    assert 'data-multi="1"' in distribution
    assert 'id="f_colormap"' in scatter
    assert 'name="colormap"' in scatter
    assert '<select id="f_mode"' in xpm
    assert '<option value="contour">' in xpm


# --------------------------------------------------------------------------- #
# There is no parameter fragment route any more
# --------------------------------------------------------------------------- #


def test_the_params_fragment_route_is_gone(mounted):
    """The right column is rendered with the page, not fetched separately."""
    response = mounted.client.get("/x/params?command=xvg_show")

    assert response.status_code == 404


# --------------------------------------------------------------------------- #
# POST /workspace
# --------------------------------------------------------------------------- #


def test_mount_redirects_to_the_current_command(harness, workspace):
    """A successful mount returns to the workbench, same command."""
    response = harness.client.post(
        "/workspace",
        data={"root": str(workspace), "command": "xpm_show"},
        follow_redirects=False,
    )

    assert response.status_code == 302
    assert response.headers["location"] == "/?command=xpm_show"
    assert harness.store["root"] == os.path.realpath(workspace)


def test_mount_failure_redirects_with_a_banner(harness):
    """A missing directory comes back as ``?error=`` on the workbench."""
    missing = os.path.join(tempfile.mkdtemp(prefix="dit-web-routes-x-"), "gone")

    response = harness.client.post(
        "/workspace", data={"root": missing}, follow_redirects=False
    )

    assert response.status_code == 302
    location = response.headers["location"]
    assert location.startswith("/?command=")
    assert "error=" in location
    page = harness.client.get(location)
    assert page.status_code == 200
    assert "目录不存在" in page.text


def test_mount_requires_the_root_field(harness):
    """An empty body is refused with the mounting message."""
    response = harness.client.post(
        "/workspace", data={}, follow_redirects=False
    )

    assert response.status_code == 302
    assert "error=" in response.headers["location"]
    page = harness.client.get(response.headers["location"])
    assert "请填写工作区路径" in page.text


def test_mount_rejects_a_command_outside_the_workbench(harness, workspace):
    """Only a known command survives the redirect's query string."""
    response = harness.client.post(
        "/workspace",
        data={"root": str(workspace), "command": "xvg_ave"},
        follow_redirects=False,
    )

    assert response.headers["location"] == "/?command=xvg_show"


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
        {
            "command": "xvg_compare",
            "files": ["xvg/gyrate.xvg"],
            "values": {},
        }
    )

    assert response.status_code == 400
    assert [error["field"] for error in response.json()["errors"]] == ["columns"]


def test_render_rejects_a_path_outside_the_workspace(mounted):
    """Confinement happens before anything is started."""
    response = mounted.render(_xvg_render(files=("../outside.xvg",)))

    assert response.status_code == 400
    assert response.json()["errors"][0]["field"] == "input"
    assert mounted.spawn.calls == []


def test_render_rejects_a_wrong_file_suffix(mounted):
    """An ``.xpm`` is not accepted by an xvg command."""
    response = mounted.render(_xvg_render(files=("xpm/gibbs.xpm",)))

    assert response.status_code == 400
    assert ".xvg" in response.json()["errors"][0]["message"]


def test_render_rejects_an_unknown_command(mounted):
    """An unknown command is a 400 in the JSON channel."""
    response = mounted.render({"command": "nope", "files": [], "values": {}})

    assert response.status_code == 400
    assert response.json()["error"]


def test_render_requires_a_mounted_workspace(harness):
    """Without a root there is nothing to confine the files against."""
    response = harness.render(_xvg_render())

    assert response.status_code == 409
    assert "error" in response.json()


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
        {
            "command": "xvg_compare",
            "files": ["xvg/gyrate.xvg", "xvg/rmsd.xvg"],
            "values": {"columns": ["1,2", "1"]},
        }
    )

    assert response.status_code == 200, response.text
    argv = response.json()["argv"]
    assert argv[argv.index("-c") + 1] == "1,2"
    assert argv[argv.index("-c") + 2] == "1"


def test_render_keeps_a_column_token_verbatim(mounted):
    """``2-7`` is a valid DIT column list and must not be normalised away."""
    response = mounted.render(
        {
            "command": "xvg_show_stack",
            "files": ["xvg/gyrate.xvg"],
            "values": {"columns": ["2-7"]},
        }
    )

    assert response.status_code == 200, response.text
    argv = response.json()["argv"]
    assert argv[argv.index("-c") + 1] == "2-7"


def test_render_refuses_a_missing_column_row(mounted):
    """The rows must match the file list, or DIT would fail later."""
    response = mounted.render(
        {
            "command": "xvg_compare",
            "files": ["xvg/gyrate.xvg", "xvg/rmsd.xvg"],
            "values": {"columns": ["1"]},
        }
    )

    assert response.status_code == 400
    assert response.json()["errors"][0]["field"] == "columns"


@pytest.mark.parametrize("columns", (["1,2"], ["1,2", "3"]))
def test_render_sends_one_shared_column_list(mounted, columns):
    """``xvg_ave_bar`` reads only ``columns[0]``, so ``-c`` carries one value."""
    response = mounted.render(
        {
            "command": "xvg_ave_bar",
            "files": ["xvg/gyrate.xvg", "xvg/rmsd.xvg"],
            "values": {"columns": columns},
        }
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


def test_cancel_stops_the_running_job(runs_dir, workspace):
    """The cancel route still retires an active job (the UI has no button)."""
    with Harness(runs_dir, spawn=FakeSpawn(BlockingProcess)) as harness:
        harness.mount(workspace)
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
        "/?command=xvg_show&file=xvg/gyrate.xvg",
        "/?command=xpm_show&file=xpm/gibbs.xpm",
        "/?command=xvg_compare&file=xvg/gyrate.xvg&file=xvg/rmsd.xvg",
        "/static/app.css",
        "/static/app.js",
    )

    for path in pages:
        assert mounted.client.get(path).status_code == 200, path

    assert mounted.spawn.calls == []
    assert _tree_snapshot(workspace) == before


def test_a_page_load_never_draws_anything(mounted):
    """Picking a file is not a request to draw: only the button draws."""
    before = _tree_snapshot(str(mounted.runs_dir))

    for query in (
        "?command=xvg_show&file=xvg/gyrate.xvg",
        "?command=xvg_compare&file=xvg/gyrate.xvg&file=xvg/rmsd.xvg",
        "?command=xvg_ave_bar&file=xvg/gyrate.xvg",
        "?command=xpm_show&file=xpm/gibbs.xpm",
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
    assert "grid-template-columns: 180px minmax(0, 1fr) 300px" in css


def test_stylesheet_falls_back_to_one_column_on_narrow_screens():
    """≤1100px stacks the three columns instead of hiding one behind a drawer."""
    css = (app_module.STATIC_DIR / "app.css").read_text(encoding="utf-8")

    assert "@media (max-width: 1100px)" in css
    assert ".workbench { display: block; }" in css


def test_script_draws_only_on_click():
    """The client has no debounce, no queue and no render on page load."""
    script = (app_module.STATIC_DIR / "app.js").read_text(encoding="utf-8")

    assert "function draw" in script
    assert "renderBtn" in script
    assert "addEventListener('click', draw)" in script
    assert "/api/render" in script
    assert "/api/job/" in script
    assert "/chart/" in script
    # the auto redraw machinery is gone, not merely disabled
    assert "DEBOUNCE" not in script
    assert "queued" not in script
    assert "function schedule" not in script
    assert "/x/params" not in script
    boot_body = script.split("function boot()", 1)[1].split("  }", 1)[0]
    assert "draw" not in boot_body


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

    application = app_module.create_app(root=str(work), spawn=FakeSpawn())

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
    """Not writable is reported at start up, not when the user clicks 绘制."""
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

    with Harness(None, root=workspace) as harness:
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


def test_lifespan_stops_a_running_job(runs_dir, workspace):
    """Leaving the application context terminates the active job."""
    with Harness(runs_dir, spawn=FakeSpawn(BlockingProcess)) as harness:
        harness.mount(workspace)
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
