"""
Test cases for web/app.py, the transport layer of the DIT web interface.

The route layer is the only place where the UI contract can be broken without a
pure function noticing, so the tests here pin the contract itself down:

* the three page states render one at a time and only one (INV-8);
* no GET -- not a page, not ``/x/form``, not ``/api/preview`` -- starts a process
  or touches a workspace file (INV-5);
* the JSON, plain-text and HTML error channels never cross and never leak a
  traceback;
* the response headers (sandboxing plus per-prefix caching) are the documented
  ones, byte for byte;
* a download cannot leave the run directory, and its file name survives UTF-8.

Every run is driven by a `FakeProcess` injected into ``JobManager``, so no DIT
command is ever started for real and nothing is written outside the throwaway
directories this module creates. Scratch directories come from
``tempfile.mkdtemp()`` rather than pytest's ``tmp_path``: the latter needs delete
permission when it prunes its base directory, which restricted environments do
not grant.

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
from urllib.parse import unquote_plus

import pytest
from starlette.requests import Request

# --------------------------------------------------------------------------- #
# Module loading: the real ``web`` package under a private alias
# --------------------------------------------------------------------------- #

SRC_PATH = os.path.realpath(
    os.path.join(os.path.dirname(__file__), "..", "..", "DuIvyTools", "DuIvyTools")
)
if SRC_PATH not in sys.path:
    sys.path.insert(0, SRC_PATH)

# ``Tests/web/__init__.py`` makes this directory the package named ``web`` under
# pytest, which would shadow the DIT ``web`` package. The real package is
# registered under a private alias whose ``__path__`` points at the source
# directory, so ``app.py`` keeps its ordinary relative imports.
PACKAGE = "dit_web_transport"
_package = types.ModuleType(PACKAGE)
_package.__path__ = [os.path.join(SRC_PATH, "web")]
sys.modules.setdefault(PACKAGE, _package)

from fastapi.testclient import TestClient  # noqa: E402  (after the path setup)

app_module = importlib.import_module(f"{PACKAGE}.app")
core = importlib.import_module(f"{PACKAGE}.core")
jobs = importlib.import_module(f"{PACKAGE}.jobs")

FIXTURES = os.path.realpath(os.path.join(os.path.dirname(__file__), "..", "fixtures"))

#: The three mutually exclusive main area containers. A rendered page declares
#: exactly one ``data-state`` among them (INV-8).
STATE_ATTRIBUTE = re.compile(r'data-state="(empty|form|result)"')
STATE_NAMES = ("empty", "form", "result")

SECURITY_HEADER_EXPECTATIONS = {
    "content-security-policy": (
        "default-src 'self'; img-src 'self' data:; "
        "style-src 'self' 'unsafe-inline'; script-src 'self'"
    ),
    "x-frame-options": "DENY",
    "x-content-type-options": "nosniff",
    "referrer-policy": "no-referrer",
}

FORM_URL = "/f/xvg/gyrate.xvg"
RUN_FORM = {"command": "xvg_show", "input": "gyrate.xvg"}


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


class LongProcess(FakeProcess):
    """A process whose output is longer than the log tail a page renders."""

    LINES = tuple(f"Info -> line {index}" for index in range(305))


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

    def __init__(self, runs_dir, spawn=None):
        self.spawn = spawn or FakeSpawn()
        self.app = app_module.create_app(
            runs_dir=runs_dir, spawn=self.spawn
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

    def mount(self, path):
        """Mount a workspace through the route the empty state posts to."""
        response = self.client.post(
            "/workspace", data={"root": str(path)}, follow_redirects=False
        )
        assert response.status_code == 302, response.text
        return response

    def submit(self, data):
        """Post a form to /run without following the redirect."""
        return self.client.post("/run", data=data, follow_redirects=False)

    def job(self, job_id):
        """The job object kept by the runner (``None`` when unknown)."""
        return self.store["jobs"].get(job_id)

    def job_id_of(self, response):
        """Read the job id out of a 302 to ``/j/{job_id}``."""
        location = response.headers["location"]
        assert location.startswith("/j/"), location
        return location.rsplit("/", 1)[-1]

    def settle(self, job_id, statuses=("done", "failed", "cancelled"),
               timeout=15.0):
        """Wait for one job to reach a terminal status."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            job = self.job(job_id)
            if job is not None and job.status in statuses:
                return job
            time.sleep(0.01)
        raise AssertionError(f"job {job_id} did not settle within {timeout}s")

    def run_and_wait(self, data):
        """Submit a form, wait for the job and return ``(job, S2 html)``."""
        response = self.submit(data)
        assert response.status_code == 302, response.text
        job = self.settle(self.job_id_of(response))
        page = self.client.get(f"/j/{job.id}")
        assert page.status_code == 200, page.text
        return job, page.text


