"""Amounts in words, lines of a bill, weekdays and tax (kasauti/cross_checks.py), and labels printed in two languages (evaluation/matcher.py).
Every check is tried with a mistake it must name, and with correct or unclear pages on which it must stay silent."""
from decimal import Decimal

import pytest
from PIL import Image
from test_version2 import Page, look, outcomes, problems

from evaluation.matcher import label_forms, pair_up
from kasauti import rules
from kasauti.cross_checks import Page as Around
from kasauti.cross_checks import find, line_of
from kasauti.lines import parse_lines
from kasauti.models import Check, Document, Evidence
from kasauti.number_words import HINDI, amount_in_words


def checks(reply, seen=(), other=None):
    """What the four checks say about this reply of Patram. other: by label, what a close-up or the text reader reads there."""
    reading = parse_lines(reply)
    keys = {f.label: f.key for f in reading.fields}
    texts = [*seen, *reading.notes, *map(line_of, reading.fields)]
    return [f.check for f in find(list(reading.fields), Around(texts, list(seen), {keys[k]: v for k, v in (other or {}).items()}))]


def results(reply, **more):
    """agrees, disagrees, or cannot_tell for a doubt. What is only written down (noted) is left out."""
    return {c.result for c in checks(reply, **more) if c.result != "cannot_tell" or c.doubt}


def noted(reply, **more):
    """What does not fit, but has a reason: no problem and no doubt."""
    return [c.detail for c in checks(reply, **more) if c.result == "cannot_tell" and not c.doubt]


def quiet(reply, **more):
    return not results(reply, **more) - {"agrees"}


# --- amounts in words ---

@pytest.mark.parametrize("text, amount", [
    ("Rupees Seventeen Thousand only", "17000"), ("One Lakh Twenty-Three Thousand Four Hundred and Fifty Six", "123456"),
    ("Rs. Two Crore Five Lakh", "20500000"), ("Twelve hundred", "1200"), ("One Hundred Twenty Thousand", "120000"),
    ("Four Hundred Rupees and Fifty Paise Only", "400.5"), ("INR Six Hundred and Paise Five", "600.05"), ("Zero", "0"),
    ("बारह हज़ार पाँच सौ रुपये मात्र", "12500"), ("एक लाख पैंतालीस हजार", "145000"), ("निन्यानवे", "99")])
def test_words_are_counted(text, amount):
    assert amount_in_words(text)[0] == Decimal(amount)


@pytest.mark.parametrize("text", ["", None, "One Five Eight", "Two Thousand Thousand", "Five Million", "Lakh", "Fivety", "Seventeen Thousnd", "Hundred and",
                                  "डेढ़ लाख", "Rupees", "Twenty Eleven", "Five Hundred Lakh Two Crore", "[illegible] Thousand"])
def test_words_that_make_no_certain_amount_are_left_alone(text):
    assert amount_in_words(text) is None


def test_every_hindi_number_below_100_is_known_once():
    assert set(HINDI.values()) == set(range(1, 100))


PAY = "Pay slip\nBasic pay | 40,000\nAllowance | 10,730\nNet pay | {}\nAmount in words | {}"


def test_wrong_words_are_named():
    [found] = checks(PAY.format("50,730", "Rupees Fifty Thousand Seven Hundred Only"))
    assert found.result == "disagrees" and "50700" in found.detail and found.action


@pytest.mark.parametrize("figures, spoken", [
    ("50,730", "Rupees Fifty Thousand Seven Hundred Thirty Only"),
    ("50,730.40", "Rupees Fifty Thousand Seven Hundred Thirty Only"),   # the words leave out the paise
    ("50,729.60", "Rupees Fifty Thousand Seven Hundred Thirty Only"),   # rounded
    ("50,730", "Rupees Fifty Thousand Sevn Hundred Only"),              # not a word
    ("50,730", "[illegible]"), ("50,73?", "Rupees Fifty Thousand Seven Hundred Only"),
    ("50,730", "Rupees Forty Thousand Only"),                           # the words of another amount on the page
    ("5.00", "Rupees Five Lakh Only")])                                 # figures in lakhs
