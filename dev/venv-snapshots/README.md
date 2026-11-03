# Virtual environment snapshots

This folder contains installed distribution snapshots for the app and shared `.venv-ml` runtime.

These files are for audit and rollback only. They are not the official installation requirements.

Official ML install inputs remain:

- `requirements-stt.txt`
- `requirements-local-tts.txt`

Installation requirements now also use the version constraints in `constraints/`. The `before-20261103`
snapshots record the environments before the maintenance update. CUDA wheels require the matching
PyTorch package index when restoring their local version suffixes.

