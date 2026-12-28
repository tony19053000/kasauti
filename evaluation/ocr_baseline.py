"""The OCR baseline: ordinary OCR plus simple layout rules instead of Patram. The result goes through the same engine.

It never sees the truth. Its word lists hold ordinary document wording, chosen on the development pages, and it finds
the layouts it knows: "label: value", a label beside or above its value, tables, and dates and amounts in sentences.
Text without any of these is not read, which is the honest limit of OCR without a language model.
"""
import re
from dataclasses import replace
from itertools import groupby

from evaluation.ocr_words import SavedPage
from kasauti.models import Box, Field, Reading, Relation
from kasauti.places import Layout
from kasauti.tools import MAXIMUM, parse_number, possible_dates, words

TITLE = re.compile(r"\b(certificate|bill|memo|statement|report|booklet|slip|advice|contract|deed|agreement|notice|invoice)\b", re.I)
TOTAL = re.compile(r"\b((sub)?total|in all|whole|payable|to be paid|payable now|net pay|taken off|sum)\b", re.I)
PERSON = re.compile(r"\b(name|student|pupil|candidate|holder|customer|consumer|staff|employee|awarded to|sold to|paid to|recipient"
                    r"|dear|to|member|provider|landlord|tenant|occupant|acknowledged by|register as)$", re.I)
ROLE = re.compile(r"^(principal|class teacher|controller of examinations|registrar|dean|secretary|director|manager|course organiser"
                  r"|for the committee|landlord|tenant|occupant|customer|service provider)$", re.I)
NUMBERED = re.compile(r"\b(no|number|id|code|entry|serial|account|roll)$", re.I)
# What stands just before a date or an amount in a sentence, and the label it then gets.
BEFORE = [(r"born on", "Date of birth"), (r"began on|joined on", "Course start"), (r"completed on|finished on|graduated on", "Graduation date"),
          (r"made on|dated", "Date"), (r"begins on|starts on|from", "Start date"), (r"ends on|finished by|until", "End date"),
          (r"by|before", "Reply by"), (r"close on", "Last date for replies"), (r"held on|course on|week on", "Event date"),
          (r"rent is", "Rent"), (r"deposit of", "Deposit"), (r"fee (of|is)", "Fee"), (r"please pay", "Amount to pay"), (r"work is|price is", "Agreed price")]
WEEKDAY = r"(?: (?:mon|tues|wednes|thurs|fri|satur|sun)day)?"
# Details that should agree, or come in this order. Each is a pattern for the label.
SAME = [r"due|pay before|day to pay|due on", r"payable|to be paid|^to pay|agreed price|whole job", r"^account( no| number)?$|consumer id",
        r"reply by|replies", r"^fee|amount to pay", r"^rent",
        r"name$|student|pupil|awarded to|holder|staff member|paid to|register as|acknowledged by", r"^to$|dear"]
ORDER = [(r"period from", r"period to"), (r"made on|dated", r"due|pay before|day to pay"), (r"start", r"end date"),
         (r"course start|course began|joined on", r"graduation|completed|finished"), (r"since|joined", r"credited|paid on"),
         (r"^date$", r"reply by"), (r"reply by", r"event date")]


class _Cell:
    """Words the OCR tool saw as one line."""
    def __init__(self, found):
        self.text = " ".join(w.text for w in found)
        lefts, tops, rights, bottoms = zip(*(w.box for w in found))
        self.box: Box = (min(lefts), min(tops), max(rights), max(bottoms))
        self.left, self.right = min(w.flat[0] for w in found), max(w.flat[2] for w in found)
        self.number = parse_number(self.text) is not None

    def under(self, other: "_Cell") -> bool:
        return self.left < other.right and other.left < self.right


