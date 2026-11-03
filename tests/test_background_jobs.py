import subprocess
import sys
import threading

import pytest

import voicebridge.background_jobs as lifecycle
from voicebridge.background_jobs import (
    BackgroundThread,
    background_jobs_finished,
    managed_popen,
    reset_background_jobs,
    stop_background_jobs,
)


def test_shutdown_stops_silent_child_and_prevents_new_processes():
    reset_background_jobs()
    process = managed_popen(
        [sys.executable, "-c", "import time; time.sleep(60)"],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    try:
        if sys.platform == "win32":
            pytest.importorskip("win32job")
            assert lifecycle._state.windows_job is not None
        stop_background_jobs()
        process.wait(timeout=10)
        with pytest.raises(RuntimeError, match="closing"):
            managed_popen([sys.executable, "-c", "pass"])
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=10)
        reset_background_jobs()


def test_shutdown_waits_for_thread_cleanup_and_refuses_queued_threads():
    reset_background_jobs()
    started = threading.Event()
    finish = threading.Event()
    cleaned = threading.Event()

    def work():
        started.set()
        finish.wait(timeout=5)
        cleaned.set()

    thread = BackgroundThread(target=work, daemon=True)
    thread.start()
    try:
        assert started.wait(timeout=5)
        stop_background_jobs()
        assert not background_jobs_finished()
        late_task = threading.Event()
        BackgroundThread(target=late_task.set, daemon=True).start()
        assert not late_task.is_set()
    finally:
        finish.set()
        thread.join(timeout=5)
        reset_background_jobs()
    assert cleaned.is_set()


@pytest.mark.skipif(sys.platform != "win32", reason="Windows process-tree supervision")
def test_windows_job_also_terminates_worker_descendants(tmp_path):
    win32api = pytest.importorskip("win32api")
    win32event = pytest.importorskip("win32event")
    reset_background_jobs()
    gate = tmp_path / "start-child"
    script = (
        "import subprocess,sys,time; from pathlib import Path; "
        f"gate=Path({str(gate)!r}); "
        "\nwhile not gate.exists(): time.sleep(0.01)\n"
        "child=subprocess.Popen([sys.executable,'-c','import time; time.sleep(60)'],creationflags=0x08000000); "
        "print(child.pid,flush=True); time.sleep(60)"
    )
    process = managed_popen(
        [sys.executable, "-u", "-c", script],
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, creationflags=subprocess.CREATE_NO_WINDOW,
    )
    child_handle = None
    try:
        assert lifecycle._state.windows_job is not None
        gate.touch()
        child_pid = int(process.stdout.readline().strip())
        child_handle = win32api.OpenProcess(0x00100000 | 0x0001, False, child_pid)
        stop_background_jobs()
        assert win32event.WaitForSingleObject(child_handle, 5000) == win32event.WAIT_OBJECT_0
        process.wait(timeout=5)
    finally:
        if child_handle is not None:
            if win32event.WaitForSingleObject(child_handle, 0) != win32event.WAIT_OBJECT_0:
                win32api.TerminateProcess(child_handle, 1)
            child_handle.Close()
        if process.poll() is None:
            process.kill()
            process.wait(timeout=5)
        process.stdout.close()
        process.stderr.close()
        reset_background_jobs()
