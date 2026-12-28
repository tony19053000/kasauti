"""Works out which details of one reading belong together, from their labels, kinds, order and arithmetic.

Patram is not asked for this, because it does it badly (gpu/PROBE_REPORT.md). A link only says what to test. If it is not
certain that the details belong together, the link is not "sure", and a mismatch is then never called a problem.
"""
import re
from dataclasses import replace
from decimal import Decimal
from itertools import combinations, product

from .models import Box, Field, Relation
from .tools import (ABSENT, COUNTER, DEDUCTION, DISCOUNT, MAXIMUM, NAMED, NOT_AMOUNT, TAKEN_OFF, TOTAL, add_up, is_total, parse_number, possible_dates, without_mark,
                    same_value, similar_names, suits, tidy, words)


def _re(pattern: str) -> re.Pattern:
    """Whole words of a text made by words(). \\b would not do, because it does not work after a Hindi vowel sign."""
    return re.compile(rf"(?<!\S)(?:{pattern})(?!\S)")


# --- the three details that are compared with a typed results file ---

SHEET = _re(r"marks?|mark ?sheet|exam\w*|results?|scores?|answer|grades?|report (?:card|of performance)")
ROLL = _re(r"roll|admit card|hall ticket|seat (?:no|number)|candidate (?:no|number|id)|(?:exam\w*|enrol\w*|registration) (?:no|number)")
STUDENT = re.compile(r"^(?:(?:full )?name|(?:name of )?(?:the )?(?:student|candidate|pupil|examinee)(?: s)?(?: name)?)$")

# --- totals ---

QUANTITY = _re(r"readings?|used|units?|consum\w+|qty|quantity|rate|price per|per unit|days?|hours?|years?|percent\w*")
COUNTED = _re(r"total (?:items?|qty)(?: \d+)*|items(?: \d+)+|items?(?: total)?|qty|jumlah (?:item|barang)")  # "Item 1" can be an article  # how many, not how much
CASH, CHANGE = _re("cash|tunai|bayar|dibayar|tendered"), _re("changed?|returned|balance returned|kembali(?:an)?|uang kembali")
CARD = _re(r"cards?|debit|credit|edc|visa|mastercard|cc|gopay|ovo|e ?money|voucher|coupon")
_TAX = (r"tax|pb ?[1il]|ppn|pajak|gst|cgst|sgst|igst|vat|service|servis|rounding|pembulatan")
TAX = _re(_TAX)
CHARGE = _re(_TAX + r"|freight|delivery|packing|shipping|carriage|cartage|transport")
CARRIED = _re(r"previous|arrears|balance|brought|carried|opening|closing|round\w*|advance")  # often left out of a printed sum
MARK_WORDS = {"marks", "mark", "max", "maximum", "full", "awarded", "obtained", "scored", "score", "given", "secured", "out", "of", "the"}

# --- dates and repeated details. The label decides; the quoted line only if the label says nothing ---

BIRTH = _re("birth|born|dob")
GRADUATION = _re(r"graduat\w*|complet\w+|finished|passing|passed|conferred|qualified")
HIGHER = _re(r"degree|bachelor\w*|masters?|diploma|doctor\w*|graduat\w*|ph ?d|[bm] ?(?:a|sc|com|tech|ed)")  # study after school
COURSE_START = _re(r"admi(?:ssion|tted)|enrol\w*|joined|began|commenc\w+|course start\w*")
START, END = _re(r"from|starts?|starting|begins?|began|commenc\w+|effective"), _re(r"to|until|till|ends?|ending|expir\w+|finished by|up to")
VALID = _re(r"valid (?:until|till|upto|up to|to)|validity|expir\w+|expires|date of expiry|valid up to|मान्य तिथि")
DUE = _re(r"due|pay before|pay by|day to pay|last date (?:of payment|to pay)")
REPLY = _re(r"reply|replies|confirm\w*|respon\w+|rsvp|deadline|last (?:date|day) (?:to|for)|hear from you|let us know|tell us")
# The last day for handing in a form, an application or a claim
HAND_IN = _re(r"reach (?:us|the \w+|our \w+)(?: by)?|hand in|submi\w+|forms? clos\w+|apply (?:by|before)|closing date|applications? clos\w+|send (?:it|them|the \w+) by")
LATE = re.compile(r"(?=.*\b(?:late|delay\w*|overdue)\b)(?=.*\b(?:fees?|fines?|charge[sd]?|pay|payment|penalty)\b)")  # in any order
PER = _re(r"per|each|every|after|first|second|additional|further|day|week|month|max\w*|from")  # "Late fee per day" is another amount
EVENT = _re(r"event|held|workshop|meeting|function|course on|week on|(?:workshop|course|week|event) date")
WRITTEN = re.compile(r"^(?:date|dated)$|\b(?:letter date|date of (?:the )?letter|letter dated|(?:bill|invoice) date|bill made on|made on)\b")
JOINED, PAID = _re("joined|joining|with us since"), _re("paid on|credited on|payment date|date of payment")
SIGNED, ISSUED = _re("made on|signed on|agreement date|date of agreement"), _re("issued?")

ORDER = (  # earlier, later, is it certain that this order is needed?
    (START, END, True), (COURSE_START, GRADUATION, True), (GRADUATION, ISSUED, True), (JOINED, PAID, True),
    (WRITTEN, DUE, True), (WRITTEN, REPLY, True), (REPLY, EVENT, True), (ISSUED, VALID, True), (SIGNED, START, False))
