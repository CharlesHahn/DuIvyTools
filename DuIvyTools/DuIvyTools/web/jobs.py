"""
jobs module is part of DuIvyTools. This module runs DIT commands in background
subprocesses and buffers their output for the local web interface.

A run starts on ``DEVNULL`` stdin, so a command that calls ``input()`` gets EOF
instead of blocking the server. The one exception is an explicit ``stdin_text``
(``find_center`` reads its index group there): the pipe is then fed one line and
closed before the output watcher starts.

Written by DuIvy and provided to you by GPLv3 license.
"""

import logging
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
from collections import deque
from pathlib import Path
from typing import Any, Callable, Deque, Dict, List, Optional, Tuple, Union

from .core import OutOfRoot, confine

_LOG = logging.getLogger(__name__)

LOG_LIMIT = 2000  # log lines kept in memory for one job
MAX_JOBS = 18  # jobs kept in memory; only finished ones are evicted
CANCEL_GRACE_SECONDS = 3.0  # how long terminate() gets before kill()
REPLACE_GRACE_SECONDS = 2.0  # how long a replaced run gets before kill()

# Absolute path of the DIT entry script. Running it by path guarantees the
# subprocess uses this very checkout; `-m DuIvyTools.DuIvyTools.DIT` resolves
# through sys.path and silently hits an installed copy in site-packages.
DIT_ENTRY = Path(__file__).resolve().parent.parent / "DIT.py"
LOG_FILENAME = "run.log"
#: Marker ``app.py`` writes into the runs root it prepared. Retention only
#: removes a run directory below a marked tree, i.e. scratch this application
#: created, never a directory a mistyped ``--runs`` happened to point at.
RUN_MARKER_NAME = ".dit_web"
JOB_ID_BYTES = 4
LINE_SEPARATORS = "\r\n"
POLL_INTERVAL = 0.02  # exit polling step while a cancelled process drains

STATUS_PENDING = "pending"
STATUS_RUNNING = "running"
STATUS_DONE = "done"
STATUS_FAILED = "failed"
STATUS_CANCELLED = "cancelled"
ACTIVE_STATUSES = frozenset({STATUS_PENDING, STATUS_RUNNING})

RUN_IN_PROGRESS = "a run is already in progress"
DIT_MISSING = "DIT entry script not found: {}"
SPAWN_ERROR = "cannot start process: {}"
EXIT_ERROR = "process exited with status {}"
UNKNOWN_RETURNCODE = -1

PathLike = Union[str, Path]
Spawn = Callable[..., Any]

# DIT logs through colorama, so the child writes ANSI colour/style codes into a
# pipe that carries no terminal. They must go before the text reaches a <pre>
# element or run.log; the pattern only matches ESC-introduced SGR sequences, so
# ordinary bracketed text such as "[INFO]" survives untouched.
_ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")

# DIT's log.error()/critical() emit an "Error -> "/"CRITICAL -> " line and then
# raise DITError, a SystemExit with code 1: a failed command now exits nonzero.
# _settle_locked() still prefers a logged failure line as the job's error
# reason, falling back to the exit-status wording when none was logged, whether
# the exit code is zero or not. ``failed_via_log`` records that the reason came
# from such a line, so it is true for both zero and nonzero exits. The match is
# anchored (after lstrip) so ordinary prose mentioning "Error" is not misread.
_FAILURE_RE = re.compile(r"^(?:Error|CRITICAL) -> ")


class RunInProgress(RuntimeError):
    """Raised when a run is submitted while another one is still active."""


