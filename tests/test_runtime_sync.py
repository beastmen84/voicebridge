import shutil
import subprocess
from pathlib import Path

import pytest

POWERSHELL = shutil.which("pwsh") or shutil.which("powershell")
PROJECT_ROOT = Path(__file__).resolve().parents[1]


def ps_literal(path: Path) -> str:
    return "'" + str(path).replace("'", "''") + "'"


@pytest.mark.skipif(POWERSHELL is None or shutil.which("robocopy") is None, reason="Windows runtime mirroring")
def test_base_interpreter_sync_keeps_existing_ml_packages(tmp_path):
    source = tmp_path / "base"
    bundle = tmp_path / "bundle"
    destination = bundle / "python-ml"
    global_packages = source / "Lib" / "site-packages"
    ml_packages = destination / "Lib" / "site-packages"
    global_packages.mkdir(parents=True)
    ml_packages.mkdir(parents=True)
    (source / "python.exe").write_bytes(b"test interpreter")
    (global_packages / "global-only.py").write_text("not part of the ML runtime", encoding="utf-8")
    (ml_packages / "ml-only.py").write_text("keep installed ML package", encoding="utf-8")
    original = (PROJECT_ROOT / "sync_stt_bundle.ps1").read_text(encoding="utf-8")
    function = original[original.index("function Invoke-RobocopyChecked"):original.index('$bundleDir =')]
    script = (
        '$ErrorActionPreference = "Stop"\n' + function
        + f"\n$bundleDir = {ps_literal(bundle)}\n"
        + f"Invoke-RobocopyChecked -Source {ps_literal(source)} -Destination {ps_literal(destination)} "
        + '-ExtraArgs @("/XD", "__pycache__", "site-packages", "share", "/XF", "*.pyc")\n'
    )
    script_path = tmp_path / "sync.ps1"
    script_path.write_text(script, encoding="utf-8")
    result = subprocess.run(
        [POWERSHELL, "-NoProfile", "-NonInteractive", "-File", str(script_path)],
        capture_output=True, text=True, timeout=30, check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert (destination / "python.exe").read_bytes() == b"test interpreter"
    assert (ml_packages / "ml-only.py").read_text() == "keep installed ML package"
    assert not (ml_packages / "global-only.py").exists()
