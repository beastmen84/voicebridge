# Contributing

Contributions should keep VoiceBridge practical, local-first and safe for desktop use.

## Basic Workflow

1. Create a focused branch.
2. Keep changes small and reviewable.
3. Do not commit generated files, local data, models, virtual environments or build output.
4. Run checks before opening a pull request.

## Development Setup

Main app environment:

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
```

If `PySide6.QtCore` fails to import after upgrading an existing environment from PySide6 6.12.0 to
6.12.1, reinstall the Qt packages together. Their wheels share files that an in-place upgrade can remove.

```powershell
.\.venv\Scripts\python.exe -m pip uninstall -y PySide6 PySide6-Essentials PySide6-Addons PySide6-Pdf PySide6-WebEngine shiboken6
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Optional ML runtime:

```powershell
py -3.13 -m venv .venv-ml
.\.venv-ml\Scripts\python.exe -m pip install -r requirements-stt.txt
.\.venv-ml\Scripts\python.exe -m pip install -r requirements-local-tts.txt
```

## Checks

`constraints/app.txt` and `constraints/ml.txt` pin the tested dependency versions. Update the
appropriate constraints together with the requirements and runtime validation; do not upgrade
Torch or Transformers past WhisperX's compatible versions in the shared ML environment.

Run:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe dev/audit_dependencies.py --output dev/audits/app-current.json
.\.venv\Scripts\python.exe dev/audit_dependencies.py --site-packages .venv-ml/Lib/site-packages --output dev/audits/ml-current.json
```

The dependency audit exits nonzero when advisories or query errors are present. The ML runtime
currently retains upstream Torch/Transformers advisories because of WhisperX's constraints;
keep that result visible. CI covers Linux/Python 3.13, Windows/Python 3.14 and the Windows app build.

## What Not To Commit

Do not commit:

- `dist/`
- `build/`
- `.venv/`
- `.venv-ml/`
- `models/`
- `voice_profiles/`
- `modeling_exports/`
- `voice_models/`
- personal audio/video samples
- generated datasets or trained voice outputs

## Product Constraints

- Do not require CUDA for core checks.
- Do not download models in CI.
- Do not add online services without clearly documenting privacy behavior.
- Keep PySide6 UI behavior stable unless the change explicitly targets UI behavior.
- Preserve the non-commercial XTTS-v2 limitation in documentation and UX when relevant.
