# -*- coding: utf-8 -*-
"""Server side directory listing for the path driven file area (stdlib only).

The page owns no workspace any more: every input row is one absolute path the
user browsed, dropped or typed. This module is the pure function layer of that
model. It never imports FastAPI and never touches a request, so the route stays a
thin adapter and the listing rules can be exercised directly.

There is deliberately no root boundary: DuIvyTools is a single user local tool,
and the user may keep inputs anywhere on the machine. Confinement stays where it
belongs, on the output side inside the per job run directory.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Dict, List, Optional

from .core import INPUT_SUFFIXES

#: Hard upper bound of entries of one listing, so a pathological directory
#: cannot freeze the request thread or flood the dialog.
LIST_LIMIT = 500

HIDDEN_PREFIX = "."
BYTES_PER_KB = 1024
SIZE_DECIMALS = 1

#: The contract keeps these two fields for the browser dialog; there is no root
#: boundary to report any more, so ``root`` is always empty and ``rel`` is ".".
EMPTY_ROOT = ""
RELATIVE_SELF = "."

#: Browse kind -> every suffix its file list shows, derived from the one input
#: suffix table of ``core`` so a new command input reaches the dialog too.
#: ``"none"`` has no suffix and is not browsable. A family with more than one
#: spelling (``agr`` covers ``.agr`` and ``.xmgr``) lists all of them.
KIND_SUFFIXES: Dict[str, tuple[str, ...]] = {
    kind: tuple(suffixes)
    for kind, suffixes in INPUT_SUFFIXES.items()
    if suffixes
}


def list_directory(
    path: str = "",
    *,
    start: str = "",
    root: str = "",
    kind: str = "xvg",
    limit: Optional[int] = None,
) -> Dict[str, Any]:
    """List the direct children of one directory for the browse dialog.

    An empty ``path`` falls back to ``start`` (the browse directory chosen at
    start up) and then to the process working directory, so the dialog can open
    even when the page has never seen a path. Directories come before files and
    the total is capped by ``limit``; ``truncated`` says whether entries were
    dropped, so the UI can tell the user to narrow the directory instead of
    silently showing a partial list.

    Args:
        path (str): directory to list; empty means ``start`` then the cwd.
        start (str): default directory of the application.
        root (str): when set, browsing is confined to this directory and a
            path outside it is refused; empty means the whole filesystem.
        kind (str): one of the ``KIND_SUFFIXES`` keys; selects the file suffixes.
        limit (Optional[int]): maximum number of entries returned; ``None``
            means ``LIST_LIMIT`` (read late, so tests can lower the cap).

    Returns:
        Dict[str, Any]: ``path``, ``parent``, ``root``, ``rel``, ``dirs``,
        ``files`` (``name`` + ``size_kb``) and ``truncated``.

    Raises:
        ValueError: the path is missing, is not a directory, cannot be read, or
            the kind is unknown.
    """
    suffixes = _suffixes_of(kind)
    base = _resolve(root) if root else None
    directory = _resolve(path or start or (str(base) if base else ""))
    _require_inside(directory, base, path)
    _require_directory(directory, path)
    cap = LIST_LIMIT if limit is None else limit
    try:
        dirs = _subdirs(directory)
        files = _files(directory, suffixes)
    except OSError:
        raise ValueError(f"cannot read directory: {path or directory}") from None
    kept_dirs = dirs[: max(cap, 0)]
    kept_files = files[: max(cap - len(kept_dirs), 0)]
    return {
        "path": str(directory),
        "parent": _parent(directory, base),
        "root": str(base) if base else EMPTY_ROOT,
        "rel": _rel(directory, base),
        "dirs": kept_dirs,
        "files": kept_files,
        "truncated": len(dirs) + len(files) > cap,
    }


def _resolve(raw: str) -> Path:
    """Turn one submitted path into a real absolute path (cwd for relative)."""
    text = os.path.expanduser(str(raw or "").strip())
    candidate = Path(text) if text else Path.cwd()
    if not candidate.is_absolute():
        candidate = Path.cwd() / candidate
    return Path(os.path.realpath(candidate))


def _require_directory(directory: Path, raw: str) -> None:
    """Refuse a path that is missing or is not a directory (a 400 in the route)."""
    label = raw or str(directory)
    if not directory.exists():
        raise ValueError(f"path not found: {label}")
    if not directory.is_dir():
        raise ValueError(f"not a directory: {label}")


def _require_inside(directory: Path, base: Optional[Path], raw: str) -> None:
    """Refuse a directory that sits outside the configured browse root."""
    if base is None:
        return
    if directory != base and not directory.is_relative_to(base):
        raise ValueError(f"path outside root: {raw or directory}")


def _parent(directory: Path, base: Optional[Path]) -> Optional[str]:
    """Parent path, or ``None`` at the browse root or the filesystem root."""
    if base is not None and directory == base:
        return None
    parent = directory.parent
    if base is not None and not (parent == base or parent.is_relative_to(base)):
        return None
    return None if parent == directory else str(parent)


def _rel(directory: Path, base: Optional[Path]) -> str:
    """Path relative to the browse root, POSIX style; ``"."`` without a root."""
    if base is None:
        return RELATIVE_SELF
    return directory.relative_to(base).as_posix() or RELATIVE_SELF


def _subdirs(directory: Path) -> List[str]:
    """Non hidden direct subdirectory names, sorted by lower-cased name."""
    names = [entry.name for entry in directory.iterdir() if _visible_dir(entry)]
    return sorted(names, key=str.lower)


def _visible_dir(entry: Path) -> bool:
    """Whether one entry is a non hidden directory (a symlink is followed)."""
    return not entry.name.startswith(HIDDEN_PREFIX) and entry.is_dir()


def _files(directory: Path, suffixes: tuple[str, ...]) -> List[Dict[str, Any]]:
    """Direct files of one family with their size; unreadable ones are skipped."""
    rows: List[Dict[str, Any]] = []
    ordered = sorted(directory.iterdir(), key=lambda item: item.name)
    for entry in ordered:
        if entry.suffix.lower() not in suffixes or not entry.is_file():
            continue
        size = _size_kb(entry)
        if size is not None:
            rows.append({"name": entry.name, "size_kb": size})
    return rows


def _size_kb(entry: Path) -> Optional[float]:
    """File size in KB rounded to one decimal; ``None`` when stat fails."""
    try:
        return round(entry.stat().st_size / BYTES_PER_KB, SIZE_DECIMALS)
    except OSError:
        return None


def _suffixes_of(kind: str) -> tuple[str, ...]:
    """The suffixes one browse kind filters for (an unknown kind is a bug)."""
    try:
        return KIND_SUFFIXES[kind]
    except KeyError:
        raise ValueError(f"unsupported kind: {kind}") from None
