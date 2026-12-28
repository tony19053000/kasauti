"""The checks. Each returns agrees, disagrees or cannot_tell with a detail."""
import re
import unicodedata
from dataclasses import replace
from datetime import date
from decimal import Decimal
from difflib import SequenceMatcher
from functools import lru_cache
from itertools import combinations, dropwhile, permutations, product

from .models import Check, Field, Relation

MIN_GRADUATION_AGE = 15
MAX_GRADUATION_AGE = 100
MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
MONTH_WORD = (r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?"
              r"|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)")
TITLES = {"mr", "mrs", "ms", "miss", "dr", "prof", "smt"}
MOHAMMED = {"md", "mohd", "mohammed", "mohammad", "mohamed", "mohamad", "muhammad", "muhammed"}
ABSENT = {"ab", "abs", "absent"}
# What a reader may write instead of a value. The first kind spoils any value it is part of.
UNREADABLE = re.compile(r"\b(illegible|unreadable|indecipherable|undecipherable"
                        r"|(not|cannot|can t|unable to)( be)? (read|readable|legible|visible|seen))\b|अपठनीय")
EMPTY = re.compile(r"(unclear|not clear|blurr(ed|y)|smudged|blank|empty|missing|unknown|none|null|nan|n ?a"
                   r"|not (available|given|found|present|applicable)|x{3,}|अस्पष्ट)( (text|value|field))?")
GAP = re.compile(r"[?…\ufffd]|\.\.|__")  # characters the reader was not sure of, such as As?a or 12__
THOUSANDS = re.compile(r"-?[1-9]\d{0,2}(?:\.\d{3})+")  # 60.000 is sixty thousand on many receipts; 2.00 and 0.500 are not
NUMBER = re.compile(r"(?:₹|rs\.?|inr|rp\.?|idr)?\s*"
                    r"(-?(?:\d+|[1-9]\d{0,2}(?:,\d{3})+|[1-9]\d?(?:,\d{2})+,\d{3})(?:\.\d+)?|-?[1-9]\d{0,2}(?:\.\d{3}){2,})"  # 1,234,567, 12,34,567 or 1.234.567
                    r"\s*(?:/[-=])?\.?", re.I)
# How Patram marks text it can hardly read, such as <illegible_partial>24</illegible_partial> or <heavy_blur>.
UNCLEAR_MARK = re.compile(r"</?\s*(?:\w*(?:illeg|unread|unclear|uncertain|blur|partial|smudg|faint|faded|obscur|damag|hidden|torn)"
                          r"\w*|[a-z]+_\w+)[^<>]*(?:>|$)", re.I)
MAX_DIGITS = 20  # longer "numbers" would be rounded when added

# What a field's key and label say it is.
TOTAL = re.compile(r"\b(?:(?:sub ?)?(?:totals?|ttl)|subttl|jumlah|sum|aggregate|overall|in all|whole|gross|net|payable|to pay|to be paid|pay now|amount due"
                   r"|bill amount|take home|taken off|deductions|कुल|योग)\b")
REST = re.compile(r"\b(?:balance|remaining|outstanding)\b")  # "Balance to pay" can be what is left after an advance
DISCOUNT = re.compile(r"\b(?:disc|discounts?|diskon|potongan)\b")
AFTER_DISCOUNT = re.compile(rf"\b(?:after|before|less|minus|with|without|including|net of)(?: \w+)?? {DISCOUNT.pattern}")
MAXIMUM = re.compile(r"\b(max|maximum|full marks|out of)\b(?!( marks)? \d\d)")  # "Total (out of 300)" is not a maximum
COUNTER = re.compile(r"\b(pages?|pg|serial|s[lr]? ?no)\b")  # page and serial numbers
NOT_AMOUNT = re.compile(r"\b(roll|rank|age|code|remarks?)\b|(?<!total )\b(no|number|class)$")  # never part of a sum
NAMED = re.compile(r" (?:\d+|\w)$")  # "Page 3", "Roll 5", "Block A": a row of a list, which can be a part of a sum
DEDUCTION = re.compile(r"(?<!after )(?<!before )(?<!\S)(discounts?|disc|diskon|potongan|less|deductions?|deducted|rebate|concession|waiver"
                       r"|refund|coupon|cashback|tds|advance|(already|amount) paid|छूट|कटौती)(?!\S)")
# Notes that clearly say that some parts are not counted in the total. Nothing else excuses a sum that does not fit: a false
# alarm is better than a hidden mistake.
_FEW = r"(?:two|three|four|five|six|seven|eight|\d)"
NOT_ALL_COUNTED = re.compile(
    rf"\b(?:(?:best|top|better|highest) (?:of )?(?:the )?{_FEW}\b(?! (?:students?|pupils?|candidates?|ranks?|teams?|winners?))"
    rf"|any {_FEW}(?: \w+){{0,2}} (?:are |is )?(?:counted|counts?|considered|added)|optional"
    r"|(?:extra|additional) (?:subjects?|papers?|sections?|questions?)|not (?:been |to be )?(?:counted|included|added)"
    r"|(?:lowest|least)(?: \w+){1,2} (?:is |are )?(?:dropped|left out|ignored)|excluding|excluded)\b")
