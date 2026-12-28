"""Finds the cell of a table that belongs to a detail, from the printed headings and row names that the OCR tool sees.

Patram gives a table row by row, so the order of its rows and columns is known. The tool sees the same table on the page. The two
are matched by what they have in common: the headings and the names of the rows, which can also be numbers ("1 | 10 | 5"). A name
that the tool could not read is filled in only between two certain neighbours, and only if both sides count the same rows there.
Nothing here looks at whether a value fits. The value in the cell can be handwritten, unreadable for the tool, or wrong."""
import re
import unicodedata
from dataclasses import dataclass

from .models import Box, Field
from .places import Layout, _clean, _is_heading, _names, _without, latin_part, shared, squeeze
from .tools import parse_number, words

MISSING_ROW = 1.7  # two rows this many times further apart than usual
SAME_ROW = 0.4     # a value may stand this far above or below the middle of its row, as a part of the distance between two rows


@dataclass(frozen=True)
class _Seen:
    """Some words of the page that stand together, in pixels as if the page were not tilted."""
    text: str
    left: float
    right: float
    middle: float
    words: tuple[int, ...]


@dataclass(frozen=True)
class CellOf:
    """The place of one detail in a table: its words there, as numbers in Layout.words. Empty: the tool sees nothing in the cell."""
    words: tuple[int, ...]
    column: tuple[float, float]  # where the heading of its column begins and ends, as fractions of the page
    at: tuple[int, int, int]     # which table, which row below its headings and which column, as the tool sees them


