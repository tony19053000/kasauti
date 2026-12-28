from datetime import date
from decimal import Decimal

import pytest

from conftest import make_field, make_reading
from kasauti import tools
from kasauti.models import Field, Relation


def check(type_, values, kinds=None):
    reading = make_reading(values, [], kinds)
    return tools.check_relation(Relation(type_, tuple(values)), {f.key: f for f in reading.fields})


DATES = {"a": "date", "b": "date"}


@pytest.mark.parametrize("text, expected", [
    ("12 May 2015", date(2015, 5, 12)), ("12th May, 2015", date(2015, 5, 12)), ("May 12, 2015", date(2015, 5, 12)),
    ("6 Sept 2025", date(2025, 9, 6)), ("05/06/2020", None), ("25/06/2020", date(2020, 6, 25)), ("2020-06-05", date(2020, 6, 5)),
    ("31 February 2021", "invalid"), ("05/13/2020", None), ("May 2015", None), ("5 Mayor 2015", None), (None, None),
])
def test_parse_date(text, expected):
    assert tools.parse_date(text) == expected


@pytest.mark.parametrize("text, expected", [
    ("72", 72), ("1,20,000.50", Decimal("120000.50")), ("Rs. 500", 500), ("72/100", None), ("7 2", None), ("AB", None),
])
def test_parse_number(text, expected):
    assert tools.parse_number(text) == expected


def test_sum():
    good = check("sum", {"a": "21", "b": "24", "total": "45"})
    assert (good.result, good.confirms) == ("agrees", True)
    assert check("sum", {"a": "21", "b": "24", "total": "46"}).result == "disagrees"
    assert check("sum", {"a": "21", "b": None, "total": "46"}).result == "cannot_tell"


@pytest.mark.parametrize("parts_total, serious", [(("20", "20", "30"), True), (("20", "20", "41"), False)])
def test_failed_sum_is_serious_only_when_it_changes_the_result(parts_total, serious):
    assert check("sum", dict(zip(("a", "b", "total_marks"), parts_total))).serious is serious


def test_pass_mark_is_scaled_to_the_maximum():
    assert tools.passes(Decimal(18), Decimal(35), Decimal(50))
    assert not tools.passes(Decimal(18), Decimal(35), None)


def test_max_is_only_a_basic_check():
    good = check("max", {"a": "30", "b": "30"})
    assert (good.result, good.confirms) == ("agrees", False)
    assert check("max", {"a": "31", "b": "30"}).result == "disagrees"
    assert check("max", {"a": "-1", "b": "30"}).result == "disagrees"
    assert check("max", {"a": "x", "b": "30"}).result == "cannot_tell"


def test_date_checks():
    assert check("order", {"a": "1 May 2020", "b": "2 May 2020"}, DATES).result == "agrees"
    assert check("order", {"a": "3 May 2020", "b": "2 May 2020"}, DATES).result == "disagrees"
    assert check("order", {"a": "soon", "b": "2 May 2020"}, DATES).result == "cannot_tell"
    assert check("valid_date", {"a": "30 February 2020"}, DATES).result == "disagrees"
    impossible = check("age", {"a": "12 May 2015", "b": "30 June 2021"}, DATES)
    assert impossible.result == "disagrees" and impossible.serious and "age of 6" in impossible.detail
    possible = check("age", {"a": "12 May 2000", "b": "30 June 2021"}, DATES)
    assert (possible.result, possible.confirms) == ("agrees", False)
    assert check("age", {"a": "12 May 2022", "b": "30 June 2021"}, DATES).result == "disagrees"


def test_same_detail():
    names = {"a": "name", "b": "name"}
    assert check("same", {"a": "Mr. Rahul Sharma", "b": "rahul sharma"}, names).confirms
    similar = check("same", {"a": "Rahul Sharma", "b": "Rahul Sharna"}, names)
    assert similar.result == "disagrees" and "similar" in similar.detail
    assert check("same", {"a": "22 May 2020", "b": "22/05/2020"}, DATES).result == "agrees"
    assert check("same", {"a": "12 May 2020", "b": None}, DATES).result == "cannot_tell"


def test_one_place_read_twice_does_not_confirm():
    a = make_field("a", "72", place=1)
    b = make_field("b", "72", place=1)
    assert tools.check_relation(Relation("same", ("a", "b")), {"a": a, "b": b}).result == "cannot_tell"
    a, b = (make_field(k, "72", quote="Total 72", box=None) for k in "ab")
    assert tools.check_relation(Relation("same", ("a", "b")), {"a": a, "b": b}).result == "cannot_tell"


def test_proof_needs_the_whole_value():
    assert tools.find_proof(make_field("a", "24")).result == "agrees"
    assert tools.find_proof(make_field("a", "2", quote="Total 24")).result == "cannot_tell"
    assert tools.find_proof(make_field("a", "24", quote=None)).result == "cannot_tell"


