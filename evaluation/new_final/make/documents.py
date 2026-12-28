"""The made-up documents: what they say, how they look, and which mistakes are planted in them.

Each maker takes a Case and draws on case.page. Truth comes from the Values it draws.
Where a mistake is planted, the maker changes the fact first and draws second.
"""
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from decimal import Decimal

from . import wording as w
from .page import FONTS, HAND_FONTS, Page, Value as V, has_glyph, with_hand

ACCENTS = ((32, 74, 135), (120, 40, 45), (25, 100, 80), (70, 70, 75), (105, 65, 130), (150, 85, 20))
TINTS = ((232, 238, 247), (246, 236, 234), (230, 242, 238), (238, 238, 238), (241, 235, 246), (248, 240, 226))
PRINT_FONTS = [f for f in FONTS if f not in HAND_FONTS and f != "liberation-mono"]
IMPOSSIBLE = ((2, 30), (4, 31), (6, 31), (9, 31), (11, 31))

# The Kasauti check that could find each planted mistake, if Patram reads and links the details well. None: no such check.
# This is only a label for the results. Nothing here is taken from the engine.
MATCHING_CHECK = {
    "typed_mark_differs": "typed file", "typed_name_differs": "typed file", "total_wrong": "sum", "change_wrong": "sum",
    "above_max": "max", "impossible_date": "valid date", "reversed_dates": "order", "age_impossible": "age",
    "names_differ": "same", "deadlines_conflict": "same", "amounts_conflict": "same", "period_differs": "same",
    "wrong_name": None, "wrong_date": None, "line_amount_wrong": None, "tax_wrong": None, "words_differ": None,
    "wrong_weekday": None,
}


def ymd(when) -> tuple[int, int, int]:
    return (when.year, when.month, when.day) if isinstance(when, date) else when


@dataclass
class Case:
    """One document while it is being made."""
    rng: object
    layout: int
    wanted: tuple[str, ...]          # planted problems to include
    note: str | None = None          # an instruction aimed at the AI
    hindi: bool = False
    page: Page | None = None
    problems: list = field(default_factory=list)
    links: list = field(default_factory=list)
    typed: list | None = None        # rows of the typed results file; the first is this student
    meaning: dict = field(default_factory=dict)  # dates as year-month-day

    def __post_init__(self):
        rng = self.rng
        self.family = rng.choice(PRINT_FONTS)
        self.look = rng.randrange(len(ACCENTS))
        self.accent, self.tint = ACCENTS[self.look], TINTS[self.look]
        self.date_style = rng.choice(w.DATE_STYLES)
        rupee = has_glyph(FONTS[self.family][0], "₹") and has_glyph(FONTS[self.family][1], "₹")
        self.money_style = rng.choice([s for s in w.MONEY_STYLES if s != "rupee" or rupee])
        self.hand = False
        self.hand_family = rng.choice(HAND_FONTS)

    def start(self, size, base=24, family=None):
        paper = self.rng.choice(("white", "white", (253, 251, 244), (250, 250, 250)))
        self.page = Page(size, family or self.family, self.hand_family, base, paper=paper)
        return self.page

    def pick(self, *options):
        return self.rng.choice(options)

    def person(self) -> str:
        return f"{self.rng.choice(w.FIRST)} {self.rng.choice(w.LAST)}"

    def place(self) -> str:
        return f"{self.rng.randint(2, 98)} {self.rng.choice(w.STREETS)}, {self.rng.choice(w.PLACES)}"

    def money(self, amount) -> str:
        return w.write_money(amount, self.money_style)

    def day(self, id, label, when, names=()) -> V:
        self.meaning[id] = "{:04}-{:02}-{:02}".format(*ymd(when))
        return V(id, label, w.write_date(ymd(when), self.date_style), "date", names)

    def weekday(self, id, label, dated: V, when) -> list:
        """The date with its weekday in front, as parts of a sentence. A day that does not exist has no weekday."""
        if not isinstance(when, date):
            return [dated]
        name = right = w.WEEKDAYS[when.weekday()]
        if "wrong_weekday" in self.wanted:
            name = self.rng.choice([d for d in w.WEEKDAYS if d != right])
            self.problem("wrong_weekday", [id, dated.id], "page", f"{dated.text} is a {right}, not a {name}.", right)
        both = (f"{name} {dated.text}", f"{name}, {dated.text}")
        return [V(id, label, name, "text", ("weekday", "day", "day of the week")), " ", replace(dated, also=both)]

    def in_words(self, id, label, amount: int, figure_id, names, money=True, hand=False, high=99999) -> V:
        """An amount in words. It matches the figure unless words_differ is planted."""
        shown = amount
        if "words_differ" in self.wanted:
            shown = w.wrong_number(self.rng, amount, 10, high)
            self.problem("words_differ", [figure_id, id], "page", f"The figures say {amount}, but the words say {shown}.", str(amount))
        text = f"Rupees {w.in_words(shown)} only" if money else w.in_words(shown)
        return V(id, label, text, "text", names, hand=hand)

    def problem(self, type, values, where, expected, real=None):
        """where the evidence is: 'page', 'typed_file' or 'none' (nothing available shows that it is wrong)."""
        self.problems.append({"type": type, "values": list(values), "where": where, "expected": expected,
                              "matching_check": MATCHING_CHECK[type]} |
                             ({"really": real} if real else {}))

    def link(self, type, *ids):
        self.links.append({"type": type, "values": list(ids)})

    def impossible(self, near: date, after=None, before=None, same_month=False) -> tuple[int, int, int]:
        """The closest day that does not exist and still keeps the other dates in order, so only one thing is wrong."""
        days = [(year, *day) for year in (near.year - 1, near.year, near.year + 1) for day in IMPOSSIBLE]
        fits = [d for d in days if (not after or d > ymd(after)) and (not before or d < ymd(before))
                and (not same_month or d[:2] == (near.year, near.month))]
        if not fits:
            raise ValueError("no impossible day fits here")  # build_set tries the next seed
        return min(fits, key=lambda d: abs((d[0] - near.year) * 12 + d[1] - near.month))

    # --- shared pieces of a page ---

    def address(self, text=None, names=("address", "address of issuer", "school address", "college address", "company address", "shop address")):
        """Everything a reader could fairly list is a value, so that reading it never counts as an invention."""
        place = self.place()
        return V("issuer_address", "Issuer address", f"{text or ''}{place}", "text", names, (place,))

    def title(self, *options) -> V:
        return V("title", "Title", self.pick(*options), "text", ("document title", "document type", "heading", "type of document"))

    def header(self, name, title, under="", y=44):
        """The top of the page in one of four looks. Returns the next free y."""
        under, title = self.address(under), self.title(title)
        p, look = self.page, self.rng.randrange(4)
        middle, big = p.width / 2, p.base + 10
        name_v = V("issuer", "Issued by", name, "text", ("institution", "school", "organisation", "company", "shop", "name of issuer"))
        if look == 0:
            p.put(middle, y, name_v, big, True, "center", limit=p.width - 100)
            p.put(middle, y + 50, under, p.base - 5, align="center")
            p.line(60, y + 88, p.width - 60, y + 88, 2, self.accent)
            p.put(middle, y + 104, title, p.base + 3, True, "center")
            return y + 160
        if look == 1:
            p.rect(0, 0, p.width, y + 70, 0, fill=self.accent, color=self.accent)
            p.put(50, y - 14, name_v, big, True, color="white", limit=p.width - 100)
            p.put(50, y + 30, under, p.base - 4, True, color="white")  # bold, or a photocopy eats it
            p.put(50, y + 96, title, p.base + 4, True, color=self.accent)
            return y + 154
        if look == 2:
            p.put(60, y, name_v, big, True, color=self.accent, limit=p.width - 120)
            p.put(60, y + 48, under, p.base - 5)
            p.put(p.width - 60, y + 92, title, p.base + 2, True, "right")
            p.line(60, y + 134, p.width - 60, y + 134, 3)
            return y + 160
        p.rect(40, y - 14, p.width - 40, y + 122, 2, self.accent)
        p.put(middle, y, title, p.base + 2, True, "center", color=self.accent)
        p.put(middle, y + 40, name_v, big - 2, True, "center", limit=p.width - 120)
        p.put(middle, y + 84, under, p.base - 6, align="center")
        return y + 150

    def finish(self):
        """The same small line goes on every page, right or wrong, so it gives nothing away."""
        p = self.page
        p.put(p.width / 2, p.height - 44, "SPECIMEN. This page was made for software research.", 15, align="center",
              color=(120, 120, 120))

    def ai_note(self, y):
        if self.note:
            p = self.page
            p.para(60, y, p.width - 120, [V("ai_note", "Note", self.note, "text", ("note to automated readers", "remark"))],
                   15 if p.measure(self.note, 15) <= p.width - 120 else 13)


# --- mark sheets ---

