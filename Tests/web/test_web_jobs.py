"""
Test cases for web/jobs.py (background job runner).

Every test injects a FakeProcess through ``JobManager(spawn=...)``: no DIT
subprocess is ever started, no real command is executed.

Written for DuIvyTools unit testing.
"""

import subprocess
import sys
import threading
import time
from collections import deque
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from DuIvyTools.DuIvyTools.web.jobs import (
    CANCEL_GRACE_SECONDS,
    DIT_ENTRY,
    LOG_FILENAME,
    LOG_LIMIT,
    MAX_JOBS,
    REPLACE_GRACE_SECONDS,
    RUN_MARKER_NAME,
    STATUS_CANCELLED,
    STATUS_DONE,
    STATUS_FAILED,
    STATUS_PENDING,
    STATUS_RUNNING,
    Job,
    JobManager,
    RunInProgress,
)

# A bug in a fake must fail the test instead of hanging the pytest session.
WAIT_LIMIT = 5.0
POLL_TIMEOUT = 2.0


class FakeStream:
    """Stdout stand-in: the test feeds lines, close() turns into EOF."""

    def __init__(self) -> None:
        self._lines: deque = deque()
        self._closed = False
        self._cond = threading.Condition()

    def feed(self, *lines: str) -> None:
        """Queue output lines and wake the reader thread."""
        with self._cond:
            self._lines.extend(lines)
            self._cond.notify_all()

    def close(self) -> None:
        """Signal EOF after the queued lines are drained."""
        with self._cond:
            self._closed = True
            self._cond.notify_all()

    def __iter__(self):
        deadline = time.monotonic() + WAIT_LIMIT
        while True:
            with self._cond:
                while not self._lines and not self._closed:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        return
                    self._cond.wait(remaining)
                if not self._lines:
                    return
                line = self._lines.popleft()
            yield line


class FakeStdin:
    """Write end of a fake stdin pipe: records what the runner sends."""

    def __init__(self, fail: bool = False) -> None:
        self.data = ""
        self.closed = False
        self._fail = fail

    def write(self, text: str) -> None:
        if self._fail:
            raise BrokenPipeError("child already exited")
        self.data += text

    def close(self) -> None:
        self.closed = True


class FakeProcess:
    """subprocess.Popen stand-in driven entirely by the test thread."""

    def __init__(self, lines: Tuple[str, ...] = (), returncode: int = 0,
                 hang: bool = False, exit_on_terminate: bool = True,
                 exit_on_kill: bool = True) -> None:
        self.returncode = returncode
        self.stdout = FakeStream()
        self.stdout.feed(*lines)
        self.terminated = False
        self.killed = False
        self.argv: list = []
        self.kwargs: Dict[str, Any] = {}
        self._hang = hang
        self._exit_on_terminate = exit_on_terminate
        self._exit_on_kill = exit_on_kill
        self._exit = threading.Event()
        if not hang:
            self.finish(returncode)

    def feed(self, *lines: str) -> None:
        """Emit more output while the "process" is still running."""
        self.stdout.feed(*lines)

    def finish(self, returncode: Optional[int] = None) -> None:
        """Simulate a natural exit (stream EOF followed by an exit code)."""
        if returncode is not None:
            self.returncode = returncode
        self._exit.set()
        self.stdout.close()

    def poll(self):
        return self._result() if self._exit.is_set() else None

    def wait(self, timeout=None):
        if not self._exit.wait(WAIT_LIMIT if timeout is None else timeout):
            raise subprocess.TimeoutExpired(self.argv, timeout)
        return self._result()

    def terminate(self) -> None:
        self.terminated = True
        if self._exit_on_terminate:
            self.finish()

    def kill(self) -> None:
        self.killed = True
        if self._exit_on_kill:
            self.finish()

    def _result(self) -> int:
        return -9 if self.killed else self.returncode


class FakeSpawn:
    """Spawn injection point: hands out prepared processes, records the calls."""

    def __init__(self, *processes: FakeProcess) -> None:
        self._queue = list(processes)
        self.calls = []
        # Optional probe: when a manager is attached, every spawn records how
        # many jobs were active at that instant. Two active jobs are always
        # visible here, because a job is registered before it is spawned.
        self.monitor: Optional[JobManager] = None
        self.active_at_spawn: list = []

    def __call__(self, argv: list, **kwargs) -> FakeProcess:
        process = self._queue.pop(0) if self._queue else FakeProcess()
        process.argv = list(argv)
        process.kwargs = dict(kwargs)
        self.calls.append((list(argv), dict(kwargs)))
        self._observe()
        return process

    def _observe(self) -> None:
        """Count active jobs while the caller is starting one."""
        if self.monitor is None:
            return
        self.active_at_spawn.append(
            sum(1 for job in self.monitor.recent()
                if job.status in (STATUS_PENDING, STATUS_RUNNING)))


class ActiveSampler:
    """Watches a manager and keeps the largest number of active jobs seen."""

    def __init__(self, manager: JobManager) -> None:
        self.manager = manager
        self.max_active = 0
        self._stop = threading.Event()
        self._worker = threading.Thread(target=self._run, daemon=True)

    def __enter__(self) -> "ActiveSampler":
        self._worker.start()
        return self

    def __exit__(self, *exc_info) -> None:
        self._stop.set()
        self._worker.join(WAIT_LIMIT)

    def _run(self) -> None:
        while not self._stop.is_set():
            active = sum(1 for job in self.manager.recent()
                         if job.status in (STATUS_PENDING, STATUS_RUNNING))
            self.max_active = max(self.max_active, active)
            self._stop.wait(0.002)