def test_words_that_fit_or_are_unclear_give_no_alarm(figures, spoken):
    assert quiet(PAY.format(figures, spoken))


def test_paise_that_are_said_must_fit():
    assert "disagrees" in results(PAY.format("50,731.40", "Rupees Fifty Thousand Seven Hundred Thirty and Fifty Paise Only"))
    assert "disagrees" not in results(PAY.format("50,730.50", "Rupees Fifty Thousand Seven Hundred Thirty and Fifty Paise Only"))


def test_words_about_another_amount_are_not_compared_with_the_total():
    assert quiet("Invoice\nTax amount | 180\nTotal | 1,180\nTax amount in words | One Hundred Eighty Only")
    assert quiet("Bill\nTotal | 5,000\nAdvance paid | 2,000\nBalance due | 3,000\nIn words | Three Thousand Only")


def test_money_received_may_be_a_part_of_the_total():
    reply = "Receipt\nTotal | 10,000\n{} | Four Thousand Only"
    assert results(reply.format("Received in words")) == {"cannot_tell"}
    assert results(reply.format("Amount in words")) == {"disagrees"}
    assert results("Receipt\nAmount received | 10,000\nAmount received in words | Four Thousand Only") == {"disagrees"}


def test_words_may_say_the_total_with_tax():
    reply = "Invoice\nSubtotal | 1,000\nIGST 18% | 180\nTotal value | 1,000\nAmount in words | One Thousand {} Only"
    assert quiet(reply.format("One Hundred Eighty"))
    assert "disagrees" in results(reply.format("One Hundred Ninety"))


def test_a_refund_has_no_minus_sign_in_words():
    assert quiet("Note\nTotal | -500\nAmount in words | Five Hundred")


def test_hindi_words_leave_only_a_doubt():
    [found] = checks(PAY.format("50,730", "पचास हज़ार सात सौ रुपये मात्र"))
    assert found.result == "cannot_tell" and found.doubt


def test_a_second_reading_that_fits_leaves_only_a_doubt():
    reply = PAY.format("50,730", "Rupees Fifty Thousand Seven Hundred Only")
    assert results(reply, other={"Net pay": ["50,700"]}) == {"cannot_tell"}
    assert results(reply, other={"Amount in words": ["Rupees Fifty Thousand Seven Hundred Thirty Only"]}) == {"cannot_tell"}
    assert results(reply, other={"Net pay": ["50,780"]}) == {"disagrees"}  # it does not fit either


# --- quantity x rate ---

def bill(*rows, head="Item | Qty | Rate | Amount", more=()):
    return "\n".join(["Bill", head, *rows, *more])


SOAP, RICE = "Soap | 2 | 45.00 | 90.00", "Rice | 3 | 60.00 | 180.00"


def test_a_wrong_line_amount_is_named():
    wrong = [c for c in checks(bill(SOAP, RICE, "Tea | 4 | 95.00 | 830.00")) if c.result != "agrees"]
    assert [c.result for c in wrong] == ["disagrees"] and "380" in wrong[0].detail


@pytest.mark.parametrize("line", [
    "Tea | 4 | 95.00 | 380.00", "Tea | 3 | 33.33 | 100.00", "Tea | 3 | 33.35 | 100", "Sugar | 0.35 | 240.00 | 83.60",
    "Tea | 4 | 95.00 | [illegible]", "Tea | 4? | 95.00 | 830.00", "Tea | 4 | 95.00 | 448.40"])  # the last one with 18% tax
def test_a_line_that_fits_is_rounded_or_unclear_gives_no_alarm(line):
    assert quiet(bill(SOAP, RICE, line))


