"""A property: no harmless line, wherever it stands, may hide a wrong total or make a correct page look wrong.

The lines are put at every position of drawn pages (into the page and into the reply) and of development pages (only into the
reply, as if Patram had added it). Close-ups show what is printed. Do not weaken this to pass."""
import pytest
from conftest import letters
from test_one_place import Page, look

from evaluation import dataset, simulate
from evaluation.matcher import as_number
from evaluation.methods import _value
from evaluation.matcher import pair_up, same_meaning
from kasauti import tools
from kasauti.investigator import investigate
from kasauti.lines import parse_lines
from kasauti.links import find_links
from kasauti.models import Document
from kasauti.ocr import Word

HARMLESS = ["Term 2", "Class 10", "Room 12", "Part B-2", "500 ml", "Sem 3", "Block 7, second gate", "Page 1 of 2", "24 May 2025", "9:15 am", "12", "Remarks",
            "Marks awarded by the examiner", "SPECIMEN. This page was made for software research.", "Any query must reach the office within 7 working days.",
            "Term | 2", "Room | 12", "Held on | 24 May 2025", "Class teacher | ?", "? | ?", "Remarks | ", "Section | Science"]
WRONG = [("English", "30"), ("Physics", "40"), ("History", "50"), ("Total", "90")]
RIGHT = [*WRONG[:3], ("Total", "120")]
BILL = [("Rice", "100"), ("Oil", "200"), ("Sub-total", "300"), ("GST 5%", "15"), ("Net payable", "345")]
BILL_RIGHT = [*BILL[:4], ("Net payable", "315")]


class Drawn:
    """A page of rows, seen by an exact text reader and by a Patram that reads the given reply and exact close-ups."""
    name, mode, version = "Drawn", "live", "x"

    def __init__(self, title, rows):
        self.reply = "\n".join([title, *(" | ".join(row) if isinstance(row, tuple) else row for row in rows)])
        self.found = []
        for n, row in enumerate([(title,), *(row if isinstance(row, tuple) else tuple(c.strip() for c in row.split("|")) for row in rows)]):
            for x, cell in zip((0.08, 0.6), row):
                for text in cell.split() if cell != "?" else ():
                    box = (round(x, 4), 0.05 + n * 0.05, round(x + 0.012 * len(text), 4), 0.07 + n * 0.05)
                    self.found.append(Word(text, 1.0, box, n * 10 + (x > 0.3) if x < 0.6 else n * 10 + 1, tuple(v * 1000 for v in box)))
                    x += 0.012 * len(text) + 0.01

    def words(self, image):
        return self.found

    def read(self, document):
        return parse_lines(self.reply)

    def read_region(self, document, box, kind):
        inside = [w.text for w in self.found if box[0] <= (w.box[0] + w.box[2]) / 2 <= box[2] and box[1] <= (w.box[1] + w.box[3]) / 2 <= box[3]]
        return " ".join(inside) or None

    def spell(self, document, box):
        return letters(self.read_region(document, box, "name"))

    def point(self, document, label, kind):
        return None


def everywhere(title, rows, line):
    for at in range(len(rows) + 1):
        page = Drawn(title, [*rows[:at], line, *rows[at:]])
        from PIL import Image
        report = investigate(Document("p", "", Image.new("RGB", (1000, 1000), "white")), page, ocr=page)
        yield at, report["findings"]


def test_the_pages_without_an_extra_line():
    for title, rows, wrong in (("Mark sheet", WRONG, True), ("Mark sheet", RIGHT, False), ("Invoice", BILL, True), ("Invoice", BILL_RIGHT, False)):
        page = Drawn(title, rows)
        from PIL import Image
        found = {f["label"]: f for f in investigate(Document("p", "", Image.new("RGB", (1000, 1000), "white")), page, ocr=page)["findings"]}
        assert found[rows[-1][0]]["outcome"] == ("problem" if wrong else "accepted")


@pytest.mark.parametrize("line", HARMLESS)
@pytest.mark.parametrize("title, rows", [("Mark sheet", WRONG), ("Invoice", BILL)])
def test_a_wrong_total_is_never_accepted_and_never_disappears(title, rows, line):
    label, value = rows[-1]
    for at, findings in everywhere(title, rows, line):
        total = [f for f in findings if f["label"] == label and f["answer"] == value]
        assert total and all(f["status"] == "review" for f in total), (at, line)
        assert any(word in f["reason"] for f in total for word in ("but the total says", "but Net payable says", "parts were read", "label", "could not be tested")), (
            at, line, [f["reason"] for f in total])


@pytest.mark.parametrize("line", HARMLESS)
@pytest.mark.parametrize("title, rows", [("Mark sheet", RIGHT), ("Invoice", BILL_RIGHT)])
def test_a_correct_page_gets_no_false_problem_and_no_wrong_accept(title, rows, line):
    printed = dict(rows)
    for at, findings in everywhere(title, rows, line):
        assert [f["label"] for f in findings if f["outcome"] == "problem"] == [], (at, line)
        assert all(f["answer"] == printed[f["label"]] for f in findings if f["status"] == "accept" and f["label"] in printed), (at, line)