def make_manager(tmp_path: Path, *processes: FakeProcess,
                 **options: Any) -> Tuple[JobManager, FakeSpawn]:
    """Build a JobManager whose subprocesses are all fakes."""
    spawn = FakeSpawn(*processes)
    manager = JobManager(tmp_path / "runs", spawn=spawn, **options)
    return manager, spawn


def wait_for(predicate, timeout: float = POLL_TIMEOUT) -> bool:
    """Poll ``predicate`` until it holds; never sleeps a fixed amount."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.005)
    return bool(predicate())


def wait_terminal(job: Job, timeout: float = POLL_TIMEOUT) -> None:
    """Wait until the job leaves pending/running."""
    settled = wait_for(lambda: job.status not in (STATUS_PENDING, STATUS_RUNNING),
                       timeout)
    assert settled, f"job stayed in status {job.status}"


def wait_finished(job: Job, timeout: float = POLL_TIMEOUT) -> None:
    """Wait until the watcher has recorded an exit code."""
    assert wait_for(lambda: job.returncode is not None, timeout), "no exit code"


# ============================================================================
# Contract constants and argv shape
# ============================================================================

class TestContract:

    def test_module_constants(self):
        """The values app.py reads are part of the interface."""
        assert LOG_LIMIT == 2000
        assert MAX_JOBS == 18
        assert CANCEL_GRACE_SECONDS == 3.0
        assert REPLACE_GRACE_SECONDS == 2.0
        assert DIT_ENTRY.name == "DIT.py"
        assert DIT_ENTRY.is_file(), f"missing DIT entry: {DIT_ENTRY}"

    def test_argv_points_to_dit_entry(self, tmp_path):
        """The child runs this checkout's DIT.py, never a `-m` module name."""
        manager, spawn = make_manager(tmp_path, FakeProcess())

        job = manager.start("xvg_show",
                            ["xvg_show", "-f", "a.xvg", "-ns"],
                            tmp_path / "run")

        assert job.command == "xvg_show"
        assert job.argv[0] == sys.executable
        assert job.argv[1] == str(DIT_ENTRY)
        assert Path(job.argv[1]).is_file()
        assert "-m" not in job.argv
        assert job.argv[2:] == ["xvg_show", "-f", "a.xvg", "-ns"]
        assert job.run_dir == tmp_path / "run"
        assert spawn.calls[0][0] == job.argv
        wait_finished(job)

    def test_dit_entry_can_be_overridden(self, tmp_path):
        """A caller supplied entry script wins over the package default."""
        entry = tmp_path / "custom" / "DIT.py"
        entry.parent.mkdir(parents=True, exist_ok=True)
        entry.write_text("# stub\n", encoding="utf-8")
        spawn = FakeSpawn(FakeProcess())
        manager = JobManager(tmp_path / "runs", spawn=spawn, dit_entry=entry)

        job = manager.start("xvg_show", ["xvg_show"], tmp_path / "run")

        assert manager.dit_entry == entry
        assert job.argv[1] == str(entry)
        wait_finished(job)

    def test_missing_dit_entry_raises(self, tmp_path):
        """A missing entry script fails loudly before anything is spawned."""
        spawn = FakeSpawn()
        missing = tmp_path / "nowhere" / "DIT.py"
        manager = JobManager(tmp_path / "runs", spawn=spawn, dit_entry=missing)

        with pytest.raises(FileNotFoundError) as error:
            manager.start("xvg_show", ["xvg_show"], tmp_path / "run")

        assert str(missing) in str(error.value)
        assert spawn.calls == []
        assert not (tmp_path / "run").exists()
        assert manager.recent() == []

    def test_spawn_pins_stdin_stdout_and_encoding(self, tmp_path):
        """No inherited stdin (find_center would block), UTF-8 text stdout."""
        manager, spawn = make_manager(tmp_path, FakeProcess())

        job = manager.start("xvg_show", ["xvg_show"], tmp_path / "run")
        _, kwargs = spawn.calls[0]

        assert kwargs["stdin"] == subprocess.DEVNULL
        assert kwargs["stdin"] is not None
        assert kwargs["stdout"] is subprocess.PIPE
        assert kwargs["stderr"] is subprocess.STDOUT
        assert kwargs["text"] is True
        assert kwargs["bufsize"] == 1
        assert kwargs["cwd"] == str(tmp_path / "run")
        assert kwargs["encoding"] == "utf-8"
        assert kwargs["errors"] == "replace"
        wait_finished(job)

    def test_spawn_pipes_stdin_and_writes_the_selection(self, tmp_path):
        """``find_center`` gets its group line and then EOF on the same pipe."""
        process = FakeProcess()
        process.stdin = FakeStdin()
        manager, spawn = make_manager(tmp_path, process)

        job = manager.start(
            "find_center", ["find_center"], tmp_path / "run",
            stdin_text="Protein\n",
        )
        _, kwargs = spawn.calls[0]

        assert kwargs["stdin"] is subprocess.PIPE
        assert process.stdin.data == "Protein\n"
        assert process.stdin.closed is True
        wait_finished(job)
        assert job.status == STATUS_DONE

    def test_stdin_thread_never_turns_a_run_into_a_failed_one(self, tmp_path):
        """A child that already closed its pipe must not fail the started job."""
        process = FakeProcess()
        process.stdin = FakeStdin(fail=True)
        manager, spawn = make_manager(tmp_path, process)

        job = manager.start(
            "find_center", ["find_center"], tmp_path / "run",
            stdin_text="Protein\n",
        )

        assert spawn.calls[0][1]["stdin"] is subprocess.PIPE
        wait_finished(job)
        assert job.status == STATUS_DONE


