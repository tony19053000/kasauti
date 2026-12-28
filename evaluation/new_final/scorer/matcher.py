"""Compares what was read with the truth. Written separately from the engine's own comparison code.

same_meaning  "right", "partial" or "wrong" for one value. One different digit or letter is wrong, and so are added
              words that change an amount. "partial" means nothing is changed, but something harmless is missing or
              added. It never counts as right.
pair_up       decides which printed value each reading is about. Only the label, the key and the quoted line decide.
              The value itself is never used, because a wrong value could then find another detail that has it.
"""
import itertools
import re
import unicodedata
from dataclasses import dataclass
from decimal import Decimal
from functools import lru_cache

MONTHS = {name: i // 2 + 1 for i, name in enumerate(
    "january jan february feb march mar april apr may may june jun july jul august aug september sep october oct "
    "november nov december dec".split())} | {"sept": 9}
TITLES = {"mr", "mrs", "ms", "miss", "shri", "smt", "dr"}


@lru_cache(100_000)  # the same words are compared by every method
def plain(text) -> str:
    """Same characters, small letters, single spaces, ordinary digits."""
    text = unicodedata.normalize("NFKC", str(text)).casefold()
    text = "".join(str(unicodedata.decimal(ch, ch)) for ch in text)
    return " ".join(text.replace("’", "'").replace("–", "-").replace("—", "-").split())


def as_number(text) -> Decimal | None:
    text = re.sub(r"^(₹|rs\.?|inr|rupees|rp\.?|idr)\s*", "", plain(text))
    text = re.sub(r"\s*(/-|/=|rupees|only)$", "", text)
    if re.fullmatch(r"-?[1-9]\d{0,2}(\.\d{3})+", text):  # 60.000 is sixty thousand; 2.00 is two
        return Decimal(text.replace(".", ""))
    if not re.fullmatch(r"-?(\d+|\d{1,3}(,\d{2,3})+)(\.\d+)?", text):
        return None
    return Decimal(text.replace(",", ""))


def as_date(text) -> tuple[int, int, int] | None:
    """(year, month, day), day first as in India. Impossible days are kept, so 31 June still matches 31/06."""
    text = re.sub(r"(\d)(st|nd|rd|th)\b", r"\1", plain(text)).strip(" .,")
    parts = [p for p in re.split(r"[\s,./-]+", text) if p and p != "of"]
    if len(parts) != 3:
        return None
    if parts[0] in MONTHS:
        month, day, year = MONTHS[parts[0]], parts[1], parts[2]
    elif parts[1] in MONTHS:
        day, month, year = parts[0], MONTHS[parts[1]], parts[2]
    elif len(parts[0]) == 4:
        year, month, day = parts
    else:
        day, month, year = parts
    if not all(str(p).isdigit() for p in (day, month, year)) or len(str(year)) not in (2, 4):
        return None
    return int(year) + (2000 if len(str(year)) == 2 else 0), int(month), int(day)


def tokens(text) -> list[str]:
    """Words and numbers. A point or comma between digits stays, so 1.5 and 15 differ."""
    return re.findall(r"\d+(?:[.,]\d+)*|[^\W\d_]+(?:[\u0900-\u097f]+)*", plain(text))


def _name(text) -> list[str]:
    parts = tokens(text)
    return parts[1:] if len(parts) > 1 and parts[0] in TITLES else parts


def _inside(short: list[str], long: list[str]) -> bool:
    return bool(short) and any(long[i:i + len(short)] == short for i in range(len(long) - len(short) + 1))


# What may stand beside a number without changing it. "1,750 lakh" or "1,750, corrected to 1,570" is another amount.
BESIDE_NUMBER = re.compile(r"\s*(/|out of|of)\s*\d+(\.\d+)?|\s*(units?|kl|readings?|marks?|points?|inr|rs\.?|rupees)( only)?")


def _number_with_more(printed: str, read: str) -> str:
    left = re.match(r"(₹|rs\.?|inr|rupees)?\s*[\d,]*\d(\.\d+)?", plain(read))
    if not left or as_number(left[0]) != as_number(printed):
        return "wrong"
    return "partial" if BESIDE_NUMBER.fullmatch(plain(read)[left.end():]) else "wrong"


def _date_with_more(true, read: str) -> str:
    """A range that starts with this date, such as '1 May 2025 to 31 May 2025'."""
    text = plain(read)
    for more in re.finditer(r",?\s+(to|until|till|-)\s+", text):
        if as_date(text[:more.start()]) == true and as_date(text[more.end():]):
            return "partial"
    return "wrong"