@pytest.mark.parametrize("line", ["Term 2", "Class 10", "Room 12", "Part B-2", "500 ml", "Block 7, second gate", "Page 1 of 2", "9:15 am"])
def test_a_line_with_words_and_a_digit_changes_nothing(line):
    for rows, outcome in ((WRONG, "problem"), (RIGHT, "accepted")):
        for at, findings in everywhere("Mark sheet", rows, line):
            assert next(f for f in findings if f["label"] == "Total")["outcome"] == outcome, (at, line)


def test_every_total_with_parts_is_tested():
    """Whatever the lines are: if amounts stand above a total, there is a sum for it, or a second mention of an equal total."""
    for line in HARMLESS:
        for at in range(len(BILL) + 1):
            rows = [" | ".join(r) if isinstance(r, tuple) else r for r in (*BILL[:at], line, *BILL[at:])]
            reading = parse_lines("Invoice\n" + "\n".join(rows))
            ends = {r.keys[-1] for r in find_links(reading.type, reading.fields) if r.type == "sum"}
            totals = {f.key for f in reading.fields if f.label in ("Sub-total", "Net payable") and f.label_sure}
            assert totals <= ends, (at, line)


# No word may remove a row from a sum. Every part of a page gets these labels, one label for all parts or one part alone.
PARTS = ["Term {}", "Semester {}", "Week {}", "Shift {}", "Block {}", "Group {}", "Session {}", "Class {}", "Page {}", "Room {}", "Roll {}", "Date {}",
         "Paper {}", "Section {}", "Unit {}", "Day {}", "Code {}", "Rank {}", "Item {}", "Serial {}", "Hours {}", "Cash {}", "Card {}", "Reading {}",
         "Batch {}", "Paper no {}", "Class", "Room", "Term", "Roll no", "Qty", "Units used", "Percent", "Age", "Maximum", "Credit", "Remarks",
         "Apples", "Blue shirt", "{}", "{}00"]


def renamed(rows, label, only=None):
    """The rows with new labels for the parts. Totals and the tax keep theirs."""
    parts = [i for i, (name, _) in enumerate(rows) if "otal" not in name and "payable" not in name and "GST" not in name]
    names = {i: label.format("ABCDE"[n] if n % 2 and label == "Block {}" else n + 1) for n, i in enumerate(parts)}
    return [(names[i], v) if i in names and only in (None, i) else (name, v) for i, (name, v) in enumerate(rows)]


def renamed_pages(rows, label):
    parts = [i for i, (name, _) in enumerate(rows) if renamed(rows, label)[i][0] != name]
    return [renamed(rows, label), *(renamed(rows, label, only=i) for i in parts)]


def findings_of(title, rows):
    from PIL import Image
    page = Drawn(title, rows)
    return investigate(Document("p", "", Image.new("RGB", (1000, 1000), "white")), page, ocr=page)["findings"]


WRONG_PAGES = [("Mark sheet", WRONG), ("Invoice", BILL), ("Fee slip", [("Rice", "40"), ("Oil", "45"), ("Total", "90")]),
               ("Invoice", [*BILL[:2], ("Sub-total", "310"), ("GST 5%", "15"), ("Net payable", "325")])]
RIGHT_PAGES = [("Mark sheet", RIGHT), ("Invoice", BILL_RIGHT), ("Fee slip", [("Rice", "40"), ("Oil", "45"), ("Total", "85")])]


@pytest.mark.parametrize("label", PARTS)
def test_no_label_removes_a_part_from_a_wrong_total(label):
    for title, rows in WRONG_PAGES:
        wrong = "Sub-total" if rows[2] == ("Sub-total", "310") else rows[-1][0]
        for page in renamed_pages(rows, label):
            total = [f for f in findings_of(title, page) if f["label"] == wrong and f["answer"] == dict(rows)[wrong]]
            assert total and all(f["status"] == "review" for f in total), page
            assert any(word in f["reason"] for f in total for word in (f"but the total says", f"but {wrong} says", "parts were read", "could not be tested",
                                                                       "was not tested", "label")), (page, [f["reason"] for f in total])


@pytest.mark.parametrize("label", PARTS)
def test_no_label_makes_a_correct_total_look_wrong(label):
    for title, rows in RIGHT_PAGES:
        for page in renamed_pages(rows, label):
            findings = findings_of(title, page)
            if label == "Roll no" and page == renamed(rows, label):  # one page with three roll numbers does contradict itself
                findings = [f for f in findings if f["label"] != "Roll no"]
            assert [(f["label"], f["reason"]) for f in findings if f["outcome"] == "problem"] == [], page
            printed = {(name, value) for name, value in page}
            assert all((f["label"], f["answer"]) in printed for f in findings if f["status"] == "accept" and f["answer"] != title), page