TAKEN_OFF = re.compile(r"\b(?:deduct\w*|recover\w*|taken off)\b")  # a total of deductions
# A word in only one of two labels that makes it another detail: Date and Due Date, Total and Total tax.
OTHER_DETAIL = set("due delivery expiry joining start end tax gst cgst sgst igst vat cess discount subtotal sub net "
                   "gross paid balance advance father mother guardian spouse witness".split())
EARLIEST_YEAR, LATEST_YEAR = 1940, 2060  # what a year of two digits can mean on the papers of today
SURE_READING = 0.9  # the OCR tool must be this sure of every character before its reading counts
SAME_NAME = 0.8  # names this similar are probably one name, spelled in two ways
SHORT_VALUE = 6  # values with fewer letters and digits than this can easily match by chance


# --- understanding values ---

@lru_cache(20_000)
def tidy(text: str | None) -> str:
    """One way of writing the same characters: composed Unicode, plain digits, single spaces, no case."""
    text = unicodedata.normalize("NFC", (text or "").casefold())
    return " ".join("".join(str(unicodedata.decimal(c, c)) for c in text).split())


def _in_word(char: str) -> bool:
    """Letters, digits and the marks joined to them, such as Hindi vowel signs, which regular expressions miss."""
    return unicodedata.category(char)[0] in "LMN"


def words(text: str | None) -> list[str]:
    visible = (c for c in tidy(text) if unicodedata.category(c) != "Cf")  # drops invisible joiners
    return "".join(c if _in_word(c) else " " for c in visible).split()


def unmark(text: str | None) -> tuple[str | None, bool]:
    """The text without Patram's marks for unclear text, and whether there were any."""
    if not text or not UNCLEAR_MARK.search(text):
        return text, False
    return " ".join(UNCLEAR_MARK.sub(" ", text).split()) or None, True


def partly_unclear(text: str | None) -> bool:
    """Is <illegible_partial> the only mark in this reply, and is there a text in it?"""
    marks = UNCLEAR_MARK.findall(text or "")
    return bool(marks) and all(re.fullmatch(r"</?\s*illegible_partial\s*>", m, re.I) for m in marks) and not unreadable(unmark(text)[0])


def unreadable(text: str | None) -> bool:
    """Nothing usable was read: no letters or digits, or only a note such as [illegible]."""
    plain = " ".join(words(text))
    return not plain or bool(UNREADABLE.search(plain) or EMPTY.fullmatch(plain))


def parse_number(text: str | None) -> Decimal | None:
    found = NUMBER.fullmatch(tidy(text))
    if not found or len(re.sub(r"\D", "", found[1])) > MAX_DIGITS:
        return None
    return Decimal(found[1].replace("." if THOUSANDS.fullmatch(found[1]) else ",", ""))


def without_mark(text: str | None) -> str | None:
    """"64" for "64+" or "72*": a number with one or two marks beside it, which can be a slip of the pen. None if there is no such mark."""
    found = re.fullmatch(r"\s*(\d[\d.,]*\d|\d)\s?[+*'’`^~]{1,2}\s*", text or "")
    return found[1] if found and parse_number(text) is None and parse_number(found[1]) is not None else None


def possible_dates(text: str | None) -> set[date] | None:
    """Every date the text could mean. Empty for an impossible date, None if the format is not understood.
    03/04/2025 could be day first or month first, and a two-digit year could be 19xx or 20xx."""
    text = tidy(text).strip(" .,;")
    year_part = r"(\d{4}|\d{2})"
    if m := re.fullmatch(rf"(\d{{1,2}})(?:st|nd|rd|th)?(?: of)?[ -]{MONTH_WORD}\.?,?[ -]{year_part}", text):
        options, year = [(m[1], MONTHS.index(m[2][:3]) + 1)], m[3]
    elif m := re.fullmatch(rf"{MONTH_WORD}\.? (\d{{1,2}})(?:st|nd|rd|th)?,? {year_part}", text):
        options, year = [(m[2], MONTHS.index(m[1][:3]) + 1)], m[3]
    elif m := re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", text):
        options, year = [(m[3], m[2])], m[1]
    elif m := re.fullmatch(rf"(\d{{1,2}})([/.-])(\d{{1,2}})\2{year_part}", text):
        if int(m[1]) <= 12 < int(m[3]):
            return None  # month first, or a misread Indian date; do not guess
        options, year = [(m[1], m[3]), (m[3], m[1])], m[4]
    else:
        return None
    found = set()
    for (day, month), century in product(options, ("",) if len(year) == 4 else ("19", "20")):
        try:
            found.add(date(int(century + year), int(month), int(day)))
        except ValueError:
            pass
    return found


