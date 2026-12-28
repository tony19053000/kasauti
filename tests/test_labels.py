"""Labels that our own code makes, from separate lines, extra cells or sentences. They count only if OCR sees them with the
value on the page. Pages are drawn and OCR is real; the last test uses real Patram replies. A wrong label is worse than a
missing value: do not weaken a test to pass."""
import json
import random

import pytest
from test_one_place import Page, look as investigate_page
from test_the_rule import Printed, Seen, accepted, draw

from evaluation import dataset
from evaluation.matcher import pair_up, same_meaning
from evaluation.methods import _value
from evaluation.run_calls import pixel_hash
from kasauti import app
from kasauti.investigator import investigate
from kasauti.lines import parse_lines
from kasauti.readers import READ_PROMPT, parse_reading
from kasauti.samples import ROOT, SAMPLES
from kasauti.straighten import level_copy


def page(rows, reply, x=(80, 400, 620, 860), ocr=None):
    cells = [(x[j], 80 + 60 * i, str(v)) for i, row in enumerate(rows) for j, v in enumerate(row) if v != ""]
    report = investigate(draw(cells), Printed(reply, cells), ocr=ocr or Seen())
    return {f["label"]: f for f in report["findings"]}


def values(found):
    return {(label, f["answer"]) for label, f in found.items() if f["status"] == "accept"}


# --- nothing with a number disappears ---

CERTIFICATE = ("Northfield Institute\nDEGREE CERTIFICATE\nThis is to certify that\nMeera Joshi\nDate of birth: {}\nhas completed the three-year degree of\n"
               "Bachelor of Commerce\nand graduated on 30 June 2021\nCertificate no. NI-20418\nRegistrar")


@pytest.mark.parametrize("name, birth, problem", [("certificate_problem", "12 May 2015", True), ("certificate_correct", "12 May 2000", False)])
def test_the_certificate_written_as_running_lines(name, birth, problem):
    """The shape is Patram's real reply to the blurred certificate."""
    reader = Printed(CERTIFICATE.format(birth), [])
    reader.shown = lambda box: None
    image = SAMPLES[name].image
    found = {f["label"]: f for f in investigate(app.load_image("c", image.read_bytes()), reader, ocr=Seen())["findings"]}
    assert found["Certificate no"]["answer"] == "NI-20418" and found["Completion date"]["answer"] == "30 June 2021"
    assert ("age of 6" in found["Date of birth"]["reason"] and found["Date of birth"]["outcome"] == "problem") is problem


@pytest.mark.parametrize("line", [
    "and graduated on 01 June 2008", "Certificate no. NI-2008-001", "Wage slip for February 2024", "SUB TOTAL 17,000", "1 x 17,000", "valid till 30/06/2025",
    "Block 7, second gate", "59 Lake Road, Nilampur", "Goods once sold are exchanged within 10 days against this paper.", "Rs. 500", "9:15 am"])
def test_a_line_with_a_number_never_disappears(line):
    shown = " ".join(f"{f.label} {f.value} {f.quote}" for f in parse_lines("Notice\n" + line).fields)
    assert all(word in shown for word in line.split() if any(map(str.isdigit, word)))


def test_a_date_is_never_part_of_a_label():
    reading = parse_lines("The agreement runs from 1 June 2024 to 31 May 2025 without a break.")
    assert {f.label: f.value for f in reading.fields} == {"Starts on": "1 June 2024", "Ends on": "31 May 2025"}
    assert not any(c.isdigit() for f in parse_lines("Closed 1 June 2024 till 5 June 2024 for all of the members.").fields for c in f.label)


# --- extra cells and separate lines ---

HEAD = "Pay slip\nEarnings | Amount | Deductions | Amount\n"
SLIP = [("Earnings", "Amount", "Deductions", "Amount"), ("Basic pay", "14,500", "Provident fund", "1,740"), ("House rent", "", "Professional tax", "200"),
        ("Travel", "2,600", "Uniform", "1,050"), ("Total earnings", "17,100", "Taken off", "2,990")]


def test_a_blank_cell_does_not_move_a_number_to_another_label():
    found = page(SLIP, HEAD + "\n".join(" | ".join(v for v in row if v) for row in SLIP[1:]))
    assert not [f for label, f in found.items() if label.startswith("House rent") and f["status"] == "accept"]
    assert not any("Provident" in (f["answer"] or "") or "Professional" in (f["answer"] or "") for f in found.values() if f["status"] == "accept")
    assert found["Professional tax"]["status"] == "review" and "label of this value is not certain" in found["Professional tax"]["reason"]