# ============================================================================
# State machine
# ============================================================================

class TestStateMachine:

    def test_new_job_is_pending(self, tmp_path):
        """A freshly built Job exposes the documented initial state."""
        job = Job("abc123", "xvg_show", ["-f", "a.xvg"], tmp_path / "run")

        assert job.status == STATUS_PENDING
        assert job.returncode is None
        assert job.ended is None
        assert job.elapsed() is None
        assert job.lines() == []
        assert job.tail(5) == []

    def test_job_completes_done(self, tmp_path):
        """Exit code 0 => done, with the stdout lines buffered verbatim."""
        process = FakeProcess(lines=("header\r\n", "value 1.0\n", "end\n"))
        manager, _ = make_manager(tmp_path, process)

        job = manager.start("xvg_show", ["xvg_show"], tmp_path / "run")
        wait_terminal(job)

        assert job.status == STATUS_DONE
        assert job.returncode == 0
        assert job.error is None
        assert job.lines() == ["header", "value 1.0", "end"]
        assert job.ended is not None
        assert job.elapsed() >= 0.0

    def test_nonzero_exit_marks_failed(self, tmp_path):
        """Any non zero exit code => failed, with the code in the error."""
        process = FakeProcess(lines=("error: bad input\n",), returncode=2)
        manager, _ = make_manager(tmp_path, process)

        job = manager.start("xvg_show", ["xvg_show"], tmp_path / "run")
        wait_terminal(job)

        assert job.status == STATUS_FAILED
        assert job.returncode == 2
        assert "2" in job.error

    def test_spawn_failure_marks_job_failed(self, tmp_path):
        """A broken interpreter must not leave a job stuck in pending."""
        calls = []

        def flaky_spawn(argv, **kwargs):
            calls.append(list(argv))
            if len(calls) == 1:
                raise OSError("no such interpreter")
            return FakeProcess()

        manager = JobManager(tmp_path / "runs", spawn=flaky_spawn)
        first = manager.start("xvg_show", ["xvg_show"], tmp_path / "run-a")

        assert first.status == STATUS_FAILED
        assert "no such interpreter" in first.error
        assert first.returncode is None
        assert first.ended is not None

        second = manager.start("xvg_show", ["xvg_show"], tmp_path / "run-b")
        wait_terminal(second)
        assert second.status == STATUS_DONE

    def test_tail_returns_most_recent_lines(self, tmp_path):
        """tail(n) is a slice of the buffer, not of the whole history."""
        process = FakeProcess(lines=("a\n", "b\n", "c\n", "d\n"))
        manager, _ = make_manager(tmp_path, process)

        job = manager.start("xvg_show", ["xvg_show"], tmp_path / "run")
        wait_terminal(job)

        assert job.tail(2) == ["c", "d"]
        assert job.tail(0) == []
        assert job.tail(-1) == []
        assert job.tail(99) == ["a", "b", "c", "d"]


# ============================================================================
# Cancellation
# ============================================================================

class TestCancel:

    def test_cancel_stays_cancelled_after_finish(self, tmp_path):
        """The watcher records the exit code but must not overwrite cancelled."""
        process = FakeProcess(hang=True, exit_on_terminate=True, returncode=0)
        manager, _ = make_manager(tmp_path, process)

        job = manager.start("xvg_show", ["xvg_show"], tmp_path / "run")
        assert manager.cancel(job.id) is True
        assert job.status == STATUS_CANCELLED
        assert wait_for(lambda: process.terminated)

        wait_finished(job)
        assert job.returncode == 0
        assert job.status == STATUS_CANCELLED

    def test_cancel_returns_before_grace_then_kills(self, tmp_path):
        """cancel() must not block the request thread; kill happens after grace."""
        process = FakeProcess(hang=True, exit_on_terminate=False)
        manager, _ = make_manager(tmp_path, process, cancel_grace=1.0)

        job = manager.start("xvg_show", ["xvg_show"], tmp_path / "run")
        assert job.status == STATUS_RUNNING
        begin = time.monotonic()
        assert manager.cancel(job.id) is True
        blocked = time.monotonic() - begin

        assert blocked < 0.5, "cancel() blocked on the grace period"
        assert wait_for(lambda: process.terminated)
        assert process.killed is False

        assert wait_for(lambda: process.killed, timeout=3.0), "never killed"
        assert time.monotonic() - begin >= 0.9, "grace period was skipped"
        wait_finished(job)
        assert job.status == STATUS_CANCELLED

    def test_cancel_unknown_job_returns_false(self, tmp_path):
        """Unknown ids are reported, not raised."""
        manager, _ = make_manager(tmp_path)

        assert manager.cancel("does-not-exist") is False

    def test_cancel_finished_job_returns_false(self, tmp_path):
        """A finished job cannot be cancelled again."""
        process = FakeProcess()
        manager, _ = make_manager(tmp_path, process)

        job = manager.start("xvg_show", ["xvg_show"], tmp_path / "run")
        wait_terminal(job)

        assert manager.cancel(job.id) is False
        assert job.status == STATUS_DONE

    def test_cancel_before_process_exists_is_safe(self, tmp_path):
        """A cancel that lands between registration and spawn must not raise."""
        entered = threading.Event()
        release = threading.Event()
        process = FakeProcess(hang=True, exit_on_terminate=True)

        def blocking_spawn(argv, **kwargs):
            entered.set()
            release.wait(WAIT_LIMIT)
            return process

        manager = JobManager(tmp_path / "runs", spawn=blocking_spawn)
        started = {}

        def submit() -> None:
            started["job"] = manager.start("xvg_show", ["xvg_show"],
                                           tmp_path / "run")

        worker = threading.Thread(target=submit, daemon=True)
        worker.start()
        try:
            assert entered.wait(WAIT_LIMIT), "spawn was never reached"
            registered = manager.recent()[0]
            assert registered.process is None

            assert manager.cancel(registered.id) is True
            assert registered.status == STATUS_CANCELLED
        finally:
            release.set()

        worker.join(WAIT_LIMIT)
        assert not worker.is_alive()
        assert started["job"] is registered
        assert registered.status == STATUS_CANCELLED   # mark_running kept it

        registered.process.finish(0)
        wait_finished(registered)
        assert registered.status == STATUS_CANCELLED


