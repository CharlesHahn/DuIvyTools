# -*- coding: utf-8 -*-
"""Native file dialog for the picker browse mode (stdlib only).

The dialog runs in a child process on purpose. Tk must own the thread that
created it, and a blocking dialog on a worker thread of the server would still
hold the interpreter until the user clicks; a short lived subprocess keeps the
request threadpool untouched and lets the dialog be killed by a timeout.

``import tkinter`` is attempted only inside :func:`picker_available`, because a
Python build without ``python3-tk`` must still be able to serve the browser based
directory listing (browse mode ``"server"``).
"""

from __future__ import annotations

import os
import subprocess
import sys
from typing import Dict, List, Tuple

from .core import INPUT_SUFFIXES

#: Seconds a dialog may stay open before the request gives up; the subprocess is
#: killed on timeout so a forgotten dialog cannot pin a server thread forever.
DIALOG_TIMEOUT = 300

#: Label of one file dialog filter, per input kind.
_KIND_LABELS: Dict[str, str] = {
    "xvg": "XVG",
    "xpm": "XPM",
    "dat": "DAT",
    "agr": "AGR",
    "ndx": "NDX",
    "gro": "GRO",
}

#: Browse kind -> tkinter filetypes, derived from the one input suffix table of
#: ``core``. An unknown kind is refused instead of silently falling back to "all
#: files", which would let the user pick an input the selected command cannot
#: read. Every suffix of a family is offered, so ``agr`` catches both ``.agr``
#: and ``.xmgr``.
FILE_TYPES: Dict[str, List[Tuple[str, str]]] = {
    kind: [
        (
            f"{_KIND_LABELS[kind]} files",
            " ".join(f"*{suffix}" for suffix in suffixes),
        ),
        ("All files", "*"),
    ]
    for kind, suffixes in INPUT_SUFFIXES.items()
    if suffixes
}

#: Child script: one file dialog; a cancelled dialog writes the empty string.
#: ``{initialdir}`` is the optional ``initialdir`` keyword, already quoted with
#: ``repr`` so a path with spaces, quotes or backslashes cannot break the code.
_DIALOG_SCRIPT = r"""
import sys
import tkinter as tk
from tkinter import filedialog

root = tk.Tk()
root.withdraw()
root.attributes("-topmost", True)
path = filedialog.askopenfilename(title="Select an input file",
                                  filetypes={filetypes}{initialdir})
root.destroy()
sys.stdout.write(path or "")
"""


def picker_available() -> bool:
    """Tell whether this host can actually show the native dialog.

    Both halves are required: tkinter must be importable (``python3-tk`` is not
    in every Python build) and, on Linux, a display must be reachable. A remote
    headless server therefore degrades to the browser based listing instead of
    offering a button that can never work.
    """
    try:
        import tkinter  # noqa: F401
    except Exception:
        return False
    if sys.platform.startswith("linux"):
        return bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))
    return True


def pick_file(
    kind: str = "xvg", *, initialdir: str = "", timeout: int = DIALOG_TIMEOUT
) -> str:
    """Show the native file dialog and return the chosen path.

    Args:
        kind (str): one of the ``FILE_TYPES`` keys; selects the file type filter.
        initialdir (str): directory the dialog opens on. Empty, or a path that is
            not a directory, keeps Tk's own default (used on the first pick).
        timeout (int): seconds before the dialog process is killed.

    Returns:
        str: the absolute path the user picked, or ``""`` when cancelled.

    Raises:
        ValueError: the kind has no file type filter.
        RuntimeError: the dialog process failed or timed out (no display, no
            tkinter, or a Tk error).
    """
    proc = _run_dialog(_script(kind, initialdir), timeout)
    if proc.returncode != 0:
        raise RuntimeError(_last_error_line(proc.stderr))
    return proc.stdout.strip()


def _script(kind: str, initialdir: str = "") -> str:
    """Inject the filetypes and the opening directory into the child script."""
    if kind not in FILE_TYPES:
        raise ValueError(f"unsupported kind: {kind}")
    return _DIALOG_SCRIPT.format(
        filetypes=repr(FILE_TYPES[kind]),
        initialdir=_initial_dir_argument(initialdir),
    )


def _initial_dir_argument(initialdir: str) -> str:
    """The ``initialdir`` keyword of the dialog call, or "" for Tk's default.

    ``repr`` is the quoting: the child process parses the script as Python source,
    so a path with spaces, quotes or backslashes must arrive as a valid string
    literal, not as concatenated source text.
    """
    if not initialdir or not os.path.isdir(initialdir):
        return ""
    return ",\n                                  initialdir=" + repr(initialdir)


def _run_dialog(script: str, timeout: int) -> subprocess.CompletedProcess:
    """Run one dialog child with UTF-8 pipes, so non ASCII paths survive."""
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    try:
        return subprocess.run(
            [sys.executable, "-c", script],
            capture_output=True,
            encoding="utf-8",
            env=env,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        raise RuntimeError("dialog timed out (no selection within timeout)") from None


def _last_error_line(stderr: str) -> str:
    """The last stderr line, which carries the real cause on a broken host."""
    lines = [line.strip() for line in (stderr or "").splitlines() if line.strip()]
    return lines[-1] if lines else "dialog process failed"
