"""
CLI smoke tests for the web layer: prove that the command invocation strategy
used by the web UI really works headless.

The web UI never imports DIT command classes in-process. It shells out to the
repository's own ``DIT.py`` by absolute path (not ``-m``, which would resolve to
whatever copy happens to be installed in site-packages) with ``-ns`` (never show
a GUI), ``-eg matplotlib`` (the only engine whose ``final()`` can save a figure)
and an ``-o`` output that points inside a scratch directory. These tests pin that
strategy down with real subprocesses, so a change in DIT that breaks it fails
here instead of inside a browser request.

Scratch directories come from ``tempfile.mkdtemp()`` rather than pytest's
``tmp_path``: the latter requires delete permission when it prunes its base
directory, which restricted environments do not grant.

Written for DuIvyTools unit testing.
"""

import json
import os
import subprocess
import sys
import tempfile

import pytest

PNG_MAGIC = b"\x89PNG\r\n\x1a\n"

#: The entry script the web layer actually spawns (see ``web/jobs.py:DIT_ENTRY``).
DIT_ENTRY = os.path.realpath(
    os.path.join(os.path.dirname(__file__), "..", "..", "DuIvyTools", "DuIvyTools", "DIT.py")
)


def run_dit(args, cwd, timeout=180):
    """Run DIT as a subprocess the same way the web layer does."""
    argv = [sys.executable, DIT_ENTRY, *args]
    return subprocess.run(
        argv,
        cwd=str(cwd),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )


@pytest.fixture
def scratch_dir():
    """A throwaway directory that never needs to be deleted."""
    return tempfile.mkdtemp(prefix="dit-web-smoke-")


@pytest.mark.parametrize(
    "command, fixture_parts, out_name",
    [
        ("xvg_show", ("xvg", "gyrate.xvg"), "xvg_show.png"),
        ("xpm_show", ("xpm", "gibbs.xpm"), "xpm_show.png"),
    ],
)
def test_figure_command_saves_png(
    scratch_dir, fixtures_path, command, fixture_parts, out_name
):
    """A figure command must be able to write a PNG without any display."""
    source = os.path.join(fixtures_path, *fixture_parts)
    assert os.path.exists(source), f"missing fixture: {source}"
    target = os.path.join(scratch_dir, out_name)

    result = run_dit(
        [command, "-f", source, "-ns", "-eg", "matplotlib", "-o", target],
        cwd=scratch_dir,
    )

    assert result.returncode == 0, f"{command} failed:\n{result.stdout}"
    assert os.path.exists(target), f"{command} did not create {target}\n{result.stdout}"
    assert os.path.getsize(target) > 0
    with open(target, "rb") as handle:
        assert handle.read(8) == PNG_MAGIC, f"{command} output is not a PNG"

    manifest_path = target + ".dit"
    assert os.path.isfile(manifest_path), f"{command} did not write {manifest_path}"
    with open(manifest_path, encoding="utf-8") as handle:
        manifest = json.load(handle)
    assert manifest["schema_version"] == 1
    assert manifest["kind"] == "dit.trace"
    assert manifest["command"] == command
    assert manifest["argv"][0] == command
    assert manifest["cwd"] == os.path.abspath(scratch_dir)
    assert manifest["inputs"][0]["path"] == os.path.abspath(source)
    assert manifest["outputs"][0]["path"] == os.path.abspath(target)
    assert manifest["result"]["status"] == "success"
    assert manifest["result"]["exit_code"] == 0
    assert manifest["result"]["errors"] == []
