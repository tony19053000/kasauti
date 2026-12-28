"""Turns Patram's plain lines ("label | value") into details. Labels, kinds and quoted lines are worked out here, in code.

Nothing is ever added: every value is a piece of text that Patram wrote. See gpu/PROBE_REPORT.md for what it really writes.
"""
import re
from dataclasses import dataclass, replace

from .links import (ADDRESSEE, BIRTH, CARD, CASH, CHANGE, CHARGE, DISCOUNT, GRADUATION, PERSON,
                    RECEIVED, REPLY, STUDENT, TOTAL, name_keys)
from .models import Field, Reading
from .tools import ABSENT, MAXIMUM, TITLES, parse_number, possible_dates, same_value, unmark, unreadable, words

MAX_DETAILS = 100
MAX_TEXT = 500
PROSE = 7  # a text with this many words is read as a sentence

TYPES = (  # the first wording found on the page decides
    ("Mark sheet", r"mark ?sheet|marks (?:summary|given|obtained)|statement of marks|answer booklet|report of performance|report card|roll n"),
    ("Pay slip", r"pay ?slip|pay advice|salary slip|wage slip"), ("Certificate", r"certificates?|certify"),
    ("Agreement", r"agreement|contract|deed|licence"), ("Bill", r"bill|invoice|receipt|cash and credit memo|usage statement"),
    ("Receipt", r"tunai|kembali(?:an)?|(?:cash|change) \d"), ("Letter", r"dear|yours"), ("Notice", r"notice"))
NUMBERED = re.compile(r"\b(?:no|number|id|code|entry|serial|account|roll|token|ref|reference|phone|mobile|pin)$")
DATED = re.compile(r"\b(?:dates?|dated|dob)\b")
MARKS = re.compile(r"\b(?:marks?|scored?|awarded|obtained|secured)\b")
COLUMN = re.compile(r"(?:line )?(?:amount|price|cost|rate|value|total|qty|quantity|marks?|scored?|awarded|राशि|रकम|मूल्य|कीमत|दर|मात्रा|अंक|प्राप्तांक|पूर्णांक)(?: \S+)?")
# The first and the other headings of a table. "Head | Added | Taken off" and "Entry | Detail" name columns and are no details.
FIRST_HEADING = re.compile(r"heads?|headings?|entry|entries|particulars?|items?|description|details?|fields?|subjects?|work|s[lr]? no|विवरण|मद|विषय")
OTHER_HEADING = re.compile(r"details?|information|as recorded|recorded|added|earned|earnings|deducted|deductions|taken off|credit|debit|theory|practical|written|oral|project"
                           r"|internal|external|both|grade|remarks?|विवरण")
NUMBERED_HINDI = re.compile(r"(?:^| )(?:संख्या|क्रमांक|अनुक्रमांक|नंबर|नं|सं|कोड)$")  # \b does not work between Hindi letters and vowel signs
ROLE = re.compile(r"(?:\w+ ){0,3}(?:principal|headmaster|headmistress|teacher|registrar|dean|secretary|director|manager|organiser|coordinator"
                  r"|treasurer|president|examiner|officer|landlord|tenant|occupant|owner|customer|provider|contractor"
                  r"|for the committee|controller of examinations)")
SIDE = re.compile(r"landlord|tenant|occupant|owner|customer|provider|contractor")  # also the label of a detail, not only a role
PARTY = re.compile(r"\b(?:landlord|tenant|occupant|owner|provider|contractor|client|principal|registrar|dean|teacher|controller|secretary"
                   r"|sender|donor|buyer|seller|signed|signature|signatory)\b")
PLACE = re.compile(r"\b(?:certificate|school|college|institute|university|polytechnic|academy)\b")  # never part of a person's name
CLOSING = re.compile(r"(?:yours (?:sincerely|faithfully|truly)|(?:(?:best|kind|warm) )?regards|with good wishes|sincerely)")
NOBODY = {"sir", "madam", "all", "parent", "parents", "student", "students", "customer", "member", "members", "team"}
DATE_LABEL = re.compile(r"\b(?:born|birth|dob|dated?|joined|admitted|began|commenced|completed|finished|graduated|issued|due|paid|credited)\b")
TEXT_LABEL = re.compile(r"(?:programme|program|course|degree|subject|class|standard|address|designation|post|role)")
PERSON_LABEL = re.compile(r"(?:holder|name|student|candidate|awarded to|presented to|recipient|to|customer|employee"
                          r"|(?:holder|student|pupil|candidate) s name)")
PAPER = re.compile(r"\b(?:booklet|slip|certificate|bill|memo|receipt|statement|report|form|copy|counterfoil|page|sheet)$")
ARTICLE = re.compile(r"(\D*[^\W\d_]{2}\D*)\s(\S*\d\S*)")
# "Members who paid must not pay Rs. 4,700", "last year the fee was Rs. 500": the sentence may speak of another time or case,
# so the label that our own code takes from it is never certain. Printed "label | value" lines are not affected.
OTHER_CASE = re.compile(r"\b(?:not|never|no longer|instead of|except|unless|previous|previously|earlier|former|formerly|last (?:year|month)|old|would|if"
                        r"|cannot|\w+n t)\b")
MONTH_NAMES = set("january february march april may june july august september october november december jan feb mar apr jun jul aug"
                  " sep sept oct nov dec".split())
