from collections import Counter
from io import StringIO
from types import SimpleNamespace

import local_tts_worker
import voicebridge.pages.tts_csv as csv_page
from voicebridge.pages.tts import TtsWorkflowMixin
from voicebridge.tts_csv import csv_output_conflicts, read_tts_csv
from voicebridge.tts_timeline import load_tts_timeline_for_audio, tts_timeline_path


def test_parse_batch_accent_multiline_duplicates_and_unsafe_names(tmp_path):
    path = tmp_path / "source.csv"
    path.write_text(
        'nome_file;testo\n001;"Caffè; già\nqui"\nClip;Primo\nclip.MP3;Secondo\n'
        '../fuori;Testo\ncartella\\file;Testo\nPRN;Testo\nvuoto;\ncolonna\n',
        encoding="utf-8-sig", newline="\r\n",
    )
    first, *other_rows = read_tts_csv(path)
    assert (first.line, first.filename, first.text, first.issue) == (2, "001.mp3", "Caffè; già\nqui", "")
    assert [row.line for row in other_rows] == list(range(4, 11))
    assert [row.issue for row in other_rows] == [
        "Duplicate file name", "Duplicate file name", "Invalid file name", "Invalid file name", "Invalid file name",
        "Empty text", "Expected two columns",
    ]


def test_parse_quest_header_and_legacy_csv_without_header(tmp_path):
    path = tmp_path / "quests.csv"
    path.write_text('id,text\n70000003_accept,"È già qui, vai."\n', encoding="utf-8")
    row, = read_tts_csv(path)
    assert (row.line, row.filename, row.text) == (2, "70000003_accept.mp3", "È già qui, vai.")
    path.write_text('004.MP3,"Perché?"\n', encoding="cp1252")
    row, = read_tts_csv(path)
    assert (row.line, row.filename, row.text) == (1, "004.MP3", "Perché?")


class BatchHarness(TtsWorkflowMixin):
    tts_cancel_requested = False

    def __init__(self):
        self.tts_status = SimpleNamespace(setText=lambda _: None)
        self.results = {}
        self.tts_csv_model = SimpleNamespace(set_result=lambda line, status, _: self.results.update({line: status}))
        self.summary = None

    def post(self, callback, *args):
        callback(*args)

    def tts_text(self, text, **kwargs):
        return text.format(**kwargs)

    def update_tts_progress_percent(self, _):
        pass

    def render_edge_mp3(self, text, voice, rate, work_dir, *, source_block_index):
        if text == "fail":
            raise RuntimeError("conversion failed")
        if text == "cancel":
            self.tts_cancel_requested = True
        audio = work_dir / "audio.mp3"
        audio.write_text(text, encoding="utf-8")
        return audio, [self.tts_timeline_block(
            index=1, source_block_index=source_block_index, chunk_index=1, start_seconds=0,
            duration_seconds=1, text=text, voice_short_name=voice, rate=rate,
        )]

    def csv_tts_finished(self, source, folder, counts, cancelled, fatal_error):
        self.summary = (counts, cancelled, fatal_error)

    def finish_tts_conversion(self):
        pass


def test_batch_preserves_existing_output_continues_after_error_and_keeps_completed_rows(tmp_path, monkeypatch):
    path = tmp_path / "source.csv"
    path.write_text(
        "id,text\nexisting,old\nfirst,ok\nerror,fail\nnext,worked\nstop,cancel\nlast,later\n", encoding="utf-8",
    )
    folder = tmp_path / "out"
    folder.mkdir()
    tts_timeline_path(folder / "existing.mp3").write_text("existing timeline", encoding="utf-8")
    rows = read_tts_csv(path)
    assert csv_output_conflicts(folder, rows) == {2}
    monkeypatch.setattr(csv_page, "audio_duration_seconds", lambda _: 1.0)
    workflow = BatchHarness()
    workflow.csv_tts_worker(str(path), folder, rows, "edge", ("voice", "+0%"))
    assert workflow.results == {2: "Already exists", 3: "Saved", 4: "Failed", 5: "Saved"}
    assert workflow.summary == (Counter({"Saved": 2, "Already exists": 1, "Failed": 1}), True, "")
    assert {file.name for file in folder.glob("*.mp3")} == {"first.mp3", "next.mp3"}
    assert tts_timeline_path(folder / "existing.mp3").read_text(encoding="utf-8") == "existing timeline"
    assert load_tts_timeline_for_audio(folder / "next.mp3")["blocks"][0]["source_block_index"] == 5


def test_local_worker_keeps_same_model_after_failed_row(tmp_path, monkeypatch, capsys):
    model = object()
    loads = []
    synthesis_calls = []

    def prepare(_):
        loads.append(model)
        return model

    def synthesize(text, output, timeline, synthesis):
        assert output == tmp_path / "row.wav"
        assert timeline == tmp_path / "row.json"
        assert synthesis is model
        synthesis_calls.append(text)
        if text == "fail":
            raise RuntimeError("test error")

    monkeypatch.setattr(local_tts_worker, "prepare_synthesis", prepare)
    monkeypatch.setattr(local_tts_worker, "synthesize_to_wav", synthesize)
    monkeypatch.setattr(local_tts_worker.sys, "stdin", StringIO('"caff\\u00e8"\n"fail"\n"ok"\nnull\n'))
    local_tts_worker.synthesize_batch(SimpleNamespace(batch_dir=str(tmp_path)))
    assert loads == [model]
    assert synthesis_calls == ["caffè", "fail", "ok"]
    assert capsys.readouterr().out.splitlines() == [
        "BATCH_READY", "BATCH_RESULT null", "BATCH_READY", 'BATCH_RESULT "test error"',
        "BATCH_READY", "BATCH_RESULT null", "BATCH_READY",
    ]
