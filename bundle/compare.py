"""Compares the same details across documents. Pure code: it reads the finished results, and never changes them.

It never says which document is right. A difference is called a problem only if the documents certainly belong together,
both labels certainly mean the same, and both values were accepted or read the same twice. Every other difference is shown as
"check", with the reason, or as "cannot_tell" if it is only
unknown what a label means, or every paper has its own such number."""
import re
from dataclasses import dataclass, replace
from datetime import date
from difflib import SequenceMatcher
from itertools import combinations

from kasauti.tools import GAP, PARTLY, TITLES, parse_number, possible_dates, same_value, similar_names, tidy, unreadable, words

from .meanings import MEANINGS, ORDER, Meaning, meaning_of

FOLDED = 9       # the weight of a difference that says nothing. It is still in the list
LONG_NUMBER = 5  # a shorter roll number, such as 14, belongs to many people
OUTCOMES = ("differs", "check", "agrees", "single", "cannot_tell")
ABOUT_WHOM = ("name", "birth_date", "father", "mother", "guardian")  # a difference here may mean another person: always worth a look
RESPECT = TITLES | {"shri", "sri", "shrimati", "kumari", "km", "sh", "late", "er", "adv", "capt", "col", "श्री", "श्रीमती", "कुमारी"}
NUMERIC = re.compile(r"(\d{1,2})([/.-])(\d{1,2})\2(\d{4})")
DAY_FIRST = re.compile(r"\bdd\W*mm\b", re.I)
SHORTENED = re.compile(r"\b[^\W\d]{1,4}\.|\b[A-Z][a-z]?(?:[A-Z][a-z]{0,3})+\b|\b[A-Z]{2,5}\b")  # B.Com, BSc, MBA


@dataclass(frozen=True)
class Entry:
    """One value of one document."""
    doc: int
    meaning: Meaning
    group: int | None     # the wording of its label; None if it is not certain what the label means
    label: str
    value: str
    finding: dict
    doubt: str | None     # why the reading is not certain enough to call a difference a problem
    day_first: bool = False  # it is certain that this document writes 12/05/2003 for 12 May

    @property
    def firm(self) -> bool:
        return self.doubt is None and self.group is not None

    @property
    def readable(self) -> bool:
        return self.group is not None and not self.finding["unclear"]


def why_uncertain(finding: dict) -> str | None:
    """None if the value was accepted or read the same twice, and nothing speaks against that reading."""
    if finding["status"] == "accept":
        return None
    steps = finding["steps"]
    if finding["unclear"]:
        return "it is hard to read"
    if finding["suggestion"] and finding["suggestion"]["target"] != "Typed file":
        return "a closer look read it differently"
    if any(s["tool"] == "compare" and s["result"] == "disagrees" and s["source"] == "document" for s in steps):
        return "the document itself gives it in two ways"
    if "label of this value is not certain" in finding["reason"]:
        return "its label is not certain"
    if any(s["tool"] in ("zoom_in", "second_reader") and s["result"] == "disagrees" for s in steps) or any(
            s["detail"].startswith("The text reader saw") for s in steps):
        return "two readings of it differ"
    looks = [s for s in steps if s["tool"] == "zoom_in" and s["result"] == "agrees"]
    if not looks:
        return "it was read only once"
    return "it is partly hard to read" if all(s["detail"].startswith(PARTLY) for s in looks) else None


def bare_name(text: str) -> list[str]:
    """The words of a name without titles in front. At least one word remains."""
    parts = words(text)
    while len(parts) > 1 and parts[0] in RESPECT:
        parts = parts[1:]
    return parts


def near_numbers(a: str, b: str) -> bool:
    """One changed character, or two that changed places: what a typing mistake looks like."""
    left, right = "".join(words(a)), "".join(words(b))
    other = [(x, y) for x, y in zip(left, right) if x != y]
    return len(left) == len(right) and (len(other) == 1 or len(other) == 2 and other[0] == other[1][::-1])


