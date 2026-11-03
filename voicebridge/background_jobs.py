"""Track application threads and subprocesses during coordinated shutdown."""

import logging
import subprocess
import sys
import threading
from contextlib import suppress
from typing import Any
from uuid import uuid4

_lock = threading.RLock()
_threads: set[threading.Thread] = set()
_processes: set[Any] = set()


class _LifecycleState:
    closing = False
    windows_job: Any = None


_state = _LifecycleState()


def reset_background_jobs() -> None:
    with _lock:
        _state.closing = False


def _assign_windows_job(process: Any) -> None:
    if sys.platform != "win32" or not hasattr(process, "_handle"):
        return
    try:
        import win32api
        import win32job

        if _state.windows_job is None:
            job = win32job.CreateJobObject(None, f"VoiceBridge-{uuid4().hex}")
            limits = win32job.QueryInformationJobObject(job, win32job.JobObjectExtendedLimitInformation)
            limits["BasicLimitInformation"]["LimitFlags"] |= win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            win32job.SetInformationJobObject(job, win32job.JobObjectExtendedLimitInformation, limits)
            _state.windows_job = job
        handle = win32api.OpenProcess(0x0100 | 0x0001, False, process.pid)  # SET_QUOTA | TERMINATE
        try:
            win32job.AssignProcessToJobObject(_state.windows_job, handle)
        finally:
            handle.Close()
    except Exception:
        logging.getLogger(__name__).warning("Could not attach child process to the Windows job", exc_info=True)


def managed_popen(*args: Any, popen_factory: Any = None, **kwargs: Any) -> Any:
    with _lock:
        if _state.closing:
            raise RuntimeError("VoiceBridge is closing; no new process can be started.")
        process = (popen_factory or subprocess.Popen)(*args, **kwargs)
        _processes.difference_update(p for p in tuple(_processes) if p.poll() is not None)
        _processes.add(process)
        _assign_windows_job(process)
        return process


def managed_run(
    command: Any, *, timeout: float | None = None, check: bool = False, capture_output: bool = False, **kwargs: Any,
) -> subprocess.CompletedProcess:
    if capture_output:
        kwargs.update(stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    kwargs.setdefault("stdin", subprocess.DEVNULL)
    with managed_popen(command, **kwargs) as process:
        try:
            stdout, stderr = process.communicate(timeout=timeout)
        except BaseException:
            process.kill()
            process.communicate()
            raise
        if check and process.returncode:
            raise subprocess.CalledProcessError(process.returncode, command, stdout, stderr)
        return subprocess.CompletedProcess(command, process.returncode, stdout, stderr)


class BackgroundThread(threading.Thread):
    def start(self) -> None:
        with _lock:
            if _state.closing:
                return
            _threads.add(self)
            try:
                super().start()
            except BaseException:
                _threads.discard(self)
                raise

    def run(self) -> None:
        try:
            super().run()
        finally:
            with _lock:
                _threads.discard(self)


def stop_background_jobs(*, force: bool = False) -> None:
    with _lock:
        _state.closing = True
        processes = tuple(_processes)
        if _state.windows_job is not None:
            # Windows also terminates descendants of worker processes in this job.
            _state.windows_job.Close()
            _state.windows_job = None
        for process in processes:
            if process.poll() is None:
                with suppress(OSError):
                    (process.kill if force else process.terminate)()


def background_jobs_finished() -> bool:
    with _lock:
        _processes.difference_update(p for p in tuple(_processes) if p.poll() is not None)
        return not _processes and not _threads