def parse_date(text: str | None) -> date | str | None:
    """A date, "invalid" for an impossible one, or None if the text is not understood or is ambiguous."""
    dates = possible_dates(text)
    if dates is None or len(dates) > 1:
        return None
    return min(dates, default="invalid")


def _name_parts(text: str | None) -> tuple[list[str], list[str]]:
    """Leading titles, then the name. Two parts must remain: in "MS Dhoni", MS may be initials."""
    parts = words(text)
    start = 0
    while len(parts) - start > 2 and parts[start] in TITLES:
        start += 1
    return parts[:start], parts[start:]


def _same_name(a: str, b: str) -> bool | None:
    (title_a, left), (title_b, right) = _name_parts(a), _name_parts(b)
    if left and left == right:
        return None if title_a and title_b and title_a != title_b else True
    return None if _may_be_same_name(left, right) or _other_script(a, b) else False


def _may_be_same_name(left: list[str], right: list[str]) -> bool:
    """Parts may be missing, reordered, joined or shortened: A. Verma, AK Verma, AshaVerma, Mohd."""
    def plain(parts):
        untitled = list(dropwhile(TITLES.__contains__, parts)) or parts
        return ["mohammed" if p in MOHAMMED else p for p in untitled]

    def split_joined(parts, other):
        runs = [run for size in (2, 3) for run in permutations(other, size)] if len(other) <= 5 else []
        joined = {text: run for run in runs for text in ("".join(run), "".join(w[0] for w in run))}
        for part in parts:
            yield from joined.get(part, (part,))

    left, right = plain(left), plain(right)
    short, long = sorted((list(split_joined(left, right)), list(split_joined(right, left))), key=len)
    for part in sorted(short, key=len, reverse=True):  # whole words first, then initials
        fits = [w for w in long if w == part] or [w for w in long if 1 in (len(w), len(part)) and w[0] == part[0]]
        if not fits:
            return False
        long.remove(fits[0])
    return True


def _other_script(a: str, b: str) -> bool:
    """अमित and Amit may be one word. Kasauti cannot compare across scripts."""
    left, right = ({unicodedata.name(c, "?").split()[0] for c in tidy(t) if c.isalpha()} for t in (a, b))
    return bool(left and right) and left != right


def _same_number(a: str, b: str) -> bool | None:
    left, right = parse_number(a), parse_number(b)
    if left is not None and right is not None:
        return left == right
    absent = ["".join(words(v)) in ABSENT for v in (a, b)]
    if any(absent):
        return all(absent)
    if left is None and right is None:
        return None
    # One side is unclear, such as 72* or 7,25. It is only called different if its digits do not fit the other.
    clear, unclear = (left, b) if left is not None else (right, a)
    shown, other = (re.sub(r"\D", "", t) for t in (format(clear.normalize(), "f"), tidy(unclear)))
    return None if shown in other or other in shown else False


def _same_date(a: str, b: str) -> bool | None:
    left, right = possible_dates(a), possible_dates(b)
    if left is None or right is None or not (left or right):
        return None
    if left == right and len(left) == 1:
        return True
    return None if left & right else False


def _same_text(a: str, b: str) -> bool | None:
    if tidy(a).strip(" .,;") == tidy(b).strip(" .,;"):
        return True
    return None if "".join(words(a)) == "".join(words(b)) or _other_script(a, b) else False


def same_value(kind: str, a: str | None, b: str | None) -> bool | None:
    """True, False, or None when it is uncertain. None is neither a match nor a mismatch."""
    if unreadable(a) or unreadable(b):
        return None
    same = {"name": _same_name, "number": _same_number, "date": _same_date}.get(kind, _same_text)(a, b)
    return None if same and kind in ("name", "id") and GAP.search(a + b) else same


def reads_same(kind: str, a: str | None, b: str | None) -> bool:
    """For two readings of one place: the same characters count, even if their meaning is unclear."""
    return not (unreadable(a) or unreadable(b)) and (tidy(a) == tidy(b) or same_value(kind, a, b) is True)


def similar_names(a: str, b: str) -> bool:
    return SequenceMatcher(None, " ".join(_name_parts(a)[1]), " ".join(_name_parts(b)[1])).ratio() >= SAME_NAME


def passes(mark: Decimal, pass_mark: Decimal, maximum: Decimal | None) -> bool:
    """The pass mark is out of 100, scaled when the paper's maximum is known."""
    return mark * 100 >= pass_mark * maximum if maximum else mark >= pass_mark


def brief(value: str | None) -> str:
    """A value short enough to sit inside one sentence."""
    value = " ".join((value or "").split())
    return value if len(value) <= 80 else value[:79] + "…"