WEEKDAY = re.compile(r"\b(?:mon|tues|wednes|thurs|fri|satur|sun)day$")
NEW_SENTENCE = re.compile(r"(?<=[^\W_]{3}[.?!])\s+(?=[^\W\d_a-z])|(?<=\d[.?!])\s+(?=[^\W\d_a-z])|(?<=/-\.)\s+|(?<=\)\.)\s+")
MONEY = re.compile(r"(?:₹|rs\.?|inr)\s*\d|\d/[-=]|\d\.\d\d$|\d,\d{3}", re.I)
NAMED = re.compile(r"\bcertify that ([^,(]+?)(?=,| born\b| has\b| of\b| studied\b| completed\b|$)", re.I)
IN_BRACKETS = re.compile(r"(?:\bbetween|\band|^)\s+([^,()]+?)\s*\((?:hereinafter )?(?:called )?the ([^()]+)\)", re.I)
SPOKEN_WORDS = re.compile(r"(?:(?:₹|rs\.?|inr)\s*)?\d[\d,.]*(?:/-)?\s*\((rupees [a-z -]+?(?: only)?)\)", re.I)
_COUNT = r"(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten|twelve|fifteen|thirty|sixty|ninety)"
_NAME = r"[A-Z][\w'’.-]*(?: (?:of|the|and|&)?\s?[A-Z][\w'’-]*)*"
# Periods, times and places in ordinary sentences, and whether the sentence itself says what they are. If it does not, the
# label is ours, so the value is shown but never accepted.
IN_TEXT = (
    (re.compile(rf"\b({_COUNT} (?:days?|weeks?|months?))(?:['’])?(?: of)?(?: (?:written|prior|clear|advance)){{0,2}} notice\b", re.I), "Notice period", True),
    (re.compile(rf"\b(?:handed(?: over)?|given|presented|issued|awarded) to ((?:[A-Z][\w'’.-]+ ){{1,3}}[A-Z][\w'’-]+)(?= in person| personally|[.,;]|$)"), "Handed to", True),
    (re.compile(r"\b(?:from|at) (\d{1,2}(?:[:.]\d\d)? ?[ap]\.?m\b\.?)", re.I), "Time", False),
    (re.compile(rf"\b(?:[Hh]eld|[Mm]eets?|[Tt]akes? place|will be)\b[^.;]*?\bat (?!Rs\b)({_NAME}(?:, [\w' ]{{3,25}})?)(?=[.;]|$)"), "Venue", False),
    (re.compile(rf"\b(?:house|flat|shop|property|premises|room|office|plot|land) at (\d[\w/-]* {_NAME}(?:, {_NAME})*)(?= (?:is|are|will|shall|has)\b)"), "Property", False))
ADDRESS = re.compile(rf"\d+[\w/-]*,? {_NAME}, {_NAME}")
ADDRESS_LABEL = re.compile(r"\b(?:address|desk|office|place|property|premises|residence|branch|venue|at|from|to)\b")
# What stands just before a date or an amount in a sentence, and the label it then gets. Otherwise its own words are the label.
BEFORE = tuple((re.compile(rf"\b(?:{pattern})$"), label) for pattern, label in (
    ("hear from you by", "Reply by"), (r"qualified(?: \w+)? on", "Qualified on"),
    ("born on", "Date of birth"), ("(?:course|studies) (?:began|begins|started) on|joined on|admitted on", "Course start"),
    (r"(?:completed|finished|graduated)(?: \w+)? on", "Completion date"), ("made on|signed on", "Made on"), ("dated", "Dated"),
    ("begins on|begin on|starts on|start on|from", "Starts on"), ("ends on|end on|finished by|until|till", "Ends on"),
    ("held on|meets on|takes place on|course on|week on|workshop on|camp on", "Event date"),
    ("close on|closes on", "Replies close on"), (r"last (?:date|day) (?:to|for) \w+(?: \w+)? is", "Last date for replies"),
    ("rent is|rent of", "Monthly rent"), ("deposit of|deposit is", "Deposit"), ("fee of|fee is", "Fee"),
    ("pay", "Amount to pay"), (r"price(?: for \w+ \w+)? (?:is|of)", "Agreed price")))


def _says(text: str | None) -> str:
    return " ".join(words(text))


def _is_name(text: str) -> bool:
    parts = text.split()
    return 0 < len(parts) <= 6 and not re.search(r"[\d:;/|()?]", text) and all(any(c.isalpha() for c in p) for p in parts)


def _titled(text: str) -> bool:
    return len(words(text)) > 1 and words(text)[0] in TITLES and _is_name(text)


def kind_of(label: str, value: str | None) -> str:
    """text, name, number, date or id, from the wording of the label and the form of the value."""
    says = _says(label)
    if not value:
        return "text"
    numbered = bool(NUMBERED.search(says) or NUMBERED_HINDI.search(says))
    if possible_dates(value) is not None and not numbered:
        return "date"
    if numbered and any(c.isdigit() for c in value) and len(value.split()) < 4:
        return "id"
    if parse_number(value) is not None:
        return "number"
    if any(c.isdigit() for c in value) and len(value.split()) < 4 and (DATED.search(says) or BIRTH.search(says)):
        return "date"  # a date in a form that Kasauti does not know: the checks then say so
    if "words" not in says.split() and len(value.split()) < 3 and (TOTAL.search(says) or MARKS.search(says)) and (
            value[0].isdigit() or _says(value) in ("ab", "abs", "absent")):
        return "number"  # such as 72* or AB
    person = PERSON.search(says) or RECEIVED.search(says) or ADDRESSEE.search(says) or STUDENT.match(says) or PARTY.search(says)
    return "name" if _titled(value) or person and _is_name(value) and not PLACE.search(_says(value)) else "text"


