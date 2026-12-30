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

base = os.path.dirname(os.path.realpath(__file__))
if base not in sys.path:
    sys.path.insert(0, base)

from version import __version__

SCHEMA_VERSION = 1
KIND = "dit.trace"

_ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
_TIMESTAMP_PREFIX_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}(?:[.,]\d+)?(?:Z|[+-]\d{2}:?\d{2})?\s*"
)
_PREFIX_RE = re.compile(r"^(?:Warning|Error|CRITICAL|Info|Debug)\s*->\s*")
_STATE = threading.local()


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
    """Strip ANSI colors, leading timestamps, and log prefixes per line."""
    lines: list[str] = []
    for raw in _ANSI_RE.sub("", str(message)).splitlines():
        line = _TIMESTAMP_PREFIX_RE.sub("", raw, count=1)
        line = _PREFIX_RE.sub("", line, count=1)
        lines.append(line)
    while lines and not lines[0].strip():
        lines.pop(0)
    while lines and not lines[-1].strip():
        lines.pop()
    return "\n".join(lines).strip()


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


def _run_git(
    root: str, args: list[str], timeout: float
) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", "-C", root, *args],
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def _git_info(
    source_file: Optional[str] = None,
) -> tuple[Optional[str], Optional[bool]]:
    """Return ``(commit, dirty)`` provenance for the DIT source itself.

    A candidate repository found from the file's directory is accepted only
    when ``source_file`` is the tracked ``DuIvyTools/DuIvyTools/Trace.py`` of
    that repository. A DIT copy installed inside a user project's virtualenv
    is therefore never attributed to the user's commit.
    """
    source = os.path.abspath(source_file or __file__)
    source_dir = os.path.dirname(source)
    try:
        top_proc = _run_git(source_dir, ["rev-parse", "--show-toplevel"], 5)
    except (OSError, subprocess.SubprocessError):
        return (None, None)
    if top_proc.returncode != 0:
        return (None, None)
    root = top_proc.stdout.strip()
    if not root:
        return (None, None)
    expected = os.path.join(root, "DuIvyTools", "DuIvyTools", "Trace.py")
    if os.path.realpath(source) != os.path.realpath(expected):
        return (None, None)
    try:
        tracked_proc = _run_git(
            root,
            ["ls-files", "--error-unmatch", "--", "DuIvyTools/DuIvyTools/Trace.py"],
            5,
        )
    except (OSError, subprocess.SubprocessError):
        return (None, None)
    if tracked_proc.returncode != 0:
        return (None, None)
    try:
        commit_proc = _run_git(root, ["rev-parse", "HEAD"], 5)
    except (OSError, subprocess.SubprocessError):
        return (None, None)
    commit = commit_proc.stdout.strip() if commit_proc.returncode == 0 else ""
    if not commit:
        return (None, None)
    try:
        status_proc = _run_git(root, ["status", "--porcelain"], 10)
    except (OSError, subprocess.SubprocessError):
        return (commit, None)
    if status_proc.returncode != 0:
        return (commit, None)
    return (commit, bool(status_proc.stdout))


def paired_output_exists(path: Optional[str]) -> bool:
    """Return True if ``path`` or its paired ``.dit`` file already exists.

    Passing a manifest path itself is harmless and conservative: its own
    ``.dit`` sibling is also treated as a collision.
    """
    if path is None or path == "":
        return False
    return os.path.exists(path) or os.path.exists(f"{path}.dit")


def unique_timestamped_output(path: str, timestamp: Optional[str] = None) -> str:
    """Return an available path using the historical timestamp rename formula.

    The first candidate is ``root_<timestamp>.ext``; an extensionless path
    becomes ``path_<timestamp>`` in the same directory. If that candidate or
    its ``.dit`` also exists, ``_2``, ``_3`` ... is appended so an old ``.dit``
    can never be overwritten.
    """
    if timestamp is None:
        timestamp = time.strftime("%Y%m%d%H%M%S", time.localtime())
    root, ext = os.path.splitext(path)
    if ext:
        first = f"{root}_{timestamp}{ext}"
        if not paired_output_exists(first):
            return first
        count = 2
        while True:
            candidate = f"{root}_{timestamp}_{count}{ext}"
            if not paired_output_exists(candidate):
                return candidate
            count += 1
    first = f"{path}_{timestamp}"
    if not paired_output_exists(first):
        return first
    count = 2
    while True:
        candidate = f"{path}_{timestamp}_{count}"
        if not paired_output_exists(candidate):
            return candidate
        count += 1


def unique_counted_output(path: str, start: int = 2) -> str:
    """Return ``root_<n>.ext`` (or ``path_<n>``) for the first free counter."""
    root, ext = os.path.splitext(path)
    count = start
    while True:
        candidate = f"{root}_{count}{ext}"
        if not paired_output_exists(candidate):
            return candidate
        count += 1


def register_input(path: Any) -> None:
    trace = current()
    if trace is not None:
        trace.register_input(path)


def register_output(path: Any, primary: bool = False) -> None:
    trace = current()
    if trace is not None:
        trace.register_output(path, primary=primary)


def set_primary_output(path: Any) -> None:
    trace = current()
    if trace is not None:
        trace.set_primary_output(path)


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
        trace.set_requested(output, csv)