class Job:
    """One DIT run: its command line, its state machine and its log."""

    def __init__(self, job_id: str, command: str, argv: List[str],
                 run_dir: PathLike, log_limit: int = LOG_LIMIT) -> None:
        self.id = job_id
        self.command = command
        self.argv = list(argv)
        self.run_dir = Path(run_dir)
        self.status = STATUS_PENDING
        self.returncode: Optional[int] = None
        self.started = time.monotonic()
        self.ended: Optional[float] = None
        self.error: Optional[str] = None
        self.failed_via_log = False  # error reason came from a logged failure line
        self.process: Optional[Any] = None
        self.log_path = self.run_dir / LOG_FILENAME
        self.created = time.time()
        self._lines: Deque[str] = deque(maxlen=log_limit)
        self._total = 0
        self._stream: Optional[Any] = None
        self._lock = threading.RLock()

    def lines(self) -> List[str]:
        """Snapshot of the log lines currently kept in memory."""
        with self._lock:
            return list(self._lines)

    def tail(self, n: int) -> List[str]:
        """The last ``n`` retained lines (fewer when the buffer is shorter)."""
        if n <= 0:
            return []
        with self._lock:
            return list(self._lines)[-n:]

    def elapsed(self) -> Optional[float]:
        """Seconds since start, frozen at the end; None while still unlaunched."""
        if self.status == STATUS_PENDING:
            return None
        end = self.ended if self.ended is not None else time.monotonic()
        return max(end - self.started, 0.0)

    def lines_since(self, cursor: int) -> Tuple[List[str], int]:
        """Lines written after ``cursor`` and the cursor to use next time.

        The cursor counts every line ever written, so it keeps growing when the
        deque starts dropping old ones; a cursor outside the retained window is
        clamped instead of raising, which keeps a confused client in sync.
        """
        with self._lock:
            total = self._total
            base = total - len(self._lines)
            start = _clamp_cursor(cursor, base, total)
            return list(self._lines)[start - base:], total

    def append_line(self, line: str) -> None:
        """Buffer one output line and mirror it into run.log (ANSI stripped)."""
        clean = _ANSI_RE.sub("", line)
        with self._lock:
            self._lines.append(clean)
            self._total += 1
            self._write_locked(clean)

    def open_log(self) -> None:
        """Create run.log and write the header that makes the run reproducible."""
        with self._lock:
            if self._stream is not None:
                return
            self._stream = self.log_path.open(
                "a", encoding="utf-8", errors="replace")
            # The header is written to the file only: in-memory lines stay a
            # faithful mirror of the child's stdout, so cursors never drift.
            for line in self._header_lines():
                self._write_locked(line)

    def close_log(self) -> None:
        """Append the exit footer and close run.log (idempotent)."""
        with self._lock:
            stream, self._stream = self._stream, None
            if stream is None:
                return
            try:
                stream.write(
                    f"# exit: {self.returncode} status: {self.status}\n")
                stream.close()
            except (OSError, ValueError):
                pass

    def mark_running(self) -> None:
        """Switch from pending to running once the process exists.

        A job cancelled while it was still launching keeps cancelled: the
        replacement path can cancel it before _launch() reaches this point.
        """
        with self._lock:
            if self.status == STATUS_PENDING:
                self.status = STATUS_RUNNING

    def fail_start(self, error: str) -> None:
        """Record a process that could not be created at all."""
        with self._lock:
            if self.status != STATUS_CANCELLED:
                self.status = STATUS_FAILED
            self.error = error
            self.ended = time.monotonic()
        self.close_log()

    def try_cancel(self) -> bool:
        """Move pending/running to cancelled; False when already settled."""
        with self._lock:
            if self.status not in ACTIVE_STATUSES:
                return False
            self.status = STATUS_CANCELLED
            self.ended = time.monotonic()
            return True

    def finish(self, returncode: int) -> None:
        """Record the exit code; a cancelled job keeps its cancelled status."""
        with self._lock:
            self.returncode = returncode
            if self.ended is None:
                self.ended = time.monotonic()
            if self.status != STATUS_CANCELLED:
                self._settle_locked(returncode)
        self.close_log()

    def _settle_locked(self, returncode: int) -> None:
        """Decide the terminal status of a non-cancelled job (lock held)."""
        failure = self._failure_line_locked()
        if returncode != 0:
            self.status = STATUS_FAILED
            if failure is None:
                self.error = EXIT_ERROR.format(returncode)
                return
            self.error = failure
            self.failed_via_log = True
            return
        if failure is None:
            self.status = STATUS_DONE
            self.error = None
            return
        # The command aborted through log.error()/critical(): it failed even
        # though the process reported success, and the log line is the reason.
        self.status = STATUS_FAILED
        self.failed_via_log = True
        self.error = failure

    def _failure_line_locked(self) -> Optional[str]:
        """First buffered DIT error line, if the command reported one (lock held)."""
        for line in self._lines:
            text = line.lstrip()
            if _FAILURE_RE.match(text):
                return text
        return None

    def _header_lines(self) -> List[str]:
        """Human readable preamble of run.log (argv, cwd, start time)."""
        stamp = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(self.created))
        return [f"# command: {self.command}",
                f"# argv: {' '.join(self.argv)}",
                f"# cwd: {self.run_dir}",
                f"# started: {stamp}"]

    def _write_locked(self, line: str) -> None:
        """Append one line to run.log (caller holds the lock)."""
        if self._stream is None:
            return
        self._stream.write(line + "\n")
        self._stream.flush()


