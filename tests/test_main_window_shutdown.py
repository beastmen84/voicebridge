import os
import subprocess
import sys
import time

from PySide6.QtWidgets import QApplication

from voicebridge.background_jobs import managed_popen, reset_background_jobs
from voicebridge.main_window import VoiceBridgeQt


def test_window_close_waits_for_child_process_and_finishes_without_dialogs(tmp_path, monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setattr(VoiceBridgeQt, "start_voice_loading", lambda _self: None)
    monkeypatch.setattr(VoiceBridgeQt, "refresh_stt_preflight_async", lambda _self: None)
    app = QApplication.instance() or QApplication([])
    window = VoiceBridgeQt()
    window.show()
    process = managed_popen(
        [sys.executable, "-c", "import time; time.sleep(60)"],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    try:
        window.close()
        assert window._closing
        deadline = time.monotonic() + 5
        while window.isVisible() and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(0.01)
        assert window._shutdown_complete
        assert not window.isVisible()
        # Windows Job Object closure can report exit code zero even when killed.
        assert process.wait(timeout=5) is not None
        assert (tmp_path / "VoiceBridge" / "settings.json").is_file()
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=5)
        window._shutdown_complete = True
        window.close()
        reset_background_jobs()
