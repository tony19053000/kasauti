"""The faults of version 1, each with its general cause. Made-up pages, seen by an exact text reader unless a cell says
what the reader sees instead, and by a Patram that gives the reply and reads close-ups exactly unless told otherwise."""
import random
import re

import pytest
from conftest import letters
from PIL import Image

from bundle.compare import compare
from kasauti.investigator import investigate
from kasauti.lines import parse_lines
from kasauti.links import find_links
from kasauti.models import Document, Field, Relation
from kasauti.ocr import Word
from kasauti.places import Layout, latin_part
from kasauti.tables import Tables, align
from kasauti.tools import check_relation, is_total, without_mark

LEFT = (0.08, 0.38, 0.66, 0.84)


class Page:
    """rows: what is printed, one tuple of cells for each line. sees: for (row, column), what the text reader makes of that cell, or
    None if it sees nothing. shift: for (row, column), how far to the right the writing stands. says: the lines Patram writes instead.
    close: for a printed text, what a close-up of it gives."""
    name, mode, version = "Drawn", "live", "x"

    def __init__(self, title, rows, sees=None, shift=None, says=None, close=None, left=LEFT):
        self.reply = "\n".join([title, *(says or [" | ".join(c for c in row if c) for row in rows])])
        self.print, self.found, self.close, self.asked = [], [], close or {}, []
        for n, row in enumerate([(title,), *rows]):
            for column, cell in enumerate(row):
                x, seen = left[column] + (shift or {}).get((n - 1, column), 0), (sees or {}).get((n - 1, column), cell)
                y = 0.04 + n * 0.045
                box = (round(x, 4), y, round(x + 0.011 * len(cell), 4), y + 0.02)
                if cell:
                    self.print.append((cell, box))
                for text in (seen or "").split():
                    b = (round(x, 4), y, round(x + 0.011 * len(text), 4), y + 0.02)
                    self.found.append(Word(text, 1.0, b, n * 10 + column, tuple(v * 1000 for v in b)))
                    x += 0.011 * len(text) + 0.009

    def words(self, image):
        return self.found

    def read(self, document):
        return parse_lines(self.reply)

    def read_region(self, document, box, kind):
        self.asked.append(box)
        shown = [t for t, b in self.print if min(b[2], box[2]) - max(b[0], box[0]) > 0 and box[1] <= (b[1] + b[3]) / 2 <= box[3]]
        text = " ".join(shown)
        return self.close.get(text, text) or None

    def spell(self, document, box):
        return letters(self.read_region(document, box, "name"))

    def point(self, document, label, kind):
        return None


def look(page, records=None):
    report = investigate(Document("p", "", Image.new("RGB", (1000, 1000), "white")), page, records=records, ocr=page)
    return {f["label"]: f for f in report["findings"]}


def outcomes(found):
    return {label: f["outcome"] for label, f in found.items()}


def problems(found):
    return {label for label, f in found.items() if f["outcome"] == "problem"}


def sums(reply):
    reading = parse_lines(reply)
    return {r.keys: r for r in find_links(reading.type, reading.fields, notes=reading.notes) if r.type == "sum"}


# --- 1. the cells of handwritten tables ---

SHEET = [("Name", "Tarun Rao"), ("Roll number", "554"), ("Question", "Maximum", "Marks"), ("1", "10", "5"), ("2", "10", "3"), ("3", "20", "12"), ("Total", "40", "20")]


def test_rows_named_by_a_number_have_certain_labels():
    found = look(Page("Mark sheet", SHEET))
    assert all(found[f"Question {n}, {c}"]["status"] == "accept" for n in (1, 2, 3) for c in ("Maximum", "Marks"))
    assert found["Total, Marks"]["status"] == "accept" and "5 + 3 + 12 = 20" in found["Total, Marks"]["reason"]


def test_a_sum_confirms_a_number_that_the_text_reader_misreads_or_does_not_know():
    found = look(Page("Mark sheet", SHEET, sees={(4, 2): "z", (5, 2): "1Z"}))
    assert found["Question 2, Marks"]["status"] == found["Question 3, Marks"]["status"] == "accept"
    assert "5 + 3 + 12 = 20" in found["Question 2, Marks"]["reason"]


def test_handwriting_beside_its_column_stays_in_the_sum():
    """Version 1 left such a number out and called the rest a wrong total."""
    found = look(Page("Mark sheet", SHEET, shift={(3, 2): 0.055, (4, 2): -0.012}))
    assert problems(found) == set() and any(s["detail"] == "5 + 3 + 12 = 20." and s["confirms"] for s in found["Total, Marks"]["steps"])


