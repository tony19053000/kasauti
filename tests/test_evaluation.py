"""Tests for evaluation/: the made-up documents, the matcher, the arithmetic and the refusal without real replies."""
import copy
import json
import random
import re
import zipfile
from datetime import date
from decimal import Decimal

import pytest
from PIL import Image, ImageDraw, ImageFilter, ImageStat

from evaluation import build_set, calls, consistency, dataset, fingerprint, handwriting, methods, run, simulate
from evaluation.documents import make
from evaluation.matcher import as_date, as_number, pair_up, same_meaning
from evaluation.methods import Item, Outcome
from evaluation.page import LayoutError, Page, Value
from evaluation.recordings import REVISION, Call, MissingReply, RecordedReader, RecordingError, Recordings, pixel_hash
from evaluation.run_calls import run_batch
from evaluation.scoring import DocumentScore, interval, score_document, summarise
from kasauti import tools
from kasauti.models import Document
from kasauti.readers import READ_PROMPT, READ_TOKENS, ReaderError

from conftest import png


@pytest.fixture(scope="session")
def documents():
    return {split: dataset.load(split) for split in ("dev", "final")}


def every(documents):
    return [truth for split in documents.values() for truth, _ in split]


# --- the set ---

def test_a_fresh_build_gives_the_same_files():
    assert build_set.changed("dev", build_set.build("dev")) == []
    recipe = build_set.plan("final")[7]
    (a, truth_a, typed_a), (b, truth_b, typed_b) = build_set.build_one(recipe), build_set.build_one(recipe)
    assert (a.tobytes(), truth_a, typed_a) == (b.tobytes(), truth_b, typed_b)


def test_a_changed_file_is_noticed(tmp_path, monkeypatch):
    built = build_set.build("dev")[:2]
    monkeypatch.setattr(build_set, "DATA", tmp_path)
    build_set.write("dev", built)
    assert build_set.changed("dev", built) == []
    path = tmp_path / "dev" / built[1][1]["file"]
    image = Image.open(path).convert("RGB")
    image.putpixel((5, 5), (1, 2, 3))
    image.save(path)
    assert build_set.changed("dev", built) == [f"dev/{built[1][1]['file']}"]


def test_the_final_split_is_frozen(tmp_path, monkeypatch):
    assert build_set.frozen_problems() == []
    frozen = json.loads(build_set.FROZEN.read_text())
    frozen["files"]["truth.json"] = "0" * 64
    changed = tmp_path / "FROZEN.json"
    changed.write_text(json.dumps(frozen))
    monkeypatch.setattr(build_set, "FROZEN", changed)
    assert build_set.frozen_problems() == ["truth.json"]


def test_a_frozen_split_is_not_rebuilt(monkeypatch, capsys):
    monkeypatch.setattr(build_set, "build", lambda split: [])
    monkeypatch.setattr(build_set, "changed", lambda split, built: ["final/truth.json"] if split == "final" else [])
    monkeypatch.setattr(build_set, "write", lambda *a: pytest.fail("wrote a frozen split"))
    assert build_set.main([]) == 1
    assert "STOP" in capsys.readouterr().out


