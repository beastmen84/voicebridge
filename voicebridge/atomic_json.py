"""Durable JSON replacement with one recoverable previous version."""

import json
import os
import tempfile
from contextlib import suppress
from pathlib import Path
from typing import Any


def json_backup_path(path: str | Path) -> Path:
    path = Path(path)
    return path.with_name(f"{path.name}.bak")


def _replace_bytes(path: Path, payload: bytes) -> None:
    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile(
            prefix=f".{path.name}-", suffix=".tmp", dir=path.parent, delete=False,
        ) as stream:
            temporary_path = Path(stream.name)
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary_path, path)
    finally:
        if temporary_path is not None:
            with suppress(OSError):
                temporary_path.unlink(missing_ok=True)


def atomic_write_json(path: str | Path, data: Any, *, backup: bool = True) -> None:
    path = Path(path)
    payload = (json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    if backup and path.is_file():
        previous = path.read_bytes()
        # A damaged primary must not overwrite a useful recovery copy.
        try:
            json.loads(previous)
        except (ValueError, UnicodeError):
            pass
        else:
            _replace_bytes(json_backup_path(path), previous)
    _replace_bytes(path, payload)


def read_json_file(path: str | Path) -> Any:
    path = Path(path)
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as original_error:
        try:
            return json.loads(json_backup_path(path).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raise original_error from None