def note_requested_output(original: Any, actual: Any) -> None:
    trace = current()
    if trace is not None:
        trace.note_requested_output(original, actual)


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

    def __enter__(self) -> "RunTrace":
        _stack().append(self.trace)
        return self.trace

    def __exit__(self, exc_type, exc, tb) -> None:
        stack = _stack()
        if stack and stack[-1] is self.trace:
            stack.pop()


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
        self.primary_output: Optional[str] = None
        self.requested_output: Any = None
        self.requested_csv: Any = None
        self.requested_output_actual: Optional[str] = None
        self.requested_csv_actual: Optional[str] = None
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

    def register_output(self, path: Any, primary: bool = False) -> None:
        if path in (None, ""):
            return
        absolute = _abspath(path)
        if absolute not in self.outputs:
            self.outputs.append(absolute)
        # The first primary registration is the requested output actually
        # written; later figures renamed for the same -o are secondary.
        if primary and self.primary_output is None:
            self.primary_output = absolute

    def set_primary_output(self, path: Any) -> None:
        if path in (None, ""):
            self.primary_output = None
        else:
            self.primary_output = _abspath(path)

    def set_requested(self, output: Any = None, csv: Any = None) -> None:
        self.requested_output = output
        self.requested_csv = csv

    def note_requested_output(self, original: Any, actual: Any) -> None:
        if original in (None, "") or actual in (None, ""):
            return
        original_abs = _abspath(original)
        actual_abs = _abspath(actual)
        if (
            self.requested_output not in (None, "")
            and _abspath(self.requested_output) == original_abs
        ):
            self.requested_output_actual = actual_abs
        if (
            self.requested_csv not in (None, "")
            and _abspath(self.requested_csv) == original_abs
        ):
            self.requested_csv_actual = actual_abs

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
        if isinstance(exc, SystemExit):
            message = getattr(exc, "message", None)
            if message is None:
                if isinstance(exc.code, str):
                    message = exc.code
                elif exc.code in (None, 0):
                    message = ""
                else:
                    text = str(exc)
                    message = "" if text == str(exc.code) else text
            message = _clean_message(message)
        else:
            message = _clean_message(str(exc)) or exc.__class__.__name__
        if not message:
            return
        if self.errors and self.errors[-1] == message:
            return
        self.errors.append(message)

    def _choose_anchor(
        self, actuals: list[str]
    ) -> tuple[Optional[str], list[str]]:
        if self.anchor_override is not None:
            anchor = self.anchor_override
            if anchor in actuals:
                ordered = [anchor] + [path for path in actuals if path != anchor]
            else:
                ordered = list(actuals)
            return anchor, ordered
        if self.primary_output in actuals:
            anchor = self.primary_output
        elif self.requested_output_actual in actuals:
            anchor = self.requested_output_actual
        elif self.requested_csv_actual in actuals:
            anchor = self.requested_csv_actual
        else:
            anchor = actuals[0]
        ordered = [anchor] + [path for path in actuals if path != anchor]
        return anchor, ordered

    def _existing_outputs(self) -> list[str]:
        actuals: list[str] = []
        for path in self.outputs:
            if os.path.isfile(path) and path not in actuals:
                actuals.append(path)
        return actuals

    @staticmethod
    def _hash_records(paths: list[str], label: str) -> list[dict[str, Any]]:
        records: list[dict[str, Any]] = []
        for path in paths:
            try:
                size, digest = _hash_file(path)
            except OSError as exc:
                print(
                    f"Warning -> unable to read {label} file {path}: {exc}",
                    file=sys.stderr,
                )
                continue
            records.append({"path": path, "size": size, "sha256": digest})
        return records

    @staticmethod
    def _manifest_path(anchor: str) -> str:
        manifest_path = f"{anchor}.dit"
        if os.path.exists(manifest_path):
            # Never silently overwrite an old sidecar.
            return unique_timestamped_output(manifest_path)
        return manifest_path

    def _build_payload(
        self,
        input_records: list[dict[str, Any]],
        output_records: list[dict[str, Any]],
        commit: Optional[str],
        dirty: Optional[bool],
        status: str,
        exit_code: int,
        errors: list[str],
    ) -> dict[str, Any]:
        created_at = datetime.datetime.now(datetime.timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        )
        return {
            "schema_version": SCHEMA_VERSION,
            "kind": KIND,
            "run_id": str(uuid.uuid4()),
            "created_at": created_at,
            "dit_version": __version__,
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

    def finalize(self) -> Optional[str]:
        try:
            actuals = self._existing_outputs()
            if not actuals:
                return None
            anchor, ordered = self._choose_anchor(actuals)
            input_records = self._hash_records(self.inputs, "input")
            output_records = self._hash_records(ordered, "output")
            if not output_records:
                return None
            manifest_path = self._manifest_path(anchor)
            commit, dirty = _git_info()
            exit_code = 0 if self.exit_code is None else int(self.exit_code)
            errors = list(self.errors)
            status = "success" if exit_code == 0 and not errors else "failure"
            if exit_code != 0 and not errors:
                errors.append(f"command exited with status {exit_code}")
            payload = self._build_payload(
                input_records,
                output_records,
                commit,
                dirty,
                status,
                exit_code,
                errors,
            )
            self._write_atomic(manifest_path, payload)
            return manifest_path
        except Exception as exc:  # last resort: tracing must not fail a command
            print(
                "Warning -> unable to write .dit trace manifest: "
                f"{type(exc).__name__}: {exc}",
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
            with open(
                temp_path, "w", encoding="utf-8", newline="\n"
            ) as handle:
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
