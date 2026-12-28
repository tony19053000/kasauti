"""Fourth independent test: columns, complete sums, notes, close-ups of handwriting. Drawn pages, real OCR.

The page readings are made up. A close-up answers with what is printed in it. Do not weaken a test to pass."""
import io
from dataclasses import replace

import pytest
from conftest import FakeReader, OncePerPage
from PIL import Image, ImageDraw, ImageFont

from kasauti import tools
from kasauti.ink import written_at
from kasauti.investigator import MAX_CLOSE_UPS, investigate
from kasauti.links import find_links
from kasauti.models import Document
from kasauti.places import one_slip_apart
from kasauti.readers import ReaderError, parse_reading
from kasauti.records import Record

FONT = ImageFont.load_default(size=28)


def draw(cells):
    """cells: (x, y, text) on a page of 1000 x 1000."""
    image = Image.new("RGB", (1000, 1000), "white")
    pen = ImageDraw.Draw(image)
    for x, y, text in cells:
        pen.text((x, y), text, fill="black", font=FONT)
    data = io.BytesIO()
    image.save(data, "PNG")
    return Document.from_bytes("p.png", data.getvalue())


class Seen:
    """Real OCR, but it misses some of the words."""
    name = version = "x"

    def __init__(self, missed=lambda word: False):
        self.missed = missed

    def words(self, image):
        return [w for w in OncePerPage().words(image) if not self.missed(w)]


class Printed(FakeReader):
    def __init__(self, reply, cells, points=None):
        super().__init__(parse_reading(reply))
        self.points = points or {}
        self.boxes = [([v / 1000 for v in ImageDraw.Draw(Image.new("L", (1, 1))).textbbox((x, y), t, font=FONT)], t) for x, y, t in cells]

    def shown(self, box):
        """Everything of which more than a sixth shows, from left to right."""
        def part(b):
            return max(min(b[2], box[2]) - max(b[0], box[0]), 0) * max(min(b[3], box[3]) - max(b[1], box[1]), 0) / ((b[2] - b[0]) * (b[3] - b[1]))
        return " ".join(t for b, t in sorted(self.boxes) if part(b) > 0.15) or None

    def point(self, document, label, kind):
        return self.points.get(label)


def look(cells, reply, ocr=None, points=None, **kw):
    report = investigate(draw(cells), Printed(reply, cells, points), ocr=ocr or Seen(), **kw)
    return {f["label"]: f for f in report["findings"]}


def accepted(found):
    return {label for label, f in found.items() if f["status"] == "accept"}


# --- columns ---

def table(heads, *columns, at=(100, 400, 700)):
    names = [f"Q{n + 1}" for n in range(len(columns[0]))] + ["Total"]
    cells = [(100, 60, "MARK SHEET"), *((x, 140, h) for x, h in zip(at, ("Question", *heads)))]
    for n, name in enumerate(names):
        row = [c[n] if n < len(c) else sum(c) for c in columns]
        cells += [(at[0], 200 + 60 * n, name), *((x, 200 + 60 * n, str(v)) for x, v in zip(at[1:], row))]
    return cells


COPIED = "Mark sheet\nQuestion | Marks\nQ1 | 20\nQ2 | 10\nQ3 | 15\nTotal | 45"


@pytest.mark.parametrize("missed", ["nothing", "the marks", "the marks and the heading"])
@pytest.mark.parametrize("head", ["Maximum", "Full marks", "Out of", "M.M.", "Allotted", "Marks set", "Possible", "Term 1", "Weight"])
def test_another_column_is_never_accepted_as_the_marks(head, missed):
    cells = table((head, "Marks"), (20, 10, 15), (16, 8, 11))

    def lost(w):
        return missed != "nothing" and w.box[0] > 0.65 and w.box[1] > 0.19 or missed.endswith("heading") and w.text in head.split()
    assert accepted(look(cells, COPIED, Seen(lost))) == set()
    assert accepted(look(cells, COPIED.replace("Question | Marks\n", ""), Seen(lost if missed == "nothing" else None or lost))) == set() \
        or missed == "the marks and the heading"


def test_the_right_column_is_accepted():
    cells = table(("Allotted", "Marks"), (20, 10, 15), (16, 8, 11))
    found = look(cells, "Mark sheet\nQuestion | Allotted | Marks\nQ1 | 20 | 16\nQ2 | 10 | 8\nQ3 | 15 | 11\nTotal | 45 | 35")
    assert {"Q1, Marks", "Q2, Marks", "Q3, Marks", "Total, Marks", "Q1, Allotted"} <= accepted(found)