# --- proof ---

def contains(quote: str | None, value: str | None, kind: str = "number") -> bool:
    """The whole value is in the quote. 20,000 is not in 1,20,000."""
    needle, hay = tidy(value), tidy(quote)
    start = hay.find(needle) if needle else -1
    while start >= 0:
        before, after = hay[:start], hay[start + len(needle):]
        inside_word = any(_in_word(c) for c in before[-1:] + after[:1])
        # More digits, a minus sign or a decimal point next to it make it a different number.
        more_before = needle[0].isdigit() and re.search(r"(\d[.,:-]|(^|[\s(:₹])[-−.])$", before)
        more_after = needle[-1].isdigit() and re.match(r"[.,:-]\d", after)
        # As an amount, 1 500 may be 1500 and (500) may be minus 500. Two columns such as "35 240" are still fine.
        other_amount = kind == "number" and needle[0].isdigit() and (
            (before.endswith("(") and after.startswith(")"))
            or (re.match(r"\d{3}(?!\d)", needle) and re.search(r"((^|\W)\d|(₹|\brs\.?|\binr) ?\d{1,3}) $", before)))
        if not (inside_word or more_before or more_after or other_amount):
            return True
        start = hay.find(needle, start + 1)
    return False


def find_proof(field: Field) -> Check:
    if contains(field.quote, field.value, field.kind):
        where = " Its position is not known." if not field.box else \
            "" if field.box_from == "reader" else " An outside reader found its position."
        return Check("find_proof", "agrees", f'The page text "{field.quote}" supports this.{where}')
    return Check("find_proof", "cannot_tell", "No page text supporting this answer was found.")


# --- logic and comparison on related fields ---

def _conflict(a: Field, b: Field) -> dict:
    return {"left_label": a.label, "left": a.value, "right_label": b.label, "right": b.value}


def _unknown(tool: str, detail: str, doubt: bool = False) -> Check:
    return Check(tool, "cannot_tell", detail, doubt=doubt)


def _logic(ok: bool, detail: str, conflict: dict | None = None, action: str | None = None, **kw) -> Check:
    return Check("check_logic", "agrees" if ok else "disagrees", detail,
                 conflict=None if ok else conflict, action=None if ok else action, **kw)


def _says(field: Field) -> str:
    return " ".join(words(f"{field.key} {field.label}"))


def not_all_counted(line: str) -> bool:
    """Does this line of the page clearly say that some parts are not counted in the total?"""
    return bool(NOT_ALL_COUNTED.search(" ".join(words(line))))


def is_total(says: str) -> bool:
    """Does a label with these words name a total? The one definition for the whole engine."""
    return bool(TOTAL.search(says)) and (not DISCOUNT.search(says) or bool(AFTER_DISCOUNT.search(says)))


def is_maximum(field: Field) -> bool:
    return bool(MAXIMUM.search(_says(field)))


def suits(relation: Relation, fields: dict[str, Field], others: list[Relation]) -> bool:
    """False means that this relation does not fit its fields. links.py finds only suitable ones, but another reader,
    such as the OCR baseline, may give its own. A sum is never just dropped: its total then counts as not tested."""
    items = _items(relation, fields)
    says = [_says(f) for f in items]
    maximums = [bool(MAXIMUM.search(s)) for s in says]
    kinds = {f.kind for f in items}
    if relation.type == "sum":
        strange = any((NOT_AMOUNT.search(s) or COUNTER.search(s)) and not NAMED.search(s) for s in says)
        return kinds == {"number"} and len(set(maximums)) == 1 and not strange
    if relation.type == "max":
        return kinds == {"number"} and maximums != [True, False]
    if relation.type == "same":
        # Two parts of one sum, or a mark and its maximum, are different details.
        apart = any(r.type != "same" and r.complete and set(relation.keys) <= set(r.keys) for r in others)
        return len(kinds) == 1 and len(set(maximums)) == 1 and not apart and (says[0] == says[1] or not any(map(COUNTER.search, says)))
    return kinds == {"date"}