def test_two_tables_side_by_side_keep_their_own_labels():
    whole = [(*SLIP[0],), SLIP[1], ("House rent", "5,800", "Professional tax", "200"), SLIP[3], ("Total earnings", "22,900", "Taken off", "2,990")]
    found = page(whole, HEAD + "\n".join(" | ".join(row) for row in whole[1:]))
    got = {(label.split(",")[0], f["answer"]) for label, f in found.items() if f["status"] == "accept"}
    assert got == {(row[i], row[i + 1]) for row in whole[1:] for i in (0, 2)}


ABOVE = ["Amount", "14,500", "Basic pay", "5,800", "House rent", "2,600", "Travel", "1,050", "Uniform"]


@pytest.mark.parametrize("lines", [ABOVE, ["Salary", *ABOVE[1:-1], "Signed by the clerk"], ["Basic pay", "House rent", "5,800", "Travel", "2,600", "Uniform", "1,050", "Special pay"]])
def test_values_above_their_labels_are_never_accepted_under_the_wrong_one(lines):
    assert values(page([(line,) for line in lines], "Pay slip\n" + "\n".join(lines))) == set()


PAIRS = [("Basic pay", "14,500"), ("House rent", "5,800"), ("Travel", "2,600"), ("Uniform", "1,050")]


def test_a_label_beside_its_number_is_confirmed_by_ocr_only():
    reply = "Pay slip\n" + "\n".join(text for pair in PAIRS for text in pair)
    assert values(page(PAIRS, reply)) == set(PAIRS)
    assert values(page(PAIRS, reply, ocr=Seen(lambda w: any(map(str.isalpha, w.text))))) == set()  # OCR misses the labels
    cells = [(80 + 320 * j, 80 + 60 * i, v) for i, pair in enumerate(PAIRS) for j, v in enumerate(pair)]
    assert investigate(draw(cells), Printed(reply, cells))["counts"]["accept"] == 0  # no OCR at all


def test_a_part_of_the_printed_label_is_another_label():
    rows = [("Green tea", "14,500"), ("Rice", "5,800"), ("Soap", "2,600")]
    assert values(page(rows, "Bill\ntea\n14,500\nRice\n5,800\nSoap\n2,600")) == set(rows[1:])


# --- sentences ---

def sentence(text, *more):
    cells = [(60, 100 + 60 * n, line) for n, line in enumerate((text, *more))]
    return page([(line,) for line in (text, *more)], "Lease deed\n" + "\n".join((text, *more)), x=(20,))


@pytest.mark.parametrize("text", ["The rent is Rs. 17,000 for the flat and the rent is Rs. 15,000 for shops.", "The rent is Rs. 17,000 now, but the rent is Rs. 15,000 later."])
def test_one_sentence_that_contradicts_itself_is_a_problem(text):
    report = investigate(draw([]), Printed("Lease deed\n" + text, []))
    assert report["counts"]["accept"] == 0
    assert any(f["outcome"] == "problem" and "17,000" in f["reason"] and "15,000" in f["reason"] for f in report["findings"])


def test_a_sentence_with_two_dates_gives_no_certain_label():
    assert values(sentence("Letting begins on 1 March 2024 and ends on 5 May 2025.")) == set()


@pytest.mark.parametrize("lines", ["Hill Club\n59 Lake Road, Nilampur\n13 June 2025\nMs. Ishita Rathore", "Ms. Ishita Rathore | 81 Canal Road, Mandakhera"])
def test_a_label_that_is_not_on_the_page_is_never_certain(lines):
    fields = parse_lines("Letter\n" + lines).fields
    assert fields and all(f.derived == "invented" for f in fields)


def test_two_addresses_are_not_a_contradiction():
    found = sentence("59 Lake Road, Nilampur", "81 Canal Road, Mandakhera")
    assert len(found) >= 1 and all(f["outcome"] != "problem" for f in found.values())


# --- real replies, disturbed ---

@pytest.fixture(scope="module")
def replies():
    items = {pixel_hash(level_copy(item.document.image)): (truth, item) for truth, item in dataset.load("dev")}
    rows = map(json.loads, (ROOT / "gpu/prompt_compare_results.jsonl").read_text(encoding="utf-8").splitlines())
    return [(*items[r["image"]], r["reply"]) for r in rows if r["prompt"] == READ_PROMPT and r["image"] in items]