SAME = {  # wording that means one detail, by kind
    "date": (DUE, REPLY, HAND_IN),
    "number": (_re(r"(?<!sub )total|payable|to pay|to be paid|amount due|agreed price|contract (?:price|value)|whole job"),
               _re(r"fee|amount to pay|fee to bring"), _re("rent"), LATE),
    "id": (_re(r"account|consumer|customer"), _re("certificate|register|serial"), _re("ref|reference")),
    "text": (_re("notice(?: period)?"),),
}
PERSON = _re(r"name|handed to|student|candidate|pupil|holder|awarded to|certif\w+|employee|staff|member|paid to|register|acknowledged|customer|consumer|sold to")
RECEIVED = _re(r"received by|receiver|received")  # on a pay slip that is the employee; on a receipt it is the cashier
ADDRESSEE = re.compile(r"^to$|\b(?:recipient|addressee|dear|greeting|salutation|addressed)\b")
AMOUNT_LIKE = re.compile(r"\s*(?:@|[x×])?\s*(?:₹|rs\.?|rp\.?|idr)?\s*[\d.,]*\d[\d.,]*\s*(?:[x×]|pcs?|nos?|%)?\s*", re.I)  # 1X, @11000, 2 pcs
QUALIFIED = _re(r"after|late|previous|arrears|advance|balance|deposit|before (?:tax|discount)|max\w*|full marks|in words|father\w*|mother\w*|guardian\w*")
REPEATED = {"again", "repeated", "second", "slip", "copy", "counterfoil", "stated", "signed", "signature", "recorded", "agreed", "as", "here", "the",
            "monthly", "by", "for", "in", "on", "of", "name"}


def name_keys(type_: str, fields: list[Field], sure: bool = True) -> tuple[Field, ...]:
    """Gives every detail a key made from its label. The student, the roll number and the total get fixed keys.
    sure: False if a table was not understood, so that nobody can say which number is the total."""
    says = [" ".join(words(f.label)) for f in fields]
    special = {}
    rolls = [i for i, s in enumerate(says) if ROLL.search(s)]
    rolls = [i for i in rolls if "roll" in says[i]] or rolls
    if _one(fields, rolls):
        special[rolls[0]] = "roll_number"
    sheet = bool(special) or SHEET.search(" ".join(words(type_)))
    names = [i for i, s in enumerate(says) if STUDENT.match(s) and fields[i].kind in ("name", "text")]
    if sheet and names:
        special[names[0]] = "name"  # a second mention with another spelling is compared with this one
    totals = [i for i, f in enumerate(fields) if f.label_sure and f.kind == "number" and TOTAL.search(says[i]) and not MAXIMUM.search(says[i])]
    # If the maximum of the total is listed too, the other total is certainly the mark, however badly the table was understood.
    apart = any(TOTAL.search(says[i]) and MAXIMUM.search(says[i]) and f.label_sure for i, f in enumerate(fields))
    if sheet and (sure or apart) and _one(fields, totals):
        special[totals[0]] = "total_marks"
    named, taken = [], set(special.values())
    for i, field in enumerate(fields):
        base = "_".join(words(field.label))[:60] or "detail"
        key, number = special.get(i, base), 1
        while i not in special and key in taken:
            number += 1
            key = f"{base}_{number}"
        taken.add(key)
        named.append(replace(field, key=key, kind="id" if key == "roll_number" else field.kind))
    return tuple(named)


def _one(fields: list[Field], places: list[int]) -> bool:
    """One detail, or several mentions with the same value."""
    return len({" ".join(words(fields[i].value)) for i in places}) == 1


def find_links(type_: str, fields: tuple[Field, ...], places: dict[str, Box] | None = None,
               notes: tuple[str, ...] = ()) -> tuple[Relation, ...]:
    """notes: lines that gave no detail; "Bachelor of Commerce" says that this is about study after school.
    places: where the details stand, as far as that is certain. It only helps to tell apart tables side by side."""
    # A total such as "64+" still takes part in its sum. It can only show that the sum does not fit, never confirm it (tools._check_sum).
    known = [replace(f, value=clear) if f.kind == "number" and (clear := without_mark(f.value)) else f for f in fields if f.value and f.label_sure]
    says = {f.key: " ".join(words(f.label)) for f in known}
    around = {f.key: _around(f) for f in known}
    sums = _sums(known, says, places or {})
    # A row whose number could not be read, or a bare number without a label, may be a part of the sum. Then the sum is not
    # complete, whether it fits or not. A line with words and a digit, such as "Term 2", is no part and changes nothing.
    place = {f.key: i for i, f in enumerate(fields)}
    gaps = [i for i, f in enumerate(fields) if _may_be_a_part(f)]
    rows = {f.key: f.quote for f in fields}
    whole = [link for link in sums if not any(
        min(map(place.get, link.keys)) - 2 < i < max(map(place.get, link.keys))
        and (not fields[i].value or not fields[i].label_sure or fields[i].quote not in map(rows.get, link.keys)) for i in gaps)]
    sums = [link if link in whole else replace(link, complete=False) for link in sums]
    sums += _untested_totals(fields, says, sums, places or {})
    links = [*sums, *_maximums(type_, known, says, whole), *_dates(" ".join([type_, *notes]), known, says, around), *_repeated(type_, known, says, around)]
    by_key = {f.key: f for f in fields}
    certain = {(link.type, link.keys) for link in links if link.sure}
    links = [link for link in dict.fromkeys(links) if link.sure or (link.type, link.keys) not in certain]
    # A sum that does not suit its fields is not dropped: the investigator then says that the total was not tested.
    return tuple(link for link in links if link.type == "sum" or suits(link, by_key, links))