@pytest.mark.parametrize("kind, a, b, expected", [
    # names: all parts must match, and only leading titles are dropped
    ("name", "Dr. Anil Rao", "anil RAO", True), ("name", "Prof. Dr. Meena Iyer", "Meena Iyer", True),
    ("name", "Rekha Miss", "Rekha", None), ("name", "Suresh Babu Naidu", "Suresh Naidu", None),
    ("name", "Shri Devi", "Devi", None), ("name", "MS Dhoni", "Dhoni", None),
    ("name", "Mr. Kiran Rao", "Mrs. Kiran Rao", None), ("name", "Neha Pillai", "Neha Pillay", False),
    # joined marks change a name; the way Unicode stores them does not
    ("name", "मीरा", "मेरा", False), ("name", "రవి", "రావు", False), ("name", "कविता राव", "कविता राव", True),
    ("name", "ज\u093cैनब", "\u095bैनब", True), ("name", "Jose\u0301 Rao", "Jos\u00e9 Rao", True),
    # numbers
    ("number", "₹1,20,000/-", "120000", True), ("number", "Rs 45.50", "45.5", True), ("number", "७२", "72", True),
    ("number", "3,50", "350", None), ("number", "0,350", "350", None), ("number", "61#", "61", None),
    ("number", "6?", "61", None), ("number", "61#", "94", False), ("number", "sixty one", "61", None),
    ("number", "Absent", "61", False), ("number", "9" * 21, "9" * 20 + "8", None),
    # dates
    ("date", "1st of June, 2024.", "1 June 2024", True), ("date", "07/09/2024", "9 July 2024", None),
    ("date", "07/09/2024", "07/09/2024", None), ("date", "07/09/2024", "1 June 2024", False),
    ("date", "08/08/2024", "8 August 2024", True), ("date", "21-09-24", "21 September 2024", None),
    ("date", "sometime in 2024", "1 June 2024", None),
    # other text
    ("id", "KA-77 01", "KA 7701", None), ("id", "KA-7701", "KA-7702", False), ("text", "Pune.", "pune", True),
])
def test_same_value_says_when_it_is_uncertain(kind, a, b, expected):
    assert tools.same_value(kind, a, b) is expected and tools.same_value(kind, b, a) is expected


@pytest.mark.parametrize("text, expected", [
    ("12,34,567", 1234567), ("1,234,567", 1234567), ("99,999", 99999), ("1,00", None), ("123,45,678", None),
    ("1,2345", None), ("1,23,45", None), ("12,345,67", None), ("72²", None),
])
def test_only_real_digit_grouping_is_a_number(text, expected):
    assert tools.parse_number(text) == expected


@pytest.mark.parametrize("quote, value, expected", [
    ("Paid 3,45,000", "45,000", False), ("Mark 61.5", "61", False), ("Change: -61", "61", False),
    ("सुनीता", "सुनीत", False), ("Fee Rs. 45,000/- only", "45,000", True), ("Marks 61.", "61", True),
    ("Marks 61/80", "61", True), ("610 and 61", "61", True), ("अंक ६१", "61", True),
])
def test_proof_matches_whole_values(quote, value, expected):
    assert tools.contains(quote, value) is expected


def test_unclear_dates_matter_only_when_they_change_the_result():
    assert check("age", {"a": "04/05/2015", "b": "30 June 2021"}, DATES).result == "disagrees"
    assert check("order", {"a": "04/05/2024", "b": "1 June 2024"}, DATES).result == "agrees"
    assert check("order", {"a": "04/05/2024", "b": "20 April 2024"}, DATES).result == "cannot_tell"
    assert check("valid_date", {"a": "04/05/2024"}, DATES).result == "cannot_tell"


A, B, C = (0.1, 0.1, 0.3, 0.2), (0.1, 0.3, 0.3, 0.4), (0.1, 0.5, 0.3, 0.6)


@pytest.mark.parametrize("values, boxes, result", [
    (("40", "21", "61"), (A, B, C), "agrees"),
    (("40", "21", "61"), (A, B, None), "cannot_tell"),                   # an unknown place proves nothing
    (("40", "21", "61"), (A, B, (0.1, 0.36, 0.3, 0.46)), "cannot_tell"),  # mostly the same place
    (("0", "61", "61"), (A, B, C), "cannot_tell"),                       # one real part
    (("61", "5", "-5", "61"), (A, B, C, (0.1, 0.7, 0.3, 0.8)), "cannot_tell"),  # the total is a part
    (("61", "5", "61"), (A, B, A), "cannot_tell"),                       # one number listed twice
    (("40", "21", "66"), (A, B, None), "disagrees"),                     # a wrong total is still shown
])
def test_sum_needs_separate_real_parts(values, boxes, result):
    keys = [*map(str, range(len(values) - 1)), "total"]
    items = {k: make_field(k, v, box=b) for k, v, b in zip(keys, values, boxes)}
    found = tools.check_relation(Relation("sum", tuple(items)), items)
    assert found.result == result and found.confirms is (result == "agrees")


