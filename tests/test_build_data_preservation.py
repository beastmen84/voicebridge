import re
import shutil
import subprocess
from pathlib import Path

import pytest

POWERSHELL = shutil.which("pwsh") or shutil.which("powershell")
PROJECT_ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.skipif(POWERSHELL is None, reason="PowerShell is required for build preservation tests")
@pytest.mark.parametrize("clean", [False, True])
@pytest.mark.parametrize("failure", ["none", "build", "preserve"])
def test_build_keeps_data_on_clean_and_on_partial_failure(tmp_path, clean, failure):
    script = (PROJECT_ROOT / "build_app.ps1").read_text(encoding="utf-8")
    # Exercise the real preservation/cleanup/finally paths with a tiny substitute
    # for PyInstaller; no production bundle or Python runtime is touched.
    script = script[:script.index('\nif (!(Test-Path $bundleDir))')]
    build_step = '    New-Item -ItemType Directory -Path $bundleDir -Force | Out-Null'
    if failure == "build":
        build_step = "    throw 'simulated build failure'"
    script, count = re.subn(
        r'    & \$PythonPath -m PyInstaller .*?(?=\n}\nfinally)',
        build_step, script, flags=re.DOTALL,
    )
    assert count == 1
    if failure == "preserve":
        script = script.replace(
            "                Move-Item -LiteralPath $source",
            "                if ($name -eq 'voice_models') { throw 'simulated move failure' }\n"
            "                Move-Item -LiteralPath $source",
        )
    script_path = tmp_path / "build_app.ps1"
    script_path.write_text(script, encoding="utf-8")
    names = ("voice_profiles", "modeling_exports", "voice_models", "logs", "models", "python-ml", ".stt-bin")
    bundle = tmp_path / "dist" / "VoiceBridge"
    for name in names:
        folder = bundle / name
        folder.mkdir(parents=True)
        (folder / "marker").write_text(name, encoding="utf-8")
    command = [POWERSHELL, "-NoProfile", "-NonInteractive", "-File", str(script_path)]
    if clean:
        command.append("-Clean")
    result = subprocess.run(command, capture_output=True, text=True, timeout=30, check=False)
    assert (result.returncode == 0) == (failure == "none"), result.stdout + result.stderr
    for name in names:
        assert (bundle / name / "marker").read_text(encoding="utf-8") == name
    assert not list((tmp_path / "dist").glob(".preserve-*"))