def test_a_table_on_its_side_does_not_swap_marks_and_maximums():
    cells = [(100, 60, "ANSWER BOOKLET MARKS")]
    for r, (name, *values) in enumerate((("Question", "Q1", "Q2", "Q3", "Total"), ("Full marks", 20, 20, 20, 60), ("Marks", 8, 16, 11, 35))):
        cells += [(80, 200 + 70 * r, name), *((350 + 140 * i, 200 + 70 * r, str(v)) for i, v in enumerate(values))]
    found = look(cells, "Question | Q1\nQ1 | 20\nQ2 | 20\nQ3 | 20\nTotal | 60\nFull marks | 8\nMarks | 16\nQ3 | 11\nTotal | 35")
    assert accepted(found) == set() and all(f["outcome"] != "problem" for f in found.values())
    assert not any(f["unclear"] or "hard to read" in f["reason"] for f in found.values())  # the label is lost, not the value


# --- sums ---

def listed(*rows, kind="Invoice", left_out=None, **kw):
    cells = [(100, 60, kind.upper()), *(c for n, (label, value) in enumerate(rows) for c in ((100, 140 + 52 * n, label), (600, 140 + 52 * n, str(value))))]
    found = look(cells, kind + "\n" + "\n".join(f"{label} | {v}" for n, (label, v) in enumerate(rows) if n != left_out), **kw)
    return found, {label for label, f in found.items() if f["outcome"] == "problem"}


MARKS = ("English", 30), ("Physics", 40), ("History", 50)


@pytest.mark.parametrize("rows, total", [
    ((("Pen", 10), ("Book", 20), ("Subtotal", 30), ("Bag", 5), ("Box", 15), ("Subtotal", 20), ("Grand total", 50)), "Grand total"),
    ((("Rice", 100), ("Bread", 200), ("Subtotal", 300), ("Discount", 30), ("GST", 48.60), ("Rounding", 0.40), ("Grand total", 319)), "Grand total"),
    ((("Soup", 100), ("Bread", 200), ("Subtotal", 300), ("Tip", 10), ("Handling", 20), ("Total", 330)), "Total"),
    ((("English", 30), ("Physics", 40), ("Total", 70), ("Grace marks", 5), ("Grand total", 75)), "Grand total")])
def test_correct_pages_with_several_totals(rows, total):
    found, problems = listed(*rows)
    assert problems == set() and total in accepted(found)


@pytest.mark.parametrize("rows, total", [
    ((("Pen", 10), ("Book", 20), ("Total", 30), ("Late fee", 15), ("Stamp", 5), ("Grand total", 20)), "Grand total"),
    ((*MARKS, ("Total", 90)), "Total")])
def test_a_total_that_leaves_something_out_is_a_problem(rows, total):
    _, problems = listed(*rows)
    assert total in problems


@pytest.mark.parametrize("rows, left_out, total", [
    ((*MARKS, ("Total", 120)), 0, "Total"), ((*MARKS, ("Total", 90)), 0, "Total"), ((*MARKS, ("Total", 80)), 1, "Total"),
    ((("Pen", 10), ("Book", 20), ("Subtotal", 30), ("Bag", 5), ("Box", 15), ("Total", 20)), None, "Total")])
def test_a_sum_whose_group_is_unclear_neither_confirms_nor_accuses(rows, left_out, total):
    """OCR sees a number that Patram left out, or nobody can say where the last total begins."""
    found, problems = listed(*rows, left_out=left_out)
    assert problems == set() and total not in accepted(found)
    assert not any(s["confirms"] and s["tool"] == "check_logic" for s in found[total]["steps"])


@pytest.mark.parametrize("rows", [
    (("English", 50), ("Physics", 40), ("Art", 30), ("Total (best two)", 90)), (("English", 50), ("Physics", 40), ("Optional: Art", 30), ("Total", 90)),
    (("English", 50), ("Physics", 40), ("Yoga (not counted)", 30), ("Total", 90))])
def test_a_note_that_explains_another_sum_is_respected(rows):
    found, problems = listed(*rows, kind="Mark sheet")
    assert problems == set() and not any("Total" in label for label in accepted(found))