class OcrReader:
    """Has the Reader methods, so it goes through the engine exactly like Patram."""
    name, mode = "Ordinary OCR", "recorded"

    def __init__(self, page: SavedPage):
        self.page, self.calls, self.seconds, self.reading = page, 0, page.seconds, None  # calls counts Patram only

    def read(self, document) -> Reading:
        self._fields: list[Field] = []
        self._relations: list[Relation] = []
        self._total_marks: str | None = None
        layout = Layout(self.page.words(document.image))
        rows = []
        for _, row in groupby(zip(layout.row, layout.words), key=lambda x: x[0]):
            rows.append([_Cell([w for _, w in cell]) for _, cell in groupby(row, key=lambda x: x[1].line)])
        used = self._tables(rows)
        self._heading(rows)
        self._pairs([row for i, row in enumerate(rows) if i not in used])
        self._sentences(layout)
        self._links()
        if self._total_marks:
            self._rename(self._total_marks, "total_marks")
        self.reading = Reading("Document", "", tuple(self._fields), tuple(self._relations))
        return self.reading

    def answer(self, document, question, reading):
        return None

    def read_region(self, document, box, kind):
        """OCR reads every line from its own small picture, without the rest of the page, so its first reading is already a
        reading of each detail alone. Treating it like this is fair to the baseline: its sums can still confirm."""
        return next((f.value for f in self._fields if f.box == box), None)

    def spell(self, document, box):
        return " ".join("".join(words(self.read_region(document, box, "name")))) or None

    def point(self, document, label, kind):
        return None

    def _add(self, label: str, value: str, box: Box | None) -> str | None:
        label, value = label.strip(" .:*"), value.strip(" ,;")
        plain = " ".join(words(label))
        if not plain or not words(value):
            return None
        kind = ("number" if parse_number(value) is not None and not NUMBERED.search(plain) else
                "date" if possible_dates(value) is not None else "id" if NUMBERED.search(plain) else
                "name" if PERSON.search(plain) else "text")
        # The engine compares these three with the typed file.
        base = ("roll_number" if re.search(r"roll|admit card|seat number|candidate no", plain) else
                "name" if re.search(r"student|pupil|^candidate$", plain) else "_".join(words(label)))
        key, taken = base, {f.key for f in self._fields}
        while key in taken:
            key += "_again"
        self._fields.append(Field(key, label, value, kind, f"{label} {value}", box))
        return key

    # --- tables ---

    def _tables(self, rows) -> set[int]:
        used, i = set(), 0
        while i < len(rows) - 1:
            head, body = rows[i], []
            misread = sum(c.number for c in head)  # a heading read as a number, such as Q6 as 90
            if len(head) >= 2 and not head[0].number and misread * 3 <= len(head) and not any(":" in c.text for c in head):
                for row in rows[i + 1:]:
                    if not any(c.number for c in row) or body and row[0].number != body[0][0].number:
                        break  # a row with a name after rows of plain amounts belongs to something else
                    body.append(row)
            if body and any(c.number and h.under(c) for c in body[0] for h in head):
                self._table(head, body)
                used |= set(range(i, i + len(body) + 1))
                i += len(body)
            i += 1
        return used

    def _table(self, head, body) -> None:
        cells = []  # (row, column, name of the row, name of the column, key, is it a maximum)
        for r, row in enumerate(body):
            for cell in (c for c in row if c.number):
                above = [n for n, h in enumerate(head) if h.under(cell)]
                names = [c.text for c in row if not c.number and c.right <= cell.left]
                column = min(above, key=lambda n: abs(head[n].right + head[n].left - cell.right - cell.left), default=None)
                side, top = names[-1] if names else "", head[column].text if above else ""
                label = f"{side}, {top}" if side and top else side or top
                if key := self._add(label, cell.text, cell.box):
                    cells.append((r, column, side, top, key, bool(MAXIMUM.search(" ".join(words(label))))))
        for line, across, name in ((1, 0, 2), (0, 1, 3)):  # down a column, then along a row
            for n in {c[line] for c in cells} - {None}:
                own = [c for c in cells if c[line] == n]
                self._sum([(c[4], c[name]) for c in own])
                if len(own) > 2 and TOTAL.search(own[-1][name]) and not own[-1][5] and any(c[5] for c in cells):
                    self._total_marks = own[-1][4]  # a table with maximum marks
            for n in {c[across] for c in cells}:
                pair = [c for c in cells if c[across] == n]
                if len(pair) == 2 and pair[0][5] != pair[1][5]:
                    value, most = sorted(pair, key=lambda c: c[5])
                    self._relations.append(Relation("max", (value[4], most[4])))

    def _rename(self, old: str, new: str) -> None:
        self._fields = [replace(f, key=new) if f.key == old else f for f in self._fields]
        self._relations = [Relation(r.type, tuple(new if k == old else k for k in r.keys)) for r in self._relations]

    # --- everything else ---

    def _heading(self, rows) -> None:
        names = {"Title": None, "Institution": None, "Issuer address": None}
        for cell in (c for row in rows[:4] for c in row if len(c.text.split()) <= 7):
            name = "Title" if TITLE.search(cell.text) else "Issuer address" if re.search(r"\d.*,", cell.text) else "Institution"
            if names[name] is None:
                names[name] = self._add(name, cell.text, cell.box) or ""

    def _pairs(self, rows) -> None:
        amounts: list[tuple[str, str]] = []  # neighbouring rows with one label and one amount
        for i, row in enumerate(rows):
            texts, key, skip = [c.text for c in row], None, False
            below = rows[i + 1] if i + 1 < len(rows) else []
            if below and len(below) == len(row) and all(ROLE.match(c.text.strip()) for c in below):  # signatures
                for cell, role in zip(row, below):
                    self._add(f"Signed, {role.text}", cell.text, cell.box)
                continue
            if all(ROLE.match(t.strip()) for t in texts):
                continue
            for n, cell in enumerate(row):
                if skip:
                    skip = False
                    continue
                label, colon, value = cell.text.partition(":")
                if colon and words(value) and not label.strip().isdigit():
                    self._add(label, value, cell.box)
                elif colon and n + 1 < len(row):
                    self._add(label, texts[n + 1], row[n + 1].box)
                    skip = True
            if len(row) == 2 and not any(":" in t for t in texts) and not row[0].number:
                key = self._add(*texts, row[1].box)
            if key and row[1].number:
                amounts.append((key, texts[0]))
            else:
                self._sum(amounts)
                amounts = []
            if len(row) == len(below) == 1 and len(texts[0].split()) <= 3 and ":" not in texts[0] and (
                    possible_dates(below[0].text) or PERSON.search(texts[0]) or texts[0].casefold() in ("programme", "course")):
                self._add(texts[0], below[0].text, below[0].box)  # a small label above its value
            if len(row) == 1 and possible_dates(texts[0]) is not None and not any(f.value == texts[0] for f in self._fields):
                self._add("Date", texts[0], row[0].box)
            if dear := re.match(r"Dear ([^,]+),", texts[0]):
                self._add("Dear", dear[1], row[0].box)
        self._sum(amounts)

    def _sum(self, amounts) -> None:
        """Amounts below each other, with their labels. A total closes a sum and is the first part of the next one."""
        parts = []
        for key, label in amounts:
            parts.append(key)
            if TOTAL.search(label):
                if len(parts) > 2:
                    self._relations.append(Relation("sum", tuple(parts)))
                parts = [key]

    def _sentences(self, layout: Layout) -> None:
        found = layout.words
        for i in range(1, len(found)):
            for size in (4, 3, 2, 1):
                own = found[i:i + size]
                value = " ".join(w.text for w in own).strip(" .,;")
                if len(own) < size or not (possible_dates(value) or re.match(r"rs|₹|\d", value, re.I) and parse_number(value) is not None):
                    continue
                before = " ".join(w.text for w in found[max(i - 4, 0):i])
                label = next((l for pattern, l in BEFORE if re.search(rf"\b(?:{pattern}){WEEKDAY}$", before, re.I)), None)
                if label and (possible_dates(value) is not None) == (label in ("Date", "Date of birth", "Reply by") or bool(
                        re.search(r"date|start", label, re.I))):
                    self._add(label, value, _Cell(own).box)
                break

    def _links(self) -> None:
        def having(pattern, *kinds):
            return [f for f in self._fields if f.kind in kinds and re.search(pattern, " ".join(words(f.label)))]

        for pattern in SAME:
            for kinds in (("date",), ("number",), ("id", "text"), ("name", "text")):
                first, *others = having(pattern, *kinds) or [None]
                self._relations += [Relation("same", (first.key, o.key)) for o in others if o.kind == first.kind]
        for earlier, later in ORDER:
            a, b = having(earlier, "date"), having(later, "date")
            if a and b and a[0] is not b[0]:
                self._relations.append(Relation("order", (a[0].key, b[0].key)))
        birth, end = having("birth|born", "date"), having("graduation|completed|finished", "date")
        if birth and end:
            self._relations.append(Relation("age", (birth[0].key, end[0].key)))
        self._relations = list(dict.fromkeys(self._relations))