# --------------------------------------------------------------------------- #
# Fixtures
# --------------------------------------------------------------------------- #


def _fixture(*parts):
    """Absolute path of one repository fixture file."""
    return os.path.join(FIXTURES, *parts)


@pytest.fixture(scope="module")
def workspace():
    """A workspace holding one consumable file per kind plus a decoy."""
    root = tempfile.mkdtemp(prefix="dit-web-routes-ws-")
    os.makedirs(os.path.join(root, "sub"), exist_ok=True)
    shutil.copy2(_fixture("xvg", "gyrate.xvg"), os.path.join(root, "gyrate.xvg"))
    shutil.copy2(_fixture("xvg", "rmsd.xvg"), os.path.join(root, "sub", "rmsd.xvg"))
    shutil.copy2(_fixture("xpm", "gibbs.xpm"), os.path.join(root, "gibbs.xpm"))
    shutil.copy2(_fixture("ndx", "hbond.ndx"), os.path.join(root, "hbond.ndx"))
    shutil.copy2(_fixture("gro", "test.gro"), os.path.join(root, "test.gro"))
    # A gmx ascii dump: no command consumes it by file kind, but ``dssp`` and
    # ``dccm_ascii`` need it in their file pickers.
    shutil.copy2(_fixture("dccm", "covapic.dat"), os.path.join(root, "covapic.dat"))
    # No command consumes .mdp, so the sidebar must never offer it (rule 5).
    shutil.copy2(_fixture("mdp", "test.mdp"), os.path.join(root, "test.mdp"))
    return root


@pytest.fixture
def runs_dir():
    """A throwaway root for the per-job scratch directories."""
    return tempfile.mkdtemp(prefix="dit-web-routes-runs-")


@pytest.fixture
def cache_dir(monkeypatch):
    """Point the recent workspace store at a throwaway directory."""
    path = tempfile.mkdtemp(prefix="dit-web-routes-cache-")
    monkeypatch.setenv(core.CACHE_DIR_ENV, path)
    return path


@pytest.fixture
def harness(runs_dir, cache_dir):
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


def _states(html):
    """The set of main area states a rendered page declares (INV-8)."""
    return set(STATE_ATTRIBUTE.findall(html))


def _assert_single_state(html, expected):
    """Assert one page renders exactly one main area state."""
    assert _states(html) == {expected}, f"expected only {expected}"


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


def _page_context(mounted, view="empty"):
    """Build the page context exactly as a GET handler hands it to the template."""
    request = Request(
        {
            "type": "http",
            "http_version": "1.1",
            "method": "GET",
            "path": "/",
            "raw_path": b"/",
            "query_string": b"",
            "headers": [],
            "scheme": "http",
            "server": ("testserver", 80),
            "client": ("testclient", 50000),
            "root_path": "",
            "app": mounted.app,
        }
    )
    return app_module._page_context(mounted.app.state.ctx, request, view)


def _finished_job(harness, filename=None, content=b"payload"):
    """Run one job and optionally drop an artifact into its directory."""
    response = harness.submit(RUN_FORM)
    job = harness.settle(harness.job_id_of(response))
    if filename is not None:
        (job.run_dir / filename).write_bytes(content)
    return job


def _boom():
    """A route that always fails, used to exercise the 500 channel."""
    raise RuntimeError("boom")


# --------------------------------------------------------------------------- #
# S0: the empty state and mounting a workspace
# --------------------------------------------------------------------------- #


def test_index_without_workspace_is_the_empty_state(harness):
    """A fresh application shows the mount form and nothing else."""
    page = harness.client.get("/")

    assert page.status_code == 200
    assert "text/html" in page.headers["content-type"]
    _assert_single_state(page.text, "empty")
    assert 'name="root"' in page.text


def test_index_always_renders_the_entry_state(mounted):
    """``/`` is the stable entry: it renders S0 even while an action is selected."""
    mounted.client.get(FORM_URL)
    assert mounted.store["selected"] is not None

    page = mounted.client.get("/")

    assert page.status_code == 200
    _assert_single_state(page.text, "empty")
    assert mounted.store["selected"] is not None