@pytest.mark.parametrize("reply", [
    bill(SOAP, RICE, "Tea | 4 | 95.00 | 342.00", more=["Discount | 38.00"]),
    bill(SOAP, RICE, "Tea | 4 | 95.00 | 342.00", more=["Special offer on tea"]),
    bill("Soap | 2 | 45.00 | 5.00 | 85.00", "Tea | 4 | 95.00 | 0.00 | 380.00", head="Item | Qty | Rate | Disc | Amount"),
    bill("Soap | 2 | 45.00 | 81.00", RICE, "Tea | 4 | 95.00 | 342.00"),  # two lines of three: another rule that nobody read
    bill("Tea | 4 | 95.00 | 830.00"),                                    # nothing shows how this bill counts
    bill("Soap | 2 | 45.00 | 45.00", "Tea | 4 | 95.00 | 95.00")])        # the rate is of the whole line
def test_discounts_and_other_ways_of_counting_give_no_alarm(reply):
    assert quiet(reply)


def lamp(line, *more, first=(SOAP, RICE)):
    return bill(*first, line, more=more)


@pytest.mark.parametrize("line, reason", [
    ("Cashew | 250 | 90 | 225", "pack"), ("Egg | 6 | 84 | 42", "pack"), ("Bricks | 5000 | 8,000 | 40,000", "pack"), ("Wheat | 150 | 2400 | 3600", "pack"),
    ("Cola | 2 | 40 | 960", "12 times"), ("Room | 1 | 1500 | 3000", "2 times"), ("Tea | 3 | 40 | 80", "below"), ("Phone | 1 | 10000 | 7000", "below")])
def test_packs_and_lower_prices_are_no_problem_but_are_checked_by_a_person(line, reason):
    [found] = [c for c in checks(lamp(line)) if c.result != "agrees"]
    assert found.result == "cannot_tell" and found.doubt and reason in found.detail


def test_a_lower_amount_is_a_problem_if_the_total_needs_quantity_x_rate():
    assert "disagrees" in results(lamp("Tea | 4 | 95.00 | 308.00", "Total | 650.00"))      # 90 + 180 + 380
    assert "disagrees" in results(lamp("Cola | 2 | 40.00 | 960.00", "Sub total | 350.00"))
    assert "disagrees" in results(bill("Tea | 4 | 95.00 | 830.00", more=["Total | 380.00"]))
    assert "disagrees" not in results(lamp("Tea | 4 | 95.00 | 308.00", "Total | 578.00"))  # the lower price is in the total


@pytest.mark.parametrize("line", ["Free delivery on orders above 500", "Shop weekly off: Monday", "Thank you, including your family", "Offer valid for our members",
                                  "MRP is on the pack"])
def test_words_that_are_not_about_these_prices_hide_nothing(line):
    assert "disagrees" in results(lamp("Tea | 4 | 95.00 | 430.00", line))


@pytest.mark.parametrize("line", ["Less discount | 20", "Buy 2 get 10% off", "Special offer on tea", "Buy 2 get 1 free", "Rates are per dozen",
                                  "All prices include GST", "छूट | 20"])
def test_words_about_these_prices_are_written_down_as_the_reason(line):
    reply = lamp("Tea | 4 | 95.00 | 430.00", line)
    assert quiet(reply) and any(line.split(" |")[0] in text for text in noted(reply))


def test_a_reason_in_one_line_does_not_excuse_another_line():
    reply = bill(SOAP, RICE, "Tea offer | 4 | 95.00 | 430.00")
    assert quiet(reply) and noted(reply)
    assert "disagrees" in results(bill(SOAP, "Rice offer | 3 | 60.00 | 180.00", "Tea | 4 | 95.00 | 430.00"))


def test_a_line_that_fits_a_second_reading_leaves_only_a_doubt():
    reply = bill(SOAP, RICE, "Tea | 4 | 95.00 | 830.00")
    assert results(reply, other={"Tea, Amount": ["380.00"]}) == {"agrees", "cannot_tell"}
    assert results(reply, seen=["Tea 4 95.00 380.00"]) == {"agrees", "cannot_tell"}


# --- weekdays ---

@pytest.mark.parametrize("line", ["Event date | Thursday, 5 September 2024", "Event date | 5 September 2024 (Thursday)"])
def test_the_right_weekday_gives_no_alarm_and_a_wrong_one_does(line):
    assert quiet(f"Notice\n{line}")
    [found] = checks(f"Notice\n{line.replace('Thursday', 'Tuesday')}")
    assert found.result == "disagrees" and "Thursday" in found.detail