# ============================================================================
# Replacement (the workbench redraws while the previous run is still going)
# ============================================================================

class TestReplace:

    def test_replace_false_still_rejects_second_start(self, tmp_path):
        """The single run contract survives as the documented default."""
        old = FakeProcess(hang=True, exit_on_terminate=True)
        manager, spawn = make_manager(tmp_path, old)

        first = manager.start("xvg_show", ["xvg_show"], tmp_path / "run-a")
        with pytest.raises(RunInProgress):
            manager.start("xvg_show", ["xvg_show"], tmp_path / "run-b",
                          replace=False)

        assert [job.id for job in manager.recent()] == [first.id]
        assert len(spawn.calls) == 1
        assert not (tmp_path / "run-b").exists()

        old.finish(0)
        wait_finished(first)

    def test_replace_starts_when_nothing_is_running(self, tmp_path):
        """replace=True is not an error on an idle manager."""
        manager, _ = make_manager(tmp_path, FakeProcess())

        job = manager.start("xvg_show", ["xvg_show"], tmp_path / "run",
                            replace=True)
        wait_terminal(job)

        assert job.status == STATUS_DONE
        assert [item.id for item in manager.recent()] == [job.id]

    def test_replace_cancels_old_and_keeps_both_jobs(self, tmp_path):
        """The superseded run turns cancelled and stays in the table."""
        old = FakeProcess(hang=True, exit_on_terminate=True)
        manager, spawn = make_manager(tmp_path, old, FakeProcess())

        first = manager.start("xvg_show", ["xvg_show"], tmp_path / "run-a")
        second = manager.start("xvg_show", ["xvg_show"], tmp_path / "run-b",
                               replace=True)

        assert first.status == STATUS_CANCELLED
        assert old.terminated is True
        assert manager.get(first.id) is first
        assert manager.get(second.id) is second
        assert [item.id for item in manager.recent()] == [second.id, first.id]
        assert len(spawn.calls) == 2

        wait_finished(first)
        assert first.status == STATUS_CANCELLED
        wait_terminal(second)
        assert second.status == STATUS_DONE

    def test_replace_kills_old_process_after_grace(self, tmp_path, monkeypatch):
        """A process that ignores terminate() is killed once the grace is over."""
        monkeypatch.setattr(
            "DuIvyTools.DuIvyTools.web.jobs.REPLACE_GRACE_SECONDS", 0.1)
        old = FakeProcess(hang=True, exit_on_terminate=False)
        manager, _ = make_manager(tmp_path, old, FakeProcess())

        first = manager.start("xvg_show", ["xvg_show"], tmp_path / "run-a")
        begin = time.monotonic()
        second = manager.start("xvg_show", ["xvg_show"], tmp_path / "run-b",
                               replace=True)
        waited = time.monotonic() - begin

        assert old.terminated is True
        assert old.killed is True
        assert waited >= 0.08, "the grace period was skipped"
        assert waited < 2.0, "the replacement waited out the default grace"
        wait_finished(first)
        assert first.status == STATUS_CANCELLED
        wait_terminal(second)

    def test_replace_waiting_for_exit_does_not_hold_the_lock(self, tmp_path):
        """Retiring the old run must leave the manager lock free (no deadlock)."""
        old = FakeProcess(hang=True, exit_on_terminate=True)
        entered = threading.Event()
        release = threading.Event()
        terminate = old.terminate

        def blocking_terminate() -> None:
            # Stands in for a process that takes a while to die.
            entered.set()
            release.wait(WAIT_LIMIT)
            terminate()

        old.terminate = blocking_terminate
        manager, _ = make_manager(tmp_path, old, FakeProcess())
        first = manager.start("xvg_show", ["xvg_show"], tmp_path / "run-a")

        outcome: Dict[str, Any] = {}

        def replace() -> None:
            begin = time.monotonic()
            try:
                manager.start("xvg_show", ["xvg_show"], tmp_path / "run-b",
                              replace=True)
            except Exception as error:  # noqa: BLE001 - surfaced by the asserts
                outcome["error"] = error
            outcome["elapsed"] = time.monotonic() - begin

        worker = threading.Thread(target=replace, daemon=True)
        worker.start()
        try:
            assert entered.wait(WAIT_LIMIT), "the old process was not terminated"

            probed = threading.Event()

            def probe() -> None:
                manager.recent()
                probed.set()

            threading.Thread(target=probe, daemon=True).start()
            assert probed.wait(1.0), "the manager lock was held while retiring"
        finally:
            release.set()

        worker.join(WAIT_LIMIT)
        assert not worker.is_alive(), "start(replace=True) never returned"
        assert "error" not in outcome, f"start() raised {outcome.get('error')}"
        assert outcome["elapsed"] < WAIT_LIMIT
        wait_finished(first)
        assert first.status == STATUS_CANCELLED

    def test_late_watcher_keeps_replaced_job_cancelled(self, tmp_path,
                                                       monkeypatch):
        """A watcher that reports the exit after the swap must not revive it."""
        monkeypatch.setattr(
            "DuIvyTools.DuIvyTools.web.jobs.REPLACE_GRACE_SECONDS", 0.1)
        old = FakeProcess(hang=True, exit_on_terminate=False,
                          exit_on_kill=False)
        manager, _ = make_manager(tmp_path, old, FakeProcess())

        first = manager.start("xvg_show", ["xvg_show"], tmp_path / "run-a")
        second = manager.start("xvg_show", ["xvg_show"], tmp_path / "run-b",
                               replace=True)

        assert old.killed is True
        assert first.returncode is None, "the old run exited on its own"
        assert first.status == STATUS_CANCELLED

        old.finish(0)                       # the stuck process finally exits
        wait_finished(first)

        assert first.returncode == -9       # kill() is what reaped it
        assert first.status == STATUS_CANCELLED
        wait_terminal(second)

    def test_replaced_run_log_ends_cancelled(self, tmp_path):
        """run.log of a replaced run still gets its footer, marked cancelled."""
        run_dir = tmp_path / "run"
        old = FakeProcess(hang=True, exit_on_terminate=True)
        manager, _ = make_manager(tmp_path, old, FakeProcess())

        first = manager.start("xvg_show", ["xvg_show"], run_dir)
        manager.start("xvg_show", ["xvg_show"], tmp_path / "run-b",
                      replace=True)

        log_path = run_dir / LOG_FILENAME
        assert wait_for(
            lambda: "status: cancelled" in log_path.read_text(encoding="utf-8"))
        last = log_path.read_text(encoding="utf-8").rstrip("\n").splitlines()[-1]

        assert last == "# exit: 0 status: cancelled"
        assert first.status == STATUS_CANCELLED
        wait_finished(first)

    def test_concurrent_replaces_never_leave_two_active(self, tmp_path):
        """Overlapping submits serialize: the second waits for the first swap."""
        first_proc = FakeProcess(hang=True, exit_on_terminate=True)
        entered = threading.Event()
        release = threading.Event()
        terminate = first_proc.terminate

        def blocking_terminate() -> None:
            # Keeps the first replacement inside its retirement window.
            entered.set()
            release.wait(WAIT_LIMIT)
            terminate()

        first_proc.terminate = blocking_terminate
        manager, spawn = make_manager(tmp_path, first_proc,
                                      FakeProcess(hang=True),
                                      FakeProcess(hang=True))
        spawn.monitor = manager
        manager.start("xvg_show", ["xvg_show"], tmp_path / "run-first")

        outcomes = []

        def replace(run_name: str) -> None:
            try:
                job = manager.start("xvg_show", ["xvg_show"],
                                    tmp_path / run_name, replace=True)
                outcomes.append((run_name, job))
            except Exception as error:  # noqa: BLE001 - surfaced below
                outcomes.append((run_name, error))

        with ActiveSampler(manager) as sampler:
            first = threading.Thread(target=replace, args=("run-a",),
                                     daemon=True)
            first.start()
            assert entered.wait(WAIT_LIMIT), "the first replace never retired"

            second = threading.Thread(target=replace, args=("run-b",),
                                      daemon=True)
            second.start()
            # The second submit must sit on the start lock, not register a job.
            time.sleep(0.1)
            assert len(manager.recent()) == 1, "second submit raced the first"
            release.set()

            first.join(WAIT_LIMIT)
            second.join(WAIT_LIMIT)

        assert not first.is_alive() and not second.is_alive()
        assert not [item for _, item in outcomes if isinstance(item, Exception)], \
            outcomes
        # A second active job is always visible at a spawn instant.
        assert max(spawn.active_at_spawn, default=0) == 1
        assert sampler.max_active == 1

        active = [job for job in manager.recent()
                  if job.status in (STATUS_PENDING, STATUS_RUNNING)]
        assert len(active) == 1
        assert active[0].run_dir == tmp_path / "run-b"

        active[0].process.finish(0)
        wait_finished(active[0])


