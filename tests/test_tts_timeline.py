import json
from pathlib import Path

import pytest

import voicebridge.tts_timeline as timeline_module
from voicebridge.json_schemas import LOCAL_TTS_CHUNKS_JSON_KIND, TTS_TIMELINE_JSON_KIND, current_schema_version
from voicebridge.tts_timeline import (
    commit_tts_output,
    load_local_tts_chunk_timeline,
    load_tts_timeline_for_audio,
    remove_tts_timeline,
    transform_tts_timeline_blocks_for_cleanup,
    tts_timeline_path,
    write_audio_cleanup_timeline,
    write_audio_cleanup_timeline_for_changes,
    write_local_tts_chunk_timeline,
    write_tts_timeline,
)


def test_output_commit_restores_audio_and_timeline_if_second_publish_fails(tmp_path, monkeypatch):
    audio = tmp_path / "book.mp3"
    staged = tmp_path / "new.mp3"
    audio.write_bytes(b"previous audio")
    staged.write_bytes(b"new audio")
    sidecar = tts_timeline_path(audio)
    sidecar.write_text('{"old": "timeline"}', encoding="utf-8")
    real_replace = timeline_module.os.replace

    def fail_new_timeline(source, destination):
        if source.name == "timeline.json" and destination == sidecar:
            raise PermissionError("locked sidecar")
        return real_replace(source, destination)

    monkeypatch.setattr(timeline_module.os, "replace", fail_new_timeline)
    with pytest.raises(PermissionError):
        commit_tts_output(
            staged, audio, engine="edge", mode="single",
            blocks=[{"start_seconds": 0, "end_seconds": 1, "text": "new"}],
        )
    assert audio.read_bytes() == b"previous audio"
    assert json.loads(sidecar.read_text()) == {"old": "timeline"}


def test_output_commit_writes_final_audio_path_into_timeline(tmp_path):
    audio = tmp_path / "book.mp3"
    staged = tmp_path / "new.mp3"
    staged.write_bytes(b"new audio")
    commit_tts_output(
        staged, audio, engine="edge", mode="single",
        blocks=[{"start_seconds": 0, "end_seconds": 1, "text": "new"}],
    )
    assert audio.read_bytes() == b"new audio"
    assert json.loads(tts_timeline_path(audio).read_text())["audio_path"] == str(audio.resolve())


def test_write_and_load_tts_timeline(tmp_path: Path) -> None:
    audio_path = tmp_path / "output.mp3"
    audio_path.write_bytes(b"mp3")

    metadata_path = write_tts_timeline(
        audio_path,
        engine="edge",
        mode="multi",
        source_path=tmp_path / "input.txt",
        total_duration_seconds=2.0,
        blocks=[
            {
                "source_block_index": 1,
                "chunk_index": 1,
                "start_seconds": 0.0,
                "end_seconds": 2.0,
                "text": "Ciao mondo",
                "voice_short_name": "it-IT-IsabellaNeural",
            }
        ],
    )

    assert metadata_path == tts_timeline_path(audio_path)
    saved = json.loads(metadata_path.read_text(encoding="utf-8"))
    assert saved["schema_version"] == current_schema_version(TTS_TIMELINE_JSON_KIND)
    assert saved["kind"] == TTS_TIMELINE_JSON_KIND
    loaded = load_tts_timeline_for_audio(audio_path)

    assert loaded is not None
    assert loaded["engine"] == "edge"
    assert loaded["blocks"][0]["duration_seconds"] == 2.0
    assert loaded["blocks"][0]["voice_short_name"] == "it-IT-IsabellaNeural"


def test_remove_tts_timeline_deletes_sidecar(tmp_path: Path) -> None:
    audio_path = tmp_path / "output.mp3"
    sidecar = tts_timeline_path(audio_path)
    sidecar.write_text("{}", encoding="utf-8")

    remove_tts_timeline(audio_path)

    assert not sidecar.exists()


def test_write_and_load_local_tts_chunk_timeline(tmp_path: Path) -> None:
    metadata_path = tmp_path / "chunks.json"

    write_local_tts_chunk_timeline(
        metadata_path,
        audio_path=tmp_path / "output.wav",
        total_duration_seconds=1.5,
        chunks=[
            {
                "chunk_index": 2,
                "start_seconds": 0.25,
                "end_seconds": 1.5,
                "text": "Secondo chunk",
            }
        ],
    )

    chunks = load_local_tts_chunk_timeline(metadata_path)
    saved = json.loads(metadata_path.read_text(encoding="utf-8"))

    assert saved["schema_version"] == current_schema_version(LOCAL_TTS_CHUNKS_JSON_KIND)
    assert saved["kind"] == LOCAL_TTS_CHUNKS_JSON_KIND
    assert chunks == [
        {
            "id": "block-0001",
            "index": 1,
            "source_block_index": 1,
            "chunk_index": 2,
            "start_seconds": 0.25,
            "end_seconds": 1.5,
            "duration_seconds": 1.25,
            "text": "Secondo chunk",
        }
    ]