def near_names(a: str, b: str) -> bool:
    """Every word is like its partner, as in a misspelling: Verma and Varma, but also Anita and Sunita. Ram and Shyam are not."""
    left, right = bare_name(a), bare_name(b)
    return len(left) == len(right) and all(SequenceMatcher(None, x, y, autojunk=False).ratio() >= 0.7 for x, y in zip(left, right))


def dates_of(value: str, day_first: bool = False) -> set[date] | None:
    found = possible_dates(value)
    numeric = NUMERIC.fullmatch(tidy(value))
    if day_first and numeric and found and len(found) > 1:
        return {d for d in found if d.day == int(numeric[1])} or found
    return found


def same(meaning: Meaning, a: str, b: str, day_first: tuple[bool, bool] = (False, False)) -> bool | None:
    """True, False, or None if they may be the same. None is neither a match nor a difference."""
    if unreadable(a) or unreadable(b) or meaning.kind in ("name", "id") and GAP.search(a + b):
        return None
    if tidy(a) == tidy(b):
        return True
    left, right = words(a), words(b)
    if meaning.kind == "name":
        titles = [{w for w in part if w in TITLES} for part in (left, right)]
        plain = [sorted(bare_name(t)) for t in (a, b)]
        if plain[0] == plain[1]:  # a title or another order of the words changes nothing, but Mr. and Ms. are two people
            return None if all(titles) and titles[0] != titles[1] else True
        return None if same_value("name", " ".join(bare_name(a)), " ".join(bare_name(b))) is not False else False
    if meaning.kind == "date":
        years = [re.fullmatch(r"(?:19|20)\d\d", tidy(t)) for t in (a, b)]
        if any(years):
            other = dates_of(b if years[0] else a)
            return False if all(years) else None if not other or int(tidy(a if years[0] else b)) in {d.year for d in other} else False
        one, two = (NUMERIC.fullmatch(tidy(t)) for t in (a, b))
        if one and two and [int(one[n]) for n in (1, 3, 4)] == [int(two[n]) for n in (1, 3, 4)]:
            return True  # 05/03/2004 and 05-03-2004: the same, whichever order it uses
        first, second = dates_of(a, day_first[0]), dates_of(b, day_first[1])
        # Indian documents write the day first. Beside a date with only one meaning, 12/05/2003 is read as 12 May.
        if first and second and first != second and 1 in (len(first), len(second)):
            if dates_of(a, True) == dates_of(b, True):
                return True
            return None if first & second else False  # 05/12/2003 beside 12 May: perhaps only swapped
        if not first or not second:
            return None if first is None or second is None or first == second else False
        return True if first == second and len(first) == 1 else None if first & second else False
    if meaning.kind == "number":
        return None if parse_number(a) is None or parse_number(b) is None else same_value("number", a, b)
    if meaning.kind == "id":
        if left == right:
            return True  # NC-2021-04586 and NC 2021 04586
        return None if "".join(left).lstrip("0") == "".join(right).lstrip("0") else False  # 014 and 14
    result = same_value(meaning.kind, a, b)
    if result is not False:
        return result
    if set(left) <= set(right) or set(right) <= set(left) or SHORTENED.search(a) or SHORTENED.search(b) or (
            len(left) == len(right) and all(x == y or similar_names(x, y) for x, y in zip(left, right))):
        return None  # a shorter wording, an abbreviation or a slip in a long text
    return False


def alike(a: Entry, b: Entry) -> bool | None:
    return same(a.meaning, a.value, b.value, (a.day_first, b.day_first))


def why_not_sure(a: Entry, b: Entry) -> str:
    for e in (a, b) if a.meaning.kind == "date" else ():
        found = dates_of(e.value, e.day_first)
        if found and len(found) > 1:
            first = dates_of(e.value, True)
            return f"{e.value} could be {' or '.join(f'{d.day} {d:%B}' for d in sorted(found, key=lambda d: d not in first))}."
    return "Kasauti cannot tell whether this means the same."


