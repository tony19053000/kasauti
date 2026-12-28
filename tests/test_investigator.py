import pytest

from conftest import FakeReader, make_reading
from kasauti.investigator import investigate
from kasauti.models import Answer
from kasauti.readers import ReaderError
from kasauti.records import Record

SUM = [("sum", "a", "b", "c", "total_marks")]


def run(document, values, relations=SUM, close_ups=None, kinds=None, **kw):
    reader = FakeReader(make_reading(values, relations, kinds), close_ups, kw.pop("answer", None))
    result = investigate(document, reader, **kw)
    return {f["label"]: f for f in result["findings"]}, reader


def marks(a, b, c, total):
    return {"a": a, "b": b, "c": c, "total_marks": total}


def suggestions(findings):
    return {k: f["suggestion"] for k, f in findings.items() if f["suggestion"]}


def test_correct_sum_is_accepted_only_after_every_number_was_read_alone(document):
    findings, reader = run(document, marks("21", "24", "27", "72"))
    assert {f["status"] for f in findings.values()} == {"accept"} and len(reader.requests) == 4


@pytest.mark.parametrize("alone", [None, "27", "<illegible_partial>21</illegible_partial>", ReaderError("down")])
def test_a_sum_does_not_confirm_if_one_number_was_not_read_alone(document, alone):
    findings, _ = run(document, marks("21", "24", "27", "72"), close_ups={"a": alone})
    assert {f["status"] for f in findings.values()} == {"review"}
    assert all("not independently checked" in findings[k]["reason"] for k in ("b", "c", "total_marks"))
    assert not any(s["confirms"] for f in findings.values() for s in f["steps"])


def test_a_second_mention_confirms_only_if_both_were_read_alone(document):
    values, same = {"day": "1 May 2024", "day_again": "1 May 2024"}, [("same", "day", "day_again")]
    kinds = dict.fromkeys(values, "date")
    assert run(document, values, same, kinds=kinds)[0]["day"]["status"] == "accept"
    assert run(document, values, same, {"day_again": None}, kinds)[0]["day"]["status"] == "review"


@pytest.mark.parametrize("values, wrong, right", [
    (marks("21", "29", "27", "72"), "b", "24"), (marks("21", "24", "27", "12"), "total_marks", "72"),
])
def test_single_misread_gets_a_repair_for_review(document, values, wrong, right):
    findings, _ = run(document, values, close_ups={wrong: right})
    assert suggestions(findings) == {wrong: {"target": wrong, "from": values[wrong], "to": right}}
    assert {f["status"] for f in findings.values()} == {"review"}
    assert findings[wrong]["answer"] == values[wrong]  # the reading is not changed silently


def test_two_candidates_fitting_gives_no_repair(document):
    findings, _ = run(document, marks("26", "29", "27", "77"), close_ups={"a": "21", "b": "24"})
    assert suggestions(findings) == {}
    assert "More than one" in findings["a"]["reason"]


def test_no_fit_gives_no_repair(document):
    findings, _ = run(document, marks("21", "29", "27", "72"), close_ups={"b": "25"})
    assert suggestions(findings) == {} and {f["status"] for f in findings.values()} == {"review"}


def test_paper_that_contradicts_itself(document):
    findings, _ = run(document, marks("21", "24", "27", "75"))
    assert suggestions(findings) == {}
    assert "paper appears to contradict itself" in findings["total_marks"]["reason"]


def test_errors_that_do_not_cancel_exactly_are_not_repaired(document):
    findings, _ = run(document, marks("27", "29", "27", "72"), close_ups={"a": "21", "b": "24"})
    assert suggestions(findings) == {} and {f["status"] for f in findings.values()} == {"review"}


def test_cancelling_errors_are_seen_when_the_numbers_are_read_alone(document):
    """The page says 21 + 24, read as 24 + 21."""
    findings, _ = run(document, marks("24", "21", "27", "72"), close_ups={"a": "21", "b": "24"})
    assert {f["status"] for f in findings.values()} == {"review"}


def test_known_limit_the_same_two_errors_in_both_readings_are_accepted(document):
    """The page says 21 + 24, and Patram reads 24 + 21 on the page and in both close-ups. Written down, not hidden."""
    findings, _ = run(document, marks("24", "21", "27", "72"))
    assert findings["a"]["status"] == "accept"


def test_repair_must_not_break_another_check(document):
    relations = SUM + [("max", "b", "max_b")]
    values = marks("21", "20", "27", "72") | {"max_b": "22"}
    findings, _ = run(document, values, relations, {"b": "24"})
    assert suggestions(findings) == {}


def test_step_limit_stops_repairs(document):
    findings, reader = run(document, marks("21", "29", "27", "72"), close_ups={"b": "24"}, max_close_ups=2)
    assert len(reader.requests) == 2 and suggestions(findings) == {}
    assert "limit" in findings["a"]["reason"]


