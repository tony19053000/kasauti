"""Tables that Patram did not write row by row, with its real replies (evaluation/recordings) and changed copies of them.

A value gets a row and a column only if there is exactly one possible place for it. Otherwise it is kept without a label.
"""
import json

import pytest
from conftest import OncePerPage

from evaluation import dataset
from kasauti import tools
from kasauti.investigator import investigate
from kasauti.lines import parse_lines
from kasauti.links import find_links
from kasauti.models import Relation
from kasauti.places import shared
from kasauti.readers import READ_TOKENS, LiveReader
from kasauti.samples import ROOT


@pytest.fixture(scope="module")
def dev():
    return {truth["id"]: (truth, item) for truth, item in dataset.load("dev")}


@pytest.fixture(scope="module")
def replies(dev):
    records = map(json.loads, (ROOT / "evaluation/recordings/dev_samples_1.jsonl").read_text(encoding="utf-8").splitlines())
    ids = {truth["pixels"]: id for id, (truth, _) in dev.items()}
    return {ids[r["image"]]: r["reply"] for r in records if r["max_new_tokens"] == READ_TOKENS and r["image"] in ids}  # page readings


def found(text, **kw):
    return {f.label: f.value for f in parse_lines(text, **kw).fields}


def unlinked(reading):
    return [f for f in reading.fields if f.label.startswith("Value without a label")]


def table(names, *columns):
    return "\n".join(f"{label} | {value}" for label, values in (("Question", names), *columns) for value in values)


# --- a label in front of every cell ---

def test_a_table_with_a_label_before_every_cell(replies):
    reading = parse_lines(replies["dev-021"])
    values = {f.label: f.value for f in reading.fields}
    assert [values[f"{q}, Maximum"] for q in ("Q1", "Q2", "Q3", "Q4", "Q5", "Q6", "Total")] == ["20", "10", "15", "10", "10", "10", "75"]
    assert [values[f"{q}, Marks"] for q in ("Q1", "Q2", "Q3", "Q4", "Q5", "Q6", "Total")] == ["7", "3", "14", "17", "10", "7", "58"]
    assert not reading.incomplete and not unlinked(reading) and "Question" not in values
    links = {(r.type, r.keys[-1]): r.sure for r in find_links(reading.type, reading.fields)}
    assert links[("sum", "total_marks")] and links[("max", "q4_maximum")]


def test_an_absent_or_unreadable_mark_keeps_its_place():
    values = found(table(["Q1", "Q2", "Q3"], ("Marks", ["7", "AB", "?"]), ("Maximum", [10, 20, 30])))
    assert values == {"Q1, Marks": "7", "Q2, Marks": "AB", "Q3, Marks": None,
                      "Q1, Maximum": "10", "Q2, Maximum": "20", "Q3, Maximum": "30"}


@pytest.mark.parametrize("text", [
    table(["Q1", "Q2", "Q3"], ("Maximum", [10, 20, 30]), ("Marks", [7, 8])),            # a mark is missing
    table(["Q1", "Q2", "Q3"], ("Maximum", [10, 20, 30]), ("Marks", [7, 8, 9, 9])),      # one too many
    table(["Q1", "Q2"], ("Maximum", [10, 20, 30]), ("Marks", [7, 8, 9])),               # a name is missing
    table(["Q1", "Q1", "Q3"], ("Maximum", [10, 20, 30]), ("Marks", [7, 8, 9])),         # two rows with one name
    table(["Q1", "Q2", "Q3"], ("Marks", [10, 20, 30]), ("Marks", [7, 8, 9])),           # two columns with one name
    table([1, 2, 3], ("Maximum", [10, 20, 30]), ("Marks", [7, 8, 9])),                  # the names could be values
    "Marks | 7\nMarks | 8\nMarks | 9"])                                                 # no names at all
def test_without_equal_and_clear_runs_no_row_is_guessed(text):
    reading = parse_lines(text)
    assert all(f.label.startswith("Value without a label") for f in reading.fields if f.value and tools.parse_number(f.value) is not None)
    assert {"7", "8"} <= {f.value for f in unlinked(reading)} and reading.incomplete


def test_ordinary_repeated_lines_stay_as_they_are():
    reading = parse_lines("Tea | 5,000\nTea | 5,000\nTea | 5,000\nRice | 9,000\nRice | 9,000\nTotal | 33,000")
    assert [f.label for f in reading.fields] == ["Tea"] * 3 + ["Rice"] * 2 + ["Total"] and not reading.incomplete


def test_after_a_cut_the_lengths_prove_nothing():
    """Repeated lines are taken out of a reply that ran on, so equal lengths can then be a coincidence."""
    text = table(["Q1", "Q2", "Q3"], ("Maximum", [10, 10, 20, 30]), ("Marks", [7, 8, 9])) + "\nMark"
    reading = parse_lines(text, cut_off=True)
    assert len(unlinked(reading)) == 6 == len(reading.fields)


# --- column by column, without values ---

def test_a_bill_written_column_by_column(replies):
    values = found(replies["dev-013"])
    assert [values[f"Paint brush set, {c}"] for c in ("Qty", "Rate", "Amount")] == ["4", "210.00", "840.00"]
    assert [values[f"Tea 500 g, {c}"] for c in ("Qty", "Rate", "Amount")] == ["6", "295.00", "1770.00"]


