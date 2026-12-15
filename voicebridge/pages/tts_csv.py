import json
import subprocess
import tempfile
from collections import Counter
from contextlib import suppress
from functools import partial
from pathlib import Path

from PySide6.QtCore import QAbstractTableModel, QSortFilterProxyModel, Qt
from PySide6.QtWidgets import QAbstractItemView, QCheckBox, QFileDialog, QHBoxLayout, QHeaderView, QLabel, QTableView

from voicebridge.app_paths import external_base_dir, local_tts_worker_path, ml_python_path
from voicebridge.background_jobs import BackgroundThread
from voicebridge.constants import RATE_CHOICES
from voicebridge.file_checks import ensure_free_space
from voicebridge.media_tools import audio_duration_seconds, convert_audio_to_mp3
from voicebridge.process_jobs import run_worker_process_job
from voicebridge.readers import file_signature
from voicebridge.tts_csv import csv_output_conflicts
from voicebridge.tts_engine import TtsCancelled
from voicebridge.tts_timeline import commit_tts_output, load_local_tts_chunk_timeline
from voicebridge.ui.widgets import Card

CSV_MODE = 2
CSV_OUTPUT_MIN_FREE_BYTES = 128 * 1024 * 1024


class CsvTtsPreviewModel(QAbstractTableModel):
    def __init__(self, translate, parent):
        super().__init__(parent)
        self.translate = translate
        self.rows = []
        self.indices = {}
        self.conflicts = set()
        self.results = {}

    def set_rows(self, rows):
        self.beginResetModel()
        self.rows = rows
        self.indices = {row.line: index for index, row in enumerate(rows)}
        self.conflicts = set()
        self.results.clear()
        self.endResetModel()

    def set_conflicts(self, conflicts, *, reset_results=False):
        self.conflicts = conflicts
        if reset_results:
            self.results.clear()
        self.refresh_statuses()

    def refresh_statuses(self):
        if self.rows:
            self.dataChanged.emit(self.index(0, 3), self.index(len(self.rows) - 1, 3))

    def set_result(self, line, status, detail):
        self.results[line] = (status, detail)
        index = self.index(self.indices[line], 3)
        self.dataChanged.emit(index, index)

    def rowCount(self, parent=None):
        return 0 if parent is not None and parent.isValid() else len(self.rows)

    def columnCount(self, parent=None):
        return 0 if parent is not None and parent.isValid() else 4

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return self.translate(("CSV line", "File name", "Text", "Status")[section])
        return None

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        row = self.rows[index.row()]
        if role == Qt.ItemDataRole.UserRole:
            status, _ = self.results.get(row.line, ("", ""))
            return "problem" if row.issue or status == "Failed" else ""
        if role not in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.ToolTipRole):
            return None
        if index.column() != 3:
            value = (str(row.line), row.filename, row.text)[index.column()]
            return " ".join(value.splitlines()) if role == Qt.ItemDataRole.DisplayRole else value
        status, detail = self.results.get(row.line, ("", ""))
        status = status or row.issue or ("Already exists" if row.line in self.conflicts else "Ready")
        translated = self.translate(status)
        if detail and role == Qt.ItemDataRole.ToolTipRole:
            return f"{translated}\n{detail}"
        return translated