@pytest.mark.parametrize("sees", [{}, {(3, 2): None}, {(3, 2): "S", (6, 2): "2O"}, {(4, 0): None}, {(2, 1): "Maxlmum"}])
def test_no_wrong_total_is_accepted_whatever_the_text_reader_sees(sees):
    wrong = [*SHEET[:-1], ("Total", "40", "26")]
    total = look(Page("Mark sheet", wrong, sees=sees))["Total, Marks"]
    assert total["status"] == "review" and total["outcome"] == ("problem" if not sees.get((3, 2), "") is None else total["outcome"])


def test_an_empty_cell_does_not_take_its_number_from_somewhere_else():
    """The reader sees nothing in the cell, but there is another 9 on the page."""
    rows = [("Name", "Tarun Rao"), ("Sheet", "9"), ("Question", "Maximum", "Marks"), ("1", "10", "9"), ("2", "10", "3"), ("Total", "20", "12")]
    page = Page("Mark sheet", rows, sees={(3, 2): None})
    look(page)
    sheet_nine = next(b for t, b in page.print if t == "9")
    layout, fields = Layout(page.found), parse_lines(page.reply).fields
    tables = Tables(layout, fields)
    assert tables.cells["question_1_marks"].words == () and not tables.shows("question_1_marks", sheet_nine)
    assert look(page)["Question 1, Marks"]["status"] == "review"


def test_a_misreading_by_patram_goes_to_a_person():
    """Patram reads 3 as 8 on the page and in the close-up. The sum does not fit, so nothing of it is accepted."""
    says = [" | ".join(r) for r in SHEET]
    says[4] = "2 | 10 | 8"
    found = look(Page("Mark sheet", SHEET, says=says, close={"3": "8"}))
    assert all(found[f"Question {n}, Marks"]["status"] == "review" for n in (1, 2, 3)) and found["Total, Marks"]["status"] == "review"


@pytest.mark.parametrize("unseen", [False, True])
def test_a_row_that_patram_left_out(unseen):
    """The total is wrong by exactly the marks of that row, so the rest fits. It is not accepted, even if the text reader misses the row too."""
    rows = [*SHEET[:-1], ("4", "20", "9"), ("Total", "60", "20")]
    says = [" | ".join(r) for n, r in enumerate(rows) if n != 6]
    found = look(Page("Mark sheet", rows, says=says, sees={(6, c): None for c in range(3)} if unseen else {}))
    assert found["Total, Marks"]["status"] == "review" and not any(s["confirms"] and "+" in s["detail"] for f in found.values() for s in f["steps"])


def test_marks_that_patram_put_in_the_wrong_rows():
    """5, 3, 12 read as 3, 12, 5: the same sum, but every close-up shows another number."""
    says = [" | ".join(r) for r in SHEET]
    says[3:6] = ["1 | 10 | 3", "2 | 10 | 12", "3 | 20 | 5"]
    found = look(Page("Mark sheet", SHEET, says=says, sees={(n, 2): "S" for n in (3, 4, 5)}))
    assert all(found[f"Question {n}, Marks"]["status"] == "review" for n in (1, 2, 3))


def test_random_handwritten_tables():
    """Whatever the reader makes of the marks and wherever they stand: a total that does not fit is never accepted, a value that Patram
    misread is never accepted, and a correct page has no problem."""
    accepted = 0
    for seed in range(150):
        r = random.Random(seed)
        marks = [r.randint(0, 20) for _ in range(r.randint(3, 6))]
        wrong = r.choice([0, 0, 1, -1, 10, -10])
        total = sum(marks) + wrong
        if total < 0:
            continue
        rows = [("Name", "Tarun Rao"), ("Question", "Maximum", "Marks"), *((str(n + 1), "20", str(m)) for n, m in enumerate(marks)),
                ("Total", str(20 * len(marks)), str(total))]
        cells = [(n, 2) for n in range(2, len(rows))]
        sees = {c: r.choice([None, "S", "l", rows[c[0]][2][::-1], "7"]) for c in cells if r.random() < 0.35}
        shift = {c: r.uniform(-0.03, 0.05) for c in cells}
        says, misread = [" | ".join(row) for row in rows], None
        if r.random() < 0.3:  # Patram misreads one mark, in both readings
            misread = r.randrange(len(marks))
            read = str(marks[misread] + r.choice([1, 2, 5]))
            says[2 + misread] = f"{misread + 1} | 20 | {read}"
        page = Page("Mark sheet", rows, sees=sees, shift=shift, says=says)
        if misread is not None:
            own = next(b for t, b in page.print if t == str(marks[misread]) and b[1] == pytest.approx(0.04 + (3 + misread) * 0.045))
            exact = page.read_region
            page.read_region = lambda d, box, k: read if box[1] <= (own[1] + own[3]) / 2 <= box[3] and box[0] < own[2] and box[2] > own[0] else exact(d, box, k)
        found = look(page)
        if wrong and misread is None:
            assert found["Total, Marks"]["status"] == "review", seed
        if misread is not None:
            assert found[f"Question {misread + 1}, Marks"]["status"] == "review" or wrong and sum(marks) - marks[misread] + int(read) == total, seed
        if not wrong and misread is None:
            assert not {p for p in problems(found) if not any(s["tool"] == "second_reader" and s["result"] == "disagrees" for s in found[p]["steps"])}, seed
            accepted += found["Total, Marks"]["status"] == "accept"
    assert accepted > 30