class _Lines:
    def __init__(self):
        self.fields: list[Field] = []
        self.loose: list[str] = []  # lines that give no detail
        self.orphans = 0            # numbers that belong to nothing: a table was not understood
        self.nameless = 0  # values without a label

    def add(self, label: str, value: str | None, quote: str, unclear: bool = False, column: str | None = None,
            sure: bool = True, derived: str | None = None) -> None:
        label = label.strip(" .:*#_-,") or "Detail"
        if value is not None:
            value = value.strip(" *") or None
        if value and not re.search(r"\b(?:mr|mrs|ms|dr|rs)\.$", value, re.I):
            value = value.rstrip(",;") or None
        if value is None or unreadable(value):
            value = None
        self.fields.append(Field("", label[:MAX_TEXT], value and value[:MAX_TEXT], kind_of(label, value), quote[:MAX_TEXT] or None,
                                 unclear=unclear, column=column and column[:MAX_TEXT] or None, label_sure=sure, derived=derived))

    def unlinked(self, value: str, quote: str, lost: bool = True) -> None:
        """A value whose row or column is lost. It is kept for a person to see, but never accepted (label_sure). As a text
        with its own label it never becomes part of a sum or a second mention of something."""
        self.orphans += lost  # lost: a table was not understood, so nobody can say which number is the total
        self.nameless += 1
        self.fields.append(Field("", f"Value without a label {self.nameless}", value[:MAX_TEXT], "text", quote[:MAX_TEXT], label_sure=False))

    # --- one line at a time ---

    def text(self, text: str, unclear: bool, label: str = "") -> None:
        """A line without a label of its own, or a sentence. Dates, amounts and names are taken from it. A line with a number
        never disappears: if nothing is known about it, it is kept without a label."""
        before = len(self.fields)
        if dear := re.match(r"dear\s+([^,:]+)", text, re.I):
            if _is_name(dear[1]) and _says(dear[1]) not in NOBODY and not set(words(dear[1])) <= NOBODY:
                self.add("Dear", dear[1], text, unclear, derived="sentence")
        elif len(text.split()) >= PROSE:
            for sentence in NEW_SENTENCE.split(text):
                self._sentence(sentence.strip(), unclear, alone=not label)
        elif not label and possible_dates(text) is not None:
            self.add("Date", text, text, unclear, derived="invented")
        elif not label and _titled(text):
            self.add("Addressed to", text, text, unclear, derived="invented")
        elif not label and self._closed() and _is_name(text):
            self.add("Signed by", text, text, unclear, derived="invented")
            self.loose.append(text)
        elif not label and ADDRESS.fullmatch(text):
            self.add("Address", text, text, unclear, derived="invented")
        elif not label and re.search(r"\d", text):
            self._short(text, unclear)
        if len(self.fields) == before:
            if label:
                self.add(label, text, f"{label} {text}", unclear)
            else:
                self.loose.append(text)

    def _closed(self) -> bool:
        """The line before was "Yours sincerely" or the like, so a name here is a signature."""
        return bool(self.loose) and bool(CLOSING.match(_says(self.loose[-1])))

    def _short(self, text: str, unclear: bool) -> None:
        """A few words with a number, such as "Certificate no. NI-20418" or "and graduated on 30 June 2021"."""
        found = re.fullmatch(r"(\D*[^\W\d_]\D*?)[\s:]+(\S*\d\S*)", text)
        if found and len(found[1].split()) <= 5 and possible_dates(found[2]) is None and (
                NUMBERED.search(_says(found[1])) or _is_amount(found[1]) and parse_number(found[2]) is not None):
            self.add(found[1], found[2], text, unclear, derived="joined")
        else:
            self._sentence(text, unclear, alone=True)

    def _sentence(self, text: str, unclear: bool, alone: bool) -> None:
        """alone: the sentence stands for itself, so a number in it that nobody understands is kept without a label."""
        first = len(self.fields)
        for found in NAMED.finditer(text):
            if _is_name(found[1]):
                self.add("Name", found[1], text, unclear, derived="sentence")
        for found in IN_BRACKETS.finditer(text):
            if _is_name(found[1]):
                self.add(found[2].capitalize(), found[1], text, unclear, derived="sentence")
        for found in SPOKEN_WORDS.finditer(text):  # "Rs. 17,000 (Rupees Seventeen Thousand only)"
            if label := self._label(text[:found.start()], False):
                self.add(f"{label} in words", found[1], text, unclear, derived="sentence")
        for pattern, label, said in IN_TEXT:
            for found in pattern.finditer(text):
                self.add(label, found[1], text, unclear, derived="sentence" if said else "invented")
        parts, start = text.split(), 0
        while start < len(parts):
            for size in (4, 3, 2, 1):
                value = " ".join(parts[start:start + size]).strip(" .,;:()")
                date = possible_dates(value) is not None
                if start + size <= len(parts) and (date or MONEY.search(value) and parse_number(value) is not None):
                    if label := self._label(" ".join(parts[:start]), date):
                        self.add(label, value, text, unclear, derived="sentence")
                    elif date:
                        self.add("Date", value, text, unclear, derived="invented")
                    else:
                        self.unlinked(value, text, lost=False)
                    start += size - 1
                    break
            start += 1
        own = self.fields[first:]
        kinds = [f.kind for f in own]
        other_case = bool(OTHER_CASE.search(_says(text)))
        self.fields[first:] = [replace(f, derived="made") if f.derived == "sentence" and (other_case or kinds.count(f.kind) > 1) else f
                               for f in own]
        if alone and not own and re.search(r"\d", re.sub(r"^\d+[.)]\s", "", text)):
            self.unlinked(text, text, lost=False)

    @staticmethod
    def _label(before: str, date: bool) -> str | None:
        """What the words in front of a date or an amount call it. None if they say nothing."""
        says = _says(before)
        says = WEEKDAY.sub("", says).strip()
        if date and says.endswith(" by") and re.search(r"\b(?:confirm|know|tell|reply|respond|answer|inform)\b", says):
            return "Reply by"
        if date and re.search(r"\bfrom .*\d.* to$", says):
            return "Ends on"
        for pattern, label in BEFORE:
            if pattern.search(says):
                return label
        own = says.split()[-4:]
        while any(re.search(r"\d", w) or w in MONTH_NAMES for w in own) or own and own[0] in (
                "the", "a", "an", "of", "and", "is", "to", "in", "on", "till", "until", "for", "at", "x"):
            own.pop(0)
        return " ".join(own).capitalize() if len("".join(own)) > 2 else None

    def pair(self, label: str, value: str | None, quote: str, unclear: bool, column: str | None = None) -> None:
        if value is None or unreadable(value):
            # Patram also writes "?" beside a heading or a sentence, which has no value to read.
            if parse_number(label) is not None:
                self.unlinked(label, quote)  # a cell of a table, without its row and column
                return
            if CLOSING.match(_says(label)):
                self.loose.append(label)
                return
            if ROLE.fullmatch(_says(label)) and self.fields and self.fields[-1].label == "Signed by":
                return  # the role of the person who signed
            title = len(label.split()) > 2 and all(w[:1].isupper() for w in label.split() if w[:1].isalpha())
            if len(label.split()) > 4 or title or re.search(r"[,?]|:\s*\S|^\d", label) or self._closed() and _is_name(label):
                self.text(label, unclear)
            else:
                self.add(label, None, quote, unclear)
        elif _says(label) == _says(value):
            if parse_number(value) is None:
                self.text(value, unclear)
            else:  # "36000 | 36000": such as a unit price beside its amount, on a line without a name
                self.unlinked(value, quote, lost=False)
        elif len(label.split()) > 1 and _is_name(label) and not label.endswith(":") and ROLE.fullmatch(_says(value)) \
                and not PERSON.search(_says(label)):  # a signature: the name, and the role below it
            self.add(f"Signed, {value}", label, f"{label} {value}", unclear, derived="made")
        elif parse_number(label) is not None and (article := ARTICLE.fullmatch(value)) and parse_number(article[2]) is not None:
            self.add(article[1], article[2], quote, unclear, derived="joined")  # "4 | AMBUSH DBL CHS 60000": how many, what, and its amount
        elif parse_number(label) is not None:  # two columns of a table whose names are lost
            self.unlinked(label, quote)
            self.unlinked(value, quote)
        elif unreadable(label) and parse_number(value) is not None:
            self.unlinked(value, quote)
        elif ADDRESS.fullmatch(value) and not label.rstrip().endswith(":") and not ADDRESS_LABEL.search(_says(label)):
            if _titled(label):  # "Ms. Ishita Rathore | 81 Canal Road, Mandakhera": a person and an address, but no label
                self.add("Addressed to", label, label, unclear, derived="invented")
                self.add("Address", value, quote, unclear, derived="invented")
            else:
                self.add("Address", value, quote, unclear, derived="invented")
        elif re.match(r"dear\b", value, re.I) or len(value.split()) >= PROSE and re.search(r"\d", value):
            self.text(value, unclear, label)
        else:
            # "Physics, Marks | 41" names the column in the label itself
            last = re.split(r"\s*,\s*", label.rstrip(" :"))[-1]
            column = last if "," in label and _names_a_column(last) else column
            self.add(label, value, quote, unclear, column if parse_number(value) is not None else None)

    def side_by_side(self, cells: list[tuple[str | None, bool]], head: list[str], quote: str) -> bool:
        """"Earnings | Amount | Deductions | Amount": two tables in one. Each has a name and then its number."""
        says = [_says(h) for h in head]
        starts = [i for i in range(len(head)) if i == 0 or i + 1 < len(head) and says[i + 1] in says[:i] and not _names_a_column(head[i])]
        if len(starts) < 2:
            return False
        for start, end in zip(starts, [*starts[1:], len(head)]):
            if cells[start][0] and any(text for text, _ in cells[start + 1:end]):
                self.row(cells[start:end], head[start:end], " ".join(text for text, _ in cells[start:end] if text))
        return True

    def row(self, cells: list[tuple[str | None, bool]], head: list[str] | None, quote: str, sideways: bool = False,
            sure: bool = True) -> None:
        """A row of a table: its name, then one value for each column. sideways: the items stand above, not in front.
        sure: False if nobody can say which column is which."""
        at = next((i for i, (text, _) in enumerate(cells) if text and parse_number(text) is None), None)
        if at is None and not (head and head[0] and cells[0][0] and parse_number(head[0]) is None):
            for text, _ in cells:
                if text and not unreadable(text):
                    self.unlinked(text, quote)
            return
        if at is None:  # rows named only by a number: "Question | Maximum | Marks", then "1 | 10 | 5"
            at, name = 0, f"{head[0].strip(' :*')} {cells[0][0]}"
        else:
            name = cells[at][0].strip(" :*")
        rest = [(i, *cell) for i, cell in enumerate(cells) if i > at and cell[0]]
        joined = "joined" if not head and len(rest) > 1 else None  # more cells than Patram gave names for
        if not head and any(not _is_number(text) and n + 1 < len(rest) and _is_number(rest[n + 1][1]) for n, (_, text, _) in enumerate(rest)):
            # "House rent | Professional tax | 200": a text in front of a number is a label or a remark, and a cell is missing
            for n, (_, text, unclear) in enumerate(rest):
                if _is_number(text):
                    names = [name, *(t for _, t, _ in rest[:n] if not _is_number(t) and len("".join(words(t))) > 2)]
                    self.add(names[-1], text, quote, unclear, sure=False)
            return
        sideways = head and (sideways or MARKS.search(_says(name)) or MAXIMUM.search(_says(name)))
        for i, text, unclear in rest:
            top = head[i].strip(" :*") if head and i < len(head) else ""
            pair = (top, name) if sideways else (name, top)
            whole = len(rest) > 1 or sideways or MAXIMUM.search(_says(top))  # a maximum alone in its row is not the mark
            self.add(", ".join(filter(None, pair)) if whole else name, text, quote, unclear, name if sideways else top, sure, joined)