class CsvTtsWorkflowMixin:
    def build_tts_csv_page(self):
        card = Card("CSV preview")
        self.tts_csv_summary = QLabel()
        self.tts_csv_summary.setWordWrap(True)
        summary_row = QHBoxLayout()
        summary_row.addWidget(self.tts_csv_summary, 1)
        problems_only = QCheckBox("Show problems only")
        summary_row.addWidget(problems_only)
        card.content_layout.addLayout(summary_row)
        table = QTableView(card)
        table.setObjectName("ttsCsvPreview")
        self.tts_csv_model = CsvTtsPreviewModel(self.tts_text, table)
        proxy = QSortFilterProxyModel(table)
        proxy.setSourceModel(self.tts_csv_model)
        proxy.setFilterRole(Qt.ItemDataRole.UserRole)
        proxy.setFilterKeyColumn(3)
        problems_only.toggled.connect(lambda enabled: proxy.setFilterFixedString("problem" if enabled else ""))
        table.setModel(proxy)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.verticalHeader().hide()
        table.setWordWrap(False)
        header = table.horizontalHeader()
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        table.setColumnWidth(0, 80)
        table.setColumnWidth(1, 210)
        table.setColumnWidth(3, 175)
        table.setMinimumHeight(180)
        card.content_layout.addWidget(table)
        self.tts_csv_preview_folder = ""
        self.tts_csv_last_folder = ""
        self.tts_document_mode = 0
        self.tts_loaded_input_path = ""
        self.tts_input_load_id = 0
        return card

    def retranslate_tts_csv_page(self):
        if self.tts_mode_index() != CSV_MODE:
            return
        self.tts_csv_model.headerDataChanged.emit(Qt.Orientation.Horizontal, 0, 3)
        self.tts_csv_model.refresh_statuses()
        self.update_csv_preview_summary()

    def select_csv_output_folder(self):
        initial = Path(self.tts_output_picker.text()).expanduser()
        if not initial.is_dir():
            initial = Path(self.tts_input_picker.text()).expanduser().parent
        path = QFileDialog.getExistingDirectory(self, self.tts_text("Choose output folder"), str(initial))
        if path:
            self.tts_output_picker.set_text(path)
            self.last_auto_save_path = ""
            self.refresh_csv_output_preview()

    def refresh_csv_output_preview(self):
        if self.tts_mode_index() != CSV_MODE or self.is_converting:
            return
        model = self.tts_csv_model
        path = self.tts_output_picker.text()
        try:
            conflicts = csv_output_conflicts(Path(path).expanduser(), model.rows) if path else set()
        except OSError as exc:
            self.tts_csv_summary.setText(self.tts_text("Cannot read output folder: {error}", error=exc))
            return
        model.set_conflicts(conflicts, reset_results=path != self.tts_csv_preview_folder)
        self.tts_csv_preview_folder = path
        self.update_csv_preview_summary()
        self.update_tts_button_state()

    def update_csv_preview_summary(self):
        model = self.tts_csv_model
        invalid = sum(bool(row.issue) for row in model.rows)
        existing = len(model.conflicts)
        self.tts_csv_summary.setText(self.tts_text(
            "{total} CSV rows · {ready} ready · {existing} already present · {invalid} invalid",
            total=len(model.rows), ready=len(model.rows) - existing - invalid, existing=existing, invalid=invalid,
        ))

    def start_csv_tts(self):
        source = self.tts_input_picker.text()
        if file_signature(source) != self.cached_input_signature:
            self.start_language_detection(source, csv_changed=True)
            return
        path = self.tts_output_picker.text()
        try:
            if not path:
                raise ValueError("Choose an output folder.")
            folder = Path(path).expanduser().resolve()
            self.refresh_csv_output_preview()
            model = self.tts_csv_model
            conflicts = csv_output_conflicts(folder, model.rows)
            rows = [row for row in model.rows if not row.issue and row.line not in conflicts]
            if not rows:
                raise ValueError("No CSV rows are ready to generate.")
            engine = self.tts_engine_key()
            if engine == "local":
                profile, device, preset = self.collect_local_voice_options()
                python_path, worker_path = ml_python_path(), local_tts_worker_path()
                if not python_path.is_file() or not worker_path.is_file():
                    raise ValueError("Local TTS runtime or worker missing.")
                options = (python_path, worker_path, profile, device, preset)
            else:
                _, voice = self.selected_voice_assignment()
                rate = self.rate_combo.currentText()
                if rate not in RATE_CHOICES:
                    raise ValueError("Please select a valid speed.")
                options = (voice, rate)
            folder.mkdir(parents=True, exist_ok=True)
            ensure_free_space(folder / rows[0].filename, CSV_OUTPUT_MIN_FREE_BYTES, "CSV TTS output")
        except (OSError, RuntimeError, ValueError) as exc:
            self.show_error(self.tts_text("Error"), self.tts_text(str(exc)))
            return
        model.set_conflicts(conflicts, reset_results=True)
        self.tts_running_source_path = source
        self.tts_cpu_retry_callback = None
        self.start_tts_busy(self.tts_text("Starting CSV batch..."), percent=True)
        BackgroundThread(
            target=self.csv_tts_worker, args=(source, folder, rows, engine, options, len(conflicts)), daemon=True,
        ).start()

    def csv_tts_worker(self, source, folder, rows, engine, options, already_present=0):
        counts = Counter()
        fatal_error = ""

        def show_row(row):
            self.post(self.tts_status.setText, self.tts_text(
                "Generating CSV row {current}/{total} · {file}",
                current=sum(counts.values()) + 1, total=len(rows), file=row.filename,
            ))

        def finish_row(row, status, detail=""):
            counts[status] += 1
            self.post(self.tts_csv_model.set_result, row.line, status, detail)
            self.post(self.update_tts_progress_percent, sum(counts.values()) * 100 / len(rows))

        def publish_row(row, render):
            try:
                save_path = folder / row.filename
                staged, blocks = render()
                if self.tts_cancel_requested:
                    raise TtsCancelled()
                duration = audio_duration_seconds(staged)
                if duration <= 0:
                    raise ValueError("TTS did not produce playable audio.")
                commit_tts_output(
                    staged, save_path, overwrite=False, engine=engine, mode="csv", source_path=source,
                    blocks=blocks, total_duration_seconds=duration,
                )
            except FileExistsError:
                finish_row(row, "Already exists")
            except (OSError, RuntimeError, TimeoutError, ValueError) as exc:
                finish_row(row, "Failed", str(exc))
            else:
                finish_row(row, "Saved")

        try:
            if engine == "local":
                with tempfile.TemporaryDirectory(prefix="voicebridge-csv-", dir=folder) as work_dir:
                    self.run_local_csv_worker(Path(work_dir), rows, options, show_row, publish_row, finish_row)
            else:
                voice, rate = options
                for row in rows:
                    if self.tts_cancel_requested:
                        raise TtsCancelled()
                    show_row(row)
                    with tempfile.TemporaryDirectory(prefix="voicebridge-csv-", dir=folder) as work_dir:
                        publish_row(row, partial(
                            self.render_edge_mp3,
                            row.text, voice, rate, Path(work_dir), source_block_index=row.line,
                        ))
        except TtsCancelled:
            pass
        except (OSError, RuntimeError, TimeoutError, ValueError) as exc:
            fatal_error = str(exc)
        finally:
            counts["Already exists"] += already_present
            self.post(self.csv_tts_finished, source, str(folder), counts, self.tts_cancel_requested, fatal_error)
            self.post(self.finish_tts_conversion)

    def run_local_csv_worker(self, work_dir, rows, options, show_row, publish_row, finish_row):
        python_path, worker_path, profile, device, preset = options
        command = self.local_tts_worker_command(python_path, worker_path, None, None, profile, device, preset)
        command.extend(["--batch-dir", str(work_dir)])
        pending = iter(rows)
        active_row = None
        completed = 0

        def render():
            mp3_path = work_dir / "row.mp3"
            mp3_path.unlink(missing_ok=True)
            convert_audio_to_mp3(work_dir / "row.wav", mp3_path)
            chunks = load_local_tts_chunk_timeline(work_dir / "row.json")
            return mp3_path, self.local_tts_timeline_blocks(chunks, profile, source_block_index=active_row.line)

        def on_output(output):
            nonlocal active_row, completed
            if self.tts_cancel_requested:
                return
            if output.line == "BATCH_READY":
                active_row = next(pending, None)
                if active_row is not None:
                    show_row(active_row)
                request = None if active_row is None else active_row.text
                with suppress(BrokenPipeError):
                    self.tts_process.stdin.write(json.dumps(request) + "\n")
                    self.tts_process.stdin.flush()
            elif output.line.startswith("BATCH_RESULT ") and active_row is not None:
                error = json.loads(output.line.removeprefix("BATCH_RESULT "))
                if error is None:
                    # The process runner still owns and will reap the worker if cancellation occurs here.
                    with suppress(TtsCancelled):
                        publish_row(active_row, render)
                else:
                    finish_row(active_row, "Failed", error)
                completed += 1

        try:
            result = run_worker_process_job(
                command, cwd=external_base_dir(), stdin=subprocess.PIPE,
                on_process_start=lambda process: setattr(self, "tts_process", process),
                on_output=on_output, should_cancel=lambda: self.tts_cancel_requested,
            )
            if result.cancelled:
                raise TtsCancelled()
            if result.return_code != 0 or completed != len(rows):
                message = "\n".join(result.recent_output[-8:])
                raise RuntimeError(message or "Local TTS ended before the batch completed.")
        finally:
            if self.tts_process is not None and self.tts_process.poll() is None:
                with suppress(OSError):
                    self.tts_process.terminate()
                self.tts_process.wait()
            self.tts_process = None

    def csv_tts_finished(self, source, folder, counts, cancelled, fatal_error):
        self.tts_csv_last_folder = folder
        summary = self.tts_text(
            "CSV batch · {saved} saved · {failed} failed · {skipped} skipped",
            saved=counts["Saved"], failed=counts["Failed"], skipped=counts["Already exists"],
        )
        if cancelled:
            summary = self.tts_text("Cancelled. {summary}", summary=summary)
        self.tts_status.setText(summary)
        if counts["Saved"]:
            self.record_job("TTS", "CSV batch", source, folder, summary)
        if fatal_error:
            self.show_error(self.tts_text("Error"), f"{summary}\n\n{fatal_error}")
