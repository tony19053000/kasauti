"""Finds the place on the page that belongs to one field, among the words an OCR tool found.

The quoted line and the label decide the place. If they point to different places, or to several, the value may still
choose one, but then the place is not "certain". If that leaves a doubt too, there is no place: better none than a
wrong one. Text that is nothing like the value is never a place, because then the search itself has probably failed.
"""
import re
from dataclasses import dataclass, replace
from difflib import SequenceMatcher
from functools import cached_property

from .models import Box, Field
from .ocr import Word
from .tools import ABSENT, MAXIMUM, is_maximum, is_total, parse_number, possible_dates, reads_same, words

CONTEXT = 40       # letters and digits of the quoted line compared on each side of a place
SAME_CONTEXT = 0.8  # this much of the quoted line must be there; below it, the quote says nothing
SAME_LABEL = 0.5   # at least this much of the label must be beside or above the place
MARGINS = (0.01, 0.004)  # what a close-up shows around a value, as fractions of the page, if nothing else stands there
OVERLAP = 0.4      # the boxes of two rows may share this much of the height, because OCR draws them a little too large and
# straight around tilted text. The cut then goes through the middle of what they share, so at most a fifth of a neighbour shows
LEAD = 0.15        # places this close to the best one are as good as it
SAME_WORD = 0.8    # words this similar may be one word with a reading mistake
LOOK_ALIKE = {"o0", "l1", "i1", "s5", "b8", "z2", "g9", "g6"}
UNSURE = 0.6       # the tool did not really read this
UNIQUE = 6         # a text with this many letters and digits is unlikely to be on the page by chance
SUMMARY = re.compile(r"\b(?:(?:sub ?)?totals?|gst|cgst|sgst|igst|vat|tax|discount|payable|whole job|round\w*|service|freight|delivery|net|due)\b")
CURRENCY = {"rs", "inr", "₹", "rp", "idr"}


@dataclass(frozen=True)
class Place:
    text: str            # what the OCR tool read there
    confidence: float
    box: Box | None      # None if the text runs over two lines
    certain: bool        # the quote and the label point here and nowhere else, whatever the value says
    same: bool           # it reads the same as the value of the field; if not, one or two characters differ
    fits: bool = True    # False: Patram pointed here, but the row or column is about maximums and the label is not, or the reverse


def shared(a: Box, b: Box) -> float:
    """The part of the smaller box that lies in the other one."""
    width, height = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
    smaller = min((x[2] - x[0]) * (x[3] - x[1]) for x in (a, b))
    return max(width, 0) * max(height, 0) / smaller if smaller else 0.0


def squeeze(text: str | None) -> str:
    """Letters and digits only."""
    return "".join(words(text))


def same_text(field: Field, text: str) -> bool:
    """OCR often loses a space or a comma. That matters only in numbers and dates."""
    return reads_same(field.kind, text, field.value) or (
        field.kind not in ("number", "date") and squeeze(text) == squeeze(field.value) != "")


def _alike(a: str, b: str) -> float:
    return SequenceMatcher(None, a, b, autojunk=False).ratio() if a and b else 0.0


def one_slip_apart(a: str, b: str) -> bool:
    """The same length with one character in five different, or one if shorter: what a misreading looks like.
    A lost or added character is left out, because OCR itself often makes that mistake: ₹500 becomes 7500. So is a letter for
    a digit, unless the two look alike: the heading Q5 is no reading of the number 15."""
    other = [(x, y) for x, y in zip(a, b) if x != y]
    return len(a) == len(b) and 0 < len(other) <= max(1, len(a) // 5) and all(
        x.isdigit() == y.isdigit() or x + y in LOOK_ALIKE or y + x in LOOK_ALIKE for x, y in other)


def _clean(text: str) -> str:
    return text.strip(" .,;:()[]\"'“”‘’|")


@dataclass(frozen=True)
class _Spot:
    start: int
    end: int
    quote: float
    label: float
    match: bool
    close: bool