def check_relation(relation: Relation, fields: dict[str, Field],
                   pass_mark: Decimal = Decimal(35), total_max: Decimal | None = None) -> Check:
    items = _items(relation, fields)
    check = CHECKS[relation.type](items, pass_mark, total_max)
    if relation.type == "sum" and check.result == "cannot_tell" and not _fits(items):
        check = replace(check, doubt=True)  # a total whose sum was not tested, or does not fit, is never accepted
    if any(not f.label_sure for f in items):
        return _unknown(check.tool, "This could not be tested, because it is not certain what one of the values is.",
                        doubt=relation.type == "sum")
    if any(f.derived for f in items):  # our own code gave one of the labels, and the page does not confirm it
        if check.result == "disagrees" and any(f.derived == "joined" for f in items):
            return _unknown(check.tool, f"{check.detail} But the label of one of these is not certain.", doubt=True)
        if check.confirms:
            check = replace(check, confirms=False, note="But the label of one of these is not certain.")
    if check.result != "cannot_tell" and any(f.unclear for f in items):
        return _unknown(check.tool, "This could not be tested, because one of the values is hard to read.")
    if check.result != "cannot_tell" and not relation.complete:
        if check.result == "disagrees" and check.conflict:
            return _unknown(check.tool, f"These parts add up to {check.conflict['left']}, but the total says {check.conflict['right']}. "
                                        "It is not certain that all of the parts were read.", doubt=True)
        return _unknown(check.tool, "This sum was not used, because it is not certain that all of its parts were read.", doubt=True)
    if check.result == "agrees" and relation.unplaced:
        return _unknown(check.tool, f"{check.detail} But it is not certain where the total stands on the page.")
    if check.result == "disagrees" and relation.explained:
        return _unknown(check.tool, f"These parts add up to {check.conflict['left']}, but the total says {check.conflict['right']}. "
                                    "A note on the page may explain this.", doubt=True)
    if check.result == "disagrees" and not relation.sure:
        return _unknown(check.tool, f"{check.detail} But it is not certain that these belong together.",
                        doubt=relation.type == "sum" or relation.shown)
    return check


def _fits(items: list[Field]) -> bool:
    numbers = [parse_number(f.value) for f in items]
    return None not in numbers and add_up(items, numbers[:-1])[0] == numbers[-1]


def _items(relation: Relation, fields: dict[str, Field]) -> list[Field]:
    return [fields[k] for k in relation.keys] + ([relation.limit] if relation.limit else [])


def _one_place(a: Field, b: Field) -> bool | None:
    """Whether two fields are the same spot on the page. None if a position is missing or not exact enough to tell.
    Equal values may be one print listed twice, so for them even touching boxes count as one spot."""
    if not a.box or not b.box:
        return None
    width = min(a.box[2], b.box[2]) - max(a.box[0], b.box[0])
    height = min(a.box[3], b.box[3]) - max(a.box[1], b.box[1])
    if "point" in (a.box_from, b.box_from):
        if same_value(a.kind, a.value, b.value) is False:
            # Two different values are two prints if both were read alone, which every confirmation needs. The areas
            # around points are wide and overlap in dense tables, so here the rows are compared by their middles.
            apart = abs(a.box[1] + a.box[3] - b.box[1] - b.box[3]) / 2
            return False if apart > 0.008 or width < 0 else None
        width, height = width + 0.03, height + 0.015  # a close-up shows a little more, so one print may be in both
    wide, high = (min(f.box[i + 2] - f.box[i] for f in (a, b)) for i in (0, 1))
    if same_value(a.kind, a.value, b.value) is not False:
        one_spot = width > -wide / 10 and height > -high / 10
    else:
        smaller = min((f.box[2] - f.box[0]) * (f.box[3] - f.box[1]) for f in (a, b))
        one_spot = max(width, 0) * max(height, 0) >= smaller / 5
    sources = {a.box_from, b.box_from}
    if not one_spot and (len(sources) > 1 and sources != {"ocr", "point"} or "ocr_unsure" in sources):
        # One print could be marked in two ways, so a gap between the boxes proves nothing. The area around a point is
        # different: a value counts only if it was read inside that area, so its print is there and would overlap.
        return None
    return one_spot


def _check_valid_date(items, *_):
    item, = items
    dates = possible_dates(item.value)
    if dates is None:
        return _unknown("check_logic", f'"{item.value}" is not in a date format Kasauti knows.')
    if not dates:
        return _logic(False, f"{item.value} is not a real date.", serious=True,
                      action=f"Check {item.label} on the paper, because {item.value} is not a real date.")
    if len(dates) > 1:
        return _unknown("check_logic", f"{item.value} could mean more than one date.")
    return _logic(True, f"{item.value} is a real date.")