def test_ambiguous_dates():
    # 05/09/2024 is a Thursday (5 September) or a Thursday (9 May): one weekday, whatever is meant. 04/09/2024 is a Wednesday or a Tuesday.
    assert results("Notice\nEvent date | Monday 05/09/2024") == {"disagrees"}
    assert quiet("Notice\nEvent date | Friday 04/09/2024")
    assert quiet("Notice\nEvent date | Tuesday 04/09/2024")
    # Another date shows that this page writes the day first
    assert results("Notice\nIssued on | 25/08/2024\nEvent date | Friday 04/09/2024") == {"disagrees"}


@pytest.mark.parametrize("reply", [
    "Notice\nEvent date | Friday 31 February 2024", "Notice\nEvent date | Fr?day 5 September 2024", "Notice\nEvent date | Friday [illegible]",
    "Notice\nOpen | Monday to Friday\nIssued on | 5 September 2024", "Notice\nHoliday | Friday\nIssued on | 5 September 2024"])
def test_unreadable_or_unrelated_weekdays_give_no_alarm(reply):
    assert quiet(reply)


@pytest.mark.parametrize("line, wrong", [
    ("The shop is closed every Sunday. 6 September 2023 is the date of this letter.", False),
    ("The shop is closed every Sunday 6 September 2023 is the date of this letter.", False),
    ("Please come on Sunday 6 September 2023 to the office.", True), ("Please come on Sun. 6 September 2023 to the office.", True),
    ("Please come on Wed. 6 September 2023 to the office.", False)])
def test_a_weekday_in_a_sentence_counts_only_directly_before_its_date(line, wrong):
    assert ("disagrees" in results(f"Letter\n{line}")) == wrong


def test_a_day_on_its_own_line_belongs_to_the_date_of_the_same_name():
    assert results("Admit card\nExam date | 6 September 2023\nExam day | Friday") == {"disagrees"}
    assert quiet("Admit card\nIssue date | 6 September 2023\nExam day | Friday")


def test_a_weekday_that_the_text_reader_reads_otherwise_leaves_only_a_doubt():
    assert results("Notice\nEvent date | Tuesday, 5 September 2024", seen=["Event date Thursday, 5 September 2024"]) == {"cannot_tell"}


# --- tax ---

def tax(*lines):
    return "\n".join(["Tax invoice", *lines])


def test_a_wrong_tax_is_named():
    [found] = checks(tax("Taxable value | 4,000.00", "GST 12% | 840.00", "Grand total | 4,840.00"))
    assert found.result == "disagrees" and "480.00" in found.detail


@pytest.mark.parametrize("reply", [
    tax("Taxable value | 4,000.00", "GST 12% | 480.00", "Grand total | 4,480.00"),
    tax("Taxable value | 4,155.00", "GST 12% | 499", "Grand total | 4,654"),                     # rounded to a rupee
    tax("Taxable value | 4,155.55", "CGST 9% | 374.00", "SGST 9% | 374.00", "Grand total | 4,903.55"),
    tax("Goods total | 4,480.00", "GST 12% | 480.00", "Grand total | 4,480.00"),                 # the tax is inside the total
    tax("Goods total | 4,480.00", "GST 12% (included) | 480.00", "Grand total | 4,480.00"),
    tax("All prices include tax", "Goods total | 4,480.00", "GST 12% | 840.00", "Grand total | 5,320.00"),
    tax("Goods total | 4,000.00", "Discount | 400.00", "GST 12% | 432.00", "Grand total | 4,032.00"),
    tax("Goods total | 4,000.00", "Delivery | 100.00", "GST 12% | 492.00", "Grand total | 4,592.00"),  # also due on the delivery
    tax("Goods total | 4,000.00", "GST 5% | 100.00", "GST 12% | 240.00", "Grand total | 4,340.00"),  # several rates
    tax("Taxable value | 4,000.00", "GST 12% | [illegible]", "Grand total | 4,840.00"),
    tax("Taxable value | 4,000.00", "GST 12% | 840.00"),                                         # no total shows how it counts
    tax("Taxable value | 4,000.00", "Income tax 10% | 840.00", "Grand total | 4,840.00")])