@dataclass(frozen=True)
class Cell:
    """Words of one row that stand close together. A number is always a cell of its own, unless it is inside a text."""
    text: str
    left: float
    right: float
    number: bool
    label: bool = False  # it ends with a colon, so it names what comes after it and not a column


@dataclass(frozen=True)
class Around:
    """What stands around a value, as OCR sees it."""
    left: str | None      # the text before it in its row
    above: str | None     # the heading of its column
    several: bool         # there is more than one column of numbers, so the heading decides what the value is
    last: bool            # nothing stands further to the right in the row of headings
    lost: bool            # there is a row of headings, but none of them stands above the value
    beside: bool = False  # it is the only number of its row and stands directly behind the text before it


class Layout:
    """The words of a page in reading order, row by row."""

    def __init__(self, found: list[Word]):
        rows: list[list[Word]] = []
        for word in sorted(found, key=lambda w: w.flat[1] + w.flat[3]):
            if rows and _same_row(rows[-1], word):
                rows[-1].append(word)
            else:
                rows.append([word])
        self.words = [w for row in rows for w in sorted(row, key=lambda w: w.flat[0])]
        self.row = [n for n, row in enumerate(rows) for _ in row]
        self.parts = [words(w.text) for w in self.words]
        self.text = ["".join(parts) for parts in self.parts]
        self.stream = "".join(self.text)
        self.at = [0]  # where each word starts in the stream
        for text in self.text:
            self.at.append(self.at[-1] + len(text))

    def find(self, field: Field) -> Place | None:
        """The place of this field, or None if it is not clear."""
        if not field.value or not field.label_sure:  # without a label, nobody can say which print is meant
            return None
        spots = self._spots(field)
        by_quote, by_label = ([s for s in spots if (own := getattr(s, score)) and own > top - LEAD]
                              for score in ("quote", "label")
                              for top in [max((getattr(s, score) for s in spots), default=0)])
        agreed = [s for s in by_quote if s in by_label] if by_quote and by_label else by_quote or by_label
        if len(agreed) == 1 and (agreed[0].quote or agreed[0].label == 1):
            spot, = agreed
            if spot.close and self._is_neighbour(spot, field):
                return None
            if (spot.match or spot.close) and (spot.quote or self._label_is_there(spot, field.label)):
                return self._place(spot, certain=True)
            if not spot.close:  # "Fee" is part of the printed "Fee to bring", which may be another detail
                return self._place(spot, certain=False) if spot.match else None
            # Only one word of a sentence fits the label, such as "The last date to ... is" for "Date", and the text differs.
            by_quote, by_label, agreed = [], [], []
        left = agreed or by_quote + by_label
        fits = [s for s in left or spots if s.match]
        if len(fits) == 1 and (left or len(squeeze(field.value)) >= UNIQUE):
            return self._place(fits[0], certain=False)
        return None

    def place_of(self, own: tuple[int, ...], field: Field) -> Place:
        """These words, which are certainly where the detail stands."""
        text = _clean(" ".join(self.words[i].text for i in own))
        lefts, tops, rights, bottoms = zip(*(self.words[i].box for i in own))
        return Place(text, min(self.words[i].confidence for i in own), (min(lefts), min(tops), max(rights), max(bottoms)), True, same_text(field, text))

    def _place(self, spot: _Spot, certain: bool) -> Place:
        own = self.words[spot.start:spot.end]
        lefts, tops, rights, bottoms = zip(*(w.box for w in own))
        one_row = self.row[spot.start] == self.row[spot.end - 1]
        return Place(_clean(" ".join(w.text for w in own)), min(w.confidence for w in own),
                     (min(lefts), min(tops), max(rights), max(bottoms)) if one_row else None, certain, spot.match)

    # --- rows and columns ---

    @cached_property
    def cells(self) -> list[list[Cell]]:
        rows: list[list[list[int]]] = []
        for i, word in enumerate(self.words):
            if self.row[i] == len(rows):
                rows.append([[i]])
                continue
            before = self.words[i - 1]
            gap, high = word.box[0] - before.box[2], word.box[3] - word.box[1]
            amounts = [parse_number(_clean(w.text)) is not None for w in (before, word)]
            if before.line == word.line and gap < high * 1.2 and not all(amounts):
                rows[-1][-1].append(i)
            else:
                rows[-1].append([i])
        found = []
        for row in rows:
            cells = []
            for own in row:
                last = own[-1]
                if len(own) > 1 and parse_number(_clean(self.words[last].text)) is not None and self.text[last - 1] not in CURRENCY:
                    cells += [own[:-1], own[-1:]]  # "Total 72" that OCR saw as one line
                else:
                    cells.append(own)
            found.append([self._cell(own) for own in cells if any(self.text[i] for i in own)])
        return found

    def _cell(self, own: list[int]) -> Cell:
        text = _clean(" ".join(self.words[i].text for i in own))
        return Cell(text, min(self.words[i].box[0] for i in own), max(self.words[i].box[2] for i in own), parse_number(text) is not None,
                    self.words[own[-1]].text.rstrip().endswith(":"))

    def row_of(self, box: Box) -> int | None:
        """The row this place is in. OCR may see nothing in the place itself, but something beside it."""
        inside = [i for i, w in enumerate(self.words) if self.text[i] and shared(w.box, box) > 0.5]
        beside = [i for i, w in enumerate(self.words) if self.text[i] and w.box[1] < (box[1] + box[3]) / 2 < w.box[3]]
        near = inside or sorted(beside, key=lambda i: max(self.words[i].box[0] - box[2], box[0] - self.words[i].box[2]))
        return self.row[near[0]] if near else None

    def around(self, box: Box) -> Around | None:
        row = self.row_of(box)
        if row is None:
            return None
        texts = [c for c in self.cells[row] if not c.number]
        left = max((c for c in texts if c.right <= box[0] + 0.01), key=lambda c: c.right, default=None)
        begin = left.right if left else 0
        end = min((c.left for c in texts if c.left >= box[2] - 0.01), default=1)
        others = [c for c in self.cells[row] if c.number and begin - 0.01 <= c.left and c.right <= end + 0.01
                  and not (c.left < box[2] and c.right > box[0])]
        above, heads = None, []
        for up in range(row - 1, -1, -1):
            cells = self.cells[up]
            over = [c for c in cells if c.left < box[2] + 0.005 and c.right > box[0] - 0.005]
            if any(not c.number for c in over):
                above, heads = next(c for c in over if not c.number), cells
                break
            if not any(c.number for c in cells) and len(cells) > 1:
                heads = cells if not any(c.label or any(map(str.isdigit, c.text)) for c in cells) else []  # "Paid on: 24 May" is none
                break
            if all(c.number for c in cells):
                break  # a row without a name belongs to another table
        heads = [c for c in heads if not c.number and begin < (c.left + c.right) / 2 < end]
        return Around(left and left.text, above and above.text, bool(others) or len(heads) > 1,
                      bool(above) and above.right >= max((c.right for c in heads), default=1), bool(heads) and above is None,
                      bool(left) and not others and box[0] - left.right < (box[3] - box[1]) * 3)

    def label_fits(self, box: Box, field: Field) -> bool:
        """Is it certain that this number is what its label says? With more than one column of numbers, the heading above it
        must be the one that Patram gave. If Patram gave none, or OCR sees another one, it could be the wrong column."""
        near = self.around(box)
        if near is None:
            return False
        if field.column:
            item = " ".join(_without(words(field.label), words(field.column)))
            return _is_heading(near.above, field.column) and (not item or _names(near.left, item)) or \
                _is_heading(near.left, field.column) and _names(near.above, item)
        if _is_heading(near.above, field.label):
            return True  # the label itself stands above the value
        if near.several and sum(parse_number(w) is not None for w in (field.quote or "").split()) > 1:
            return False  # Patram gave several numbers for this row and did not say which is which
        if near.beside and is_total(" ".join(words(field.label))) and not is_maximum(field) and _is_heading(near.left, field.label):
            return True  # "Grand total: 78" on a line of its own below a table
        if near.several:  # "Sub-total" and "GST" often have only the last column
            says = " ".join(words(field.label))
            return bool(SUMMARY.search(says)) and near.last and _names(near.left, field.label) and not MAXIMUM.search(
                " ".join(words(near.above)))
        return not near.lost

    def label_seen(self, field: Field, box: Box) -> bool:
        """For a label that our own code made: does the page itself put it to this value? The label stands directly before the
        value in its row, or directly above it and clearly closer than the text below, with nothing in between. In a sentence,
        the words around the value are the quoted ones."""
        if field.derived == "sentence":
            own = [i for i, w in enumerate(self.words) if shared(w.box, box) > 0.5]
            return bool(own) and max((self._quote_fit(own[0], own[-1] + 1, *c) for c in self._context(field)), default=0) >= SAME_CONTEXT
        label, row = squeeze(field.label), self.row_of(box)
        if row is None or not label:
            return False
        before = [i for i in range(len(self.words)) if self.row[i] == row and self.words[i].box[2] <= box[0] + 0.01 and self.text[i]]
        text, taken = "", []
        for i in reversed(before):
            if len(text) >= len(label):
                break
            text, taken = self.text[i] + text, [i, *taken]
        if taken and _alike(text, label) >= 0.85:
            first = self.words[taken[0]]
            more = [i for i in before if i < taken[0] and parse_number(_clean(self.words[i].text)) is None and first.box[0] - self.words[i].box[2] < (first.box[3] - first.box[1]) * 1.2]
            return not more  # "House rent" is another label than "rent"
        if before:
            return False  # something else stands in front of it
        column = [i for i, w in enumerate(self.words) if self.text[i] and w.box[0] < box[2] and w.box[2] > box[0] and self.row[i] != row]
        above, below = ([i for i in column if (self.row[i] < row) == up] for up in (True, False))
        if not above:
            return False
        near = max(self.row[i] for i in above)
        text = "".join(self.text[i] for i in range(len(self.words)) if self.row[i] == near)
        gap = box[1] - max(self.words[i].box[3] for i in above if self.row[i] == near)
        next_ = min((self.words[i].box[1] for i in below), default=1) - box[3]
        return _alike(text, label) >= 0.85 and gap < next_ * 0.7

    def lines(self) -> list[str]:
        """The page row by row."""
        found: dict[int, list[str]] = {}
        for row, word in zip(self.row, self.words):
            found.setdefault(row, []).append(word.text)
        return [" ".join(texts) for texts in found.values()]

    def sees(self, field: Field) -> bool:
        """Does OCR read this value anywhere on the page?"""
        return any(spot.match for spot in self._spots(field))

    def numbers_below(self, part: Box) -> int:
        """How many numbers stand in the same column further down."""
        row = self.row_of(part)
        return 0 if row is None else sum(c.number and c.left < part[2] and c.right > part[0] for cells in self.cells[row + 1:] for c in cells)

    def not_listed(self, parts: list[Box], total: Box, known: list[Box], closed: bool, unplaced: int, headed: bool = False) -> bool:
        """Is there a number in the column of this sum, or in its row, that is not one of its parts? known: the places of all
        other details; they were left out for a reason. closed: the first part is a total itself, so nothing above it counts.
        unplaced: so many parts have no certain place, so as many numbers may be theirs. headed: the parts are the rows of a table, so
        its headings stand directly above them, and a number that the tool is not sure of there is a part of a heading: "(रु.)"."""
        rows, end = [self.row_of(b) for b in parts], self.row_of(total)
        if None in rows or end is None or not rows:
            return True
        own = [*parts, total]

        def strange(cell: Cell, row: int) -> bool:
            high = [w.box for w, r in zip(self.words, self.row) if r == row and w.box[0] >= cell.left - 1e-6 and w.box[2] <= cell.right + 1e-6]
            return not any(shared(b, o) > 0.3 for b in high for o in own)

        def is_known(cell: Cell, row: int) -> bool:
            high = [w.box for w, r in zip(self.words, self.row) if r == row and w.box[0] >= cell.left - 1e-6 and w.box[2] <= cell.right + 1e-6]
            return any(shared(b, k) > 0.3 for b in high for k in known)

        if all(r == end for r in rows):  # a table on its side
            left, right = min(b[0] for b in parts), total[2]
            before = max((c.right for c in self.cells[end] if not c.number and c.right <= left + 0.01), default=0)
            return sum(c.number and before <= c.left < right and strange(c, end) for c in self.cells[end]) > unplaced
        left, right = min(b[0] for b in own), max(b[2] for b in own)

        def in_column(row: int) -> list[Cell]:
            return [c for c in self.cells[row] if c.left < right and c.right > left and (
                c.number or " ".join(words(c.text)) in ABSENT)]
        first, extra = min(rows), 0
        for row in range(first, end):
            extra += sum(strange(c, row) and not is_known(c, row) for c in in_column(row))
        for row in range(first - 1, -1, -1) if not closed else ():
            cells = in_column(row)
            if not cells or any(is_known(c, row) for c in cells):
                break  # the headings, or a listed detail: links.py decides whether that one belongs to the sum
            if headed and row == first - 1 and all(w.confidence < UNSURE for w, r in zip(self.words, self.row) if r == row and w.box[0] < right and w.box[2] > left):
                break
            extra += len(cells)
        return extra > unplaced

    # --- an area that shows one value and nothing else ---

    def alone(self, box: Box) -> Box | None:
        """The box with a little room around it, cut where the next words begin. None if something else reaches into it."""
        left, top, right, bottom = box
        area = [max(left - MARGINS[0], 0), max(top - MARGINS[1], 0), min(right + MARGINS[0], 1), min(bottom + MARGINS[1], 1)]
        room = (bottom - top) * OVERLAP
        for word in self.words:
            b = word.box
            if shared(b, box) > 0.5 or not (b[0] < area[2] and b[2] > area[0] and b[1] < area[3] and b[3] > area[1]):
                continue
            if b[3] <= top + room:
                area[1] = max(area[1], b[3] if b[3] <= top else (b[3] + top) / 2)
            elif b[1] >= bottom - room:
                area[3] = min(area[3], b[1] if b[1] >= bottom else (b[1] + bottom) / 2)
            elif b[2] <= left + room / 4:
                area[0] = max(area[0], b[2])
            elif b[0] >= right - room / 4:
                area[2] = min(area[2], b[0])
            else:
                return None
        return tuple(area)

    def pointed_at(self, point: tuple[float, float], field: Field) -> Place | None:
        """What stands where Patram pointed: the point is on the value or just before it. None if OCR sees nothing there."""
        x, y = point
        label = set(words(field.label))
        row = [i for i, w in enumerate(self.words) if w.box[1] - 0.002 <= y <= w.box[3] + 0.002 and self.text[i]
               and not w.text.endswith(":") and not (set(self.parts[i]) <= label and field.kind != "number")
               and (field.kind != "number" or parse_number(_clean(w.text)) is not None)]
        distance = {i: max(self.words[i].box[0] - x, x - self.words[i].box[2], 0) for i in row}
        if not row or min(distance.values()) > 0.06:
            return None
        start = end = min(row, key=distance.get)
        if field.kind == "number" and bool(MAXIMUM.search(self._heading(start, end + 1))) != is_maximum(field):
            return replace(self._place(_Spot(start, end + 1, 0, 0, False, False), certain=False), fits=False)
        if field.kind not in ("number", "id"):  # as many words as the value has, where they are most like it
            size, value = len(field.value.split()), squeeze(field.value)
            runs = [i for i in range(start - size + 1, start + 1) if i >= 0 and all(j in row for j in range(i, i + size))]
            if runs:
                start = max(runs, key=lambda i: _alike("".join(self.text[i:i + size]), value))
                end = start + size - 1
        found = self._place(_Spot(start, end + 1, 0, 0, False, False), certain=False)
        return replace(found, same=same_text(field, found.text)) if found.box else None

    # --- where could a value like this be? ---

    def _spots(self, field: Field) -> list[_Spot]:
        contexts, label = self._context(field), words(field.label)
        kind = field.kind
        if kind == "number" and parse_number(field.value) is None or kind == "date" and possible_dates(field.value) is None:
            kind = "text"
        # "Total Rs | 1023.75": the currency is a part of the label, so it is not a part of the value
        runs = {"number": lambda: self._numbers(not label or label[-1] not in CURRENCY), "date": self._dates}.get(kind, lambda: self._texts(field.value))()
        plain, value, spots = replace(field, kind=kind), squeeze(field.value), []
        for start, end in runs:
            text = _clean(" ".join(w.text for w in self.words[start:end]))
            read = "".join(self.text[start:end])
            if kind == "number" and bool(MAXIMUM.search(self._heading(start, end))) != is_maximum(field):
                continue  # the row or the column says "maximum" and the label does not, or the other way round
            # Comparing meanings is slow, so text that is clearly different is left out first.
            match = (kind in ("number", "date") or _alike(read, value) > 0.5) and same_text(plain, text)
            close = one_slip_apart(read, value)
            quote = max((self._quote_fit(start, end, *c) for c in contexts), default=0)
            named = self._table_label if kind in ("number", "date", "id") else self._label_before
            spot = _Spot(start, end, quote, named(start, end, label), match, close)
            if match or close or spot.quote or spot.label:
                spots.append(spot)
        return spots

    def _numbers(self, currency: bool = True):
        for i, word in enumerate(self.words):
            if parse_number(_clean(word.text)) is not None:
                yield i - (currency and i > 0 and self.text[i - 1] in CURRENCY and self.row[i - 1] == self.row[i]), i + 1

    def _dates(self):
        end = 0
        for i in range(len(self.words)):
            for j in range(min(i + 4, len(self.words)), i, -1):
                if i >= end and self._together(i, j) and possible_dates(
                        _clean(" ".join(w.text for w in self.words[i:j]))) is not None:
                    yield i, j
                    end = j

    def _texts(self, value: str):
        """From every word, the run whose length fits the value best."""
        size = len(squeeze(value))
        for i in range(len(self.words)):
            j = i + 1
            while j < len(self.words) and self.at[j] - self.at[i] < size:
                j += 1
            if j - 1 > i and size - (self.at[j - 1] - self.at[i]) < self.at[j] - self.at[i] - size:
                j -= 1
            if self.text[i] and abs(self.at[j] - self.at[i] - size) <= max(1, size // 4) and self._together(i, j):
                yield i, j

    def _together(self, start: int, end: int) -> bool:
        """In one row, or running on from the end of one row to the next."""
        return self.row[end - 1] - self.row[start] <= 1

    # --- does the quoted line or the label belong to this place? ---

    @staticmethod
    def _context(field: Field) -> list[tuple[str, str]]:
        """What the quoted line says before and after the value, for every time the value is in it."""
        quote, value = " ".join((field.quote or "").split()), " ".join((field.value or "").split())
        found = [(squeeze(quote[:m.start()])[-CONTEXT:], squeeze(quote[m.end():])[:CONTEXT])
                 for m in re.finditer(rf"(?<!\w){re.escape(value)}(?!\w)", quote, re.I)]
        return [c for c in found if any(c)]

    def _quote_fit(self, start: int, end: int, before: str, after: str) -> float:
        here = self.stream[max(self.at[start] - len(before), 0):self.at[start]], \
            self.stream[self.at[end]:self.at[end] + len(after)]
        fit = sum(_alike(a, b) * len(a) for a, b in zip((before, after), here)) / len(before + after)
        return fit if fit >= SAME_CONTEXT else 0.0

    def _heading(self, start: int, end: int) -> str:
        """Without the other cells of the row, but "Total (out of 300)" keeps its number."""
        cells = {i for i, w in enumerate(self.words) if parse_number(w.text) is not None}
        return " ".join(self._near(start, end, cells))

    def _near(self, start: int, end: int, without: frozenset[int] | set[int] = frozenset()) -> list[str]:
        """The words to the left in this row, and the nearest wording above."""
        near = [w for i in range(start) if self.row[i] == self.row[start] and i not in without for w in self.parts[i]]
        left, right = self.words[start].flat[0], self.words[end - 1].flat[2]
        above = [i for i in range(start) if self.row[i] < self.row[start] and any(map(str.isalpha, self.text[i]))
                 and self.words[i].flat[0] < right and self.words[i].flat[2] > left]
        return near + [w for i in above if self.row[i] == self.row[above[-1]] and i not in without for w in self.parts[i]]

    def _table_label(self, start: int, end: int, label: list[str]) -> float:
        """The share of the label that is in the heading of the row or the column."""
        near = self._near(start, end)
        share = sum(any(_same_word(a, b) for b in near) for a in label) / len(label) if label else 0
        return share if share >= SAME_LABEL else 0.0

    def _is_neighbour(self, spot: _Spot, field: Field) -> bool:
        """The text found there is another number of the quoted row, so the tool has missed this one: "Bag 1 0"."""
        value = squeeze(field.value)
        others = [squeeze(w) for w in (field.quote or "").split() if squeeze(w) != value]
        return "".join(self.text[spot.start:spot.end]) in others

    def _label_is_there(self, spot: _Spot, label: str) -> bool:
        """The words in front of the place, or above it, are the label and not a sentence that happens to hold it."""
        own, row = words(label), self.row[spot.start]
        near = [w for i in range(spot.start) if self.row[i] == row for w in self.parts[i] if not w.isdigit()]
        return not near or sum(any(_same_word(a, b) for a in own) for b in near) * 2 >= len(near)

    def _label_before(self, start: int, end: int, label: list[str]) -> float:
        name = "".join(label)
        return float(_alike(name, self.stream[max(self.at[start] - len(name), 0):self.at[start]]) >= SAME_WORD)


def _without(all_words: list[str], some: list[str]) -> list[str]:
    left = list(all_words)
    for w in some:
        if w in left:
            left.reverse()
            left.remove(w)
            left.reverse()
    return left


def latin_part(text: str) -> str:
    """The words in Latin letters. The OCR tool cannot read Hindi, so of "पूर्णांक / Max. marks" only "Max. marks" can be compared.
    A text in one script only is given back as it is, and one without any Latin letter as nothing."""
    parts = words(text)
    latin = [w for w in parts if any("a" <= c <= "z" for c in w)]
    other = [w for w in parts if any(c.isalpha() and ord(c) > 0x2FF for c in w)]
    return " ".join(latin) if other else " ".join(parts)


def _is_heading(seen: str | None, given: str) -> bool:
    """The same heading, letter by letter or almost. "Marks" is not "Full marks"."""
    plain = latin_part(given)
    if plain != " ".join(words(given)):  # in two languages, with a line between them; what the tool made of the Hindi part is nothing
        return bool(plain) and "/" in (seen or "") and _alike(squeeze((seen or "").split("/")[-1]), squeeze(plain)) >= 0.8
    return _alike(squeeze(seen), squeeze(given)) >= 0.8


def _names(seen: str | None, given: str) -> bool:
    """Most of the words that were given stand there. The row may begin with a number or a code of its own."""
    there, wanted = words(seen), words(latin_part(given))
    return bool(wanted) and sum(any(_same_word(a, b) for b in there) for a in wanted) >= len(wanted) * 0.7


def _same_row(row: list[Word], word: Word) -> bool:
    middle, height = (word.flat[1] + word.flat[3]) / 2, word.flat[3] - word.flat[1]
    last = row[0].flat
    return abs(middle - (last[1] + last[3]) / 2) < min(height, last[3] - last[1]) / 2


def _same_word(a: str, b: str) -> bool:
    return a == b or len(a) > 3 and (a.rstrip("s") == b.rstrip("s") or _alike(a, b) >= SAME_WORD)