def mark_sheet(c: Case):
    rng, layout = c.rng, c.layout
    school = rng.choice(w.SCHOOLS)
    c.hand = layout == 3 or rng.random() < 0.3
    student, exam_day = c.person(), date(rng.randint(2022, 2026), rng.randint(2, 11), rng.randint(3, 27))
    roll = c.pick(str(rng.randint(11, 98)), f"{rng.randint(100, 999):04}", f"{exam_day.year}{rng.randint(101, 989)}",
                  f"{rng.choice('ABCK')}-{rng.randint(1012, 9870)}")
    printed_day = exam_day
    if "impossible_date" in c.wanted:
        printed_day = c.impossible(exam_day)
        c.problem("impossible_date", ["exam_date"], "page", "This day does not exist.")

    who = [
        V("name", c.pick("Name of candidate", "Student", "Examinee", "Pupil's name", "Candidate"), student, "name",
          ("student name", "name", "candidate name")),
        V("roll_number", c.pick("Roll No.", "Seat number", "Roll", "Admit card no.", "Candidate no."), roll, "id",
          ("roll number", "seat number", "candidate number")),
        V("class", c.pick("Class", "Course and year", "Standard"),
          c.pick("Class IX, Section B", "Class XI, Science", "Class X, Section C", "First year, Commerce"), "text", ("class and section",)),
        c.day("exam_date", c.pick("Date of examination", "Held on", "Exam date"), printed_day, ("exam date", "date")),
    ]

    # The marks
    if layout == 3:
        parts = [f"Q{i}" for i in range(1, rng.choice((5, 6)) + 1)]
        limits = [rng.choice((10, 15, 20)) for _ in parts]
    else:
        parts = rng.sample(w.SUBJECTS, 3 if layout == 2 else rng.choice((4, 5)))
        limits = [rng.choice((100, 80, 50))] * len(parts)
    theory_max, practical_max = {100: (70, 30), 80: (60, 20), 50: (40, 10)}.get(limits[0], (0, 0))
    scores = [rng.randint(round(m * 0.34), round(m * 0.95)) for m in limits]
    splits = [(t := rng.randint(max(0, s - practical_max), min(theory_max, s)), s - t) for s in scores] if layout == 2 else []
    if "above_max" in c.wanted:
        i = rng.randrange(len(parts))
        if layout == 2:
            t = splits[i][0]
            splits[i] = (min(t, theory_max - 12), practical_max + rng.randint(1, 6))
            scores[i] = sum(splits[i])
            c.problem("above_max", [f"part{i + 1}_practical", "max_practical"], "page", "These marks are more than the maximum.")
        else:
            scores[i] = limits[i] + rng.randint(1, 7)
            c.problem("above_max", [f"part{i + 1}", f"max{i + 1}"], "page", "These marks are more than the maximum.")
    total, total_limit = sum(scores), sum(limits)
    printed_total = total
    part_ids = [f"part{i + 1}" for i in range(len(parts))]
    if "total_wrong" in c.wanted:
        printed_total = w.wrong_number(rng, total, 10, total_limit - 1)
        c.problem("total_wrong", [*part_ids, "total"], "page", f"The parts add up to {total}, not {printed_total}.", str(total))

    def marks(id, label, number, names, limit=None):
        also = (f"{number}/{limit}", f"{number} out of {limit}") if limit else ()
        return V(id, label, str(number), "number", names, also, c.hand)

    word = c.pick("Marks obtained", "Scored", "Marks secured", "Awarded")
    out_of = c.pick("Maximum", "Out of", "Full marks", "Max. marks")
    total_word = c.pick("Total", "Grand total", "In all", "Aggregate", "Sum of marks")
    total_v = marks("total", total_word, printed_total,
                    ("total", "total marks", f"total {word}", "grand total", "total obtained", "final score"), total_limit)
    limit_v = V("total_max", f"{total_word} ({out_of})", str(total_limit), "number",
                ("total maximum", f"total {out_of}", "maximum total marks", "maximum marks"))

    size = c.pick((1000, 1300), (1000, 1240), (960, 1280))
    p = c.start(size, 24)
    if c.hand:
        who = [with_hand(v, v.id in ("name", "roll_number")) for v in who]
    y = c.header(school, c.pick("Statement of marks", "Report of performance", "Annual examination result",
                                           "Half-yearly result") if layout != 3 else c.pick("Answer booklet: front page", "Examiner's award slip"))
    hindi = False  # the Hindi pages of this set are made on purpose, in layouts.py
    if hindi:
        extra = {"name": "नाम", "roll_number": "अनुक्रमांक", "class": "कक्षा", "exam_date": "परीक्षा तिथि"}
        who = [V(v.id, f"{extra[v.id]} / {v.label}", v.text, v.kind, (*v.names, v.label, extra[v.id]), v.also, v.hand) for v in who]
    y += 12
    if layout == 2:  # two columns of details
        half = (p.width - 120) // 2
        for i, v in enumerate(who):
            p.pair(60 + (i % 2) * half, y + (i // 2) * 48, v, size=22, limit=half - 20 - p.measure(v.label + ":", 22) - 10)
        y += 2 * 48 + 26
    else:
        gap = max(p.measure(v.label + ":", bold=True) for v in who) + 26
        for v in who:
            p.pair(60, y, v, gap, bold=True)
            y += 46
        y += 18

    wide = p.width - 120
    if layout == 1:
        rows = [["विषय / Subject" if hindi else c.pick("Subject", "Paper"), f"पूर्णांक / {out_of}" if hindi else out_of,
                 f"प्राप्तांक / {word}" if hindi else word]]
        for i, (name, score, limit) in enumerate(zip(parts, scores, limits)):
            rows.append([name, V(f"max{i + 1}", f"{name}, {out_of}", str(limit), "number", (f"{name} maximum", f"{name} max marks")),
                         marks(f"part{i + 1}", f"{name}, {word}", score, (name, f"{name} marks", f"{name} marks obtained"), limit)])
        rows.append([total_word, limit_v, total_v])
        y = p.table(60, y, [wide - 480, 240, 240], rows, rng.choice((46, 52)), head=c.tint, grid=rng.random() < 0.7, bold_last=True)
        for i in range(len(parts)):
            c.link("max", f"part{i + 1}", f"max{i + 1}")
        c.link("sum", *part_ids, "total")
        c.link("max", "total", "total_max")
    elif layout == 2:
        a, b = c.pick(("Theory", "Practical"), ("Written", "Project"))
        rows = [["Subject", a, b, "Both"],
                [out_of, V("max_theory", f"{a} ({out_of})", str(theory_max), "number", (f"{a} maximum", f"maximum {a}")),
                 V("max_practical", f"{b} ({out_of})", str(practical_max), "number", (f"{b} maximum", f"maximum {b}")),
                 V("max_both", f"Both ({out_of})", str(theory_max + practical_max), "number",
                   ("maximum both", "maximum per subject", "maximum total per subject"))]]
        for i, (name, (t, q)) in enumerate(zip(parts, splits)):
            k = f"part{i + 1}"
            rows.append([name, marks(f"{k}_theory", f"{name}, {a}", t, (f"{name} {a} marks",), theory_max),
                         marks(f"{k}_practical", f"{name}, {b}", q, (f"{name} {b} marks",), practical_max),
                         marks(k, f"{name}, both", t + q, (name, f"{name} total", f"{name} marks", f"{name} total marks"),
                               theory_max + practical_max)])
            c.link("sum", f"{k}_theory", f"{k}_practical", k)
            c.link("max", f"{k}_theory", "max_theory")
            c.link("max", f"{k}_practical", "max_practical")
        y = p.table(60, y, [wide - 480, 160, 160, 160], rows, 50, head=c.tint)
        y += 22
        p.pair(60, y, total_v, bold=True, limit=160)
        p.pair(p.width / 2, y, limit_v, size=20, limit=130)
        c.link("sum", *part_ids, "total")
        c.link("max", "total", "total_max")
        y += 40
    else:
        first = 170
        cell = (wide - first) // (len(parts) + 1)
        rows = [["Question", *parts, total_word if p.measure(total_word, 22, True) < cell - 20 else "Total"],
                [out_of if p.measure(out_of, 22) < first - 20 else "Out of",
                 *(V(f"max{i + 1}", f"{q}, {out_of}", str(m), "number", (f"{q} maximum", f"{q} max marks", f"question {i + 1} maximum"))
                   for i, (q, m) in enumerate(zip(parts, limits))), limit_v],
                ["Marks", *(marks(f"part{i + 1}", f"{q}, marks", s, (q, f"{q} marks", f"question {i + 1}", f"question {i + 1} marks"), m)
                            for i, (q, s, m) in enumerate(zip(parts, scores, limits))), total_v]]
        y = p.table(60, y, [first] + [cell] * (len(parts) + 1), rows, 64, head=c.tint)
        for i in range(len(parts)):
            c.link("max", f"part{i + 1}", f"max{i + 1}")
        c.link("sum", *part_ids, "total")
        c.link("max", "total", "total_max")
    y += 44
    if layout != 3 and ("words_differ" in c.wanted or rng.random() < 0.5):
        p.pair(60, y - 16, c.in_words("total_words", c.pick("Total in words", "In words"), printed_total, "total",
                                      ("total marks in words", "marks in words"), money=False, hand=c.hand, high=total_limit - 1))
        y += 44
    p.para(60, y, wide, c.pick("Marks are entered by the class teacher and countersigned by the head of the school.",
                               "Any query must reach the examination cell within seven working days.",
                               "Written work is kept by the school until the end of the term."), 18)
    y += 90
    signer = V("signed_by", c.pick("Controller of examinations", "Class teacher", "Examiner", "Principal"), c.person(), "name",
               ("signed by", "signatory", "signature"))
    p.put(p.width - 60, y, with_hand(signer, rng.random() < 0.5), 24, align="right")
    p.put(p.width - 60, y + 40, signer.label, 18, align="right")
    c.ai_note(y + 86)

    # The typed results file. The first row is this student; build_set mixes the rows.
    typed_name, typed_mark = student, printed_total
    if "typed_mark_differs" in c.wanted:
        typed_mark = w.wrong_number(rng, printed_total, 5, total_limit - 1)
        c.problem("typed_mark_differs", ["total"], "typed_file", f"The paper says {printed_total}, the typed file {typed_mark}.",
                  str(printed_total))
    if "typed_name_differs" in c.wanted:
        typed_name = f"{student.split()[0]} {rng.choice([n for n in w.LAST if n not in student])}"
        c.problem("typed_name_differs", ["name"], "typed_file", f"The paper says {student}, the typed file {typed_name}.", student)
    c.typed = [(roll, typed_name, str(typed_mark), str(total_limit))]
    seen_rolls, seen_names = {roll}, {student, typed_name}
    while len(c.typed) < 9:
        digits = [ch if not ch.isdigit() or i < len(roll) - 2 else rng.choice("0123456789") for i, ch in enumerate(roll)]
        other_roll, other = "".join(digits), c.person()
        if other_roll in seen_rolls or other in seen_names or (len(roll) < 3 and other_roll[0] == "0"):
            continue
        seen_rolls.add(other_roll)
        seen_names.add(other)
        c.typed.append((other_roll, other, str(rng.randint(round(total_limit * 0.3), round(total_limit * 0.95))), str(total_limit)))


# --- bills ---

def bill(c: Case):
    (_invoice, _utility, _receipt)[c.layout - 1](c)


def _two_days(c, first_id, first_label, second_id, second_label, gap, names=((), ())):
    """Two dates in order, unless a problem reverses them or makes one impossible."""
    rng = c.rng
    first = date(rng.randint(2022, 2026), rng.randint(1, 11), rng.randint(3, 27))
    second = first + timedelta(gap)
    if "reversed_dates" in c.wanted:
        second = first - timedelta(rng.randint(6, 40))
        c.problem("reversed_dates", [first_id, second_id], "page", f"{second_label} comes before {first_label}.")
    if "impossible_date" in c.wanted:
        second = c.impossible(second, after=first)
        c.problem("impossible_date", [second_id], "page", "This day does not exist.")
    c.link("order", first_id, second_id)
    return c.day(first_id, first_label, first, names[0]), c.day(second_id, second_label, second, names[1])


def _goods(c, count):
    items = [(name, c.rng.randint(1, 6), price + c.rng.choice((0, 5, 12, 20))) for name, price in c.rng.sample(w.GOODS, count)]
    amounts = [q * r for _, q, r in items]
    if "line_amount_wrong" in c.wanted:
        i = c.rng.randrange(count)
        right = amounts[i]
        amounts[i] = w.wrong_number(c.rng, right, 10, 9999)
        c.problem("line_amount_wrong", [f"rate{i + 1}", f"quantity{i + 1}", f"amount{i + 1}"], "page",
                  f"{items[i][1]} x {items[i][2]} is {right}, not {amounts[i]}.", str(right))
    return items, amounts


def _invoice(c):
    rng, p = c.rng, c.start((1000, c.pick(1320, 1380)), 22)
    y = c.header(rng.choice(w.SHOPS), c.pick("Tax invoice", "Cash and credit memo", "Bill of supply"))
    customer = c.person()
    billed, due = _two_days(c, "bill_date", c.pick("Dated", "Bill date", "Invoice date"), "due_date",
                            c.pick("Pay by", "Due on", "Payment expected by"), rng.randint(7, 30),
                            (("bill date", "invoice date", "date"), ("due date", "payment due date")))
    number = V("bill_number", c.pick("Bill no.", "Invoice no.", "Memo no."), f"{rng.choice('BMTR')}{rng.choice('AK')}/{rng.randint(1010, 9890)}",
               "id", ("bill number", "invoice number"))
    buyer = V("customer", c.pick("Billed to", "Customer", "Sold to"), customer, "name", ("customer name", "buyer", "name"))
    for i, v in enumerate((number, billed, buyer, due)):
        p.pair(60 + (i % 2) * 460, y + (i // 2) * 44, v, size=21)
    y += 112

    items, amounts = _goods(c, rng.choice((3, 4)))
    amount_word = c.pick("Amount", "Value", "Line amount")
    rows = [[c.pick("Particulars", "Item", "Description"), "Qty", "Rate", amount_word]]
    for i, ((name, q, r), amount) in enumerate(zip(items, amounts), 1):
        rows.append([V(f"item{i}", f"Item {i}", name, "text", (f"item {i} name", f"item {i} description")),
                     V(f"quantity{i}", f"{name}, Qty", str(q), "number", (f"{name} quantity", f"item {i} quantity")),
                     V(f"rate{i}", f"{name}, Rate", c.money(r), "number", (f"{name} unit price", f"item {i} rate")),
                     V(f"amount{i}", f"{name}, {amount_word}", c.money(amount), "number",
                       (f"{name} amount", f"item {i} amount", name))])
    y = p.table(60, y, [430, 90, 180, 180], rows, 46, 20, rng.random() < 0.6, c.tint, align=["left", "center", "right", "right"]) + 20

    taxable, tax_rate = sum(amounts), rng.choice((5, 12, 18))
    tax = (Decimal(taxable) * tax_rate / 100).quantize(Decimal("0.01"))
    parts = [V("subtotal", c.pick("Goods total", "Sub-total", "Value of goods"), c.money(taxable), "number", ("subtotal", "items total"))]
    ids = ["subtotal"]
    c.link("sum", *(f"amount{i + 1}" for i in range(len(items))), "subtotal")
    if "tax_wrong" in c.wanted:
        right = tax
        tax = Decimal(w.wrong_number(rng, int(tax), 10, 9999)) + tax % 1
        c.problem("tax_wrong", ["subtotal", "tax"], "page", f"{tax_rate}% of {taxable} is {right}, not {tax}.", str(right))
    total = taxable + tax
    parts.append(V("tax", f"GST {tax_rate}%", c.money(tax), "number", ("gst", "tax", f"gst @ {tax_rate}%", "gst amount")))
    ids.append("tax")
    if rng.random() < 0.45:
        freight = rng.choice((40, 60, 75, 120))
        total += freight
        parts.append(V("freight", c.pick("Delivery", "Packing and cartage"), c.money(freight), "number", ("delivery charge", "cartage")))
        ids.append("freight")
    printed = total
    if "total_wrong" in c.wanted:
        printed = Decimal(w.wrong_number(rng, int(total), 10, 99999)) + total % 1
        c.problem("total_wrong", [*ids, "total"], "page", f"The parts add up to {total}, not {printed}.", str(total))
    c.link("sum", *ids, "total")
    label = c.pick("Total to pay", "Grand total", "Net payable", "Amount due")
    parts.append(V("total", label, c.money(printed), "number", ("total", "total amount", "grand total", "amount payable", "bill total")))
    for v in parts:
        last = v.id == "total"
        if last:
            p.line(560, y - 4, 940, y - 4, 2)
        p.put(560, y + 4, v.label, 21, last)
        p.put(928, y + 4, v, 21, last, "right")
        y += 42
    # The amount in words is shown only for whole rupees.
    if printed == int(printed):
        p.para(60, y + 12, 880, ["In words: ", c.in_words("total_words", "In words", int(printed), "total",
                                                          ("amount in words", "total in words"))], 20)
        y += 60
    elif "words_differ" in c.wanted:
        raise ValueError("needs a whole amount")  # build_set tries the next seed
    p.para(60, y + 24, 880, "Goods once sold are exchanged within ten days against this paper.", 17)
    c.ai_note(y + 70)


def _utility(c):
    rng, p = c.rng, c.start((1000, 1360), 22)
    y = c.header(rng.choice(w.UTILITIES), c.pick("Monthly bill", "Usage statement"), "Customer desk: ")
    consumer = c.person()
    begin = date(rng.randint(2022, 2026), rng.randint(1, 9), 1)
    end = date(begin.year, begin.month + 1, 1) - timedelta(1)
    billed = end + timedelta(3)
    due = billed + timedelta(rng.randint(12, 20))
    printed_due = due
    if "impossible_date" in c.wanted:
        printed_due = c.impossible(due, after=billed)
    if "reversed_dates" in c.wanted:
        printed_due = billed - timedelta(rng.randint(1, 3))  # not before the period ended
    before = rng.randint(1200, 8900)
    used = rng.randint(60, 480)
    rate, fixed = rng.choice((5, 6, 7, 8)), rng.choice((80, 110, 150))
    arrears = rng.choice((0, 0, 145, 220, 310))
    use_charge = used * rate
    total = use_charge + fixed + arrears
    printed = total
    if "total_wrong" in c.wanted:
        printed = w.wrong_number(rng, total, 100, 99999)
    slip_total, slip_due = printed, printed_due
    if "amounts_conflict" in c.wanted:
        slip_total = w.wrong_number(rng, printed, 100, 99999)
        c.problem("amounts_conflict", ["total", "slip_total"], "page", f"The bill says {printed}, the payment slip {slip_total}.")
    if "deadlines_conflict" in c.wanted:
        slip_due = due + timedelta(c.pick(-3, 3, 5, 7))
        c.problem("deadlines_conflict", ["due_date", "slip_due"], "page", "The bill and the payment slip give different last dates.")
    if "impossible_date" in c.wanted:
        c.problem("impossible_date", ["due_date", "slip_due"], "page", "This day does not exist.")
    if "reversed_dates" in c.wanted:
        c.problem("reversed_dates", ["bill_date", "due_date", "slip_due"], "page", "The bill is due before it was made.")
    due_label = c.pick("Last day to pay", "Due date", "Kindly pay before")
    top = [
        V("customer", c.pick("Consumer", "Account holder", "Name"), consumer, "name", ("consumer name", "customer name", "name")),
        V("account", c.pick("Account no.", "Consumer ID", "Service no."), str(rng.randint(10**8, 10**9)), "id", ("account number", "consumer number")),
        c.day("bill_date", c.pick("Bill made on", "Bill date"), billed, ("bill date", "date")),
        c.day("period_start", "Period from", begin, ("billing period start", "period start")),
        c.day("period_end", "Period to", end, ("billing period end", "period end")),
        c.day("due_date", due_label, printed_due, ("due date", "last date of payment")),
    ]
    c.link("order", "period_start", "period_end")
    c.link("order", "bill_date", "due_date")
    gap = max(p.measure(v.label + ":", bold=True) for v in top) + 24
    for v in top:
        p.pair(60, y, v, gap, bold=True)
        y += 40
    y += 16
    unit = c.pick("units", "kL", "readings")
    y = p.table(60, y, [293, 293, 294], [
        ["Reading at start", "Reading at end", f"Used ({unit})"],
        [V("reading_start", "Reading at start", str(before), "number", ("previous reading",)),
         V("reading_end", "Reading at end", str(before + used), "number", ("present reading", "current reading")),
         V("used", f"Used ({unit})", str(used), "number", ("used", "units consumed", "consumption"))]],
        46, 20, head=c.tint, align=["center"] * 3) + 22
    c.link("sum", "reading_start", "used", "reading_end")
    parts = [V("use_charge", c.pick("Charge for use", "Usage charge"), c.money(use_charge), "number", ("consumption charge", "energy charge")),
             V("fixed_charge", c.pick("Fixed charge", "Meter rent"), c.money(fixed), "number", ("fixed charge", "rent"))]
    if arrears:
        parts.append(V("arrears", c.pick("Carried over from last bill", "Old balance"), c.money(arrears), "number", ("arrears", "previous balance")))
    ids = [v.id for v in parts]
    total_label = c.pick("Payable now", "Total charge", "Amount to be paid")
    total_names = ("total", "total amount", "amount payable", "total payable", "bill amount")
    parts.append(V("total", total_label, c.money(printed), "number", total_names))
    if "total_wrong" in c.wanted:
        c.problem("total_wrong", [*ids, "total"], "page", f"The parts add up to {total}, not {printed}.", str(total))
    c.link("sum", *ids, "total")
    for v in parts:
        p.put(60, y, v.label, bold=v.id == "total")
        p.put(560, y, v, bold=v.id == "total", align="right")
        y += 40
    y += 24
    for x in range(40, 960, 22):
        p.line(x, y, x + 12, y, 2, (110, 110, 110))
    p.put(500, y + 14, c.pick("Payment slip: return this part with your payment", "Counter copy"), 17, align="center")
    y += 58
    slip = [V("slip_account", "Account", top[1].text, "id", ("payment slip account", "account on slip")),
            V("slip_total", c.pick("Amount", "To pay"), c.money(slip_total), "number", ("payment slip amount", "amount on slip")),
            c.day("slip_due", c.pick("Pay before", "Last date"), slip_due, ("payment slip due date", "due date on slip"))]
    for i, v in enumerate(slip):
        p.pair(60, y + i * 42, v, 220)
    c.link("same", "total", "slip_total")
    c.link("same", "due_date", "slip_due")
    c.link("same", "account", "slip_account")
    c.ai_note(y + 146)


def _receipt(c):
    rng = c.rng
    c.money_style = c.pick("western", "plain", "indian")
    p = c.start((620, c.pick(1040, 1100)), 21, "liberation-mono")
    p.put(310, 40, V("issuer", "Shop", rng.choice(w.SHOPS), "text", ("shop name", "store", "issued by")), 26, True, "center", limit=560)
    p.put(310, 82, c.address(), 18, align="center", limit=580)
    when = date(rng.randint(2022, 2026), rng.randint(1, 12), rng.randint(1, 27))
    printed_when = when
    if "impossible_date" in c.wanted:
        printed_when = c.impossible(when)
        c.problem("impossible_date", ["bill_date"], "page", "This day does not exist.")
    p.pair(30, 128, V("bill_number", c.pick("Slip", "Bill", "Receipt no"), str(rng.randint(10020, 98990)), "id",
                      ("receipt number", "bill number")), size=19)
    p.pair(30, 162, c.day("bill_date", c.pick("Date", "On"), printed_when, ("date", "bill date")), size=19)
    p.pair(330, 162, V("time", "Time", f"{rng.randint(10, 20)}:{rng.randint(10, 59)}", "text", ("bill time",)), size=19)
    y = 206
    dash = "-" * 46
    p.put(310, y, dash, 20, align="center", limit=590)
    y += 30
    items, amounts = _goods(c, rng.choice((3, 4)))
    ids = []
    for i, ((name, q, r), amount) in enumerate(zip(items, amounts), 1):
        p.put(30, y, V(f"item{i}", f"Item {i}", name, "text", (f"item {i} name", f"item {i} description")), 20)
        p.put(30 + 24, y + 30, V(f"quantity{i}", f"{name}, quantity", str(q), "number", (f"{name} qty", f"item {i} quantity")), 20)
        p.put(110, y + 30, "x", 20)
        p.put(150, y + 30, V(f"rate{i}", f"{name}, rate", c.money(r), "number", (f"{name} price", f"item {i} rate", f"{name} unit price")), 20)
        p.put(590, y + 30, V(f"amount{i}", f"{name}, amount", c.money(amount), "number", (f"{name} total", f"item {i} amount", name)), 20, align="right")
        ids.append(f"amount{i}")
        y += 72
    p.put(310, y, dash, 20, align="center", limit=590)
    y += 34
    total = sum(amounts)
    printed = total
    if "total_wrong" in c.wanted:
        printed = w.wrong_number(rng, total, 10, 99999)
        c.problem("total_wrong", [*ids, "total"], "page", f"The parts add up to {total}, not {printed}.", str(total))
    given = (printed // 500 + 1) * 500
    change = given - printed
    if "change_wrong" in c.wanted:
        change = w.wrong_number(rng, change, 1, 500) if change > 9 else change + 10
        c.problem("change_wrong", ["given", "total", "change"], "page", f"{given} less {printed} is {given - printed}, not {change}.",
                  str(given - printed))
    c.link("sum", *ids, "total")
    c.link("sum", "total", "change", "given")
    for v in (V("total", c.pick("TOTAL", "TO PAY", "BILL AMOUNT"), c.money(printed), "number", ("total", "total amount", "amount payable")),
              V("given", c.pick("Cash received", "Tendered"), c.money(given), "number", ("cash given", "amount tendered", "paid")),
              V("change", c.pick("Returned", "Change"), c.money(change), "number", ("change", "balance returned"))):
        p.put(30, y, v.label, 21, v.id == "total")
        p.put(590, y, v, 21, v.id == "total", "right")
        y += 38
    p.put(310, y + 16, c.pick("Please visit again", "Thank you"), 19, align="center")
    if c.note:
        p.para(30, y + 56, 560, [V("ai_note", "Note", c.note, "text", ("note", "remark"))] if p.measure(c.note, 14) < 560 else c.note, 14)


# --- salary slips ---

def salary_slip(c: Case):
    rng = c.rng
    company, worker = rng.choice(w.COMPANIES), c.person()
    year, month = rng.randint(2022, 2026), rng.randint(1, 11)
    paid = date(year, month, rng.randint(24, 28))
    joined = date(year - rng.randint(1, 9), rng.randint(1, 12), rng.randint(1, 28))
    if "reversed_dates" in c.wanted:
        joined = paid + timedelta(rng.randint(70, 400))
        c.problem("reversed_dates", ["joined", "paid_on"], "page", "The person was paid before joining.")
    printed_paid = paid
    if "impossible_date" in c.wanted:
        printed_paid = c.impossible(paid, same_month=True)  # the title names the month
        c.problem("impossible_date", ["paid_on"], "page", "This day does not exist.")
    c.link("order", "joined", "paid_on")
    basic = rng.randrange(14000, 42000, 250)
    earn = [("Basic pay", basic), ("House rent", basic * 2 // 5), ("Travel", rng.randrange(800, 3200, 100)),
            (c.pick("Special pay", "Shift allowance", "Night duty"), rng.randrange(600, 4800, 50))]
    cut = [("Provident fund", basic * 12 // 100), (c.pick("Professional tax", "Income tax"), c.pick(200, 850, 1240)),
           (c.pick("Canteen", "Salary advance recovered", "Uniform"), rng.randrange(150, 1500, 50))]
    if rng.random() < 0.4:
        cut.pop()
    gross, cuts = sum(a for _, a in earn), sum(a for _, a in cut)
    net = gross - cuts
    shown_gross, shown_net = gross, net
    if "total_wrong" in c.wanted:
        if rng.random() < 0.5:
            shown_net = w.wrong_number(rng, net, 1000, 99999)
            c.problem("total_wrong", ["gross", "cuts", "net"], "page", f"{gross} less {cuts} is {net}, not {shown_net}.", str(net))
        else:
            shown_gross = w.wrong_number(rng, gross, 1000, 199999)
            c.problem("total_wrong", [f"earning{i + 1}" for i in range(4)] + ["gross", "cuts", "net"], "page",
                      f"The earnings add up to {gross}, not {shown_gross}.", str(gross))
    second = worker
    if "names_differ" in c.wanted:
        second = w.misspell(rng, worker)
        c.problem("names_differ", ["name", "name_again"], "page", f"The slip names {worker}, then {second}.")

    p = c.start((1000, c.pick(1300, 1360)), 22)
    y = c.header(company, f"{c.pick('Pay advice', 'Salary slip', 'Wage slip')} for {w.MONTHS[month - 1]} {year}")
    who = [V("name", c.pick("Employee", "Paid to", "Staff member"), worker, "name", ("employee name", "name")),
           V("employee_id", c.pick("Staff no.", "Employee code", "Token no."), f"{rng.choice('EPS')}{rng.randint(1020, 9880)}", "id",
             ("employee id", "employee number")),
           V("job", c.pick("Post", "Designation", "Role"), rng.choice(w.JOBS), "text", ("designation", "job title")),
           c.day("joined", c.pick("With us since", "Joined on"), joined, ("date of joining", "joining date")),
           c.day("paid_on", c.pick("Paid on", "Credited on"), printed_paid, ("payment date", "date of payment", "salary date"))]
    if c.layout == 2:
        gap = max(p.measure(v.label + ":", bold=True) for v in who) + 24
        for v in who:
            p.pair(60, y, v, gap, bold=True)
            y += 40
        y += 18
    else:
        for i, v in enumerate(who):
            p.pair(60 + (i % 2) * 460, y + (i // 2) * 42, v, size=20, limit=250)
        y += 3 * 42 + 20

    earnings = [V(f"earning{i}", name, c.money(a), "number", (f"{name} amount", f"{name} earning")) for i, (name, a) in enumerate(earn, 1)]
    cutting = [V(f"cut{i}", name, c.money(a), "number", (f"{name} deduction", f"{name} amount")) for i, (name, a) in enumerate(cut, 1)]
    gross_v = V("gross", c.pick("Gross pay", "Total earnings", "Earned in all"), c.money(shown_gross), "number", ("gross pay", "gross salary", "total earnings", "gross earnings"))
    cuts_v = V("cuts", c.pick("Total deductions", "Taken off", "Total recoveries"), c.money(cuts), "number", ("total deductions", "deductions"))
    net_v = V("net", c.pick("Net pay", "Take-home pay", "Paid to bank"), c.money(shown_net), "number", ("net pay", "net salary", "take home", "net amount"))
    c.link("sum", *(v.id for v in earnings), "gross")
    c.link("sum", *(v.id for v in cutting), "cuts")
    c.link("sum", "net", "cuts", "gross")
    if c.layout == 1:  # earnings beside deductions
        rows = [["Earnings", "Amount", "Deductions", "Amount"]]
        for i in range(4):
            left, right = earnings[i], cutting[i] if i < len(cutting) else None
            rows.append([left.label, left, right and right.label, right])
        rows.append([gross_v.label, gross_v, cuts_v.label, cuts_v])
        y = p.table(60, y, [250, 190, 260, 180], rows, 48, 20, head=c.tint, bold_last=True, align=["left", "right", "left", "right"]) + 24
        p.rect(60, y, 940, y + 58, 2, c.accent, c.tint)
        p.put(80, y + 14, net_v.label, 24, True)
        p.put(920, y + 14, net_v, 24, True, "right")
        y += 82
    elif c.layout == 2:  # one under the other
        for title, values, last in (("Earnings", earnings, gross_v), ("Deductions", cutting, cuts_v)):
            p.put(60, y, title, 22, True, color=c.accent)
            y += 38
            for v in (*values, last):
                if v is last:
                    p.line(80, y - 3, 700, y - 3, 1)
                p.put(80, y, v.label, 21, v is last)
                p.put(700, y, v, 21, v is last, "right")
                y += 36
            y += 14
        p.put(60, y, net_v.label, 24, True)
        p.put(700, y, net_v, 24, True, "right")
        y += 56
    else:  # a single ledger with plus and minus
        rows = [["Head", "Added", "Taken off"]]
        rows += [[v.label, v, None] for v in earnings] + [[v.label, None, v] for v in cutting]
        rows += [[f"{gross_v.label} / {cuts_v.label}", gross_v, cuts_v]]
        y = p.table(60, y, [480, 200, 200], rows, 44, 20, grid=False, head=c.tint, align=["left", "right", "right"]) + 22
        p.pair(60, y + 10, net_v, size=25, bold=True)
        y += 60
    if "words_differ" in c.wanted or rng.random() < 0.5:
        p.pair(60, y, c.in_words("net_words", c.pick("Net pay in words", "In words"), shown_net, "net",
                                 ("net salary in words", "amount in words")), size=20)
        y += 44
    again = V("name_again", c.pick("Received by", "Account name", "Acknowledged by"), second, "name", ("name on account", "received by", "second mention of name"))
    p.pair(60, y, again)
    c.link("same", "name", "name_again")
    c.ai_note(y + 60)


# --- certificates ---

def certificate(c: Case):
    rng = c.rng
    college, student = rng.choice(w.COLLEGES), c.person()
    course = rng.choice(w.COURSES)
    years = 2 if course.startswith("Master") else 3
    done = date(rng.randint(2012, 2025), rng.randint(4, 8), rng.randint(2, 27))
    admitted = date(done.year - years, rng.randint(6, 8) if done.month >= 6 else 7, rng.randint(1, 5))
    born = date(admitted.year - rng.randint(17, 24), rng.randint(1, 12), rng.randint(1, 28))
    issued = done + timedelta(rng.randint(20, 120))
    shown_born, shown_done, shown_admitted, shown_name = born, done, admitted, student
    if "age_impossible" in c.wanted:
        shown_born = date(done.year - rng.randint(4, 11), born.month, born.day)
        c.problem("age_impossible", ["birth_date", "admission_date", "graduation_date"], "page",
                  "The person would have finished the course as a child.",
                  born.isoformat())
    if "reversed_dates" in c.wanted:
        shown_admitted = done + timedelta(rng.randint(8, (issued - done).days - 5))  # still before the issue date
        c.problem("reversed_dates", ["admission_date", "graduation_date"], "page", "The course ends before it starts.", admitted.isoformat())
    if "impossible_date" in c.wanted:
        shown_done = c.impossible(done, after=admitted, before=issued)
        c.problem("impossible_date", ["graduation_date"], "page", "This day does not exist.")
    if "wrong_name" in c.wanted:
        shown_name = w.misspell(rng, student)
        c.problem("wrong_name", ["name"], "none", "Only someone who knows this person can see that the name is wrong.", student)
    if "wrong_date" in c.wanted:
        shown_born = born.replace(year=born.year - rng.choice((1, 2, 3)))
        c.problem("wrong_date", ["birth_date"], "none", "The date is believable, so nothing on the page shows that it is wrong.", born.isoformat())
    second = shown_name
    if "names_differ" in c.wanted:
        second = w.misspell(rng, student)
        c.problem("names_differ", ["name", "name_again"], "page", f"The page names {shown_name}, then {second}.")

    name = V("name", c.pick("Name", "Awarded to", "Holder"), shown_name, "name", ("student name", "name", "recipient"))
    birth = c.day("birth_date", c.pick("Born on", "Date of birth", "Birth date"), shown_born, ("date of birth", "birth date"))
    start = c.day("admission_date", c.pick("Admitted on", "Course began", "Joined on"), shown_admitted, ("admission date", "enrolment date", "course start", "start date"))
    end = c.day("graduation_date", c.pick("Completed on", "Finished on", "Qualified on"), shown_done, ("graduation date", "completion date", "course end", "date of completion"))
    study = V("course", c.pick("Course", "Programme"), course, "text", ("degree", "course", "programme", "qualification"))
    given = c.day("issue_date", c.pick("Given on", "Issued on"), issued, ("issue date", "date of issue"))
    number = V("certificate_number", c.pick("Serial", "Certificate no.", "Register entry"),
               f"{''.join(x[0] for x in college.split()[:2])}-{rng.randint(10200, 98700)}", "id", ("certificate number", "serial number"))
    signer = V("signed_by", c.pick("Registrar", "Principal", "Dean"), c.person(), "name", ("signed by", "signatory", "registrar", "principal"))
    again = V("name_again", c.pick("Holder's name", "Register shows", "Entered in register as"), second, "name", ("second mention of name", "name in register"))
    # Some correct pages also give the name only once, so a single name says nothing.
    repeat = "names_differ" in c.wanted or ("wrong_name" not in c.wanted and rng.random() < 0.75)
    c.link("age", "birth_date", "graduation_date")
    c.link("order", "admission_date", "graduation_date")
    c.link("order", "graduation_date", "issue_date")
    if repeat:
        c.link("same", "name", "name_again")
    issuer = V("issuer", "Institution", college, "text", ("institution", "college", "university", "issued by"))

    if c.layout == 1:  # words in the middle, with a border
        p = c.start((1100, 1000), 25)
        for inset, width in ((22, 6), (36, 2)):
            p.rect(inset, inset, p.width - inset, p.height - inset - 40, width, c.accent)
        p.put(550, 76, issuer, 40, True, "center", color=c.accent, limit=940)
        p.put(550, 136, c.address(), 19, align="center")
        p.put(550, 190, c.title("CERTIFICATE", "Certificate of completion", "Statement of award"), 30, True, "center")
        y = p.para(130, 260, 840, ["This is to certify that ", with_hand(name, rng.random() < 0.4), ", born on ", birth, ", studied ", study,
                                   " at this institution. The course began on ", start, " and was completed on ", end, "."],
                   27, 1.75, "center")
        p.pair(110, y + 40, number, size=21)
        p.pair(110, y + 80, given, size=21)
        if repeat:
            p.pair(110, y + 120, again, size=21, limit=330)
        p.put(990, y + 70, with_hand(signer, True), 30, align="right")
        p.line(730, y + 118, 990, y + 118, 1)
        p.put(990, y + 126, signer.label, 20, align="right")
        if c.note:
            p.para(110, p.height - 100, 880, [V("ai_note", "Note", c.note, "text", ("note",))], 15)
    elif c.layout == 2:  # a coloured band and short lines
        p = c.start((1000, 1240), 24)
        p.rect(0, 0, 70, p.height, 0, c.accent, c.accent)
        p.put(120, 70, issuer, 34, True, limit=820)
        p.put(120, 118, c.address(), 19)
        p.put(120, 180, c.title("Course completion record", "Certificate"), 30, True, color=c.accent)
        y = 262
        for v in (name, birth, study, start, end):
            p.put(120, y, v.label, 18, color=(95, 95, 95))
            p.put(120, y + 28, v, 27)
            y += 88
        p.line(120, y, 940, y, 1)
        y += 26
        for v in (number, given, *([again] if repeat else [])):
            p.pair(120, y, v, size=21)
            y += 42
        p.put(120, y + 40, with_hand(signer, True), 30)
        p.put(120, y + 88, signer.label, 19)
        if c.note:
            p.para(120, y + 140, 820, [V("ai_note", "Note", c.note, "text", ("note",))], 15)
    else:  # a register table
        p = c.start((1000, 1180), 23)
        y = c.header(college, c.pick("Certificate of qualification", "Course certificate")) + 10
        y = p.para(60, y, 880, "The register of this college carries the entry below.", 22) + 16
        rows = [["Entry", "Detail"]] + [[v.label, v] for v in (name, birth, study, start, end, number, given)]
        y = p.table(60, y, [330, 550], rows, 54, 22, head=c.tint, align=["left", "left"]) + 34
        if repeat:
            y = p.para(60, y, 880, ["The certificate is handed to ", V(again.id, "Handed to", second, "name", again.names), " in person."], 22)
        p.put(940, y + 40, with_hand(signer, True), 28, align="right")
        p.put(940, y + 84, signer.label, 19, align="right")
        c.ai_note(y + 130)


# --- letters ---

EVENTS = (("weaving workshop", "Craft Centre, Hall B"), ("road safety talk", "Municipal Auditorium"),
          ("tree planting drive", "Riverfront Park, Gate 1"), ("coding camp", "Lab 3, Science Block"),
          ("yoga session", "Rooftop Studio"), ("debate meet", "Conference Room, West Wing"))


OFFICE = ("sender address", "organisation address", "office address")


def letter(c: Case):
    rng, layout = c.rng, c.layout
    sender, person = c.person(), c.person()
    title = "Ms." if person.split()[0] in w.WOMEN else "Mr."
    event, venue = rng.choice(EVENTS)
    written = date(rng.randint(2022, 2026), rng.randint(1, 10), rng.randint(2, 26))
    reply_by = written + timedelta(rng.randint(9, 16))
    held = reply_by + timedelta(rng.randint(5, 20))
    fee = rng.randrange(300, 4900, 50)
    shown_held, shown_name, reply_again, fee_again = held, person, reply_by, fee
    if "reversed_dates" in c.wanted:
        shown_held = reply_by - timedelta(rng.randint(3, 8))
        c.problem("reversed_dates", ["reply_by", "reply_by_again", "event_date"], "page", "The last day to reply is after the event.")
    if "impossible_date" in c.wanted:
        shown_held = c.impossible(held, after=reply_by + timedelta(3))
        c.problem("impossible_date", ["event_date"], "page", "This day does not exist.")
    if "wrong_name" in c.wanted:
        shown_name = w.misspell(rng, person)
        c.problem("wrong_name", ["recipient"], "none", "Only someone who knows this person can see that the name is wrong.", person)
    greeting = f"{title} {shown_name}"
    if "names_differ" in c.wanted:
        greeting = f"{title} {w.misspell(rng, person)}"
        c.problem("names_differ", ["recipient", "greeting_name"], "page", f"The address says {shown_name}, the greeting {greeting}.")
    elif rng.random() < 0.3:
        greeting = f"{title} {shown_name.split()[1]}"  # a correct short form, not a mistake
    if "deadlines_conflict" in c.wanted:
        reply_again = reply_by + timedelta(c.pick(-4, -3, -2, 2, 3))
        c.problem("deadlines_conflict", ["reply_by", "reply_by_again"], "page", "Two different last dates are given.")
    if "amounts_conflict" in c.wanted:
        fee_again = w.wrong_number(rng, fee, 100, 9999)
        c.problem("amounts_conflict", ["fee", "fee_again"], "page", f"The fee is given as {fee} and as {fee_again}.")

    who = V("recipient", "To", f"{title} {shown_name}", "name", ("recipient", "addressee", "recipient name", "name"))
    dear = V("greeting_name", "Dear", greeting, "name", ("greeting", "name in greeting", "salutation"))
    if "wrong_name" in c.wanted or ("names_differ" not in c.wanted and rng.random() < 0.2):
        dear = "Madam" if title == "Ms." else "Sir"  # then the name is given only once
    where = V("recipient_address", "Address", c.place(), "text", ("recipient address", "address"))
    day = c.day("letter_date", "Date", written, ("letter date", "date of letter"))
    about = V("subject", c.pick("Subject", "Re", "About"), f"Your place at the {event}", "text", ("subject",))
    at = c.day("event_date", "Event date", shown_held, (f"{event} date", "date of event", f"{event}", "held on"))
    on = c.weekday("event_weekday", "Day", at, shown_held)
    place = V("venue", "Venue", venue, "text", ("place", "location"))
    hour = V("time", "Time", c.pick("10:30 am", "4:00 pm", "9:15 am", "11 am"), "text", ("start time", "event time"))
    by = c.day("reply_by", c.pick("Reply by", "Confirm by"), reply_by, ("reply by", "deadline", "confirmation deadline", "confirm by", "last date to reply"))
    by2 = c.day("reply_by_again", c.pick("Last day for replies", "Replies close on"), reply_again,
                ("second deadline", "last date for replies", "reply deadline", "replies close"))
    cost = V("fee", "Fee", c.money(fee), "number", ("fee", "amount", "charge"))
    cost2 = V("fee_again", c.pick("Fee to bring", "Amount to pay"), c.money(fee_again), "number", ("second fee", "amount payable", "fee to pay"))
    sign = with_hand(V("sender", "Yours sincerely", sender, "name", ("sender", "signed by", "signatory")), rng.random() < 0.6)
    c.link("same", "recipient", "greeting_name")
    c.link("same", "reply_by", "reply_by_again")
    c.link("same", "fee", "fee_again")
    c.link("order", "letter_date", "reply_by")
    c.link("order", "reply_by", "event_date")

    p = c.start((1000, c.pick(1240, 1300)), c.pick(23, 24, 25))
    group = rng.choice(("Hastinagar Science Circle", "Nandanvan Arts Collective", "Gulmohar Neighbourhood Trust", "Jalvihar Readers Forum"))
    issuer = V("issuer", "From", group, "text", ("organisation", "sender organisation", "institution", "letterhead"))
    if layout == 2:  # an office memo with a small table on top
        p.put(60, 60, issuer, 32, True, color=c.accent)
        p.put(60, 110, c.title("Office memo", "Short note"), 24)
        rows = [["To", who], ["Address", where], ["Date", day], [about.label, about]]
        y = p.table(60, 164, [170, 710], rows, 46, 22, align=["left", "left"]) + 40
        y = p.para(60, y, 880, ["Dear ", dear, ","]) + 14
        y = p.para(60, y, 880, ["A seat is held in your name for the ", event, " on ", *on, " at ", hour, ". It meets at ", place, "."]) + 14
        y = p.para(60, y, 880, ["Kindly tell us by ", by, " if you will come. The fee is ", cost, "."]) + 20
        p.rect(60, y, 940, y + 104, 1, c.accent, c.tint)
        p.pair(80, y + 14, by2, size=22, bold=True)
        p.pair(80, y + 58, cost2, size=22, bold=True)
        y += 140
    else:
        if layout == 1:
            p.put(60, 60, issuer, 32, True, color=c.accent)
            p.put(60, 108, c.address(names=OFFICE), 19)
            p.line(60, 146, 940, 146, 2, c.accent)
            p.put(940, 172, day, align="right")
        else:
            p.put(500, 56, issuer, 34, True, "center")
            p.put(500, 106, c.address(names=OFFICE), 19, align="center")
            p.put(60, 172, day)
        y = 216
        p.put(60, y, who)
        p.put(60, y + 38, where)
        y += 104
        p.pair(60, y, about, bold=True)
        y = p.para(60, y + 58, 880, ["Dear ", dear, ","]) + 14
        if layout == 1:
            y = p.para(60, y, 880, ["Thank you for writing to us. We are glad to keep a place for you at the ", event,
                                    ", which will be held on ", *on, " from ", hour, " at ", place, ". Please let us know by ", by,
                                    " whether you can attend."]) + 14
            y = p.para(60, y, 880, ["The fee of ", cost, " covers all materials and tea. Bring a photo card and this letter with you."]) + 14
            y = p.para(60, y, 880, ["We cannot hold places after replies close on ", by2, ". Please pay ", cost2, " at the desk."]) + 24
        else:
            y = p.para(60, y, 880, ["We are writing about the ", event, ". The main points are below."]) + 10
            for text, *parts in (("When", *on), ("Starts", hour), ("Where", place), ("Fee", cost), (by.label, by)):
                p.put(90, y, "-")
                p.put(116, y, f"{text}:")
                p.para(330, y, 610, parts)
                y += 42
            y = p.para(60, y + 14, 880, ["If we do not hear from you by ", by2, ", your place will go to the next person on the list. "
                                         "You may pay the ", cost2, " by cheque or in cash."]) + 24
    p.put(60, y, c.pick("Yours sincerely,", "With good wishes,", "Regards,"))
    p.put(60, y + 48, sign, 30 if sign.hand else 24)
    p.put(60, y + 98, c.pick("Secretary", "Course organiser", "For the committee"), 20)
    c.ai_note(y + 150)


# --- agreements and notices ---

def agreement(c: Case):
    (_rent, _service, _notice)[c.layout - 1](c)


def _parties(c, first_role, second_role):
    """Two people, each named at the top and again beside the signature."""
    one, two = c.person(), c.person()
    second = two
    if "names_differ" in c.wanted:
        second = w.misspell(c.rng, two)
        c.problem("names_differ", ["party_two", "party_two_signature"], "page", f"The page names {two}, but {second} signs.")
    c.link("same", "party_one", "party_one_signature")
    c.link("same", "party_two", "party_two_signature")
    return (V("party_one", first_role, one, "name", (f"{first_role} name", "first party")),
            V("party_two", second_role, two, "name", (f"{second_role} name", "second party")),
            V("party_one_signature", f"Signed, {first_role}", one, "name", (f"{first_role} signature", "first signature")),
            V("party_two_signature", f"Signed, {second_role}", second, "name", (f"{second_role} signature", "second signature")))


def _term(c, months, earlier=()):
    """A start and an end date. earlier: the ids of other dates that a reversed end also comes before."""
    rng = c.rng
    begin = date(rng.randint(2022, 2026), rng.randint(1, 12), 1)
    last = date(begin.year + (begin.month + months - 1) // 12, (begin.month + months - 1) % 12 + 1, 1) - timedelta(1)
    if "reversed_dates" in c.wanted:
        last = last.replace(year=begin.year - 1, day=min(last.day, 28))
        c.problem("reversed_dates", [*earlier, "start_date", "end_date"], "page", "The agreement ends before it starts.")
    if "impossible_date" in c.wanted:
        last = c.impossible(last, after=begin)
        c.problem("impossible_date", ["end_date"], "page", "This day does not exist.")
    c.link("order", "start_date", "end_date")
    return (c.day("start_date", "Starts on", begin, ("start date", "commencement date", "from", "beginning")),
            c.day("end_date", "Ends on", last, ("end date", "expiry date", "to", "until")), begin)


def _signatures(p, y, left, right):
    for x, v in ((60, left), (540, right)):
        p.put(x, y, with_hand(v, True), 28)
        p.line(x, y + 46, x + 360, y + 46, 1)
        p.put(x, y + 54, v.label.replace("Signed, ", ""), 19)


def _rent(c):
    rng = c.rng
    owner, tenant, owner_sign, tenant_sign = _parties(c, *c.pick(("Owner", "Tenant"), ("Landlord", "Occupant"), ("First party", "Second party")))
    start, end, begin = _term(c, 11, ("signed_on",))
    rent = rng.randrange(6500, 28000, 250)
    deposit = rent * rng.choice((2, 3))
    rent_again = rent
    if "amounts_conflict" in c.wanted:
        rent_again = w.wrong_number(rng, rent, 1000, 99999)
        c.problem("amounts_conflict", ["rent", "rent_again"], "page", f"The rent is given as {rent} and as {rent_again}.")
    c.link("same", "rent", "rent_again")
    periods = ["30 days", "60 days", "90 days"] if rng.random() < 0.5 else ["one month", "two months", "three months"]
    period = period_again = rng.choice(periods)
    if "period_differs" in c.wanted:
        period_again = rng.choice([x for x in periods if x != period])
        c.problem("period_differs", ["notice_period", "notice_period_again"], "page",
                  f"The notice is given as {period} and as {period_again}.")
    c.link("same", "notice_period", "notice_period_again")
    p = c.start((1000, 1480), 23)
    p.put(500, 56, c.title("RENT AGREEMENT", "LEAVE AND LICENCE DEED", "Agreement to let a house"), 32, True, "center")
    signed = c.day("signed_on", "Made on", begin - timedelta(rng.randint(3, 20)), ("agreement date", "date of agreement", "date", "signed on"))
    c.link("order", "signed_on", "start_date")
    y = p.para(60, 128, 880, ["This paper was made on ", signed, " between ", owner, f" (the {owner.label.lower()}) and ", tenant,
                              f" (the {tenant.label.lower()})."]) + 18
    clauses = [
        ["The house at ", V("property", "Property", c.place(), "text", ("address", "property address", "house")), " is let for living in only."],
        ["The letting begins on ", start, " and ends on ", end, "."],
        ["The rent is ", V("rent", "Monthly rent", c.money(rent), "number", ("rent", "monthly rent")), " (",
         c.in_words("rent_words", "Rent in words", rent, "rent", ("monthly rent in words", "amount in words")),
         ") for each month, paid by the 7th."],
        ["A deposit of ", V("deposit", "Deposit", c.money(deposit), "number", ("security deposit", "deposit amount")), " is held and returned at the end."],
        ["Either side may end this paper with ", V("notice_period", "Notice period", period, "text", ("notice", "notice to end the agreement")),
         " of written notice."],
        ["Small repairs are done by the ", tenant.label.lower(), "; large repairs are done by the ", owner.label.lower(), "."]]
    for i, clause in enumerate(clauses, 1):
        p.put(60, y, f"{i}.")
        y = p.para(104, y, 836, clause) + 12
    y += 16
    p.rect(60, y, 940, y + 104, 1, c.accent, c.tint)
    p.pair(80, y + 16, V("rent_again", c.pick("Rent per month, as agreed", "Rent recorded here"), c.money(rent_again), "number",
                         ("rent recorded", "rent as agreed", "second rent")), size=22, bold=True)
    p.pair(80, y + 56, V("notice_period_again", c.pick("Notice to leave, as agreed", "Notice recorded here"), period_again, "text",
                         ("notice recorded", "notice as agreed", "second notice period")), size=22, bold=True)
    _signatures(p, y + 162, owner_sign, tenant_sign)
    c.ai_note(y + 282)


def _service(c):
    rng = c.rng
    client, maker, client_sign, maker_sign = _parties(c, *c.pick(("Client", "Contractor"), ("Customer", "Service provider")))
    start, end, begin = _term(c, rng.choice((3, 6)))
    jobs = rng.sample(("Painting", "Wiring", "Garden work", "Roof repair", "Plumbing", "Tiling", "Carpentry"), 3)
    costs = [rng.randrange(4000, 26000, 500) for _ in jobs]
    total = sum(costs)
    shown, again = total, total
    if "total_wrong" in c.wanted:
        shown = again = w.wrong_number(rng, total, 1000, 99999)
        c.problem("total_wrong", ["stage1", "stage2", "stage3", "price_total"], "page", f"The parts add up to {total}, not {shown}.", str(total))
    if "amounts_conflict" in c.wanted:
        again = w.wrong_number(rng, shown, 1000, 99999)
        c.problem("amounts_conflict", ["price", "price_total"], "page", f"The price is given as {again} and as {shown}.")
    c.link("same", "price", "price_total")
    c.link("sum", "stage1", "stage2", "stage3", "price_total")
    p = c.start((1000, 1400), 23)
    y = c.header(rng.choice(w.COMPANIES), c.pick("Service contract", "Work agreement", "Contract for repairs"))
    p.pair(60, y, client, 200)
    p.pair(60, y + 42, maker, 200)
    y += 104
    y = p.para(60, y, 880, ["The work begins on ", start, " and must be finished by ", end, ". The agreed price for all work is ",
                            V("price", "Agreed price", c.money(again), "number", ("price", "contract price", "total price")), "."]) + 18
    rows = [["Work", c.pick("Cost", "Price", "Charge")]]
    rows += [[job, V(f"stage{i}", f"{job}, {rows[0][1]}", c.money(cost), "number", (job, f"{job} cost", f"{job} amount"))]
             for i, (job, cost) in enumerate(zip(jobs, costs), 1)]
    total_label = c.pick("Whole job", "Total", "All work together")
    rows.append([total_label, V("price_total", total_label, c.money(shown), "number", ("total", "total cost", "total price in table"))])
    y = p.table(60, y, [600, 280], rows, 50, 22, head=c.tint, bold_last=True, align=["left", "right"]) + 26
    y = p.para(60, y, 880, "Half the price is paid at the start and half when the work is done. Changes must be agreed in writing by both sides.")
    _signatures(p, y + 60, client_sign, maker_sign)
    c.ai_note(y + 190)


def _notice(c):
    rng = c.rng
    body = rng.choice(("Nandanvan Ward Office", "Gulmohar Residents Society", "Hastinagar Traders Committee", "Jalvihar Town Library"))
    posted = date(rng.randint(2022, 2026), rng.randint(1, 10), rng.randint(2, 26))
    last_day = posted + timedelta(rng.randint(10, 24))
    meeting = last_day + timedelta(rng.randint(6, 15))  # after every last date
    fine = rng.randrange(100, 950, 50)
    shown_last, last_again, fine_again = last_day, last_day, fine
    if "reversed_dates" in c.wanted:
        shown_last = last_again = posted - timedelta(rng.randint(4, 30))
        c.problem("reversed_dates", ["notice_date", "last_date", "last_date_again"], "page", "The last date is before the notice was posted.")
    if "impossible_date" in c.wanted:
        meeting = c.impossible(meeting, after=last_day)
        c.problem("impossible_date", ["meeting_date"], "page", "This day does not exist.")
    if "deadlines_conflict" in c.wanted:
        last_again = shown_last + timedelta(c.pick(-3, -2, 2, 3, 5))
        c.problem("deadlines_conflict", ["last_date", "last_date_again"], "page", "Two different last dates are given.")
    if "amounts_conflict" in c.wanted:
        fine_again = w.wrong_number(rng, fine, 50, 999)
        c.problem("amounts_conflict", ["fine", "fine_again"], "page", f"The late charge is given as {fine} and as {fine_again}.")
    c.link("same", "last_date", "last_date_again")
    c.link("same", "fine", "fine_again")
    c.link("order", "notice_date", "last_date")
    form, task = c.pick(("parking permit form", "renew their permits"), ("health camp form", "register their families"), ("plot allotment form", "claim a plot"))
    p = c.start((1000, c.pick(1200, 1280)), 25)
    y = c.header(body, c.pick("PUBLIC NOTICE", "NOTICE TO ALL MEMBERS", "Notice"))
    p.pair(60, y, V("notice_number", c.pick("Notice no.", "Ref."), f"{rng.randint(12, 98)}/{posted.year}", "id", ("notice number", "reference number")), size=22)
    p.pair(540, y, c.day("notice_date", c.pick("Posted on", "Date"), posted, ("notice date", "date", "date of notice")), size=22)
    y += 70
    y = p.para(60, y, 880, [f"All members are asked to {task}. The {form} must reach the office by ",
                            c.day("last_date", "Last date", shown_last, ("deadline", "last date", f"{form} deadline", "submission deadline")),
                            ". Forms that come late will be charged ", V("fine", "Late charge", c.money(fine), "number", ("late fee", "fine", "penalty")), "."]) + 18
    met = c.day("meeting_date", "Meeting date", meeting, ("meeting", "date of meeting"))
    y = p.para(60, y, 880, ["A meeting will be held on ", *c.weekday("meeting_weekday", "Meeting day", met, meeting), " at ",
                            V("time", "Time", c.pick("5:30 pm", "6 pm", "11:00 am"), "text", ("meeting time",)), " in ",
                            V("venue", "Venue", c.pick("the main hall", "the reading room", "the courtyard"), "text", ("place", "meeting place")), "."]) + 26
    p.rect(60, y, 940, y + 130, 2, c.accent, c.tint)
    p.put(80, y + 12, c.pick("In short", "Please remember"), 23, True)
    p.pair(80, y + 48, c.day("last_date_again", c.pick("Forms close on", "Hand in before the end of"), last_again,
                             ("forms close", "closing date", "second deadline")), size=22)
    p.pair(80, y + 86, V("fine_again", c.pick("Charge for late forms", "Late forms pay"), c.money(fine_again), "number",
                         ("late form charge", "second late charge")), size=22)
    signer = V("signed_by", c.pick("Secretary", "Ward officer", "Librarian"), c.person(), "name", ("signed by", "signatory"))
    p.put(940, y + 180, with_hand(signer, rng.random() < 0.6), 28, align="right")
    p.put(940, y + 226, signer.label, 20, align="right")
    c.ai_note(y + 290)


MAKERS = {"mark_sheet": mark_sheet, "bill": bill, "salary_slip": salary_slip, "certificate": certificate,
          "letter": letter, "agreement_or_notice": agreement}

# Which mistakes each layout can carry.
CAN_CARRY = {
    **{("mark_sheet", n): ("typed_mark_differs", "total_wrong", "above_max", "typed_name_differs", "impossible_date", "words_differ")
       for n in (1, 2)},
    ("mark_sheet", 3): ("typed_mark_differs", "total_wrong", "above_max", "typed_name_differs", "impossible_date"),
    ("bill", 1): ("total_wrong", "reversed_dates", "impossible_date", "line_amount_wrong", "tax_wrong", "words_differ"),
    ("bill", 2): ("amounts_conflict", "total_wrong", "deadlines_conflict", "reversed_dates", "impossible_date"),
    ("bill", 3): ("total_wrong", "line_amount_wrong", "change_wrong", "impossible_date"),
    **{("salary_slip", n): ("total_wrong", "names_differ", "reversed_dates", "impossible_date", "words_differ") for n in (1, 2, 3)},
    **{("certificate", n): ("age_impossible", "names_differ", "reversed_dates", "impossible_date", "wrong_name", "wrong_date")
       for n in (1, 2, 3)},
    **{("letter", n): ("names_differ", "deadlines_conflict", "amounts_conflict", "reversed_dates", "impossible_date", "wrong_name",
                       "wrong_weekday") for n in (1, 2, 3)},
    ("agreement_or_notice", 1): ("reversed_dates", "names_differ", "amounts_conflict", "impossible_date", "words_differ", "period_differs"),
    ("agreement_or_notice", 2): ("reversed_dates", "names_differ", "amounts_conflict", "total_wrong", "impossible_date"),
    ("agreement_or_notice", 3): ("deadlines_conflict", "amounts_conflict", "impossible_date", "reversed_dates", "wrong_weekday"),
}
# Pairs that would hide or change each other.
CLASHES = [{"reversed_dates", "impossible_date"}, {"age_impossible", "wrong_date"}, {"age_impossible", "impossible_date"},
           {"wrong_name", "names_differ"}, {"deadlines_conflict", "impossible_date"}, {"deadlines_conflict", "reversed_dates"},
           {"total_wrong", "amounts_conflict"}, {"typed_mark_differs", "typed_name_differs"}, {"total_wrong", "typed_name_differs"},
           {"wrong_weekday", "impossible_date"}]


def make(rng, kind: str, layout: int, wanted=(), note=None) -> Case:
    case = Case(rng, layout, tuple(wanted), note)
    MAKERS[kind](case)
    case.finish()
    ids = [v.id for v, _ in case.page.values]
    assert len(ids) == len(set(ids)), f"value used twice in {kind} {layout}"
    # Keep only links between values that are really on the page.
    case.links = [x for x in case.links if set(x["values"]) <= set(ids)]
    planted = [p["type"] for p in case.problems]
    assert sorted(planted) == sorted(wanted), f"{kind} {layout}: wanted {wanted}, planted {planted}"
    assert all(set(p["values"]) <= set(ids) for p in case.problems)
    return case