def test_mount_workspace_redirects_to_the_index(harness, workspace):
    """A successful mount answers 302 to ``/`` and lists the workspace files."""
    response = harness.mount(workspace)
    page = harness.client.get("/")

    assert response.headers["location"] == "/"
    assert page.status_code == 200
    _assert_single_state(page.text, "empty")
    assert os.path.realpath(workspace) in page.text
    assert "gyrate.xvg" in page.text
    assert "gibbs.xpm" in page.text


def test_mount_workspace_lists_only_consumable_kinds(mounted):
    """Only the four kinds a command reads are offered (ui-design §4)."""
    page = mounted.client.get("/")

    for name in ("gyrate.xvg", "gibbs.xpm", "hbond.ndx", "test.gro"):
        assert name in page.text
    assert "test.mdp" not in page.text


def test_mount_workspace_indexes_nested_files(mounted):
    """A file in a subdirectory is listed under its workspace relative path."""
    assert "sub/rmsd.xvg" in mounted.client.get("/").text


def test_mount_workspace_rejects_a_missing_directory(harness):
    """Mounting a path that does not exist redirects back with a banner."""
    missing = os.path.join(tempfile.mkdtemp(prefix="dit-web-routes-x-"), "gone")

    response = harness.client.post(
        "/workspace", data={"root": missing}, follow_redirects=False
    )

    assert response.status_code == 302
    location = response.headers["location"]
    assert location.startswith("/?error=")
    page = harness.client.get(location)
    assert page.status_code == 200
    _assert_single_state(page.text, "empty")
    assert "目录不存在" in page.text


def test_mount_workspace_rejects_a_file(harness, workspace):
    """A regular file is not a workspace root."""
    response = harness.client.post(
        "/workspace",
        data={"root": os.path.join(workspace, "gyrate.xvg")},
        follow_redirects=False,
    )

    assert response.status_code == 302
    assert "error=" in response.headers["location"]


def test_mount_workspace_requires_the_root_field(harness):
    """An empty or missing ``root`` field redirects back with a banner."""
    for body in ({"root": ""}, {"root": "   "}, {}):
        response = harness.client.post(
            "/workspace", data=body, follow_redirects=False
        )
        assert response.status_code == 302, body
        location = response.headers["location"]
        assert location.startswith("/?error="), body

    page = harness.client.get(location)
    assert page.status_code == 200
    _assert_single_state(page.text, "empty")
    assert "请填写工作区路径" in page.text


def test_mount_workspace_ignores_a_field_named_path(harness, workspace):
    """``root`` is the contract: the old spelling must not mount anything."""
    response = harness.client.post(
        "/workspace", data={"path": workspace}, follow_redirects=False
    )

    assert response.status_code == 302
    assert "error=" in response.headers["location"]
    assert harness.store["root"] is None


def test_mount_workspace_clears_the_previous_selection(harness, workspace):
    """Switching workspaces drops the selection and the form values."""
    harness.mount(workspace)
    assert harness.client.get(FORM_URL).status_code == 200
    assert harness.store["selected"] is not None

    harness.mount(workspace)

    assert harness.store["selected"] is None
    assert harness.store["form_values"] == {}
    _assert_single_state(harness.client.get("/").text, "empty")


# --------------------------------------------------------------------------- #
# S1: selecting a file or a toolbox command
# --------------------------------------------------------------------------- #


def test_file_selection_renders_the_form_state(mounted):
    """Clicking an xvg file opens S1 on the file kind's default command."""
    page = mounted.client.get(FORM_URL)

    assert page.status_code == 200
    _assert_single_state(page.text, "form")
    assert "xvg_show" in page.text
    assert 'action="/run"' in page.text


def test_file_selection_previews_the_real_argv(mounted, runs_dir):
    """The preview block shows the command line the run would execute."""
    page = mounted.client.get(FORM_URL)

    assert "dit xvg_show" in page.text
    assert "-ns" in page.text
    assert "matplotlib" in page.text
    assert os.path.realpath(runs_dir) in page.text


def test_file_selection_shows_the_file_metadata(mounted):
    """The parsed file header is offered without running anything."""
    assert "gyrate.xvg" in mounted.client.get(FORM_URL).text


def test_file_selection_honours_a_command_override(mounted):
    """``?command=`` switches the action of the same file."""
    page = mounted.client.get(f"{FORM_URL}?command=xvg_compare")

    assert page.status_code == 200
    _assert_single_state(page.text, "form")
    assert "xvg_compare" in page.text


def test_file_selection_rejects_a_command_bound_elsewhere(mounted):
    """An action of another file kind is refused, not silently ignored."""
    response = mounted.client.get(f"{FORM_URL}?command=xpm_show")

    assert response.status_code == 400
    assert "text/html" in response.headers["content-type"]


