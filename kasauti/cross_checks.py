"""Four checks on what is already read: an amount in words against its figures, quantity x rate against the amount of a line, a printed
weekday against its date, and tax against its rate and the taxable amount.

They ask Patram nothing, so they never change its questions. A match confirms nothing: all of it comes from one reading of the page,
and Patram can make a page fit. Only a mismatch counts, and only with clear evidence. Whenever something else could explain it, such
as a discount, a price that includes tax, rounding or another reading of the same print, the check says nothing or leaves a doubt."""
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from .models import Check, Field
from .number_words import AROUND, amount_in_words, is_hindi
from .tables import item_of
from .tools import (ALL_NUMBERS, DEDUCTION, DISCOUNT, EARLIEST_YEAR, LATEST_YEAR, MAXIMUM, REST, brief, is_total, parse_number,
                    possible_dates, tidy, words)

CENT, ONE = Decimal("0.01"), Decimal(1)


@dataclass
class Page:
    """What else is known. other: for the key of a detail, what a close-up or the text reader reads there instead."""
    lines: list[str] = field(default_factory=list)  # every line that Patram or the text reader gave
    seen: list[str] = field(default_factory=list)   # the lines of the text reader alone
    other: dict[str, list[str]] = field(default_factory=dict)

    def __post_init__(self):
        self.numbers = {n for line in self.seen for w in line.split() if (n := parse_number(w.strip(" :;()|,"))) is not None}


@dataclass(frozen=True)
class Finding:
    keys: tuple[str, ...]
    check: Check


def find(fields: list[Field], page: Page) -> list[Finding]:
    usable = [f for f in fields if f.value and not f.unclear]
    return [*_in_words(usable, page), *_lines_of_a_bill(usable, page), *_weekdays(usable, page), *_taxes(usable, page)]


def line_of(f: Field) -> str:
    """The line that holds this detail, with its label."""
    return f.quote if f.quote and (f.column or f.label in f.quote) else f"{f.label} {f.quote or ''}"


def _says(f: Field) -> str:
    return " ".join(words(f.label))


def _number(f: Field) -> Decimal | None:
    return parse_number(f.value)


def _step(text: str) -> Decimal:
    """How exactly this number is printed: whole rupees or paise."""
    number = parse_number(text)
    return CENT if number is not None and number != int(number) or re.search(r"\.\d\d\D*$", text) else ONE


def _otherwise(items: list[Field], page: Page, fits: Callable[[list[str]], bool]) -> str | None:
    """Would the page fit if one of these values were what a close-up or the text reader reads there?"""
    for n, f in enumerate(items):
        for text in page.other.get(f.key, ()):
            if fits([text if i == n else g.value for i, g in enumerate(items)]):
                return f"{f.label} may also be read as {brief(text)}, and then it fits."
    return None


def _result(items: list[Field], ok: bool, detail: str, conflict: dict | None = None, doubt: str | None = None) -> Finding:
    keys = tuple(dict.fromkeys(f.key for f in items))
    if ok:
        return Finding(keys, Check("check_logic", "agrees", detail))
    if doubt:
        return Finding(keys, Check("check_logic", "cannot_tell", f"{detail} {doubt}", doubt=True))
    names = " and ".join(dict.fromkeys(f.label for f in items))
    return Finding(keys, Check("check_logic", "disagrees", detail, conflict=conflict, action=f"Check {names} on the paper. {detail}"))


def _noted(items: list[Field], detail: str) -> Finding:
    """Something does not fit, but the page gives a reason. It is only written down: no problem and no doubt."""
    return Finding(tuple(dict.fromkeys(f.key for f in items)), Check("check_logic", "cannot_tell", detail))


# --- an amount in words ---

