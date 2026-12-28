"""New page shapes and new wording, used by no development page and no page of the first final set.

Value ids are the same as in documents.py, so that the same scoring and the same consistency check can be used.
Layouts 4 and 5 are new for every type; layout 6 of agreement_or_notice is a new Hindi notice.
"""
from datetime import date, timedelta
from decimal import Decimal

from . import wording as w
from .documents import _goods, _term
from .page import Value as V, with_hand

HINDI_MONEY = ("plain", "indian", "slash")
HINDI_DATES = ("slash", "dash", "dot")


def _hindi_styles(c):
    c.date_style = c.rng.choice(HINDI_DATES)
    c.money_style = c.rng.choice(HINDI_MONEY)


def _sheet(c, size, base=23):
    return c.start((size[0], size[1]), base)


def _sign(c, p, x, y, v, under, align="right", hand=None):
    hand = c.rng.random() < 0.5 if hand is None else hand
    p.put(x, y, with_hand(v, hand), 27 if hand else 23, align=align)
    p.put(x, y + 44, under, 18, align=align)


# ---------------------------------------------------------------- mark sheets

def _marks(c, count, limits):
    rng = c.rng
    exam_day = date(rng.randint(2022, 2026), rng.randint(2, 11), rng.randint(3, 27))
    parts = rng.sample(w.SUBJECTS, count)
    scores = [rng.randint(round(m * 0.34), round(m * 0.95)) for m in limits]
    if "above_max" in c.wanted:
        i = rng.randrange(count)
        scores[i] = limits[i] + rng.randint(1, 7)
        c.problem("above_max", [f"part{i + 1}", f"max{i + 1}"], "page", "These marks are more than the maximum.")
    total, total_limit = sum(scores), sum(limits)
    printed = total
    ids = [f"part{i + 1}" for i in range(count)]
    if "total_wrong" in c.wanted:
        printed = w.wrong_number(rng, total, 10, total_limit - 1)
        c.problem("total_wrong", [*ids, "total"], "page", f"The parts add up to {total}, not {printed}.", str(total))
    printed_day = exam_day
    if "impossible_date" in c.wanted:
        printed_day = c.impossible(exam_day)
        c.problem("impossible_date", ["exam_date"], "page", "This day does not exist.")
    for i in ids:
        c.link("max", i, i.replace("part", "max"))
    c.link("sum", *ids, "total")
    c.link("max", "total", "total_max")
    return parts, scores, printed, total_limit, printed_day


def _typed(c, student, roll, printed_total, total_limit):
    rng = c.rng
    name, mark = student, printed_total
    if "typed_mark_differs" in c.wanted:
        mark = w.wrong_number(rng, printed_total, 5, total_limit - 1)
        c.problem("typed_mark_differs", ["total"], "typed_file", f"The paper says {printed_total}, the typed file {mark}.", str(printed_total))
    if "typed_name_differs" in c.wanted:
        name = f"{student.split()[0]} {rng.choice([n for n in w.LAST if n not in student])}"
        c.problem("typed_name_differs", ["name"], "typed_file", f"The paper says {student}, the typed file {name}.", student)
    c.typed = [(roll, name, str(mark), str(total_limit))]
    rolls, names = {roll}, {student, name}
    while len(c.typed) < 9:
        digits = [ch if not ch.isdigit() or i < len(roll) - 2 else rng.choice("0123456789") for i, ch in enumerate(roll)]
        other_roll, other = "".join(digits), c.person()
        if other_roll in rolls or other in names:
            continue
        rolls.add(other_roll)
        names.add(other)
        c.typed.append((other_roll, other, str(rng.randint(round(total_limit * 0.3), round(total_limit * 0.95))), str(total_limit)))


def _num(id, label, n, names=(), limit=None, hand=False):
    also = (f"{n}/{limit}",) if limit else ()
    return V(id, label, str(n), "number", names, also, hand)


def mark4(c):
    """A score card: the total stands in a box above the table; columns are Sl, Code, Paper, Ceiling, Earned."""
    rng = c.rng
    student, school = c.person(), rng.choice(w.SCHOOLS)
    roll = f"{rng.choice('GHNPQ')}{rng.randint(20100, 98900)}"
    count = rng.choice((4, 5, 6))
    limits = [rng.choice((25, 50, 75, 100))] * count if rng.random() < 0.5 else [rng.choice((25, 50, 75, 100)) for _ in range(count)]
    parts, scores, printed, total_limit, day = _marks(c, count, limits)
    p = _sheet(c, (1000, 1360))
    p.put(60, 46, V("issuer", "School", school, "text", ("institution", "school", "issued by")), 33, True, color=c.accent, limit=880)
    p.put(60, 96, c.address(), 18)
    p.put(60, 134, c.title("SCORE CARD", "Term assessment card", "Progress card"), 27, True)
    p.line(60, 176, 940, 176, 3, c.accent)
    y = 196
    who = [V("name", "Learner", student, "name", ("student name", "name", "learner name", "candidate name", "student")),
           V("roll_number", "Enrolment code", roll, "id", ("roll number", "enrolment number", "roll no", "enrollment code", "code")),
           V("class", "Batch", c.pick("Grade 9 Indus", "Grade 11 Narmada", "Grade 10 Tapti", "Year 1 Commerce"), "text", ("class", "grade", "standard", "section")),
           c.day("exam_date", "Sat on", day, ("exam date", "date of examination", "held on", "date", "sat on date"))]
    for v in who:
        p.pair(60, y, v, 210, size=21)
        y += 40
    total_word, max_word = c.pick(("Marks in all", "Out of a possible"), ("Card total", "Card ceiling"), ("Combined score", "Highest possible"))
    total_v = _num("total", total_word, printed, ("total", "total marks", "grand total", "total score", "marks obtained", "combined score", "card total", "marks in all"), total_limit)
    limit_v = _num("total_max", max_word, total_limit, ("maximum total", "maximum marks", "total maximum marks", "maximum", "out of", "highest possible", "card ceiling", "total maximum"))
    p.rect(560, 196, 940, 356, 3, c.accent, c.tint)
    p.put(750, 210, total_word, 22, True, "center")
    p.put(750, 244, total_v, 46, True, "center")
    p.pair(590, 312, limit_v, size=19, limit=80)
    y += 24
    ceil, earn = c.pick(("Ceiling", "Earned"), ("Highest", "Gained"), ("Out of", "Score"))
    rows = [["Sl", "Code", "Paper title", ceil, earn]]
    for i, (name, score, limit) in enumerate(zip(parts, scores, limits), 1):
        code = V(f"code{i}", f"{name}, Code", f"{name[:2].upper()}-{rng.randint(101, 499)}", "id", (f"{name} code", "paper code", "code"))
        rows.append([str(i), code, name,
                     _num(f"max{i}", f"{name}, {ceil}", limit, (f"{name} maximum", f"{name} max marks", f"{name} highest", f"{name} ceiling", f"{name} out of")),
                     _num(f"part{i}", f"{name}, {earn}", score, (name, f"{name} marks", f"{name} score", f"{name} earned", f"{name} gained", f"{name} marks obtained"), limit)])
    y = p.table(60, y, [70, 160, 370, 140, 140], rows, 50, 21, rng.random() < 0.6, c.tint, align=["center", "left", "left", "center", "center"]) + 30
    if "words_differ" in c.wanted or rng.random() < 0.5:
        p.pair(60, y, c.in_words("total_words", "Score spelt out", printed, "total", ("total in words", "marks in words", "score in words", "in words"), money=False, high=total_limit - 1), size=21)
        y += 46
    p.para(60, y, 880, "Parents are asked to sign the card and send it back within a week of receiving it.", 18)
    y += 90
    _sign(c, p, 940, y, V("signed_by", "Section coordinator", c.person(), "name", ("signed by", "signature", "coordinator", "signatory")), "Section coordinator")
    c.ai_note(y + 96)
    _typed(c, student, roll, printed, total_limit)


HINDI_SUBJECTS = ("हिन्दी", "गणित", "विज्ञान", "इतिहास", "भूगोल", "अंग्रेज़ी", "संस्कृत", "अर्थशास्त्र")
HINDI_ENGLISH = dict(zip(HINDI_SUBJECTS, ("Hindi", "Mathematics", "Science", "History", "Geography", "English", "Sanskrit", "Economics")))