class Tables:
    """cells: for the key of a detail, its cell. Only details whose row and column are both certain are in it."""

    def __init__(self, layout: Layout, fields: tuple[Field, ...]):
        self.layout, self.cells = layout, {}
        self._rows = self._page_rows()
        for group in _groups(fields):
            self._place(group)

    def has_gap(self, keys: tuple[str, ...]) -> bool:
        """Is there a row between these cells of one column that belongs to no detail? Then a part of their sum was not listed."""
        cells = [self.cells[k] for k in keys if k in self.cells]
        if len(cells) < 2 or len({(c.at[0], c.at[2]) for c in cells}) != 1:
            return False
        known = {c.at[1] for c in self.cells.values() if c.at[0] == cells[0].at[0]}
        rows = [c.at[1] for c in cells]
        return any(row not in known for row in range(min(rows), max(rows)))

    def with_column(self, key: str, box: Box) -> Box:
        """The place, made as wide as its column. Handwriting stands a little to the left or the right, but it is one column."""
        cell = self.cells.get(key)
        return box if not cell or not self.shows(key, box) else (min(box[0], cell.column[0]), box[1], max(box[2], cell.column[1]), box[3])

    def is_whole(self, keys: tuple[str, ...]) -> bool:
        """Are these all the cells of one column, or of one row, from its first cell to the last of them? Then no number was left out
        between them. False also if it is not known."""
        cells = [self.cells.get(k) for k in keys]
        if None in cells or len({c.at for c in cells}) != len(cells) or len({c.at[0] for c in cells}) != 1:
            return False
        if len({c.at[2] for c in cells}) == 1:
            return sorted(c.at[1] for c in cells) == list(range(max(c.at[1] for c in cells) + 1))
        if len({c.at[1] for c in cells}) > 1:
            return False
        starts = {i: n for n, i in enumerate(c.words[0] for c in self._rows[cells[0].at[0]])}  # the first heading names the rows
        return sorted(starts[c.at[2]] for c in cells) == list(range(1, max(starts[c.at[2]] for c in cells) + 1))

    def shows(self, key: str, box: Box) -> bool:
        """Is this place in the cell of the detail?"""
        cell = self.cells.get(key)
        return bool(cell and cell.words) and any(shared(self.layout.words[i].box, box) > 0.5 for i in cell.words)

    # --- what the page shows ---

    def _page_rows(self) -> list[list[_Seen]]:
        found: list[list[_Seen]] = []
        layout = self.layout
        for number, cells in enumerate(layout.cells):
            own = [i for i in range(len(layout.words)) if layout.row[i] == number and layout.text[i]]
            row = []
            for cell in cells:
                inside = [i for i in own if layout.words[i].box[0] >= cell.left - 1e-9 and layout.words[i].box[2] <= cell.right + 1e-9]
                if inside:
                    row.append(self._seen(inside, cell.text))
            found.append(row)
        return found

    def _seen(self, own: list[int], text: str | None = None) -> _Seen:
        flats = [self.layout.words[i].flat for i in own]
        return _Seen(text or _clean(" ".join(self.layout.words[i].text for i in own)), min(f[0] for f in flats), max(f[2] for f in flats),
                     sum(f[1] + f[3] for f in flats) / 2 / len(flats), tuple(own))

    # --- one table ---

    def _place(self, group: "_Group") -> None:
        best: list[tuple[int, dict[str, CellOf]]] = []
        heads = {n: columns for n, row in enumerate(self._rows) if len(columns := align(group.tops, [c.text for c in row], rows=False)) >= min(2, len(group.tops))}
        for number, columns in heads.items():
            # The same headings further down begin another table
            end = next((n for n in heads if n > number and heads[n].keys() == columns.keys()), len(self._rows))
            found = self._below(group, number, end, {top: self._rows[number][at] for top, at in columns.items()})
            if found:
                best.append((len(found), found))
        best.sort(key=lambda b: -b[0])
        if best and (len(best) == 1 or best[0][0] > best[1][0]):  # two equally good places: nobody knows which table it is
            self.cells |= best[0][1]

    def _below(self, group: "_Group", head: int, end: int, columns: dict[int, _Seen]) -> dict[str, CellOf]:
        """columns: the headings that were found, by their number in group.tops."""
        first = min(c.left for c in columns.values())
        if 0 not in columns:  # the values may begin further to the left than the first heading that was read
            first = min([c.left for c in self._rows[head] if c.left < first][1:] or [first])
        names, numbers = [], []  # the names of the rows, and everything that stands in the columns
        for row in self._rows[head + 1:end]:
            before = [c for c in row if c.right <= first + 2 or (c.left + c.right) / 2 < first and not _overlaps(c, columns.values())]
            if before:
                names.append(self._seen([i for c in before for i in c.words]))
            numbers += [c for c in row if c not in before]
        if not names:
            return {}
        middles = [self._middle(self._rows[head]), *(n.middle for n in names)]
        steps = sorted(b - a for a, b in zip(middles, middles[1:]) if b - a > 1)
        step = steps[len(steps) // 2] if steps else 0
        # A row whose name the tool does not see at all still counts, or the rows below it would be counted wrongly.
        for c in numbers:
            if c.middle < names[-1].middle and all(abs(c.middle - n.middle) > step * SAME_ROW for n in names) and c.middle > middles[0]:
                names.append(_Seen("", c.left, c.right, c.middle, ()))
        names.sort(key=lambda n: n.middle)
        # A gap as high as two rows can hold a row that neither the tool nor Patram saw. Then the table is not known to be whole.
        for a, b in zip(names[:-1], names[1:]) if step else ():
            if b.middle - a.middle > step * MISSING_ROW:
                names.append(_Seen("", a.left, a.right, (a.middle + b.middle) / 2, ()))
        names.sort(key=lambda n: n.middle)
        rows = align(group.sides, [n.text for n in names], rows=True)
        if len(rows) * 2 < len(group.sides):
            return {}
        found: dict[str, CellOf] = {}
        for (side, top), key in group.keys.items():
            if side not in rows or top not in columns:
                continue
            at, heading = names[rows[side]], columns[top]
            near = min((abs(n.middle - at.middle) for n in names if n is not at), default=step)
            others = [c for t, c in columns.items() if t != top] + [c for c in self._rows[head] if c not in columns.values()]
            inside = [c for c in numbers if abs(c.middle - at.middle) < max(near, step * 0.5) * SAME_ROW and _is_below(c, heading, others)]
            boxes = [self.layout.words[i].box for i in heading.words]
            found[key] = CellOf(tuple(i for c in inside for i in c.words), (min(b[0] for b in boxes), max(b[2] for b in boxes)), (head, rows[side], heading.words[0]))
        return found

    @staticmethod
    def _middle(row: list[_Seen]) -> float:
        return sum(c.middle for c in row) / len(row)


def _is_below(cell: _Seen, heading: _Seen, others: list[_Seen]) -> bool:
    """In the column of this heading: below it, or beside it and much closer to it than to the next one. Writing often stands a little
    to the side of a short heading."""
    if _overlaps(cell, others):
        return False
    away = max(heading.left - cell.right, cell.left - heading.right, 0)
    next_ = min((max(o.left - cell.right, cell.left - o.right) for o in others), default=0)
    return away == 0 or away < (heading.right - heading.left) and away * 2 < next_


def _overlaps(cell: _Seen, others) -> bool:
    return any(cell.left < o.right and cell.right > o.left for o in others)


# --- what Patram gave ---

@dataclass
class _Group:
    """One table of the reply. sides: what stands in front of its rows; tops: what stands above its columns."""
    sides: list[str]
    tops: list[str]
    keys: dict[tuple[int, int], str]  # (side, top): the key of the detail


def item_of(field: Field) -> str:
    """The label without the name of the column: "Question 1, Marks" is about Question 1."""
    return " ".join(_without(words(field.label), words(field.column)))


def _groups(fields: tuple[Field, ...]) -> list[_Group]:
    runs: list[list[list[Field]]] = [[]]  # tables, each a list of rows
    last = None
    for field in fields:
        if not field.column or not field.label_sure:
            if last is not None and field.quote != last:
                runs.append([])
            continue
        if not runs[-1] or runs[-1][-1][-1].quote != field.quote:
            runs[-1].append([])
        runs[-1][-1].append(field)
        last = field.quote
    found = []
    for rows in runs:
        if len(rows) < 2:
            continue
        lying = sum(len({f.column for f in row}) == 1 and len({item_of(f) for f in row}) > 1 for row in rows)
        upright = sum(len({f.column for f in row}) > 1 for row in rows)
        sideways = lying > upright

        def name(f: Field, side: bool) -> str:
            return f.column if side == sideways else item_of(f)
        tops = list(dict.fromkeys(name(f, False) for row in rows for f in row))
        keys: dict[tuple[int, int], str] = {}
        for n, row in enumerate(rows):
            for f in row:
                at = n, tops.index(name(f, False))
                if name(f, True) == name(row[0], True):  # a remark such as "Total (Max. marks): 150" is in no column
                    keys[at] = "" if at in keys else f.key
        found.append(_Group([name(row[0], True) for row in rows], tops, {at: key for at, key in keys.items() if key}))
    return found


# --- matching the two ---

def alike_names(given: str, seen: str, group: list[str]) -> bool:
    """Is this the same name? A row can be named by its number alone: "1" for "Question 1", if all rows are called Question."""
    if not seen or not given:
        return False
    if parse_number(seen) is not None:
        own = words(given)
        heads = {" ".join(words(g)[:-1]) for g in group if words(g)[-1:] and words(g)[-1].isdigit()}
        return own == words(seen) or bool(own) and own[-1:] == words(seen) and len(heads) == 1
    return _is_heading(seen, given) or _names(seen, given) and _names(given, seen)


def _speaks_against(given: str, seen: str) -> bool:
    """The tool clearly reads another name there. What it makes of Hindi letters or of a bad scan says nothing."""
    letters = [c for c in squeeze(seen) if c.isalpha()]
    if len(letters) < 4 or not all(unicodedata.name(c, "").startswith("LATIN") for c in letters) or not latin_part(given):
        return False
    return not re.search(r"\d", seen) and not _names(seen, latin_part(given))


def align(names: list[str], seen: list[str], rows: bool) -> dict[int, int]:
    """For the number of a name, the number of what was seen. Both are in the order of the page. rows: the names stand below each
    other; the first one is directly below the headings, and other text may follow the last one. Otherwise they are the headings:
    something may stand before the first one, but nothing after the last."""
    pairs = [(i, j) for i, n in enumerate(names) for j, s in enumerate(seen) if alike_names(n, s, names)]
    sure = [(i, j) for i, j in pairs if sum(a == i for a, _ in pairs) == 1 and sum(b == j for _, b in pairs) == 1]
    if any(a < c and b >= d for a, b in sure for c, d in sure):
        return {}  # another order: this is not the same table
    if not sure:
        return {}
    anchors = sorted(sure)
    found = dict(anchors)
    ends = [(-1, -1), *anchors] if rows else [*anchors, (len(names), len(seen))]
    for (a, b), (c, d) in zip(ends, ends[1:]):
        if c - a == d - b and not any(_speaks_against(names[a + k], seen[b + k]) for k in range(1, c - a)):
            found |= {a + k: b + k for k in range(1, c - a)}
    return found