def test_failed_close_up_is_safe(document):
    findings, _ = run(document, marks("21", "29", "27", "72"), close_ups={"b": ReaderError("down")})
    assert suggestions(findings) == {} and findings["b"]["status"] == "review"


def test_close_ups_are_blind(document):
    _, reader = run(document, marks("21", "29", "27", "72"))
    assert len(reader.requests) == 4
    assert all(len(box) == 4 and kind == "number" for box, kind in reader.requests)


def test_unreadable_field_abstains_and_total_is_not_accepted(document):
    findings, _ = run(document, marks("21", None, "27", "72"))
    assert findings["b"]["status"] == "abstain" and findings["total_marks"]["status"] == "review"


def test_typed_file_is_blamed_only_when_the_paper_is_confirmed(document):
    kinds = {"roll_number": "id", "name": "name"}
    records = [Record("14", "Asha Verma", "28")]
    good = marks("21", "24", "27", "72") | {"roll_number": "14", "name": "Asha Verma"}
    findings, _ = run(document, good, records=records, kinds=kinds)
    assert findings["total_marks"]["suggestion"] == {"target": "Typed file", "from": "28", "to": "72"}
    findings, _ = run(document, good, relations=[], records=records, kinds=kinds)
    assert suggestions(findings) == {} and findings["total_marks"]["status"] == "review"
    for name in (None, "Usha Verma", "Asha"):  # the row may belong to another student
        findings, _ = run(document, good | {"name": name}, records=records, kinds=kinds)
        assert suggestions(findings) == {}


def test_question_with_no_matching_field_is_not_accepted(document):
    question = "Who signed?"
    findings, _ = run(document, marks("21", "24", "27", "72"), question=question,
                      answer=Answer("R. Rao", quote="Signed R. Rao"))
    assert list(findings) == [question] and findings[question]["status"] == "review"


def test_answer_that_differs_from_the_reading_goes_to_review(document):
    findings, _ = run(document, marks("21", "24", "27", "72"), question="Total?", answer=Answer("70", "total_marks"))
    assert findings["total_marks"]["status"] == "review"
    findings, _ = run(document, marks("21", "24", "27", "72"), question="Total?")
    assert findings["Total?"]["status"] == "abstain"


SHEET_KINDS = {"roll_number": "id", "name": "name"}


def test_clean_mark_sheet_with_typed_file_is_accepted(document):
    values = marks("18", "19", "24", "61") | {"roll_number": "7", "name": "Dr. Rohan Das"}
    records = [Record("8", "Mohan Das", "40"), Record("7", "Rohan Das", "61")]
    findings, _ = run(document, values, records=records, kinds=SHEET_KINDS)
    assert {f["status"] for f in findings.values()} == {"accept"}


def test_roll_number_alone_does_not_confirm_the_total(document):
    values = {"roll_number": "7", "name": None, "total_marks": "61"}
    findings, _ = run(document, values, [], records=[Record("7", "Rohan Das", "61")], kinds=SHEET_KINDS)
    total = findings["total_marks"]
    assert total["status"] == "review" and "not independently checked" in total["reason"]


@pytest.mark.parametrize("other", [None, "2?", "20"])
def test_repair_needs_every_other_value_read_again_and_unchanged(document, other):
    findings, _ = run(document, marks("21", "29", "27", "72"), close_ups={"b": "24", "a": other})
    assert suggestions(findings) == {} and "did not settle" in findings["b"]["reason"]


@pytest.mark.parametrize("limit, expected", [("50", False), ("80", True)])
def test_value_matching_the_typed_file_must_respect_the_maximum(document, limit, expected):
    values = {"roll_number": "7", "name": "Rohan Das", "total_marks": "16", "out_of": limit}
    findings, _ = run(document, values, [("max", "total_marks", "out_of")], {"total_marks": "61"},
                      SHEET_KINDS, records=[Record("7", "Rohan Das", "61")])
    assert bool(findings["total_marks"]["suggestion"]) is expected


@pytest.mark.parametrize("values, relation, kinds", [
    ({"a": "18", "b": "19", "remarks": "37"}, ("sum", "a", "b", "remarks"), {}),            # not a total
    ({"a": "18", "page_no": "19", "total": "37"}, ("sum", "a", "page_no", "total"), {}),    # a page number
    ({"a": "18", "b": "19", "max_total": "37"}, ("sum", "a", "b", "max_total"), {}),        # marks against a maximum
    ({"a": "18", "b": "19", "total": "37"}, ("sum", "a", "b", "total"), {"b": "id"}),       # not a quantity
    ({"total": "37", "max_total": "37"}, ("same", "total", "max_total"), {}),               # a mark and its maximum
    ({"serial_no": "37", "total": "37"}, ("same", "serial_no", "total"), {}),
])
@pytest.mark.parametrize("wrong", [False, True])
def test_unsuitable_relation_is_ignored(document, values, relation, kinds, wrong):
    values = values | ({relation[1]: "11"} if wrong else {})
    findings, reader = run(document, values, [relation], kinds=kinds)
    assert len(findings) == len(values) and reader.requests == []  # nothing could confirm them, so no call is spent
    for finding in findings.values():
        assert finding["status"] == "review" and finding["conflict"] is None