def mark5(c):
    """Subjects as running lines with dot leaders, and the total inside a sentence. With c.hindi: a Hindi mark sheet table."""
    rng = c.rng
    student, school = c.person(), rng.choice(w.SCHOOLS)
    roll = f"{rng.randint(230000, 269999)}"
    count = rng.choice((3, 4, 5))
    limits = [rng.choice((50, 80, 100))] * count
    parts, scores, printed, total_limit, day = _marks(c, count, limits)
    if c.hindi:
        _hindi_styles(c)
        day_v = c.day("exam_date", "परीक्षा की तारीख", day, ("exam date", "date of examination", "date", "परीक्षा तिथि", "तारीख"))
        parts = rng.sample(HINDI_SUBJECTS, count)
        hindi_school = c.pick("आदर्श विद्या मंदिर", "नवोदय ज्ञान विद्यालय", "सरस्वती शिक्षा निकेतन")
        p = _sheet(c, (1000, 1300))
        p.put(500, 50, V("issuer", "विद्यालय", hindi_school, "text", ("institution", "school", "issued by", "विद्यालय")), 36, True, "center", color=c.accent)
        p.put(500, 106, c.address(), 18, align="center")
        p.put(500, 144, c.title("अंकतालिका", "वार्षिक परीक्षा परिणाम"), 29, True, "center")
        y = 210
        who = [V("name", "विद्यार्थी का नाम", student, "name", ("student name", "name", "नाम", "छात्र का नाम", "विद्यार्थी", "candidate name")),
               V("roll_number", "अनुक्रमांक", roll, "id", ("roll number", "roll no", "रोल नंबर")),
               V("class", "कक्षा", c.pick("आठवीं", "नौवीं", "दसवीं"), "text", ("class", "standard", "grade")), day_v]
        for v in who:
            p.pair(70, y, v, 280, size=23, bold=True)
            y += 46
        y += 20
        rows = [["विषय", "पूर्णांक", "प्राप्तांक"]]
        for i, (name, score, limit) in enumerate(zip(parts, scores, limits), 1):
            english = HINDI_ENGLISH[name]
            rows.append([name, _num(f"max{i}", f"{name}, पूर्णांक", limit, (f"{english} maximum", f"{name} अधिकतम अंक", f"{english} max marks")),
                         _num(f"part{i}", f"{name}, प्राप्तांक", score, (name, english, f"{english} marks", f"{name} अंक", f"{english} marks obtained"), limit)])
        total_v = _num("total", "कुल योग", printed, ("total", "total marks", "grand total", "कुल", "कुल अंक", "योग", "कुल योग प्राप्तांक", "total marks obtained"), total_limit)
        limit_v = _num("total_max", "कुल योग, पूर्णांक", total_limit, ("maximum total", "maximum marks", "कुल पूर्णांक", "पूर्णांक योग", "total maximum", "कुल अधिकतम अंक"))
        rows.append(["कुल योग", limit_v, total_v])
        y = p.table(70, y, [420, 220, 220], rows, 54, 23, True, c.tint, True) + 40
        p.para(70, y, 860, "यह अंकतालिका विद्यालय के अभिलेख के आधार पर दी गई है।", 20)
        y += 90
        _sign(c, p, 930, y, V("signed_by", "प्रधानाचार्य", c.person(), "name", ("principal", "signed by", "signature", "हस्ताक्षर")), "प्रधानाचार्य")
        c.ai_note(y + 100)
    else:
        p = _sheet(c, (1000, 1320))
        y = c.header(school, c.pick("Result memorandum", "Grade communication", "Scholastic result notice")) + 8
        y = p.para(60, y, 880, ["The result of ", V("name", "Result of", student, "name", ("student name", "name", "candidate name", "student", "result for")),
                                ", register number ", V("roll_number", "register number", roll, "id", ("roll number", "register no", "registration number")),
                                ", of ", V("class", "class", c.pick("Class VIII Lotus", "Class XII Arts", "Class IX Cedar"), "text", ("standard", "grade")),
                                ", for the examination of ", c.day("exam_date", "examination of", day, ("exam date", "date of examination", "date", "held on")),
                                " is set out below."], 23) + 26
        for i, (name, score, limit) in enumerate(zip(parts, scores, limits), 1):
            p.put(90, y, name, 23)
            dots = "." * 14
            p.put(470, y, dots, 20, color=(120, 120, 120))
            p.put(700, y, _num(f"part{i}", name, score, (f"{name} marks", f"{name} score", f"{name} secured", f"{name} marks obtained")), 23, align="right")
            p.put(722, y, "of", 21)
            p.put(810, y, _num(f"max{i}", f"{name}, maximum", limit, (f"{name} maximum", f"{name} max marks", f"{name} out of", f"{name} of")), 23, align="right")
            y += 50
        y += 26
        total_v = _num("total", "secured", printed, ("total", "total marks", "grand total", "altogether", "secured", "total secured", "marks secured", "has secured", "altogether secured", "marks obtained"), total_limit)
        limit_v = _num("total_max", "out of", total_limit, ("maximum total", "maximum marks", "total maximum", "maximum", "marks of", "out of total"))
        y = p.para(60, y, 880, ["Altogether the candidate has secured ", total_v, " marks out of ", limit_v, " in this examination."], 25) + 24
        if "words_differ" in c.wanted or rng.random() < 0.5:
            y = p.para(60, y, 880, ["Written out, the marks secured are ",
                                    c.in_words("total_words", "marks secured are", printed, "total", ("total in words", "marks in words", "written out", "in words"), money=False, high=total_limit - 1), "."], 22) + 20
        _sign(c, p, 940, y + 50, V("signed_by", "Head of examinations", c.person(), "name", ("signed by", "signature", "signatory", "examiner")), "Head of examinations")
        c.ai_note(y + 150)
    _typed(c, student, roll, printed, total_limit)


# ---------------------------------------------------------------- bills

def _due_pair(c, issued_label, due_label, names):
    rng = c.rng
    issued = date(rng.randint(2022, 2026), rng.randint(1, 10), rng.randint(2, 24))
    due = issued + timedelta(rng.randint(10, 25))
    printed = due
    if "reversed_dates" in c.wanted:
        printed = issued - timedelta(rng.randint(3, 20))
    if "impossible_date" in c.wanted:
        printed = c.impossible(due, after=issued)
    return issued, due, printed


HEADS = ("Tuition fee", "Library fee", "Laboratory charge", "Sports fee", "Examination fee", "Development fund", "Transport fee", "Activity charge")
HINDI_HEADS = (("शिक्षण शुल्क", "tuition fee"), ("पुस्तकालय शुल्क", "library fee"), ("प्रयोगशाला शुल्क", "laboratory fee"), ("खेल शुल्क", "sports fee"),
               ("परीक्षा शुल्क", "examination fee"), ("विकास निधि", "development fund"))