class JobManager:
    """Runs one DIT command at a time and keeps the most recent jobs."""

    def __init__(self, runs_root: PathLike, *, spawn: Optional[Spawn] = None,
                 log_limit: int = LOG_LIMIT, max_jobs: int = MAX_JOBS,
                 cancel_grace: float = CANCEL_GRACE_SECONDS,
                 dit_entry: Optional[PathLike] = None) -> None:
        self.runs_root = Path(runs_root)
        self.dit_entry = Path(dit_entry) if dit_entry is not None else DIT_ENTRY
        self._spawn: Spawn = spawn or subprocess.Popen
        self._log_limit = max(int(log_limit), 0)
        self._max_jobs = max(int(max_jobs), 0)
        self._cancel_grace = max(float(cancel_grace), 0.0)
        # Submits get their own lock so the table lock stays free while a
        # superseded process is dying. Order is always _start_lock -> _lock;
        # management calls take only _lock and never wait for a submit.
        self._start_lock = threading.Lock()
        self._lock = threading.RLock()
        self._jobs: Dict[str, Job] = {}

    def start(self, command: str, command_argv: List[str],
              run_dir: PathLike, *, replace: bool = False,
              stdin_text: Optional[str] = None) -> Job:
        """Launch one run; ``command_argv`` already carries the DIT command name.

        With ``replace=True`` an active job is retired instead of raising
        RunInProgress: it is cancelled, terminated and, after at most
        REPLACE_GRACE_SECONDS, killed. It stays in the table as cancelled
        history. The retirement runs outside ``self._lock``, so the manager
        keeps answering status polls while the old process dies.

        ``stdin_text`` is the one line a command may read from its standard
        input (``find_center`` asks for an index group). ``None`` keeps the
        child on ``DEVNULL``, so DIT's ``input()`` gets EOF instead of blocking;
        otherwise the text is written once and the pipe is closed before the
        output watcher starts.
        """
        # The fixed prefix is the only part built here: core.build_argv() owns
        # the flags, so `command` stays display metadata for logs and the UI.
        self._require_entry()
        argv = [sys.executable, str(self.dit_entry)] + list(command_argv)
        # One submit at a time: without this, a second submit arriving while
        # the old job is being retired would see an empty slot and run next to
        # the replacement. Management calls never take this lock.
        with self._start_lock:
            # With nothing to retire the check and the registration stay in
            # one lock hold, so two concurrent submits cannot both take the slot.
            with self._lock:
                superseded = self._claim_active_locked(replace)
                if superseded is None:
                    job = self._add_job_locked(command, argv, run_dir)
            if superseded is not None:
                # Dying can take seconds: the table lock is free here, so
                # status polls keep answering and the watcher can settle.
                self._retire(superseded)
                with self._lock:
                    job = self._add_job_locked(command, argv, run_dir)
            return self._launch(job, stdin_text)

    def get(self, job_id: str) -> Optional[Job]:
        """The job with this id, or None."""
        with self._lock:
            return self._jobs.get(job_id)

    def recent(self) -> List[Job]:
        """Every kept job, newest first."""
        with self._lock:
            return list(reversed(list(self._jobs.values())))

    def lines_since(self, job_id: str, cursor: int) -> Tuple[List[str], int]:
        """Log delta for one job; an unknown id yields nothing at cursor 0."""
        job = self.get(job_id)
        if job is None:
            return [], 0
        return job.lines_since(cursor)

    def cancel(self, job_id: str) -> bool:
        """Cancel one job without blocking the caller on the grace period."""
        job = self.get(job_id)
        if job is None or not job.try_cancel():
            return False
        # terminate() is the cheap, non-blocking part: only the grace period
        # wait is pushed to a thread so the request thread returns at once.
        if _request_exit(job.process):
            self._kill_after_grace_in_background(job.process)
        return True

    def shutdown(self) -> None:
        """Stop every active job (called from the application lifespan)."""
        with self._lock:
            active = [job for job in self._jobs.values()
                      if job.status in ACTIVE_STATUSES]
        for job in active:
            if job.try_cancel() and _request_exit(job.process):
                self._kill_after_grace(job.process)

    def _require_entry(self) -> None:
        """Refuse to spawn a run whose entry script does not exist."""
        if not self.dit_entry.is_file():
            raise FileNotFoundError(DIT_MISSING.format(self.dit_entry))

    def _active_locked(self) -> Optional[Job]:
        """The one running/pending job, if any (caller holds the lock)."""
        return next((job for job in self._jobs.values()
                     if job.status in ACTIVE_STATUSES), None)

    def _add_job_locked(self, command: str, argv: List[str],
                        run_dir: PathLike) -> Job:
        """Register a new job in the table (caller holds the lock)."""
        job = Job(secrets.token_hex(JOB_ID_BYTES), command, argv,
                  run_dir, self._log_limit)
        self._jobs[job.id] = job
        self._trim_locked()
        return job

    def _claim_active_locked(self, replace: bool) -> Optional[Job]:
        """Cancel and return the job to retire, or refuse the submit (lock held)."""
        active = self._active_locked()
        if active is None:
            return None
        if not replace:
            raise RunInProgress(RUN_IN_PROGRESS)
        # try_cancel() is the arbiter: a job that settled after the scan is
        # left alone instead of being retired twice.
        return active if active.try_cancel() else None

    def _retire(self, job: Job) -> None:
        """Terminate a superseded job, waiting outside the manager lock.

        The caller cancelled it already and the status is left untouched here,
        so the late watcher keeps it cancelled. REPLACE_GRACE_SECONDS is read
        per call (not bound in __init__) so a test can shrink the wait.
        """
        process = job.process
        if process is None or not _request_exit(process):
            return
        if _wait_exit(process, REPLACE_GRACE_SECONDS):
            return
        _force_exit(process)

    def _launch(self, job: Job, stdin_text: Optional[str] = None) -> Job:
        """Create the subprocess and the watcher, or mark the job as failed."""
        try:
            job.run_dir.mkdir(parents=True, exist_ok=True)
            job.open_log()
            job.process = self._spawn(
                job.argv, **_popen_kwargs(job.run_dir, stdin_text)
            )
            if stdin_text is not None:
                _feed_stdin(job.process, stdin_text)
        except OSError as error:
            job.fail_start(SPAWN_ERROR.format(error))
            return job
        job.mark_running()
        threading.Thread(target=self._watch, args=(job,), daemon=True).start()
        return job

    def _watch(self, job: Job) -> None:
        """Drain stdout line by line, then record the exit code."""
        process = job.process
        try:
            for line in process.stdout or ():
                job.append_line(line.rstrip(LINE_SEPARATORS))
        finally:
            job.finish(_reap(process))

    def _trim_locked(self) -> None:
        """Drop the oldest finished job while over capacity (never an active one).

        An evicted job is history: its in-memory log goes with it and so does its
        run directory. ``_remove_run_dir`` confines that delete to ``runs_root``,
        so a job that was handed a directory from somewhere else cannot make the
        manager remove user data.
        """
        while len(self._jobs) > self._max_jobs:
            stale = next((key for key, job in self._jobs.items()
                          if job.status not in ACTIVE_STATUSES), None)
            if stale is None:
                return
            evicted = self._jobs.pop(stale)
            evicted.close_log()
            self._remove_run_dir(evicted.run_dir)

    def _remove_run_dir(self, run_dir: PathLike) -> None:
        """Delete one evicted run directory, strictly below ``runs_root``.

        ``core.confine`` resolves the candidate and refuses anything outside the
        runs root; the root itself is refused as well, because deleting the whole
        scratch tree is the shutdown path's job, not retention's. A directory
        that is already gone or that cannot be removed is only logged: cleanup
        must never break the start of the run that triggered the eviction.
        """
        root = Path(os.path.realpath(str(self.runs_root)))
        try:
            target = confine(root, run_dir)
        except OutOfRoot:
            _LOG.warning("not removing %s: outside the runs root", run_dir)
            return
        if not (root / RUN_MARKER_NAME).is_file():
            _LOG.warning(
                "not removing %s: %s is missing", target, RUN_MARKER_NAME
            )
            return
        if target == root or not target.is_dir():
            return
        try:
            shutil.rmtree(target)
        except OSError as error:
            _LOG.warning("could not remove the run directory %s: %s", target, error)

    def _kill_after_grace_in_background(self, process: Optional[Any]) -> None:
        """Wait out the grace period off the request thread, then kill."""
        if process is None:
            return
        threading.Thread(target=self._kill_after_grace, args=(process,),
                         daemon=True).start()

    def _kill_after_grace(self, process: Optional[Any]) -> None:
        """Wait up to the grace period for an exit, then kill (blocking)."""
        if process is None:
            return
        if _wait_exit(process, self._cancel_grace):
            return
        _force_exit(process)