def same_meaning(kind: str, printed: str, read: str, meaning: str | None = None, also=()) -> str:
    """meaning is the true year-month-day of a printed date."""
    if plain(printed) == plain(read) or any(plain(a) == plain(read) for a in also):
        return "right"
    if kind == "number":
        left, right = as_number(printed), as_number(read)
        if right is not None and right in map(as_number, also):
            return "right"
        if right is None:
            return _number_with_more(printed, read)
        return "right" if left == right else "wrong"
    if kind == "date":
        true = tuple(map(int, meaning.split("-"))) if meaning else as_date(printed)
        if as_date(read) is None:
            return _date_with_more(true, read)
        return "right" if true == as_date(read) else "wrong"
    if kind == "id":
        squeeze = [re.sub(r"\s", "", plain(t)) for t in (printed, read)]
        return "right" if squeeze[0] == squeeze[1] else "wrong"
    if kind == "name":
        return "right" if _name(printed) == _name(read) else "wrong"
    left, right = tokens(printed), tokens(read)
    if left == right:
        return "right"
    # Only for ordinary text: part of an address or a sentence, with no word or digit changed.
    return "partial" if _inside(left, right) or _inside(right, left) else "wrong"


# --- which printed value is this reading about? ---

SAME_WORD = {"no": "number", "num": "number", "dob": "birth", "born": "birth", "max": "maximum", "mark": "marks", "qty": "quantity",
             "obtained": "marks", "scored": "marks", "secured": "marks", "awarded": "marks", "score": "marks", "amt": "amount",
             "examination": "exam", "q": "question", "name": "name", "signatory": "signed", "signature": "signed"}
EMPTY_WORDS = {"of", "the", "in", "at", "a", "an", "for", "and", "is", "s", "का", "की", "के"}  # not "by", "on" or "to": Issued by, Issued on
GOOD_LABEL = 0.6  # at least this much of the wording must be shared
HINDI = "\u0900-\u097f"
# Vowel signs are not "word characters" to Python, so they are named here: a Hindi word stays one word. Not the dandas.
BETWEEN_WORDS = r"(?:(?![\u0900-\u0963\u0971-\u097f])[_\W]|[\u0964\u0965\u0970])+"


def _spelled(text: str) -> str:
    """One spelling for Hindi words that are written two ways: हिन्दी and हिंदी, अंग्रेज़ी and अंग्रेजी, माँ and मां."""
    text = text.replace("\u200c", "").replace("\u200d", "")  # an invisible joiner does not end a word
    text = unicodedata.normalize("NFD", text).replace("\u093c", "").replace("\u0901", "\u0902")
    return unicodedata.normalize("NFC", re.sub(r"[ङञणनम]\u094d(?=[\u0915-\u0939])", "\u0902", text))


@lru_cache(100_000)
def label_words(text) -> frozenset[str]:
    text = re.sub(r"([a-z])(\d)", r"\1 \2", re.sub(BETWEEN_WORDS, " ", _spelled(plain(text))))
    text = text.replace("out of", "maximum").replace("full marks", "maximum")
    text = text.replace(_spelled("अधिकतम अंक"), "maximum").replace(_spelled("पूर्णांक"), "maximum")
    words = {SAME_WORD.get(x, x) for x in text.split()}
    return frozenset(words - EMPTY_WORDS or words)


def alike(a: frozenset, b: frozenset) -> float:
    return 2 * len(a & b) / (len(a) + len(b)) if a and b else 0.0


@dataclass(frozen=True)
class Pair:
    read: int               # position in the list of readings
    truth: str | None       # id of the printed value, or None
    result: str             # right, partial, wrong, ambiguous (more than one printed value fits) or unmatched (none fits)
    possible: bool = False  # for ambiguous and unmatched: could this be a correct copy of something on the page?


def _fits(words: frozenset, truths: list[dict]) -> dict[str, float]:
    """The printed values whose wording fits, with how well. A maximum is never the same detail as a mark."""
    def fit_one(name):
        return alike(words, name) if ("maximum" in words) == ("maximum" in name) else 0.0
    fit = {t["id"]: max(fit_one(label_words(n)) for n in (t["label"], *t["names"])) for t in truths}
    return {id: round(f, 3) for id, f in fit.items() if f >= GOOD_LABEL}


def _best(fit: dict[str, float]) -> set[str]:
    return {id for id, f in fit.items() if f == max(fit.values())}


# --- labels in two languages, such as "Name / नाम" ---

MARKS = r"[/|\\()\[\]\n:=–—]|\s-\s*|\s*-\s"  # what stands between two wordings of one label


def _script(text: str) -> str:
    """"h" Hindi letters only, "e" other letters only, "he" both, "" no letters."""
    return ("h" if re.search(f"[{HINDI}]", text) else "") + ("e" if re.search("[a-z]", text, re.I) else "")


