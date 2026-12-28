"""Independent tester's cases. A failing test here shows a real problem; do not weaken it to pass."""
import json

import pytest
from fastapi.testclient import TestClient

from conftest import make_field, make_reading, png, FakeReader
from kasauti import tools
from kasauti.app import create_app
from kasauti.investigator import investigate
from kasauti.models import Field, Reading, Relation
from kasauti.readers import LiveReader, ReaderError
from kasauti.records import Record
from kasauti.standin import StandInReader


def run(document, fields, relations=(), records=None, close_ups=None):
    reading = Reading("T", "", tuple(fields), tuple(Relation(t, tuple(k)) for t, *k in relations))
    result = investigate(document, FakeReader(reading, close_ups), records=records)
    return {f["label"]: f for f in result["findings"]}


def sheet(name, roll, total):
    return [make_field("name", name, "name", 0), make_field("roll_number", roll, "id", 1),
            make_field("total_marks", total, "number", 2)]


# --- wrong accepts ---

@pytest.mark.parametrize("paper, typed", [("Anita Kumari", "Anita"), ("सुनीता", "सानिता")])
def test_different_names_are_not_confirmed(document, paper, typed):
    found = run(document, sheet(paper, "5", "60"), records=[Record("5", typed, "60")])
    assert found["name"]["status"] != "accept"


def test_marks_of_a_differently_named_student_do_not_confirm(document):
    records = [Record("12", "Sumit Kumar", "72"), Record("21", "Amit Kumar", "27")]
    found = run(document, sheet("Amit Kumar", "12", "72"), records=records)
    assert found["total_marks"]["status"] != "accept"


def test_no_typed_file_overwrite_for_a_differently_named_student(document):
    fields = sheet("Amit Kumar", "12", "72") + [make_field("a", "40", place=3), make_field("b", "32", place=4)]
    records = [Record("12", "Sumit Kumar", "55"), Record("21", "Amit Kumar", "72")]
    found = run(document, fields, [("sum", "a", "b", "total_marks")], records)
    assert found["total_marks"]["suggestion"] is None


def test_one_printed_number_listed_twice_does_not_confirm_itself(document):
    box = (0.1, 0.5, 0.3, 0.55)
    fields = [make_field("zero", "0", place=1)] + [
        Field(k, k, "9,500", "number", "Total 9,500", box) for k in ("amount", "total")]
    found = run(document, fields, [("sum", "zero", "amount", "total")])
    assert found["total"]["status"] != "accept"


def test_decimal_comma_is_not_read_as_a_larger_number(document):
    found = run(document, sheet("Asha Verma", "14", "7,25"), records=[Record("14", "Asha Verma", "725")])
    assert found["total_marks"]["status"] != "accept"


def test_part_of_a_longer_number_is_not_proof():
    assert tools.find_proof(make_field("a", "20,000", quote="Total 1,20,000")).result != "agrees"


# --- missed mismatches and unsafe suggestions ---

@pytest.mark.parametrize("paper", ["AB", "72*", "72/100"])
def test_paper_mark_that_differs_from_typed_file_is_shown(document, paper):
    found = run(document, sheet("Asha Verma", "14", paper), records=[Record("14", "Asha Verma", "28")])
    assert found["total_marks"]["conflict"] is not None


def test_typed_match_close_up_is_not_suggested_above_the_maximum(document):
    fields = sheet("Asha Verma", "14", "72") + [make_field("m", "100", place=5)]
    found = run(document, fields, [("max", "total_marks", "m")], [Record("14", "Asha Verma", "172")],
                {"total_marks": "172"})
    assert found["total_marks"]["suggestion"] is None


def test_no_repair_while_another_candidate_could_not_be_read(document):
    reading = make_reading({"a": "26", "b": "29", "c": "27", "total_marks": "77"},
                           [("sum", "a", "b", "c", "total_marks")])
    reader = FakeReader(reading, {"a": ReaderError("down"), "b": "24"})
    assert all(f["suggestion"] is None for f in investigate(document, reader)["findings"])


# --- clean documents ---

@pytest.mark.parametrize("kind, first, second", [
    ("number", "Rs. 500/-", "500"), ("date", "03/04/25", "3 April 2025"),
    ("date", "12 May 2015.", "12 May 2015"), ("date", "3rd of April 2025", "3 April 2025"),
])
def test_same_detail_written_two_ways_is_not_called_a_mismatch(document, kind, first, second):
    fields = [make_field("x", first, kind, 1), make_field("y", second, kind, 2)]
    found = run(document, fields, [("same", "x", "y")])
    assert all(f["conflict"] is None for f in found.values())


# --- bad model replies must be a clear reader error, not an internal crash ---

@pytest.mark.parametrize("body", [
    json.dumps({"choices": [{"message": {"content": '{"fields":[{"key":"a","value":"1","box":[0,0,1,1'
                                          + "0" * 400 + ']}]}'}}]}),
    json.dumps({"choices": [{"message": {"content": '{"fields":[{"key":"a","value":"\\ud800"}]}'}}]}),
    "[" * 200_000,
], ids=["huge-box-number", "lone-surrogate", "deeply-nested-response"])
def test_hostile_reply_is_not_an_internal_error(monkeypatch, body):
    import httpx
    monkeypatch.setattr(httpx, "post", lambda url, **_: httpx.Response(200, text=body,
                                                                      request=httpx.Request("POST", url)))
    client = TestClient(create_app(LiveReader("http://patram.invalid/v1", "m")), raise_server_exceptions=False)
    response = client.post("/api/investigate", files={"file": ("a.png", png())})
    assert response.status_code in (200, 502)


# --- guards that currently hold ---

@pytest.mark.parametrize("question", [None, "What is the total?"])
def test_standin_never_answers_an_edited_sample(question):
    from kasauti.models import Document
    from kasauti.samples import SAMPLES
    data = SAMPLES["marks_clear"].image.read_bytes() + b"\x00"
    result = investigate(Document.from_bytes("3_marks_clear.png", data), StandInReader(), question)
    assert result["counts"] == {"accept": 0, "review": 0, "abstain": 1}
