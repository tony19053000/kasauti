"""Amounts written in words: English and Hindi, counted in thousands, lakhs and crores.

Strict on purpose. One word that is not known, or words in an order that makes no amount ("One Five Eight"), give None, and then
nothing is compared."""
import re
from decimal import Decimal

from .tools import words

UNITS = {w: n for n, w in enumerate("one two three four five six seven eight nine".split(), 1)}
TEENS = {w: n for n, w in enumerate("ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split(), 10)} | {"ninteen": 19}
TENS = {w: n * 10 for n, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)} | {"fourty": 40, "ninty": 90}
# Every Hindi number below 100 has a word of its own. Common ways of writing it stand together. Written without the dot below a letter.
_HINDI = """एक|दो|तीन|चार|पांच|छह छः छ छै|सात|आठ|नौ|दस
ग्यारह|बारह|तेरह|चौदह|पंद्रह पन्द्रह|सोलह|सत्रह सतरह|अठारह अट्ठारह|उन्नीस|बीस
इक्कीस|बाईस बाइस|तेईस तेइस|चौबीस|पच्चीस|छब्बीस|सत्ताईस सत्ताइस|अट्ठाईस अट्ठाइस अठाईस अठाइस|उनतीस उन्तीस|तीस
इकतीस इकत्तीस|बत्तीस|तैंतीस तेंतीस|चौंतीस चौतीस|पैंतीस|छत्तीस|सैंतीस|अडतीस|उनतालीस उन्तालीस|चालीस
इकतालीस|बयालीस बियालीस|तैंतालीस तेतालीस|चौवालीस चवालीस|पैंतालीस|छियालीस छयालीस|सैंतालीस|अडतालीस|उनचास उन्चास|पचास
इक्यावन|बावन|तिरपन तिरेपन|चौवन चौअन|पचपन|छप्पन|सत्तावन|अट्ठावन अठावन|उनसठ|साठ
इकसठ|बासठ|तिरसठ तिरेसठ|चौंसठ चौसठ|पैंसठ|छियासठ छयासठ|सडसठ|अडसठ|उनहत्तर उनहतर|सत्तर
इकहत्तर|बहत्तर|तिहत्तर|चौहत्तर|पचहत्तर|छिहत्तर|सतहत्तर|अठहत्तर|उनासी उन्यासी|अस्सी
इक्यासी|बयासी|तिरासी|चौरासी|पचासी|छियासी|सत्तासी सतासी|अट्ठासी अठासी|नवासी|नब्बे
इक्यानवे इक्यानबे|बानवे बानबे|तिरानवे तिरानबे|चौरानवे चौरानबे|पचानवे पंचानवे पचानबे पंचानबे|छियानवे छियानबे|सत्तानवे सत्तानबे|अट्ठानवे अठानवे अट्ठानबे अठानबे|निन्यानवे निन्यानबे"""
HINDI = {w: n for n, ways in enumerate(_HINDI.replace("\n", "|").split("|"), 1) for w in ways.split()}
SCALES = ((10_000_000, {"crore", "crores", "करोड"}), (100_000, {"lakh", "lakhs", "lac", "lacs", "लाख"}), (1000, {"thousand", "thousands", "हजार"}))
HUNDRED = {"hundred", "hundreds", "सौ"}
MONEY = {"rupees", "rupee", "rs", "inr", "indian", "रुपये", "रुपए", "रूपये", "रूपए", "रुपया", "रु", "रू"}
AROUND = MONEY | {"only", "marks", "मात्र", "केवल", "अंक"}
PAISE = {"paise", "paisa", "पैसे", "पैसा"}
AND = {"and", "और", "एवं"}


def _tokens(text: str | None) -> list[str]:
    """Hindi without the dot below a letter and with one sign for a nasal sound, because both are written in two ways."""
    return [w.replace("\u093c", "") for w in words((text or "").replace("\u0901", "\u0902"))]


def _small(said: list[str]) -> int | None:
    """1 to 99."""
    if len(said) == 1:
        return next((group[said[0]] for group in (UNITS, TEENS, TENS, HINDI) if said[0] in group), None)
    if len(said) == 2 and said[0] in TENS and said[1] in UNITS:
        return TENS[said[0]] + UNITS[said[1]]
    return None


def _below_thousand(said: list[str], most: int = 9) -> int | None:
    """most: how many hundreds there may be. "Twelve hundred" is right only if nothing larger was said."""
    at = [i for i, w in enumerate(said) if w in HUNDRED]
    if not at:
        return _small(said)
    head, rest = said[:at[0]], said[at[0] + 1:]
    if rest[:1] and rest[0] in AND:
        rest = rest[1:] or ["?"]
    many = 1 if head == ["a"] else _small(head)
    more = _small(rest) if rest else 0
    return None if many is None or many > most or more is None else many * 100 + more


def _whole(said: list[str]) -> int | None:
    if said in (["zero"], ["शून्य"]):
        return 0
    total, larger = 0, False
    for scale, names in SCALES:
        at = [i for i, w in enumerate(said) if w in names]
        if not at:
            continue
        head, said = said[:at[0]], said[at[0] + 1:]
        # "One hundred twenty thousand" is fine if nothing larger was said. Otherwise at most 99 of each.
        many = 1 if head == ["a"] else _small(head) if larger else _below_thousand(head)
        if many is None:
            return None
        total, larger = total + many * scale, True
        if not said:
            return total
        if said[0] in AND:
            said = said[1:]
    rest = _below_thousand(said, 9 if larger else 99)
    return None if rest is None else total + rest


def amount_in_words(text: str | None) -> tuple[Decimal, bool] | None:
    """The amount, and whether the words also say the paise. None if these are not certainly the words of one amount."""
    said = _tokens(text)
    while said and said[0] in AROUND:
        said = said[1:]
    while said and said[-1] in AROUND:
        said = said[:-1]
    paise = [i for i, w in enumerate(said) if w in PAISE]
    if len(paise) > 1:
        return None
    if not paise:
        whole = _whole(said)
        return None if whole is None else (Decimal(whole), False)
    at = paise[0]
    if at == len(said) - 1:  # "... and fifty paise". Where the rupees end must be said by a word
        cut = max((i for i, w in enumerate(said[:at]) if w in AND | MONEY), default=None)
        if cut is None:
            return None
        rupees, part = said[:cut], said[cut + 1:at]
    else:                    # "... and paise fifty"
        rupees, part = said[:at], said[at + 1:]
    while rupees and rupees[-1] in AND | MONEY:
        rupees = rupees[:-1]
    whole, small = _whole(rupees), 0 if part in (["zero"], ["शून्य"]) else _small(part)
    return None if whole is None or small is None else (whole + Decimal(small) / 100, True)


def is_hindi(text: str | None) -> bool:
    return bool(re.search("[\u0900-\u097f]", text or ""))