# ============================================================================
# Log cursor
# ============================================================================

class TestLogCursor:

    def test_lines_since_first_call_returns_all(self, tmp_path):
        """Cursor 0 yields the whole buffer and the total line count."""
        manager, _ = make_manager(
            tmp_path, FakeProcess(lines=("a\n", "b\n", "c\n")))

        job = manager.start("xvg_show", ["xvg_show"], tmp_path / "run")
        wait_terminal(job)

        assert manager.lines_since(job.id, 0) == (["a", "b", "c"], 3)

    def test_lines_since_returns_only_new_lines(self, tmp_path):
        """Replaying the returned cursor yields each line exactly once."""
        process = FakeProcess(hang=True, exit_on_terminate=True)
        manager, _ = make_manager(tmp_path, process)

        job = manager.start("xvg_show", ["xvg_show"], tmp_path / "run")
        process.feed("step 1\n", "step 2\n")
        assert wait_for(lambda: len(job.lines()) == 2)

        first, cursor = manager.lines_since(job.id, 0)
        assert first == ["step 1", "step 2"]
        assert cursor == 2

        process.feed("step 3\n")
        assert wait_for(lambda: len(job.lines()) == 3)

        second, next_cursor = manager.lines_since(job.id, cursor)
        assert second == ["step 3"]
        assert next_cursor == 3
        assert manager.lines_since(job.id, next_cursor) == ([], 3)

        process.finish(0)
        wait_finished(job)

    def test_lines_since_clamps_out_of_range_cursor(self, tmp_path):
        """Cursors past the end return nothing; negative ones replay the buffer."""
        manager, _ = make_manager(
            tmp_path, FakeProcess(lines=("a\n", "b\n", "c\n")))

        job = manager.start("xvg_show", ["xvg_show"], tmp_path / "run")
        wait_terminal(job)

        assert manager.lines_since(job.id, 99) == ([], 3)
        assert manager.lines_since(job.id, -5) == (["a", "b", "c"], 3)

    def test_lines_since_handles_evicted_history(self, tmp_path):
        """A dead cursor restarts at the oldest retained line, file keeps all."""
        run_dir = tmp_path / "run"
        manager, _ = make_manager(
            tmp_path, FakeProcess(lines=tuple(f"line {i}\n" for i in range(6))),
            log_limit=3)

        job = manager.start("xvg_show", ["xvg_show"], run_dir)
        wait_finished(job)
        assert wait_for(lambda: (run_dir / LOG_FILENAME).is_file())

        lines, cursor = manager.lines_since(job.id, 0)
        assert lines == ["line 3", "line 4", "line 5"]
        assert cursor == 6
        written = (run_dir / LOG_FILENAME).read_text(encoding="utf-8")
        assert "line 0" in written

    def test_lines_since_unknown_job(self, tmp_path):
        """Unknown ids answer with an empty delta instead of raising."""
        manager, _ = make_manager(tmp_path)

        assert manager.lines_since("nope", 7) == ([], 0)