def _check_sum(items, pass_mark, total_max):
    numbers = [parse_number(f.value) for f in items]
    unclear = "The total could not be tested because a number is missing or unclear."
    if None in numbers:
        plain = [n if n is not None else parse_number(without_mark(f.value)) for f, n in zip(items, numbers)]
        if None in plain or numbers.count(None) > 1 or add_up(items, plain[:-1])[0] == plain[-1]:
            return _unknown("check_logic", unclear)
        numbers = plain  # the mark beside the number says little, but without it the sum does not fit
    pairs = [(_one_place(a, b), a, b) for a, b in combinations(items, 2)]
    if any(one_place and same_value("number", a.value, b.value) for one_place, a, b in pairs):
        return _unknown("check_logic", "The total could not be tested because one printed number is listed twice.")
    *parts, total = numbers
    added, less = add_up(items, parts)
    working = items[0].value if not less[0] else f"-{items[0].value}"
    working += "".join(f" {'-' if minus else '+'} {f.value}" for f, minus in zip(items[1:-1], less[1:]))
    if added == total:
        if any(one_place is not False for one_place, *_ in pairs):
            return _unknown("check_logic", f"{working} = {items[-1].value}, but it is not certain that these are "
                                           "separate numbers on the page.")
        if total in parts or sum(n != 0 for n in parts) < 2:
            return _unknown("check_logic", f"{working} = {items[-1].value}, but that has too few real parts "
                                           "to prove the total.")
        return _logic(True, f"{working} = {items[-1].value}.", confirms=True)
    unsure = None
    if sum(parts) == total:
        unsure = "It fits only if the amount to be taken off is added instead."
    elif total.as_tuple().exponent == 0 and added != int(added) and abs(added - total) < 1:
        # Only for a total printed without paise. Never accepted: a wrong digit after the point would fit just as well.
        unsure = "The total may have been rounded, so the exact amounts are not confirmed."
    elif not is_total(_says(items[-1])) or REST.search(_says(items[-1])):
        unsure = "It is not certain that this is their total."
    if unsure:
        return _unknown("check_logic", f"{working} = {added}, but {items[-1].label} says {items[-1].value}. {unsure}")
    serious = items[-1].key == "total_marks" and (
        passes(added, pass_mark, total_max) != passes(total, pass_mark, total_max))
    return _logic(False, f"{working} = {added}, but the total says {items[-1].value}.", serious=serious,
                  action=f"Check {items[-1].label} and its parts on the paper, because the parts add up to {added}, "
                         f"not {items[-1].value}.",
                  conflict={"left_label": "Parts added up", "left": str(added),
                            "right_label": items[-1].label, "right": items[-1].value})


def add_up(items: list[Field], parts: list[Decimal]) -> tuple[Decimal, list[bool]]:
    """The sum of the parts, and which of them are taken off. The last item is the total."""
    less = [n > 0 and bool(DEDUCTION.search(_says(f))) for n, f in zip(parts, items)]
    if all(less) or DEDUCTION.search(_says(items[-1])) or TAKEN_OFF.search(_says(items[-1])):
        less = [False] * len(parts)  # deductions being added up
    return sum(-n if minus else n for n, minus in zip(parts, less)), less


def _check_max(items, *_):
    value, limit = (parse_number(f.value) for f in items)
    if value is None or limit is None:
        return _unknown("check_logic", "The maximum could not be tested because a number is missing or unclear.")
    if value < 0:
        return _logic(False, f"{items[0].value} is below zero.", _conflict(*items), serious=True,
                      action=f"Check {items[0].label} on the paper, because {items[0].value} is below zero.")
    word = "within" if value <= limit else "above"
    return _logic(value <= limit, f"{items[0].value} is {word} the maximum of {items[1].value}.",
                  _conflict(*items), serious=True,
                  action=f"Check {items[0].label} and {items[1].label} on the paper, because {items[0].value} is more "
                         f"than {items[1].value}.")


ALL_NUMBERS = re.compile(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{2}|\d{4})")


def _date_pairs(items, birth=False) -> list[tuple[date, date]]:
    """Every pair the two texts could mean, so an unclear format matters only if it changes the result. One paper writes its dates in
    one way: if 28/07/21 on it can only be 28 July, then 01/09/22 is 1 September. A year such as 22 is 2022, but a birth can be
    a hundred years ago. birth: the first item is a birth date."""
    meant = []
    for n, f in enumerate(items):
        dates = possible_dates(f.value) or set()
        near = {d for d in dates if d.year <= LATEST_YEAR and (d.year >= EARLIEST_YEAR or birth and n == 0)}
        meant.append(near or dates)
    written = [ALL_NUMBERS.fullmatch(tidy(f.value).strip(" .,;")) for f in items]
    pairs = list(product(*meant))
    if all(written):
        in_one_way = [p for p in pairs if any(all(getattr(d, part) == int(w[1]) for d, w in zip(p, written)) for part in ("day", "month"))]
        return in_one_way or pairs
    return pairs


def _check_order(items, *_):
    results = {first <= second for first, second in _date_pairs(items)}
    if len(results) != 1:
        return _unknown("check_logic", "The order of the dates could not be tested.")
    a, b = items
    if results == {True}:
        return _logic(True, f"{a.label} ({a.value}) is not after {b.label} ({b.value}).")
    return _logic(False, f"{a.label} ({a.value}) comes after {b.label} ({b.value}).", _conflict(a, b), serious=True,
                  action=f"Check {a.label} and {b.label}, because {a.value} should not come after {b.value}.")


