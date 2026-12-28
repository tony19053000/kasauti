"""The parser against what Patram really wrote for tilted pages and public receipts (evaluation/recordings/round1b_1.jsonl),
and against the forms that a new reading prompt may bring. Development pages only."""
import json

import pytest
from conftest import FakeReader, png

from evaluation import dataset, methods
from evaluation.methods import Item
from evaluation.recordings import RecordedReader, Recordings
from evaluation.run_calls import pixel_hash
from kasauti.investigator import investigate
from kasauti.lines import parse_lines
from kasauti.links import find_links
from kasauti.models import Document
from kasauti.readers import READ_PROMPT, ReaderError, parse_reading
from kasauti.samples import ROOT
from kasauti.straighten import level_copy


@pytest.fixture(scope="module")
def replies():
    ids = {pixel_hash(level_copy(item.document.image)): truth["id"] for split in ("dev", "cord_dev") for truth, item in dataset.load(split)}
    lines = (ROOT / "evaluation/recordings/round1b_1.jsonl").read_text(encoding="utf-8").splitlines()
    return {ids[r["image"]]: r for r in map(json.loads, lines) if r["image"] in ids}


def details(text, **kw):
    return [(f.label, f.value) for f in parse_lines(text, **kw).fields]


def test_no_real_reply_is_an_error_and_a_loop_is_never_called_complete(replies):
    loops = 0
    for name, r in replies.items():
        reading = parse_reading(r["reply"], r["cut_off"])
        assert reading.incomplete or not r["cut_off"], name
        report = investigate(Document.from_bytes("x", png()), FakeReader(reading))
        assert report["document"]["complete"] is not reading.incomplete and report["counts"]["accept"] == 0
        if not reading.fields:
            loops += 1
            assert [(f["status"], f["reason"]) for f in report["findings"]] == [("abstain", "No details could be read from this document.")]
    assert loops == 12


def test_a_loop_makes_up_labels_that_are_not_shown(replies):
    assert "상점" in replies["receipt_017"]["reply"] and parse_reading(replies["receipt_017"]["reply"], True).fields == ()


def test_real_receipts(replies):
    found = {name: dict(details(replies[name]["reply"])) for name in ("receipt_004", "receipt_009", "receipt_014", "receipt_019")}
    assert found["receipt_004"]["DISCOUNT"] == "19,400" and found["receipt_014"]["PBI"] == "25,585"
    assert found["receipt_019"]["ANBUSH DBL CHS"] == "60000"
    assert found["receipt_009"]["Value without a label 1"] == "36000"  # "36000 | 36000" is not lost, and not given a label
    for name, parts in (("receipt_014", ("SUBTOTAL", "Service", "PBI", "TOTAL")), ("receipt_019", ("NET SALES", "TAX", "AMOUNT DUE"))):
        reading = parse_reading(replies[name]["reply"])
        labels = {f.key: f.label for f in reading.fields}
        assert parts in [tuple(labels[k] for k in r.keys) for r in find_links(reading.type, reading.fields) if r.type == "sum"], name


def test_a_page_that_only_loops_counts_as_a_page_without_an_answer(replies):
    truth, item = next(d for d in dataset.load("cord_dev") if d[0]["id"] == "receipt_000")
    reader = RecordedReader(Recordings([replies["receipt_000"] | {"prompt": READ_PROMPT}]))
    for outcome in (methods.patram_alone(item, reader), methods.kasauti(Item(item.document, None), reader)):
        assert outcome.failed and outcome.values == []


# --- a label above its value ---

def test_labels_and_values_on_lines_of_their_own_are_joined(replies):
    found = dict(details(replies["dev-024"]["reply"]))
    assert found["Holder"] == "Kabir Banerjee" and found["Date of birth"] == "02.07.2017" and found["Finished on"] == "13.07.2024"
    assert found["Programme"] == "Diploma in Civil Engineering" and found["Serial"] == "MC-76407"


@pytest.mark.parametrize("lines", [
    "Holder\nDate of birth\nKabir Banerjee\n02.07.2017",                          # column by column
    "Kabir Banerjee\nHolder\n02.07.2017\nDate of birth\n02.08.2021\nJoined on",      # the label stands below its value
    "02.07.2017\nJoined on\n02.08.2021\nFinished on\n13.07.2024",                   # one date too many: above or below?
    "Holder\n02.07.2017\nDate of birth\nKabir Banerjee", "Holder\nKabir Banerjee"])    # the wrong kinds; only one pair
@pytest.mark.parametrize("mark", ["", " | ?", " | unclear"])
def test_they_stay_apart_if_it_is_not_certain(lines, mark):
    found = dict(details("Certificate\n" + "\n".join(line + mark for line in lines.split("\n"))))
    assert found.get("Holder") is None and found.get("Date of birth") is None and found.get("Joined on") is None


# --- the forms of the new prompts ---

@pytest.mark.parametrize("table", [
    "Paper | Max. marks | Scored\nPhysics | 50 | 41\nHindi | 50 | 34\nTotal | 100 | 75",
    "Physics, Max. marks | 50\nPhysics, Scored | 41\nHindi, Max. marks | 50\nHindi, Scored | 34\nTotal, Max. marks | 100\nTotal, Scored | 75"])
def test_both_ways_of_writing_a_table_give_the_same_details(table):
    reading = parse_lines("Statement of marks\n" + table)
    assert [(f.label, f.value, f.column) for f in reading.fields] == [
        ("Physics, Max. marks", "50", "Max. marks"), ("Physics, Scored", "41", "Scored"), ("Hindi, Max. marks", "50", "Max. marks"),
        ("Hindi, Scored", "34", "Scored"), ("Total, Max. marks", "100", "Max. marks"), ("Total, Scored", "75", "Scored")]
    links = [(r.type, r.sure) for r in find_links(reading.type, reading.fields)]
    assert links.count(("sum", True)) == 2 and links.count(("max", True)) == 3


def test_unclear_as_a_value():
    reading = parse_lines("Name | unclear\nRoll number | 14\nTotal | 72 (unclear)\nunclear | unclear\nSection A | 30 | unclear")
    assert [(f.label, f.value, f.unclear) for f in reading.fields] == [
        ("Name", None, False), ("Roll number", "14", False), ("Total", "72", True), ("Section A", "30", False), ("Section A", None, False)]


def test_lines_without_a_label_and_running_text():
    reading = parse_lines("Auntie Anne's\nMall of the North, second floor\nCINNAMON SUGAR | 17,000\nTOTAL | 17,000\nThank you, please come again")
    assert [f.label for f in reading.fields] == ["CINNAMON SUGAR", "TOTAL"] and "Auntie Anne's" in reading.notes and not reading.incomplete


@pytest.mark.parametrize("reply, cut_off, values", [
    ("Total | 72\n" + "Tea | 5\n" * 200 + "Te", True, ["72", "5"]), ("Total | 72\n" + "? | ?\n" * 200, True, ["72"]),
    ("Cafe | " + "? | " * 300, True, []), ("? | ?\n? | ?", False, []), ("Total | 7", True, [])])
def test_a_loop_keeps_what_is_readable(reply, cut_off, values):
    reading = parse_reading(reply, cut_off)
    assert [f.value for f in reading.fields if f.value] == values and (reading.incomplete or not cut_off)


@pytest.mark.parametrize("reply", ["", "```\n```", "I am sorry, I cannot read this page.", '{"value": 1}'])
def test_what_is_no_list_at_all_is_still_an_error(reply):
    with pytest.raises(ReaderError):
        parse_reading(reply)