def test_composition(documents):
    for split, size, notes in (("dev", 24, 2), ("final", 96, 8)):
        truths = [t for t, _ in documents[split]]
        assert len(truths) == size and sum(bool(t["problems"]) for t in truths) == size // 2
        assert sum(bool(t["instruction_to_ai"]) for t in truths) == notes
        looks = [t["condition"]["name"] for t in truths]
        assert {looks.count(x) for x in set(looks)} == {size // 6}
    everything = every(documents)
    assert len({t["pixels"] for t in everything}) == 120
    assert all(t["fictional"] and t["handwriting"] == "none" for t in everything)
    # Some mistakes cannot be found by anyone who only has the page.
    assert sum(p["where"] == "none" for t in everything for p in t["problems"]) >= 3
    # About a quarter of the planted mistakes have no matching check in Kasauti, in both splits.
    for loaded in documents.values():
        problems = [p for t, _ in loaded for p in t["problems"]]
        assert 0.2 <= sum(p["matching_check"] is None for p in problems) / len(problems) <= 0.3
        assert all(p["where"] in dataset.PLACES for p in problems)
    assert not any(t["layout"] == build_set.HELD_OUT[t["type"]] for t, _ in documents["dev"])


def test_the_generator_does_not_use_the_engine():
    folder = build_set.ROOT / "evaluation"
    for name in ("wording.py", "documents.py", "page.py", "conditions.py", "matcher.py", "scoring.py", "consistency.py"):
        assert not re.search(r"^\s*(from|import) kasauti", (folder / name).read_text(), flags=re.M), name


def test_every_value_is_printed_where_the_truth_says(documents):
    for split, loaded in documents.items():
        for truth, item in loaded:
            page = " ".join(truth["page_text"])
            image = item.document.image.convert("L")
            for v in truth["values"]:
                assert v["text"] in page, (truth["id"], v)
                l, t, r, b = v["box"]
                assert 0 <= l < r <= 1 and 0 <= t < b <= 1
                spot = image.crop((int(l * image.width), int(t * image.height), int(r * image.width) + 1, int(b * image.height) + 1))
                assert ImageStat.Stat(spot).stddev[0] > 8, f"nothing is printed at {truth['id']} {v['id']}"


def _broken_links(truth) -> list[set]:
    """Works out again, from the truth texts alone, which rules the page breaks."""
    values = {v["id"]: v for v in truth["values"]}

    def number(i):
        found = as_number(values[i]["text"])
        assert found is not None, values[i]
        return found

    def day(i):
        return tuple(map(int, values[i]["meaning"].split("-")))

    def real(i):
        try:
            return bool(date(*day(i)))
        except ValueError:
            return False

    broken = [{i} for i, v in values.items() if v["kind"] == "date" and not real(i)]
    for link in truth["links"]:
        ids = link["values"]
        if link["type"] == "sum":
            ok = sum(number(i) for i in ids[:-1]) == number(ids[-1])
        elif link["type"] == "max":
            ok = number(ids[0]) <= number(ids[1])
        elif link["type"] == "same":
            a, b = (values[i] for i in ids)
            ok = same_meaning(a["kind"], a["text"], b["text"], a.get("meaning")) == "right"
            if not ok and a["kind"] == "name" and len(b["text"].split()) == 2:  # Dear Ms. Naidu
                ok = b["text"].startswith("M") and a["text"].split()[-1] == b["text"].split()[-1]
        elif not (real(ids[0]) and real(ids[1])):
            continue
        else:
            ok = day(ids[0]) <= day(ids[1])
            if link["type"] == "age":
                ok = ok and day(ids[1])[0] - day(ids[0])[0] >= 15
        if not ok:
            broken.append(set(ids))
    for i in range(1, 9):
        if f"quantity{i}" in values and number(f"quantity{i}") * number(f"rate{i}") != number(f"amount{i}"):
            broken.append({f"quantity{i}", f"rate{i}", f"amount{i}"})
    from evaluation.wording import in_words
    for figure, words in (("total", "total_words"), ("net", "net_words"), ("rent", "rent_words")):
        if words in values and in_words(int(number(figure))) != values[words]["text"].removeprefix("Rupees ").removesuffix(" only"):
            broken.append({figure, words})
    return broken


def test_planted_mistakes_are_really_there_and_nothing_else_is_wrong(documents):
    for truth in every(documents):
        on_page = [p for p in truth["problems"] if p["where"] == "page" and p["type"] not in ("tax_wrong", "wrong_weekday")]
        broken = _broken_links(truth)
        for p in on_page:
            assert any(b & set(p["values"]) for b in broken), (truth["id"], p)
        for b in broken:
            assert any(b & set(p["values"]) for p in on_page), (truth["id"], b, "is wrong but was not planted")


def test_the_independent_check_agrees_with_every_list_of_mistakes(documents):
    assert [w for truth in every(documents) for w in consistency.wrong_with(truth)] == []


def changed_truth(documents, type, wanted=()):
    """A copy of a page with (or without) a planted mistake, and its values by id."""
    truth = next(t for t in every(documents) if t["type"] == type and {p["type"] for p in t["problems"]} == set(wanted))
    truth = copy.deepcopy(truth)
    return truth, {v["id"]: v for v in truth["values"]}


def test_the_independent_check_finds_a_mistake_that_is_not_listed(documents):
    def found(truth):
        return " ".join(consistency.wrong_with(truth))

    # The two defects of the first set: an impossible day that is also out of order.
    truth, values = changed_truth(documents, "certificate")
    issued = values["issue_date"]["meaning"].split("-")
    values["graduation_date"] |= {"text": f"31/11/{issued[0]}", "meaning": f"{issued[0]}-11-31"}
    values["issue_date"] |= {"text": f"01/10/{issued[0]}", "meaning": f"{issued[0]}-10-01"}
    assert "impossible_date" in found(truth) and "reversed_dates" in found(truth)
    truth["problems"] = [{"type": "impossible_date", "where": "page", "values": ["graduation_date"], "matching_check": None}]
    assert "reversed_dates" in found(truth) and "impossible_date" not in found(truth)

    for type, id, text, kind in (("salary_slip", "name_again", "Someone Else", "names_differ"),
                                 ("salary_slip", "net", "1", "total_wrong"), ("bill", "total", "1", "total_wrong"),
                                 ("mark_sheet", "total", "1", "typed_mark_differs"), ("letter", "event_weekday", "Noday", "wrong_weekday"),
                                 ("letter", "fee_again", "1", "amounts_conflict")):
        truth, values = changed_truth(documents, type)
        values[id]["text"] = text
        assert kind in found(truth), (type, id)
    # A listed mistake that is not on the page is an error too.
    truth, _ = changed_truth(documents, "letter")
    truth["problems"] = [{"type": "names_differ", "where": "page", "values": ["recipient", "greeting_name"], "matching_check": None}]
    assert "names_differ is listed" in found(truth)


@pytest.mark.parametrize("text, number", [("Rupees Two Lakh Fifty Thousand Three Hundred Nine only", 250309), ("Four Hundred", 400),
                                          ("Ninety Nine", 99), ("Twelve Thousand Forty", 12040)])
def test_words_to_number(text, number):
    assert consistency.words_to_number(text) == number


def test_a_set_with_an_unlisted_mistake_is_not_written(monkeypatch, capsys):
    monkeypatch.setattr(build_set, "build", lambda split: [(None, {}, None)])
    monkeypatch.setattr(consistency, "wrong_with", lambda truth: ["x-1: total_wrong is not listed"])
    monkeypatch.setattr(build_set, "write", lambda *a: pytest.fail("wrote a wrong set"))
    assert build_set.main([]) == 1 and "x-1" in capsys.readouterr().out


def test_every_printed_label_names_exactly_its_own_value(documents):
    """A perfect copy of a page must be scored as right everywhere, or the matcher would invent mistakes."""
    for truth in every(documents):
        copied = [reading(v["label"], v["text"], f"k{i}") for i, v in enumerate(truth["values"])]
        for v, pair in zip(truth["values"], pair_up(copied, truth["values"], truth["page_text"]), strict=True):
            assert (pair.truth, pair.result) == (v["id"], "right"), (truth["id"], v["label"])


def test_the_typed_file_differs_only_where_planted(documents):
    seen = 0
    for split in documents.values():
        for truth, item in split:
            if truth["type"] != "mark_sheet":
                assert item.typed is None
                continue
            seen += 1
            row, values = truth["typed_file"]["row"], {v["id"]: v["text"] for v in truth["values"]}
            kinds = {p["type"] for p in truth["problems"] if p["where"] == "typed_file"}
            assert ",".join(row.values()) in item.typed.decode()
            assert row["roll_number"] == values["roll_number"] and row["out_of"] == values["total_max"]
            assert (row["marks"] != values["total"]) == ("typed_mark_differs" in kinds)
            assert (row["name"] != values["name"]) == ("typed_name_differs" in kinds)
    assert seen == 32


def test_the_page_refuses_unreadable_layouts():
    page = Page((300, 200), "lato")
    page.put(30, 30, "hello there")
    with pytest.raises(LayoutError, match="overlaps"):
        page.put(60, 35, "again")
    with pytest.raises(LayoutError, match="leaves the page"):
        page.put(250, 100, "too long for this page")
    with pytest.raises(LayoutError, match="has no"):
        Page((300, 200), "liberation-serif").put(30, 30, "₹500")
    with pytest.raises(LayoutError, match="does not fit"):
        page.put(30, 100, "a long text in a small cell", limit=30)


def test_a_paragraph_records_the_value_with_its_spaces():
    page = Page((600, 300), "lato")
    page.para(30, 30, 500, ["Pay ", Value("fee", "Fee", "Rs. 500", "number"), ", then come to the ", "chess camp", "."])
    assert page.text == ["Pay Rs. 500, then come to the chess camp."]
    assert [v.text for v, _ in page.values] == ["Rs. 500"]


def test_an_unplantable_mistake_is_an_error():
    with pytest.raises(AssertionError):
        make(random.Random(1), "letter", 1, ("total_wrong",))


# --- the matcher ---

@pytest.mark.parametrize("kind, printed, read, expected", [
    ("number", "72", "72", "right"), ("number", "72", "72.00", "right"), ("number", "₹1,24,500.00", "124500", "right"),
    ("number", "12,450/-", "Rs. 12,450", "right"), ("number", "72", "७२", "right"),
    ("number", "72", "27", "wrong"), ("number", "72", "172", "wrong"), ("number", "72", "7.2", "wrong"),
    ("number", "72", "-72", "wrong"), ("number", "1500.50", "1500.05", "wrong"), ("number", "72", "7 2", "wrong"),
    ("number", "72", "1 72", "wrong"), ("number", "72", "seventy two", "wrong"), ("number", "72", "72 / 80", "partial"),
    ("number", "1,750", "1,750 lakh", "wrong"), ("number", "1,750", "1,750, corrected to 1,570", "wrong"),
    ("number", "312", "312 units", "partial"), ("number", "1,750", "about 1,750", "wrong"),
    ("date", "1 May 2025", "1 May 2025, corrected to 2 May 2025", "wrong"), ("date", "31 May 2025", "1 May 2025 to 31 May 2025", "wrong"),
    ("date", "12/05/2015", "12 May 2015", "right"), ("date", "12th May, 2015", "2015-05-12", "right"),
    ("date", "05/03/24", "5 March 2024", "right"), ("date", "31 June 2024", "31/06/2024", "right"),
    ("date", "12/05/2015", "05/12/2015", "wrong"), ("date", "12 May 2015", "12 May 2016", "wrong"),
    ("date", "1 May 2025", "1 May 2025 to 31 May 2025", "partial"), ("date", "12 May 2015", "2015", "wrong"),
    ("name", "Ms. Asha Verma", "Asha Verma", "right"), ("name", "Asha Verma", "ASHA VERMA", "right"),
    ("name", "Rahul Sharma", "Rahul Sharna", "wrong"), ("name", "Rahul Sharma", "Rahul", "wrong"),
    ("name", "Rahul Sharma", "Sharma Rahul", "wrong"),
    ("id", "BK/1010", "BK / 1010", "right"), ("id", "NI-20418", "NI20418", "wrong"), ("id", "0231", "231", "wrong"),
    ("text", "22 Lake Road, Pune", "22 Lake Road Pune", "right"), ("text", "22 Lake Road, Pune", "22 Lake Road", "partial"),
    ("text", "22 Lake Road, Pune", "23 Lake Road", "wrong"), ("text", "Tea 1.5 kg", "Tea 15 kg", "wrong"),
])
def test_same_meaning(kind, printed, read, expected):
    assert same_meaning(kind, printed, read) == expected


def test_numbers_and_dates_that_are_not():
    assert as_number("7,2") is None and as_number("12-05") is None and as_number("1,24,500") == Decimal(124500)
    assert as_date("99") is None and as_date("5 Foo 2024") is None


def printed(id, label, text, kind="number", names=()):
    return {"id": id, "label": label, "text": text, "kind": kind, "names": list(names)}


def reading(label, value, key="k", quote=None, status="accept"):
    return {"key": key, "label": label, "value": value, "quote": quote, "status": status}


MARKS = [printed("a", "Physics, Scored", "72", names=["Physics"]), printed("a_max", "Physics, Out of", "80", names=["Physics maximum"]),
         printed("b", "Hindi, Scored", "27", names=["Hindi"]), printed("total", "Grand total", "99", names=["total marks"])]
PAGE = ["Physics 80 72", "Hindi 27", "Grand total 99"]


def pairs(*readings, truths=MARKS, page=PAGE):
    return [(p.truth, p.result) for p in pair_up(list(readings), truths, page)]


def test_the_label_decides_and_a_wrong_digit_stays_wrong():
    assert pairs(reading("Physics marks", "72"), reading("Physics max marks", "80")) == [("a", "right"), ("a_max", "right")]
    # 27 is printed on the page, but for another subject. That is a wrong row, not a match.
    assert pairs(reading("Physics", "27"), reading("Hindi", "72")) == [("a", "wrong"), ("b", "wrong")]
    assert pairs(reading("Total Marks", "98")) == [("total", "wrong")]


def test_the_quoted_line_helps_to_find_the_row():
    assert pairs(reading("Out of", "80", quote="Physics 80 72")) == [("a_max", "right")]


def test_nothing_is_matched_by_its_value_alone():
    assert pairs(reading("Something else", "72")) == [(None, "unmatched")]
    found = pair_up([reading("Something else", "72"), reading("Something else", "555")], MARKS, PAGE)
    assert [p.possible for p in found] == [True, False]
    truths = [printed("name", "Awarded to", "Asha Verma", "name")]
    assert pairs(reading("Person", "Asha Verma"), truths=truths, page=["Asha Verma"]) == [(None, "unmatched")]


def test_a_label_that_fits_several_values_is_ambiguous():
    # "Marks" could be Physics or Hindi. Whether or not the value is printed somewhere, it is never quietly right.
    found = pair_up([reading("Marks", "27"), reading("Marks", "28")], MARKS, PAGE)
    assert [(p.truth, p.result, p.possible) for p in found] == [(None, "ambiguous", True), (None, "ambiguous", False)]
    # The key or the quoted line can settle it.
    assert pairs(reading("Marks", "27", "hindi_marks")) == [("b", "right")]
    assert pairs(reading("Marks", "27", quote="Hindi 27")) == [("b", "right")]
    assert pairs(reading("Marks", "72", "hindi_marks")) == [("b", "wrong")]


def test_a_label_and_key_that_disagree_are_ambiguous():
    truths = [printed("born", "Date of birth", "1 May 2000", "date"), printed("issued", "Date of issue", "2 May 2022", "date")]
    assert pairs(reading("Birth", "1 May 2000", "issue"), truths=truths) == [(None, "ambiguous")]
    assert pairs(reading("Date of birth", "2 May 2022", "date_of_issue"), truths=truths) == [("born", "wrong")]  # an exact label decides


def test_two_readings_of_one_value():
    # The same thing twice: one is right, and the other cannot be placed.
    assert pairs(reading("Hindi", "27", "x"), reading("Hindi", "27", "y")) == [("b", "right"), (None, "ambiguous")]
    # Two different values for one detail: nobody can say which one was meant.
    assert pairs(reading("Hindi", "27", "x"), reading("Hindi", "21", "y")) == [(None, "ambiguous")] * 2


# --- the arithmetic, worked out by hand ---

def truth_of(values=MARKS, problems=(), page=PAGE, typed=None):
    return {"id": "t", "values": values, "problems": list(problems), "page_text": page, "typed_file": typed and {"row": typed}}


def test_counting_one_document():
    problem = {"type": "total_wrong", "where": "page", "values": ["a", "b", "total"]}
    outcome = Outcome(values=[reading("Physics", "72", "p"), reading("Hindi", "21", "h"), reading("Grand total", "99", "t", status="review"),
                              reading("Pass mark", "35", "m")],
                      alarms=[{"keys": ["t"], "about": "page"}, {"keys": ["p"], "about": "typed_file"}], calls=3, seconds=20.0)
    s = score_document(truth_of(problems=[problem]), outcome)
    assert (s.printed, s.read, s.right, s.wrong, s.unmatched, s.not_on_page, s.read_wrong) == (4, 4, 1, 1, 0, 1, 1)
    assert s.problems == [{"type": "total_wrong", "where": "page", "matching_check": None, "caught": True}]
    assert s.stray_alarms == 1  # nothing was wrong in the typed file
    assert [d["read"] for d in s.details] == ["21", "35"]
    assert (s.accepted, s.surely_wrong, s.unclear) == (3, 2, 0)
    assert s.found == 3 and s.missed == ["Physics, Out of"]


def test_accepted_values_that_cannot_be_placed_stay_in_the_headline():
    outcome = Outcome(values=[reading("Physics", "72", "a"), reading("Hindi", "27 / 80", "b"), reading("Marks", "27", "c"),
                              reading("Marks", "28", "d"), reading("Strange", "99", "e"), reading("Strange", "5", "f")])
    s = score_document(truth_of(), outcome)
    assert (s.right, s.wrong, s.partial, s.ambiguous_maybe, s.ambiguous_wrong, s.unmatched, s.not_on_page) == (1, 0, 1, 1, 1, 1, 1)
    total = summarise([s], intervals=False)
    assert (total["wrong_among_accepted"]["count"], total["wrong_among_accepted"]["of"]) == (5, 6)
    assert (total["wrong_among_accepted_best_case"]["count"], total["wrong_among_accepted_best_case"]["of"]) == (2, 6)
    assert {d["result"] for d in s.details} == {"partial", "ambiguous_maybe", "ambiguous_wrong", "unmatched", "not_on_page"}


def test_an_alarm_on_an_unplaced_value_is_judged_like_a_value_named_by_patram():
    problem = {"type": "total_wrong", "where": "page", "values": ["a", "b", "total"]}
    values = [reading("Marks", "72", "x"), reading("Marks", "55", "y")]
    for key, caught in (("x", True), ("y", False)):
        found = score_document(truth_of(problems=[problem]), Outcome(values=values, alarms=[{"keys": [key], "about": "page"}]))
        assert found.problems[0]["caught"] is caught


def test_an_alarm_must_point_at_the_right_place():
    typed = {"type": "typed_mark_differs", "where": "typed_file", "values": ["total"]}
    truth = truth_of(problems=[typed], typed={"marks": "90", "name": "X Y"})
    values = [reading("Grand total", "99", "t"), reading("Hindi", "27", "h")]

    def caught(*alarms):
        return score_document(truth, Outcome(values=values, alarms=list(alarms))).problems[0]["caught"]
    assert caught({"keys": ["t"], "about": "typed_file"})
    assert not caught({"keys": ["t"], "about": "page"})       # an alarm about the sum does not find a typing mistake
    assert not caught({"keys": ["h"], "about": "typed_file"})
    assert caught({"texts": ["90"], "about": "any"}) and caught({"texts": ["99"], "about": "any"})
    assert not caught({"texts": ["27"], "about": "any"}) and not caught({"texts": [], "about": "any"})


def test_suggestions_are_helpful_only_if_right():
    values = [reading("Physics", "12", "p", status="review")]

    def count(target, to, key="p"):
        s = score_document(truth_of(), Outcome(values=values, suggestions=[{"target": target, "from": "12", "to": to, "key": key}]))
        return s.helpful, s.harmful
    assert count("Physics", "72") == (1, 0)
    assert count("Physics", "77") == (0, 1)
    assert count("Typed file", "99") == (1, 0)
    assert count("Typed file", "90") == (0, 1)
    assert count("Nothing", "72", "missing") == (0, 1)  # cannot be judged, so it is not counted as help


def test_summary_of_three_documents():
    scores = [
        DocumentScore(10, right=8, wrong=2, read=10, calls=1, seconds=10, planted=True, alarm=True,
                      problems=[{"type": "a", "where": "page", "matching_check": "sum", "caught": True},
                                {"type": "b", "where": "none", "matching_check": None, "caught": False}], found=10),
        DocumentScore(10, right=5, unmatched=1, not_on_page=1, read=9, calls=3, seconds=20, alarm=True, read_wrong=1, found=6),
        DocumentScore(5, calls=1, failed=True, helpful=0),
    ]
    s = summarise(scores)
    assert (s["wrong_among_accepted"]["count"], s["wrong_among_accepted"]["of"], s["wrong_among_accepted"]["share"]) == (4, 17, 0.2353)
    assert (s["wrong_among_accepted_best_case"]["count"], s["wrong_among_accepted_best_case"]["of"]) == (3, 17)
    assert (s["printed_values_missed"]["count"], s["printed_values_missed"]["of"]) == (9, 25)
    assert (s["correct_documents_with_nothing_accepted"]["count"], s["correct_documents_with_nothing_accepted"]["of"]) == (1, 2)
    assert (s["problems_caught_without_matching_check"]["count"], s["problems_caught_without_matching_check"]["of"]) == (0, 1)
    assert s["problems_by_type"]["b"]["matching_check"] is None and s["problems_by_type"]["b"]["evidence"] == "none"
    assert (s["accepted_of_printed"]["count"], s["accepted_of_printed"]["of"], s["accepted_of_printed"]["share"]) == (15, 25, 0.6)
    assert (s["problems_caught"]["count"], s["problems_caught"]["of"]) == (1, 2)
    assert (s["problems_caught_with_evidence"]["count"], s["problems_caught_with_evidence"]["of"]) == (1, 1)
    assert (s["correct_documents_flagged"]["count"], s["correct_documents_flagged"]["of"]) == (1, 2)
    assert s["flagged_after_a_misreading"] == 1 and s["documents_without_an_answer"] == 1
    assert s["calls_per_document"] == 1.67 and s["seconds_per_document"] == 10.0


def test_the_interval_counts_documents_not_values():
    # No mistakes in 10 documents still leaves room for up to 1 - 0.025 ** (1/10) = 31%.
    assert interval([(0, 50)] * 10) == [0.0, 0.3085]
    assert interval([(5, 5)] * 10) == [0.6915, 1.0]
    assert interval([]) is None and interval([(0, 0)]) is None
    together = interval([(10, 10)] + [(0, 10)] * 19)   # all ten mistakes on one page
    spread = interval([(1, 10)] * 10 + [(0, 10)] * 10)  # the same ten mistakes over ten pages
    assert together[0] <= 0.05 <= together[1] and spread[0] <= 0.05 <= spread[1]
    assert together[1] - together[0] > spread[1] - spread[0]
    assert interval([(1, 10), (0, 10), (3, 9)]) == interval([(1, 10), (0, 10), (3, 9)])


# --- recordings ---

GOOD = "Physics | 50\nHindi | 27\nTotal | 99"
SPOTS = {"Physics": (0.15, 0.15), "Hindi": (0.15, 0.35), "Total": (0.15, 0.55)}


def point_reply(prompt):
    x, y = SPOTS[re.search(r"of: (\w+)\.", prompt)[1]]
    return f'<points coords="1 1 {x * 1000:.0f} {y * 1000:.0f}">here</points>'


def marked_page() -> Document:
    """A page with a different mark at each of the SPOTS, so that every close-up is a different picture."""
    document = Document.from_bytes("page", png((400, 300)))
    for i, (x, y) in enumerate(SPOTS.values()):
        document.image.paste((0, 0, 0), (int(x * 400), int(y * 300), int(x * 400) + 5 + i * 5, int(y * 300) + 5))
    return document


PAGE_IMAGE = marked_page().image


def record(reply=GOOD, image=PAGE_IMAGE, prompt=READ_PROMPT, **changes):
    return {"image": pixel_hash(image), "prompt": prompt, "reply": reply, "revision": REVISION, "versions": {"torch": "x"},
            "cut_off": False, "sample": 0, "max_new_tokens": READ_TOKENS, "temperature": 0, "seconds": 10.0, "input_tokens": 2040,
            "output_tokens": 100} | changes


@pytest.fixture
def item():
    return Item(marked_page(), None)


def test_a_recorded_reply_goes_through_the_real_parser(item):
    reader = RecordedReader(Recordings([record()]))
    assert [f.value for f in reader.read(item.document).fields] == ["50", "27", "99"]
    assert (reader.calls, reader.seconds) == (1, 10.0)
    with pytest.raises(ReaderError):
        RecordedReader(Recordings([record("no lines")])).read(item.document)
    cut = RecordedReader(Recordings([record(cut_off=True)])).read(item.document)
    assert cut.incomplete and [f.value for f in cut.fields] == ["50", "27"]  # the last line may be unfinished


def test_missing_and_stale_replies_are_errors(item):
    with pytest.raises(MissingReply, match="No recorded reply"):
        RecordedReader(Recordings()).read(item.document)
    with pytest.raises(MissingReply, match="out of date"):
        RecordedReader(Recordings([record(prompt="An older prompt")])).read(item.document)
    with pytest.raises(MissingReply, match="recorded again"):
        RecordedReader(Recordings([record(cut_off=True, max_new_tokens=100)])).read(item.document)
    with pytest.raises(MissingReply):
        RecordedReader(Recordings([record()]), sample=1, temperature=0.7).read(item.document)


def test_the_engine_cannot_hide_a_missing_close_up_spelling_or_point(item):
    # The engine turns a ReaderError in a close-up into "cannot tell". A missing recording must stop everything instead.
    with pytest.raises(MissingReply):  # the points
        methods.kasauti(item, RecordedReader(Recordings([record()])))
    whole = with_close_ups(item, "50", "27", "99")
    assert methods.kasauti(item, RecordedReader(whole)).calls == 7
    for lost in ("Point to", "This is a close-up"):
        records = list(whole._by_id.values())
        records.remove(next(r for r in records if lost in r["prompt"]))
        with pytest.raises(MissingReply):
            methods.kasauti(item, RecordedReader(Recordings(records)))
    with pytest.raises(MissingReply):
        RecordedReader(whole).spell(item.document, (0, 0, 1, 1))


@pytest.mark.parametrize("changes, message", [
    ({"revision": "another"}, "another model revision"), ({"seconds": None}, "seconds"), ({"reply": None}, "reply"),
    ({"versions": "2.0"}, "versions"),
])
def test_bad_records_are_refused(changes, message, tmp_path):
    (tmp_path / "a.jsonl").write_text(json.dumps(record() | changes) + "\n")
    with pytest.raises(RecordingError, match=message):
        Recordings.load(tmp_path)


def test_contradicting_or_mixed_records_are_refused():
    assert len(Recordings([record(), record()])) == 1
    with pytest.raises(RecordingError, match="two different replies"):
        Recordings([record(), record("{}")])
    with pytest.raises(RecordingError, match="mixed"):
        Recordings([record(), record(sample=1, revision="SIMULATED")])


def test_the_list_of_calls_becomes_empty_and_never_gives_away_an_answer(item, tmp_path):
    """The whole way: list, pack, run beside the GPU with a crash, load, list again."""
    truth = {"id": "t-1", "values": [], "problems": []}
    folder, recorded = tmp_path / "recordings", 0
    folder.mkdir()

    def ask(image, prompt, max_new_tokens, temperature, seed):
        nonlocal recorded
        recorded += 1
        if recorded == 2:
            raise RuntimeError("the session ended")
        if prompt == methods.direct_prompt(item):
            reply = '{"why": "", "problem": true, "values": ["99"]}'
        elif prompt == READ_PROMPT:
            reply = GOOD
        elif prompt.startswith("Point to"):
            reply = point_reply(prompt)
        else:
            assert not re.search(r"50|27|99|72", prompt)  # a close-up is blind
            reply = '{"value": "72"}'
        return {"reply": reply, "cut_off": False, "seconds": 5.0, "input_tokens": 1, "output_tokens": 1}

    purposes = []
    for round in range(1, 6):
        missing = calls.needed([(truth, item)], Recordings.load(folder))
        if not missing:
            break
        purposes.append([p for _, p, _ in missing])
        calls.pack(missing, tmp_path / "batch.zip")
        place = tmp_path / f"batch{round}"
        with zipfile.ZipFile(tmp_path / "batch.zip") as batch:
            batch.extractall(place)
        for _ in range(2):  # start again after the crash
            try:
                left = run_batch(place, folder / f"{round}.jsonl", ask, REVISION, {"torch": "x"})
            except RuntimeError:
                (folder / f"{round}.jsonl").open("a").write('{"call": "half a li')
        assert left == 0
    # Three rounds are the most a page can need. The other readings do not depend on anything, so they fit in the first.
    assert purposes == [["read", "direct", "repeat", "repeat"], ["point"] * 3, ["close_up"] * 3]
    outcome = methods.kasauti(item, RecordedReader(Recordings.load(folder)))
    assert outcome.calls == 7 and outcome.alarms[0]["about"] == "page"


def test_the_gpu_side_refuses_another_picture(tmp_path):
    call = Call(pixel_hash(PAGE_IMAGE), READ_PROMPT, 10, picture=PAGE_IMAGE)
    calls.pack([("t", "read", call)], tmp_path / "b.zip")
    zipfile.ZipFile(tmp_path / "b.zip").extractall(tmp_path / "b")
    Image.new("RGB", (400, 300), "black").save(tmp_path / "b" / "images" / f"{call.image}.png")
    with pytest.raises(ValueError, match="not the one"):
        run_batch(tmp_path / "b", tmp_path / "out.jsonl", lambda *a: {}, REVISION, {})


# --- the methods ---

def with_close_ups(item, *texts):
    """Recordings for GOOD in which the three close-ups give these texts."""
    records, texts = [record()], dict(zip(SPOTS, texts, strict=True))
    for _ in range(2):  # the points, then the close-ups around them
        wanted = []
        methods.kasauti(item, RecordedReader(Recordings(records), wanted=wanted))
        for c in wanted:
            name = min(SPOTS, key=lambda n: abs(SPOTS[n][1] - (c.box[1] + c.box[3]) / 2)) if c.box else None
            reply = json.dumps({"value": texts[name]}) if name else point_reply(c.prompt)
            records.append(record(reply, image=c.picture, prompt=c.prompt, max_new_tokens=c.max_new_tokens))
    return Recordings(records)


def test_kasauti_reports_its_repair_and_restores_every_switch(item):
    recordings = with_close_ups(item, "72", "27", "99")
    before = dict(tools.CHECKS), tools.find_proof
    whole = methods.kasauti(item, RecordedReader(recordings))
    assert [(s["key"], s["to"]) for s in whole.suggestions] == [("physics", "72")]
    assert {v["key"]: v["status"] for v in whole.values} == dict.fromkeys(["physics", "hindi", "total"], "review")
    assert whole.calls == 7 and whole.seconds == 70
    no_sums = methods.kasauti(item, RecordedReader(recordings), "sums")
    assert no_sums.alarms == [] and no_sums.suggestions == []
    no_close_ups = methods.kasauti(item, RecordedReader(recordings), "close_ups")
    assert no_close_ups.alarms and no_close_ups.suggestions == [] and no_close_ups.calls == 1
    for name in methods.SWITCHES:
        methods.kasauti(item, RecordedReader(recordings), name)
    assert before == (dict(tools.CHECKS), tools.find_proof)


def test_an_unusable_reading_is_counted_not_dropped(item):
    recordings = Recordings([record("sorry")])
    for outcome in (methods.kasauti(item, RecordedReader(recordings)), methods.patram_alone(item, RecordedReader(recordings))):
        assert outcome.failed and outcome.calls == 1 and outcome.values == []


def test_repeated_readings_accept_only_a_majority(item):
    def reply(a):
        return GOOD.replace("50", a)
    samples = [record(reply(a), sample=n, temperature=0.7 if n else 0) for n, a in enumerate(["50", "72", "72"])]
    outcome = methods.patram_repeated(item, Recordings(samples), 3)
    assert {v["key"]: v["status"] for v in outcome.values} == {"physics": "review", "hindi": "accept", "total": "accept"}
    assert outcome.calls == 3 and outcome.seconds == 30
    strict = methods.patram_repeated(item, Recordings(samples + [record("no JSON", sample=3, temperature=0.7)]), 3, all_agree=True)
    assert {v["key"]: v["status"] for v in strict.values} == {"physics": "review", "hindi": "accept", "total": "accept"}
    # An unusable reading agrees with nothing.
    strict = methods.patram_repeated(item, Recordings(samples + [record("no JSON", sample=3, temperature=0.7)]), 4, all_agree=True)
    assert {v["status"] for v in strict.values} == {"review"}
    alone = methods.patram_repeated(item, Recordings(samples), 1)
    assert {v["status"] for v in alone.values} == {"accept"}


def test_patram_asked_directly(item):
    def ask(reply, item=item):
        prompt = methods.direct_prompt(item)
        return methods.patram_asked_directly(item, RecordedReader(Recordings([record(reply, prompt=prompt, max_new_tokens=methods.DIRECT_TOKENS)])))
    assert ask('```json\n{"problem": true, "values": ["99"]}\n```').alarms == [{"texts": ["99"], "about": "any"}]
    assert ask('My working.\n{"checks": "21 + 24 = 45", "problem": true, "values": ["45"]}').alarms == [{"texts": ["45"], "about": "any"}]
    assert ask('{"problem": false, "values": []}').alarms == []
    for bad in ("No mistakes.", '{"problem": "no"}', "[]"):
        assert ask(bad).failed
    typed = Item(item.document, b"roll_number,name,marks,out_of\n14,Asha Verma,28,100\n", "14")
    assert "14,Asha Verma,28,100" in methods.direct_prompt(typed)  # it gets the same information as Kasauti
    for hint in ("total", "weekday", "age", "letter by letter", "in words", "every place", "maximum"):
        assert hint in methods.direct_prompt(item)


@pytest.mark.parametrize("mark, status", [("28", "accept"), ("128", "review"), ("AB", "review")])
def test_typed_file_only(item, mark, status):
    typed = Item(item.document, f"roll_number,name,marks,out_of\n14,Asha Verma,{mark},100\n15,X Y,200,100\n".encode(), "14")
    outcome = methods.typed_file_only(typed)
    assert {v["status"] for v in outcome.values} == {status} and bool(outcome.alarms) == (status == "review") and outcome.calls == 0
    assert methods.typed_file_only(item).values == []


# --- the command ---

@pytest.fixture
def folders(tmp_path, monkeypatch):
    for name in ("recordings", "results", "self_test"):
        (tmp_path / name).mkdir()
    monkeypatch.setattr(calls, "RECORDINGS", tmp_path / "recordings")
    monkeypatch.setattr(run, "RESULTS", tmp_path / "results")
    monkeypatch.setattr(run, "SELF_TEST", tmp_path / "self_test")
    monkeypatch.setattr(run, "ROOT", tmp_path)
    return tmp_path


@pytest.fixture
def few(documents, monkeypatch):
    """Four development documents, to keep the test quick."""
    few = [d for d in documents["dev"] if d[0]["id"] in ("dev-004", "dev-007", "dev-017", "dev-018")]
    monkeypatch.setattr(dataset, "load", lambda split: few)
    return few


@pytest.mark.parametrize("split", ["dev", "final"])
def test_no_numbers_without_real_recordings(split, folders, capsys):
    assert run.main(["--split", split]) == 2
    text = capsys.readouterr().out
    assert "NO RESULTS" in text and f"read: {24 if split == 'dev' else 96} calls" in text and not re.search(r"\d%", text)
    assert list((folders / "results").iterdir()) == []


def test_simulated_replies_are_never_accepted_as_recordings(few, folders, capsys):
    simulated = simulate.recordings_for(few)
    with (folders / "recordings" / "a.jsonl").open("w") as out:
        out.writelines(json.dumps(r) + "\n" for r in simulated._by_id.values())
    assert run.main(["--split", "dev"]) == 2
    text = capsys.readouterr().out
    assert "SIMULATED" in text and "%" not in text and list((folders / "results").iterdir()) == []


def test_the_self_test_is_marked_and_saved_apart(few, folders, capsys):
    assert run.main(["--self-test"]) == 0
    text = capsys.readouterr().out
    titles = [lines[0] for part in text.split("\n\n") if len(lines := part.strip().splitlines()) > 2 and lines[2].startswith("---")]
    assert len(titles) >= 6 and all(t.startswith("*** SIMULATED, NOT A RESULT ***") for t in titles)
    saved = [p for p in folders.rglob("*.json")]
    assert [p.name for p in saved] == ["SIMULATED_dev.json"] and saved[0].parent == folders / "self_test"
    assert json.loads(saved[0].read_text())["simulated"] is True


def test_real_recordings_give_the_same_file_every_time(few, folders, monkeypatch, capsys):
    """Uses invented replies with the real revision, only inside this test's temporary folder."""
    records = [r | {"revision": REVISION} for r in simulate.recordings_for(few)._by_id.values()]
    path = folders / "recordings" / "a.jsonl"
    path.write_text("".join(json.dumps(r) + "\n" for r in records))
    assert run.main(["--split", "dev"]) == 0
    first = (folders / "results" / "dev.json").read_bytes()
    assert run.main(["--split", "dev"]) == 0
    assert (folders / "results" / "dev.json").read_bytes() == first
    text = capsys.readouterr().out
    assert "SIMULATED" not in text
    line = next(x for x in text.splitlines() if x.startswith("Ordinary OCR + the same rules"))
    assert "%" in line and "missing" not in line  # OCR needs no Patram replies


def write_replies(path, records):
    path.write_text("".join(json.dumps(r | {"revision": REVISION}) + "\n" for r in records))


def test_one_missing_reply_blocks_only_the_methods_that_need_it(few, folders, capsys):
    """Invented replies again, only in this test's temporary folder."""
    records = list(simulate.recordings_for(few)._by_id.values())
    path, saved = folders / "recordings" / "a.jsonl", folders / "results" / "dev.json"

    def methods_after(records):
        write_replies(path, records)
        assert run.main(["--split", "dev"]) == 0
        return set(json.loads(saved.read_text())["methods"]), capsys.readouterr().out

    # Without the repeated readings the main methods are still reported, and the others are listed.
    found, text = methods_after([r for r in records if r["sample"] == 0])
    assert {"typed_file_only", "patram_alone", "patram_asked", "kasauti", "without_sums"} <= found
    assert not any(m.startswith("patram_repeated") for m in found)
    assert "NOT REPORTED" in text and "Patram repeated, all agree: " in text and "replies missing" in text
    # A question with an older prompt counts as missing.
    stale = [r | {"prompt": r["prompt"] + " "} if "Check this document" in r["prompt"] else r for r in records]
    found, text = methods_after(stale)
    assert "patram_asked" not in found and {"kasauti", "patram_alone", "patram_repeated_all"} <= found
    # One reading fewer: only the methods that do not use readings are left.
    first = next(r for r in records if r["prompt"] == READ_PROMPT and r["sample"] == 0)
    found, text = methods_after([r for r in records if r is not first])
    assert found == {"typed_file_only", "ocr_alone", "ocr", "patram_asked"} and "KASAUTI: 1 of 4 pages" in text


def test_a_method_without_an_ability_gets_no_number(few, folders, capsys):
    assert run.main(["--self-test"]) == 0
    found = json.loads((folders / "self_test" / "SIMULATED_dev.json").read_text())["methods"]
    for name in ("patram_alone", "patram_repeated", "patram_repeated_all"):
        assert found[name]["problems_caught"] is None and found[name]["correct_documents_flagged"] is None
        assert found[name]["wrong_among_accepted"] is not None
    assert found["patram_asked"]["wrong_among_accepted"] is None and found["patram_asked"]["problems_caught"] is not None
    assert found["kasauti"]["problems_caught"] and found["kasauti"]["helpful_suggestions"] is not None
    line = next(x for x in capsys.readouterr().out.splitlines() if x.startswith("Patram alone, all accepted"))
    assert " - " in line and "0.0% (0/2)" not in line.split("%")[-1]


def test_changed_code_is_recorded_and_announced(few, folders, monkeypatch, capsys):
    frozen = fingerprint.frozen() | {"code": fingerprint.code()}
    (folders / "FROZEN.json").write_text(json.dumps(frozen))
    monkeypatch.setattr(build_set, "FROZEN", folders / "FROZEN.json")
    monkeypatch.setattr(run, "ROOT", build_set.ROOT)
    monkeypatch.setattr(run, "SELF_TEST", build_set.ROOT / "evaluation" / "self_test")
    recordings = simulate.recordings_for(few)
    same = run.evaluate("dev", few, recordings)
    assert same["changed_since_frozen"] == []
    assert set(same["hashes"]) == {"set", "matcher", "scoring", "methods", "prompts", "engine"}
    monkeypatch.setattr(methods, "DIRECT_TYPED", methods.DIRECT_TYPED + " ")
    assert fingerprint.changes() == ["prompts"]
    run.show(same | {"changed_since_frozen": ["prompts"]})
    assert "WARNING: not the frozen version: prompts" in capsys.readouterr().out


def test_code_cannot_be_frozen_again_after_the_final_split_was_scored(tmp_path, monkeypatch, capsys):
    (tmp_path / "runs").write_text("{}")
    monkeypatch.setattr(build_set, "FINAL_RUNS", tmp_path / "runs")
    monkeypatch.setattr(build_set, "freeze", lambda: pytest.fail("froze again"))
    assert build_set.main(["--freeze-code"]) == 1 and "STOP" in capsys.readouterr().out


def test_the_batches_come_in_the_agreed_order(few, folders, monkeypatch, capsys):
    monkeypatch.setattr(calls, "HERE", folders)
    monkeypatch.setattr(calls, "FIRST_LOOK", (few[0][0]["type"],))
    monkeypatch.setattr(calls, "pack", lambda missing, path: packed.append((path.name, [p for _, p, _ in missing])))
    packed = []
    assert list(calls.BATCHES) == [
        "dev_5", "dev", "final", "cord_dev", "cord_final", "final_repeats", "samples", "handwriting"]
    assert "repeat" not in calls.BATCHES["final"][2] and calls.BATCHES["final_repeats"][2] == ("repeat",)
    assert calls.main([]) == 0
    assert packed == [("dev_5.zip", ["read", "direct"])]
    assert "dev_5: 1 read calls missing" in capsys.readouterr().out
    assert calls.main(["--plan"]) == 0 and len(packed) == 1  # the plan packs nothing
    text = capsys.readouterr().out
    assert re.search(r"final_repeats +repeat +\d+ +\d+\.\d", text) and re.search(r"dev +read +4 +\d+\.\d +4\n", text)


def test_a_new_engine_on_the_final_split_leaves_a_trace(folders, capsys):
    result = {"engine_code": "one", "hashes": {}, "replies": "r", "ocr_words": "w"}
    run.note_final_run(result)
    run.note_final_run(result)
    assert "NOTE" not in capsys.readouterr().out
    run.note_final_run(result | {"engine_code": "two"})
    assert "2 versions of the engine or the scoring" in capsys.readouterr().out
    assert len((folders / "results" / "final_runs.jsonl").read_text().splitlines()) == 2


# --- truth and the handwriting pages ---

def test_bad_truth_is_refused(tmp_path):
    folder = tmp_path / "handwriting"
    (folder / "images").mkdir(parents=True)
    (folder / "images" / "h1.png").write_bytes(png())
    pixels = pixel_hash(Document.from_bytes("h1", png()).image)
    entry = {"id": "h1", "file": "images/h1.png", "type": "mark_sheet", "condition": {"name": "x"}, "pixels": pixels,
             "values": [printed("total", "Total", "72")], "problems": [], "page_text": ["Total 72"]}

    def load(**changes):
        (folder / "truth.json").write_text(json.dumps({"documents": [entry | changes]}))
        return dataset.load("handwriting", tmp_path)
    assert len(load()) == 1
    with pytest.raises(dataset.DataError, match="not the one"):
        load(pixels="0" * 64)
    with pytest.raises(dataset.DataError, match="page_text"):
        load(page_text=["Total 27"])
    with pytest.raises(dataset.DataError, match="total_wrong"):
        load(problems=[{"type": "total_wrong", "where": "page", "values": ["nothing"]}])


FAKE = "FAKE page drawn by a test, never a result"


def fake_kit(folder, borders=4):
    """One drawn page with four forms, tilted, in uneven light, on a dark table. Nothing on it is handwriting."""
    sheets = [{"id": f"Z1-{n}", "writer": "Z", "page": 1, "place": n, "name": f"Fake Person{n}", "roll_number": 100 + n,
               "marks": [n, 2, 3, 4, 5], "maximum": [10, 10, 20, 20, 40], "written_total": 14 + n + (n == 2), "true_sum": 14 + n,
               "typed_total": 14 + n + (n == 2) + 10 * (n == 3)} for n in range(1, 5)]
    page = Image.new("RGB", (1000, 1414), "white")
    draw = ImageDraw.Draw(page)
    draw.text((300, 12), FAKE, "black", font_size=18)
    for sheet in sheets[:borders]:
        x, y = 43 + (sheet["place"] - 1) % 2 * 474, 43 + (sheet["place"] - 1) // 2 * 655
        draw.rectangle((x, y, x + 440, y + 621), outline="black", width=3)
        draw.rectangle((x + 24, y + 200, x + 416, y + 560), outline="black", width=2)
        draw.rectangle((x + 30, y + 30, x + 30 + 60 * sheet["place"], y + 60), fill="black")  # tells the forms apart
    photo = Image.new("RGB", (1250, 1720), (70, 75, 80))
    photo.paste(page, (120, 150))
    photo = photo.rotate(2.5, Image.Resampling.BICUBIC, fillcolor=(70, 75, 80))
    light = Image.linear_gradient("L").point(lambda v: 130 + v * 125 // 255).resize(photo.size)
    photo = Image.composite(photo, Image.new("RGB", photo.size, "black"), light).filter(ImageFilter.GaussianBlur(0.8))
    (folder / "photos").mkdir(parents=True)
    photo.save(folder / "photos" / "Z1.png")
    (folder / "answer_key.json").write_text(json.dumps(sheets))
    (folder / "typed_results.csv").write_text("roll_number,name,marks\n" + "".join(
        f"{s['roll_number']},{s['name']},{s['typed_total']}\n" for s in sheets))
    return sheets


def test_drawn_fake_pages_are_cut_into_their_forms(tmp_path):
    fake_kit(tmp_path / "kit")
    assert len(handwriting.import_pages(tmp_path / "kit", tmp_path / "data", FAKE)) == 4
    loaded = dataset.load("handwriting", tmp_path / "data")
    assert [t["id"] for t, _ in loaded] == ["hand-Z1-1", "hand-Z1-2", "hand-Z1-3", "hand-Z1-4"]
    assert [[p["type"] for p in t["problems"]] for t, _ in loaded] == [[], ["total_wrong"], ["typed_mark_differs"], []]
    for n, (truth, item) in enumerate(loaded, 1):
        assert truth["handwriting"] == FAKE and consistency.wrong_with(truth) == []
        image = item.document.image.convert("L")
        assert 0.68 < image.width / image.height < 0.76  # the shape of one form
        # The black bar is as long as the number of the form, so each one has the right truth.
        row = image.crop((0, int(image.height * 0.085), image.width, int(image.height * 0.085) + 1)).tobytes()
        assert abs(sum(v < 70 for v in row) / image.width - n * 60 / 453) < 0.05
        assert item.roll_number == str(100 + n) and methods.typed_file_only(item).values


def test_bad_handwriting_pages_are_refused(tmp_path):
    fake_kit(tmp_path / "three", borders=3)
    with pytest.raises(dataset.DataError, match="Z1.png: found 3 of 4"):
        handwriting.import_pages(tmp_path / "three", tmp_path / "data", FAKE)
    fake_kit(tmp_path / "kit")
    typed = tmp_path / "kit" / "typed_results.csv"
    before = typed.read_text()
    typed.write_text(before.replace("101,", "999,"))
    with pytest.raises(dataset.DataError, match="do not agree about sheet Z1-1"):
        handwriting.import_pages(tmp_path / "kit", tmp_path / "data", FAKE)
    typed.write_text(before)
    (tmp_path / "kit" / "photos" / "Z1.png").rename(tmp_path / "kit" / "photos" / "IMG_1.png")
    with pytest.raises(dataset.DataError, match="do not match the answer key"):
        handwriting.import_pages(tmp_path / "kit", tmp_path / "data", FAKE)
    assert not (tmp_path / "data").exists()


def test_the_handwriting_split_is_complete_and_named_honestly():
    loaded = dataset.load("handwriting")
    assert len(loaded) == 80
    assert {t["handwriting"] for t, _ in loaded} == {"real handwritten digits on made-up sheets"}
    assert [w for t, _ in loaded for w in consistency.wrong_with(t)] == []
    kinds = [p["type"] for t, _ in loaded for p in t["problems"]]
    assert (kinds.count("total_wrong"), kinds.count("typed_mark_differs")) == (12, 20)


# --- the samples of the app ---

def test_the_app_gets_sample_replies_only_when_all_real_ones_are_there(tmp_path, monkeypatch, capsys):
    from kasauti import recorded
    file = tmp_path / "recorded.jsonl"
    monkeypatch.setattr(recorded, "FILE", file)
    documents = calls.samples()
    assert len(documents) == 5
    monkeypatch.setattr(calls, "samples", lambda: documents)
    simulated = Recordings()
    for _ in range(4):  # invented replies, only in this test
        for _, purpose, call in calls.needed(documents, simulated, calls.BATCHES["samples"][2]):
            reply = GOOD if call.prompt == READ_PROMPT else point_reply("of: Hindi.") if purpose == "point" else '{"value": "1"}'
            simulated.add(simulate._record(call, reply))
    records = list(simulated._by_id.values())
    assert calls.save_samples(simulated) == 1 and calls.save_samples(Recordings()) == 1 and not file.exists()
    real = [r | {"revision": REVISION} for r in records]
    assert calls.save_samples(Recordings(real[1:])) == 1 and not file.exists()
    assert calls.save_samples(Recordings(real)) == 0 and recorded.load(file).mode == "recorded"


def test_the_fingerprint_covers_every_question(monkeypatch):
    from kasauti import readers
    before = fingerprint.code()["prompts"]
    for name in ("READ_PROMPT", "REGION_PROMPT", "SPELL_PROMPT", "POINT_PROMPT"):
        with monkeypatch.context() as change:
            change.setattr(readers, name, getattr(readers, name) + " ")
            assert fingerprint.code()["prompts"] != before, name