WORDS = re.compile(r"\bwords\b|शब्दों")
NO_NAME = {"in", "words", "word", "amount", "the", "of", "value", "figure", "figures", "शब्दों", "में", "राशि"} | AROUND
OTHER_TOTAL = re.compile(r"\b(?:sub ?totals?|subttl|tax|gst|cgst|sgst|igst|vat|cess|qty|quantity|items?|units?|days?|hours?|pages?|deductions?|taken off|recoveries|percent\w*)\b")
WHOLE_AMOUNT = {"chargeable", "invoice", "bill", "marks", "received", "paid"}
PART_PAID = re.compile(r"\b(?:received|paid)\b")
BOTH = re.compile(r"(\D{0,4}\d[\d,.]*(?:/-)?)\s*[(,-]*\s*([^\d()]+?)\s*\)?\.?")


def _in_words(fields: list[Field], page: Page) -> list[Finding]:
    found = []
    everywhere = page.numbers | {n for f in fields if (n := _number(f)) is not None}
    for at, f in enumerate(fields):
        if both := BOTH.fullmatch(f.value):  # "17,000 (Rupees Seventeen Thousand only)"
            said, figure = amount_in_words(both[2]), parse_number(both[1])
            if said and figure is not None and f.label_sure:
                found += _compare_words(f, [f], both[1], both[2], page, everywhere - {figure})
            continue
        if not WORDS.search(_says(f)) or not amount_in_words(f.value) or not f.label_sure:
            continue
        target = _spoken_of(fields, at)
        if target:
            part = PART_PAID.search(_says(f)) and not PART_PAID.search(_says(target))
            found += _compare_words(f, [target, f], target.value, f.value, page, everywhere, _with_extras(target, fields), bool(part))
    return found


def _spoken_of(fields: list[Field], at: int) -> Field | None:
    """The figures that these words are about. None if that is not certain."""
    label = fields[at]
    name = [w for w in words(label.label) if w not in NO_NAME]
    numbers = [(i, g) for i, g in enumerate(fields) if g.kind == "number" and g.label_sure and _number(g) is not None and not MAXIMUM.search(_says(g))]
    if name:
        same = [(abs(i - at), i, g) for i, g in numbers if [w for w in words(g.label) if w not in NO_NAME] == name]
        if same:
            return min(same)[2]
        if not (is_total(" ".join(name)) or set(name) <= WHOLE_AMOUNT) or OTHER_TOTAL.search(" ".join(name)):
            return None  # "Tax amount in words" is not about the total
    totals = [(i, g) for i, g in numbers if g.key == "total_marks" or is_total(" ".join(words(item_of(g)) if g.column else words(g.label)))
              and not any(p.search(_says(g)) for p in (OTHER_TOTAL, REST, DEDUCTION, DISCOUNT))]
    before = [g for i, g in totals if i < at]
    if before:
        return before[-1]
    return totals[0][1] if len({_number(g) for _, g in totals}) == 1 else None


def _with_extras(target: Field, fields: list[Field]) -> set[Decimal]:
    """This amount with some of the printed taxes and charges added, for a page that prints no figure of the last total."""
    sums = {_number(target)}
    for extra in [_number(f) for f in fields if _tax_line(f) or f.kind == "number" and CHARGES.search(_says(f)) and _number(f)][:8]:
        sums |= {s + extra for s in sums}
    return sums


def _compare_words(label: Field, items: list[Field], figures: str, spoken: str, page: Page, everywhere: set[Decimal],
                   sums: set[Decimal] = frozenset(), part: bool = False) -> list[Finding]:
    """sums: what the words may also mean. part: they are about money received, and the figures are a total."""
    (said, paise), number = amount_in_words(spoken), abs(parse_number(figures))  # words have no minus sign
    if said == number:
        return [_result(items, True, f"The words say the same amount as the figures {brief(figures)}.")]
    if not paise and abs(said - number) < 1 or paise and number == int(number) and abs(said - number) < 1:
        return []  # the words or the figures leave out the paise
    if said in everywhere or said in sums:
        return []  # the words are about another amount on the page
    if number and said / number in (1000, 100_000, 10_000_000):
        return []  # a column "in lakhs" says 5.00 for five lakh

    def fits(texts: list[str]) -> bool:
        spoken_too = amount_in_words(texts[-1])
        return len(texts) == 2 and spoken_too is not None and spoken_too[0] == parse_number(texts[0])
    doubt = _otherwise(items, page, fits)
    if not doubt and any((heard := _amount_at_the_end(line)) and heard == number for line in page.seen):
        doubt = "The text reader reads other words there, and they fit."
    if not doubt and is_hindi(spoken):
        doubt = "But one Hindi number word can easily be read as another one."
    if not doubt and any(f.derived == "joined" for f in items):
        doubt = "But the label of one of these is not certain."
    if not doubt and part:
        doubt = "But only a part of it may have been paid."
    detail = f"The figures say {brief(figures)}, but the words say {brief(spoken)}, which is {said}."
    return [_result(items, False, detail, {"left_label": items[0].label, "left": figures, "right_label": "In words", "right": brief(spoken)}, doubt)]