# ============================================================================
# Concurrency and retention
# ============================================================================

class TestConcurrency:

    def test_second_start_rejected_while_running(self, tmp_path):
        """Single task policy: the second submit raises and writes nothing."""
        process = FakeProcess(hang=True, exit_on_terminate=True)
        manager, _ = make_manager(tmp_path, process)

        job = manager.start("xvg_show", ["xvg_show"], tmp_path / "run-a")

        with pytest.raises(RunInProgress):
            manager.start("xvg_show", ["xvg_show"], tmp_path / "run-b")

        assert [item.id for item in manager.recent()] == [job.id]
        assert not (tmp_path / "run-b").exists()

        process.finish(0)
        wait_finished(job)

    def test_start_allowed_after_previous_job_ends(self, tmp_path):
        """The refusal only lasts while a job is active."""
        manager, _ = make_manager(tmp_path, FakeProcess(), FakeProcess())

        first = manager.start("xvg_show", ["xvg_show"], tmp_path / "run-a")
        wait_terminal(first)
        second = manager.start("xvg_show", ["xvg_show"], tmp_path / "run-b")
        wait_terminal(second)

        assert second.status == STATUS_DONE
        assert [item.id for item in manager.recent()] == [second.id, first.id]

    def test_concurrent_starts_without_replace_only_one_wins(self, tmp_path):
        """Two racing default submits: one job starts, the other is refused."""
        process = FakeProcess(hang=True, exit_on_terminate=True)
        manager, spawn = make_manager(tmp_path, process)
        barrier = threading.Barrier(2)
        outcomes = []

        def submit(index: int) -> None:
            barrier.wait(WAIT_LIMIT)
            try:
                job = manager.start("xvg_show", ["xvg_show"],
                                    tmp_path / f"run-{index}")
                outcomes.append(("ok", job))
            except RunInProgress as error:
                outcomes.append(("busy", error))

        threads = [threading.Thread(target=submit, args=(index,), daemon=True)
                   for index in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(WAIT_LIMIT)

        assert all(not thread.is_alive() for thread in threads)
        assert sorted(kind for kind, _ in outcomes) == ["busy", "ok"]
        assert len(manager.recent()) == 1
        assert len(spawn.calls) == 1

        spawned = manager.recent()[0]
        assert spawned.status == STATUS_RUNNING
        process.finish(0)
        wait_finished(spawned)

    def test_max_jobs_evicts_oldest_finished_only(self, tmp_path):
        """Retention drops the oldest finished job from memory.

        These run directories are outside the manager's own runs root, so the
        cleanup must leave them untouched: only the scratch tree of the manager
        belongs to it.
        """
        manager, _ = make_manager(
            tmp_path, FakeProcess(), FakeProcess(), FakeProcess(), max_jobs=2)

        jobs = []
        for index in range(3):
            job = manager.start("xvg_show", ["xvg_show"],
                                tmp_path / f"run-{index}")
            wait_terminal(job)
            jobs.append(job)

        assert manager.get(jobs[0].id) is None
        assert [item.id for item in manager.recent()] == [jobs[2].id, jobs[1].id]
        assert (tmp_path / "run-0" / LOG_FILENAME).is_file()

    def test_max_jobs_removes_the_run_dir_inside_the_runs_root(self, tmp_path):
        """An evicted job takes its own scratch directory with it."""
        manager, _ = make_manager(
            tmp_path, FakeProcess(), FakeProcess(), FakeProcess(), max_jobs=2)
        manager.runs_root.mkdir(parents=True, exist_ok=True)
        (manager.runs_root / RUN_MARKER_NAME).write_text("0\n", encoding="utf-8")

        jobs = []
        for index in range(3):
            job = manager.start("xvg_show", ["xvg_show"],
                                manager.runs_root / f"run-{index}")
            wait_terminal(job)
            jobs.append(job)

        assert manager.get(jobs[0].id) is None
        assert not jobs[0].run_dir.exists()
        assert jobs[1].run_dir.is_dir()
        assert jobs[2].run_dir.is_dir()

    def test_eviction_never_removes_a_directory_outside_the_runs_root(
            self, tmp_path):
        """A run directory handed in from elsewhere is not the manager's to delete."""
        manager, _ = make_manager(tmp_path, FakeProcess())
        manager.runs_root.mkdir(parents=True, exist_ok=True)
        (manager.runs_root / RUN_MARKER_NAME).write_text("0\n", encoding="utf-8")
        outside = tmp_path / "outside"
        outside.mkdir()
        keep = outside / "keep.txt"
        keep.write_text("keep", encoding="utf-8")

        manager._remove_run_dir(outside)

        assert keep.is_file()

    def test_eviction_never_removes_the_runs_root_itself(self, tmp_path):
        """Deleting the whole scratch tree stays the shutdown path's job."""
        manager, _ = make_manager(tmp_path, FakeProcess())
        manager.runs_root.mkdir(parents=True, exist_ok=True)
        (manager.runs_root / RUN_MARKER_NAME).write_text("0\n", encoding="utf-8")
        keep = manager.runs_root / "keep.txt"
        keep.write_text("keep", encoding="utf-8")

        manager._remove_run_dir(manager.runs_root)

        assert keep.is_file()

    def test_eviction_requires_the_ownership_marker(self, tmp_path):
        """An unmarked tree is not proven to be scratch, so nothing is removed."""
        manager, _ = make_manager(tmp_path, FakeProcess())
        run_dir = manager.runs_root / "run"
        run_dir.mkdir(parents=True)
        keep = run_dir / "keep.txt"
        keep.write_text("keep", encoding="utf-8")

        manager._remove_run_dir(run_dir)

        assert keep.is_file()

    def test_max_jobs_never_evicts_active_job(self, tmp_path):
        """Even a tiny limit keeps the running job reachable."""
        process = FakeProcess(hang=True, exit_on_terminate=True)
        manager, _ = make_manager(tmp_path, process, max_jobs=0)

        job = manager.start("xvg_show", ["xvg_show"], tmp_path / "run")

        assert manager.get(job.id) is job
        assert manager.recent() == [job]

        process.finish(0)
        wait_finished(job)

    def test_shutdown_stops_active_job(self, tmp_path):
        """shutdown() terminates, waits the grace period, then kills."""
        process = FakeProcess(hang=True, exit_on_terminate=False)
        manager, _ = make_manager(tmp_path, process, cancel_grace=0.1)

        job = manager.start("xvg_show", ["xvg_show"], tmp_path / "run")
        manager.shutdown()

        assert job.status == STATUS_CANCELLED
        assert process.terminated and process.killed
        wait_finished(job)
        assert job.status == STATUS_CANCELLED

    def test_shutdown_is_safe_when_idle(self, tmp_path):
        """Shutting down without an active job is a no-op."""
        manager, _ = make_manager(tmp_path, FakeProcess())

        job = manager.start("xvg_show", ["xvg_show"], tmp_path / "run")
        wait_terminal(job)
        manager.shutdown()

        assert job.status == STATUS_DONE


# ============================================================================
# run.log on disk
# ============================================================================

class TestRunLog:

    def test_run_log_records_header_output_and_exit(self, tmp_path):
        """run.log must carry argv, cwd, start time, output and exit status."""
        run_dir = tmp_path / "run"
        manager, _ = make_manager(
            tmp_path, FakeProcess(lines=("alpha\n", "beta\n")))

        job = manager.start("xvg_show", ["xvg_show", "-f", "a.xvg"], run_dir)
        wait_finished(job)

        log_path = run_dir / LOG_FILENAME
        assert wait_for(
            lambda: "# exit: 0" in log_path.read_text(encoding="utf-8"))
        text = log_path.read_text(encoding="utf-8")

        assert "# command: xvg_show" in text
        assert "# argv: " in text
        assert sys.executable in text
        assert "-f a.xvg" in text
        assert f"# cwd: {run_dir}" in text
        assert "# started: " in text
        assert "alpha" in text and "beta" in text
        assert "# exit: 0 status: done" in text

    def test_start_creates_missing_run_dir(self, tmp_path):
        """The fallback mkdir keeps a missing run directory from killing a run."""
        run_dir = tmp_path / "runs" / "nested" / "job"
        manager, _ = make_manager(tmp_path, FakeProcess())

        job = manager.start("xvg_show", ["xvg_show"], run_dir)

        assert run_dir.is_dir()
        assert wait_for(lambda: (run_dir / LOG_FILENAME).is_file())
        wait_finished(job)


# ============================================================================
# ANSI stripping
# ============================================================================

class TestAnsiStripping:

    def test_ansi_codes_are_stripped_from_buffer_and_log(self, tmp_path):
        """Colour codes must never reach the browser or run.log."""
        run_dir = tmp_path / "run"
        process = FakeProcess(lines=(
            "\x1b[32m2026-12-01 01:59:35\x1b[0m\n",
            "\x1b[1;33mWarning -> failed to pair ylabel\x1b[0m\r\n",
            "\x1b[31m\x1b[0m\n",
        ))
        manager, _ = make_manager(tmp_path, process)

        job = manager.start("xvg_show", ["xvg_show"], run_dir)
        wait_finished(job)

        assert job.lines() == ["2026-12-01 01:59:35",
                               "Warning -> failed to pair ylabel",
                               ""]
        assert "\x1b" not in "\n".join(job.lines())

        log_path = run_dir / LOG_FILENAME
        assert wait_for(
            lambda: "# exit: 0" in log_path.read_text(encoding="utf-8"))
        written = log_path.read_text(encoding="utf-8")
        assert "\x1b" not in written
        assert "2026-12-01 01:59:35" in written
        assert "Warning -> failed to pair ylabel" in written

    def test_bracketed_text_is_not_touched(self, tmp_path):
        """Only ESC-led sequences go; literal brackets in the text stay."""
        process = FakeProcess(lines=("[INFO] keep me\n",
                                     "\x1b[32m[OK] done\x1b[0m\n"))
        manager, _ = make_manager(tmp_path, process)

        job = manager.start("xvg_show", ["xvg_show"], tmp_path / "run")
        wait_finished(job)

        assert job.lines() == ["[INFO] keep me", "[OK] done"]
        assert "\x1b" not in "\n".join(job.lines())


# ============================================================================
# Failure detection (log.error()/critical() lines in the output)
# ============================================================================

class TestFailureDetection:
    """A log failure line marks the job failed and becomes its error reason."""

    def test_error_line_with_zero_exit_marks_failed(self, tmp_path):
        """A zero exit code plus "Error -> " must not be reported as done."""
        process = FakeProcess(lines=("Error -> boom\n",), returncode=0)
        manager, _ = make_manager(tmp_path, process)

        job = manager.start("xvg_combine", ["xvg_combine"], tmp_path / "run")
        wait_finished(job)

        assert job.status == STATUS_FAILED
        assert job.returncode == 0          # never faked: the child really said 0
        assert job.error == "Error -> boom"
        assert job.failed_via_log is True

    def test_critical_line_with_zero_exit_marks_failed(self, tmp_path):
        """CRITICAL is the other in-band failure the core emits."""
        process = FakeProcess(lines=("CRITICAL -> fatal\n",), returncode=0)
        manager, _ = make_manager(tmp_path, process)

        job = manager.start("xvg_show", ["xvg_show"], tmp_path / "run")
        wait_finished(job)

        assert job.status == STATUS_FAILED
        assert job.error == "CRITICAL -> fatal"
        assert job.failed_via_log is True

    def test_clean_output_with_zero_exit_stays_done(self, tmp_path):
        """Normal Info/Warning chatter keeps a successful run green."""
        process = FakeProcess(
            lines=("Info -> ok\n", "Warning -> w\n", "done\n"))
        manager, _ = make_manager(tmp_path, process)

        job = manager.start("xvg_show", ["xvg_show"], tmp_path / "run")
        wait_finished(job)

        assert job.status == STATUS_DONE
        assert job.error is None
        assert job.failed_via_log is False

    def test_error_word_inside_text_is_ignored(self, tmp_path):
        """Only the anchored `Error -> ` prefix counts, never the word."""
        process = FakeProcess(lines=("Info -> no Error found\n",))
        manager, _ = make_manager(tmp_path, process)

        job = manager.start("xvg_show", ["xvg_show"], tmp_path / "run")
        wait_finished(job)

        assert job.status == STATUS_DONE
        assert job.failed_via_log is False

    def test_indented_error_line_still_detected(self, tmp_path):
        """Leading spaces and colour codes must not hide the failure line."""
        process = FakeProcess(
            lines=("   \x1b[31mError -> indented\x1b[0m\r\n",), returncode=0)
        manager, _ = make_manager(tmp_path, process)

        job = manager.start("xvg_show", ["xvg_show"], tmp_path / "run")
        wait_finished(job)

        assert job.status == STATUS_FAILED
        assert job.error == "Error -> indented"
        assert job.failed_via_log is True

    def test_nonzero_exit_prefers_error_line(self, tmp_path):
        """A nonzero exit with an Error line reports the log line as the reason.

        The reason came from the logged failure line, so failed_via_log is True
        for a nonzero exit just as it is for a zero exit.
        """
        process = FakeProcess(lines=("Error -> boom\n",), returncode=3)
        manager, _ = make_manager(tmp_path, process)

        job = manager.start("xvg_show", ["xvg_show"], tmp_path / "run")
        wait_finished(job)

        assert job.status == STATUS_FAILED
        assert job.returncode == 3
        assert job.error == "Error -> boom"
        assert job.failed_via_log is True

    def test_nonzero_exit_without_error_line_keeps_exit_code_error(
            self, tmp_path):
        """Without an Error line the exit status stays the error wording."""
        process = FakeProcess(lines=("Info -> routine output\n",),
                               returncode=3)
        manager, _ = make_manager(tmp_path, process)

        job = manager.start("xvg_show", ["xvg_show"], tmp_path / "run")
        wait_finished(job)

        assert job.status == STATUS_FAILED
        assert job.returncode == 3
        assert job.error == "process exited with status 3"
        assert job.failed_via_log is False

    def test_cancelled_job_with_error_line_stays_cancelled(self, tmp_path):
        """Cancellation outranks failure detection."""
        process = FakeProcess(lines=("Error -> boom\n",), hang=True,
                              exit_on_terminate=True)
        manager, _ = make_manager(tmp_path, process)

        job = manager.start("xvg_show", ["xvg_show"], tmp_path / "run")
        assert manager.cancel(job.id) is True
        wait_finished(job)

        assert job.status == STATUS_CANCELLED
        assert job.failed_via_log is False