@pytest.mark.parametrize("labels, value, confirmed", [
    (("Total marks", "Total marks in words"), "61", True), (("Physics marks", "Attendance"), "61", False),
    (("Address on top", "Sender"), "14 Hill Road", True),
])
def test_a_short_value_needs_labels_that_fit(labels, value, confirmed):
    a, b = (Field(str(i), label, value, "text", value, box) for i, (label, box) in enumerate(zip(labels, (A, B))))
    assert tools.check_relation(Relation("same", ("0", "1")), {"0": a, "1": b}).confirms is confirmed


@pytest.mark.parametrize("a, b, expected", [
    # may be the same person
    ("K. Pillai", "Kiran Pillai", None), ("Pillai K", "Kiran Pillai", None), ("SR Pillai", "Sunil Raj Pillai", None),
    ("Mohd. Salim", "Mohammed Salim", None), ("Md Salim Khan", "Muhammad Salim", None), ("PillaiKiran", "Kiran Pillai", None),
    ("KiranPillai R", "Kiran Pillai", None), ("Mr. Pillai", "Kiran Pillai", None), ("किरण पिल्लै", "Kiran Pillai", None),
    # clearly different
    ("K. Pillai", "Ravi Pillai", False), ("K. Pillai", "Kiran Iyer", False), ("Mohd. Salim", "Mohammed Karim", False),
    ("Mr. Pillai", "Kiran Iyer", False), ("Kiran Pillai", "Kiran Pillay", False), ("किरण", "करुणा", False),
    ("K? Pillai", "K? Pillai", None),
])
def test_short_joined_and_translated_names_are_uncertain(a, b, expected):
    assert tools.same_value("name", a, b) is expected and tools.same_value("name", b, a) is expected


@pytest.mark.parametrize("text", [None, "", "—", "* * *", "?", "(illegible)", "Kiran [unreadable]", "not legible",
                                  "cannot be read", "N/A", "null", "xxxx", "[blank]", "अपठनीय"])
@pytest.mark.parametrize("kind", ["text", "name", "number", "date", "id"])
def test_a_placeholder_is_never_a_match(kind, text):
    assert tools.unreadable(text) and tools.same_value(kind, text, text) is None and not tools.reads_same(kind, text, text)


@pytest.mark.parametrize("text", ["0", "AB", "B+", "Nil", "Anand", "Blank Street", "72*"])
def test_real_values_are_not_placeholders(text):
    assert not tools.unreadable(text)


def labelled_sum(*rows):
    items = {str(i): Field(str(i), label, value, "number", value, (0.1, i / 10, 0.3, i / 10 + 0.05))
             for i, (label, value) in enumerate(rows)}
    relation = Relation("sum", tuple(items))
    return tools.check_relation(relation, items) if tools.suits(relation, items, [relation]) else None


@pytest.mark.parametrize("rows, result, says", [
    # deductions
    ((("Subtotal", "5,000"), ("Less: coupon", "350"), ("GST", "465"), ("Total", "5,115")), "agrees", "5,000 - 350 + 465 = 5,115"),
    ((("Subtotal", "5,000"), ("Discount", "-350"), ("Total", "4,650")), "agrees", "4,650"),
    ((("Subtotal", "5,000"), ("Discount", "350"), ("Total", "4,560")), "disagrees", "5,000 - 350 = 4650"),
    ((("Subtotal", "400"), ("Discount", "50"), ("Total", "450")), "cannot_tell", "taken off"),  # 500 read as 400
    ((("Price after discount", "900"), ("Delivery", "60"), ("Total", "960")), "agrees", "900 + 60"),
    ((("Provident fund", "900"), ("TDS", "60"), ("Total deductions", "960")), "agrees", "900 + 60"),
    ((("Rice", "400"), ("Oil", "50"), ("Total", "350")), "disagrees", ""),                     # no label says so
    # rounding
    ((("Subtotal", "310"), ("GST", "55.80"), ("Total", "366")), "cannot_tell", "rounded"),
    ((("Subtotal", "310"), ("GST", "55.80"), ("Total", "367")), "disagrees", ""),
    ((("Subtotal", "310"), ("GST", "55.80"), ("Total", "366.00")), "disagrees", ""),           # printed to the paisa
    ((("Maths", "31"), ("Science", "44"), ("Total", "76")), "disagrees", ""),
    # which field is the total
    ((("Shirts", "310"), ("Shoes", "44"), ("Balance to pay", "354")), "agrees", ""),
    ((("Shirts", "310"), ("Shoes", "44"), ("Balance to pay", "345")), "cannot_tell", "not certain"),
    ((("Maths", "31"), ("Science", "44"), ("Total (out of 200)", "75")), "agrees", ""),
    ((("Maths", "31"), ("Science", "44"), ("Total (out of 200)", "57")), "disagrees", ""),
    ((("Maths", "31"), ("Science", "44"), ("Roll number", "75")), None, ""),
    ((("Maths", "31"), ("Page", "44"), ("Net marks", "75")), None, ""),
    ((("Maths", "31"), ("Science", "44"), ("Out of", "75")), None, ""),
])
def test_sum_labels(rows, result, says):
    found = labelled_sum(*rows)
    assert (found and found.result) == result and (not found or says in found.detail)
    assert not found or found.confirms is (result == "agrees")