def _amount_at_the_end(line: str) -> Decimal | None:
    parts = line.split()
    for start in range(max(0, len(parts) - 20), len(parts) - 1):
        if said := amount_in_words(" ".join(parts[start:])):
            return said[0]
    return None


# --- quantity x rate = amount ---

QTY = re.compile(r"(?:qty|quantity|nos|pcs|pieces|मात्रा)")
RATE = re.compile(r"(?:(?:unit )?(?:rate|price)|(?:rate|price) (?:per|each)(?: (?:unit|piece|pc|item))?|दर)(?: (?:rs|inr|₹))?")
AMOUNT = re.compile(r"(?:line )?(?:amount|value|total|राशि|रकम)(?: (?:rs|inr|₹))?")
HARMLESS = re.compile(r"(?:s[lr]? ?no|serial(?: no)?|no|hsn(?: ?sac)?(?: code)?|sac|code|item code)")
# Reasons why a line may cost something else than quantity x rate, if they stand in this line
EXCUSE = re.compile(rf"{DISCOUNT.pattern}|\b(?:off|offer|free|scheme|rebate|concession|combo|promo\w*|coupon|dozen|making charges?|wastage|incl\w*|छूट)\b")
# The same elsewhere on the page. There the words must be about prices (_reduced)
REDUCED = re.compile(rf"{DISCOUNT.pattern}|\b(?:discounted|off|offer|scheme|rebate|concession|combo|promo\w*|coupon|dozen|making charges?|wastage|छूट)\b")
PRICES = re.compile(r"\b(?:prices?|rates?|mrp|amounts?|items?|goods|products?)\b")
FREE_PIECE = re.compile(r"\b(?:buy|get)\b.*\bfree\b|\bfree (?:items?|pieces?|pcs|goods|qty|quantity)\b|\b(?:items?|pieces?|pcs) free\b")
TAX_INCLUDED = re.compile(r"(?=.*\bincl\w*\b)(?=.*\b(?:tax|taxes|gst|vat|prices?|rates?|mrp)\b)")
TAX_RATES = [Decimal(r) for r in ("0.25", "1", "1.5", "2.5", "3", "5", "6", "9", "10", "12", "14", "15", "18", "20", "28", "40")]
TILL = re.compile(r"(\d{1,4}(?:\.\d{1,3})?)\s*[xX×@]\s*@?\s*((?:rs\.?|₹)?\s*\d[\d,.]*(?:/-)?)", re.I)


@dataclass(frozen=True)
class _Row:
    quantity: str
    rate: str
    items: tuple[Field, ...]  # the amount is the last one

    @property
    def amount(self) -> str:
        return self.items[-1].value