def test_file_selection_rejects_an_unsupported_kind(mounted):
    """``.mdp`` has no command, so it is not a selectable kind."""
    response = mounted.client.get("/f/mdp/test.mdp")

    assert response.status_code == 404
    assert "text/html" in response.headers["content-type"]


def test_file_selection_rejects_a_missing_file(mounted):
    """A path that resolves inside the workspace but does not exist is a 404."""
    assert mounted.client.get("/f/xvg/nope.xvg").status_code == 404


def test_file_selection_rejects_a_path_outside_the_workspace(mounted):
    """``..`` is refused before the file system is asked (confinement)."""
    response = mounted.client.get("/f/xvg/%2E%2E%2Foutside.xvg")

    assert response.status_code == 400
    assert "text/html" in response.headers["content-type"]
    assert "Traceback" not in response.text


def test_file_selection_opens_a_nested_file(mounted):
    """Workspace relative paths reach files below the root."""
    page = mounted.client.get("/f/xvg/sub/rmsd.xvg")

    assert page.status_code == 200
    _assert_single_state(page.text, "form")
    assert "sub/rmsd.xvg" in page.text


def test_toolbox_selection_renders_the_form_state(mounted):
    """A toolbox command opens S1 with a fixed, single action."""
    page = mounted.client.get("/c/mdp_gen")

    assert page.status_code == 200
    _assert_single_state(page.text, "form")
    assert "mdp_gen" in page.text


def test_toolbox_rejects_a_file_command(mounted):
    """Only the four fixed toolbox commands are reachable through ``/c/``."""
    response = mounted.client.get("/c/xvg_show")

    assert response.status_code == 404
    assert "text/html" in response.headers["content-type"]


def test_form_fragment_returns_the_whole_page(mounted):
    """``/x/form`` answers with a full document, so pjax can swap main.content."""
    page = mounted.client.get(
        "/x/form?command=xvg_compare&kind=xvg&name=gyrate.xvg"
    )

    assert page.status_code == 200
    _assert_single_state(page.text, "form")
    assert 'class="content"' in page.text
    assert "xvg_compare" in page.text


def test_form_fragment_keeps_the_selected_file(mounted):
    """Switching the action must not lose the selected file."""
    mounted.client.get(FORM_URL)
    page = mounted.client.get("/x/form?command=xvg_ave&kind=xvg&name=gyrate.xvg")

    assert page.status_code == 200
    assert mounted.store["selected"]["name"] == "gyrate.xvg"
    assert "xvg_ave" in page.text


def test_form_fragment_rejects_an_unknown_kind(mounted):
    """A fragment request naming a non consumable kind is a 400."""
    response = mounted.client.get("/x/form?command=mdp_gen&kind=mdp&name=test.mdp")

    assert response.status_code == 400


# --------------------------------------------------------------------------- #
# /api/preview
# --------------------------------------------------------------------------- #