@pytest.mark.parametrize("wrong", range(4))
def test_no_single_wrong_digit_is_confirmed_in_a_discounted_bill(wrong):
    rows = [("Subtotal", "500"), ("Discount", "50"), ("GST", "81.50"), ("Net amount", "531.50")]
    label, value = rows[wrong]
    for place, old in enumerate(value):
        for new in "0123456789" if old.isdigit() else "":
            changed = rows[:wrong] + [(label, value[:place] + new + value[place + 1:])] + rows[wrong + 1:]
            assert labelled_sum(*changed).confirms is (new == old)


def same(kind, left, right, boxes=(A, B)):
    fields = {str(i): Field(str(i), label, value, kind, value, box)
              for i, ((label, value), box) in enumerate(zip((left, right), boxes))}
    return tools.check_relation(Relation("same", ("0", "1")), fields)


@pytest.mark.parametrize("kind, left, right, result", [
    ("date", ("Date", "07/09/2026"), ("Letter date", "07/09/2026"), "agrees"),   # the same text, whatever the order
    ("date", ("Date", "07/09/2026"), ("Letter date", "09/07/2026"), "cannot_tell"),
    ("date", ("Date", "07/09/2026"), ("Letter date", "08/09/2026"), "disagrees"),
    ("date", ("Date", "31/02/2026"), ("Letter date", "31/02/2026"), "cannot_tell"),
    ("date", ("Date", "7 May 2026"), ("Due Date", "7 May 2026"), "cannot_tell"),
    ("date", ("Date", "7 May 2026"), ("Due Date", "9 May 2026"), "cannot_tell"),
    ("date", ("Due date", "7 May 2026"), ("Last date for payment", "9 May 2026"), "disagrees"),
    ("number", ("Total", "84"), ("Total tax", "84"), "cannot_tell"),
    ("number", ("CGST", "1,240.50"), ("SGST", "1,240.50"), "cannot_tell"),
    ("number", ("Total", "84"), ("Grand total", "84"), "agrees"),
    ("name", ("Name", "Kiran Iyer"), ("Father's name", "Ravi Iyer"), "cannot_tell"),
    ("text", ("Subject", "गणित"), ("Paper", "Mathematics"), "cannot_tell"),
])
def test_related_details(kind, left, right, result):
    assert same(kind, left, right).result == result


@pytest.mark.parametrize("second, result", [
    ((0.1, 0.19, 0.3, 0.29), "cannot_tell"),   # barely overlapping
    ((0.1, 0.205, 0.3, 0.3), "cannot_tell"),   # almost touching
    ((0.1, 0.23, 0.3, 0.33), "agrees"),        # the next line
])
def test_equal_values_need_clearly_separate_boxes(second, result):
    assert same("number", ("Rent", "15,000"), ("Monthly rent", "15,000"), (A, second)).result == result


def test_touching_table_cells_with_different_values_are_separate():
    boxes = [(0.1, i / 10, 0.3, (i + 1) / 10) for i in range(3)]
    items = {k: make_field(k, v, box=b) for k, v, b in zip(("a", "b", "total"), ("40", "21", "61"), boxes)}
    assert tools.check_relation(Relation("sum", tuple(items)), items).confirms


@pytest.mark.parametrize("quote, value, kind, expected", [
    ("Total 1 500", "500", "number", False), ("Rs. 12 500", "500", "number", False), ("(500)", "500", "number", False),
    ("Total Rs 500", "500", "number", True), ("Total 600 500", "500", "number", True), ("Naan x4 160", "160", "number", True),
    ("Section B 35 24", "24", "number", True), ("Five hundred (Rs. 500)", "500", "number", True),
    ("Kiran Iyer (14)", "14", "id", True),
])
def test_proof_of_an_amount(quote, value, kind, expected):
    assert (tools.find_proof(Field("a", "a", value, kind, quote)).result == "agrees") is expected