def writes_day_first(result: dict) -> bool:
    """One date such as 25/06/2021 shows how the whole document writes its dates."""
    return any((m := NUMERIC.fullmatch(tidy(f["answer"]))) and int(m[1]) > 12 for f in result["findings"] if f["answer"])


def entries_of(results: list[dict | None], skip: set[int]) -> dict[str, list[Entry]]:
    """The comparable details, by meaning. skip: copies of a file that is already there."""
    found: dict[str, list[Entry]] = {m.key: [] for m in MEANINGS}
    for doc, result in enumerate(results):
        if not result or doc in skip:
            continue
        own: dict[str, list[Entry]] = {}
        day_first = writes_day_first(result)
        for finding in result["findings"]:
            known = meaning_of(finding["label"] or "", result["document"]["type"], finding["answer"]) if finding["answer"] and finding["field_keys"] else None
            if known:
                own.setdefault(known[0].key, []).append(Entry(doc, *known, finding["label"], finding["answer"], finding, why_uncertain(finding),
                                                              day_first or bool(DAY_FIRST.search(finding["label"]))))
        if "birth_date" in own and "name" in own and all(e.group is None for e in own["name"]):
            # A letter that gives a birth date gives the one of the person it is written to, if it names nobody else.
            own["name"] = [replace(e, group=0) if " ".join(words(e.label)) in ("dear", "to", "addressed to") else e for e in own["name"]]
        for key, entries in own.items():
            entries.sort(key=lambda e: (e.group is None, not e.firm, e.finding["status"] != "accept"))
            best, *rest = entries
            other = [e for e in rest if alike(best, e) is not True]
            if any(e.group is not None and alike(best, e) is False for e in other):
                best, *other = (replace(e, doubt=e.doubt or "the document gives more than one value for it") for e in (best, *other))
            found[key] += [best, *other]
    return found


# --- do the documents belong together? ---

@dataclass(frozen=True)
class Pair:
    answer: str               # "yes", "no", "conflict" (something speaks for it and something against it) or "unclear" (too little is known)
    reason: str
    agreed: tuple[str, ...] = ()
    against: tuple[str, ...] = ()  # what differs although the answer is yes


MAY = "The documents may belong to different people."