def _popen_kwargs(run_dir: Path,
                  stdin_text: Optional[str] = None) -> Dict[str, Any]:
    """Popen keyword arguments shared by every run.

    ``find_center()`` calls ``input()``: with an inherited stdin the child would
    block forever, so an absent selection keeps ``DEVNULL`` and gets EOF. A
    selection opens a pipe instead and :func:`_feed_stdin` writes it once.
    """
    return {
        "stdin": (
            subprocess.PIPE if stdin_text is not None else subprocess.DEVNULL
        ),
        "stdout": subprocess.PIPE,
        "stderr": subprocess.STDOUT,
        "text": True,
        "bufsize": 1,
        "cwd": str(run_dir),
        # Explicit encoding/errors: Windows Chinese paths plus DIT's colour
        # codes otherwise blow up the locale codec or the reader loop.
        "encoding": "utf-8",
        "errors": "replace",
    }


def _feed_stdin(process: Any, text: str) -> None:
    """Write the one stdin line and close the pipe.

    A process that already exited, or a fake whose stdin is not a writable
    stream, must never turn a started run into a failed one: the child sees EOF
    either way, so write errors are logged and swallowed.
    """
    stream = getattr(process, "stdin", None)
    if stream is None:
        return
    try:
        stream.write(text)
    except (OSError, ValueError) as error:
        _LOG.warning("could not write the stdin selection: %s", error)
    finally:
        try:
            stream.close()
        except (OSError, ValueError):
            pass