def _around(field: Field) -> str:
    """The quoted line up to the value: in a sentence, that is where it says what the value is."""
    quote, value = " ".join((field.quote or "").split()), " ".join(field.value.split())
    before = quote.casefold().split(value.casefold())[0] if value.casefold() in quote.casefold() else ""
    return " ".join(words(before)[-8:])


# --- sums ---



def _row(field: Field) -> tuple[list[str], int | None]:
    """The numbers in the quoted line, and which one is the value, counted from the right."""
    numbers = [t for t in (w.strip(" .,;:()|") for w in (field.quote or "").split()) if parse_number(t) is not None]
    same = [i for i, n in enumerate(numbers) if same_value("number", n, field.value)]
    return numbers, len(numbers) - 1 - same[-1] if same else None


def _places_in_rows(fields: list[Field]) -> dict[str, int | None]:
    """The same for several details of one row, counted from the right. Equal numbers in it, as in "Science 17 0 17", are two places."""
    found: dict[str, int | None] = {}
    quote, used = None, -1
    for f in reversed(fields):
        numbers, place = _row(f)
        if f.quote != quote:
            quote, used = f.quote, -1
        if place is not None and place <= used:
            place = next((len(numbers) - 1 - i for i in range(len(numbers) - 2 - used, -1, -1) if same_value("number", numbers[i], f.value)), place)
        found[f.key], used = place, used if place is None else place
    return found


def _column(field: Field) -> str:
    """The part of a label such as "Door hinge, Amount" that names the column."""
    parts = re.split(r"\s*[,(|–-]\s*", field.label)
    return " ".join(words(parts[-1])) if len(parts) > 1 else ""


def _may_be_a_part(field: Field) -> bool:
    if field.label_sure:
        return not field.value or field.kind == "number" and parse_number(field.value) is None \
            or field.kind == "text" and _spoiled_number(field)
    return bool(field.value) and parse_number(field.value) is not None


def _untested_totals(fields: tuple[Field, ...], says: dict[str, str], sums: list[Relation], places: dict[str, Box]) -> list[Relation]:
    """Every total with numbers above it must be tested. If no sum was found for one, this says so, and the total is then
    never accepted (see tools.check_relation)."""
    tested = {link.keys[-1] for link in sums} | {link.keys[0] for link in sums if NET.search(says[link.keys[0]])}
    listed = [f for f in fields if f.value]
    amounts = [f for f in listed if f.key in says and f.kind == "number" and parse_number(f.value) is not None
               and not _may_be_no_amount(f, says[f.key])]
    found: list[Relation] = []

    def maximum(f: Field) -> bool:
        return bool(MAXIMUM.search(says.get(f.key, "")))

    def total(f: Field) -> bool:  # "Total discount" may be a discount or what is left after it. A discount has a total below it
        return f.key in says and (f.kind == "number" or f.kind == "id" and _spoiled_number(f)) and (is_total(says[f.key]) or f in amounts[-1:] and bool(TOTAL.search(says[f.key])))

    for n, f in enumerate(listed):
        if not total(f) or f.key in tested:
            continue
        above = [o for o in listed[:n] if o in amounts and maximum(o) == maximum(f)] if f in amounts else []
        # A total directly below another one is a second mention if it says the same. Otherwise it does not fit.
        if any(is_total(says[o.key]) and same_value("number", o.value, f.value) for o in above):
            continue
        last = max((i for i, o in enumerate(above) if is_total(says[o.key])), default=0)
        near: list[Field] = []  # rows directly above it that hold a number, whatever their labels say
        for o in reversed(listed[:n]):
            if o in amounts and is_total(says[o.key]) or not (o.kind == "number" or _spoiled_number(o)) or o.key in says and _in_text(o):
                break
            if (o.quote != f.quote or NAMED.search(says.get(o.key, ""))) and _one_column(o, f, places):
                near.append(o)
        if len({o.quote for o in near}) < 2 and not any(NAMED.search(says.get(o.key, "")) for o in near):
            near = []  # one number above a total, such as the class or the quantity, is no list
        rows = [o for o in listed[:n] if o in above[last:] or o in near]  # "Total days" adds up only what stands directly above it
        if not rows:
            continue
        fits = len(rows) > 1 and all(o in amounts or o.kind == "number" and NAMED.search(says.get(o.key, "")) and maximum(o) == maximum(f)
                                     and parse_number(o.value) is not None for o in rows) \
            and not any(is_total(says[o.key]) for o in rows) and _adds_up(rows, f)
        found.append(Relation("sum", tuple(o.key for o in (*rows, f)), fits, complete=fits))
    return found


def _spoiled_number(field: Field) -> bool:
    """A row whose number is missing or unclear, such as "Maths | AB" or "Tea | 4o"."""
    value = "".join(words(field.value))
    return value in ABSENT or len(value) < 8 and any(map(str.isdigit, value))


def _in_sentence(field: Field) -> bool:
    """An amount in running text is not a row of a table."""
    return sum(w not in words(field.label) and not any(map(str.isdigit, w)) for w in words(field.quote)) > 3


FRESH = _re(r"sub ?totals?|sub|section \w+ total|total of \w+")             # closes only its own part
WHOLE = _re(r"grand|overall|aggregate|in all|whole|final|payable|to pay|to be paid|pay now|amount due|invoice total")  # covers everything
NET = _re(r"net (?:pay|salary)|take home(?: pay)?|in hand")                   # what is left after deductions


