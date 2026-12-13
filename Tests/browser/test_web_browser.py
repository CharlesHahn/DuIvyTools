"""Browser level checks that the python suite cannot reach.

The workbench fills the title and the axis labels from the file header once
``/api/inspect`` answers. That is browser state, so a route test cannot see it:
these tests drive a real headless Chrome through the DOM and read the field
values back.

They also start the real server with ``--port 0``, which is the only way to
notice that the announced URL must carry the port the operating system picked
rather than ``:0``.

The whole module is skipped when node or a Chrome build is missing, so a machine
without a browser still runs the rest of the suite.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
DIT_ENTRY = REPO_ROOT / "DuIvyTools" / "DuIvyTools" / "DIT.py"
DRIVER = Path(__file__).resolve().parent / "drive.cjs"
RESIZE_DRIVER = Path(__file__).resolve().parent / "resize.cjs"
PICKED_XVG = REPO_ROOT / "Tests" / "fixtures" / "xvg" / "gyrate.xvg"
SECOND_XVG = REPO_ROOT / "Tests" / "fixtures" / "xvg" / "rmsf.xvg"

CHROME_CANDIDATES = (
    Path(os.environ.get("PROGRAMFILES", "C:/Program Files"))
    / "Google/Chrome/Application/chrome.exe",
    Path(os.environ.get("PROGRAMFILES(X86)", "C:/Program Files (x86)"))
    / "Google/Chrome/Application/chrome.exe",
    Path(os.environ.get("PROGRAMFILES", "C:/Program Files"))
    / "Microsoft/Edge/Application/msedge.exe",
    Path(os.environ.get("PROGRAMFILES(X86)", "C:/Program Files (x86)"))
    / "Microsoft/Edge/Application/msedge.exe",
    Path("/usr/bin/google-chrome"),
    Path("/usr/bin/chromium"),
    Path("/usr/bin/chromium-browser"),
)

URL_RE = re.compile(r"web interface:\s*(http://\S+)")
START_TIMEOUT = 90.0


def _chrome() -> str | None:
    """The browser executable to drive, or ``None`` when there is none."""
    for candidate in CHROME_CANDIDATES:
        if candidate.is_file():
            return str(candidate)
    return None


def _node() -> str | None:
    """The node executable, or ``None`` when it is not installed."""
    return shutil.which("node")


def _start_server(runs_dir: Path) -> tuple[subprocess.Popen, str]:
    """Run ``dit web --port 0`` and return the process and the URL it announced."""
    process = subprocess.Popen(
        [
            sys.executable,
            str(DIT_ENTRY),
            "web",
            "--port",
            "0",
            "--no-browser",
            "--runs",
            str(runs_dir),
        ],
        cwd=str(runs_dir.parent),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=dict(os.environ, PYTHONIOENCODING="utf-8"),
    )
    assert process.stdout is not None
    collected = []
    while True:
        line = process.stdout.readline()
        if not line:
            process.kill()
            raise AssertionError(
                "dit web exited before announcing a URL: " + "".join(collected)
            )
        collected.append(line)
        match = URL_RE.search(line)
        if match:
            return process, match.group(1).rstrip("/")


def _run_driver(base_url: str, chrome: str) -> dict:
    """Drive the page and return the field state the script reports."""
    finished = subprocess.run(
        [
            _node(),
            str(DRIVER),
            base_url,
            str(PICKED_XVG),
            str(SECOND_XVG),
            chrome,
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=240,
    )
    assert finished.returncode == 0, finished.stdout + finished.stderr
    lines = [line for line in finished.stdout.splitlines() if line.strip()]
    assert lines, "the driver printed nothing"
    return json.loads(lines[-1])


def _run_resize_driver(base_url: str, chrome: str) -> dict:
    """Drag the height grip and return the four states the script reports."""
    finished = subprocess.run(
        [_node(), str(RESIZE_DRIVER), base_url, str(PICKED_XVG), chrome],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=300,
    )
    assert finished.returncode == 0, finished.stdout + finished.stderr
    lines = [line for line in finished.stdout.splitlines() if line.strip()]
    assert lines, "the resize driver printed nothing"
    return json.loads(lines[-1])


@pytest.mark.skipif(_node() is None, reason="node is not installed")
@pytest.mark.skipif(_chrome() is None, reason="no Chrome or Edge build found")
def test_the_file_header_fills_the_labels_again_after_a_reload():
    """A blank saved form must not pin the labels as user edited.

    Before the fix the debounced save stored ``title``/``xlabel``/``ylabel`` as
    empty strings before ``/api/inspect`` answered. Restoring them marked the
    fields as user edited, and the defaults of the next file were skipped for
    good, so the labels stayed blank for the rest of the session.
    """
    chrome = _chrome()
    with tempfile.TemporaryDirectory(prefix="dit-browser-") as scratch:
        runs_dir = Path(scratch) / "runs"
        runs_dir.mkdir()
        server, base_url = _start_server(runs_dir)
        try:
            state = _run_driver(base_url, chrome)
        finally:
            server.terminate()
            try:
                server.wait(timeout=30)
            except subprocess.TimeoutExpired:  # pragma: no cover - hung server
                server.kill()

    after_typing = state["afterTyping"]
    after_reload = state["afterReload"]
    after_switch = state["afterSwitch"]

    assert after_typing["title"]["value"], "the title never filled from the header"
    assert after_typing["xlabel"]["value"], "the x label never filled from the header"
    assert after_typing["ylabel"]["value"], "the y label never filled from the header"

    assert after_reload["title"]["value"], "the title is blank again after a reload"
    assert after_reload["xlabel"]["value"], "the x label is blank again after a reload"
    assert after_reload["ylabel"]["value"], "the y label is blank again after a reload"
    for name in ("title", "xlabel", "ylabel"):
        assert not after_reload[name]["pinned"], (
            f"{name} was pinned as user edited by the restore"
        )

    # The second file owns its own header: a frozen card kept the first title.
    assert after_switch["title"]["value"] != after_reload["title"]["value"], (
        "the title stayed on the first file: the field is still pinned"
    )
    assert "RMS fluctuation" in after_switch["title"]["value"], after_switch["title"]
    assert not after_switch["title"]["pinned"], "the second header had to be skipped"

    # A card that opened from the row flashed whenever the pointer crossed the
    # column, so the row no longer opens it and the name waits for a pause.
    hover = state["hover"]
    assert hover["rowHover"] is True, "hovering the row opened the card"
    assert hover["shortlyAfterHover"] is True, "the card opened without a pause"
    assert hover["afterDwell"] is False, "the card never opened on the name"

    # The folder is the click target the field cannot be: a caret has to stay
    # usable, so the picker needs its own button in every row.
    picker = state["picker"]
    assert picker, "the path row has no picker button"
    assert picker["width"] > 0 and picker["height"] > 0, "the picker button collapsed"
    assert picker["label"] == "Choose a file"
    assert any("/api/pick" in call for call in picker["calls"]), picker["calls"]
    assert picker["fieldFocused"] is False, "the button stole the caret from the field"


@pytest.mark.skipif(_node() is None, reason="node is not installed")
@pytest.mark.skipif(_chrome() is None, reason="no Chrome or Edge build found")
def test_the_interactive_figure_height_can_be_dragged():
    """The grip must have height and the frame must follow it.

    A source check cannot see the layout: the workspace column is a flex
    container, and a shrinkable grip collapses to zero height there, which leaves
    the drag with nothing to grab.
    """
    chrome = _chrome()
    with tempfile.TemporaryDirectory(prefix="dit-resize-") as scratch:
        runs_dir = Path(scratch) / "runs"
        runs_dir.mkdir()
        server, base_url = _start_server(runs_dir)
        try:
            state = _run_resize_driver(base_url, chrome)
        finally:
            server.terminate()
            try:
                server.wait(timeout=30)
            except subprocess.TimeoutExpired:  # pragma: no cover - hung server
                server.kill()

    plotted = state["plotted"]
    stretched = state["stretched"]
    restored = state["restored"]

    assert state["before"]["gripHidden"] is True, "the grip showed without a figure"
    assert plotted["gripHidden"] is False, "the plotly frame has no grip"
    assert plotted["gripHeight"] >= 8, "the grip collapsed to zero height"

    assert stretched["card"] >= plotted["card"] + 100, "the card did not grow"
    assert stretched["frame"] >= plotted["frame"] + 100, "the frame did not follow"
    assert stretched["saved"] == str(stretched["card"]), "the height was not kept"

    assert restored["card"] == plotted["card"], "double click did not restore"
    assert restored["saved"] is None, "the restore left a saved height behind"


@pytest.mark.skipif(_node() is None, reason="node is not installed")
def test_port_zero_announces_a_usable_url():
    """``--port 0`` must print the port the operating system picked."""
    with tempfile.TemporaryDirectory(prefix="dit-port-") as scratch:
        runs_dir = Path(scratch) / "runs"
        runs_dir.mkdir()
        server, base_url = _start_server(runs_dir)
        try:
            assert not base_url.endswith(":0"), base_url
            port = base_url.rsplit(":", 1)[-1]
            assert port.isdigit() and int(port) > 0, base_url
            assert service_answers(base_url), f"nothing listens on {base_url}"
        finally:
            server.terminate()
            try:
                server.wait(timeout=30)
            except subprocess.TimeoutExpired:  # pragma: no cover - hung server
                server.kill()


def service_answers(base_url: str) -> bool:
    """Whether the announced URL answers a plain GET."""
    import urllib.error
    import urllib.request

    try:
        with urllib.request.urlopen(base_url + "/", timeout=30) as answer:
            return answer.status == 200
    except (urllib.error.URLError, OSError):
        return False
