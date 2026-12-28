"""Real replies to the reading prompt that was chosen (gpu/prompt_compare_results.jsonl), and the forms it brings: running text
that is copied whole, and labels and numbers on lines of their own. Development pages only."""
import json

import pytest

from evaluation import dataset
from evaluation.matcher import pair_up
from evaluation.methods import _value
from evaluation.run_calls import pixel_hash
from kasauti.lines import parse_lines
from kasauti.links import find_links
from kasauti.readers import READ_PROMPT, parse_reading
from kasauti.samples import ROOT
from kasauti.straighten import level_copy


@pytest.fixture(scope="module")
def pages():
    """name: (truth, reply)"""
    truths = {pixel_hash(level_copy(item.document.image)): truth for split in ("dev", "cord_dev") for truth, item in dataset.load(split)}
    lines = map(json.loads, (ROOT / "gpu/prompt_compare_results.jsonl").read_text(encoding="utf-8").splitlines())
    chosen = [r for r in lines if "write only its text. In a table, give each number its own line" in r["prompt"] and "Skip anything" in r["prompt"]]
    return {truths[r["image"]]["id"]: (truths[r["image"]], r) for r in chosen if r["image"] in truths}


def details(text):
    return {f.label: f.value for f in parse_lines(text).fields}


def test_the_prompt_in_use_is_the_one_that_was_compared(pages):
    assert len(pages) == 26 and {r["prompt"] for _, r in pages.values()} == {READ_PROMPT}


def test_nothing_is_read_wrongly_and_most_values_are_found(pages):
    right = total = 0
    for name, (truth, r) in pages.items():
        fields = [f for f in parse_reading(r["reply"], r["cut_off"]).fields if f.value]
        pairs = pair_up([_value(f, "accept") for f in fields], truth["values"], truth["page_text"])
        assert not [f.label for f, p in zip(fields, pairs) if p.result == "wrong"], name
        right, total = right + sum(p.result == "right" for p in pairs), total + len(truth["values"])
    assert total == 250 and right >= 205


def test_a_whole_agreement_in_running_text(pages):
    found = details(pages["dev-007"][1]["reply"])
    assert found["Property"] == "5 Mill Lane, Devpura" and found["Monthly rent in words"] == "Rupees Seventeen Thousand only"
    assert found["Notice period"] == found["Notice to leave, as agreed"] == "three months"
    assert found["Signed, Landlord"] == found["Landlord"] == "Leela Varma" and found["Signed, Occupant"] == "Jyoti Barman"
    reading = parse_lines(pages["dev-007"][1]["reply"])
    assert ("same", ("notice_period", "notice_to_leave_as_agreed")) in [(r.type, r.keys) for r in find_links(reading.type, reading.fields)]


def test_a_letter_in_running_text(pages):
    reading = parse_lines(pages["dev-005"][1]["reply"])
    found = {f.label: f for f in reading.fields}
    assert found["Venue"].value == "Town Library, first floor" and found["Time"].value == "9:15 am" and found["Addressed to"].value == "Ms. Ishita Rathore"
    # Nothing on the page says that these are a venue, a time and an address, so they can never be accepted.
    assert all(found[label].derived == "invented" for label in ("Venue", "Time", "Address", "Date", "Addressed to"))
    assert found["Reply by"].derived == found["Fee"].derived == "sentence"  # only OCR can make these certain


@pytest.mark.parametrize("text, label, value", [
    ("The meeting will be held on 5 May 2025 from 11 am at Community Hall, Block B.", "Venue", "Community Hall, Block B"),
    ("The society meets every month at Green Park.", "Venue", "Green Park"),
    ("Either party may close this contract with 30 days' written notice to the other.", "Notice period", "30 days"),
    ("The shop at 14 Station Road, Pune shall be used only for trade by the tenant.", "Property", "14 Station Road, Pune"),
    ("A deposit of Rs. 51,000 (Rupees Fifty One Thousand only) is held until the end.", "Deposit in words", "Rupees Fifty One Thousand only")])
def test_general_wording(text, label, value):
    assert details(text)[label] == value


@pytest.mark.parametrize("text", [
    "The fee will be at Rs. 500 for every member of the club this year.", "We looked at the notice for three months without any answer.",
    "Please meet the clerk at the desk before the end of this month.", "The price at 14 shops was compared by the members last week."])
def test_wording_that_says_nothing_of_the_kind(text):
    assert not {"Venue", "Notice period", "Property"} & set(details(text))


# --- a label and its number on lines of their own ---

def test_a_pay_slip_written_line_by_line(pages):
    found = details(pages["dev-022"][1]["reply"])
    assert found["Basic pay"] == "14,500.00" and found["Taken off"] == "2,990.00" and found["Take-home pay"] == "22,660.00"
    assert {v for label, v in found.items() if label.startswith("Value without")} <= {"Wage slip for February 2024"}


@pytest.mark.parametrize("lines", [
    "17,000\nSUB TOTAL\n17,000\nTAX\n1,700\nTOTAL\n18,700",                # a number in front: above or below?
    "Tea\n20\nRice\n40\nOil\n30\nTotal",                                     # an amount label at the end: the numbers may stand above
    "Tea\n20\nRice\n40", "Tea\nRice\nOil\n20\n40\n30"])                       # too few; column by column
def test_numbers_stay_without_a_label_if_the_order_is_not_certain(lines):
    found = details(lines)
    assert found and all(label.startswith("Value without a label") for label in found)


def test_words_after_the_last_number_do_no_harm():
    assert details("Tea\n20\nGST 5%\n1\nTotal\n21\nThank you") == {"Tea": "20", "GST 5%": "1", "Total": "21"}