def test_preview_returns_the_argv_and_the_quoted_command(mounted):
    """A valid form yields the argv, the shell line and no errors."""
    response = mounted.client.post(
        "/api/preview", json={"command": "xvg_show", "form": {"input": ["gyrate.xvg"]}}
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is True
    assert payload["errors"] == []
    assert payload["argv"][0] == "xvg_show"
    assert "-ns" in payload["argv"]
    assert payload["text"].startswith("dit xvg_show")
    assert "-f" in payload["argv"]


def test_preview_confines_the_file_path(mounted):
    """The preview argv carries the absolute workspace path, not the raw token."""
    payload = mounted.client.post(
        "/api/preview", json={"command": "xvg_show", "form": {"input": ["gyrate.xvg"]}}
    ).json()

    inputs = payload["argv"][payload["argv"].index("-f") + 1]
    assert os.path.isabs(inputs)
    assert inputs.endswith("gyrate.xvg")


def test_preview_reports_required_fields(mounted):
    """A missing required field is reported per field, not as a 500."""
    payload = mounted.client.post(
        "/api/preview", json={"command": "xvg_compare", "form": {"input": ["gyrate.xvg"]}}
    ).json()

    assert payload["ok"] is False
    assert [error["field"] for error in payload["errors"]] == ["columns"]


def test_preview_rejects_a_wrong_file_suffix(mounted):
    """A file the command cannot read is refused with its own message."""
    payload = mounted.client.post(
        "/api/preview", json={"command": "xvg_show", "form": {"input": ["gibbs.xpm"]}}
    ).json()

    assert payload["ok"] is False
    assert payload["errors"][0]["field"] == "input"
    assert ".xvg" in payload["errors"][0]["message"]


def test_preview_rejects_a_path_outside_the_workspace(mounted):
    """Escaping the workspace is a field error, not an executed command."""
    payload = mounted.client.post(
        "/api/preview", json={"command": "xvg_show", "form": {"input": ["../outside.xvg"]}}
    ).json()

    assert payload["ok"] is False
    assert payload["errors"][0]["field"] == "input"


def test_preview_rejects_an_unknown_command(mounted):
    """An unknown command name is a 400 in the JSON channel."""
    response = mounted.client.post(
        "/api/preview", json={"command": "rm_the_workspace", "form": {}}
    )

    assert response.status_code == 400
    assert "error" in response.json()


def test_preview_rejects_a_non_json_body(mounted):
    """A body that is not JSON is a 400, not a traceback."""
    response = mounted.client.post(
        "/api/preview", content=b"not json", headers={"content-type": "text/plain"}
    )

    assert response.status_code == 400
    assert "error" in response.json()


# --------------------------------------------------------------------------- #
# POST /run and S2
# --------------------------------------------------------------------------- #


def test_run_redirects_to_the_result_page(mounted):
    """A valid submit starts one job and redirects to its observation window."""
    response = mounted.submit(RUN_FORM)

    assert response.status_code == 302
    assert mounted.job(mounted.job_id_of(response)) is not None


def test_run_spawns_the_dit_entry_inside_the_run_directory(mounted, runs_dir):
    """The argv is the one ``core`` built, plus interpreter and entry script."""
    response = mounted.submit(RUN_FORM)
    job_id = mounted.job_id_of(response)
    argv, kwargs = mounted.spawn.calls[0]

    assert argv[0] == sys.executable
    assert argv[1].endswith("DIT.py")
    assert argv[2] == "xvg_show"
    assert "-ns" in argv and "matplotlib" in argv
    output = argv[argv.index("-o") + 1]
    assert _inside(output, runs_dir)
    assert _inside(kwargs["cwd"], runs_dir)
    assert os.path.dirname(kwargs["cwd"]) == os.path.realpath(runs_dir)
    assert str(mounted.job(job_id).run_dir) == kwargs["cwd"]


def test_result_page_renders_the_result_state(mounted):
    """S2 shows the log tail of the finished job."""
    job, html = mounted.run_and_wait(RUN_FORM)

    _assert_single_state(html, "result")
    assert job.status in ("done", "failed")
    # The log is HTML escaped upstream, so match a token free of ``->``.
    assert "fake run" in html


def test_result_page_lists_the_artifacts(mounted):
    """A produced file is offered for download from the result panel."""
    response = mounted.submit(RUN_FORM)
    job = mounted.settle(mounted.job_id_of(response))
    (job.run_dir / "figure.png").write_bytes(b"\x89PNG\r\n\x1a\nfake")

    page = mounted.client.get(f"/j/{job.id}")

    assert page.status_code == 200
    assert "figure.png" in page.text


def test_result_page_for_an_unknown_job_is_a_404_page(mounted):
    """A stale job id renders the HTML error channel."""
    response = mounted.client.get("/j/deadbeef")

    assert response.status_code == 404
    assert "text/html" in response.headers["content-type"]
    assert "404" in response.text


def test_run_with_an_invalid_form_returns_to_the_form(mounted):
    """A rejected submit redirects back to S1 with the field error visible."""
    response = mounted.submit({"command": "xvg_compare", "input": "gyrate.xvg"})

    assert response.status_code == 302
    location = response.headers["location"]
    assert location.startswith(FORM_URL)
    assert "command=xvg_compare" in location
    assert "error=" in location

    page = mounted.client.get(location)
    assert page.status_code == 200
    _assert_single_state(page.text, "form")
    assert "必填项" in page.text


def test_run_rejects_a_second_active_job(mounted):
    """While one job is active, another submit is refused and explained."""
    mounted.spawn.factory = BlockingProcess
    first = mounted.submit(RUN_FORM)
    assert mounted.job(mounted.job_id_of(first)).status in ("pending", "running")

    second = mounted.submit(RUN_FORM)

    assert second.status_code == 302
    location = second.headers["location"]
    assert location.startswith(FORM_URL)
    assert "already in progress" in unquote_plus(location)
    mounted.spawn.processes[0].release()


# --------------------------------------------------------------------------- #
# Job API
# --------------------------------------------------------------------------- #


def test_job_api_returns_the_log_delta(mounted):
    """``since`` yields only the new lines and the cursor to use next time."""
    response = mounted.submit(RUN_FORM)
    job_id = mounted.job_id_of(response)
    mounted.settle(job_id)

    first = mounted.client.get(f"/api/job/{job_id}?since=0").json()
    assert first["status"] in ("done", "failed")
    assert first["next"] == len(first["lines"]) > 0
    assert "Info -> fake run" in first["lines"]

    second = mounted.client.get(f"/api/job/{job_id}?since={first['next']}").json()
    assert second["lines"] == []
    assert second["next"] == first["next"]


def test_job_api_reports_artifacts(mounted):
    """Produced files are listed with name, relative path, size and kind."""
    response = mounted.submit(RUN_FORM)
    job = mounted.settle(mounted.job_id_of(response))
    (job.run_dir / "figure.png").write_bytes(b"\x89PNG\r\n\x1a\nfake")

    payload = mounted.client.get(f"/api/job/{job.id}").json()

    names = [artifact["name"] for artifact in payload["artifacts"]]
    assert "figure.png" in names
    artifact = next(
        item for item in payload["artifacts"] if item["name"] == "figure.png"
    )
    assert artifact["kind"] == "image"
    assert artifact["size"] == 12
    assert artifact["rel_path"] == "figure.png"


def test_job_api_unknown_job_is_a_json_404(mounted):
    """The API prefix always answers JSON, even for a missing job."""
    response = mounted.client.get("/api/job/deadbeef")

    assert response.status_code == 404
    assert response.json()["error"]


def test_cancel_stops_the_running_job(runs_dir, cache_dir, workspace):
    """Cancelling an active job marks it cancelled and terminates the process."""
    with Harness(runs_dir, spawn=FakeSpawn(BlockingProcess)) as harness:
        harness.mount(workspace)
        response = harness.submit(RUN_FORM)
        job_id = harness.job_id_of(response)
        process = harness.spawn.processes[0]

        payload = harness.client.post(f"/api/job/{job_id}/cancel").json()
        process.release()

        assert payload["ok"] is True
        assert harness.job(job_id).status == "cancelled"
        assert process.terminated is True
        assert harness.client.get(f"/api/job/{job_id}").json()["status"] == (
            "cancelled"
        )


def test_cancel_of_a_finished_job_reports_false(mounted):
    """Cancelling a settled job is a no-op, not an error."""
    response = mounted.submit(RUN_FORM)
    job_id = mounted.job_id_of(response)
    mounted.settle(job_id)

    assert mounted.client.post(f"/api/job/{job_id}/cancel").json()["ok"] is False


# --------------------------------------------------------------------------- #
# Download
# --------------------------------------------------------------------------- #


def test_download_serves_an_artifact(mounted):
    """A produced file is served from the job's own run directory."""
    job = _finished_job(mounted, "figure.png", b"\x89PNG\r\n\x1a\nbody")

    response = mounted.client.get(f"/download/{job.id}/figure.png")

    assert response.status_code == 200
    assert response.content == b"\x89PNG\r\n\x1a\nbody"
    assert response.headers["content-type"] == "image/png"


def test_download_marks_the_artifact_immutable(mounted):
    """Run directories never change, so artifacts may be cached for a year."""
    job = _finished_job(mounted, "table.csv", b"a,b\n1,2\n")

    response = mounted.client.get(f"/download/{job.id}/table.csv")

    assert response.headers["cache-control"] == app_module.ARTIFACT_CACHE_CONTROL
    assert "attachment" in response.headers["content-disposition"]


def test_download_encodes_a_non_ascii_filename(mounted):
    """The header carries an ASCII fallback and the RFC 5987 UTF-8 name."""
    job = _finished_job(mounted, "结果.csv", b"a\n")

    header = mounted.client.get(f"/download/{job.id}/结果.csv").headers[
        "content-disposition"
    ]

    fallback = header.split('filename="', 1)[1].split('"', 1)[0]
    assert fallback.isascii() and fallback.endswith(".csv")
    assert "filename*=UTF-8''" in header
    assert "%E7%BB%93%E6%9E%9C.csv" in header


def test_download_rejects_traversal(mounted):
    """``..`` never reaches the file system: the plain-text channel refuses it."""
    job = _finished_job(mounted, "figure.png")

    response = mounted.client.get(f"/download/{job.id}/%2E%2E%2Frun.log")

    assert response.status_code == 400
    assert "text/plain" in response.headers["content-type"]
    assert "Traceback" not in response.text


def test_download_of_an_unknown_job_is_plain_text(mounted):
    """A missing job is a 404 in the plain-text channel, never an HTML page."""
    response = mounted.client.get("/download/deadbeef/figure.png")

    assert response.status_code == 404
    assert "text/plain" in response.headers["content-type"]


def test_download_of_a_missing_artifact_is_a_404(mounted):
    """A name that points nowhere inside the run directory is a 404."""
    job = _finished_job(mounted)

    response = mounted.client.get(f"/download/{job.id}/absent.png")

    assert response.status_code == 404
    assert "text/plain" in response.headers["content-type"]


# --------------------------------------------------------------------------- #
# Headers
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
    job = _finished_job(mounted, "table.csv", b"a\n")
    download = mounted.client.get(f"/download/{job.id}/table.csv")

    assert page.headers["cache-control"] == app_module.PAGE_CACHE_CONTROL == "no-store"
    assert api.headers["cache-control"] == "no-store"
    assert asset.headers["cache-control"] == app_module.STATIC_CACHE_CONTROL
    assert asset.headers["cache-control"] == "no-cache"
    assert download.headers["cache-control"] == (
        "private, max-age=31536000, immutable"
    )


def test_static_asset_is_served_when_present(mounted):
    """The design system stylesheet is served from the packaged assets."""
    response = mounted.client.get("/static/app.css")

    assert response.status_code in (200, 404)
    assert response.headers["cache-control"] == "no-cache"


# --------------------------------------------------------------------------- #
# Error channels
# --------------------------------------------------------------------------- #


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


def test_unexpected_error_uses_the_page_channel(runs_dir, cache_dir):
    """A crashing page handler answers the error template, without a traceback."""
    application = app_module.create_app(runs_dir=runs_dir, spawn=FakeSpawn())
    application.add_api_route("/boom", _boom)

    with TestClient(application, raise_server_exceptions=False) as client:
        response = client.get("/boom")

    assert response.status_code == 500
    assert "text/html" in response.headers["content-type"]
    assert "internal error" in response.text
    assert "RuntimeError" not in response.text
    assert "Traceback" not in response.text


def test_unexpected_error_uses_the_json_channel(runs_dir, cache_dir):
    """The same crash under ``/api/`` answers JSON."""
    application = app_module.create_app(runs_dir=runs_dir, spawn=FakeSpawn())
    application.add_api_route("/api/boom", _boom)

    with TestClient(application, raise_server_exceptions=False) as client:
        response = client.get("/api/boom")

    assert response.status_code == 500
    assert response.json() == {"error": "internal error"}


def test_token_guard_requires_the_token(runs_dir, cache_dir):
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


@pytest.mark.parametrize("expected", STATE_NAMES)
def test_each_page_renders_exactly_one_main_state(mounted, expected):
    """INV-8: an S0, S1 and S2 response each carry one state container only."""
    if expected == "empty":
        page = mounted.client.get("/")
    elif expected == "form":
        page = mounted.client.get(FORM_URL)
    else:
        response = mounted.submit(RUN_FORM)
        job_id = mounted.job_id_of(response)
        mounted.settle(job_id)
        page = mounted.client.get(f"/j/{job_id}")

    assert page.status_code == 200
    assert _states(page.text) == {expected}
    assert len(STATE_ATTRIBUTE.findall(page.text)) == 1


def test_get_pages_start_no_process_and_write_nothing(mounted, workspace):
    """INV-5: browsing never spawns a job and never touches the workspace."""
    before = _tree_snapshot(workspace)
    pages = (
        "/",
        FORM_URL,
        "/f/xvg/sub/rmsd.xvg",
        f"{FORM_URL}?command=xvg_compare",
        "/c/mdp_gen",
        "/x/form?command=xvg_ave&kind=xvg&name=gyrate.xvg",
        "/static/app.css",
    )

    for path in pages:
        assert mounted.client.get(path).status_code in (200, 404), path

    preview = mounted.client.post(
        "/api/preview", json={"command": "xvg_show", "form": {"input": ["gyrate.xvg"]}}
    )

    assert preview.status_code == 200
    assert mounted.spawn.calls == []
    assert _tree_snapshot(workspace) == before


def test_a_finished_run_leaves_the_workspace_untouched(mounted, workspace):
    """INV-6 from the transport side: output goes to the run directory only."""
    before = _tree_snapshot(workspace)

    mounted.run_and_wait(RUN_FORM)

    assert _tree_snapshot(workspace) == before


def test_result_page_carries_the_cumulative_cursor(mounted):
    """The poller gets the real line count, not the length of the rendered tail.

    ``log_tail`` is capped at 300 lines, so using its length as the polling
    cursor would replay the whole log every tick once a run is chattier.
    """
    mounted.spawn.factory = LongProcess
    response = mounted.submit(RUN_FORM)
    job = mounted.settle(mounted.job_id_of(response))
    total = job.lines_since(0)[1]

    page = mounted.client.get(f"/j/{job.id}")

    assert total == len(LongProcess.LINES)
    assert total > app_module.LOG_TAIL_LINES
    assert f'data-cursor="{total}"' in page.text
    assert 'data-cursor="300"' not in page.text


# --------------------------------------------------------------------------- #
# Template context contract
# --------------------------------------------------------------------------- #


def test_toolbox_context_is_name_label_pairs(mounted):
    """The sidebar's tools come from ``core``, not from a hard-coded list."""
    context = _page_context(mounted)

    assert context["toolbox"] == [
        {"name": name, "label": name} for name in core.TOOLBOX_COMMANDS
    ]


def test_picker_files_include_gmx_ascii_dumps(mounted, workspace):
    """``dssp``/``dccm_ascii`` can pick a ``.dat`` dump from the workspace."""
    payload = app_module._form_payload(
        mounted.app.state.ctx, core.COMMANDS["dssp"], app_module._tool_selection()
    )
    by_name = {item["name"]: item for item in payload["picker_files"]}

    assert "covapic.dat" in by_name
    assert by_name["covapic.dat"]["kind"] == app_module.PICKER_ASCII_KIND
    assert by_name["covapic.dat"]["path"] == os.path.join(
        os.path.realpath(workspace), "covapic.dat"
    )
    assert "gyrate.xvg" in by_name
    assert by_name["gyrate.xvg"]["kind"] == "xvg"


def test_picker_files_are_confined_to_the_workspace(mounted, workspace):
    """Every picker path is absolute and inside the mounted workspace."""
    payload = app_module._form_payload(
        mounted.app.state.ctx, core.COMMANDS["dssp"], app_module._tool_selection()
    )

    assert payload["picker_files"]
    for item in payload["picker_files"]:
        assert os.path.isabs(item["path"]), item
        assert _inside(item["path"], workspace), item


def test_dssp_form_offers_the_ascii_dump(mounted):
    """The rendered picker really lists the ``.dat`` file."""
    page = mounted.client.get("/c/dssp")

    assert page.status_code == 200
    assert "covapic.dat" in page.text


def test_app_module_ships_no_markup_of_its_own(mounted):
    """HTML lives in the templates only; the transport renders, never defines."""
    source = Path(app_module.__file__).read_text(encoding="utf-8")

    assert 'action="/workspace"' not in source
    assert "{% extends" not in source
    assert "<pre" not in source
    page = mounted.client.get(FORM_URL)
    assert "/static/app.js" in page.text
    assert 'class="content"' in page.text


def test_missing_template_is_reported_as_a_broken_install(runs_dir, monkeypatch):
    """A template-less install fails loudly instead of falling back to a second UI."""
    empty = tempfile.mkdtemp(prefix="dit-web-no-templates-")
    monkeypatch.setattr(app_module, "TEMPLATE_DIR", Path(empty))

    with pytest.raises(RuntimeError, match="missing template"):
        app_module.create_app(runs_dir=runs_dir, spawn=FakeSpawn())


# --------------------------------------------------------------------------- #
# Lifespan
# --------------------------------------------------------------------------- #


def test_lifespan_stops_a_running_job(runs_dir, cache_dir, workspace):
    """Leaving the application context terminates the active job."""
    with Harness(runs_dir, spawn=FakeSpawn(BlockingProcess)) as harness:
        harness.mount(workspace)
        response = harness.submit(RUN_FORM)
        job_id = harness.job_id_of(response)
        process = harness.spawn.processes[0]

    process.release()

    assert harness.job(job_id).status == "cancelled"
    assert process.terminated is True


# --------------------------------------------------------------------------- #
# `dit web` wiring (the command itself lives in DIT.py)
# --------------------------------------------------------------------------- #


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


def test_default_runs_directory_is_outside_a_workspace():
    """The scratch root defaults below the user cache directory."""
    default = app_module._default_runs_dir()

    assert default.name == app_module.RUNS_DIR_NAME
    assert ".cache" in default.parts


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
