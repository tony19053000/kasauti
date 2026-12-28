"""The count of misread values (evaluation/new_final/audit/). Small made-up pages, then the saved list itself."""
import json
import sys
from pathlib import Path

import pytest

FOLDER = Path(__file__).resolve().parents[1] / "evaluation" / "new_final"
sys.path.insert(0, str(FOLDER))
from audit import count  # noqa: E402

PAGE = {"id": "new-1", "split": "final", "layout": 1, "page_text": ["Name:", "Asha Verna", "Total:", "100", "Paid", "Rs. 100 of 400", "Sum 14"],
        "values": [{"id": "name", "text": "Asha Verna"}, {"id": "total", "text": "100", "also": ["100/400"]}]}


def reading(key, value, quote, scored="right", truth=None, status="review", page="new-1"):
    return {"page": page, "key": key, "label": key, "value": value, "quote": quote, "status": status, "scored": scored, "truth": truth,
            "typed_file": False, "status_without_file": status, "replies_missing_without_file": 0}


def decision(key, read, says, verdict, **more):
    return {"page": "new-1", "key": key, "label": key, "read": read, "page_says": says, "verdict": verdict, "reason": "Looked at the page."} | more


GOOD = reading("Total", "100", "Total: 100", truth="total", status="accept")
WRONG_NAME = reading("Name", "Asha Verma", "Name: Asha Verma", "wrong", "name")  # Patram repaired the spelling


def kinds(readings, decisions=()):
    return [r["kind"] for r in count.judge(readings, {"new-1": PAGE}, list(decisions))]


def test_form_is_even_but_no_digit_or_letter_is():
    assert count.even("  Total:  100. ") == count.even("total 100")
    assert len({count.even(t) for t in ("1.00", "100", "10", "1,00", "I00")}) == 5


def test_a_repaired_spelling_is_a_misreading_and_an_exact_line_is_right():
    line = reading("Paid", "Rs. 100 of 400", "Paid Rs. 100 of 400", "unmatched")
    assert kinds([GOOD, WRONG_NAME, line], [decision("Name", "Asha Verma", "Asha Verna", "misread")]) == ["matched", "misread", "not_in_list"]


def test_a_digit_that_only_stands_elsewhere_on_the_page_is_not_settled_by_a_program():
    """The page says 14, Patram read 4 or 100. Both stand somewhere, so a person has to look."""
    for value in ("4", "100"):
        with pytest.raises(count.Stop, match="needs a decision"):
            kinds([reading("Value without a label 1", value, value, "unmatched")])


@pytest.mark.parametrize("readings, decisions, reason", [
    ([WRONG_NAME], [], "needs a decision"),
    ([GOOD], [decision("Total", "100", "100", "right")], "not needed"),
    ([GOOD], [decision("Gone", "7", "14", "misread")], "did not give"),
    ([WRONG_NAME], [decision("Name", "Asha Varma", "Asha Verna", "misread")], "another value"),
    ([WRONG_NAME], [decision("Name", "Asha Verma", "Asha Verna", "misread", reason=" ")], "not complete"),
    ([WRONG_NAME], [decision("Name", "Asha Verma", "Asha Verna", "right")], "does not fit"),
    ([WRONG_NAME], [decision("Name", "Asha Verma", "Asha Verni", "misread")], "does not say"),
    ([WRONG_NAME], [decision("Name", "Asha Verma", "Asha Verna", "misread")] * 2, "same value"),
    ([GOOD | {"page": "new-2"}], [], "not the pages"),
])
def test_it_stops_when_the_list_does_not_fit(readings, decisions, reason):
    with pytest.raises(count.Stop, match=reason):
        kinds(readings, decisions)


SHEET = {"id": "hand-1", "split": "handwriting", "layout": "handwriting layout B", "page_text": ["Item 1 2 Sum", "Out of 25 25 50", "Scored 14 4 18"],
         "values": [{"id": i, "text": t} for i, t in (("max1", "25"), ("part1", "14"), ("max2", "25"), ("part2", "4"), ("total_max", "50"), ("total", "18"))]}


def test_the_place_in_a_table_finds_a_lost_digit_and_swapped_marks():
    def places(*values):
        rows = [reading(str(n), v, v, "unmatched", page="hand-1") for n, v in enumerate(values)]
        return [id for _, id in count.settle(rows, SHEET)]
    row = ["1", "2", "Sum", "25", "25", "50"]
    assert places(*row, "14", "4", "18")[-3:] == ["part1", "part2", "total"]
    assert places("1", "25", "14", "2", "25", "4", "50", "18") == ["heading", "max1", "part1", "heading", "max2", "part2", "total_max", "total"]
    assert places(*row, "4", "4", "18").count(None) == 1  # 14 read as 4: one of the two is not proved
    assert None in places(*row, "4", "14", "18")


def test_a_misread_value_that_is_accepted_is_counted_for_kasauti_too():
    truths = {"new-1": PAGE, "hand-1": SHEET}
    sheet = [reading(str(n), v, v, "unmatched", page="hand-1") for n, v in enumerate(["1", "25", "14", "2", "25", "4", "50", "18"])]
    result = count.count([GOOD, WRONG_NAME | {"status": "accept"}, *sheet], truths, [decision("Name", "Asha Verma", "Asha Verna", "misread")])
    every = result["sets"]["all"]
    assert [(every[m]["misread"], every[m]["of"]) for m in ("patram_alone", "kasauti")] == [(1, 10), (1, 2)]
    assert result["misreadings"][0]["kasauti"] == "accept"
    assert result["written_by_hand"]["read_right"] == 3 and result["written_by_hand"]["not_returned"] == 0


def test_without_the_typed_file_an_accepted_misreading_and_missing_replies_are_not_hidden():
    helped = {"typed_file": True, "replies_missing_without_file": 2}
    name = WRONG_NAME | helped | {"status_without_file": "accept"}
    result = count.count([GOOD | helped | {"status_without_file": "review"}, name], {"new-1": PAGE}, [decision("Name", "Asha Verma", "Asha Verna", "misread")])
    without = result["without_typed_file"]
    assert result["sets"]["all"]["kasauti"]["misread"] == 0 and (without["sets"]["all"]["misread"], without["sets"]["all"]["of"]) == (1, 1)
    assert (without["replies_missing"], without["no_longer_accepted"], without["pages_with_a_file"]["all"]) == (2, 1, 1)  # missing replies are counted once for a page
    assert without["accepted_only_without"] == [{"page": "new-1", "label": "Name", "read": "Asha Verma", "kind": "misread", "settled_by": "by hand"}]
    assert result["misreadings"][0]["kasauti_without_typed_file"] == "accept"


def test_none_still_leaves_a_bound_that_counts_pages():
    assert count.highest_share(0, 131) == round(1 - 0.025 ** (1 / 131), 4)
    assert 0.14 < count.highest_share(2, 40) < 0.18


def test_the_saved_list_and_table_belong_to_the_saved_counts():
    result = json.loads(count.RESULT.read_text(encoding="utf-8"))
    assert count.TABLE.read_text(encoding="utf-8") == count.table(result)
    misread = [d for d in json.loads(count.DECISIONS.read_text(encoding="utf-8"))["decisions"] if d["verdict"] == "misread"]
    assert len(misread) == len(result["misreadings"]) == result["sets"]["all"]["patram_alone"]["misread"] == 25
