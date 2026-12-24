"""Automatic ``.dit`` traceability sidecars for commands that write files.

A :class:`RunTrace` is active only while ``DIT.run`` executes one command. It
collects warnings/errors, input paths, actual output paths, and writes a strict
JSON manifest next to the primary output when at least one output file exists.
Direct command-class calls without an active run trace do nothing.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import os
import platform
import re
import subprocess
import sys
import threading
import time
import uuid
from typing import Any, Iterable, Optional

SCHEMA_VERSION = 1
KIND = "dit.trace"

_ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
_TIMESTAMP_LINE_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}(?:[.,]\d+)?(?:Z|[+-]\d{2}:?\d{2})?\s*$"
)
_TIMESTAMP_PREFIX_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}(?:[.,]\d+)?(?:Z|[+-]\d{2}:?\d{2})?\s*"
)
_PREFIX_RE = re.compile(r"^(?:Warning|Error|CRITICAL|Info|Debug)\s*->\s*")
_STATE = threading.local()
_GIT_CACHE: dict[str, tuple[Optional[str], Optional[bool]]] = {}


def _stack() -> list:
    stack = getattr(_STATE, "stack", None)
    if stack is None:
        stack = []
        _STATE.stack = stack
    return stack


def current() -> Optional["RunTrace"]:
    """Return the active run trace for this thread, or ``None``."""
    stack = getattr(_STATE, "stack", None)
    return stack[-1] if stack else None


def _abspath(path: Any) -> str:
    return os.path.abspath(os.fspath(path))


def _clean_message(message: Any) -> str:
    text = _ANSI_RE.sub("", str(message))
    lines = text.splitlines()
    while lines and _TIMESTAMP_LINE_RE.match(lines[0].strip()):
        lines.pop(0)
    if lines:
        lines[0] = _TIMESTAMP_PREFIX_RE.sub("", lines[0])
    text = "\n".join(lines).strip()
    return _PREFIX_RE.sub("", text).strip()


def _flatten_paths(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, (str, os.PathLike)):
        text = os.fspath(value)
        return [text] if text != "" else []
    if isinstance(value, (list, tuple, set)):
        result: list[str] = []
        for item in value:
            result.extend(_flatten_paths(item))
        return result
    return [os.fspath(value)]


def _hash_file(path: str) -> tuple[int, str]:
    digest = hashlib.sha256()
    size = 0
    with open(path, "rb") as handle:
        while True:
            chunk = handle.read(1024 * 1024)
            if not chunk:
                break
            size += len(chunk)
            digest.update(chunk)
    return size, digest.hexdigest()


def _git_root() -> Optional[str]:
    directory = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.exists(os.path.join(directory, ".git")):
            return directory
        parent = os.path.dirname(directory)
        if parent == directory:
            return None
        directory = parent


def _git_info() -> tuple[Optional[str], Optional[bool]]:
    root = _git_root()
    key = root or ""
    if key in _GIT_CACHE:
        return _GIT_CACHE[key]
    result: tuple[Optional[str], Optional[bool]] = (None, None)
    if root is not None:
        try:
            commit_proc = subprocess.run(
                ["git", "rev-parse", "HEAD"],
                cwd=root,
                capture_output=True,
                text=True,
                timeout=5,
            )
            if commit_proc.returncode == 0:
                commit = commit_proc.stdout.strip() or None
                status_proc = subprocess.run(
                    ["git", "status", "--porcelain"],
                    cwd=root,
                    capture_output=True,
                    text=True,
                    timeout=10,
                )
                dirty = (
                    bool(status_proc.stdout.strip())
                    if status_proc.returncode == 0
                    else None
                )
                result = (commit, dirty)
        except Exception:
            result = (None, None)
    _GIT_CACHE[key] = result
    return result


def output_exists(path: Optional[str]) -> bool:
    """Return True if ``path`` or its paired ``.dit`` file already exists."""
    if path is None or path == "":
        return False
    return os.path.exists(path) or os.path.exists(f"{path}.dit")


def unique_timestamped_output(
    path: str, timestamp: Optional[str] = None
) -> tuple[str, str]:
    """Return ``(available_path, timestamp)`` using the existing rename formula.

    The first candidate matches the historical rename formula
    ``root_<timestamp>.ext``. If that candidate or its ``.dit`` also exists,
    ``_2``, ``_3`` ... is appended so an old ``.dit`` can never be overwritten.
    """
    if timestamp is None:
        timestamp = time.strftime("%Y%m%d%H%M%S", time.localtime())
    root, ext = os.path.splitext(path)
    if ext:
        first = f"{root}_{timestamp}{ext}"
        if not output_exists(first):
            return first, timestamp
        count = 2
        while True:
            candidate = f"{root}_{timestamp}_{count}{ext}"
            if not output_exists(candidate):
                return candidate, timestamp
            count += 1
    first = f"{path}_{timestamp}"
    if not output_exists(first):
        return first, timestamp
    count = 2
    while True:
        candidate = f"{path}_{timestamp}_{count}"
        if not output_exists(candidate):
            return candidate, timestamp
        count += 1


def register_input(path: Any) -> None:
    trace = current()
    if trace is not None:
        trace.register_input(path)


def register_output(path: Any) -> None:
    trace = current()
    if trace is not None:
        trace.register_output(path)


def set_inputs(paths: Any) -> None:
    trace = current()
    if trace is not None:
        trace.set_inputs(paths)


def set_anchor(path: Any) -> None:
    trace = current()
    if trace is not None:
        trace.set_anchor(path)


def set_requested(output: Any = None, csv: Any = None) -> None:
    trace = current()
    if trace is not None:
        trace.requested_output = output
        trace.requested_csv = csv


def record_warning(message: Any) -> None:
    trace = current()
    if trace is not None:
        trace.record_warning(message)


def record_error(message: Any) -> None:
    trace = current()
    if trace is not None:
        trace.record_error(message)


class TraceContext:
    """Context manager installing a :class:`RunTrace` on the current thread."""

    def __init__(self, command: str, argv: Iterable[str]):
        self.trace = RunTrace(command, argv)
        self._popped = False

    def __enter__(self) -> "RunTrace":
        _stack().append(self.trace)
        return self.trace

    def __exit__(self, exc_type, exc, tb) -> None:
        stack = _stack()
        if stack and stack[-1] is self.trace and not self._popped:
            stack.pop()
            self._popped = True


def start(command: str, argv: Iterable[str]) -> TraceContext:
    return TraceContext(command, list(argv))


class RunTrace:
    """State collected while one CLI command executes."""

    def __init__(self, command: str, argv: Iterable[str]):
        self.command = command
        self.argv = [str(token) for token in argv]
        self.cwd = _abspath(os.getcwd())
        self.inputs: list[str] = []
        self.outputs: list[str] = []
        self.warnings: list[str] = []
        self.errors: list[str] = []
        self.requested_output: Any = None
        self.requested_csv: Any = None
        self.anchor_override: Optional[str] = None
        self.exit_code: Optional[int] = None

    def register_input(self, path: Any) -> None:
        if path in (None, ""):
            return
        absolute = _abspath(path)
        if absolute not in self.inputs:
            self.inputs.append(absolute)

    def set_inputs(self, paths: Any) -> None:
        self.inputs = []
        for path in _flatten_paths(paths):
            self.register_input(path)

    def register_output(self, path: Any) -> None:
        if path in (None, ""):
            return
        absolute = _abspath(path)
        if absolute not in self.outputs:
            self.outputs.append(absolute)

    def set_anchor(self, path: Any) -> None:
        if path in (None, ""):
            self.anchor_override = None
        else:
            self.anchor_override = _abspath(path)

    def record_warning(self, message: Any) -> None:
        text = _clean_message(message)
        if text:
            self.warnings.append(text)

    def record_error(self, message: Any) -> None:
        text = _clean_message(message)
        if text:
            self.errors.append(text)

    def record_exception(self, exc: BaseException) -> None:
        from utils import DITError

        if isinstance(exc, DITError):
            message = _clean_message(exc.message)
        elif isinstance(exc, SystemExit):
            if isinstance(exc.code, str):
                message = _clean_message(exc.code)
            elif exc.code in (None, 0):
                message = ""
            else:
                message = _clean_message(str(exc))
                if message == str(exc.code):
                    message = ""
        else:
            message = _clean_message(str(exc)) or exc.__class__.__name__
        if not message:
            return
        if self.errors and self.errors[-1] == message:
            return
        self.errors.append(message)

    def _match_requested(self, actuals: list[str], requested: Any) -> Optional[str]:
        if requested in (None, ""):
            return None
        req = _abspath(requested)
        if req in actuals:
            return req
        candidates = [req]
        if not os.path.splitext(req)[1]:
            for suffix in (
                ".html",
                ".png",
                ".pdf",
                ".svg",
                ".eps",
                ".jpg",
                ".jpeg",
                ".webp",
                ".tif",
                ".tiff",
            ):
                candidates.append(f"{req}{suffix}")
        for candidate in candidates:
            if candidate in actuals:
                return candidate
        patterns = []
        for candidate in candidates:
            parts = candidate.split(".")
            if len(parts) > 1:
                root = ".".join(parts[:-1])
                ext = parts[-1]
                patterns.append(
                    re.compile(rf"^{re.escape(root)}_\d{{14}}(?:_\d+)?\.{re.escape(ext)}$")
                )
            root, suffix = os.path.splitext(candidate)
            if suffix:
                patterns.append(
                    re.compile(
                        rf"^{re.escape(root)}_\d{{14}}(?:_\d+)?{re.escape(suffix)}$"
                    )
                )
            elif candidate.lower().endswith(".html") is False:
                patterns.append(
                    re.compile(
                        rf"^{re.escape(candidate)}_\d{{14}}(?:_\d+)?\.html$"
                    )
                )
                patterns.append(
                    re.compile(
                        rf"^{re.escape(candidate)}_\d{{14}}(?:_\d+)?$"
                    )
                )
        for actual in actuals:
            for pattern in patterns:
                if pattern.match(actual):
                    return actual
        return None

    def _choose_anchor(
        self, actuals: list[str]
    ) -> tuple[Optional[str], list[str]]:
        if self.anchor_override is not None:
            return self.anchor_override, list(actuals)
        anchor = self._match_requested(actuals, self.requested_output)
        if (
            anchor is None
            and self.requested_output not in (None, "")
            and self.command in {"dssp", "xvg_rama"}
        ):
            return _abspath(self.requested_output), list(actuals)
        if anchor is None:
            anchor = self._match_requested(actuals, self.requested_csv)
        if anchor is None:
            anchor = actuals[0]
        ordered = [anchor] + [path for path in actuals if path != anchor]
        return anchor, ordered

    def finalize(self) -> Optional[str]:
        try:
            actuals: list[str] = []
            for path in self.outputs:
                if os.path.isfile(path) and path not in actuals:
                    actuals.append(path)
            if not actuals:
                return None

            input_records: list[dict[str, Any]] = []
            for path in self.inputs:
                try:
                    size, digest = _hash_file(path)
                except OSError as exc:
                    message = f"unable to read input {path}: {exc}"
                    if message not in self.errors:
                        self.errors.append(message)
                    continue
                input_records.append(
                    {"path": path, "size": size, "sha256": digest}
                )

            output_records: list[dict[str, Any]] = []
            anchor, ordered = self._choose_anchor(actuals)
            for path in ordered:
                try:
                    size, digest = _hash_file(path)
                except OSError as exc:
                    message = f"unable to read output {path}: {exc}"
                    if message not in self.errors:
                        self.errors.append(message)
                    continue
                output_records.append(
                    {"path": path, "size": size, "sha256": digest}
                )
            if not output_records:
                return None

            exit_code = 0 if self.exit_code is None else int(self.exit_code)
            errors = list(self.errors)
            status = "success" if exit_code == 0 and not errors else "failure"
            if status == "failure" and not errors and exit_code != 0:
                errors.append(f"command exited with status {exit_code}")
            manifest_path = f"{anchor}.dit"
            if os.path.exists(manifest_path):
                # Never silently overwrite an old sidecar.
                candidate, _ = unique_timestamped_output(manifest_path)
                manifest_path = candidate

            commit, dirty = _git_info()
            created_at = datetime.datetime.now(datetime.timezone.utc).strftime(
                "%Y-%m-%dT%H:%M:%SZ"
            )
            payload = {
                "schema_version": SCHEMA_VERSION,
                "kind": KIND,
                "run_id": str(uuid.uuid4()),
                "created_at": created_at,
                "dit_version": _version(),
                "git_commit": commit,
                "git_dirty": dirty,
                "command": self.command,
                "argv": list(self.argv),
                "cwd": self.cwd,
                "inputs": input_records,
                "outputs": output_records,
                "result": {
                    "status": status,
                    "exit_code": exit_code,
                    "warnings": list(self.warnings),
                    "errors": errors,
                },
                "environment": {
                    "python": platform.python_version(),
                    "platform": f"{platform.system()}-{platform.machine()}",
                },
            }
            self._write_atomic(manifest_path, payload)
            return manifest_path
        except Exception as exc:  # pragma: no cover - exercised via failures
            print(
                f"Warning -> unable to write .dit trace manifest: {exc}",
                file=sys.stderr,
            )
            return None

    @staticmethod
    def _write_atomic(path: str, payload: dict[str, Any]) -> None:
        text = (
            json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False)
            + "\n"
        )
        directory = os.path.dirname(os.path.abspath(path)) or "."
        temp_path = os.path.join(
            directory, f".{os.path.basename(path)}.{uuid.uuid4().hex}.tmp"
        )
        try:
            with open(temp_path, "w", encoding="utf-8") as handle:
                handle.write(text)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_path, path)
        except BaseException:
            try:
                if os.path.exists(temp_path):
                    os.unlink(temp_path)
            except OSError:
                pass
            raise


def _version() -> str:
    try:
        from version import __version__

        return __version__
    except Exception:
        return "unknown"