def _pair(entries: dict[str, list[Entry]], a: int, b: int, shown: list[str]) -> Pair:
    """Yes only if a number that belongs to one person agrees, or the full name and the birth date both agree. A father's name, an
    address or a name with initials never decides. What speaks against it is never ignored."""
    def both(key: str) -> tuple[Entry, Entry] | None:
        found = [next((e for e in entries[key] if e.doc == doc), None) for doc in (a, b)]
        return tuple(found) if all(e and e.readable for e in found) and found[0].group == found[1].group else None

    def compared(key: str) -> bool | None:
        pair = both(key)
        return alike(*pair) if pair else None

    where = f"{shown[a]} and {shown[b]}"
    school = compared("institution")
    numbers, other_numbers, open_numbers = [], [], []
    for meaning in MEANINGS:
        pair = both(meaning.key) if meaning.unique else None
        if not pair:
            continue
        result = alike(*pair)
        if result and len("".join(words(pair[0].value))) >= LONG_NUMBER and (meaning.key != "roll" or school):
            numbers.append(meaning)
        elif result is False and school is not False and meaning.key != "application":  # two schools give two numbers
            certain = all(e.firm for e in pair) and (meaning.key != "roll" or school)
            (other_numbers if certain else open_numbers).append(meaning)
    name, birth = both("name"), both("birth_date")
    same_name = alike(*name) if name else None
    full = bool(same_name) and all(sum(len(w) > 1 for w in bare_name(e.value)) >= 2 and all(len(w) > 1 for w in bare_name(e.value)) for e in name)
    near = same_name is False and near_names(name[0].value, name[1].value)
    another = same_name is False and not near and all(e.firm for e in name)
    same_birth = alike(*birth) if birth else None
    parents = [m for m in MEANINGS if m.key in ("father", "mother") and (p := both(m.key)) and alike(*p) is False and all(e.firm for e in p)
               and not similar_names(p[0].value, p[1].value)]
    against = [*(["date of birth"] if same_birth is False else []), *(m.label.lower() for m in parents)]
    said = f"{shown[a]} is about {name[0].value}, {shown[b]} is about {name[1].value}." if name else ""
    if numbers:
        number = numbers[0].label.lower()
        if other_numbers:
            return Pair("conflict", f"The {number} in {where} agrees, but the {other_numbers[0].label.lower()} differs. {MAY}")
        if same_name is False and not near:
            return Pair("conflict", f"{said} But the {number} agrees. {MAY}")
        if len(against) > 1 or against and (near or not name):  # one difference can be a mistake on the paper, two are too many
            return Pair("conflict", f"The {number} in {where} agrees, but the {_listed(against)} {'differ' if len(against) > 1 else 'differs'}. {MAY}")
        return Pair("yes", "", (*(["name"] if same_name else []), *(["birth_date"] if same_birth else []), *(m.key for m in numbers)), tuple(against))
    if another:
        return Pair("no", f"{said} {MAY}")
    if same_name and other_numbers and all(near_numbers(*(e.value for e in both(m.key))) for m in other_numbers):
        one, two = both(other_numbers[0].key)
        return Pair("conflict", f"The name in {where} is the same, but the {other_numbers[0].label.lower()} is {one.value} in one and {two.value} in the other. "
                                f"The number may be mistyped, or these are two different people.")
    if other_numbers:
        return Pair("no", f"The {other_numbers[0].label.lower()} in {where} differs. {MAY}")
    if near and same_birth is False:
        return Pair("no", f"{said} The birth dates differ too. {MAY}")
    if same_name and same_birth is False:
        return Pair("conflict", f"The name in {where} is the same, but the birth dates differ. This may be a mistake or two different people.")
    if same_birth is False:
        return Pair("conflict", f"The birth dates in {where} differ, and no number shows that they belong together. {MAY}")
    if same_name is False:
        return Pair("conflict", f"{said} No number shows that this is one person. {MAY}")
    if full and same_birth:
        if parents or open_numbers:
            what = [m.label.lower() for m in (*parents, *open_numbers)]
            return Pair("conflict", f"The name and the date of birth in {where} agree, but the {_listed(what)} {'differ' if len(what) > 1 else 'differs'}. {MAY}")
        return Pair("yes", "", ("name", "birth_date"))
    if same_birth and name:
        return Pair("unclear", f"The date of birth in {where} agrees, but {name[0].value} and {name[1].value} are not the same full name, so this may be two people.")
    if full:
        return Pair("unclear", f"Only the name agrees in {where}. Two people can have the same name.")
    return Pair("unclear", f"No detail shows for certain that {where} belong together.")