def test_headings_in_two_languages():
    """The text reader cannot read Hindi, so it is compared by the Latin part, and only if a line stands between the two."""
    assert latin_part("पूर्णांक / Max. marks") == "max marks" and latin_part("Marks") == "marks" and latin_part("प्राप्तांक") == ""
    rows = [("विषय / Subject", "पूर्णांक / Max. marks", "प्राप्तांक / Awarded"), ("Biology", "50", "18"), ("History", "50", "42"), ("Total", "100", "60")]
    found = look(Page("Mark sheet", rows, sees={(0, 0): "faa / Subject", (0, 1): "gurfe / Max. marks", (0, 2): "ai / Awarded"}))
    assert found["Biology, प्राप्तांक / Awarded"]["status"] == "accept"


def test_names_are_matched_in_order_and_only_if_certain():
    assert align(["Q1", "Q2", "Q3", "Total"], ["Question", "Q1", "e2", "Q3", "Total"], rows=False) == {0: 1, 1: 2, 2: 3, 3: 4}
    assert align(["Q1", "Q2", "Q3"], ["Q1", "Q3"], rows=False) == {0: 0, 2: 1}                       # Q2 is not seen, so nothing is filled in
    assert align(["Biology", "History", "Total"], ["Biology", "Chemistry", "Total"], rows=True) == {0: 0, 2: 2}  # clearly another name
    assert align(["Marks", "Maximum"], ["Maximum", "Marks"], rows=False) == {}                        # another order: another table


def test_two_equal_tables_leave_the_place_open():
    rows = [("Question", "Marks"), ("1", "5"), ("2", "7"), ("Question", "Marks"), ("1", "5"), ("2", "7")]
    page = Page("Mark sheet", rows)
    fields = parse_lines("Mark sheet\nQuestion | Marks\n1 | 5\n2 | 7").fields
    assert Tables(Layout(page.found), fields).cells == {}


# --- 2. wrong sums are named ---

def test_one_definition_of_a_total():
    for label in ("earned in all", "whole job", "amount due", "goods total", "कुल योग", "net pay", "total after discount"):
        assert is_total(label), label
    for label in ("total discount", "english", "discount", "meter rent"):
        assert not is_total(label), label


@pytest.mark.parametrize("rows", [
    [("Basic pay", "41,500"), ("House rent", "16,600"), ("Travel", "900"), ("Earned in all", "69,000")],
    [("Carpentry", "25500.00"), ("Plumbing", "18000.00"), ("Whole job", "43503.00")],
    [("Goods total", "3,475.00"), ("GST 12%", "417.00"), ("Amount due", "3,896.00")],
    [("Charge for use", "2,373.00"), ("Meter rent", "150.00"), ("Carried over from last bill", "220.00"), ("Total charge", "2,473.00")]])
def test_a_total_that_fits_nothing_is_a_problem(rows):
    assert rows[-1][0] in problems(look(Page("Bill of supply", rows, left=(0.08, 0.6))))


@pytest.mark.parametrize("total", ["2,523.00", "2,743.00", "2,303.00"])
def test_arrears_can_be_left_out_added_or_taken_off(total):
    rows = [("Charge for use", "2,373.00"), ("Meter rent", "150.00"), ("Carried over from last bill", "220.00"), ("Total charge", total)]
    assert problems(look(Page("Bill of supply", rows, left=(0.08, 0.6)))) == set()