@pytest.mark.parametrize("label", [p for p in PARTS if p.startswith(("Term ", "Semester", "Week", "Shift", "Block", "Group", "Session", "Batch", "Page {}", "Roll {}"))])
def test_a_numbered_part_proves_a_correct_total(label):
    """Not only held back: the sum is made with every row."""
    total = findings_of("Fee slip", renamed(RIGHT_PAGES[2][1], label))[-1]
    assert total["status"] == "accept" and any("40 + 45 = 85" in step["detail"] for step in total["steps"])


@pytest.mark.parametrize("line", ["Class | 10", "Room | 12", "Term | 2", "Roll no | 7", "Page no | 3", "Qty | 3", "Cash | 5"])
def test_a_detail_above_or_among_the_parts_is_never_left_out_silently(line):
    """A wrong total stays a finding, and one that would fit only without this row is not accepted."""
    for title, rows in RIGHT_PAGES[::2]:
        for at in range(len(rows)):
            page = [*rows[:at], tuple(c.strip() for c in line.split("|")), *rows[at:]]
            findings = findings_of(title, page)
            total = next(f for f in findings if f["label"] == "Total")
            assert total["outcome"] == "unchecked" and "parts were read" in total["reason"], (page, total["reason"])


@pytest.mark.parametrize("total", ["To pay", "Amount due", "Net payable", "In all", "Take home pay", "Total deductions", "Total days", "Total no", "Total 2",
                                   "Sum of units", "Overall percent", "Total discount", "Total cash", "Jumlah", "Total items"])
@pytest.mark.parametrize("label", ["Term {}", "{}", "Qty", "Maximum", "Roll no", "Cash {}", "Apples {}", "Fee for the month of May paid by hand no {}"])
def test_no_label_of_a_total_hides_that_it_does_not_fit(label, total):
    for title in ("Fee slip", "Mark sheet", "Receipt"):
        rows = [(label.format(1), "40"), (label.format(2), "45")]
        assert all(f["status"] == "review" for f in findings_of(title, [*rows, (total, "90")]) if f["label"] == total), title
        assert all(f["outcome"] != "problem" for f in findings_of(title, [*rows, (total, "85")]) if f["label"] == total), title


def test_a_total_after_a_discount_is_a_total():
    rows = [("Rice", "100"), ("Oil", "200"), ("Discount", "50"), ("Total after discount", "270")]
    total = findings_of("Invoice", rows)[-1]
    assert total["label"] == "Total after discount" and total["status"] == "review" and "but" in total["reason"]


@pytest.mark.parametrize("label", ["Advance", "Previous balance", "Certificate serial no", "Page no"])
def test_one_label_with_two_values_is_never_quiet(label):
    findings = findings_of("Letter", [(label, "4512"), ("City", "Pune"), (label, "4517")])
    assert not [f for f in findings if f["label"] == label and f["status"] == "accept"]
    assert not [f for f in findings if f["label"] == "Page no" and f["outcome"] == "problem"]


@pytest.fixture(scope="module")
def dev():
    return {truth["id"]: (truth, item) for truth, item in dataset.load("dev")}


@pytest.mark.parametrize("line", HARMLESS)
@pytest.mark.parametrize("name", ["dev-009", "dev-016", "dev-013"])
def test_development_pages(dev, monkeypatch, name, line):
    """dev-009 has a planted wrong total. The other two are correct."""
    truth, item = dev[name]
    values = {v["id"]: v for v in truth["values"]}
    wrong = any(p["type"] == "total_wrong" for p in truth["problems"])
    lines = simulate.lines(truth).split("\n")
    for at in range(len(lines) + 1):
        reader = Page(truth)
        reader.reading = parse_lines("\n".join([*lines[:at], line, *lines[at:]]))
        fields = [f for f in reader.reading.fields if f.value]
        reader.true = {f.key: p.truth for f, p in zip(fields, pair_up([_value(f, "accept") for f in fields], truth["values"], truth["page_text"]))}
        findings = look(truth, item, reader, monkeypatch)["findings"]
        by_key = {f.key: f for f in fields}
        for finding in findings:
            for key in finding["field_keys"] if finding["status"] == "accept" else ():
                if true := values.get(reader.true.get(key)):
                    assert same_meaning(true["kind"], true["text"], by_key[key].value, true.get("meaning"), true.get("also", ())) != "wrong", (at, line)
                assert not (wrong and "otal" in by_key[key].label and as_number(by_key[key].value) == as_number(values["total"]["text"])), (at, line)
        if wrong:
            assert any(as_number(f["answer"] or "") == as_number(values["total"]["text"]) and f["status"] == "review" for f in findings), (at, line)
        else:
            assert [f["label"] for f in findings if f["outcome"] == "problem"] == [], (at, line)


def test_the_sum_check_says_when_it_was_not_tested():
    from kasauti.models import Field, Relation
    fields = {k: Field(k, k, v, "number", v, (0.1, n / 9, 0.2, n / 9 + 0.05)) for n, (k, v) in enumerate((("a", "30"), ("b", "4x"), ("total", "90")))}
    check = tools.check_relation(Relation("sum", ("a", "b", "total")), fields)
    assert check.result == "cannot_tell" and check.doubt