def _together(results, entries, shown: list[str], copies: dict[int, int]) -> tuple[dict, dict[int, int], dict[tuple[int, int], bool]]:
    """same_matter for the reply, the group of every document, and for every pair whether a difference may be called a problem."""
    read = [i for i, r in enumerate(results) if i not in copies and any(e.doc == i for group in entries.values() for e in group)]
    lost = [shown[i] for i in range(len(results)) if i not in copies and i not in read]
    group = {i: i for i in read}
    pairs = {(a, b): _pair(entries, a, b, shown) for a, b in combinations(read, 2)}
    for (a, b), pair in pairs.items():
        if pair.answer == "yes":
            old, new = group[b], group[a]
            group = {i: new if g == old else g for i, g in group.items()}
    allowed = {p: group[p[0]] == group[p[1]] and pair.answer in ("yes", "unclear") for p, pair in pairs.items()}
    groups: dict[int, list[int]] = {}
    for i in read:
        groups.setdefault(group[i], []).append(i)
    main = max(groups.values(), key=len, default=[])
    rank = {"no": 0, "conflict": 1, "unclear": 2, "yes": 3}
    if len(read) < 2:
        answer, reason = "unclear", "Fewer than two documents gave details that can be compared."
    elif len(groups) > 1:  # the strongest reason why one document stands apart
        worst = min((p for q, p in pairs.items() if group[q[0]] != group[q[1]]), key=lambda p: rank[p.answer])
        answer, reason = "no" if worst.answer == "no" else "unclear", worst.reason
        if len(main) > 1:
            parts = []
            for doc in (i for i in read if i not in main):
                why = min((p for q, p in pairs.items() if doc in q and set(q) - {doc} <= set(main)), key=lambda p: rank[p.answer])
                parts.append(f"{shown[doc]} does not certainly belong to the others. {why.reason}" if why.answer != "no" else f"{shown[doc]} does not fit the others. {why.reason}")
            reason = f"{_listed([shown[i] for i in main])} belong together. {' '.join(parts)}"
        reason += " So differences between them are not listed as problems."
    elif against := [p for p in pairs.values() if p.answer in ("no", "conflict")]:
        answer, reason = "unclear", min(against, key=lambda p: rank[p.answer]).reason
    else:
        proven = [set(p.agreed) for p in pairs.values() if p.answer == "yes"]
        keys = sorted(set.intersection(*proven) or set.union(*proven), key=ORDER.get)  # what agrees everywhere, if there is such a detail
        labels = [next(m.label for m in MEANINGS if m.key == k).lower() for k in keys]
        answer, reason = "yes", f"The documents belong together: the {_listed(labels)} {'agree' if len(labels) > 1 else 'agrees'}."
        if differs := list(dict.fromkeys(what for p in pairs.values() for what in p.against)):
            reason += f" But the {_listed(differs)} {'differ' if len(differs) > 1 else 'differs'}."
    if lost:
        reason += f" {_listed(lost)} gave no details that can be compared, so nothing is known about {'it' if len(lost) == 1 else 'them'}."
        answer = "unclear" if answer == "yes" else answer
    return {"answer": answer, "reason": reason, "groups": list(groups.values())}, group, allowed


# --- one finding for each detail ---

def _listed(names: list[str]) -> str:
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def _rightly_differs(meaning: Meaning, a: Entry, b: Entry, entries: dict[str, list[Entry]], results) -> str | None:
    """A reason why two documents of one person can rightly differ here, or None."""
    if meaning.varies == "no":
        return None
    if meaning.varies == "always":
        return "This can rightly differ, because people move." if meaning.key == "address" else "Every document can have its own."
    if meaning.key == "total" and all(re.search(r"mark|result|grade|score", results[e.doc]["document"]["type"], re.I) for e in (a, b)):
        return "The two can be about different examinations."

    def agree(key: str) -> bool:
        left, right = (next((e for e in entries[key] if e.doc == x.doc), None) for x in (a, b))
        return bool(left and right and left.readable and right.readable and left.group == right.group and alike(left, right))
    one_course = any(agree(m.key) for m in MEANINGS if m.unique and m is not meaning) or meaning.unique and agree("course") and agree("institution")
    return None if one_course else "The two can be about different courses or examinations."


