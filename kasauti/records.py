"""Typed results (CSV or XLSX): loading, and comparing them with the paper."""
import csv
import io
import zipfile
from dataclasses import dataclass
from decimal import Decimal

from .models import Check, Field
from .tools import brief, parse_number, passes, same_value, tidy

COLUMNS = ("roll_number", "name", "marks")
MAX_ROWS = 10_000
MAX_UNZIPPED = 50 * 1024 * 1024


class RecordsError(ValueError):
    """The message is safe to show to the user."""


@dataclass(frozen=True)
class Record:
    roll_number: str
    name: str
    marks: str


def load_records(data: bytes) -> list[Record]:
    rows = _xlsx_rows(data) if data[:4] == b"PK\x03\x04" else _csv_rows(data)
    rows = [r for r in rows if any(r)]
    if not rows:
        raise RecordsError("The typed results file is empty.")
    header = ["_".join(h.casefold().split()) for h in rows[0]]
    missing = [c for c in COLUMNS if header.count(c) != 1]
    if missing:
        raise RecordsError(f"The typed results file needs exactly one column named: {', '.join(missing)}.")
    places = [header.index(c) for c in COLUMNS]
    records = []
    for number, row in enumerate(rows[1:], start=1):
        if len(row) != len(header):
            raise RecordsError(f"Record {number} in the typed results file has the wrong number of columns.")
        records.append(Record(*(row[p] for p in places)))
    if not records:
        raise RecordsError("The typed results file has no students in it.")
    return records


def _csv_rows(data: bytes) -> list[list[str]]:
    try:
        text = data.decode("utf-8-sig")
        if "\x00" in text:
            raise ValueError
        rows = [[cell.strip() for cell in row] for row in csv.reader(io.StringIO(text, newline=""), strict=True)]
    except (ValueError, csv.Error):
        raise RecordsError("The typed results file is not a readable CSV or XLSX file.") from None
    return _limit(rows)


def _xlsx_rows(data: bytes) -> list[list[str]]:
    import openpyxl
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            if sum(i.file_size for i in archive.infolist()) > MAX_UNZIPPED:
                raise ValueError
        sheet = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True).worksheets[0]
        rows = []
        for row in sheet.iter_rows(values_only=True, max_row=MAX_ROWS + 2, max_col=50):
            rows.append(["" if v is None else str(v).strip() for v in row])
    except Exception:  # openpyxl raises many kinds of error on broken files
        raise RecordsError("The typed results file is not a readable CSV or XLSX file.") from None
    # Spreadsheets often have blank columns after the data.
    width = max((i + 1 for r in rows for i, v in enumerate(r) if v), default=0)
    return _limit([(r + [""] * width)[:width] for r in rows])


def _limit(rows):
    if len(rows) > MAX_ROWS + 1:
        raise RecordsError(f"The typed results file has more than {MAX_ROWS} rows.")
    return rows


def _roll(text: str | None) -> str:
    """14, 014 and 14.0 are the same roll number."""
    text = tidy(text).rstrip(".")
    if text.endswith(".0") and text[:-2].isdigit():
        text = text[:-2]
    return text.lstrip("0") or text[:1]


def _check(result: str, detail: str, **kw) -> Check:
    return Check("compare", result, detail, source="typed_file", **kw)


def compare_records(fields: dict[str, Field], records: list[Record], pass_mark: Decimal,
                    total_max: Decimal | None) -> tuple[dict[str, Check], Record | None]:
    """Checks for roll_number, name and total_marks. A row is found by roll number, but its marks confirm
    something only if the name also matches and belongs to no other row.
    The record is returned when its marks were compared with that certainty and differ."""
    roll, name, marks = (fields.get(k) for k in ("roll_number", "name", "total_marks"))
    present = [f.key for f in (roll, name, marks) if f and f.value]

    def all_unknown(detail):
        return {k: _check("cannot_tell", detail) for k in present}

    if any(f and f.unclear for f in (roll, name)):
        return all_unknown("The roll number or the name is hard to read, so the typed file could not be matched."), None

    if not roll or not roll.value:
        return all_unknown("No roll number was read, so the typed file could not be matched."), None
    matches = [r for r in records if _roll(r.roll_number) == _roll(roll.value)]
    if len(matches) != 1:
        problem = (f"Roll number {roll.value} is not in the typed file." if not matches else
                   f"Roll number {roll.value} appears {len(matches)} times in the typed file.")
        action = (f"Check the roll number on the paper and in your typed file, because {roll.value} is not in the file."
                  if not matches else f"Check your typed file, because it lists roll number {roll.value} more than once.")
        return all_unknown(problem) | {"roll_number": _check("disagrees", problem, action=action)}, None

    record = matches[0]
    checks = {}
    firm = False
    if name and name.value:
        match = same_value("name", name.value, record.name)
        if not match:  # possibly another student, so nothing in this row may be used
            detail = (f"The paper says {name.value}, but the typed file says {record.name or 'nothing'} "
                      f"for roll number {roll.value}.")
            if match is None and record.name:
                doubt = _check("cannot_tell", f"{detail} It is not certain that this is the same student.")
            else:
                action = (f"Find out who roll number {roll.value} belongs to: {brief(name.value)} or {brief(record.name)}."
                          if record.name else f"Check your typed file, because roll number {roll.value} has no name there.")
                doubt = _check("disagrees", detail, conflict=_paper_vs_file(name.value, record.name),
                              action=action)
            return all_unknown("The marks were not compared because the names do not clearly match.") | {
                "name": doubt, "roll_number": doubt}, None
        # If any other row may be the same student, the name cannot confirm the roll number.
        firm = all(r is record or same_value("name", r.name, name.value) is False for r in records)
        detail = f"The typed file also has {record.name} at roll number {roll.value}."
        checks["name"] = _check("agrees", detail, confirms=True)
        checks["roll_number"] = _check("agrees", detail, confirms=firm)
        doubt = f"another row in the file may also be {name.value}"
    else:
        checks["roll_number"] = _check("cannot_tell", "No name was read to confirm the match.")
        doubt = "no name was read to confirm the student"

    if not marks or not marks.value:
        return checks, None
    if marks.unclear:
        return checks | {"total_marks": _check("cannot_tell", "The mark is hard to read, so it was not compared.")}, None
    on_paper, typed = parse_number(marks.value), parse_number(record.marks)
    match = same_value("number", marks.value, record.marks)
    if match:
        detail = f"The typed file also says {record.marks} for roll number {roll.value}"
        checks["total_marks"] = (_check("agrees", f"{detail}.", confirms=True) if firm else
                                 _check("cannot_tell", f"{detail}, but {doubt}."))
        return checks, None
    detail = f"The paper says {marks.value}, but the typed file says {record.marks or 'nothing'}."
    if match is None and on_paper is None and record.marks:
        checks["total_marks"] = _check("cannot_tell", f"{detail} These could not be compared with certainty.")
        return checks, None
    # A typed mark that is empty or unclear is a problem in the file, so it is reported as a difference.
    serious = None in (on_paper, typed) or passes(on_paper, pass_mark, total_max) != passes(typed, pass_mark, total_max)
    action = (f"Check on the paper whether {marks.label} is {brief(marks.value)} or {brief(record.marks)}."
              if record.marks else f"Check your typed file, because roll number {roll.value} has no mark there.")
    checks["total_marks"] = _check("disagrees", detail, serious=serious, action=action,
                                  conflict=_paper_vs_file(marks.value, record.marks))
    return checks, record if firm else None


def _paper_vs_file(paper: str, typed: str) -> dict:
    return {"left_label": "Paper", "left": paper, "right_label": "Typed file", "right": typed}