def test_cut_timeline_shifts_following_blocks_and_marks_partial_cut() -> None:
    blocks = [
        {"start_seconds": 0.0, "end_seconds": 2.0, "text": "A"},
        {"start_seconds": 2.0, "end_seconds": 5.0, "text": "B"},
        {"start_seconds": 5.0, "end_seconds": 7.0, "text": "C"},
    ]

    updated, removed = transform_tts_timeline_blocks_for_cleanup(
        blocks,
        action="remove",
        start_seconds=3.0,
        end_seconds=4.0,
    )

    assert removed == []
    assert updated[0]["start_seconds"] == 0.0
    assert updated[0]["end_seconds"] == 2.0
    assert updated[1]["start_seconds"] == 2.0
    assert updated[1]["end_seconds"] == 4.0
    assert updated[1]["contains_cut"] is True
    assert updated[2]["start_seconds"] == 4.0
    assert updated[2]["end_seconds"] == 6.0


def test_cut_timeline_removes_fully_cut_blocks() -> None:
    blocks = [
        {"start_seconds": 0.0, "end_seconds": 1.0, "text": "A"},
        {"start_seconds": 1.0, "end_seconds": 2.0, "text": "B"},
        {"start_seconds": 2.0, "end_seconds": 3.0, "text": "C"},
    ]

    updated, removed = transform_tts_timeline_blocks_for_cleanup(
        blocks,
        action="remove",
        start_seconds=1.0,
        end_seconds=2.0,
    )

    assert [block["text"] for block in updated] == ["A", "C"]
    assert updated[1]["start_seconds"] == 1.0
    assert updated[1]["end_seconds"] == 2.0
    assert [block["text"] for block in removed] == ["B"]


def test_write_audio_cleanup_timeline_preserves_text_and_records_edit(tmp_path: Path) -> None:
    input_audio = tmp_path / "input.mp3"
    output_audio = tmp_path / "output.mp3"
    input_audio.write_bytes(b"input")
    output_audio.write_bytes(b"output")
    write_tts_timeline(
        input_audio,
        engine="local",
        mode="single",
        total_duration_seconds=3.0,
        blocks=[
            {
                "start_seconds": 0.0,
                "end_seconds": 3.0,
                "text": "Testo originale da non riscrivere",
            }
        ],
    )

    timeline_path = write_audio_cleanup_timeline(
        input_audio,
        output_audio,
        action="remove",
        start_seconds=1.0,
        end_seconds=1.5,
        total_duration_seconds=2.5,
    )
    loaded = load_tts_timeline_for_audio(output_audio)

    assert timeline_path == tts_timeline_path(output_audio)
    assert loaded is not None
    assert loaded["total_duration_seconds"] == 2.5
    assert loaded["blocks"][0]["text"] == "Testo originale da non riscrivere"
    assert loaded["blocks"][0]["contains_cut"] is True
    assert loaded["edits"][0]["action"] == "remove"
    assert loaded["edits"][0]["text_policy"].startswith("Block text is preserved")


def test_write_audio_cleanup_timeline_applies_multiple_changes_in_order(tmp_path: Path) -> None:
    input_audio = tmp_path / "input.mp3"
    output_audio = tmp_path / "output.mp3"
    input_audio.write_bytes(b"input")
    output_audio.write_bytes(b"output")
    write_tts_timeline(
        input_audio,
        engine="local",
        mode="multi",
        total_duration_seconds=7.0,
        blocks=[
            {"start_seconds": 0.0, "end_seconds": 2.0, "text": "A"},
            {"start_seconds": 2.0, "end_seconds": 5.0, "text": "B"},
            {"start_seconds": 5.0, "end_seconds": 7.0, "text": "C"},
        ],
    )

    write_audio_cleanup_timeline_for_changes(
        input_audio,
        output_audio,
        changes=[
            {
                "action": "remove",
                "source_start_seconds": 1.0,
                "source_end_seconds": 2.0,
                "start_seconds": 1.0,
                "end_seconds": 2.0,
            },
            {
                "action": "remove",
                "source_start_seconds": 5.0,
                "source_end_seconds": 6.0,
                "start_seconds": 4.0,
                "end_seconds": 5.0,
            },
        ],
        total_duration_seconds=5.0,
    )
    loaded = load_tts_timeline_for_audio(output_audio)

    assert loaded is not None
    assert loaded["total_duration_seconds"] == 5.0
    assert [(block["text"], block["start_seconds"], block["end_seconds"]) for block in loaded["blocks"]] == [
        ("A", 0.0, 1.0),
        ("B", 1.0, 4.0),
        ("C", 4.0, 5.0),
    ]
    assert loaded["blocks"][0]["contains_cut"] is True
    assert loaded["blocks"][2]["contains_cut"] is True
    assert loaded["edits"][1]["original_source_start_seconds"] == 5.0
    assert loaded["edits"][1]["start_seconds"] == 4.0