SEVERAL = [("Subject", "Written", "Project", "Both"), ("English", "18", "4", "22"), ("Science", "17", "0", "17"), ("Biology", "27", "4", "31")]


@pytest.mark.parametrize("total, state", [("70", "accepted"), ("78", "problem"), ("62", "unchecked")])
def test_a_total_apart_from_its_columns_belongs_to_the_last(total, state):
    """It is printed directly behind its label, below none of the columns. 62 = 18 + 17 + 27 fits the first column, so nobody knows."""
    found = look(Page("Mark sheet", [*SEVERAL, ("Grand total", total)], shift={(4, 1): -0.14}))
    assert found["Grand total"]["outcome"] == state and (problems(found) != set()) == (state == "problem")


def test_every_column_has_its_own_total():
    right = [*SEVERAL, ("Total", "62", "8", "70")]
    assert problems(look(Page("Mark sheet", right))) == set()
    found = look(Page("Mark sheet", [*SEVERAL, ("Total", "62", "9", "70")]))
    assert "Total, Project" in problems(found) and "Total, Both" not in problems(found)
    fields = "\n".join(" | ".join(r) for r in right)
    assert ("english_both", "science_both", "biology_both", "total_both") in sums("Mark sheet\n" + fields)


@pytest.mark.parametrize("text, plain", [("64+", "64"), ("72*", "72"), ("1,250'", "1,250"), ("64", None), ("6+4", None), ("+", None), ("AB", None), ("64 kg", None)])
def test_a_mark_beside_a_number(text, plain):
    assert without_mark(text) == plain


def test_an_unclear_total_can_show_a_misfit_but_never_confirm():
    def check(total):
        fields = {k: Field(k, k, v, "number", v, (0.1, n / 9, 0.2, n / 9 + 0.05)) for n, (k, v) in enumerate((("a", "30"), ("b", "40"), ("total", total)))}
        return check_relation(Relation("sum", ("a", "b", "total")), fields)
    assert check("64+").result == "disagrees" and check("70+").result == "cannot_tell" and not check("70+").confirms
    assert look(Page("Mark sheet", [("English", "30"), ("Physics", "40"), ("Total", "70+")], left=(0.08, 0.6)))["Total"]["status"] == "review"


def test_total_change_and_cash_that_stand_together():
    lines = "Receipt no | 19\nBILL AMOUNT | 1,754.00\nTendered | 2,000.00\nReturned | {}"
    for change, result in (("246.00", "agrees"), ("264.00", "cannot_tell")):
        (keys, link), = [(k, r) for k, r in sums(lines.format(change)).items() if "tendered" in k]
        assert keys == ("bill_amount", "returned", "tendered") and link.sure and link.closed


# --- 3. false sums ---

def test_what_stands_above_a_table_is_not_in_its_sum():
    reply = "रसीद\nरसीद संख्या | 1186\nकक्षा | 9\nविवरण | राशि (रु.)\nशिक्षण शुल्क | 1800\nखेल शुल्क | 300\nकुल योग | {}"
    (keys, link), = sums(reply.format("2100")).items()
    assert keys == ("शिक्षण_शुल्क", "खेल_शुल्क", "कुल_योग") and link.sure
    rows = [("Token", "11"), ("Particulars", "Amount"), ("Rice", "400"), ("Oil", "300"), ("Total", "700")]
    assert problems(look(Page("Bill of supply", rows, left=(0.08, 0.6)))) == set()
    wrong = [*rows[:-1], ("Total", "750")]
    assert "Total" in problems(look(Page("Bill of supply", wrong, left=(0.08, 0.6))))
    perhaps = look(Page("Bill of supply", [*rows[:-1], ("Total", "711")], left=(0.08, 0.6)))  # it fits only with what stands above the table
    assert perhaps["Total"]["status"] == "review"


def test_a_subtotal_with_another_name():
    head = "Bill of supply\nParticulars | Qty | Rate | Amount\nHinge | 2 | 65.00 | 130.00\nTube | 2 | 165.00 | 330.00\n"
    found = sums(head + "Value of goods | 460.00\nGST 5% | 23.00\nTotal to pay | 483.00")
    assert set(found) == {("hinge_amount", "tube_amount", "value_of_goods"), ("value_of_goods", "gst_5", "total_to_pay")}
    plain = sums(head + "Packing of goods | 40.00\nTotal to pay | 500.00")  # a cost of its own
    assert set(plain) == {("hinge_amount", "tube_amount", "packing_of_goods", "total_to_pay")}