def _finding(meaning: Meaning, found: list[Entry], entries, group: dict[int, int], allowed, results, shown: list[str], again: dict[int, int], strangers: set[int]) -> dict:
    docs = list(dict.fromkeys(e.doc for e in found))
    # Only documents that belong together can confirm or contradict each other. The others are shown, but do not count.
    sizes = {g: sum(group[d] == g for d in docs) for g in dict.fromkeys(group[d] for d in docs)}
    counted = [d for d in docs if sizes[group[d]] > 1]
    outsiders = [d for d in docs if d not in counted] if counted else []
    outcome, reason, action, most, support = "agrees", "", None, None, None
    problems: list[tuple[Entry, Entry]] = []
    checks: list[tuple[int, str]] = []
    outside: dict[int, str] = {}  # another value in a document that may belong to someone else. It never counts, but it is said
    for a, b in combinations(found, 2):
        if a.doc == b.doc or alike(a, b):
            continue
        result = alike(a, b)
        said = f"{shown[a.doc]} says {a.value}, {shown[b.doc]} says {b.value}."
        other_label = a.group is None or b.group is None or a.group != b.group
        own = meaning.varies == "always" and meaning.key != "address"  # every paper has its own: nothing to look at
        if counted and group[a.doc] != group[b.doc]:
            if a.doc in outsiders and b.doc in outsiders:
                continue  # each of them is compared with the documents that count
            e = a if a.doc in outsiders else b
            note = f"{shown[e.doc]} says {e.value}. It is not certain that this document belongs to the same person, so this may be a typing mistake " \
                   "or another person's document."
            outside.setdefault(e.doc, note)
            checks.append((FOLDED if own or other_label and meaning.key not in ABOUT_WHOM else 4, note))
        elif other_label:
            checks.append((2 if meaning.key in ABOUT_WHOM else FOLDED, f'{said} Kasauti cannot tell whether "{a.label}" and "{b.label}" mean the same.'))
        elif result is None:
            checks.append((3, f"{said} {why_not_sure(a, b)}"))
        elif not allowed.get((a.doc, b.doc)):
            checks.append((0, f"{said} It is not certain that these documents belong together."))
        elif a.doubt or b.doubt:
            weak = a if a.doubt else b
            checks.append((1, f"{said} But the reading in {shown[weak.doc]} is not certain: {weak.doubt}."))
        elif why := _rightly_differs(meaning, a, b, entries, results):
            checks.append((FOLDED if own else 2, f"{said} {why}"))
        else:
            problems.append((a, b))
    where = _listed([shown[d] for d in counted or docs])
    if len(docs) == 1:
        outcome, reason = "single", f"Only {where} gives this."
    elif problems:
        outcome = "differs"
        a, b = problems[0]
        reason = f"{shown[a.doc]} says {a.value}, {shown[b.doc]} says {b.value}."
        if swapped := next((e for e in (a, b) if meaning.kind == "date" and len(dates_of(e.value, e.day_first) or ()) > 1), None):
            day = next(iter(dates_of(swapped.value, True)))
            reason += f" {swapped.value} is read with the day first, as {day.day} {day:%B %Y}."
        if meaning.kind == "name" and similar_names(a.value, b.value):
            reason += " The spelling differs."
        most, support, why = _support([e for e in found if group[e.doc] == group[a.doc]], again)
        reason += why
        action = f"Look at the {meaning.label.lower()} in {where} and find out which one is right."
    elif checks:
        weight, reason = min(checks)
        outcome = "cannot_tell" if weight == FOLDED else "check"
        action = None if weight == FOLDED else f"Compare the {meaning.label.lower()} in {_listed([shown[d] for d in docs])} yourself."
    elif not counted:
        outcome, reason = "cannot_tell", f"{where} say the same, but it is not certain that these documents belong together."
    else:
        reason = f"{len(counted)} documents say the same."
        if weak := [e for e in found if e.doc in counted and (e.doubt or e.group is None)]:
            reason += f" In {_listed(list(dict.fromkeys(shown[e.doc] for e in weak)))} the reading or its label is not certain."
    reason += "".join(f" {note}" for note in outside.values() if note not in reason)
    if alone := [d for d in outsiders if d not in outside]:
        reason += f" {_listed([shown[d] for d in alone])} {'is' if len(alone) == 1 else 'are'} not counted here, because it is not certain that " \
                  f"{'it belongs' if len(alone) == 1 else 'they belong'} to the others."
    # For the page: this row is there only because of a document outside the main group, so it can be folded under that document.
    apart = [d for d in docs if d in strangers]
    if outcome in ("agrees", "differs") or any(alike(a, b) is not True for a, b in combinations([e for e in found if e.doc not in strangers], 2) if a.doc != b.doc):
        cause = None
    else:
        main = [e for e in found if e.doc not in strangers]
        cause = next((d for d in apart if any(alike(a, b) is not True for a in main for b in found if b.doc == d)), apart[0] if apart else None)
    return {
        "label": meaning.label, "kind": meaning.kind, "outcome": outcome,
        "values": [{"document": e.doc, "name": shown[e.doc], "label": e.label, "value": e.value, "status": e.finding["status"],
                    "box": next((p["box"] for p in e.finding["proof"] if p["box"]), None), "finding": e.finding["id"], "uncertain": e.doubt,
                    "counted": e.doc in counted, "outside": e.doc if e.doc in strangers else None}
                   for e in found],
        "reason": reason, "action": action, "most_say": most, "supported_by": support, "outside": cause,
    }