def test_two_parts_of_a_sum_are_not_one_detail(document):
    findings, _ = run(document, marks("21", "24", "27", "72"), SUM + [("same", "a", "b")])
    assert len(findings) == 4 and {f["status"] for f in findings.values()} == {"accept"}


def test_uncertain_mentions_stay_separate(document):
    """A check on one of them must not confirm the other."""
    findings, _ = run(document, {"signed": "04/05/2024", "dated": "5 April 2024", "date_again": "5 April 2024"},
                      [("same", "signed", "dated"), ("same", "dated", "date_again")],
                      kinds=dict.fromkeys(("signed", "dated", "date_again"), "date"))
    assert findings["signed"]["status"] == "review" and findings["signed"]["conflict"] is None
    assert findings["dated"]["status"] == "accept"


@pytest.mark.parametrize("note", ["illegible", "[not readable]", "....", "N/A"])
def test_placeholder_abstains_and_a_placeholder_close_up_settles_nothing(document, note):
    findings, _ = run(document, {"venue": note, "place": note}, [("same", "venue", "place")],
                      kinds={"venue": "text", "place": "text"})
    assert {(f["status"], f["answer"]) for f in findings.values()} == {("abstain", None)}
    findings, _ = run(document, marks("21", "29", "27", "72"), close_ups={"b": "24", "a": note})
    assert suggestions(findings) == {}
    findings, _ = run(document, marks("21", "24", "27", "72"), question="Venue?", answer=Answer(note))
    assert findings["Venue?"]["status"] == "abstain"


def test_a_sum_that_does_not_fit_is_mentioned_in_the_steps(document):
    findings, _ = run(document, {"a": "18", "b": "19", "page_no": "37"}, [("sum", "a", "b", "page_no")])
    assert all(any("not tested" in s["detail"] for s in f["steps"]) for f in findings.values())


@pytest.mark.parametrize("read, kind, reply, status", [
    ("Rohan Das", "name", "Rohan", "review"), ("Rohan Das", "name", "R. Das", "review"),
    ("Rohan Das", "name", "Mr. Rohan Das", "accept"), ("12 May 2015", "date", "2015", "accept"),
    ("12 May 2015", "date", "2016", "review"), ("Hall 2, Pune", "text", "Hall 2", "review"),
])
def test_answer_and_reading_are_compared(document, read, kind, reply, status):
    findings, _ = run(document, {"x": read, "x_again": read}, [("same", "x", "x_again")],
                      kinds={"x": kind, "x_again": kind}, question="Which?", answer=Answer(reply, "x"))
    (finding,) = findings.values()
    assert finding["status"] == status
    assert status == "accept" or (reply in finding["reason"] and read in finding["reason"])


# --- what to do, and which findings belong together ---

SHEET = {"roll_number": "14", "name": "Asha Verma"}


@pytest.mark.parametrize("values, relation, kind, action", [
    (marks("21", "24", "27", "75"), ("sum", "a", "b", "c", "total_marks"), "number",
     "Check total_marks and its parts on the paper, because the parts add up to 72, not 75."),
    ({"mark": "41", "full": "35"}, ("max", "mark", "full"), "number",
     "Check mark and full on the paper, because 41 is more than 35."),
    ({"mark": "-4", "full": "35"}, ("max", "mark", "full"), "number", "Check mark on the paper, because -4 is below zero."),
    ({"day": "31 June 2021"}, None, "date", "Check day on the paper, because 31 June 2021 is not a real date."),
    ({"start": "5 June 2021", "end": "1 June 2021"}, ("order", "start", "end"), "date",
     "Check start and end, because 5 June 2021 should not come after 1 June 2021."),
    ({"born": "5 June 2021", "done": "1 June 2020"}, ("age", "born", "done"), "date",
     "Check born and done, because 1 June 2020 is before 5 June 2021."),
    ({"born": "12 May 2015", "done": "30 June 2021"}, ("age", "born", "done"), "date",
     "Check born and done, because together they give an age of 6 at graduation."),
    ({"to": "Asha Verma", "dear": "Asha Varma"}, ("same", "to", "dear"), "name",
     "Find out which name is right: Asha Verma or Asha Varma."),
    ({"fee": "500", "fee_again": "550"}, ("same", "fee", "fee_again"), "number",
     "Find out which number is right: 500 or 550."),
    ({"hall": "Hall 2", "hall_again": "Hall 3"}, ("same", "hall", "hall_again"), "text",
     "Find out which one is right: Hall 2 or Hall 3."),
])
def test_every_problem_on_the_paper_says_what_to_check(document, values, relation, kind, action):
    findings, _ = run(document, values, [relation] if relation else [], kinds=dict.fromkeys(values, kind))
    assert {f["action"] for f in findings.values()} == {action}
    assert {f["cause"] for f in findings.values()} == {"problem_1"} and suggestions(findings) == {}