@pytest.mark.parametrize("old, new", [
    ("210.00 | ?\n", ""),                                         # a cell is missing
    ("Cotton towel | ?\n", ""),                                   # a name is missing
    ("6 | ?\n4 | ?\n1 | ?\n6 | ?", "4 | ?\n6 | ?\n6 | ?\n1 | ?"),  # rows are mixed: quantity x rate is not the amount
    ("Qty | ?\n", "")])
def test_a_bill_that_does_not_fit_keeps_its_values_without_rows(replies, old, new):
    assert old in replies["dev-013"]
    reading = parse_lines(replies["dev-013"].replace(old, new))
    assert {"420.00", "840.00", "1770.00"} <= {f.value for f in unlinked(reading)} and reading.incomplete
    assert not any("," in f.label for f in reading.fields)


def test_one_wrong_amount_stays_visible_in_its_row(replies):
    assert found(replies["dev-013"].replace("840.00 | ?", "480.00 | ?"))["Paint brush set, Amount"] == "480.00"


# --- structure that is lost ---

def test_mixed_rows_of_a_tilted_page_get_no_label(replies):
    """The page was tilted by 7 degrees. Patram gave the maximum of Q1 as "Q1 | 20", lost some rows and mixed others."""
    reading = parse_lines(replies["dev-009"])
    assert not any(f.label.startswith(("Q", "Total", "Marks", "Full marks")) for f in reading.fields)
    assert {"20", "95", "16", "80"} <= {f.value for f in unlinked(reading)} and reading.incomplete
    assert "total_marks" not in {f.key for f in reading.fields}


def test_a_value_without_a_label_is_never_confirmed(dev, replies):
    """Even if every close-up agrees with it."""
    _, item = dev["dev-009"]
    seen = OncePerPage().words(item.document.image)

    class Agrees(LiveReader):
        def __init__(self):
            pass

        def read(self, document):
            return parse_lines(replies["dev-009"])

        def point(self, document, label, kind):
            return None

        def read_region(self, document, box, kind):
            return " ".join(w.text for w in seen if shared(w.box, box) > 0.5)

        def spell(self, document, box):
            return " ".join("".join(self.read_region(document, box, "name").split()))

    report = investigate(item.document, Agrees(), ocr=OncePerPage())
    lost = [f for f in report["findings"] if "Value without a label" in f["label"]]
    assert len(lost) == 14 and {f["status"] for f in lost} == {"review"}
    assert not any(s["confirms"] for f in lost for s in f["steps"])


def test_values_without_a_label_are_never_linked():
    reading = parse_lines("10 | ?\n20 | ?\n30 | ?\n30 | ?\nTea | 10\nRice | 20\nTotal | 30")
    lost = {f.key: f for f in unlinked(reading)}
    assert len(lost) == 4 and not any(f.label_sure for f in lost.values())
    assert not any(set(r.keys) & set(lost) for r in find_links(reading.type, reading.fields))
    for relation in (Relation("same", tuple(lost)[2:]), Relation("sum", tuple(lost)[:3])):
        assert tools.check_relation(relation, lost).result == "cannot_tell"


@pytest.mark.parametrize("line, values", [
    ("420.00 | ?", ["420.00"]), ("420.00", ["420.00"]), ("? | 420.00", ["420.00"]), ("10 | 7", ["10", "7"]), ("5 | 10 | 7", ["5", "10", "7"])])
def test_a_number_without_a_name_is_kept(line, values):
    reading = parse_lines("Name | Asha Rao\n" + line)
    assert [f.value for f in unlinked(reading)] == values and reading.incomplete


def test_a_label_without_a_value_is_still_an_unread_detail():
    assert found("Seat number | ?\nQ1 | ?") == {"Seat number": None, "Q1": None}


def test_a_maximum_alone_in_its_row_is_not_the_mark():
    values = found("Section | Marks | Maximum\nA | 21 | 30\nB | | 35")
    assert values == {"A, Marks": "21", "A, Maximum": "30", "B, Maximum": "35"}


# --- a value with its label in the same cell, and signatures on two lines ---

def test_details_of_a_memo_without_columns(replies):
    values = found(replies["dev-020"])
    assert (values["Replies close on"], values["Fee to bring"], values["Signed by"]) == ("August 1, 2024", "Rs. 4,700", "Omkar Thakur")
    assert "Course organiser" not in values


def test_a_role_below_a_name_is_a_signature(replies):
    assert found(replies["dev-021"])["Signed, Controller of examinations"] == "Bhavna Rana"
    contract = found(replies["dev-018"])
    assert (contract["Customer"], contract["Signed, Customer"], contract["Signed, Service provider"]) == ("Ritu Bora", "Ritu Bora", "Aarav Mistry")


@pytest.mark.parametrize("text", ["Redwood Loom Mills | ?\nCustomer | ?\nTotal | 5", "Redwood Loom Mills\nCustomer\nTotal | 5",
                                  "Hill Gate School\nPrincipal\nTotal | 5"])
def test_a_heading_above_an_empty_label_is_not_a_signature(text):
    assert not any(label.startswith("Signed") for label in found(text))