def test_other_ways_of_charging_tax_give_no_alarm(reply):
    assert "disagrees" not in results(reply)


def test_a_tax_that_is_too_small_may_be_due_on_a_part_of_the_goods():
    assert results(tax("Taxable value | 4,000.00", "GST 12% | 240.00", "Grand total | 4,240.00")) == {"cannot_tell"}


@pytest.mark.parametrize("line", ["MRP of each item is on the pack", "Composition of goods may vary", "Thank you, including your family"])
def test_words_that_are_not_about_the_tax_hide_nothing(line):
    assert "disagrees" in results(tax("Taxable value | 4,000.00", "GST 12% | 840.00", "Grand total | 4,840.00", line))


@pytest.mark.parametrize("line", ["Prices include GST", "Rice is exempt", "Composition scheme dealer"])
def test_words_about_the_tax_are_written_down_as_the_reason(line):
    reply = tax("Taxable value | 4,000.00", "GST 12% | 840.00", "Grand total | 4,840.00", line)
    assert quiet(reply) and line in noted(reply)[0]


@pytest.mark.parametrize("wrong", ["80.00", "110.00"])
def test_only_the_wrong_half_of_a_tax_is_blamed(wrong):
    total = f"{1090 + float(wrong):.2f}"
    reading = parse_lines(tax("Taxable value | 1,000.00", "CGST 9% | 90.00", f"SGST 9% | {wrong}", f"Grand total | {total}"))
    found = [f for f in find(list(reading.fields), Around()) if f.check.result != "agrees"]
    assert [(f.check.result, len(f.keys)) for f in found] == [("disagrees", 1)] and "sgst" in found[0].keys[0]
    # Neither half fits its rate: nobody knows which one is wrong
    reading = parse_lines(tax("Taxable value | 1,000.00", "CGST 9% | 70.00", f"SGST 9% | {wrong}", "Grand total | 1,180.00"))
    assert any(len(f.keys) == 2 and f.check.result == "disagrees" for f in find(list(reading.fields), Around()))


def test_the_two_halves_of_a_tax_are_equal():
    halves = "Taxable value | 4,000.00", "CGST 9% | 360.00", "SGST 9% | {}", "Grand total | 4,720.00"
    assert quiet(tax(*halves).format("360.00")) and quiet(tax(*halves).format("360.04")) and quiet(tax(*halves).format("[illegible]"))
    assert "disagrees" in results(tax(*halves).format("390.00"))
    assert "disagrees" not in results(tax(*halves).format("390.00"), other={"SGST 9%": ["360.00"]})


# --- in the engine ---

ROWS = [("Basic pay", "40,000"), ("Allowance", "10,730"), ("Net pay", "50,730"), ("Amount in words", "Fifty Thousand Seven Hundred")]


def test_the_engine_names_wrong_words_and_asks_nothing_more(monkeypatch):
    page = Page("Pay slip", ROWS)
    found = look(page)
    assert {"Net pay", "Amount in words"} <= problems(found) and found["Net pay"]["cause"] == found["Amount in words"]["cause"] is not None
    assert "Basic pay" not in problems(found)
    without = Page("Pay slip", ROWS)
    monkeypatch.setattr("kasauti.investigator.cross_checks.find", lambda fields, page: [])
    look(without)
    assert page.asked == without.asked and page.asked  # the same questions, in the same order