@pytest.mark.parametrize("record, label, action", [
    (Record("15", "Asha Verma", "72"), "roll_number",
     "Check the roll number on the paper and in your typed file, because 14 is not in the file."),
    (Record("14", "Usha Verma", "72"), "name", "Find out who roll number 14 belongs to: Asha Verma or Usha Verma."),
    (Record("14", "", "72"), "name", "Check your typed file, because roll number 14 has no name there."),
    (Record("14", "Asha Verma", "28"), "total_marks", "Check on the paper whether total_marks is 72 or 28."),
    (Record("14", "Asha Verma", ""), "total_marks", "Check your typed file, because roll number 14 has no mark there."),
])
def test_every_difference_with_the_typed_file_says_what_to_do(document, record, label, action):
    findings, _ = run(document, SHEET | {"total_marks": "72"}, [], records=[record], kinds=SHEET_KINDS)
    assert findings[label]["action"] == action and findings[label]["outcome"] == "problem"
    assert {s["source"] for s in findings[label]["steps"] if s["tool"] == "compare"} == {"typed_file"}


def test_a_roll_number_listed_twice_says_what_to_do(document):
    findings, _ = run(document, SHEET, [], records=[Record("14", "Asha Verma", "72")] * 2, kinds=SHEET_KINDS)
    assert findings["roll_number"]["action"] == "Check your typed file, because it lists roll number 14 more than once."


@pytest.mark.parametrize("typed, fits", [("72", True), ("28", False)])
def test_a_corrected_total_is_compared_with_the_typed_file_again(document, typed, fits):
    findings, _ = run(document, marks("21", "24", "27", "12") | SHEET, close_ups={"total_marks": "72"}, kinds=SHEET_KINDS,
                      records=[Record("14", "Asha Verma", typed)])
    total = findings["total_marks"]
    assert total["suggestion"]["to"] == "72" and total["status"] == "review"
    assert not any(s["confirms"] for s in total["steps"])
    assert (total["conflict"] is None) is fits and (typed in total["reason"])
    assert ("Then check your typed file, which says 28." in total["action"]) is not fits
    assert findings["a"]["cause"] == total["cause"]


def test_a_total_misread_and_settled_by_the_typed_file(document):
    findings, _ = run(document, SHEET | {"total_marks": "16"}, [], {"total_marks": "61"}, SHEET_KINDS,
                      records=[Record("14", "Asha Verma", "61")])
    total = findings["total_marks"]
    assert total["reason"] == "The first reading was 16. A closer look shows 61, which matches the typed file."
    assert total["action"] == "Confirm on the paper that total_marks is 61, not 16." and total["conflict"] is None


def test_separate_problems_have_separate_causes(document):
    values = marks("21", "24", "27", "75") | {"to": "Asha Verma", "dear": "Asha Varma", "place": "Pune"}
    findings, _ = run(document, values, SUM + [("same", "to", "dear")],
                      kinds={"to": "name", "dear": "name", "place": "text"})
    assert len({findings[k]["cause"] for k in ("a", "b", "c", "total_marks")}) == 1
    assert findings["to"]["cause"] not in (None, findings["a"]["cause"])
    place = findings["place"]
    assert (place["outcome"], place["cause"], place["action"]) == ("unchecked", None, None)


def test_findings_name_the_fields_they_cover(document):
    findings, _ = run(document, {"to": "Asha Verma", "dear": "Asha Varma", "place": None}, [("same", "to", "dear")],
                      kinds={"to": "name", "dear": "name", "place": "text"})
    assert findings["to"]["field_keys"] == ["to", "dear"] and findings["place"]["field_keys"] == ["place"]
    assert findings["place"]["outcome"] == "unreadable"


def test_answer_that_differs_says_what_to_check(document):
    findings, _ = run(document, marks("21", "24", "27", "72"), question="Total?", answer=Answer("70", "total_marks"))
    assert findings["total_marks"]["action"] == "Check on the page whether the answer is 70 or 72."


def test_long_values_are_shortened_in_the_action(document):
    findings, _ = run(document, {"x": "a" * 400, "y": "b" * 400}, [("same", "x", "y")], kinds={"x": "text", "y": "text"})
    assert len(findings["x"]["action"]) < 220 and findings["x"]["answer"] == "a" * 400