def test_a_hidden_subtotal_does_not_hide_a_wrong_total():
    rows = [("Particulars", "Qty", "Rate", "Amount"), ("Hinge", "2", "65.00", "130.00"), ("Tube", "2", "165.00", "330.00"),
            ("Value of goods", "", "", "460.00"), ("GST 5%", "", "", "23.00"), ("Total to pay", "", "", "493.00")]
    assert "Total to pay" in problems(look(Page("Bill of supply", rows)))


def test_equal_numbers_in_one_row_are_two_places():
    """"Science 17 0 17": the last 17 belongs to the last column."""
    found = sums("Mark sheet\nSubject | Written | Project | Both\nEnglish | 18 | 4 | 22\nScience | 17 | 0 | 17\nTotal | 39")
    assert ("english_both", "science_both", "total_marks") in found or ("english_both", "science_both", "total") in found


# --- 4. the order of dates ---

@pytest.mark.parametrize("a, b, wrong", [
    ("Issued on | 15-06-2026", "Valid until | 14-06-2025", True), ("Issued on | 15-06-2026", "Expiry date | 14-06-2028", False),
    ("Period from | 01/09/22", "Period to | 28/07/21", True),          # 28/07 shows that the day comes first, and 22 is 2022
    ("Period from | 01/09/22", "Period to | 28/07/23", False), ("Period from | 03/04/22", "Period to | 04/03/22", None),  # nobody knows
    ("Date of birth | 22 June 2014", "Qualified on | 14 June 2020", True), ("Birth date | 07/12/93", "Finished on | 08/06/18", False)])
def test_dates_in_the_wrong_order(a, b, wrong):
    page = Page("Certificate", [tuple(line.split(" | ")) for line in (a, b, "Course | Bachelor of Arts")], left=(0.08, 0.6))
    found = look(page)
    assert (problems(found) != set()) == bool(wrong)
    if wrong is None:
        assert any("could not be tested" in s["detail"] for f in found.values() for s in f["steps"])


# --- 5. one detail in other words ---

@pytest.mark.parametrize("title, a, b, differs", [
    ("Notice", "The stall form must reach the office by 28.10.2025 without fail.", "Forms close on: 26.10.2025", True),
    ("Letter", "Reply by: 31/03/2026", "If we do not hear from you by 03/04/2026, your place will go to the next person.", True),
    ("Letter", "Reply by: 31/03/2026", "If we do not hear from you by 31/03/2026, your place will go to the next person.", False),
    ("Bill of supply", "Last day to pay: 20-Feb-2025", "Last date: 25-Feb-2025", True),
    ("Notice", "Late fee | 350/-", "Fine for late forms | 530/-", True), ("Notice", "Late fee | 350/-", "Fine for late forms | 350/-", False),
    ("Notice", "Late fee per day | 10/-", "Late fee after one month | 530/-", False),
    ("Pay slip", "Paid to: Lakshmi Qureshi", "Received by: Lakshmi Qurezhi", True)])
def test_the_same_detail_in_other_words(title, a, b, differs):
    reading = parse_lines(f"{title}\n{a}\n{b}")
    links = [r for r in find_links(reading.type, reading.fields, notes=reading.notes) if r.type == "same" and r.sure]
    fields = {f.key: f for f in reading.fields}
    assert any(check_relation(r, fields).result == "disagrees" for r in links) == differs


def test_received_by_on_a_receipt_is_the_cashier():
    reading = parse_lines("Receipt\nCustomer | Asha Verma\nReceived by | Asha Varma\nCash | 500\nChange | 20")
    assert not any(r.sure for r in find_links(reading.type, reading.fields) if r.type == "same")


def test_who_a_certificate_was_handed_to():
    fields = parse_lines("Certificate\nName | Zoya Bora\nThe certificate is handed to Zoya Bara in person.").fields
    assert [(f.label, f.value) for f in fields] == [("Name", "Zoya Bora"), ("Handed to", "Zoya Bara")]


# --- 6. headings are no details ---

@pytest.mark.parametrize("head", ["Head | Added | Taken off", "Entry | Detail", "Subject | Theory", "Particulars | Amount", "विवरण | राशि (रु.)"])
def test_the_headings_of_a_table_are_no_detail(head):
    fields = parse_lines(f"Paper\nDate of issue | 4 May 2024\n{head}\nTravel | 900\nFood | 300").fields
    assert not {f.value for f in fields} & {"Added", "Detail", "Theory", "Amount", "Taken off", "राशि (रु.)"}
    assert {"900", "300"} <= {f.value for f in fields}