def _bill_rows(fields: list[Field]) -> list[_Row]:
    rows, groups = [], {}
    for f in fields:
        if f.column and f.label_sure and f.kind == "number":
            groups.setdefault((f.quote, item_of(f)), []).append(f)
    for (quote, item), cells in groups.items():
        named = {}
        for f in cells:
            top = " ".join(words(f.column))
            for role, pattern in (("quantity", QTY), ("rate", RATE), ("amount", AMOUNT), (None, HARMLESS)):
                if pattern.fullmatch(top):
                    named.setdefault(role, []).append(f)
                    break
            else:
                named.setdefault("strange", []).append(f)  # such as a discount, a tax or a weight
        if "strange" in named or any(len(named.get(r, ())) != 1 for r in ("quantity", "rate", "amount")) or is_total(item):
            continue
        # A number in the line that belongs to no column could be a discount
        printed = [w for w in (quote or "").replace("|", " ").split() if re.search(r"\d", w)]
        if len(printed) > len(cells) + sum(bool(re.search(r"\d", w)) for w in item.split()) or "%" in (quote or ""):
            continue
        ordered = [named[r][0] for r in ("quantity", "rate", "amount")]
        rows.append(_Row(ordered[0].value, ordered[1].value, tuple(ordered)))
    for f, below in zip(fields, fields[1:]):  # a till prints "4 x 95.00" and the amount alone on the next line
        till = TILL.fullmatch((f.quote or "").strip())
        if till and parse_number(till[2]) is not None and below.quote == below.value and parse_number(below.value) is not None:
            rows.append(_Row(till[1], till[2], (f, below)))
    return rows


def _half_digit(text: str) -> Decimal:
    """A weight such as 0.35 may have been rounded. A whole number of pieces was counted."""
    places = re.search(r"\.(\d+)\D*$", text)
    return Decimal(1).scaleb(-len(places[1])) / 2 if places else Decimal(0)


def _makes(quantity: str, rate: str, amount: str) -> str | None:
    """"yes", "near" if rounding can explain it, or "no". None if a number is unclear."""
    q, r, a = map(parse_number, (quantity, rate, amount))
    if None in (q, r, a) or q <= 0 or r <= 0 or a <= 0:
        return None
    if q * r == a:
        return "yes"
    rounded = _step(amount) if _step(amount) == ONE else Decimal("0.05")
    return "near" if abs(q * r - a) <= rounded + q * _step(rate) / 2 + r * _half_digit(quantity) else "no"