def _sums(known: list[Field], says: dict[str, str], places: dict[str, Box]) -> list[Relation]:
    """Which amounts belong to a total is decided by where they stand and by their labels. It is never decided by trying
    which of them add up: 40 + 50 = 90 must not hide that 30 + 40 + 50 is not 90."""
    found: list[Relation] = []
    other_ways: dict[str, list[list[Field]]] = {}  # for a total: other groups of amounts that it could be the sum of
    other_columns: dict[str, list[list[Field]]] = {}  # the same for a total below several columns
    by_key = {f.key: f for f in known}
    paid = [f for f in known if f.kind == "number" and _paid(says[f.key])]
    amounts = [f for f in known if f.kind == "number" and parse_number(f.value) is not None and not _may_be_no_amount(f, says[f.key])]
    for maximum in (False, True):
        column = [f for f in amounts if bool(MAXIMUM.search(says[f.key])) == maximum]
        for part in _columns_with_totals(column, says):
            found += _sums_down(part, known, says, other_ways)
            column = [f for f in column if f not in part]
        for quote in dict.fromkeys(f.quote for f in column if is_total(says[f.key])):
            row = [f for f in column if f.quote == quote]
            if len(row) > 2:  # a table on its side: the total ends its own row
                sound = is_total(says[row[-1].key]) and not any(is_total(says[f.key]) for f in row[:-1])
                found.append(Relation("sum", tuple(f.key for f in row), complete=sound))
                column = [f for f in column if f.quote != quote]
        for group in _with_lone_totals(_standing_together(column, places), says, other_columns):
            own = says | {f.key: f"{says[f.key]} subtotal" for f in _hidden_subtotals(group, says)}
            before, table = _table_start(group)
            for part in (before, table):
                for link in _sums_down(part, known, own, other_ways):
                    if part is table and before:  # what stands above the headings of the table is perhaps meant too
                        other_ways.setdefault(link.keys[-1], []).append([*before, *(f for f in table if f.key in link.keys[:-1])])
                        link = replace(link, sure=link.sure and not _could_fit(other_ways[link.keys[-1]][-1:], by_key[link.keys[-1]], says))
                    found.append(link)
    # On a receipt from a till, the tax can be inside the prices, and charges can be left out of what was read. A sum that
    # fits still counts, but one that does not is no proof of a mistake.
    special = _special_sums(known, says)
    # Meter readings that fit together (start + used = end) are proven to be something else than parts of the bill.
    proven = {k for link in special if _fits(link, known) for k in link.keys}
    rest = [f for f in known if f.key not in proven or f in amounts]
    found = [_with_every_row(link, rest, says, places) for link in found]
    if paid:
        found = [replace(link, sure=False) for link in found]
    found = [replace(link, sure=False) if link.sure and _fits_without_tax([by_key[k] for k in link.keys], says) else link for link in found]
    if not paid:
        found = [_no_way_fits(link, by_key, other_ways, says) for link in found]
    found = [replace(link, sure=False) if link.sure and not _fits(link, known) and _could_fit(other_columns.get(link.keys[-1], []), by_key[link.keys[-1]], says)
             else link for link in found]  # it fits another column, so nobody knows whose total it is
    return found + _payment(known, amounts, paid, says) + special


CONTEXT = _re(r"(?:कक्षा|वर्ग|वर्ष|सत्र|पृष्ठ|term|sem(?:ester)?|class|grade|year|room|hall|floor|block|batch|session|shift|group|division|section|standard|std|centre|seat|week|sheet"
              r"|form|date|day|month|paper|unit|table|token|ward|bed|gate|counter)(?: (?:no|number))?")  # "Class | 10" at the head of a page


def _may_be_no_amount(field: Field, says: str) -> bool:
    """A number that is perhaps no part of a sum, because of its label or because it stands in a sentence. Words prove nothing:
    such a row may never disappear from a sum without a word. See _with_every_row."""
    if field.kind == "id":
        return _spoiled_number(field)
    return bool(field.kind == "number" and (
        _paid(says) or COUNTED.fullmatch(says) or CONTEXT.fullmatch(says) or NOT_AMOUNT.search(says) or COUNTER.search(says)
        or QUANTITY.search(says) or _in_text(field)))


def _in_text(field: Field) -> bool:
    """In a sentence, and not in its own cell of a table."""
    cells = [" ".join(words(c)) for c in (field.quote or "").split("|")]
    return _in_sentence(field) and not (len(cells) > 1 and " ".join(words(field.value)) in cells)


def _one_column(a: Field, b: Field, places: dict[str, Box]) -> bool:
    """False only if both places are known and one does not stand above the other."""
    one, two = places.get(a.key), places.get(b.key)
    return not one or not two or one[0] < two[2] + 0.02 and two[0] < one[2] + 0.02


