import io
import random
from decimal import Decimal

import openpyxl
import pytest

from conftest import make_field
from kasauti.records import RecordsError, compare_records, load_records

ROWS = ["14,Asha Verma,28", "13,Imran Sheikh,47", "12,Neha Pillai,81", "141,Asha Vermaa,72"]


def table(rows, header="roll_number,name,marks"):
    return load_records("\n".join([header, *rows]).encode())


def compare(records, roll="14", name="Asha Verma", marks="72"):
    fields = {"roll_number": make_field("roll_number", roll, "id"), "name": make_field("name", name, "name"),
              "total_marks": make_field("total_marks", marks)}
    return compare_records(fields, records, Decimal(35), Decimal(100))[0]


def test_row_order_does_not_matter():
    for seed in range(10):
        rows = ROWS[:]
        random.Random(seed).shuffle(rows)
        checks = compare(table(rows))
        assert checks["name"].result == "agrees"
        assert checks["total_marks"].conflict["right"] == "28" and checks["total_marks"].serious


def test_matching_marks_confirm():
    assert compare(table(["014,ASHA VERMA,72.0"]))["total_marks"].confirms


def test_small_difference_is_not_serious():
    check = compare(table(["14,Asha Verma,71"]))["total_marks"]
    assert check.result == "disagrees" and not check.serious


@pytest.mark.parametrize("rows", [["13,Asha Verma,72"], ["14,Asha Verma,72", "14,Asha Verma,72"]])
def test_missing_or_repeated_roll_number_is_never_guessed(rows):
    checks = compare(table(rows))
    assert checks["roll_number"].result == "disagrees"
    assert checks["total_marks"].result == checks["name"].result == "cannot_tell"


def test_unread_roll_number():
    assert {c.result for c in compare(table(ROWS), roll=None).values()} == {"cannot_tell"}


def test_different_student_is_not_compared():
    checks = compare(table(["14,Karan Mehta,72"]))
    assert checks["name"].result == checks["roll_number"].result == "disagrees"
    assert checks["total_marks"].result == "cannot_tell"


def test_repeated_name_does_not_confirm_the_roll_number():
    checks = compare(table(["14,Asha Verma,72", "15,Asha Verma,50"]))
    assert not checks["roll_number"].confirms and checks["name"].confirms


@pytest.mark.parametrize("typed", ["AB", ""])
def test_typed_mark_that_is_not_a_number(typed):
    check = compare(table([f"14,Asha Verma,{typed}"]))["total_marks"]
    assert check.result == "disagrees" and check.serious


def test_xlsx():
    book = openpyxl.Workbook()
    for row in (["Marks", "Roll Number", "Name", None], [28, 14, "Asha Verma", None]):
        book.active.append(row)
    buffer = io.BytesIO()
    book.save(buffer)
    records = load_records(buffer.getvalue())
    assert compare(records)["total_marks"].conflict["right"] == "28"


@pytest.mark.parametrize("data", [
    b"", b"roll_number,name,marks\n", b"roll,name,marks\n1,A,2", b"name,name,roll_number,marks\nA,B,1,2",
    b"roll_number,name,marks\n14,Asha", b"roll_number,name,marks\n14,Asha,72,1", b"\xff\xfe\x00\x01",
    b'roll_number,name,marks\n14,"Asha,72', b"PK\x03\x04broken",
])
def test_malformed_files(data):
    with pytest.raises(RecordsError):
        load_records(data)


@pytest.mark.parametrize("on_paper, typed", [("Rohan Das", "Mohan Das"), ("Rohan Das", "Rohan"), ("Rohan Das", ""),
                                             ("रोहन दास", "रोहिन दास")])
@pytest.mark.parametrize("mark", ["72", "40"])
def test_nothing_is_confirmed_unless_the_name_matches(on_paper, typed, mark):
    fields = {"roll_number": make_field("roll_number", "7", "id"), "name": make_field("name", on_paper, "name"),
              "total_marks": make_field("total_marks", "72")}
    checks, record = compare_records(fields, table([f"7,{typed},{mark}", "8,Rohan Dass,72"]), Decimal(35), None)
    assert record is None and checks["total_marks"].result == "cannot_tell"
    assert not any(c.confirms for c in checks.values())


@pytest.mark.parametrize("name, rows", [(None, ["14,Asha Verma,{}"]), ("Asha Verma", ["14,Asha Verma,{}", "15,Asha Verma,3"])])
def test_unsure_student_never_confirms_but_a_difference_is_shown(name, rows):
    same, different = (compare(table([r.format(m) for r in rows]), name=name)["total_marks"] for m in ("72", "28"))
    assert same.result == "cannot_tell" and not same.confirms
    assert different.conflict["right"] == "28"


@pytest.mark.parametrize("paper, typed, result", [
    ("Absent", "64", "disagrees"), ("61#", "94", "disagrees"), ("61/80", "61", "cannot_tell"),
    ("sixty one", "61", "cannot_tell"), ("61", "61#", "disagrees"), ("AB", "Absent", "agrees"), ("61/-", "61", "agrees"),
])
def test_unclear_marks(paper, typed, result):
    assert compare(table([f"14,Asha Verma,{typed}"]), marks=paper)["total_marks"].result == result


@pytest.mark.parametrize("real_row", ["Das Rohan", "RohanDas", "DasRohan", "Rohan Das K", "R. Das", "R Das K", "रोहन दास", "", "N/A"])
def test_roll_number_is_unsure_when_another_row_may_be_the_same_student(real_row):
    """The paper is roll 31, misread as 13."""
    fields = {"roll_number": make_field("roll_number", "13", "id"), "name": make_field("name", "Rohan Das", "name"),
              "total_marks": make_field("total_marks", "66")}
    for mark in ("66", "18"):
        checks, record = compare_records(fields, table([f"31,{real_row},66", f"13,Rohan Das,{mark}"]), Decimal(35), None)
        assert record is None and not checks["roll_number"].confirms and not checks["total_marks"].confirms


def test_clearly_different_names_do_not_weaken_a_match():
    checks = compare(table(["14,Asha Verma,72", "15,Usha Verma,50", "16,Asha Nair,51", "17,U. Verma,52"]))
    assert all(checks[k].confirms for k in ("name", "roll_number", "total_marks"))


@pytest.mark.parametrize("typed", ["A. Verma", "आशा वर्मा"])
def test_uncertain_name_is_neither_a_match_nor_a_problem(typed):
    assert {c.result for c in compare(table([f"14,{typed},72"])).values()} == {"cannot_tell"}
