import json

import pytest

from voicebridge import atomic_json
from voicebridge.atomic_json import atomic_write_json, json_backup_path, read_json_file


def test_failed_replacement_keeps_primary_and_backup_recoverable(tmp_path, monkeypatch):
    path = tmp_path / "profiles.json"
    atomic_write_json(path, {"profiles": ["previous"]})
    real_replace = atomic_json.os.replace

    def fail_primary(source, destination):
        if destination == path:
            raise PermissionError("locked primary")
        return real_replace(source, destination)

    monkeypatch.setattr(atomic_json.os, "replace", fail_primary)
    with pytest.raises(PermissionError):
        atomic_write_json(path, {"profiles": ["new"]})

    assert read_json_file(path) == {"profiles": ["previous"]}
    assert json.loads(json_backup_path(path).read_text()) == {"profiles": ["previous"]}
    assert not list(tmp_path.glob("*.tmp"))


def test_corrupt_primary_loads_backup_and_does_not_replace_it_with_corruption(tmp_path):
    path = tmp_path / "datasets.json"
    atomic_write_json(path, {"datasets": ["first"]})
    atomic_write_json(path, {"datasets": ["second"]})
    path.write_text("{interrupted", encoding="utf-8")

    assert read_json_file(path) == {"datasets": ["first"]}
    atomic_write_json(path, {"datasets": ["recovered"]})
    assert json.loads(json_backup_path(path).read_text()) == {"datasets": ["first"]}
    assert read_json_file(path) == {"datasets": ["recovered"]}


def test_serialization_error_does_not_change_existing_files(tmp_path):
    path = tmp_path / "settings.json"
    atomic_write_json(path, {"language": "it"})
    with pytest.raises(TypeError):
        atomic_write_json(path, {"invalid": object()})
    assert read_json_file(path) == {"language": "it"}
    assert not json_backup_path(path).exists()
