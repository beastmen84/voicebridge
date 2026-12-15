import csv
import ntpath
from collections import Counter
from dataclasses import dataclass, replace
from itertools import islice
from pathlib import Path

from voicebridge.tts_timeline import tts_timeline_path

CSV_HEADER_NAMES = {"id", "file", "filename", "file_name", "nome_file", "nome"}
CSV_HEADER_TEXT = {"text", "testo"}


@dataclass(frozen=True)
class CsvTtsRow:
    line: int
    filename: str
    text: str
    issue: str = ""


def _has_header(fields: list[str]) -> bool:
    if len(fields) != 2:
        return False
    name, text = (field.strip().casefold().replace(" ", "_") for field in fields)
    return name in CSV_HEADER_NAMES and text in CSV_HEADER_TEXT


def _delimiter(stream) -> str:
    def score(delimiter: str) -> tuple[bool, int]:
        stream.seek(0)
        sample = [fields for fields in islice(csv.reader(stream, delimiter=delimiter), 24) if fields]
        return bool(sample and _has_header(sample[0])), sum(len(fields) == 2 for fields in sample)

    delimiter = max((",", ";"), key=score)
    stream.seek(0)
    return delimiter


def _read_rows(stream) -> list[CsvTtsRow]:
    reader = csv.reader(stream, delimiter=_delimiter(stream), strict=True)
    rows = []
    first = True
    while True:
        line = reader.line_num + 1
        try:
            fields = next(reader)
        except StopIteration:
            break
        except csv.Error as exc:
            raise ValueError(f"CSV syntax error at line {line}: {exc}") from exc
        if not fields or (len(fields) == 1 and not fields[0].strip()):
            continue
        if first:
            first = False
            if _has_header(fields):
                continue
        name = fields[0].strip()
        text = fields[1].replace("\r\n", "\n").replace("\r", "\n").strip() if len(fields) > 1 else ""
        if len(fields) != 2:
            rows.append(CsvTtsRow(line, name, text, "Expected two columns"))
            continue
        filename = name if name.lower().endswith(".mp3") else f"{name}.mp3"
        if (
            not name or any(char in name for char in "/\\:")
            or ntpath.isreserved(name) or ntpath.isreserved(filename)
            or not Path(filename).stem.strip(" .")
            or len(tts_timeline_path(filename).name.encode("utf-16-le")) > 510
        ):
            rows.append(CsvTtsRow(line, name, text, "Invalid file name"))
            continue
        rows.append(CsvTtsRow(line, filename, text, "" if text else "Empty text"))

    names = Counter(row.filename.casefold() for row in rows if row.issue in {"", "Empty text"})
    return [
        replace(row, issue="Duplicate file name")
        if not row.issue and names[row.filename.casefold()] > 1 else row
        for row in rows
    ]


def read_tts_csv(path: str | Path) -> list[CsvTtsRow]:
    path = Path(path)
    with path.open("rb") as stream:
        prefix = stream.read(2)
    encodings = ("utf-16",) if prefix in (b"\xff\xfe", b"\xfe\xff") else ("utf-8-sig", "cp1252")
    for encoding in encodings:
        try:
            with path.open(encoding=encoding, newline="") as stream:
                return _read_rows(stream)
        except UnicodeDecodeError:
            continue
    raise ValueError("Could not decode the CSV file.")


def csv_output_conflicts(folder: Path, rows: list[CsvTtsRow]) -> set[int]:
    try:
        present = {entry.name.casefold() for entry in folder.iterdir()}
    except FileNotFoundError:
        return set()
    return {
        row.line for row in rows if not row.issue and (
            row.filename.casefold() in present or tts_timeline_path(row.filename).name.casefold() in present
        )
    }