def second_pictures(results, copies: dict[int, int]) -> dict[int, int]:
    """Documents that look like another picture of an earlier one: the same type, and every detail that both have is the same, at
    least three. Two photos of one paper are one witness, so they never make a majority."""
    found: dict[int, int] = {}
    details = {i: {tidy(f["label"]): tidy(f["answer"]) for f in r["findings"] if f["label"] and f["answer"]} for i, r in enumerate(results) if r and i not in copies}
    for a, b in combinations(details, 2):
        if a in found or b in found or tidy(results[a]["document"]["type"]) != tidy(results[b]["document"]["type"]):
            continue
        shared = [details[a][k] == details[b][k] for k in details[a].keys() & details[b].keys()]
        if len(shared) >= 3 and all(shared):
            found[b] = a
    return found


def _support(found: list[Entry], again: dict[int, int]) -> tuple[str | None, str | None, str]:
    """What speaks for one of the values, among documents that belong together. It is never called the right one."""
    typed = {e.value for e in found if any(s["tool"] == "compare" and s["source"] == "typed_file" and s["result"] == "agrees" and s["confirms"]
                                           for s in e.finding["steps"])}
    if len(typed) == 1:
        value = typed.pop()
        return value, "typed_file", f" The typed file also says {value}."
    for entry in found:
        agree = {e.doc for e in found if alike(entry, e)}
        accepted = {again.get(e.doc, e.doc) for e in found if e.doc in agree and e.finding["status"] == "accept"}
        others = {e.doc for e in found} - agree
        if len(accepted) >= 2 and others and len(accepted) >= 2 * len(others):
            return entry.value, "most_documents", f" Most documents say {entry.value}. That does not prove that it is right."
    return None, None, ""


def compare(results: list[dict | None], names: list[str], copies: dict[int, int] | None = None) -> dict:
    """results: what investigate() gave for each document, or None if it failed. copies: files that were given twice, as
    {later: earlier}. They count once, because a picture always agrees with itself."""
    copies = copies or {}
    shown = [f"{n} (document {i + 1})" if names.count(n) > 1 else n for i, n in enumerate(names)]
    entries = entries_of(results, set(copies))
    matter, group, allowed = _together(results, entries, shown, copies)
    if copies:
        matter["reason"] += " " + " ".join(f"{shown[later]} is the same picture as {shown[earlier]}, so it counts only once."
                                           for later, earlier in copies.items())
    again = second_pictures(results, copies)
    if again:
        matter["reason"] += " " + " ".join(f"{shown[b]} may be another picture of the same paper as {shown[a]}." for b, a in again.items())
    main = max(matter["groups"], key=len, default=[])
    strangers = set(group) - set(main) if len(main) > 1 else set()  # without a group of at least two, nobody is outside
    across = [_finding(m, entries[m.key], entries, group, allowed, results, shown, again, strangers) for m in MEANINGS if entries[m.key]]
    across.sort(key=lambda f: OUTCOMES.index(f["outcome"]))  # inside one outcome, the order of the table stays
    return {"same_matter": matter, "across": across, "counts": {o: sum(f["outcome"] == o for f in across) for o in OUTCOMES}}