def _clamp_cursor(cursor: Any, low: int, high: int) -> int:
    """Clamp a client supplied cursor into [low, high]; garbage restarts at low."""
    try:
        value = int(cursor)
    except (TypeError, ValueError):
        return low
    return min(max(value, low), high)


def _reap(process: Any) -> int:
    """Exit code of a finished process; -1 when it cannot be obtained."""
    try:
        code = process.wait()
        return UNKNOWN_RETURNCODE if code is None else int(code)
    except Exception:  # noqa: BLE001 - a watcher must never leave a job running
        return UNKNOWN_RETURNCODE


def _request_exit(process: Any) -> bool:
    """Ask the process to terminate; False when there is none or it failed.

    A job is registered before its process exists, so a cancel that lands in
    that window has nothing to signal and must not raise.
    """
    if process is None:
        return False
    try:
        process.terminate()
    except OSError:
        return False
    return True


def _force_exit(process: Any) -> None:
    """Kill the process, ignoring processes that already went away."""
    try:
        process.kill()
    except OSError:
        pass


def _wait_exit(process: Any, timeout: float) -> bool:
    """Poll until the process reports an exit code or the timeout elapses."""
    deadline = time.monotonic() + max(timeout, 0.0)
    while True:
        try:
            if process.poll() is not None:
                return True
        except OSError:
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(POLL_INTERVAL)