def _check_age(items, *_):
    ages = sorted({graduated.year - born.year - ((graduated.month, graduated.day) < (born.month, born.day))
                   for born, graduated in _date_pairs(items, birth=True)})
    results = {MIN_GRADUATION_AGE <= age <= MAX_GRADUATION_AGE for age in ages}
    if len(results) != 1:
        return _unknown("check_logic", "The age at graduation could not be tested.")
    both = f"Check {items[0].label} and {items[1].label}, because"
    if ages[-1] < 0:
        return _logic(False, "The graduation date is before the date of birth.", _conflict(*items), serious=True,
                      action=f"{both} {items[1].value} is before {items[0].value}.")
    ok = results == {True}
    age = " or ".join(map(str, ages))
    return _logic(ok, f"The dates give an age of {age} at graduation, which is {'possible' if ok else 'not believable'}.",
                  _conflict(*items), serious=True, action=f"{both} together they give an age of {age} at graduation.")


def _check_same(items, *_):
    a, b = items
    if not a.value or not b.value:
        return _unknown("compare", "The two mentions could not be compared because one is missing.")
    match = same_value(a.kind, a.value, b.value)
    if match is None and a.kind == "date" and possible_dates(a.value) and tidy(a.value) == tidy(b.value):
        match = True  # 05/03/2026 printed twice is the same text, whichever order it uses
    if match is None:
        return _unknown("compare", f"It is not certain whether {a.label} ({a.value}) and {b.label} ({b.value}) "
                                   "mean the same.")
    left, right = set(words(a.label)), set(words(b.label))
    nested = left <= right or right <= left
    if OTHER_DETAIL & (left ^ right) and (match or nested):
        return _unknown("compare", f"{a.label} ({a.value}) and {b.label} ({b.value}) may be two different details.")
    if match:
        if _one_place(a, b) is not False:
            # One place read twice is Patram agreeing with itself.
            return _unknown("compare", "The two mentions may be the same place on the page.")
        if len("".join(words(a.value))) < SHORT_VALUE and not nested:
            return _unknown("compare", f"{a.label} and {b.label} both say {a.value}, but that may be chance.")
        return Check("compare", "agrees", f"{a.label} and {b.label} match.", confirms=True)
    close = a.kind == "name" and similar_names(a.value, b.value)
    text = "are similar but not the same" if close else "do not match"
    noun = a.kind if a.kind in ("name", "number", "date") else "one"
    return Check("compare", "disagrees", f"{a.label} ({a.value}) and {b.label} ({b.value}) {text}.",
                 conflict=_conflict(a, b),
                 action=f"Find out which {noun} is right: {brief(a.value)} or {brief(b.value)}.")


CHECKS = {"valid_date": _check_valid_date, "sum": _check_sum, "max": _check_max,
          "order": _check_order, "age": _check_age, "same": _check_same}


# --- readings ---

PARTLY = "A close-up reads the same, but Patram marked it partly unclear."


def _partly() -> Check:
    """Whether this counts as the second reading is decided in rules.py."""
    return _unknown("zoom_in", PARTLY)


def zoom_in(reader, document, field: Field) -> tuple[Check, str | None]:
    """Blind close-up: the reader gets the area and the kind of value, never the first answer.
    Returns the text only if it was read clearly."""
    if not field.box:
        return _unknown("zoom_in", "The position on the page is not known, so no close-up was possible."), None
    reply = reader.read_region(document, field.box, field.kind)
    text, unclear = unmark(reply)
    look = "The prepared close-up" if reader.mode == "standin" else "A close-up"
    if unreadable(text):
        return _unknown("zoom_in", "The close-up could not be read."), None
    if partly_unclear(reply) and reads_same(field.kind, text, field.value):
        return _partly(), text
    if unclear:
        return _unknown("zoom_in", f"{look} may say {brief(text)}, but it is hard to read there too.",
                        doubt=same_value(field.kind, text, field.value) is False), None
    if reads_same(field.kind, text, field.value):
        return Check("zoom_in", "agrees", f"{look} also says {text}. It comes from the same source as the first "
                                          "reading, so it is not independent proof."), text
    if same_value(field.kind, text, field.value) is None:
        return _unknown("zoom_in", f"{look} says {text}. It is not certain whether that means "
                                   f"the same as {field.value}.", doubt=True), text
    if field.kind == "text" and (contains(text, field.value) or contains(field.value, text)):
        return _unknown("zoom_in", f"{look} says {brief(text)}, which is only partly the same as {brief(field.value)}.", doubt=True), text
    if field.box_from == "point":  # a point may be beside the right text, so this may be a neighbour
        return _unknown("zoom_in", f"{look} says {text}, not {field.value}, but it is not certain that it shows "
                                   "the right place.", doubt=True), text
    return Check("zoom_in", "disagrees", f"{look} says {text}, not {field.value}.",
                 action=f"Check on the paper whether {field.label} is {brief(field.value)} or {brief(text)}."), text