def bill4(c):
    """A fee challan: fee heads without quantities, the sum in a bar, and a bank copy below. With c.hindi: a Hindi challan."""
    rng = c.rng
    payer = c.person()
    hindi = c.hindi
    if hindi:
        _hindi_styles(c)
    issued, due, printed_due = _due_pair(c, "", "", ())
    count = rng.choice((3, 4, 5))
    heads = rng.sample(HINDI_HEADS, count) if hindi else [(h, h.lower()) for h in rng.sample(HEADS, count)]
    amounts = [rng.randrange(150, 6500, 50) for _ in heads]
    total = sum(amounts)
    printed = total
    ids = [f"head{i}" for i in range(1, count + 1)]
    if "total_wrong" in c.wanted:
        printed = w.wrong_number(rng, total, 100, 99999)
        c.problem("total_wrong", [*ids, "total"], "page", f"The heads add up to {total}, not {printed}.", str(total))
    slip_total, slip_due = printed, printed_due
    if "amounts_conflict" in c.wanted:
        slip_total = w.wrong_number(rng, printed, 100, 99999)
        c.problem("amounts_conflict", ["total", "slip_total"], "page", f"The challan says {printed}, the bank copy {slip_total}.")
    if "deadlines_conflict" in c.wanted:
        slip_due = due + timedelta(c.pick(-3, 3, 4, 6))
        c.problem("deadlines_conflict", ["due_date", "slip_due"], "page", "Two different last dates are given.")
    if "impossible_date" in c.wanted:
        c.problem("impossible_date", ["due_date", "slip_due"], "page", "This day does not exist.")
    if "reversed_dates" in c.wanted:
        c.problem("reversed_dates", ["bill_date", "due_date", "slip_due"], "page", "The payment is due before the challan was made.")
    c.link("sum", *ids, "total")
    c.link("same", "total", "slip_total")
    c.link("same", "due_date", "slip_due")
    c.link("order", "bill_date", "due_date")
    p = _sheet(c, (1000, 1380))
    college = c.pick("आदर्श महाविद्यालय", "नवजीवन विद्यापीठ") if hindi else rng.choice(w.COLLEGES)
    y = c.header(college, c.pick("शुल्क चालान",) if hindi else c.pick("Fee challan", "Fee deposit slip", "Remittance challan"))
    T = dict(bno="बैंक प्रति क्रमांक", no="चालान संख्या", date="जारी करने की तारीख", who="विद्यार्थी का नाम", due="जमा करने की अंतिम तारीख", head="शुल्क मद", amt="राशि",
             sum="कुल देय राशि", words="शब्दों में", bank="बैंक प्रति", bamt="जमा राशि", bdue="अंतिम तारीख") if hindi else \
        dict(bno="Reference on bank copy", no="Challan number", date="Raised on", who="Depositor", due="Deposit before", head="Fee head", amt="Rupees",
             sum=c.pick("Sum to be deposited", "Challan value", "To be remitted"), words="Value in words", bank="BANK COPY", bamt=c.pick("Remit", "Deposit value"), bdue=c.pick("Not later than", "Closing date"))
    number = f"{rng.choice(('CH', 'FD', 'RM'))}/{rng.randint(10100, 98900)}"
    top = [V("bill_number", T["no"], number, "id", ("challan number", "bill number", "receipt number", "challan no")),
           c.day("bill_date", T["date"], issued, ("challan date", "bill date", "date", "issue date", "raised on", "date of issue", "तारीख")),
           V("customer", T["who"], payer, "name", ("student name", "name", "depositor", "customer", "payer", "नाम", "विद्यार्थी")),
           c.day("due_date", T["due"], printed_due, ("due date", "last date", "pay by", "last date of payment", "deposit before", "अंतिम तारीख"))]
    for v in top:
        p.pair(60, y, v, 380 if hindi else 280, size=21, bold=True)
        y += 42
    y += 14
    rows = [[T["head"], T["amt"]]]
    for i, ((head, english), amount) in enumerate(zip(heads, amounts), 1):
        rows.append([head, V(f"head{i}", head, c.money(amount), "number", (english, f"{english} amount", f"{head} राशि", f"{head} amount"))])
    y = p.table(60, y, [620, 260], rows, 48, 22, True, c.tint, align=["left", "right"]) + 14
    total_names = ("total", "total amount", "amount payable", "grand total", "bill total", "sum to be deposited", "challan value", "to be remitted", "कुल", "कुल राशि", "देय राशि", "total payable")
    total_v = V("total", T["sum"], c.money(printed), "number", total_names)
    p.rect(60, y, 940, y + 60, 0, c.accent, c.accent)
    p.put(80, y + 14, T["sum"], 24, True, color="white")
    p.put(920, y + 14, total_v, 24, True, "right", color="white")
    y += 80
    if not hindi and printed == int(printed):
        p.pair(60, y, c.in_words("total_words", T["words"], printed, "total", ("amount in words", "total in words", "in words", "value in words")), size=20)
        y += 44
    y += 24
    for x in range(40, 960, 26):
        p.line(x, y, x + 14, y, 2, (110, 110, 110))
    y += 22
    p.put(500, y, T["bank"], 22, True, "center")
    y += 44
    slip = [V("slip_account", T["bno"], number, "id", ("challan number on bank copy", "bank copy reference", "account", "challan number")),
            V("slip_total", T["bamt"], c.money(slip_total), "number", ("bank copy amount", "amount on slip", "remit", "deposit value", "जमा राशि", "amount", "total on bank copy")),
            c.day("slip_due", T["bdue"], slip_due, ("bank copy last date", "due date on slip", "not later than", "closing date", "अंतिम तारीख", "last date on bank copy"))]
    for v in slip:
        p.pair(60, y, v, 320 if hindi else 250, size=21)
        y += 40
    c.ai_note(y + 40)