def _translated(text: str) -> list[str] | None:
    """The Hindi wording and the other one, if a mark keeps them cleanly apart."""
    pieces = [(_script(p), p.strip()) for p in re.split(MARKS, text)]
    if {s for s, _ in pieces} - {""} != {"h", "e"}:
        return None
    return [" ".join(p for s, p in pieces if s == wanted) for wanted in "he"]


def _sides(text: str) -> tuple[list[str], bool]:
    """The label once in each language, and whether a mark shows that these are two wordings of one thing."""
    if _script(text) != "he":
        return [], False
    if whole := _translated(text):
        return whole, True
    # "Biology, प्राप्तांक / Awarded": the row and the column are each worded in their own way
    parts = [_translated(part) or [part.strip()] for part in text.split(",")]
    if any(len(p) > 1 for p in parts):
        return list(dict.fromkeys(", ".join(chosen) for chosen in itertools.islice(itertools.product(*parts), 16))), True
    # "नाम Name", "नाम, Name": nothing shows where one wording ends
    words = re.split(BETWEEN_WORDS, plain(text))
    return [" ".join(w for w in words if _script(w) == wanted) for wanted in "he"], False


def _named(text: str, truths: list[dict]) -> tuple[dict[str, float], bool]:
    """_fits for a label that may be in two languages. True: its two wordings name different printed values."""
    whole = _fits(label_words(text), truths)
    sides, marked = _sides(str(text))
    # "विद्यालय / For": the whole label drops "for" as an empty word, so it cannot be called exact before both sides are seen
    lost = any(set(plain(side).split()) <= EMPTY_WORDS for side in sides)
    if len(_best(whole)) == 1 and max(whole.values()) == 1 and not lost:
        return whole, False
    fits = [f for side in sides if (f := _fits(label_words(side), truths))]
    if not fits or not marked and len(fits) < 2:  # without a mark both wordings must be known
        return whole, False
    if common := set.intersection(*map(_best, fits)):
        return {id: max(f.get(id, 0) for f in fits) for id in common}, False
    if marked or all(max(f.values()) == 1 for f in fits):
        return {id: f[id] for f in fits for id in _best(f)}, True
    return whole, False  # "Science, पूर्णांक" is a row and a column, not two wordings


def named_by(read: dict, truths: list[dict]) -> tuple[set[str], float]:
    """The printed values this reading may be about, and how clearly it says so. One value means it is identified.

    An exact label decides. Otherwise the label and the key must point to the same value, and the quoted line may
    settle what they leave open: a cell labelled "Rate" in the row "Cotton towel 5 185".
    """
    (label, contradicts), (key, key_contradicts) = _named(read["label"], truths), _named(read["key"], truths)
    if contradicts:  # nothing else may settle this: the label says two different things
        return set(label), 0.0
    key = {} if key_contradicts else key
    by_label, by_key = _best(label), _best(key)
    if len(by_label) == 1 and max(label.values()) == 1:
        return by_label, 1.0
    left = by_label & by_key or by_label | by_key
    strength = max([*label.values(), *key.values()], default=0.0)
    if len(left) != 1:
        quote = plain(read.get("quote") or "").replace(plain(read["value"]), " ")
        quote = " ".join(x for x in re.sub(r"[_\W]+", " ", quote).split() if not x.isdigit())
        by_quote = _fits(label_words(f"{read['label']} {quote}"), [t for t in truths if not left or t["id"] in left])
        if quote and by_quote:
            left, strength = _best(by_quote), max(by_quote.values())
    return left, strength


def pair_up(readings: list[dict], truths: list[dict], page_text: list[str]) -> list[Pair]:
    """readings: key, label, value, quote. Each printed value is used at most once."""
    by_id = {t["id"]: t for t in truths}
    words_on_page = tokens(" ".join(page_text))
    named = [named_by(r, truths) for r in readings]

    def result(i, id):
        t = by_id[id]
        return same_meaning(t["kind"], t["text"], readings[i]["value"], t.get("meaning"), t.get("also", ()))

    # Several readings may name the same value. The clearest one is taken. If equally clear ones differ, none is.
    owner: dict[str, int] = {}
    for id in by_id:
        claims = [i for i, (ids, _) in enumerate(named) if ids == {id}]
        top = [i for i in claims if named[i][1] == max(named[c][1] for c in claims)]
        if len({plain(readings[i]["value"]) for i in top}) == 1:
            owner[id] = top[0]

    pairs = []
    for i, (ids, _) in enumerate(named):
        if not ids:
            pairs.append(Pair(i, None, "unmatched", _inside(tokens(readings[i]["value"]), words_on_page)))
        elif len(ids) == 1 and owner.get(id := next(iter(ids))) == i:
            pairs.append(Pair(i, id, result(i, id)))
        else:
            pairs.append(Pair(i, None, "ambiguous", any(result(i, id) == "right" for id in ids)))
    return pairs
