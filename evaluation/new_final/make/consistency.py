"""Looks for every mistake that can be seen on a page, using only the finished truth entry.

This checks the test set itself. It was written apart from the page maker: it does not use its links, its word
lists or its recipe, and it knows nothing about Kasauti. Every mistake it finds must be a listed one, and every
listed mistake with evidence must be found. build_set.py refuses to write a set that fails.
"""
import re
from datetime import date
from decimal import Decimal
from itertools import combinations

from .matcher import as_date, as_number

# For each kind of page, its dates from first to last. Dates in one group belong to the same moment.
TIMELINES = (
    (("birth_date",), ("admission_date",), ("graduation_date",), ("issue_date",)),
    (("letter_date",), ("reply_by", "reply_by_again"), ("event_date",)),
    (("notice_date",), ("last_date", "last_date_again"), ("meeting_date",)),
    (("signed_on",), ("start_date",), ("end_date",)),
    (("period_start",), ("period_end",), ("bill_date",), ("due_date", "slip_due")),
    (("joined",), ("paid_on",)),
)
MENTIONED_TWICE = {
    "names_differ": (("name", "name_again"), ("recipient", "greeting_name"), ("party_one", "party_one_signature"),
                     ("party_two", "party_two_signature")),
    "deadlines_conflict": (("reply_by", "reply_by_again"), ("last_date", "last_date_again"), ("due_date", "slip_due")),
    "amounts_conflict": (("fee", "fee_again"), ("rent", "rent_again"), ("price", "price_total"), ("fine", "fine_again"),
                         ("total", "slip_total")),
    "period_differs": (("notice_period", "notice_period_again"),),
    "account_differs": (("account", "slip_account"),),
}
IN_WORDS = (("total", "total_words"), ("net", "net_words"), ("rent", "rent_words"))
WEEKDAYS = (("event_date", "event_weekday"), ("meeting_date", "meeting_weekday"))
YOUNGEST = {"admission_date": 14, "graduation_date": 15}
DAY_NAMES = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
MONTH_NAMES = ("january february march april may june july august september october november december").split()
SMALL = {word: n for n, word in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen "
    "eighteen nineteen".split())} | {word: 10 * n for n, word in enumerate(
        "twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)}
LARGE = {"hundred": 100, "thousand": 1000, "lakh": 100_000, "crore": 10_000_000}


def words_to_number(text: str) -> int:
    """'Rupees Two Lakh Fifty Thousand only' is 250000. An unknown word is an error."""
    total = part = 0
    for word in text.lower().removeprefix("rupees ").removesuffix(" only").split():
        if word in SMALL:
            part += SMALL[word]
        elif word == "hundred":
            part *= 100
        else:
            total, part = total + part * LARGE[word], 0
    return total + part


def _person(text: str) -> list[str]:
    parts = text.replace(".", "").split()
    return parts[1:] if parts[0] in ("Mr", "Ms", "श्री", "सुश्री", "श्रीमती") else parts


def find(truth: dict) -> list[tuple[str, set[str]]]:
    """(kind of mistake, ids of the values it is between) for everything that is wrong on the page or in the typed file."""
    values = {v["id"]: v for v in truth["values"]}
    text = {i: v["text"] for i, v in values.items()}
    found: list[tuple[str, set[str]]] = []

    def number(i) -> Decimal:
        value = as_number(text[i])
        if value is None:
            raise ValueError(f"{truth['id']}: {i} is not a number: {text[i]}")
        return value

    def check(kind, ok, *ids):
        if not ok:
            found.append((kind, set(ids)))

    def like(pattern) -> list[str]:
        return [i for i in values if re.fullmatch(pattern, i)]

    def total(kind, parts, result):
        if parts and result in values and all(p in values for p in parts):
            check(kind, sum(map(number, parts)) == number(result), *parts, result)

    # Dates. Years, months and days are compared as they are printed, so impossible days are compared too.
    days = {}
    for i, v in values.items():
        if v["kind"] == "date":
            days[i] = tuple(map(int, v["meaning"].split("-")))
            shown = as_date(v["text"])
            if shown is None or (shown[0] % 100, *shown[1:]) != (days[i][0] % 100, *days[i][1:]):
                raise ValueError(f"{truth['id']}: {i} is printed as {v['text']} but means {v['meaning']}")
            check("impossible_date", _real(days[i]), i)
    for line in TIMELINES:
        for early, late in combinations(line, 2):
            for a in early:
                for b in late:
                    if a in days and b in days:
                        check("reversed_dates", days[a] <= days[b], a, b)
    for i, youngest in YOUNGEST.items():
        if "birth_date" in days and i in days:
            age = days[i][0] - days["birth_date"][0] - (days[i][1:] < days["birth_date"][1:])
            check("age_impossible", youngest <= age <= 80, "birth_date", i)
    for i, name in WEEKDAYS:
        if name in values:
            check("wrong_weekday", _real(days[i]) and DAY_NAMES[date(*days[i]).weekday()] == text[name].lower(), i, name)
    if "paid_on" in days:  # the title of a salary slip names its month
        month, year = re.search(r" for (\w+) (\d{4})", " ".join(truth["page_text"])).groups()
        check("wrong_month", days["paid_on"][:2] == (int(year), MONTH_NAMES.index(month.lower()) + 1), "paid_on")

    # Sums
    parts = like(r"part\d+")
    for part in parts:
        total("total_wrong", like(rf"{part}_(theory|practical)"), part)
        for limit in (part.replace("part", "max"), "max_both"):
            if limit in values:
                check("above_max", number(part) <= number(limit), part, limit)
        for half in ("theory", "practical"):
            if f"{part}_{half}" in values:
                check("above_max", number(f"{part}_{half}") <= number(f"max_{half}"), f"{part}_{half}", f"max_{half}")
    total("total_wrong", parts, "total")
    total("total_wrong", like(r"max\d+"), "total_max")
    total("total_wrong", ["max_theory", "max_practical"], "max_both")
    if "max_both" in values:
        check("total_wrong", number("max_both") * len(parts) == number("total_max"), "max_both", "total_max")
    if "total_max" in values:
        check("above_max", number("total") <= number("total_max"), "total", "total_max")
    if "cgst" in values:  # a bill with a rebate and two half taxes
        total("total_wrong", like(r"amount\d+"), "subtotal")
        check("total_wrong", number("subtotal") - number("discount") + number("cgst") + number("sgst") == number("total"),
              "subtotal", "discount", "cgst", "sgst", "total")
        for half in ("cgst", "sgst"):
            percent = Decimal(re.search(r"([\d.]+)%", values[half]["label"])[1])
            check("tax_wrong", ((number("subtotal") - number("discount")) * percent / 100).quantize(Decimal("0.01")) == number(half),
                  "subtotal", "discount", half)
    elif "subtotal" in values:
        total("total_wrong", like(r"amount\d+"), "subtotal")
        total("total_wrong", like(r"subtotal|tax|freight"), "total")
        percent = Decimal(re.search(r"(\d+)%", values["tax"]["label"])[1])
        check("tax_wrong", (number("subtotal") * percent / 100).quantize(Decimal("0.01")) == number("tax"), "subtotal", "tax")
    else:
        total("total_wrong", like(r"amount\d+"), "total")
    total("total_wrong", like(r"head\d+"), "total")
    total("total_wrong", like(r"(use|fixed)_charge|arrears"), "total")
    total("total_wrong", ["reading_start", "used"], "reading_end")
    total("change_wrong", ["total", "change"], "given")
    total("total_wrong", like(r"earning\d+"), "gross")
    total("total_wrong", like(r"cut\d+"), "cuts")
    total("total_wrong", ["net", "cuts"], "gross")
    total("total_wrong", like(r"stage\d+"), "price_total")
    for i in like(r"amount\d+"):
        n = i.removeprefix("amount")
        check("line_amount_wrong", number(f"quantity{n}") * number(f"rate{n}") == number(i), f"quantity{n}", f"rate{n}", i)

    # The same detail given twice
    for kind, pairs in MENTIONED_TWICE.items():
        for a, b in pairs:
            if a not in values or b not in values:
                continue
            if kind == "names_differ":
                left, right = _person(text[a]), _person(text[b])
                same = left == right or (b == "greeting_name" and right == left[-1:])  # Dear Ms. Naidu
            elif values[a]["kind"] == "date":
                same = days[a] == days[b]
            else:
                same = number(a) == number(b) if values[a]["kind"] == "number" else text[a] == text[b]
            check(kind, same, a, b)
    for figure, words in IN_WORDS:
        if words in values:
            check("words_differ", words_to_number(text[words]) == number(figure), figure, words)

    if truth["typed_file"]:
        row = truth["typed_file"]["row"]
        check("typed_mark_differs", Decimal(row["marks"]) == number("total"), "total")
        check("typed_name_differs", row["name"] == text["name"], "name")
        check("typed_roll_differs", row["roll_number"] == text["roll_number"], "roll_number")
        check("typed_maximum_differs", Decimal(row["out_of"]) == number("total_max"), "total_max")
    return found


def _real(day) -> bool:
    try:
        return bool(date(*day))
    except ValueError:
        return False


def wrong_with(truth: dict) -> list[str]:
    """Mistakes on the page that are not listed, and listed mistakes that are not on the page."""
    found, listed = find(truth), truth["problems"]

    def belongs(ids, problem, kind):
        return kind == problem["type"] and ids <= set(problem["values"])

    wrong = [f"{truth['id']}: {kind} between {', '.join(sorted(ids))} is not listed" for kind, ids in found
             if not any(belongs(ids, p, kind) for p in listed)]
    for p in listed:
        if (p["where"] != "none") != any(belongs(ids, p, kind) for kind, ids in found):
            wrong.append(f"{truth['id']}: {p['type']} is listed with evidence '{p['where']}', but the page says otherwise")
    return wrong
