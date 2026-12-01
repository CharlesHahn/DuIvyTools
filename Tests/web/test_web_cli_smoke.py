"""
CLI smoke tests for the web layer: prove that the command invocation strategy
used by the web UI really works headless.

The web UI never imports DIT command classes in-process. It shells out to
``python -m DuIvyTools.DuIvyTools.DIT`` with ``-ns`` (never show a GUI),
``-eg matplotlib`` (the only engine whose ``final()`` can save a figure) and an
``-o`` output that points inside a scratch directory. These tests pin that
strategy down with real subprocesses, so a change in DIT that breaks it fails
here instead of inside a browser request.

Scratch directories come from ``tempfile.mkdtemp()`` rather than pytest's
``tmp_path``: the latter requires delete permission when it prunes its base
directory, which restricted environments do not grant.

Written for DuIvyTools unit testing.
"""

import os
import subprocess
import sys
import tempfile

import pytest

PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


def run_dit(args, cwd, timeout=180):
    """Run DIT as a subprocess the same way the web layer does."""
    argv = [sys.executable, "-m", "DuIvyTools.DuIvyTools.DIT", *args]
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


def test_text_command_reports_groups(scratch_dir, fixtures_path):
    """A text-only command must exit cleanly and print its result to stdout."""
    source = os.path.join(fixtures_path, "ndx", "hbond.ndx")
    assert os.path.exists(source), f"missing fixture: {source}"

    result = run_dit(["ndx_show", "-f", source], cwd=scratch_dir)

    assert result.returncode == 0, result.stdout
    assert result.stdout.strip(), "ndx_show printed nothing"


def test_file_command_writes_where_asked(scratch_dir, fixtures_path):
    """A file-writing command must write exactly where ``-o`` points.

    The web layer always passes an explicit ``-o`` inside the per-job scratch
    directory. It cannot rely on DIT's default output names: ``xpm2csv`` derives
    them as ``"dit_" + input[0].split(".")[0] + ".csv"``, which splits on the
    first dot and therefore yields an illegal name for absolute paths
    (``dit_D:\\...\\gibbs.csv``). Always passing ``-o`` sidesteps that entirely.
    """
    source = os.path.join(fixtures_path, "xpm", "gibbs.xpm")
    assert os.path.exists(source), f"missing fixture: {source}"
    target = os.path.join(scratch_dir, "out.csv")

    result = run_dit(["xpm2csv", "-f", source, "-o", target], cwd=scratch_dir)

    assert result.returncode == 0, result.stdout
    assert os.path.exists(target), f"xpm2csv did not write {target}\n{result.stdout}"


def test_interactive_command_gets_eof_instead_of_hanging(scratch_dir, fixtures_path):
    """``find_center`` with an index file asks for input; with no stdin it must die fast.

    This is why the job runner passes ``stdin=subprocess.DEVNULL``: an inherited
    stdin would block the job forever, while a closed one makes the command fail
    immediately with a visible error.
    """
    gro = os.path.join(fixtures_path, "gro", "test.gro")
    ndx = os.path.join(fixtures_path, "ndx", "hbond.ndx")
    assert os.path.exists(gro), f"missing fixture: {gro}"
    assert os.path.exists(ndx), f"missing fixture: {ndx}"

    result = run_dit(["find_center", "-f", gro, ndx], cwd=scratch_dir, timeout=120)

    assert result.returncode != 0, "expected a non-zero exit instead of waiting for input"