def _respelled(letters: str, value: str) -> str:
    """The value with these letters, keeping its spaces and capitals as far as they still fit."""
    own = [i for i, c in enumerate(value) if _in_word(c)]
    out = list(value)
    for tag, a, b, c, d in SequenceMatcher(None, "".join(value[i] for i in own).casefold(), letters, autojunk=False).get_opcodes():
        if tag == "insert":
            at = own[a - 1] if a else own[0]
            out[at] = out[at] + letters[c:d] if a else letters[c:d] + out[at]
        elif tag != "equal":
            for n, i in enumerate(own[a:b]):
                new = letters[c + n:c + n + 1] if n < b - a - 1 else letters[c + n:d]
                out[i] = new.upper() if value[i].isupper() else new
    return " ".join("".join(out).split())


def spell(reader, document, field: Field, touched: tuple[bool, bool] = (False, False)) -> tuple[Check, str | None]:
    """A name read letter by letter from its own area, because Patram repairs the spelling of whole names.
    touched: whether ink touches the left and the right edge of that area, so that a letter there may be cut or extra."""
    if not field.box:
        return _unknown("zoom_in", "The position on the page is not known, so no close-up was possible."), None
    reply = reader.spell(document, field.box)
    text, unclear = unmark(reply)
    parts = words(text)
    letters = "".join(parts)
    if unclear and not partly_unclear(reply) or unreadable(text) or unreadable(letters) or GAP.search(text):
        return _unknown("zoom_in", "The name could not be read letter by letter."), None
    if sum(len(p) > 1 and p.isascii() for p in parts) > 1:
        return _unknown("zoom_in", "The name was not given letter by letter, so its spelling was not checked."), None
    title, name = _name_parts(field.value)
    letters = letters.removeprefix("dear")
    whole, bare = "".join(title + name), "".join(name)
    look = "Letter by letter, the prepared close-up" if reader.mode == "standin" else "Letter by letter, a close-up"
    if unclear:  # partly
        return (_partly(), field.value) if letters in (whole, bare) else (
            _unknown("zoom_in", "The name could not be read letter by letter with certainty.", doubt=True), None)
    if letters in (whole, bare):
        return Check("zoom_in", "agrees", f"{look} also says {field.value}. It comes from the same source as the first "
                                          "reading, so it is not independent proof."), field.value
    if title:  # a title that was left out is not a spelling mistake
        letters = letters.removeprefix("".join(title))
    longer, shorter = sorted((bare, letters), key=len, reverse=True)
    if touched[0] and longer[1:] == shorter or touched[1] and longer[:-1] == shorter:
        return _unknown("zoom_in", f"{look} differs only by one letter at the edge of the picture, where a letter may be cut.", doubt=True), None
    if SequenceMatcher(None, bare, letters, autojunk=False).ratio() < SAME_NAME:
        if field.box_from == "point":
            return _unknown("zoom_in", f"{look} says something else, but it is not certain that it shows the right place.",
                            doubt=True), None
        return Check("zoom_in", "disagrees", f"{look} does not say {field.value}.",
                     action=f"Check on the paper whether {field.label} is {brief(field.value)}."), None
    head = re.match(r"\W*" + "".join(map(r"{}\W+".format, map(re.escape, title))), field.value, re.I)
    at = head.end() if head else 0
    shown = field.value[:at] + _respelled(letters, field.value[at:])
    return Check("zoom_in", "disagrees", f"{look} says {shown}, not {field.value}.",
                 action=f"Check on the paper whether {field.label} is {brief(field.value)} or {brief(shown)}."), shown


def second_reader(field: Field, place, problem: str | None = None) -> Check:
    """Does the OCR tool read the same in the place of this field? place is a places.Place, or None if it is not clear.
    problem says why the tool could not be used."""
    if problem:
        return _unknown("second_reader", problem)
    if place is None:
        return _unknown("second_reader", "An outside reader could not find the place of this detail.")
    if not place.certain:
        return _unknown("second_reader", "An outside reader found the same text on the page, but it is not certain "
                                         "that it belongs to this detail.")
    if place.confidence < SURE_READING:
        return _unknown("second_reader", "An outside reader could not read this clearly.")
    if place.same:
        return Check("second_reader", "agrees", f"An outside reader also reads {brief(place.text)} there.",
                     confirms=True)
    if same_value(field.kind, place.text, field.value) is None:
        return _unknown("second_reader", f"An outside reader reads {brief(place.text)}. It is not certain whether that "
                                         f"means the same as {brief(field.value)}.")
    return Check("second_reader", "disagrees", f"An outside reader reads {brief(place.text)}, not {brief(field.value)}.",
                 action=f"Check on the paper whether {field.label} is {brief(field.value)} or {brief(place.text)}.")