def disturbed(reply, how, rng):
    lines = reply.split("\n")
    if how == "split":  # every cell on a line of its own
        lines = [cell for line in lines for cell in line.split(" | ")]
    if how in ("drop", "split"):
        lines = [line for line in lines if rng.random() > 0.15]
    elif how == "swap":
        for _ in range(4):
            i = rng.randrange(len(lines) - 1)
            lines[i], lines[i + 1] = lines[i + 1], lines[i]
    elif how == "shuffle":
        rng.shuffle(lines)
    elif how == "cell":  # one cell is lost in some of the lines
        lines = [" | ".join(c for n, c in enumerate(line.split(" | ")) if rng.random() > 0.12 or line.count("|") == 0) for line in lines]
    return "\n".join(line for line in lines if line)


@pytest.mark.parametrize("seed", range(3))
@pytest.mark.parametrize("how", ["drop", "swap", "shuffle", "split", "cell"])
def test_disturbed_real_replies_never_give_a_wrong_label(replies, monkeypatch, how, seed):
    assert len(replies) == 10
    for truth, item, reply in replies:
        reader = Page(truth)
        reader.reading = parse_reading(disturbed(reply, how, random.Random(f"{seed}{truth['id']}")))
        fields = [f for f in reader.reading.fields if f.value]
        pairs = pair_up([_value(f, "accept") for f in fields], truth["values"], truth["page_text"])
        reader.true = {f.key: p.truth for f, p in zip(fields, pairs)}
        by_id, by_key = {v["id"]: v for v in truth["values"]}, {f.key: f for f in fields}
        for finding in investigate_page(truth, item, reader, monkeypatch)["findings"]:
            for key in finding["field_keys"] if finding["status"] == "accept" else ():
                if true := by_id.get(reader.true.get(key)):
                    result = same_meaning(true["kind"], true["text"], by_key[key].value, true.get("meaning"), true.get("also", ()))
                    assert result != "wrong", (truth["id"], by_key[key].label, by_key[key].value, true["text"])


# --- a sentence about another time or case ---

@pytest.mark.parametrize("text, value", [
    ("Members who paid earlier must not pay Rs. 4,700 again this year.", "Rs. 4,700"), ("Last year you were asked to pay Rs. 3,100 and this year nothing is due.", "Rs. 3,100"),
    ("You need not pay Rs. 4,700 at the desk again.", "Rs. 4,700"), ("Unless you are told so, please pay Rs. 4,700 at the desk.", "Rs. 4,700"),
    ("You would pay Rs. 4,700 without the discount for members.", "Rs. 4,700"), ("Previously the fee was held at a fee of Rs. 500 for all.", "Rs. 500"),
    ("Please pay Rs. 4,700 if you come without a card.", "Rs. 4,700")])
def test_a_sentence_about_another_case_gives_no_certain_label(text, value):
    found = sentence(text)
    shown = [f for f in found.values() if f["answer"] == value]
    assert shown and all(f["status"] == "review" and "label of this value is not certain" in f["reason"] for f in shown)


def test_the_old_and_the_new_rent_are_both_shown_and_not_accepted():
    found = parse_lines("The old rent of Rs. 15,000 is over and from June the new rent is Rs. 17,000.").fields
    assert [(f.value, f.derived) for f in found] == [("Rs. 15,000", "made"), ("Rs. 17,000", "made")]


def test_an_ordinary_sentence_and_a_printed_label_are_not_affected():
    for text, status in (("Please pay Rs. 4,700 at the desk before noon.", "accept"), ("Please do not pay Rs. 4,700 at the desk before noon.", "review")):
        cells = [(20, 100, text)]
        reader = Printed("Lease deed\n" + text, cells)
        reader.shown = lambda box: "Rs. 4,700"
        found, = investigate(draw(cells), reader, ocr=Seen())["findings"]
        assert (found["label"], found["answer"], found["status"]) == ("Amount to pay", "Rs. 4,700", status)
    fields = parse_lines("Letter\nFee if paid late | 500\nAmount not paid | 300\nOld balance: 200").fields
    assert len(fields) == 3 and all(f.derived is None and f.label_sure for f in fields)