@pytest.mark.parametrize("wrong", [False, True])
def test_two_tables_side_by_side_are_added_up_apart(wrong):
    """A pay slip. Patram reads it row by row, so earnings and deductions come mixed."""
    rows = (("Basic pay", 17000, "Provident fund", 2040), ("House rent", 6800, "Income tax", 850), ("Travel", 1500, "Uniform", 450),
            ("Total earnings", 25300 + 100 * wrong, "Taken off", 3340))
    cells = [(60, 60, "PAY SLIP"), *((x, 160 + 70 * r, str(t)) for r, row in enumerate(rows) for x, t in zip((60, 330, 520, 820), row))]
    found = look(cells, "Pay slip\n" + "\n".join(f"{a} | {b}\n{c} | {d}" for a, b, c, d in rows))
    assert (found["Total earnings"]["outcome"] == "problem") is wrong and (found["Total earnings"]["status"] == "accept") is not wrong
    assert found["Taken off"]["status"] == "accept"


# --- close-ups ---

FORM = [(100, 60, "MARK SHEET"), (100, 200, "Student name"), (600, 200, "Asha Verma"), (100, 260, "Roll number"), (600, 260, "14"), (100, 320, "Total"), (600, 320, "72")]


@pytest.mark.parametrize("close_up", [None, "72", "72 27", "seventy two", "<illegible_partial>27</illegible_partial>", ReaderError("down")])
@pytest.mark.parametrize("ocr", [Seen(), Seen(lambda w: w.text == "72")])
def test_the_typed_file_alone_is_not_enough(close_up, ocr):
    """The page says 72. Patram read 27, and the typed file says 27 too."""
    reader = Printed("Mark sheet\nStudent name | Asha Verma\nRoll number | 14\nTotal | 27", FORM, {"Total": (0.61, 0.335)})
    shown = reader.shown

    def answer(box):
        if 0.3 < box[1] < 0.35:
            if isinstance(close_up, Exception):
                raise close_up
            return close_up
        return shown(box)
    reader.shown = answer
    found = {f["label"]: f for f in investigate(draw(FORM), reader, ocr=ocr, records=[Record("14", "Asha Verma", "27")])["findings"]}
    assert found["Total"]["status"] == "review" and found["Student name"]["status"] == "accept"


@pytest.mark.parametrize("gap, single", [(140, True), (60, True), (34, False)])
def test_a_point_shows_one_number_or_none(gap, single):
    """OCR sees nothing here. Two numbers that almost touch cannot be told apart, so neither is read alone."""
    cells = [(500, 500, "16"), (500 + gap, 500, "8"), (500, 560, "35")]
    box = written_at(draw(cells).image, (0.505, 0.515))
    assert single is (box is not None and Printed("a | 1", cells).shown(box) == "16")


def test_an_empty_place_has_no_writing():
    assert written_at(Image.new("RGB", (800, 800), "white"), (0.5, 0.5)) is None
    assert written_at(Image.new("RGB", (4, 4), "white"), (0.5, 0.5)) is None