def _lines_of_a_bill(fields: list[Field], page: Page) -> list[Finding]:
    found, wrong, right = [], [], 0
    rows = _bill_rows(fields)
    for row in rows:
        result = _makes(row.quantity, row.rate, row.amount)
        if result == "yes":
            right += 1
            found.append(_result(list(row.items), True, f"{row.quantity} x {row.rate} = {row.amount}."))
        elif result == "no":
            product_ = parse_number(row.quantity) * parse_number(row.rate)

            def fits(texts: list[str], row=row) -> bool:
                quantity, rate = texts[:2] if len(texts) == 3 else (row.quantity, row.rate)
                return _makes(quantity, rate, texts[-1]) == "yes"
            doubt = _otherwise(list(row.items), page, fits)
            if not doubt and product_ in page.numbers and parse_number(row.amount) not in page.numbers:
                doubt = f"The text reader reads {product_} on the page, and that fits."
            if doubt:
                right += 1
            wrong.append((row, product_, doubt))
    open_ = sum(not doubt for *_, doubt in wrong)
    for row, product_, doubt in wrong:
        items, why = list(row.items), None
        detail = f"{row.quantity} x {row.rate} = {product_}, but the amount says {row.amount}."
        # The other lines show how this bill counts. If they do not fit either, or none was read, its lines follow another rule.
        if not doubt:
            if said := _reduced(row, page):
                why = f'The page says "{brief(said)}", which can explain it.'
            elif _total_wants(product_, row, rows, fields):
                pass
            elif not right:
                why = "No other line shows how this bill counts."
            elif open_ > max(1, right // 2):
                why = "Other lines do not fit either, so this bill seems to count in another way."
            elif _tax_inside(product_, parse_number(row.amount)):
                why = "It fits if tax is added in this line."
        if why:
            found.append(_noted(items, f"{detail} {why}"))
            continue
        if not doubt and not _total_wants(product_, row, rows, fields):
            doubt = _other_price(product_, parse_number(row.amount))
        found.append(_result(items, False, detail, {"left_label": "Quantity x rate", "left": str(product_), "right_label": row.items[-1].label,
                                                    "right": row.amount}, doubt))
    return found


def _reduced(row: _Row, page: Page) -> str | None:
    """The line of the page that gives a reason why this line costs something else: the line itself, one that names its item, or one
    about prices. "Free delivery" and "Weekly off: Monday" are none."""
    own = row.items[0].quote or ""
    if EXCUSE.search(" ".join(words(own))):
        return own
    name = {w for w in words(item_of(row.items[0])) if len(w) > 2 and w.isalpha()}
    for line in page.lines:
        said = words(line)
        text = " ".join(said)
        if TAX_INCLUDED.search(text) or FREE_PIECE.search(text):
            return line
        if REDUCED.search(text):
            numbers = {w for w in line.replace("|", " ").split() if re.search(r"\d", w)}
            if name & set(said) or PRICES.search(text) or "%" in line or len(numbers) == 1 and len(said) <= 6:
                return line  # the last one is a line such as "Less discount | 20"
    return None


def _total_wants(product: Decimal, row: _Row, rows: list[_Row], fields: list[Field]) -> bool:
    """Do all the lines add up to a printed total only with quantity x rate in this line? Then the printed amount is surely wrong."""
    amounts = [parse_number(r.amount) for r in rows if r is not row]
    totals = {_number(f) for f in fields if f.kind == "number" and f.label_sure and not f.column and (is_total(_says(f)) or GOODS.search(_says(f)))}
    return None not in amounts and sum(amounts) + product in totals and sum(amounts) + parse_number(row.amount) not in totals


def _other_price(product: Decimal, amount: Decimal) -> str | None:
    """A plain reason that nobody printed. Then a person must look, but it is not called a mistake."""
    if amount < product:
        return "But it may be sold below the printed rate, or the rate may be for a pack, such as 100 g or a dozen."
    times = round(amount / product)
    if times > 1 and abs(amount - times * product) <= Decimal("0.05"):
        return f"But that is exactly {times} times as much, so it may count packs of {times}, or nights or persons."
    return None


def _tax_inside(net: Decimal, amount: Decimal) -> bool:
    """Is the amount the product with a usual tax added?"""
    return any(abs(net * (100 + rate) / 100 - amount) <= ONE for rate in TAX_RATES)


# --- a weekday and its date ---

DAYS = ("mon(?:day)?|सोमवार", "tue(?:s(?:day)?)?|मंगलवार", "wed(?:nesday)?|बुधवार", "thu(?:r(?:s(?:day)?)?)?|गुरुवार|गुरूवार|बृहस्पतिवार|वीरवार",
        "fri(?:day)?|शुक्रवार", "sat(?:urday)?|शनिवार", "sun(?:day)?|रविवार|इतवार")
DAY_NAMES = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
DAY = "|".join(DAYS)


def _weekday(text: str) -> int | None:
    return next((n for n, day in enumerate(DAYS) if re.fullmatch(rf"(?:{day})\.?", tidy(text))), None)


def _day_beside(text: str, when: str) -> int | None:
    """The weekday that stands directly before this date in the text, or in brackets behind it."""
    text, when = tidy(text), re.escape(tidy(when))
    found = {_weekday(m) for m in re.findall(rf"^\(?({DAY})[.,)]*\s+(?:the\s+)?{when}$", text)}
    # In a sentence, a point ends it, except after "Sat.", and "every Sunday" is about no date
    found |= {_weekday(m) for m, dot in re.findall(rf"(?<!every )(?<!each )(?<!\S)\(?({DAY})(\.?)[,)]*\s+(?:the\s+)?{when}(?!\d)", text) if not dot or len(m) <= 5}
    found |= {_weekday(m) for m in re.findall(rf"(?<!\S){when},?\s*\(({DAY})\)", text)}
    found |= {_weekday(m) for m in re.findall(rf"^{when},?\s+({DAY})\.?$", text)}
    return found.pop() if len(found) == 1 else None


def _split_day(text: str) -> tuple[str, str] | None:
    """"Monday 2022-09-05" or "05/09/2022 (Monday)": the date in it, and the whole text."""
    text = " ".join(text.split())
    before = re.fullmatch(rf"\(?(?:{DAY})[.,)]*\s+(?:the\s+)?(.+)", text, re.I)
    behind = re.fullmatch(rf"(.+?),?\s*\(?(?:{DAY})\.?\)?", text, re.I)
    return next(((m[1], text) for m in (before, behind) if m and possible_dates(m[1])), None)


def _day_first(fields: list[Field]) -> bool:
    """Does another date of the page show that it writes the day first?"""
    texts = [tidy(split[0] if (split := _split_day(f.value)) else f.value).strip(" .,;") for f in fields]
    return any((m := ALL_NUMBERS.fullmatch(t)) and int(m[1]) > 12 and int(m[2]) <= 12 for t in texts)


def _meant(when: str, day_first: bool) -> set[date]:
    dates = {d for d in possible_dates(when) or () if EARLIEST_YEAR <= d.year <= LATEST_YEAR}
    numbers = ALL_NUMBERS.fullmatch(tidy(when).strip(" .,;"))
    if day_first and numbers:
        dates = {d for d in dates if d.day == int(numbers[1]) and d.month == int(numbers[2])}
    return dates


def _weekdays(fields: list[Field], page: Page) -> list[Finding]:
    found, day_first = [], _day_first(fields)
    dates = [f for f in fields if f.kind == "date" and f.label_sure]
    for at, f in enumerate(fields):
        if split := _split_day(f.value):
            found += _compare_day([f], _day_beside(split[1], split[0]), split[0], day_first, page)
        elif f in dates:
            found += _compare_day([f], _day_beside(f.quote or "", f.value), f.value, day_first, page)
        elif f.label_sure and (day := _weekday(f.value)) is not None and "day" in words(f.label):
            name = [w for w in words(f.label) if w != "day"]  # "Exam day | Friday" beside "Exam date | 6 September 2023"
            own = [g for g in fields[max(0, at - 1):at + 2] if g in dates and "date" in words(g.label) and [w for w in words(g.label) if w != "date"] == name]
            if len(own) == 1:
                found += _compare_day([f, own[0]], day, own[0].value, day_first, page)
    return found


def _compare_day(items: list[Field], day: int | None, when: str, day_first: bool, page: Page) -> list[Finding]:
    dates = _meant(when, day_first)
    if day is None or not dates:
        return []
    if any(d.weekday() == day for d in dates):
        return [_result(items, True, f"{when} is a {DAY_NAMES[day]}.")] if len(dates) == 1 else []
    real = {d.weekday() for d in dates}
    if len(real) != 1:
        return []  # nobody knows which date is meant
    right = DAY_NAMES[min(real)]
    doubt = None
    for text in (*(t for f in items for t in page.other.get(f.key, ())), *page.seen):
        split = _split_day(text)
        other_day = _day_beside(text, split[0] if split else when)
        other = _meant(split[0] if split else when, day_first)
        if split is None and other_day is None and text not in page.seen:  # only the date was read again
            other_day, other = day, _meant(text, day_first)
        if other_day is not None and any(d.weekday() == other_day for d in other) and (split is None or other & dates or text not in page.seen):
            doubt = f"But it may also be read as {brief(text)}, and that fits."
            break
    return [_result(items, False, f"{when} is a {right}, not a {DAY_NAMES[day]}.",
                    {"left_label": "Printed weekday", "left": DAY_NAMES[day], "right_label": "Weekday of the date", "right": right}, doubt)]


# --- tax ---

GST = r"gst|cgst|sgst|utgst|igst|vat"
TAX = re.compile(rf"\b(?:{GST}|tax)\b")
NOT_THIS_TAX = re.compile(r"\b(?:income|professional|service|tds|tcs|property|road|before|after|without|excl\w*|incl\w*|total|taxable|deduct\w*|no|number)\b")
PERCENT = re.compile(r"(\d{1,2}(?:\.\d{1,3})?)\s*%")
TAXABLE = re.compile(r"\btaxable\b|\b(?:before|without|excluding) (?:tax|gst|vat)\b")
GOODS = re.compile(r"\b(?:sub ?totals?|subttl|(?:goods|items?) (?:total|value)|(?:total|value) of (?:goods|items))\b")
CHARGES = re.compile(r"\b(?:service|servis|freight|delivery|packing|shipping|carriage|cartage|transport|insurance)\b")
ROUNDING = re.compile(r"\bround\w*\b")
# Words that say that the tax is inside the prices or is not due on everything
SPECIAL = re.compile(rf"{TAX_INCLUDED.pattern}|\b(?:exempt\w*|nil rated|zero rated|non taxable|reverse charge|composition (?:scheme|dealer|levy|taxable))\b")


def _taxes(fields: list[Field], page: Page) -> list[Finding]:
    found, fitting = _rate_times_base(fields, page)
    return [*_two_halves(fields, page, fitting), *found]


def _tax_line(f: Field) -> bool:
    says = _says(f)
    return f.kind == "number" and f.label_sure and bool(TAX.search(says)) and not NOT_THIS_TAX.search(says) and (_number(f) or 0) > 0


def _two_halves(fields: list[Field], page: Page, fitting: set[str]) -> list[Finding]:
    """CGST and SGST are always the two equal halves of one tax. If one of them fits its rate, only the other one is wrong."""
    pairs: dict[tuple, dict[str, list[Field]]] = {}
    for f in fields:
        half = re.findall(r"\b(cgst|sgst|utgst)\b", _says(f))
        if len(half) == 1 and _tax_line(f) and not (f.column and re.search(r"\brate\b|%", tidy(f.column))):
            rest = tuple(w for w in words(f.label) if w not in ("cgst", "sgst", "utgst"))
            pairs.setdefault(rest, {}).setdefault("c" if half[0] == "cgst" else "s", []).append(f)
    found = []
    for pair in pairs.values():
        if {k: len(v) for k, v in pair.items()} != {"c": 1, "s": 1}:
            continue
        items = [pair["c"][0], pair["s"][0]]

        def fits(texts: list[str]) -> bool:
            left, right = map(parse_number, texts)
            return None not in (left, right) and abs(left - right) <= (ONE if ONE in map(_step, texts) else Decimal("0.05"))
        texts = [f.value for f in items]
        if fits(texts):
            if _number(items[0]) == _number(items[1]):
                found.append(_result(items, True, "CGST and SGST are equal."))
            continue
        fit = [f for f in items if f.key in fitting]
        blamed = [f for f in items if f not in fit] if len(fit) == 1 else items
        detail = f"{items[0].label} is {texts[0]}, but {items[1].label} is {texts[1]}. These two must be equal."
        if len(fit) == 1:
            detail += f" {fit[0].label} fits its rate."
        found.append(_result(blamed, False, detail,
                             {"left_label": items[0].label, "left": texts[0], "right_label": items[1].label, "right": texts[1]},
                             _otherwise(items, page, fits)))
    return found


def _rate_times_base(fields: list[Field], page: Page) -> tuple[list[Finding], set[str]]:
    """"Goods total", then "GST 12%", then the amount to pay. The tax must be added to the goods to give what is to pay: that shows that it
    is not inside the prices, and which amount it belongs to. Also gives the keys of the taxes that fit their rate."""
    lines = [f for f in fields if f.kind == "number" and f.label_sure and _number(f) is not None]
    taxes = [f for f in lines if _tax_line(f) and not f.column]
    if not taxes or any(len(PERCENT.findall(f.label)) != 1 for f in taxes):
        return [], set()
    first, last = lines.index(taxes[0]), lines.index(taxes[-1])
    start = next((i for i in range(first - 1, -1, -1) if TAXABLE.search(_says(lines[i])) or GOODS.search(_says(lines[i]))), None)
    if start is None or not lines[last + 1:]:
        return [], set()
    base = lines[start]
    end = next((i for i in range(last + 1, len(lines)) if is_total(_says(lines[i])) and not GOODS.search(_says(lines[i]))), None)
    if end is None:
        return [], set()
    between = [f for f in lines[start + 1:end] if f not in taxes]
    if any(not (CHARGES.search(_says(f)) or ROUNDING.search(_says(f))) for f in between):
        return [], set()  # a discount, an advance or something unknown
    charges = [f for f in between if CHARGES.search(_says(f))]
    total, extra = _number(lines[end]), sum(map(_number, between))
    added = _number(base) + sum(map(_number, taxes)) + extra
    adds_up = abs(added - total) < (ONE if total == int(total) else Decimal("0.05"))
    groups: dict[Decimal, list[Field]] = {}
    for f in taxes:
        groups.setdefault(Decimal(PERCENT.findall(f.label)[0]), []).append(f)
    kinds = [re.search(rf"\b(?:{GST}|tax)\b", _says(f))[0] for f in taxes]
    if len(groups) > 1 or len(set(kinds)) != len(kinds):
        return [], set()  # several rates: each of them belongs to only a part of the goods
    found, fitting = [], set()
    halves = [f for f in taxes if re.search(r"\b(?:cgst|sgst|utgst)\b", _says(f))]
    amounts = [n for row in _bill_rows(fields) if (n := parse_number(row.amount)) is not None]
    misfits = []
    for f in taxes:
        items, rate = [base, f], Decimal(PERCENT.findall(f.label)[0])
        carried = [sum(map(_number, chosen)) for chosen in ([], charges, *([c] for c in charges))]

        def fits(texts: list[str]) -> bool:
            net, tax = map(parse_number, texts)
            if net is None or tax is None:
                return False
            near = (ONE if _step(texts[1]) == ONE else Decimal("0.1")) + _step(texts[0]) * rate / 200
            return any(abs((net + more) * rate / 100 - tax) <= near for more in carried)
        texts = [base.value, f.value]
        should = (_number(base) * rate / 100).quantize(CENT)
        if fits(texts):
            fitting.add(f.key)
            if abs(should - _number(f)) <= CENT:
                found.append(_result(items, True, f"{rate}% of {base.value} is {f.value}."))
            continue
        if not adds_up or _in_the_price(_number(base) + extra, total, _number(f), rate):
            continue
        detail = f"{rate}% of {base.value} is {should}, but {f.label} says {f.value}."
        if said := next((line for line in page.lines if SPECIAL.search(" ".join(words(line)))), None):
            misfits.append((f, _noted(items, f'{detail} The page says "{brief(said)}", which can explain it.')))
            continue
        doubt = _otherwise(items, page, fits)
        if not doubt and should in page.numbers and _number(f) not in page.numbers:
            doubt = f"The text reader reads {should} on the page, and that fits."
        if not doubt and _number(f) < should and (not amounts or _part_of(amounts, _number(f) * 100 / rate, 100 / rate)):
            doubt = "But perhaps the tax is not due on all of the goods."
        misfits.append((f, _result(items, False, detail, {"left_label": f"{rate}% of {base.label}", "left": str(should), "right_label": f.label,
                                                         "right": f.value}, doubt)))
    # If the other half fits, the taxable amount is right, and _two_halves names the wrong half
    return found + [m for f, m in misfits if f not in halves or not any(h.key in fitting for h in halves)], fitting


def _in_the_price(net: Decimal, total: Decimal, tax: Decimal, rate: Decimal) -> bool:
    """Is it the tax that is contained in one of these amounts?"""
    return any(abs(amount * rate / (100 + rate) - tax) <= ONE for amount in (net, total)) and abs(net * rate / 100 - tax) > ONE


def _part_of(amounts: list[Decimal], wanted: Decimal, near: Decimal) -> bool:
    """Do some of these amounts, but not all, add up to about this much?"""
    sums = {Decimal(0)}
    for amount in amounts[:12]:
        sums |= {s + amount for s in sums}
    return len(amounts) > 12 or any(s and abs(s - wanted) <= near * CENT * 10 for s in sums)