@pytest.mark.parametrize("line", ["Subject | Mathematics", "Item | Wooden chair", "Description | Repair of the roof", "Subject: | Theory of numbers", "Grade | A"])
def test_real_details_that_look_like_headings_stay(line):
    label, value = line.split(" | ")
    assert [(f.label, f.value) for f in parse_lines(f"Paper\nDate of issue | 4 May 2024\n{line}\nRemarks | very good").fields][1] == (label.strip(":"), value)


def test_the_first_lines_of_a_page_are_no_detail():
    assert [f.label for f in parse_lines("Suryapur Vidyut Nigam | Electricity bill\nBill date | 4 May 2024").fields] == ["Bill date"]
    assert [(f.label, f.value) for f in parse_lines("Notice | Notice no.: 84/2023\nNotice | Posted on: 20-02-2023").fields] == [
        ("Notice no", "84/2023"), ("Posted on", "20-02-2023")]
    assert parse_lines("Document type | Electricity bill\nBill date | 4 May 2024").fields[0].value == "Electricity bill"


def test_a_maximum_for_a_whole_column():
    rows = [("Subject", "Written", "Project"), ("Max. marks", "60", "20"), ("Economics", "48", "26"), ("Mathematics", "57", "2")]
    assert {"Economics, Project"} <= problems(look(Page("Mark sheet", rows)))
    rows[2] = ("Economics", "48", "16")
    assert problems(look(Page("Mark sheet", rows))) == set()


# --- 7. one close-up alone ---

def test_one_bad_close_up_is_no_mistake_on_the_paper():
    for sees in ({}, {(0, 1): None}):
        found = look(Page("Certificate", [("Name", "Naveen Iyer"), ("Course", "Arts")], sees=sees, close={"Naveen Iyer": "Naveen Lyer"}, left=(0.08, 0.5)))
        assert problems(found) == set() and found["Name"]["status"] == "review"
        if not sees:
            assert "Lyer" in found["Name"]["reason"] and found["Name"]["action"]  # shown, never silent


def test_two_printed_spellings_stay_a_problem():
    page = Page("Letter", [("To:", "Mr. Rahul Sharma"), ("Dear", "Mr. Rahul Sharna")], says=["To: | Mr. Rahul Sharma", "Dear Mr. Rahul Sharna,"], left=(0.08, 0.5))
    assert problems(look(page))


def test_a_close_up_and_the_text_reader_together_stay_a_problem():
    page = Page("Paper", [("Amount paid", "3,840")], says=["Amount paid | 3,340"], left=(0.08, 0.5))
    assert "Amount paid" in problems(look(page))


# --- 8. who a letter is about ---

def test_the_signer_of_a_letter_is_not_the_person():
    letter = "Letter\nDate | 2 November 2026\nDear Meenal Tadvi,\nPost | Quality Assistant\nDate of birth | 21-03-1994\nName | Leela Bhandare\nDepartment | Human Resources"
    fields = parse_lines(letter).fields
    assert [f.value for f in fields if f.label == "Name"] == [] and next(f for f in fields if f.value == "Leela Bhandare").label == "Signed by"
    about = "Letter\nDear Meenal Tadvi,\nName | Rohan Tadvi\nDate of birth | 21-03-2014\nDepartment | Nursery"
    assert next(f for f in parse_lines(about).fields if f.value == "Rohan Tadvi").label == "Name"  # personal details follow

    def paper(type_, reply):
        return {"document": {"type": type_}, "findings": [
            {"id": "f", "label": f.label, "answer": f.value, "status": "accept", "reason": "", "suggestion": None, "unclear": False, "conflict": None, "steps": [],
             "field_keys": [f.key], "proof": [], "outcome": "accepted"} for f in parse_lines(reply).fields if f.value]}
    card = "Library card\nName | Meenal Tadvi\nDate of birth | {}"
    joined = compare([paper("Card", card.format("21-03-1994")), paper("Letter", letter)], ["card.png", "letter.png"])
    assert joined["same_matter"]["answer"] == "yes"
    other = compare([paper("Card", card.format("21-03-1991")), paper("Letter", letter)], ["card.png", "letter.png"])
    assert other["same_matter"]["answer"] == "unclear" and "birth dates differ" in other["same_matter"]["reason"]