class _Joined(list):
    """A label and a value that Patram gave on two lines, put together by our own code."""


def _untangled(rows: list[list]) -> list[list]:
    """A table that lies on its side sometimes comes back as pairs: "Q1 | 10", "Q2 | 15", then "10 | 7", "15 | 8", where
    the second label is the number above. If all of them fit, the real rows are certain."""
    plain = [[text or "" for text, _ in row] for row in rows]
    pairs = [len(row) == 2 for row in rows]
    for size in range(len(rows) // 2, 2, -1):
        for i in range(len(rows) - 2 * size + 1):
            for gap in (1, 0):
                j = i + size + gap
                if j + size > len(rows) or not all(pairs[i:j + size]):
                    continue
                first, second = plain[i:i + size], plain[j:j + size]
                if [b for _, b in first] != [a for a, _ in second] or any(parse_number(b) is None for _, b in first + second) \
                        or any(parse_number(a) is not None for a, _ in first) or gap and plain[i + size][1] != first[0][1]:
                    continue
                top = [("", False), *((a, False) for a, _ in first)]
                upper = [(plain[i + size][0] if gap else "Upper row", False), *(row[1] for row in rows[i:i + size])]
                lower = [("Marks" if gap and MAXIMUM.search(_says(plain[i + size][0])) else "Lower row", False),
                         *(row[1] for row in rows[j:j + size])]
                start = i - 1 if i and pairs[i - 1] and plain[i - 1][1] == first[0][0] else i
                return rows[:start] + [top, upper, lower] + _untangled(rows[j + size:])
    return rows


def _doubtful(text: str | None, unclear: bool) -> tuple[str | None, bool]:
    """"24 (unclear)" is the value 24 that Patram was not sure of."""
    found = re.fullmatch(r"(.*\w.*?)\s*(?:[\[(]\s*(?:unclear|not clear|blurr(?:ed|y))\s*[\])]|\s(?:unclear|not clear))", text or "", re.I)
    return (found[1], True) if found and not unreadable(found[1]) else (text, unclear)


def _closes(label: str | None) -> bool:
    """Total, tax and the like stand in the last column, so their row may be shorter."""
    says = _says(label)
    return bool(TOTAL.search(says) or CHARGE.search(says) or DISCOUNT.search(says))


def _is_title(label: str, value: str) -> bool:
    """"Answer booklet: front page" names a paper or a part of it, and "Payment slip: return this part" says what to do with it.
    Neither is a detail. Other short remarks, such as "Remarks: very good", cannot be told from details and are kept."""
    if not PAPER.search(_says(label)) or len(value.split()) < 2 or any(map(str.isdigit, value)):
        return False
    return value[0].islower() or label.isupper() and value.isupper()


def _only_headings(row: list) -> bool:
    says = [_says(text) for text, _ in row]
    return len(row) > 1 and bool(FIRST_HEADING.fullmatch(says[0])) and all(OTHER_HEADING.fullmatch(s) or _names_a_column(s) for s in says[1:])


def _top_of_page(label: str, value: str) -> bool:
    """The first lines of a page can hold who made the paper and what it is: "Suryapur Vidyut Nigam | Electricity bill". No detail."""
    if label.rstrip().endswith(":") or re.search(r"\d", label + value) or re.search(r"\b(?:type|title|document|form|name|subject|re|about)$", _says(label)):
        return False
    paper = [bool(PAPER.search(_says(t)) or re.search(r"\b(?:claim|ticket|card|notice)$", _says(t))) for t in (label, value)]
    return len(label.split()) > 1 and (paper[1] or paper[0] and bool(PLACE.search(_says(value)))) and len(value.split()) < 7


def _signer(fields: list[Field]) -> list[Field]:
    """In a letter to a person, a name without a wording of its own below everything personal is the one who signed. Patram then writes
    "Name | Leela Bhandare", although the page has no such label."""
    dear = next((i for i, f in enumerate(fields) if f.label == "Dear"), None)
    last = next((i for i in range(len(fields) - 1, -1, -1) if _says(fields[i].label) in ("name", "full name") and fields[i].kind == "name"), None)
    if dear is None or last is None or last < dear or same_value("name", fields[dear].value, fields[last].value) is not False:
        return fields
    if any(f.kind in ("date", "number", "id") or PERSON.search(_says(f.label)) for f in fields[last + 1:]):
        return fields
    return [replace(f, label="Signed by", derived="invented") if i == last else f for i, f in enumerate(fields)]


def _numeric(row: list) -> bool:
    return any(text and parse_number(text) is not None for text, _ in row[1:])


def _quote(row: list) -> str:
    return " ".join(text for text, _ in row if text)


# --- tables that were not written row by row ---

@dataclass(frozen=True)
class _Table:
    """A table that was put together again. Used only if every cell has exactly one possible place."""
    head: list[str]
    rows: list[list]
    sideways: bool


@dataclass(frozen=True)
class _Unlinked:
    """Pairs whose value is real, but whose row or column is not certain."""
    rows: list[list]


def _alone(row) -> str | None:
    """The text of a line that has no value: "Door hinge | ?" or only "Door hinge"."""
    return row[0][0] if len(row) == 1 or len(row) == 2 and unreadable(row[1][0]) else None


def _is_number(text: str | None) -> bool:
    return bool(text) and parse_number(text) is not None


def _names_a_column(label: str) -> bool:
    says = _says(label)
    return bool(COLUMN.fullmatch(says) or MARKS.search(says) or MAXIMUM.search(says))


def _repeated_labels(rows: list[list], i: int, whole: bool) -> tuple[list, int] | None:
    """A table written along its rows with the label in front of every cell: "Question | Q1", "Question | Q2", ... then
    "Marks | 7", "Marks | 3", ... The cells belong together only if every label comes equally often."""
    runs, end = [], i
    while end < len(rows) and len(rows[end]) == 2 and not unreadable(rows[end][0][0]) and not _is_number(rows[end][0][0]):
        start, label = end, _says(rows[end][0][0])
        while end < len(rows) and len(rows[end]) == 2 and _says(rows[end][0][0]) == label:
            end += 1
        if end - start < 2:
            end = start
            break
        runs.append(rows[start:end])
    if not runs:
        return None
    names, labels = [value for _, (value, _) in runs[0]], [run[0][0] for run in runs]
    size = len(names)
    named = not any(unreadable(name) or _is_number(name) for name in names)
    different = len(set(map(_says, names))) == size and len({_says(text) for text, _ in labels}) == len(runs)
    fits = all(len(run) == size and all(unreadable(v) or _is_number(v) or _says(v) in ABSENT for _, (v, _) in run)
               for run in runs[1:])
    if whole and len(runs) > 1 and len(runs) * size > 5 and named and different and fits:
        table = _Table(["", *names], [[label, *(value for _, value in run)] for label, run in zip(labels[1:], runs[1:])], True)
        return [table], end
    lost = any(_names_a_column(run[0][0][0]) and all(_is_number(v) for _, (v, _) in run) and (len(runs) > 1 or len(run) > 2)
               for run in runs)
    if not lost:
        return [row for run in runs for row in run], end
    return [_Unlinked([row for run in (runs[1:] if named else runs) for row in run])], end


def _listed_columns(rows: list[list], i: int) -> tuple[list, int] | None:
    """A bill written column by column, without values: "Item", "Qty", "Rate", "Amount", then all items, all quantities, all
    rates and all amounts. The number of cells must fit, and quantity x rate = amount must show that the rows are right."""
    cells = []
    for row in rows[i:]:
        if (text := _alone(row)) is None:
            break
        cells.append((text, row[0][1]))
    numbers = [_is_number(text) for text, _ in cells]
    heads = [bool(COLUMN.fullmatch(_says(text))) for text, _ in cells[:5]]
    if len(cells) < 12 or True in numbers[:6] or heads != [False, True, True, True, False]:
        return None
    size = (numbers + [True]).index(True) - 4
    end = (numbers + [False]).index(False, 4 + size)
    if end != 4 + 4 * size:
        return None
    columns = [cells[start:start + size] for start in range(4, end, size)]
    right = sum(parse_number(q) * parse_number(r) == parse_number(a) for (q, _), (r, _), (a, _) in zip(*columns[1:]))
    if right < max(2, size - 1):  # one wrong amount may be a mistake on the page
        return None
    return [_Table([text for text, _ in cells[:4]], [list(row) for row in zip(*columns)], False)], i + end


def _shifted(rows: list[list], i: int) -> tuple[list, int] | None:
    """"Question | Q1", "Q1 | 20", "Q2 | 10": a table on its side in which Patram took the first row for labels. If
    _untangled could not put it together, nobody knows whether 20 is the mark or the maximum of Q1."""
    if i + 1 >= len(rows) or len(rows[i]) != 2 or unreadable(rows[i][1][0]) or _is_number(rows[i][1][0]) \
            or _says(rows[i][1][0]) != _says(rows[i + 1][0][0]):
        return None
    end = i + 1
    while end < len(rows) and len(rows[end]) == 2 and _is_number(rows[end][1][0]):
        end += 1
    return ([_Unlinked(rows[i + 1:end])], end) if end - i > 3 else None


def _pieces(rows: list[list], whole: bool) -> list:
    """The rows, with every table that needs it put together or taken apart. whole: no line of the reply was left out."""
    pieces, i = [], 0
    while i < len(rows):
        found = _repeated_labels(rows, i, whole) or whole and _listed_columns(rows, i) or _shifted(rows, i)
        new, i = found or ([rows[i]], i + 1)
        pieces += new
    return pieces


def _signatures(rows: list[list]) -> list[list]:
    """A name with the role below it, on two lines, becomes one line: "Kavya Pawar | Controller of examinations"."""
    # known: labels that already had a value, or parties named in a sentence, so a second one alone can only be a role
    known = {_says(party) for row in rows for text, _ in row for _, party in IN_BRACKETS.findall(text or "")}
    joined, i = [], 0
    while i < len(rows):
        name, role = _alone(rows[i]), _alone(rows[i + 1]) if i + 1 < len(rows) else None
        says, before = _says(role), _alone(rows[i - 1]) if i else None
        if name and role and ROLE.fullmatch(says) and _is_name(name) and 1 < len(name.split()) < 5 and name.istitle() \
                and not ROLE.fullmatch(_says(name)) and not PLACE.search(_says(name)) and not CLOSING.match(_says(before)) \
                and (says in known or len(rows[i]) == len(rows[i + 1]) == 1 and not SIDE.search(says)):
            joined.append([rows[i][0], rows[i + 1][0]])
            i += 2
            continue
        if len(rows[i]) == 2 and not unreadable(rows[i][1][0]):
            known.add(_says(rows[i][0][0]))
        joined.append(rows[i])
        i += 1
    return joined


def _label_kind(text: str | None) -> str | None:
    """What a text that surely is a label asks for: a date, a name or a text."""
    says = _says(text)
    if not says or len(says.split()) > 4 or _is_number(text) or possible_dates(text) is not None:
        return None
    if DATE_LABEL.search(says):
        return "date"
    if TEXT_LABEL.fullmatch(says):
        return "text"
    return "name" if PERSON_LABEL.fullmatch(says) else None


def _answers(label: str | None, value: str | None) -> bool:
    """Is this value of the kind that this label asks for?"""
    kind = _label_kind(label)
    if not kind or not value or _label_kind(value) or CLOSING.match(_says(value)):
        return False
    if kind == "date":
        return possible_dates(value) is not None
    if kind == "name":
        return _is_name(value) and len(value.split()) > 1 and not PLACE.search(_says(value))
    return not _is_number(value) and possible_dates(value) is None


def _label_above_value(rows: list[list]) -> list[list]:
    """On some certificates the label stands above its value, and Patram gives "Holder | ?" and "Kabir Banerjee | ?". They are
    joined only if at least two pairs follow each other, every value is of the kind that its label asks for, and nothing
    before or after them could be the other half of a pair. Otherwise they stay apart."""
    joined, i = [], 0
    while i < len(rows):
        end = i
        while end + 1 < len(rows) and _answers(_alone(rows[end]), _alone(rows[end + 1])):
            end += 2
        before, after = _alone(rows[i - 1]) if i else None, _alone(rows[end]) if end < len(rows) else None
        loose = _label_kind(before) or before and possible_dates(before) is not None or _label_kind(after)
        if end - i > 2 and not loose:
            joined += [_Joined([rows[n][0], rows[n + 1][0]]) for n in range(i, end, 2)]
            i = end
        else:
            joined.append(rows[i])
            i += 1
    return joined


def _label_above_number(rows: list[list]) -> list[list]:
    """"Basic pay", "14,500.00", "House rent", "5,800.00": every label and every number on a line of its own. They are joined
    only if labels and numbers take turns at least three times and it is certain that the label comes first: no number may
    stand before the first label, and no other amount label may follow the last number."""
    def is_label(row):
        text = _alone(row)
        return bool(text) and len(text.split()) <= 5 and any(map(str.isalpha, text)) \
            and not re.search(r"\d", re.sub(r"\d+(?:\.\d+)?\s*%", "", text)) and not CLOSING.match(_says(text))  # "GST 12%" is one

    def is_number(row):
        return _is_number(_alone(row))

    joined, i = [], 0
    while i < len(rows):
        end = i
        while end + 1 < len(rows) and is_label(rows[end]) and is_number(rows[end + 1]):
            end += 2
        before, after = i and is_number(rows[i - 1]), end < len(rows) and (is_number(rows[end]) or is_label(rows[end]) and _is_amount(_alone(rows[end])))
        # "Tendered", "2,000.00", "Returned", "264.00": such labels need an amount, and nothing below the last one needs another
        named = sum(_is_amount(_alone(rows[n]) or "") for n in range(i, end, 2)) > 1
        # The number before the first label belongs to the article above it: "LED bulb", "6 x 115.00", "696.00"
        before = before and not (i > 1 and re.fullmatch(r"\d+ ?[x×*@] ?\S*\d\S*", _alone(rows[i - 2]) or "", re.I))
        if (end - i > 4 or end - i > 3 and named) and not before and not after:
            joined += [_Joined([rows[n][0], rows[n + 1][0]]) for n in range(i, end, 2)]
            i = end
        elif end > i:  # not certain, so all of this stretch stays apart
            joined += rows[i:end]
            i = end
        else:
            joined.append(rows[i])
            i += 1
    return joined


def _is_amount(label: str) -> bool:
    says = _says(label)
    return bool(_closes(label) or CASH.search(says) or CHANGE.search(says) or CARD.search(says))


def parse_lines(reply: str, cut_off: bool = False) -> Reading | None:
    """None if this is no list of details at all. If Patram wrote only "?", or only a loop, the reading is empty and not
    complete. cut_off: the reply was stopped at the limit, so its last line may be unfinished."""
    if re.match(r"\s*(?:```\w*\s*)?(?:\{|\[\s*(?:[\[{\"\]]|$))", reply):
        return None  # JSON, which was not asked for. An article such as "[LG] Tea" is fine
    lines, whole = reply.split("\n"), True
    if cut_off:
        written = [line.strip() for line in lines[:-1] if line.strip()]
        lines = list(dict.fromkeys(written))  # a reply that ran on usually repeated itself
        whole = len(lines) == len(written)
    rows, asked = [], cut_off  # asked: there was something on the page, even if nothing of it could be read
    for line in lines:
        line = line.strip()
        if re.fullmatch(r"```\w*|[\s|:=-]*", line):
            continue
        row = [unmark(cell.strip()) for cell in line.strip("|").split("|")]
        row = [row[0], *(_doubtful(*cell) for cell in row[1:])]
        if len(row) > 1 and all(unreadable(text) for text, _ in row):
            asked = True  # "? | ?" says nothing, however often it comes
            continue
        only = line if len(row) == 1 else line.strip("|").split("|")[0].strip() if _alone(row) else ""
        if (named := re.match(r"([^\d:|][^:|]{0,40}):\s+(\S.*)", only)) and len(named[1].split()) <= 5 \
                and (len(row) == 1 or re.search(r"\d", named[2])) and not _is_title(named[1], named[2]):  # "Fee to bring: Rs. 4,700 | ?"
            row = [unmark(named[1]), unmark(named[2])]
        inner = re.fullmatch(r"([^\d:|][^:|]{0,30}):\s+(\S*\d.*)", row[1][0] or "") if len(row) == 2 and not row[1][1] else None
        if inner and not (row[0][0] or "").rstrip().endswith(":") and (NUMBERED.search(_says(inner[1])) or possible_dates(inner[2])):
            rows.append(row[:1])  # "Notice | Notice no.: 84/2023": a title, and beside it a detail with its own label
            row = [unmark(inner[1]), unmark(inner[2])]
        if not whole and len(row) > 1 and all(unreadable(text) for text, _ in row[1:]):
            row = row[:1]  # a reply that ran on also makes up labels, so one without a value is only a text here
        rows.append(row)
    if not any(text for row in rows for text, _ in row):
        return Reading("Document", "", (), incomplete=True) if asked else None
    pieces, found, head = _pieces(_untangled(_signatures(_label_above_number(_label_above_value(rows)))), whole), _Lines(), None
    broken = False
    for n, row in enumerate(pieces):
        if isinstance(row, _Table):
            for cells in row.rows:
                found.row(cells, row.head, _quote(cells), row.sideways)
            continue
        if isinstance(row, _Unlinked):
            for cells in row.rows:
                for text, _ in cells if _is_number(cells[0][0]) else cells[1:]:
                    if not unreadable(text):
                        found.unlinked(text, _quote(cells))
            continue
        after = pieces[n + 1] if n + 1 < len(pieces) and isinstance(pieces[n + 1], list) else []
        quote = _quote(row)
        unclear = any(mark for _, mark in row)
        if len(row) == 1:
            if _is_number(row[0][0]):
                found.unlinked(row[0][0], quote)
            elif row[0][0]:
                found.text(row[0][0], unclear)
            continue
        below = []  # the rows with numbers that follow
        for piece in pieces[n + 1:]:
            if not isinstance(piece, list) or len(piece) < 2 or not _numeric(piece):
                break
            below.append(piece)
        if not _numeric(row) and below:
            fits = len(after) == len(row) or len(row) > 2 and any(len(r) == len(row) for r in below[:3])
            if fits and (len(row) > 2 or COLUMN.fullmatch(_says(row[1][0]))):
                head, broken = [text or "" for text, _ in row], False
                continue
            if not fits and len(after) > 2 and any(_names_a_column(text or "") for text, _ in row[1:]):
                head, broken = None, True  # a heading too many or too few: nobody can say which column is which
                found.loose.append(quote)
                continue
        if _only_headings(row) or n < 2 and len(row) == 2 and not unclear and _top_of_page(row[0][0] or "", row[1][0] or ""):
            head = None
            found.loose += [text for text, _ in row if text] if not _only_headings(row) else [quote]
            continue
        if not _numeric(row):
            broken = False
        if broken:
            found.row(row, None, quote, sure=False)
            continue
        if len(row) == 2 and head and len(head) > 2 and _numeric(row) and any(len(r) == len(head) for r in below) \
                and not _closes(row[0][0]):  # a cell is missing in the middle of a table
            found.row(row, None, quote, sure=False)
            continue
        if len(row) == 2 and head and len(head) == 2 and parse_number(row[0][0]) is not None and row[1][0]:
            found.row(row, head, quote)
        elif len(row) == 2:
            if parse_number(row[1][0]) is None and not unreadable(row[1][0]):
                head = None  # the table has ended
            before = len(found.fields)
            found.pair(row[0][0] or "", row[1][0], quote, unclear, head[1] if head and len(head) == 2 else None)
            if len(after) > 2 and below and not _numeric(row):  # "Subject | Allotted" above rows of numbers may be their heading
                found.fields[before:] = [replace(f, label_sure=f.label_sure and f.kind != "text") for f in found.fields[before:]]
            if isinstance(row, _Joined):
                found.fields[before:] = [replace(f, derived=f.derived or "joined") for f in found.fields[before:]]
        elif not (head and len(head) == len(row) and found.side_by_side(row, head, quote)):
            found.row(row, head if head and len(head) == len(row) else None, quote)
    page = " ".join(_says(text) for row in rows for text, _ in row)
    kind = min(((m.start(), name) for name, pattern in TYPES if (m := re.search(rf"\b(?:{pattern})", page))), default=(0, "Document"))[1]
    kept = found.fields[:MAX_DETAILS]
    if kind == "Letter":
        kept = _signer(kept)
    return Reading(kind, "", name_keys(kind, kept, sure=not found.orphans),
                   incomplete=cut_off or len(kept) < len(found.fields) or bool(found.orphans), notes=tuple(found.loose))