def _rows_not_in(link: Relation, known: list[Field], says: dict[str, str], places: dict[str, Box]) -> tuple[list[Field], bool]:
    """The numbers that stand among the parts of a sum, or directly above them, and are not in it. Also: is it certain that
    these rows belong to the list?"""
    order = {f.key: i for i, f in enumerate(known)}
    items = [known[order[k]] for k in link.keys]
    first, last = min(order[k] for k in link.keys), max(order[k] for k in link.keys)
    quotes, top = {f.quote for f in items}, bool(MAXIMUM.search(says[link.keys[-1]]))
    on_its_side = len(quotes) == 1

    def left_out(f: Field) -> bool:
        if f in items or not on_its_side and f.quote in quotes or not all(_one_column(f, o, places) for o in items[-1:]):
            return False
        if f.kind == "number" and bool(MAXIMUM.search(says[f.key])) != top:  # the maximum for one of these marks is no part
            if f.column and len(_row(f)[0]) > 1:
                return False  # "Max. marks 40 10 50" is a row or a column of maximums in the same table
            return not any(_subject(says[f.key]) == _subject(says[o.key]) for o in items)
        return _may_be_no_amount(f, says[f.key])

    inside = [f for f in known[first:last] if left_out(f)]
    above: list[Field] = []
    if not is_total(says[known[first].key]):
        heights = sorted(places[f.key][1] for f in items if f.key in places)
        steps = sorted(b - a for a, b in zip(heights, heights[1:]))
        below = known[first]
        for f in reversed(known[:first]):
            if below.column and not f.column:
                break  # above the headings of the table
            if not on_its_side and f.quote == below.quote:
                continue
            near = not steps or f.key not in places or below.key not in places \
                or places[below.key][1] - places[f.key][1] < steps[len(steps) // 2] * 1.6
            if not left_out(f) or not near or _in_text(f):  # a sentence above a table is no row of it
                break
            above.insert(0, f)
            below = f
    return above + inside, all(NAMED.search(says[f.key]) for f in above)


def _with_every_row(link: Relation, known: list[Field], says: dict[str, str], places: dict[str, Box]) -> Relation:
    """No word removes a row from a sum. If the sum fits with every row, they all are its parts. Otherwise nobody can say
    whether it is complete, so its total is not accepted."""
    rows, certain = _rows_not_in(link, known, says, places)
    if not rows:
        return link
    *parts, total = link.keys
    group = [f for f in known if f in rows or f.key in parts]
    end = next(f for f in known if f.key == total)
    if link.complete and certain and known.index(end) > known.index(group[-1]) \
            and all(f.kind == "number" and parse_number(f.value) is not None and not _in_text(f) for f in group) and _adds_up(group, end):
        return replace(link, keys=tuple(f.key for f in (*group, end)))
    return replace(link, complete=False)


def _with_lone_totals(groups: list[list[Field]], says: dict[str, str], other_columns: dict[str, list[list[Field]]]) -> list[list[Field]]:
    """A total can stand apart below a table with several columns: "Written 18, Project 4, Both 22", then "Grand total: 78" on a line
    of its own. It then belongs to the last column, as people write it. If it fits another column, nobody knows."""
    lone = [g[0] for g in groups if len(g) == 1 and is_total(says[g[0].key]) and not g[0].column]
    table = [g for g in groups if len(g) > 1 and all(f.column and len(_row(f)[0]) > 1 for f in g)]
    rows = {tuple(f.quote for f in g) for g in table}
    if len(lone) != 1 or len(table) < 2 or len(rows) != 1 or len(table) + 1 != len(groups):
        return groups
    places = [_places_in_rows([f for g in table for f in g if f.quote == quote]) for quote in next(iter(rows))]
    last = next((g for g in table if all(p.get(f.key) == 0 for f, p in zip(g, places))), None)
    if last is None:
        return groups
    other_columns[lone[0].key] = [g for g in table if g is not last]
    return [*(g for g in table if g is not last), [*last, lone[0]]]


def _table_start(column: list[Field]) -> tuple[list[Field], list[Field]]:
    """What stands above the headings of a table, such as the receipt number and the class, is not in the table. Patram gave the
    details in the order of the page, and only the rows of a table have a heading above them."""
    first = next((i for i, f in enumerate(column) if f.column), 0)
    return column[:first], column[first:]


def _columns_with_totals(column: list[Field], says: dict[str, str]) -> list[list[Field]]:
    """"English 17 0 17", "Science 20 5 25", "Total 37 5 42": every column has its own total."""
    for quote in dict.fromkeys(f.quote for f in column if f.column and is_total(says[f.key])):
        row = [f for f in column if f.quote == quote]
        names = [f.column for f in row]
        if len(row) > 1 and len(set(names)) == len(row) and all(f.column and is_total(says[f.key]) for f in row):
            end = column.index(row[-1]) + 1
            parts = [[f for f in column[:end] if f.column == name] for name in names]
            if all(len(p) == len(parts[0]) > 2 for p in parts):
                return parts
    return []


def _hidden_subtotals(column: list[Field], says: dict[str, str]) -> list[Field]:
    """A line such as "Value of goods 1,075.00" below a table: its label does not say that it is a total. It is one if it has only
    one number, directly below rows with several, and either the rows above or the total below agree that it is."""
    rows, found = [], []
    for n, f in enumerate(column):
        if is_total(says[f.key]):
            break
        if f.column and len(_row(f)[0]) > 1:
            rows.append(f)
            continue
        if len(rows) > 1 and not f.column and len(_row(f)[0]) == 1 and not CHARGE.search(says[f.key]) and not DEDUCTION.search(says[f.key]):
            end = next((i for i in range(n + 1, len(column)) if is_total(says[column[i].key])), None)
            if end and (_adds_up(rows, f) or end > n + 1 and _adds_up(column[n:end], column[end])):
                found.append(f)
        break
    return found


def _could_fit(groups: list[list[Field]], total: Field, says: dict[str, str]) -> bool:
    """Does the total fit one of these groups, if amounts that are often left out or included otherwise are added, taken off or left
    out? Also a total rounded to whole rupees fits."""
    end = parse_number(total.value)
    for group in groups:
        free = [f for f in group if CARRIED.search(says[f.key]) or TAX.search(says[f.key]) or DEDUCTION.search(says[f.key])]
        if len(free) > 5:
            return True
        fixed = sum((parse_number(f.value) for f in group if f not in free), Decimal(0))
        for signs in product((1, 0, -1), repeat=len(free)):
            whole = fixed + sum(s * parse_number(f.value) for s, f in zip(signs, free))
            if whole == end or end == int(end) and whole != int(whole) and abs(whole - end) < 1:
                return True
    return False


def _no_way_fits(link: Relation, by_key: dict[str, Field], other_ways: dict[str, list[list[Field]]], says: dict[str, str]) -> Relation:
    """It is not certain which amounts belong to this total. But if it fits none of the possible groups, the page contradicts
    itself in any case, and that is certain."""
    if link.sure or not link.complete or link.keys[-1] not in other_ways:
        return link
    *parts, total = (by_key[k] for k in link.keys)
    return link if _could_fit([parts, *other_ways[total.key]], total, says) else replace(link, sure=True)


def _standing_together(column: list[Field], places: dict[str, Box]) -> list[list[Field]]:
    """The amounts below each other on the page. Two tables that stand side by side are read row by row, so their amounts
    come mixed; where they stand takes them apart. If one place is unknown, all stay together."""
    if any(f.key not in places for f in column):
        return [column]
    groups: list[list[Field]] = []
    for f in column:
        left, _, right, _ = places[f.key]
        near = next((g for g in groups if any(places[o.key][0] < right + 0.02 and left < places[o.key][2] + 0.02 for o in g)), None)
        if near is None:
            groups.append([f])
        else:
            near.append(f)
    return groups


def _sums_down(column: list[Field], known: list[Field], says: dict[str, str], other_ways: dict[str, list[list[Field]]]) -> list[Relation]:
    """Goes down one column. open_ holds what no total has covered yet, and since holds the amounts after the last total.
    other_ways is filled with the other groups that a total could belong to."""
    found: list[Relation] = []
    open_: list[Field] = []
    since: list[Field] = []
    for n, f in enumerate(column):
        if not is_total(says[f.key]):
            open_.append(f)
            since.append(f)
            continue
        totals, own = [o for o in open_ if is_total(says[o.key])], since
        since, group, sure, complete = [], [], True, True
        if NET.search(says[f.key]):
            gross = totals[-1:] if own and len(totals) == 1 else []
            if gross:  # gross pay, then the deductions, then what is left: net pay + deductions = gross pay
                found.append(Relation("sum", (f.key, *(o.key for o in own), gross[0].key), False))
        elif not totals or FRESH.search(says[f.key]) or TAKEN_OFF.search(says[f.key]):
            group = own
        elif not own:
            group = totals if len(totals) > 1 and not any(TAKEN_OFF.search(says[t.key]) for t in totals) else []
        else:  # everything that is not covered yet. Whether this total starts afresh is only certain if its label says so
            group = open_
            sure = bool(WHOLE.search(says[f.key])) or all(CHARGE.search(says[o.key]) or DEDUCTION.search(says[o.key]) for o in own)
        after = column[n + 1] if n + 1 < len(column) and is_total(says[column[n + 1].key]) else None
        if after and len(own) > 3 and not _adds_up(own, f) and not same_value("number", f.value, after.value) and not totals:
            # Two totals below two tables side by side, and OCR does not show where the amounts stand. The rows then come
            # alternately from the left and the right. Every amount belongs to one of the two, so nothing is left out.
            sides = [Relation("sum", tuple(o.key for o in (*parts, end)), False) for parts, end in ((own[::2], f), (own[1::2], after))]
            if all(_fits(side, known) for side in sides):
                return [*found, *sides]
            complete = False
        if len(group) > 1:
            picked = _one_from_each_row(f, group)
            sure = sure and not any(CARRIED.search(says[o.key]) for o in group)
            other_ways[f.key] = [g for g in (own, open_, [o for o in open_ if o not in totals], totals, [*totals[-1:], *own]) if g and g != group]
            found.append(Relation("sum", tuple(o.key for o in (*(picked or group), f)), sure, 
                                  complete=complete and picked is not None and len(picked) > 1))  # one maximum for all subjects is no sum
        open_ = [o for o in open_ if o not in group and (group or o not in own or not NET.search(says[f.key]))] + [f]
    if found and any(not CHARGE.search(says[f.key]) for f in since):  # more amounts below the last total: what are they?
        found[-1] = replace(found[-1], complete=False)
    return found


def _one_from_each_row(total: Field, fields: list[Field]) -> list[Field] | None:
    """The amounts in the column of the total: exactly one from every row, or None if a row would be left out."""
    rows: list[list[tuple[Field, int | None]]] = []
    places = _places_in_rows(fields)
    for f in fields:
        place = places[f.key]
        if rows and rows[-1][0][0].quote == f.quote and None not in (place, rows[-1][-1][1]) and place < rows[-1][-1][1]:
            rows[-1].append((f, place))
        else:
            rows.append([(f, place)])
    if all(len(row) == 1 for row in rows):
        return list(fields)
    name, place = _column(total), _row(total)[1]
    for wanted in (lambda f, p: name and _column(f) == name, lambda f, p: place is not None and p == place):
        picked = [[f for f, p in row if wanted(f, p)] for row in rows]
        if all(len(p) == 1 for p in picked):
            return [p[0] for p in picked]
    return None


def _fits(link: Relation, known: list[Field]) -> bool:
    *parts, total = ([f for f in known if f.key == k][0] for k in link.keys)
    return _adds_up(parts, total)


def _paid(says: str) -> bool:
    """What the customer gave or got back, not what was bought."""
    return bool(CHANGE.search(says) or (CASH.search(says) or CARD.search(says)) and not TOTAL.search(says))


def _fits_without_tax(items: list[Field], says: dict[str, str]) -> bool:
    """The parts do not add up, but they do without the tax: then it is probably included in the prices."""
    *parts, total = items
    rest = [f for f in parts if not TAX.search(says[f.key])]
    return rest != parts and bool(rest) and not _adds_up(parts, total) and _adds_up(rest, total)


def _payment(known: list[Field], amounts: list[Field], paid: list[Field], says: dict[str, str]) -> list[Relation]:
    """Total + change = cash. The total is the last one before the cash, whether it fits or not."""
    cash = [f for f in paid if CASH.search(says[f.key]) and not CHANGE.search(says[f.key])]
    change = [f for f in paid if CHANGE.search(says[f.key])]
    if len(cash) != 1 or len(change) != 1:
        return []
    totals = [f for f in known[:known.index(cash[0])] if f in amounts and TOTAL.search(says[f.key]) and not DISCOUNT.search(says[f.key])]
    if not totals:
        return []
    # Nothing between the total and the cash, and the change directly after it: then these three belong together and nothing is missing.
    at = [known.index(f) for f in (totals[-1], cash[0], change[0])]
    closed = at[1] == at[0] + 1 and at[2] == at[1] + 1 and len([f for f in paid if f not in (cash[0], change[0])]) == 0
    return [Relation("sum", (totals[-1].key, change[0].key, cash[0].key), closed, closed=closed)]


def _adds_up(parts: list[Field], total: Field) -> bool:
    items = [*parts, total]
    return add_up(items, [parse_number(f.value) for f in parts])[0] == parse_number(total.value)


def _special_sums(known: list[Field], says: dict[str, str]) -> list[Relation]:
    """Take-home pay + deductions = earnings, and first reading + used = last reading."""
    def single(pattern: str) -> Field | None:
        fits = [f for f in known if f.kind == "number" and re.search(pattern, says[f.key]) and not MAXIMUM.search(says[f.key])]
        return fits[0] if len(fits) == 1 else None

    found = []
    for patterns in ((r"\bnet (?:pay|salary)|take home", r"total (?:deduct|recover)|taken off|^deductions$", r"\bgross|total earnings|earned in all"),
                     (r"reading at start|(?:previous|opening|start) reading", r"\bused|consumed|consumption units",
                      r"reading at end|(?:present|current|closing|end) reading")):
        items = [single(p) for p in patterns]
        if all(items) and all(parse_number(f.value) is not None for f in items):
            found.append(Relation("sum", tuple(f.key for f in items)))
    return found


# --- maximums ---

def _subject(says: str) -> frozenset[str]:
    return frozenset(says.split()) - MARK_WORDS


def _maximums(type_: str, known: list[Field], says: dict[str, str], sums: list[Relation]) -> list[Relation]:
    numbers = [f for f in known if f.kind == "number"]
    tops = [f for f in numbers if MAXIMUM.search(says[f.key])]
    found = []
    for top in tops:
        own = [f for f in numbers if f not in tops and _subject(says[f.key]) == _subject(says[top.key])]
        if len(own) == 1 and sum(_subject(says[t.key]) == _subject(says[top.key]) for t in tops) == 1:
            found.append(Relation("max", (own[0].key, top.key)))
    sheet = SHEET.search(" ".join(words(type_))) or any(ROLL.search(s) for s in says.values())
    if sheet:  # "Max. marks | 40 | 10 | 50" above rows with several marks: each column has one maximum for all rows
        for top in tops:
            own = [f for f in numbers if f not in tops and f.column and _subject(" ".join(words(f.column))) == _subject(says[top.key]) != frozenset()]
            if len(own) > 1 and sum(_subject(says[t.key]) == _subject(says[top.key]) for t in tops) == 1:
                found += [Relation("max", (f.key, top.key)) for f in own]
    if found or not sheet:
        return found
    by_key = {f.key: f for f in known}
    for link in sums:
        found += _maximums_in_rows([by_key[k] for k in link.keys])
    return found


def _maximums_in_rows(items: list[Field]) -> list[Relation]:
    """Rows such as "Section A 30 21": the other column holds the maximums if it adds up to its own number in the row of
    the total, and hardly any mark is above it."""
    rows = [_row(f) for f in items]
    for step in (1, -1):  # the column on the left of the marks, then the one on the right
        tops = []
        for numbers, place in rows:
            at = None if place is None else len(numbers) - 1 - place - step
            tops.append(numbers[at] if at is not None and 0 <= at < len(numbers) else None)
        if None in tops:
            continue
        *parts, whole = map(parse_number, tops)
        above = sum(parse_number(f.value) > parse_number(top) for f, top in zip(items, tops))
        if sum(parts, Decimal(0)) == whole and above * 3 <= len(items) - 1:
            return [Relation("max", (f.key,), limit=Field(f"{f.key}_maximum", f"the maximum for {f.label}", top, "number", f.quote))
                    for f, top in zip(items, tops)]
    return []


# --- dates ---

def _dates(type_: str, known: list[Field], says: dict[str, str], around: dict[str, str]) -> list[Relation]:
    dates = [f for f in known if f.kind == "date" and possible_dates(f.value)]

    def having(pattern: re.Pattern) -> list[Field]:
        return [f for f in dates if pattern.search(says[f.key])] or [
            f for f in dates if pattern.search(around[f.key]) and not any(p.search(says[f.key]) for p in named)]

    named = [BIRTH, GRADUATION, COURSE_START, DUE, REPLY, EVENT, ISSUED, JOINED, PAID]
    found = []
    births, ends = having(BIRTH), having(GRADUATION)
    if _one_date(births) and _one_date(ends):
        text = " ".join([*words(type_), *(w for f in known for w in words(f"{f.label} {f.value} {f.quote or ''}"))])
        found.append(Relation("age", (births[0].key, ends[0].key), bool(HIGHER.search(text))))
    for earlier, later, sure in ORDER:
        first, last = having(earlier), having(later)
        if later is END:
            last = [f for f in last if not DUE.search(says[f.key]) and not REPLY.search(says[f.key])]
        if first and last and first[0] is not last[0]:
            certain = _one_date(first) and _one_date(last) or len(first) == 1 and later is REPLY or earlier is REPLY and len(last) == 1
            found.append(Relation("order", (first[0].key, last[0].key), sure and certain))
    return found


def _one_date(fields: list[Field]) -> bool:
    # 01-09-2024 has two meanings, but the same text twice is still one date
    return bool(fields) and all(tidy(fields[0].value) == tidy(f.value) or same_value("date", fields[0].value, f.value) for f in fields)


# --- the same detail in two places ---

def _repeated(type_: str, known: list[Field], says: dict[str, str], around: dict[str, str]) -> list[Relation]:
    found = []
    bill = type_ in ("Bill", "Receipt") or any(map(_paid, says.values()))
    for a, b in combinations(known, 2):
        in_table = any(f.column or f.kind == "number" and len(_row(f)[0]) > 1 for f in (a, b))
        late = a.kind == b.kind == "number" and all(LATE.search(says[f.key]) for f in (a, b))
        qualified = any(QUALIFIED.search(says[f.key]) or COUNTER.search(says[f.key]) for f in (a, b))
        if a.kind != b.kind or qualified and says[a.key] != says[b.key] and not late:
            continue
        if a.kind == "name":
            sure = _one_person(says[a.key], says[b.key]) or type_ == "Pay slip" and any(RECEIVED.search(says[f.key]) for f in (a, b)) \
                and any(PERSON.search(says[f.key]) for f in (a, b))
            if same_value("name", a.value, b.value) or similar_names(a.value, b.value) or sure:
                # Two quite different names may be two people, whatever the labels say.
                found.append(Relation("same", (a.key, b.key), sure and similar_names(a.value, b.value)))
            continue
        alike = _plain_label(says[a.key]) == _plain_label(says[b.key]) != frozenset()
        counts = [a.kind == "number" and bool(COUNTED.search(says[f.key])) for f in (a, b)]  # "Total items 4" is no amount
        if bill and a.kind == "date":  # the slip at the bottom of a bill says only "Last date"
            alike = alike or all(DUE.search(says[f.key]) or says[f.key] in ("last date", "last day") for f in (a, b))
        for w in SAME.get(a.kind, ()) if not any(counts) else ():
            alike = alike or all(w.search(says[f.key]) or not says[f.key] and w.search(around[f.key]) for f in (a, b))
        # two columns of one row; but a sentence that gives one detail twice says it twice
        in_a_row = not _in_sentence(a) and (a.kind == "number" and _row(a)[0] == _row(b)[0] and len(_row(a)[0]) > 1
                                            or a.kind != "date" and a.value != b.value and a.quote == b.quote is not None)
        if not alike or in_a_row:
            continue
        invented = [f.derived == "invented" for f in (a, b)]
        if any(invented) and (all(invented) or a.kind != "date"):
            continue  # two addresses on one page are not one detail, only because our own code calls both "Address"
        # The lines of a bill can name one article several times: its quantity, its price, or the article bought twice. That is
        # not one detail in two places. Outside such lines, two different values with one label are always shown.
        items = bill and not any(is_total(says[f.key]) or _paid(says[f.key]) for f in (a, b))
        if a.kind == "text" and items and says[a.key] == says[b.key] and all(AMOUNT_LIKE.fullmatch(f.value) for f in (a, b)):
            continue
        # "Total" and "Grand total" on a receipt from a till are often before and after tax.
        named = any(w.search(says[a.key]) for w in SAME["number"])
        sure = not any(invented) and a.kind != "number" or named and not any(map(_paid, says.values()))
        if late:
            sure = set(PER.findall(says[a.key])) == set(PER.findall(says[b.key]))
        elif qualified:  # "Advance" or "Page no" twice may be two details, but a difference is never kept quiet
            sure = False
        found.append(Relation("same", (a.key, b.key), sure, shown=any(invented) or not items and not in_table and says[a.key] == says[b.key]))
    return found


def _plain_label(says: str) -> frozenset[str]:
    return frozenset(says.split()) - REPEATED


def _one_person(a: str, b: str) -> bool:
    """Do the two labels speak of the same person?"""
    signed = re.compile(r"\b(?:signed|signature|signatory)\b")
    if signed.search(a) or signed.search(b):
        return _plain_label(a) == _plain_label(b) != frozenset()
    return any(all(p.search(s) for s in (a, b)) for p in (PERSON, ADDRESSEE)) or _plain_label(a) == _plain_label(b) != frozenset()