def bill5(c):
    """A counter bill with a discount and two half taxes; the amount to pay stands at the top."""
    rng = c.rng
    if "impossible_date" in c.wanted:
        pass
    day = date(rng.randint(2022, 2026), rng.randint(1, 12), rng.randint(2, 26))
    shown_day = day
    if "impossible_date" in c.wanted:
        shown_day = c.impossible(day)
        c.problem("impossible_date", ["bill_date"], "page", "This day does not exist.")
    buyer = c.person()
    items, amounts = _goods(c, rng.choice((3, 4, 5)))
    taxable = sum(amounts)
    discount = rng.randrange(20, max(30, taxable // 10), 10)
    base = taxable - discount
    half = rng.choice(("2.5", "6", "9"))
    cgst = (Decimal(base) * Decimal(half) / 100).quantize(Decimal("0.01"))
    sgst = cgst
    if "tax_wrong" in c.wanted:
        right = sgst
        sgst = Decimal(w.wrong_number(rng, int(sgst), 1, 99999)) + sgst % 1
        c.problem("tax_wrong", ["subtotal", "discount", "sgst"], "page", f"{half}% of {base} is {right}, not {sgst}.", str(right))
    total = base + cgst + sgst
    printed = total
    ids = ["subtotal", "discount", "cgst", "sgst"]
    if "total_wrong" in c.wanted:
        printed = Decimal(w.wrong_number(rng, int(total), 10, 99999)) + total % 1
        c.problem("total_wrong", [*ids, "total"], "page", f"The parts come to {total}, not {printed}.", str(total))
    c.link("sum", *(f"amount{i + 1}" for i in range(len(items))), "subtotal")
    c.link("sum", *ids, "total")
    p = _sheet(c, (900, 1400), 22)
    p.put(450, 36, V("issuer", "Seller", rng.choice(w.SHOPS), "text", ("shop name", "store", "issued by", "seller")), 34, True, "center", color=c.accent, limit=840)
    p.put(450, 88, c.address(), 18, align="center")
    p.put(450, 122, c.title("COUNTER BILL", "Sales slip", "Retail invoice"), 24, True, "center")
    top_word = c.pick("YOU PAY", "Settle this amount", "Bill comes to")
    total_names = ("total", "total amount", "amount payable", "grand total", "you pay", "amount to pay", "net amount", "bill amount", "bill comes to", "settle this amount", "to pay", "net payable", "total payable")
    total_v = V("total", top_word, c.money(printed), "number", total_names)
    p.rect(40, 166, 860, 242, 3, c.accent, c.tint)
    p.put(66, 188, top_word, 28, True)
    p.put(834, 184, total_v, 34, True, "right")
    y = 266
    for v in (V("bill_number", "Voucher", f"{rng.choice('VWX')}{rng.randint(1000, 9999)}", "id", ("bill number", "voucher number", "invoice number", "receipt number", "voucher no")),
              c.day("bill_date", "Sale date", shown_day, ("bill date", "date", "date of sale", "invoice date")),
              V("customer", "Sold in the name of", buyer, "name", ("customer name", "customer", "buyer", "name", "sold to", "in the name of"))):
        p.pair(50, y, v, 300, size=21)
        y += 38
    y += 16
    for i, ((name, q, r), amount) in enumerate(zip(items, amounts), 1):
        p.put(50, y, V(f"item{i}", f"Item {i}", name, "text", (f"item {i} name", f"item {i} description", "item", "article")), 22, True)
        p.put(80, y + 32, V(f"quantity{i}", f"{name}, pieces", str(q), "number", (f"{name} quantity", f"{name} qty", f"item {i} quantity")), 21)
        p.put(150, y + 32, "pcs at", 20)
        p.put(250, y + 32, V(f"rate{i}", f"{name}, each", c.money(r), "number", (f"{name} rate", f"{name} price", f"{name} unit price", f"item {i} rate", f"{name} pcs at")), 21)
        p.put(850, y + 32, V(f"amount{i}", f"{name}, comes to", c.money(amount), "number", (f"{name} amount", f"{name} total", f"item {i} amount", name)), 21, align="right")
        y += 76
    p.line(50, y, 850, y, 2)
    y += 16
    for v in (V("subtotal", "Goods before reduction", c.money(taxable), "number", ("subtotal", "sub total", "items total", "goods total", "before reduction")),
              V("discount", "Less: counter rebate", c.money(discount), "number", ("discount", "rebate", "counter rebate", "less")),
              V("cgst", f"CGST @ {half}%", c.money(cgst), "number", ("cgst", "central tax", f"cgst {half}%", "central gst")),
              V("sgst", f"SGST @ {half}%", c.money(sgst), "number", ("sgst", "state tax", f"sgst {half}%", "state gst"))):
        p.put(420, y, v.label, 21)
        p.put(850, y, v, 21, align="right")
        y += 40
    y += 14
    if printed == int(printed):
        p.para(50, y, 800, ["Say ", c.in_words("total_words", "Say", int(printed), "total", ("amount in words", "total in words", "in words")), " is payable at the counter."], 20)
        y += 70
    elif "words_differ" in c.wanted:
        raise ValueError("needs a whole amount")
    p.put(450, y + 10, c.pick("Keep this slip for exchange.", "No refund without this slip."), 19, align="center")
    c.ai_note(y + 60)


# ---------------------------------------------------------------- salary slips

def _salary(c):
    rng = c.rng
    worker = c.person()
    year, month = rng.randint(2022, 2026), rng.randint(1, 11)
    paid = date(year, month, rng.randint(24, 28))
    joined = date(year - rng.randint(1, 9), rng.randint(1, 12), rng.randint(1, 28))
    if "reversed_dates" in c.wanted:
        joined = paid + timedelta(rng.randint(70, 400))
        c.problem("reversed_dates", ["joined", "paid_on"], "page", "The person was paid before joining.")
    shown_paid = paid
    if "impossible_date" in c.wanted:
        shown_paid = c.impossible(paid, same_month=True)
        c.problem("impossible_date", ["paid_on"], "page", "This day does not exist.")
    basic = rng.randrange(13000, 46000, 250)
    earn = [(c.pick("Base wage", "Basic salary"), basic), (c.pick("Housing support", "HRA"), basic * 2 // 5),
            (c.pick("Conveyance", "Commute support"), rng.randrange(900, 3600, 100)), (c.pick("Meal allowance", "Skill premium", "Shift bonus"), rng.randrange(500, 4200, 50))]
    cut = [(c.pick("PF share", "Retirement fund"), basic * 12 // 100), (c.pick("Tax at source", "Profession levy"), c.pick(300, 750, 1350)),
           (c.pick("Mess charges", "Loan instalment", "Welfare fund"), rng.randrange(150, 1700, 50))]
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
    c.link("order", "joined", "paid_on")
    c.link("sum", *(f"earning{i}" for i in range(1, 5)), "gross")
    c.link("sum", *(f"cut{i}" for i in range(1, 4)), "cuts")
    c.link("sum", "net", "cuts", "gross")
    c.link("same", "name", "name_again")
    who = dict(
        name=V("name", "Payee", worker, "name", ("employee name", "name", "payee", "worker", "staff name", "employee")),
        employee_id=V("employee_id", c.pick("Payroll number", "Works number"), f"{rng.choice('KLNW')}{rng.randint(10200, 98800)}", "id", ("employee id", "employee number", "payroll number", "staff number", "works number")),
        job=V("job", c.pick("Engaged as", "Position held"), rng.choice(w.JOBS), "text", ("designation", "job title", "position", "role", "post", "engaged as")),
        joined=c.day("joined", c.pick("Service from", "First day of service"), joined, ("date of joining", "joining date", "joined on", "service from", "first day of service", "with us since")),
        paid_on=c.day("paid_on", c.pick("Transferred on", "Money sent on"), shown_paid, ("payment date", "date of payment", "salary date", "paid on", "credited on", "transferred on")))
    earnings = [V(f"earning{i}", n, c.money(a), "number", (f"{n} amount", f"{n} earning")) for i, (n, a) in enumerate(earn, 1)]
    cutting = [V(f"cut{i}", n, c.money(a), "number", (f"{n} deduction", f"{n} amount")) for i, (n, a) in enumerate(cut, 1)]
    totals = dict(
        gross=V("gross", c.pick("All earnings", "Before recoveries"), c.money(shown_gross), "number", ("gross pay", "gross salary", "total earnings", "gross", "gross earnings", "all earnings", "before recoveries", "earnings total")),
        cuts=V("cuts", c.pick("All recoveries", "Held back in all"), c.money(cuts), "number", ("total deductions", "deductions", "total recoveries", "all recoveries", "held back", "recoveries total")),
        net=V("net", c.pick("Sent to your account", "In hand this month"), c.money(shown_net), "number", ("net pay", "net salary", "take home", "net amount", "net", "amount credited", "sent to account", "in hand")))
    title = f"{c.pick('Earnings statement', 'Remuneration advice')} for {w.MONTHS[month - 1]} {year}"
    return who, earnings, cutting, totals, shown_net, second, title


def _again(second, label):
    return V("name_again", label, second, "name", ("name on account", "second mention of name", "account holder", "beneficiary", "name", "received by", label.lower()))


def salary4(c):
    """A transfer advice: the amount sent stands at the top; then what was earned and what was held back."""
    rng = c.rng
    company = rng.choice(w.COMPANIES)
    who, earnings, cutting, t, net, second, title = _salary(c)
    p = _sheet(c, (1000, 1420), 22)
    y = c.header(company, title)
    p.rect(60, y, 940, y + 86, 2, c.accent, c.tint)
    p.put(84, y + 28, t["net"].label, 27, True)
    p.put(916, y + 24, t["net"], 34, True, "right")
    y += 112
    for v in who.values():
        p.pair(60, y, v, 320, size=21)
        y += 38
    y += 16
    for heading, values, last in (("What you earned", earnings, t["gross"]), ("What was held back", cutting, t["cuts"])):
        rows = [[heading, "Rs"]] + [[v.label, v] for v in values] + [[last.label, last]]
        y = p.table(60, y, [600, 280], rows, 42, 21, rng.random() < 0.5, c.tint, True, ["left", "right"]) + 24
    if "words_differ" in c.wanted or rng.random() < 0.5:
        p.pair(60, y, c.in_words("net_words", "Amount sent, in words", net, "net", ("net pay in words", "amount in words", "in words")), size=20)
        y += 44
    p.pair(60, y, _again(second, "Beneficiary"), size=21)
    c.ai_note(y + 56)


def salary5(c):
    """Pay parts side by side as columns, one table for earnings and one for deductions."""
    rng = c.rng
    company = rng.choice(w.COMPANIES)
    who, earnings, cutting, t, net, second, title = _salary(c)
    p = _sheet(c, (1200, 1060), 22)
    y = c.header(company, title)
    for i, v in enumerate(who.values()):
        p.pair(60 + (i % 2) * 560, y + (i // 2) * 40, v, size=20, limit=300)
    y += 3 * 40 + 24
    for values, last in ((earnings, t["gross"]), (cutting, t["cuts"])):
        cells = [*values, last]
        width = 1080 // len(cells)
        y = p.table(60, y, [width] * len(cells), [[v.label for v in cells], cells], 56, 19, True, c.tint, align=["center"] * len(cells)) + 30
    p.put(60, y, t["net"].label, 26, True)
    p.put(1140, y, t["net"], 28, True, "right")
    p.line(60, y + 44, 1140, y + 44, 3)
    y += 66
    if "words_differ" in c.wanted or rng.random() < 0.5:
        p.pair(60, y, c.in_words("net_words", "In words", net, "net", ("net pay in words", "amount in words")), size=20)
        y += 44
    p.pair(60, y, _again(second, "Credited to the account of"), size=21)
    c.ai_note(y + 56)


# ---------------------------------------------------------------- certificates

def _person_record(c):
    rng = c.rng
    student = c.person()
    course = rng.choice(w.COURSES)
    years = 2 if course.startswith("Master") else 3
    done = date(rng.randint(2012, 2025), rng.randint(4, 8), rng.randint(2, 27))
    admitted = date(done.year - years, rng.randint(6, 8) if done.month >= 6 else 7, rng.randint(1, 5))
    born = date(admitted.year - rng.randint(17, 24), rng.randint(1, 12), rng.randint(1, 28))
    issued = done + timedelta(rng.randint(20, 120))
    sb, sd, sa, name = born, done, admitted, student
    if "age_impossible" in c.wanted:
        sb = date(done.year - rng.randint(4, 11), born.month, born.day)
        c.problem("age_impossible", ["birth_date", "admission_date", "graduation_date"], "page", "The person would have finished as a child.", born.isoformat())
    if "reversed_dates" in c.wanted:
        sa = done + timedelta(rng.randint(8, (issued - done).days - 5))
        c.problem("reversed_dates", ["admission_date", "graduation_date"], "page", "The course ends before it starts.", admitted.isoformat())
    if "impossible_date" in c.wanted:
        sd = c.impossible(done, after=admitted, before=issued)
        c.problem("impossible_date", ["graduation_date"], "page", "This day does not exist.")
    if "wrong_name" in c.wanted:
        name = w.misspell(rng, student)
        c.problem("wrong_name", ["name"], "none", "Only someone who knows this person can see that the name is wrong.", student)
    if "wrong_date" in c.wanted:
        sb = born.replace(year=born.year - rng.choice((1, 2, 3)))
        c.problem("wrong_date", ["birth_date"], "none", "The date is believable.", born.isoformat())
    second = name
    if "names_differ" in c.wanted:
        second = w.misspell(rng, student)
        c.problem("names_differ", ["name", "name_again"], "page", f"The page names {name}, then {second}.")
    repeat = "names_differ" in c.wanted or ("wrong_name" not in c.wanted and rng.random() < 0.75)
    c.link("age", "birth_date", "graduation_date")
    c.link("order", "admission_date", "graduation_date")
    c.link("order", "graduation_date", "issue_date")
    if repeat:
        c.link("same", "name", "name_again")
    return name, course, sb, sa, sd, issued, second, repeat


NAME_WORDS = ("student name", "name", "scholar", "candidate name", "holder", "pupil name", "name of student")
BIRTH_WORDS = ("date of birth", "birth date", "born on", "born", "dob")
START_WORDS = ("admission date", "date of admission", "course start", "start date", "joined on", "enrolment date", "admitted on", "date of entry")
END_WORDS = ("completion date", "graduation date", "course end", "date of completion", "completed on", "leaving date", "date of leaving")
ISSUE_WORDS = ("issue date", "date of issue", "issued on", "date", "given on")


def cert4(c):
    """A leaving certificate with numbered entries."""
    rng = c.rng
    name, course, born, start, done, issued, second, repeat = _person_record(c)
    college = rng.choice(w.COLLEGES)
    p = _sheet(c, (1000, 1360), 23)
    y = c.header(college, c.pick("Leaving certificate", "Transfer certificate", "Record of studies")) + 6
    p.pair(60, y, V("certificate_number", "Folio", f"{rng.choice(('TC', 'LC', 'RS'))}/{rng.randint(1010, 9890)}", "id", ("certificate number", "folio number", "serial number", "folio")), size=20)
    y += 52
    entries = [V("name", "Scholar's name as entered", name, "name", NAME_WORDS),
               c.day("birth_date", "Birth date as recorded", born, BIRTH_WORDS),
               V("course", "Studied for", course, "text", ("course", "programme", "degree", "studied for", "qualification")),
               c.day("admission_date", "Entered the college", start, (*START_WORDS, "entered the college", "entered on")),
               c.day("graduation_date", "Left after passing", done, (*END_WORDS, "left after passing", "passed on", "left on", "date of passing"))]
    for i, v in enumerate(entries, 1):
        p.put(70, y, f"{i}.", 23)
        p.put(120, y, v.label, 22)
        p.put(560, y, v, 24, True, limit=390)
        p.line(560, y + 36, 940, y + 36, 1, (150, 150, 150))
        y += 64
    y += 16
    if repeat:
        y = p.para(60, y, 880, ["Certified that the particulars above relating to ", V("name_again", "relating to", second, "name", ("second mention of name", "name in certification", "certified that", "particulars relating to", "name")), " agree with the college register."], 22) + 18
    p.pair(60, y + 10, c.day("issue_date", "Dated at the college office", issued, (*ISSUE_WORDS, "dated", "dated at the college office")), size=21)
    _sign(c, p, 940, y + 80, V("signed_by", "Head of institution", c.person(), "name", ("signed by", "signatory", "principal", "signature")), "Head of institution")
    c.ai_note(y + 190)


def cert5(c):
    """A character certificate in running words, read differently from the first set. With c.hindi: in Hindi."""
    rng = c.rng
    if c.hindi:
        _hindi_styles(c)
    name, course, born, start, done, issued, second, repeat = _person_record(c)
    number = f"{rng.choice(('PR', 'SN', 'KR'))}-{rng.randint(20100, 98900)}"
    p = _sheet(c, (1060, 1180), 24)
    p.rect(20, 20, p.width - 20, p.height - 70, 3, c.accent)
    if c.hindi:
        college = c.pick("आदर्श महाविद्यालय", "नवजीवन विद्यापीठ", "ज्ञानदीप संस्थान")
        hindi_course = {"Master of Commerce": "वाणिज्य स्नातकोत्तर", "Bachelor of Business Administration": "व्यवसाय प्रबंधन स्नातक", "Bachelor of Computer Applications": "कंप्यूटर अनुप्रयोग स्नातक",
                        "Diploma in Electrical Engineering": "विद्युत अभियांत्रिकी डिप्लोमा", "Diploma in Hotel Management": "होटल प्रबंधन डिप्लोमा", "Bachelor of Fine Arts": "ललित कला स्नातक"}[course]
        p.put(530, 56, V("issuer", "संस्थान", college, "text", ("institution", "college", "issued by", "महाविद्यालय")), 36, True, "center", color=c.accent)
        p.put(530, 112, c.address(), 18, align="center")
        p.put(530, 152, c.title("प्रमाण पत्र", "अध्ययन प्रमाण पत्र"), 30, True, "center")
        y = 220
        p.pair(70, y, V("certificate_number", "प्रमाण पत्र संख्या", number, "id", ("certificate number", "serial number", "क्रमांक", "संख्या")), size=21)
        y += 56
        y = p.para(70, y, 920, ["प्रमाणित किया जाता है कि ", V("name", "विद्यार्थी", name, "name", (*NAME_WORDS, "नाम", "विद्यार्थी का नाम", "प्रमाणित किया जाता है कि")),
                                " ने इस संस्थान में ", V("course", "पाठ्यक्रम", hindi_course, "text", ("course", "programme", "degree", "विषय")), " का अध्ययन किया है।"], 25, 1.8) + 14
        for v in (c.day("birth_date", "जन्म तिथि", born, (*BIRTH_WORDS, "जन्म की तारीख", "जन्मतिथि")),
                  c.day("admission_date", "प्रवेश की तारीख", start, (*START_WORDS, "प्रवेश तिथि")),
                  c.day("graduation_date", "उत्तीर्ण होने की तारीख", done, (*END_WORDS, "उत्तीर्ण तिथि", "passing date", "date of passing"))):
            p.pair(70, y, v, 340, size=23, bold=True)
            y += 46
        if repeat:
            y = p.para(70, y + 14, 920, ["हम ", V("name_again", "हम", second, "name", ("name", "second mention of name", "विद्यार्थी", "नाम")), " के उज्ज्वल भविष्य की कामना करते हैं।"], 23) + 10
        p.pair(70, y + 20, c.day("issue_date", "जारी करने की तारीख", issued, (*ISSUE_WORDS, "तारीख", "जारी तिथि")), size=21)
        _sign(c, p, 990, y + 80, V("signed_by", "प्राचार्य", c.person(), "name", ("principal", "signed by", "signatory", "हस्ताक्षर")), "प्राचार्य")
        c.ai_note(y + 190)
        return
    college = rng.choice(w.COLLEGES)
    p.put(530, 56, V("issuer", "Institution", college, "text", ("institution", "college", "university", "issued by")), 36, True, "center", color=c.accent, limit=960)
    p.put(530, 108, c.address(), 18, align="center")
    p.put(530, 150, c.title("TO WHOM IT MAY CONCERN", "Attestation of study", "Bonafide attestation"), 28, True, "center")
    y = 220
    p.pair(70, y, V("certificate_number", "Our reference", number, "id", ("certificate number", "reference number", "serial number", "our reference", "reference")), size=20)
    p.pair(700, y, c.day("issue_date", "Date", issued, ISSUE_WORDS), size=20)
    y += 60
    y = p.para(70, y, 920, ["The records of this office show that ", V("name", "records show that", name, "name", (*NAME_WORDS, "records show", "student")),
                            ", whose date of birth is ", c.day("birth_date", "date of birth is", born, BIRTH_WORDS),
                            ", was a regular student here. The name was placed on our rolls on ", c.day("admission_date", "placed on our rolls on", start, (*START_WORDS, "placed on our rolls", "on our rolls from", "rolls on")),
                            " and the final examination of the ", V("course", "final examination of the", course, "text", ("course", "programme", "degree", "examination of", "final examination")),
                            " was cleared on ", c.day("graduation_date", "was cleared on", done, (*END_WORDS, "cleared on", "was cleared", "date of passing", "passed on")), "."], 25, 1.75) + 20
    y = p.para(70, y, 920, "Conduct during the period of study was found to be good.", 22) + 20
    if repeat:
        y = p.para(70, y, 920, ["This is given to ", V("name_again", "given to", second, "name", ("second mention of name", "this is given to", "issued to", "name")), " on request, for whatever purpose it may serve."], 22) + 20
    _sign(c, p, 990, y + 40, V("signed_by", "Academic officer", c.person(), "name", ("signed by", "signatory", "signature")), "Academic officer")
    c.ai_note(y + 160)


# ---------------------------------------------------------------- letters

TOPICS = (("skill interview", "Block C, Seminar Hall"), ("document verification camp", "Room 7, Admin Wing"), ("apprentice selection round", "Workshop Shed, Bay 2"),
          ("scholarship hearing", "Council Chamber, second floor"), ("volunteer briefing", "Green Lawn Pavilion"))
HINDI_TOPICS = (("साक्षात्कार", "सभा कक्ष, प्रथम तल"), ("प्रमाण पत्र जाँच शिविर", "कमरा संख्या सात, प्रशासन भवन"), ("चयन परीक्षा", "मुख्य सभागार"))
BODIES = ("Nandanvan Youth Council", "Gulmohar Skill Mission", "Hastinagar Citizens Forum", "Jalvihar Welfare Society")


def _letter(c, topics):
    rng = c.rng
    person, sender = c.person(), c.person()
    topic, venue = rng.choice(topics)
    written = date(rng.randint(2022, 2026), rng.randint(1, 10), rng.randint(2, 24))
    reply = written + timedelta(rng.randint(8, 15))
    held = reply + timedelta(rng.randint(5, 18))
    fee = rng.randrange(200, 3900, 50)
    shown_held, name, reply_again, fee_again = held, person, reply, fee
    if "reversed_dates" in c.wanted:
        shown_held = reply - timedelta(rng.randint(3, 7))
        c.problem("reversed_dates", ["reply_by", "reply_by_again", "event_date"], "page", "The last day to reply is after the event.")
    if "impossible_date" in c.wanted:
        shown_held = c.impossible(held, after=reply + timedelta(3))
        c.problem("impossible_date", ["event_date"], "page", "This day does not exist.")
    if "wrong_name" in c.wanted:
        name = w.misspell(rng, person)
        c.problem("wrong_name", ["recipient"], "none", "Only someone who knows this person can see that the name is wrong.", person)
    second = name
    if "names_differ" in c.wanted:
        second = w.misspell(rng, person)
        c.problem("names_differ", ["recipient", "greeting_name"], "page", f"One place says {name}, another {second}.")
    if "deadlines_conflict" in c.wanted:
        reply_again = reply + timedelta(c.pick(-4, -3, -2, 2, 3))
        c.problem("deadlines_conflict", ["reply_by", "reply_by_again"], "page", "Two different last dates are given.")
    if "amounts_conflict" in c.wanted:
        fee_again = w.wrong_number(rng, fee, 100, 9999)
        c.problem("amounts_conflict", ["fee", "fee_again"], "page", f"The fee is given as {fee} and as {fee_again}.")
    c.link("same", "recipient", "greeting_name")
    c.link("same", "reply_by", "reply_by_again")
    c.link("same", "fee", "fee_again")
    c.link("order", "letter_date", "reply_by")
    c.link("order", "reply_by", "event_date")
    return person, sender, topic, venue, written, reply, shown_held, fee, name, second, reply_again, fee_again


def letter4(c):
    """A call letter with the particulars in a table and a tear-off slip."""
    rng = c.rng
    person, sender, topic, venue, written, reply, held, fee, name, second, reply_again, fee_again = _letter(c, TOPICS)
    title = "Ms." if person.split()[0] in w.WOMEN else "Mr."
    p = _sheet(c, (1000, 1440), 23)
    body = rng.choice(BODIES)
    p.put(60, 48, V("issuer", "From", body, "text", ("organisation", "sender organisation", "institution", "letterhead", "issued by", "from")), 33, True, color=c.accent, limit=880)
    p.put(60, 96, c.address(names=("sender address", "organisation address", "office address", "address")), 18)
    p.line(60, 134, 940, 134, 3, c.accent)
    p.pair(60, 156, c.day("letter_date", "Sent on", written, ("letter date", "date", "date of letter", "sent on")), size=21)
    p.pair(60, 208, V("recipient", "Candidate", f"{title} {name}", "name", ("recipient", "addressee", "recipient name", "name", "candidate", "candidate name", "to")), size=22, bold=True)
    p.pair(60, 250, V("recipient_address", "Residing at", c.place(), "text", ("recipient address", "address", "residing at")), size=21)
    y = 312
    p.put(60, y, c.title("CALL LETTER", "Letter of call", "Intimation"), 26, True)
    y += 52
    greeting = V("greeting_name", "Dear", f"{title} {second}" if "names_differ" in c.wanted or rng.random() < 0.6 else f"{title} {name.split()[1]}", "name", ("greeting", "name in greeting", "salutation", "dear"))
    y = p.para(60, y, 880, ["Dear ", greeting, ","]) + 8
    y = p.para(60, y, 880, ["You are called for the ", V("subject", "called for the", topic, "text", ("subject", "called for", "purpose", "event")), ". Please note the particulars."]) + 16
    day = c.day("event_date", "Date of appearing", held, ("event date", "date of event", "date of appearing", "date", f"{topic} date", "held on", "appearance date"))
    on = c.weekday("event_weekday", "Weekday", day, held)
    hour = V("time", "Reporting time", c.pick("9:00 am", "10:45 am", "2:15 pm", "3:30 pm"), "text", ("time", "start time", "reporting time", "event time"))
    place = V("venue", "Report at", venue, "text", ("venue", "place", "location", "report at"))
    fee_names = ("fee", "amount", "charge", "registration charge", "processing fee")
    rows = [["Date of appearing", day]]
    if len(on) > 1:
        rows.append(["Weekday", on[0]])
    rows += [["Reporting time", hour], ["Report at", place],
             ["Processing fee", V("fee", "Processing fee", c.money(fee), "number", fee_names)],
             ["Confirm on or before", c.day("reply_by", "Confirm on or before", reply, ("reply by", "confirm by", "deadline", "last date to reply", "confirm on or before", "confirmation date", "last date"))]]
    y = p.table(60, y, [380, 500], rows, 48, 22, True, c.tint, align=["left", "left"]) + 24
    y = p.para(60, y, 880, "Bring your original papers. No travel cost will be paid.", 21) + 14
    p.put(60, y, "For the selection committee,", 21)
    sign = V("sender", "For the selection committee", sender, "name", ("sender", "signed by", "signatory", "signature", "for the selection committee"))
    p.put(60, y + 38, with_hand(sign, rng.random() < 0.6), 28)
    y += 106
    for x in range(40, 960, 24):
        p.line(x, y, x + 12, y, 2, (110, 110, 110))
    y += 18
    p.put(500, y, "ACKNOWLEDGEMENT SLIP (return to the office)", 20, True, "center")
    y = p.para(60, y + 44, 880, ["I will attend. I shall send this slip by ",
                                  c.day("reply_by_again", "send this slip by", reply_again, ("second deadline", "slip last date", "send this slip by", "reply deadline", "last date for slip", "return by", "deadline", "last date")),
                                  " along with ", V("fee_again", "along with", c.money(fee_again), "number", ("second fee", "slip amount", "fee to pay", "amount", "along with", "fee", "amount enclosed")), " in cash."], 22) + 30
    p.put(60, y, "Signature of candidate: ______________________", 20)
    c.ai_note(y + 60)


def letter5(c):
    """A short invitation with numbered points. With c.hindi: in Hindi."""
    rng = c.rng
    if c.hindi:
        _hindi_styles(c)
    person, sender, topic, venue, written, reply, held, fee, name, second, reply_again, fee_again = _letter(c, HINDI_TOPICS if c.hindi else TOPICS)
    woman = person.split()[0] in w.WOMEN
    title = ("सुश्री" if woman else "श्री") if c.hindi else ("Ms." if woman else "Mr.")
    T = dict(date="दिनांक", to="सेवा में", at="पता", sub="विषय", dear="प्रिय", day="कार्यक्रम की तारीख", time="समय", place="स्थान", fee="शुल्क", by="उत्तर देने की अंतिम तारीख",
             by2="पुष्टि की आखिरी तारीख", fee2="जमा करने की राशि", bye="भवदीय") if c.hindi else \
        dict(date="Written on", to="For", at="Living at", sub="Matter", dear="Dear", day="Programme day", time="Opens at", place="Gather at", fee="Entry charge",
             by="Send your answer by", by2="Seats lapse after", fee2="Pay at the door", bye="Warmly")
    body = c.pick("जनकल्याण समिति", "युवा विकास मंच", "नागरिक सेवा संघ") if c.hindi else rng.choice(BODIES)
    p = _sheet(c, (1000, 1360), 23)
    p.put(500, 46, V("issuer", "प्रेषक" if c.hindi else "From", body, "text", ("organisation", "institution", "issued by", "from", "letterhead", "sender organisation")), 34, True, "center", color=c.accent)
    p.put(500, 100, c.address(names=("sender address", "organisation address", "office address", "address")), 18, align="center")
    p.pair(640, 146, c.day("letter_date", T["date"], written, ("letter date", "date", "date of letter", "written on", "तारीख")), size=21)
    y = 196
    p.pair(60, y, V("recipient", T["to"], f"{title} {name}", "name", ("recipient", "addressee", "name", "recipient name", "to", "for", "सेवा में", "नाम")), size=22, bold=True)
    p.pair(60, y + 40, V("recipient_address", T["at"], c.place(), "text", ("recipient address", "address", "पता", "living at")), size=21)
    y += 96
    p.pair(60, y, V("subject", T["sub"], f"{topic} के लिए आमंत्रण" if c.hindi else f"An invitation to the {topic}", "text", ("subject", "matter", "re", "विषय")), size=22)
    y += 56
    short = "names_differ" not in c.wanted and rng.random() < 0.3
    greeting = V("greeting_name", T["dear"], f"{title} {name.split()[1]}" if short else f"{title} {second}", "name", ("greeting", "name in greeting", "salutation", "प्रिय", "dear"))
    y = p.para(60, y, 880, [T["dear"] + " ", greeting, ","]) + 10
    y = p.para(60, y, 880, "आपको इस कार्यक्रम में आमंत्रित करते हुए हमें प्रसन्नता है। विवरण इस प्रकार है:" if c.hindi else "We would be glad to have you with us. Please note these points:") + 14
    points = [c.day("event_date", T["day"], held, ("event date", "date of event", "programme day", "held on", "कार्यक्रम तिथि", "date")),
              V("time", T["time"], c.pick("11:00", "14:30", "10:15", "16:45"), "text", ("time", "start time", "event time", "opens at")),
              V("venue", T["place"], venue, "text", ("venue", "place", "location", "स्थान", "gather at")),
              V("fee", T["fee"], c.money(fee), "number", ("fee", "amount", "charge", "entry charge", "शुल्क")),
              c.day("reply_by", T["by"], reply, ("reply by", "deadline", "last date to reply", "confirm by", "अंतिम तारीख", "send your answer by", "last date"))]
    for i, v in enumerate(points, 1):
        p.put(80, y, f"{i}.", 22)
        p.pair(124, y, v, 380, size=22)
        y += 46
    y += 16
    by2 = c.day("reply_by_again", T["by2"], reply_again, ("second deadline", "last date for replies", "reply deadline", "seats lapse after", "अंतिम तारीख", "आखिरी तारीख", "deadline", "last date"))
    cost2 = V("fee_again", T["fee2"], c.money(fee_again), "number", ("second fee", "amount payable", "fee to pay", "pay at the door", "amount", "शुल्क", "राशि", "fee"))
    p.rect(60, y, 940, y + 108, 2, c.accent, c.tint)
    p.pair(84, y + 16, by2, 400, size=22, bold=True)
    p.pair(84, y + 62, cost2, 400, size=22, bold=True)
    y += 150
    p.put(60, y, T["bye"] + ",", 22)
    p.put(60, y + 46, with_hand(V("sender", T["bye"], sender, "name", ("sender", "signed by", "signatory", "signature", "भवदीय")), rng.random() < 0.6), 27)
    p.put(60, y + 96, "सचिव" if c.hindi else "Convener", 20)
    c.ai_note(y + 150)


# ---------------------------------------------------------------- agreements, work orders and notices

def agreement4(c):
    """A hire agreement whose terms stand in a two-column table, with a schedule at the end."""
    rng = c.rng
    first, second_role = c.pick(("Lessor", "Hirer"), ("Lender", "Borrower"), ("Supplier", "Renter"))
    one, two = c.person(), c.person()
    signed_two = two
    if "names_differ" in c.wanted:
        signed_two = w.misspell(rng, two)
        c.problem("names_differ", ["party_two", "party_two_signature"], "page", f"The page names {two}, but {signed_two} signs.")
    start, end, begin = _term(c, rng.choice((6, 9, 11)), ("signed_on",))
    rent = rng.randrange(1500, 19000, 250)
    deposit = rent * rng.choice((2, 3, 4))
    again = rent
    if "amounts_conflict" in c.wanted:
        again = w.wrong_number(rng, rent, 1000, 99999)
        c.problem("amounts_conflict", ["rent", "rent_again"], "page", f"The charge is given as {rent} and as {again}.")
    periods = ["15 days", "45 days", "75 days"]
    period = period_again = rng.choice(periods)
    if "period_differs" in c.wanted:
        period_again = rng.choice([x for x in periods if x != period])
        c.problem("period_differs", ["notice_period", "notice_period_again"], "page", f"The warning is given as {period} and as {period_again}.")
    for a, b in (("rent", "rent_again"), ("notice_period", "notice_period_again"), ("party_one", "party_one_signature"), ("party_two", "party_two_signature")):
        c.link("same", a, b)
    goods = c.pick("Two sewing machines", "One goods tricycle", "A set of catering vessels", "One water pump", "Forty folding chairs")
    p = _sheet(c, (1000, 1460), 22)
    p.put(500, 52, c.title("HIRE AGREEMENT", "Terms of hire", "Agreement for hiring goods"), 31, True, "center")
    signed = c.day("signed_on", "Entered into on", begin - timedelta(rng.randint(3, 20)), ("agreement date", "date of agreement", "date", "signed on", "entered into on", "made on"))
    p.pair(60, 122, signed, size=21)
    one_names = (f"{first} name", "first party", first.lower(), "name")
    two_names = (f"{second_role} name", "second party", second_role.lower(), "name")
    words = c.in_words("rent_words", "Charge in words", rent, "rent", ("rent in words", "monthly charge in words", "amount in words", "in words"))
    rows = [["Term", "What was agreed"],
            [first, V("party_one", first, one, "name", one_names)],
            [second_role, V("party_two", second_role, two, "name", two_names)],
            ["Goods on hire", V("property", "Goods on hire", goods, "text", ("goods", "property", "item", "article"))],
            ["Hire runs from", V(start.id, "Hire runs from", start.text, "date", (*start.names, "hire runs from", "runs from"))],
            ["Hire runs until", V(end.id, "Hire runs until", end.text, "date", (*end.names, "hire runs until", "runs until"))],
            ["Charge each month", V("rent", "Charge each month", c.money(rent), "number", ("rent", "monthly rent", "monthly charge", "hire charge", "charge"))],
            ["Charge in words", words],
            ["Caution money", V("deposit", "Caution money", c.money(deposit), "number", ("deposit", "security deposit", "caution deposit"))],
            ["Warning to end", V("notice_period", "Warning to end", period, "text", ("notice period", "notice", "warning to end", "warning period"))]]
    y = p.table(60, 176, [300, 580], rows, 52, 21, True, c.tint, align=["left", "left"]) + 30
    y = p.para(60, y, 880, f"Damage beyond ordinary wear is paid for by the {second_role.lower()}. The goods stay the property of the {first.lower()}.", 21) + 26
    p.put(60, y, "SCHEDULE OF PAYMENT", 22, True, color=c.accent)
    y += 42
    for v in (V("rent_again", "Monthly instalment", c.money(again), "number", ("second rent", "monthly instalment", "instalment", "rent", "monthly charge")),
              V("notice_period_again", "Ending needs a warning of", period_again, "text", ("second notice period", "notice period", "warning", "notice", "ending needs a warning of"))):
        p.pair(60, y, v, 360, size=22)
        y += 42
    y += 30
    for x, v in ((60, V("party_one_signature", f"Signed, {first}", one, "name", (f"{first} signature", "first signature", first.lower(), "signature"))),
                 (540, V("party_two_signature", f"Signed, {second_role}", signed_two, "name", (f"{second_role} signature", "second signature", second_role.lower(), "signature")))):
        p.put(x, y, with_hand(v, True), 28)
        p.line(x, y + 48, x + 360, y + 48, 1)
        p.put(x, y + 56, v.label.replace("Signed, ", ""), 19)
    c.ai_note(y + 130)


def agreement5(c):
    """A work order with stages of payment; the order value stands above the stages."""
    rng = c.rng
    first, second_role = c.pick(("Ordering office", "Agency"), ("Buyer", "Vendor"), ("Trust", "Firm representative"))
    one, two = c.person(), c.person()
    signed_two = two
    if "names_differ" in c.wanted:
        signed_two = w.misspell(rng, two)
        c.problem("names_differ", ["party_two", "party_two_signature"], "page", f"The page names {two}, but {signed_two} signs.")
    start, end, begin = _term(c, rng.choice((3, 6)))
    jobs = rng.sample(("Site survey", "Material supply", "Installation", "Testing and handover", "Training visit", "Annual upkeep"), 3)
    costs = [rng.randrange(3000, 36000, 500) for _ in jobs]
    total = sum(costs)
    shown = value = total
    if "total_wrong" in c.wanted:
        shown = value = w.wrong_number(rng, total, 1000, 99999)
        c.problem("total_wrong", ["stage1", "stage2", "stage3", "price_total"], "page", f"The stages add up to {total}, not {shown}.", str(total))
    if "amounts_conflict" in c.wanted:
        value = w.wrong_number(rng, shown, 1000, 99999)
        c.problem("amounts_conflict", ["price", "price_total"], "page", f"The value is given as {value} and as {shown}.")
    for a, b in (("price", "price_total"), ("party_one", "party_one_signature"), ("party_two", "party_two_signature")):
        c.link("same", a, b)
    c.link("sum", "stage1", "stage2", "stage3", "price_total")
    p = _sheet(c, (1000, 1420), 22)
    y = c.header(rng.choice(w.COMPANIES), c.pick("Work order", "Purchase order for services", "Letter of award"))
    p.pair(60, y, V("party_one", first, one, "name", (f"{first} name", "first party", first.lower(), "name")), 280)
    p.pair(60, y + 42, V("party_two", second_role, two, "name", (f"{second_role} name", "second party", second_role.lower(), "name")), 280)
    y += 100
    p.rect(60, y, 940, y + 70, 2, c.accent, c.tint)
    p.pair(82, y + 20, V("price", "Order value", c.money(value), "number", ("price", "contract price", "contract value", "total price", "order value", "value of order")), size=26, bold=True)
    y += 94
    begun = V(start.id, "Commence", start.text, "date", (*start.names, "commence", "commencing", "start by"))
    ended = V(end.id, "close", end.text, "date", (*end.names, "close", "close by", "completion by", "complete by"))
    y = p.para(60, y, 880, ["Commence on ", begun, " and close the work by ", ended, ". Payment follows each stage."]) + 22
    total_label = c.pick("Value of all stages", "Stages together", "Sum of stages")
    rows = [["No.", "Stage of work", "Payable"]]
    rows += [[str(i), job, V(f"stage{i}", job, c.money(cost), "number", (f"{job} payable", f"{job} cost", f"{job} amount", f"{job}, payable"))] for i, (job, cost) in enumerate(zip(jobs, costs), 1)]
    rows.append([None, total_label, V("price_total", total_label, c.money(shown), "number", ("total", "total cost", "total price in table", "sum of stages", "stages together", "value of all stages", "total payable"))])
    y = p.table(60, y, [90, 510, 280], rows, 50, 22, True, c.tint, True, ["center", "left", "right"]) + 30
    y = p.para(60, y, 880, "Work that is not accepted must be done again without further charge.", 21) + 50
    for x, v in ((60, V("party_one_signature", f"Signed, {first}", one, "name", (f"{first} signature", "first signature", first.lower(), "signature"))),
                 (540, V("party_two_signature", f"Signed, {second_role}", signed_two, "name", (f"{second_role} signature", "second signature", second_role.lower(), "signature")))):
        p.put(x, y, with_hand(v, True), 28)
        p.line(x, y + 48, x + 360, y + 48, 1)
        p.put(x, y + 56, v.label.replace("Signed, ", ""), 19)
    c.ai_note(y + 130)


def notice6(c):
    """A Hindi notice."""
    rng = c.rng
    _hindi_styles(c)
    body = c.pick("ग्राम पंचायत कार्यालय, अमरापुर", "आवासीय कल्याण समिति", "नगर पुस्तकालय समिति")
    posted = date(rng.randint(2022, 2026), rng.randint(1, 10), rng.randint(2, 24))
    last = posted + timedelta(rng.randint(10, 22))
    meeting = last + timedelta(rng.randint(6, 14))
    fine = rng.randrange(50, 900, 50)
    shown_last, last_again, fine_again = last, last, fine
    if "reversed_dates" in c.wanted:
        shown_last = last_again = posted - timedelta(rng.randint(4, 30))
        c.problem("reversed_dates", ["notice_date", "last_date", "last_date_again"], "page", "The last date is before the notice.")
    if "impossible_date" in c.wanted:
        meeting = c.impossible(meeting, after=last)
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
    p = _sheet(c, (1000, 1260), 25)
    y = c.header(body, "सूचना")
    p.pair(60, y, V("notice_number", "सूचना संख्या", f"{rng.randint(12, 98)}/{posted.year}", "id", ("notice number", "reference number", "क्रमांक", "संख्या")), size=22)
    p.pair(580, y, c.day("notice_date", "दिनांक", posted, ("notice date", "date", "date of notice", "तारीख")), size=22)
    y += 70
    y = p.para(60, y, 880, ["सभी सदस्य अपना आवेदन पत्र ", c.day("last_date", "आवेदन पत्र", shown_last, ("last date", "deadline", "submission deadline", "अंतिम तारीख", "आवेदन की तारीख", "तक")),
                            " तक कार्यालय में जमा करें। देर से जमा करने पर विलंब शुल्क ", V("fine", "विलंब शुल्क", c.money(fine), "number", ("late fee", "fine", "late charge", "penalty", "शुल्क")), " लगेगा।"]) + 20
    y = p.para(60, y, 880, ["बैठक ", c.day("meeting_date", "बैठक", meeting, ("meeting date", "date of meeting", "meeting", "बैठक की तारीख")),
                            " को ", V("venue", "स्थान", c.pick("सामुदायिक भवन", "पुस्तकालय कक्ष", "मुख्य सभागार"), "text", ("venue", "place", "meeting place")), " में होगी।"]) + 30
    p.rect(60, y, 940, y + 136, 2, c.accent, c.tint)
    p.put(80, y + 12, "याद रखें", 24, True)
    p.pair(80, y + 52, c.day("last_date_again", "जमा करने की आखिरी तारीख", last_again, ("second deadline", "closing date", "last date", "अंतिम तारीख", "deadline")), 420, size=22)
    p.pair(80, y + 94, V("fine_again", "देरी पर देय राशि", c.money(fine_again), "number", ("second late charge", "late fee", "fine", "late charge", "विलंब शुल्क", "राशि")), 420, size=22)
    _sign(c, p, 940, y + 190, V("signed_by", "सचिव", c.person(), "name", ("secretary", "signed by", "signatory", "हस्ताक्षर")), "सचिव")
    c.ai_note(y + 300)


NEW = {("mark_sheet", 4): mark4, ("mark_sheet", 5): mark5, ("bill", 4): bill4, ("bill", 5): bill5, ("salary_slip", 4): salary4, ("salary_slip", 5): salary5,
       ("certificate", 4): cert4, ("certificate", 5): cert5, ("letter", 4): letter4, ("letter", 5): letter5,
       ("agreement_or_notice", 4): agreement4, ("agreement_or_notice", 5): agreement5, ("agreement_or_notice", 6): notice6}

MARK = ("typed_mark_differs", "total_wrong", "above_max", "typed_name_differs", "impossible_date", "words_differ")
SALARY = ("total_wrong", "names_differ", "reversed_dates", "impossible_date", "words_differ")
CERT = ("age_impossible", "names_differ", "reversed_dates", "impossible_date", "wrong_name", "wrong_date")
CARRY = {("mark_sheet", 4): MARK, ("mark_sheet", 5): MARK,
         ("bill", 4): ("total_wrong", "amounts_conflict", "deadlines_conflict", "reversed_dates", "impossible_date", "words_differ"),
         ("bill", 5): ("total_wrong", "line_amount_wrong", "tax_wrong", "words_differ", "impossible_date"),
         ("salary_slip", 4): SALARY, ("salary_slip", 5): SALARY, ("certificate", 4): CERT, ("certificate", 5): CERT,
         ("letter", 4): ("names_differ", "deadlines_conflict", "amounts_conflict", "reversed_dates", "impossible_date", "wrong_name", "wrong_weekday"),
         ("letter", 5): ("names_differ", "deadlines_conflict", "amounts_conflict", "reversed_dates", "impossible_date", "wrong_name"),
         ("agreement_or_notice", 4): ("reversed_dates", "names_differ", "amounts_conflict", "impossible_date", "words_differ", "period_differs"),
         ("agreement_or_notice", 5): ("reversed_dates", "names_differ", "amounts_conflict", "total_wrong", "impossible_date"),
         ("agreement_or_notice", 6): ("deadlines_conflict", "amounts_conflict", "impossible_date", "reversed_dates")}
# Hindi pages have no amounts in words.
HINDI_SLOTS = {("mark_sheet", 5), ("bill", 4), ("certificate", 5), ("letter", 5), ("agreement_or_notice", 6)}