def test_a_match_never_helps_to_accept(monkeypatch):
    """Everything that fits is only noted: the same values are accepted with and without these checks."""
    rows = [*ROWS[:3], ("Amount in words", "Fifty Thousand Seven Hundred Thirty"), ("Paid on", "Thursday, 5 September 2024")]
    blind = {(n, 1): None for n in range(5)}  # the text reader sees no value, so nothing independent confirms one
    for sees in (None, blind):
        with_checks = look(Page("Pay slip", rows, sees=sees))
        with monkeypatch.context() as m:
            m.setattr("kasauti.investigator.cross_checks.find", lambda fields, page: [])
            assert outcomes(with_checks) == outcomes(look(Page("Pay slip", rows, sees=sees)))
    assert not any(c.confirms for c in checks("\n".join(["Pay slip", *(" | ".join(r) for r in rows)])))
    fits = Check("check_logic", "agrees", "fits")
    assert not rules.may_accept(Evidence("50,730", [fits], read_alone=True, place_sure=True, label_sure=True))


def test_the_typed_file_is_not_called_wrong_by_a_paper_that_contradicts_itself():
    from kasauti.records import Record
    rows = [("Roll number", "4417"), ("Name", "Asha Verma"), ("Maths", "70"), ("Science", "88"), ("Total marks", "158"),
            ("Total in words", "{}")]
    record = [Record("4417", "Asha Verma", "185")]
    said = {}
    for spoken in ("One Hundred Fifty Eight", "One Hundred Eighty"):
        report = look(Page("Mark sheet", [(a, b.format(spoken)) for a, b in rows]), record)
        said[spoken] = report["Total marks"]["suggestion"]
    assert said["One Hundred Fifty Eight"]["target"] == "Typed file" and said["One Hundred Eighty"] is None


def test_the_order_of_the_questions_is_fixed():
    """The maximum marks come last, in the order of the page. A set would give another order in every run, and so other questions at the limit."""
    from kasauti.investigator import _Case
    page = Page("Mark sheet", [(f"Paper {n}, Maximum marks", str(100 + n)) for n in range(9)])
    reading = page.read(None)
    case = _Case(Document("p", "", Image.new("RGB", (1000, 1000))), page, reading, Decimal(35), 40, page)
    case._find_places()
    case._link()
    keys = case._important(None)
    assert len(keys) == 9 and keys == [f.key for f in reading.fields]


# --- labels in two languages ---

def value(id, label, text, kind="number", names=()):
    return {"id": id, "label": label, "names": list(names), "text": text, "kind": kind}


def judged(readings, truths):
    return [(p.truth, p.result) for p in pair_up([{"key": f"k{n}", "label": a, "value": b, "quote": None} for n, (a, b) in enumerate(readings)], truths, [])]


@pytest.mark.parametrize("label, forms", [
    ("Name / नाम", {"Name", "नाम"}), ("नाम (Name)", {"Name", "नाम"}), ("Paper / पेपर 1", {"Paper 1", "पेपर 1"}), ("Date / Time", set()), ("Name", set()),
    ("Amount (₹)", set()), ("Class 9 / कक्षा 10", set()), ("Total नाम / Name", set())])
def test_only_two_names_of_one_thing_are_taken_apart(label, forms):
    assert label_forms(label)[0] == label and set(label_forms(label)[1:]) == forms


def test_a_label_in_two_languages_is_matched_in_either_and_the_value_stays_strict():
    truths = [value("total", "कुल अंक / Total marks", "158"), value("roll", "Roll number", "4417", "id")]
    for label in ("Total marks", "कुल अंक", "Total marks / कुल अंक"):
        assert judged([(label, "158")], truths) == [("total", "right")]
        assert judged([(label, "185")], truths) == [("total", "wrong")]
        assert judged([(label, "4417")], truths) == [("total", "wrong")]  # the value of another detail does not move it there


def test_two_languages_never_join_different_details():
    truths = [value("got", "Marks / अंक", "71"), value("top", "Maximum marks / अधिकतम अंक", "100")]
    assert judged([("Maximum marks", "71")], truths) == [("top", "wrong")]
    assert judged([("Marks", "100")], truths) == [("got", "wrong")]
    # The two languages name two different details of the page: nobody knows which one is meant
    split = [value("name", "Name", "Asha", "name"), value("place", "स्थान", "Pune", "text")]
    assert judged([("Name / स्थान", "Asha")], split)[0][1] == "ambiguous"