def test_calls_are_limited_and_not_wasted():
    rows = [("Item " + "ABCDEFGH"[n % 8] * (n // 8 + 1), 10 + n) for n in range(15)]
    cells = [(100, 60, "INVOICE"), *(c for n, (a, b) in enumerate(rows) for c in ((100, 140 + 52 * n, a), (600, 140 + 52 * n, str(b))))]
    reader = Printed("Invoice\n" + "\n".join(f"{a} | {b}" for a, b in rows) + "\nNote | never printed", cells)
    investigate(draw(cells), reader, ocr=Seen())
    assert len(reader.requests) + len(reader.pointed) <= MAX_CLOSE_UPS and "Note" not in [label for label, _ in reader.pointed]


# --- false alarms (fifth independent test) ---

class Misread(Seen):
    """Real OCR, with some words read wrongly."""
    def __init__(self, **wrong):
        super().__init__()
        self.wrong = {k.lstrip("_"): v for k, v in wrong.items()}

    def words(self, image):
        return [replace(w, text=self.wrong.get(w.text, w.text)) for w in super().words(image)]


FITS = ("English", 21), ("Physics", 24), ("History", 27), ("Total", 72)


@pytest.mark.parametrize("wrong, label", [({"_72": "78"}, "Total"), ({"_24": "29"}, "Physics")])
def test_the_text_reader_alone_is_no_problem_but_blocks_accept(wrong, label):
    found, problems = listed(*FITS, kind="Mark sheet", ocr=Misread(**wrong))
    seen, = wrong.values()
    assert problems == set() and found[label]["status"] == "review" and found[label]["outcome"] == "unchecked"
    assert f"The text reader saw {seen} here" in found[label]["reason"] and found[label]["conflict"] is None


@pytest.mark.parametrize("close_up", ["29", None])
def test_it_stays_a_problem_if_the_close_up_does_not_side_with_the_page_reading(close_up):
    cells = [(100, 60, "INVOICE"), (100, 200, "Fee"), (600, 200, "29")]
    reader = Printed("Invoice\nFee | 24", cells)
    reader.shown = lambda box: close_up
    found = {f["label"]: f for f in investigate(draw(cells), reader, ocr=Seen())["findings"]}
    assert (found["Fee"]["status"], found["Fee"]["outcome"]) == ("review", "problem")


def test_it_stays_a_problem_if_the_sum_disagrees_too():
    _, problems = listed(*FITS[:3], ("Total", 75), kind="Mark sheet", ocr=Misread(_75="72"))
    assert "Total" in problems


@pytest.mark.parametrize("a, b, slip", [("q5", "15", False), ("a4", "14", False), ("s5", "55", True), ("mc76407", "mc764o7", True), ("24", "29", True)])
def test_a_heading_is_no_reading_of_a_number(a, b, slip):
    assert one_slip_apart(a, b) is slip


@pytest.mark.parametrize("lines, conflict", [
    ("DONAT GULA | 1X\nDONAT GULA | @11000", False), ("DONAT GULA | 1X\nTEH | 2X\nDONAT GULA | @11000", False),
    ("Tea | 2 pcs\nTea | 40\nTea | 80", False),
    ("Rent | 15,000\nRent | 15,500", True), ("Account | 867585467\nAccount | 867585461", True), ("Name | Asha Verma\nName | Asha Varma", True)])
def test_quantity_price_and_amount_are_not_one_detail_twice(lines, conflict):
    reading = parse_reading("Receipt\n" + lines)
    fields = {f.key: f for f in reading.fields}
    results = [tools.check_relation(r, fields).result for r in find_links(reading.type, reading.fields) if r.type == "same"]
    assert ("disagrees" in results) is conflict


SUBJECTS = ("English", 50), ("Physics", 40), ("Art", 30), ("Total", 90)


@pytest.mark.parametrize("patram_read_it", [True, False])
@pytest.mark.parametrize("note", ["Art is an extra subject", "Top two scores count", "Only the better two marks are added", "Best of two subjects counts",
                                  "Art is not counted in the total", "Lowest mark dropped", "Any two subjects are counted", "Art: not included"])
def test_a_clear_note_turns_a_wrong_total_into_a_question(note, patram_read_it):
    cells = [(100, 60, "MARK SHEET"), *(c for n, (a, b) in enumerate(SUBJECTS) for c in ((100, 140 + 52 * n, a), (600, 140 + 52 * n, str(b)))), (100, 420, note)]
    found = look(cells, "Mark sheet\n" + "\n".join(f"{a} | {b}" for a, b in SUBJECTS) + f"\n{note}" * patram_read_it)
    assert all(f["outcome"] != "problem" for f in found.values()) and found["Total"]["status"] == "review"
    assert found["Total"]["reason"].startswith("These parts add up to 120, but the total says 90. A note on the page may explain this.")


INNOCENT = [
    "Total marks in words: Ninety only", "Any query about marks must reach the examination cell", "Result is provisional and only for information of students",
    "This mark sheet includes the results of the annual examination", "Marks of internal tests are added by the school office",
    "Students with the highest marks will get a prize", "History teacher signature and school seal", "Please keep this sheet for your English class",
    "Verified: no marks were added or changed after entry", "Pupils may leave out Art if they wish", "Top 3 students will get a prize"]


@pytest.mark.parametrize("note", INNOCENT)
def test_an_ordinary_remark_never_hides_a_wrong_total(note):
    cells = [(100, 60, "MARK SHEET"), *(c for n, (a, b) in enumerate(SUBJECTS) for c in ((100, 140 + 52 * n, a), (600, 140 + 52 * n, str(b)))), (100, 420, note)]
    found = look(cells, "Mark sheet\n" + "\n".join(f"{a} | {b}" for a, b in SUBJECTS) + f"\n{note}")
    assert found["Total"]["outcome"] == "problem" and "= 120, but the total says 90" in found["Total"]["reason"]


@pytest.mark.parametrize("total, outcome", [("90", "problem"), ("120", "unchecked")])
def test_a_total_that_ocr_cannot_place_confirms_nothing_but_still_accuses(total, outcome):
    rows = (*SUBJECTS[:3], ("Total", total))
    cells = [(100, 60, "MARK SHEET"), *(c for n, (a, b) in enumerate(rows) for c in ((100, 140 + 52 * n, a), (600, 140 + 52 * n, str(b))))]
    found = look(cells, "Mark sheet\n" + "\n".join(f"{a} | {b}" for a, b in rows), Misread(**{f"_{total}": "06"}))
    assert found["Total"]["outcome"] == outcome and not any(s["confirms"] for f in found.values() for s in f["steps"] if s["tool"] == "check_logic")


# --- the same label twice ---

TWICE = [("Roll no", "1417", "1471"), ("Invoice no", "5521", "5512"), ("Admit card no", "90817", "90871"), ("Registration no", "CP-39386", "CP-39368"),
         ("Policy number", "778812", "778821"), ("Account no", "86758546", "86758564"), ("Grade", "A", "B"), ("Venue", "Hall 1", "Hall 2"),
         ("Date", "1 May 2025", "2 May 2025"), ("Name", "Asha Verma", "Asha Varma"), ("Total marks", "72", "78"), ("Fee", "1,200", "2,100")]


@pytest.mark.parametrize("between", ["", "Please read the rules of the club carefully.\n"])
@pytest.mark.parametrize("kind", ["Letter", "Mark sheet", "Invoice"])
@pytest.mark.parametrize("label, a, b", TWICE)
def test_two_values_for_one_detail_are_a_problem(label, a, b, kind, between):
    reading = parse_reading(f"{kind}\n{label} | {a}\n{between}{label} | {b}")
    fields = {f.key: f for f in reading.fields}
    assert "disagrees" in [tools.check_relation(r, fields).result for r in find_links(reading.type, reading.fields) if r.type == "same"]


@pytest.mark.parametrize("label, a, b", [("Fine", "500", "900"), ("Stipend", "5000", "4500"), ("Marks obtained", "412", "421"), ("Seats", "40", "45")])
def test_two_numbers_for_one_label_are_never_passed_over_in_silence(label, a, b):
    cells = [(100, 60, "LETTER"), (100, 200, label), (600, 200, a), (100, 300, "Please read the rules carefully."), (100, 400, label), (600, 400, b)]
    report = investigate(draw(cells), Printed(f"Letter\n{label} | {a}\nPlease read the rules carefully.\n{label} | {b}", cells), ocr=Seen())
    assert report["counts"]["accept"] == 0 and any(f"({a})" in f["reason"] and f"({b})" in f["reason"] for f in report["findings"])


def test_a_label_without_letters_is_no_crash():
    reading = parse_reading("Letter\nRent | 500\n--- | 500\n... | 900")
    assert find_links(reading.type, reading.fields) is not None


# --- tables with a missing cell or a wrong heading ---

GRID = ("English", 50, 41), ("Physics", 50, 32), ("History", 50, 27), ("Total", 150, 100)


def grid(heads, rows, reply):
    cells = [(100, 60, "MARK SHEET"), *((x, 160 + 60 * n, str(v)) for n, row in enumerate([heads, *rows]) for x, v in zip((100, 400, 600), row))]
    return look(cells, reply)


@pytest.mark.parametrize("short, sum_known", [("Physics | 50", False), ("Physics | 32", False), ("Physics | ? | 32", True)])
def test_a_row_with_a_missing_cell_makes_the_sum_uncertain(short, sum_known):
    reply = f"Subject | Max | Marks\nEnglish | 50 | 41\n{short}\nHistory | 50 | 27\nTotal | 150 | 100"
    found = grid(("Subject", "Max", "Marks"), GRID, reply)
    assert all(f["outcome"] != "problem" for f in found.values())
    if not sum_known:
        assert found["Physics"]["status"] == "review" and "label of this value is not certain" in found["Physics"]["reason"]
        assert found["Total, Marks"]["status"] == "review"


def test_a_short_row_below_the_table_keeps_its_place():
    reading = parse_reading("Particulars | Qty | Rate | Amount\nDoor | 2 | 70 | 140\nLamp | 1 | 60 | 60\nSub-total | 200\nGST 5% | 10\nPayable | 210")
    assert all(f.label_sure for f in reading.fields) and {f.label: f.value for f in reading.fields}["Sub-total"] == "200"


@pytest.mark.parametrize("heads", [("Subject", "Max", "Marks"), ("Subject", "Marks", "Max"), ("Subject", "Allotted", "Scored")])
@pytest.mark.parametrize("change", ["one too many", "one too few", "none"])
def test_uncertain_columns_are_never_accepted(heads, change):
    rows = GRID if heads[1] != "Marks" else [(a, c, b) for a, b, c in GRID]
    heading = {"one too many": " | ".join((*heads, "Result")) + "\n", "one too few": " | ".join(heads[:2]) + "\n", "none": ""}[change]
    found = grid(heads, rows, heading + "\n".join(" | ".join(map(str, row)) for row in rows))
    assert accepted(found) == set()  # "Subject | Allotted" may still be shown for a person to look at
    assert all(f["outcome"] != "problem" for f in found.values())
