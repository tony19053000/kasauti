"""Independent audit of evaluation/. A strict xfail is a known defect; it will "XPASS" (fail) once fixed.

Everything here runs in memory or in pytest's temporary folder. No result is produced.
"""
import itertools
import json
import shutil
from dataclasses import replace
from pathlib import Path

import pytest

from evaluation import build_set, calls, dataset, run, simulate
from evaluation.matcher import pair_up, same_meaning
from evaluation.methods import Outcome
from evaluation.recordings import SIMULATED, REVISION, RecordingError, Recordings
from evaluation.scoring import score_document, summarise

DATA = Path(build_set.__file__).resolve().parent / "data"


def value(id, label, text, kind="number", names=()):
    return {"id": id, "label": label, "text": text, "kind": kind, "names": list(names)}


def reading(label, text, key="k", status="accept"):
    return {"key": key, "label": label, "value": text, "quote": None, "status": status}


def truth(values, problems=()):
    return {"values": values, "problems": list(problems), "page_text": [v["text"] for v in values]}


# --- metrics rebuilt by hand ---

def test_metrics_and_interval_match_a_hand_count():
    four = [value(i, f"{i} score", t) for i, t in (("alpha", "11"), ("beta", "22"), ("gamma", "33"), ("delta", "44"))]
    right = [reading(v["label"], v["text"], v["id"]) for v in four]
    one_wrong = [right[0] | {"value": "17"}, *right[1:]]
    planted = truth(four[:2], [{"type": "total_wrong", "where": "page", "values": ["alpha"]}])
    scores = [score_document(truth(four), Outcome(one_wrong)),
              score_document(truth(four), Outcome(right, alarms=[{"keys": ["alpha"], "about": "page"}])),
              score_document(planted, Outcome([right[0], right[1] | {"status": "review"}]))]
    found = summarise(scores)
    wrong = found["wrong_among_accepted"]
    assert (wrong["count"], wrong["of"]) == (1, 9)
    assert (found["accepted_of_printed"]["count"], found["accepted_of_printed"]["of"]) == (9, 10)
    assert (found["correct_documents_flagged"]["count"], found["correct_documents_flagged"]["of"]) == (1, 2)
    assert found["problems_caught"]["interval95"] == [0.0, pytest.approx(1 - 0.025, abs=1e-4)]
    # The bootstrap over whole pages, enumerated exactly: all 27 ways of drawing 3 pages from 3.
    pages = [(1, 4), (0, 4), (0, 1)]
    shares = sorted(sum(h for h, _ in s) / sum(n for _, n in s) for s in itertools.product(pages, repeat=3))
    assert wrong["interval95"] == [pytest.approx(shares[0]), pytest.approx(shares[-1 - int(27 * 0.025)], abs=1e-4)]


# --- the comparison ---

@pytest.mark.parametrize("kind,printed,read", [
    ("number", "1750.00", "Rs. 1,750/-"), ("number", "1,750.00", "₹1,750 only"),
    ("date", "03/02/2025", "3 Feb 2025"), ("date", "03/02/2025", "February 3, 2025")])
def test_the_same_value_written_differently_is_right(kind, printed, read):
    assert same_meaning(kind, printed, read) == "right"


@pytest.mark.parametrize("kind,printed,read", [
    ("number", "1,750", "1,760"), ("number", "72", "-72"), ("date", "03/02/2025", "02/03/2025"),
    ("name", "Deepa Gill", "Deepa Gell"), ("id", "0823", "823")])
def test_one_changed_character_is_wrong(kind, printed, read):
    assert same_meaning(kind, printed, read) == "wrong"


def test_another_rows_mark_under_a_generic_label_is_not_right():
    values = [value("part1", "Physics, Awarded", "44"), value("part2", "Mathematics, Awarded", "48")]
    pair, = pair_up([reading("Marks", "48", "marks_1")], values, ["44 48"])
    assert pair.result != "right"


def test_a_copied_value_cannot_hide_a_planted_conflict():
    values = [value("price", "Agreed price", "28,540", names=("price", "total price")),
              value("price_total", "All work together", "28,500", names=("total",))]
    pair, = pair_up([reading("All work together", "28,540", "price_total")], values, ["28,540 28,500"])
    assert pair.result == "wrong"


def test_a_wrong_value_with_an_unusual_label_counts_against_the_headline():
    values = [value("total", "Payable now", "1,833.00")]
    score = score_document(truth(values), Outcome([reading("Figure", "1,838.00")]))
    assert summarise([score], intervals=False)["wrong_among_accepted"]["count"] == 1


@pytest.mark.parametrize("read", ["1,750 lakh", "1,750, corrected to 1,570"])
def test_an_amount_with_a_changed_meaning_is_wrong(read):
    assert same_meaning("number", "1,750", read) == "wrong"


# --- the documents ---

ORDER = [("graduation_date", "issue_date"), ("letter_date", "event_date"), ("reply_by", "event_date"),
         ("notice_date", "meeting_date"), ("last_date", "meeting_date"), ("start_date", "end_date"),
         ("admission_date", "graduation_date"), ("bill_date", "due_date"), ("joined", "paid_on")]


def test_an_impossible_date_adds_no_second_mistake():
    broken = []
    for split in ("dev", "final"):
        for doc in json.loads((DATA / split / "truth.json").read_text(encoding="utf-8"))["documents"]:
            if {p["type"] for p in doc["problems"]} != {"impossible_date"}:
                continue
            when = {v["id"]: v["meaning"] for v in doc["values"] if v["kind"] == "date"}
            broken += [(doc["id"], a, b) for a, b in ORDER if a in when and b in when and when[a] > when[b]]
    assert not broken, broken


# --- keeping it honest ---

@pytest.fixture(scope="module")
def dev():
    documents = dataset.load("dev")
    return documents, simulate.recordings_for(documents)


def records_of(recordings):
    return list(recordings._by_id.values())


def test_one_missing_reply_is_noticed(dev):
    documents, recordings = dev
    assert not calls.needed(documents, recordings)
    assert calls.needed(documents, Recordings(records_of(recordings)[1:]))


def test_a_changed_prompt_makes_the_reply_out_of_date(dev):
    documents, recordings = dev
    records = records_of(recordings)
    records[0] = records[0] | {"prompt": records[0]["prompt"] + " "}
    assert calls.needed(documents, Recordings(records))


def test_real_and_simulated_replies_cannot_be_mixed(dev):
    records = records_of(dev[1])
    with pytest.raises(RecordingError):
        Recordings([records[0], records[1] | {"revision": REVISION}])
    assert records[0]["revision"] == SIMULATED


def test_a_changed_image_or_truth_in_the_final_split_is_noticed(tmp_path, monkeypatch):
    shutil.copytree(DATA / "final", tmp_path / "final")
    monkeypatch.setattr(build_set, "DATA", tmp_path)
    assert build_set.frozen_problems() == []
    for name in ("images/final-001.png", "truth.json"):
        path = tmp_path / "final" / name
        before = path.read_bytes()
        path.write_bytes(before + b" ")
        assert build_set.frozen_problems() == [name]
        path.write_bytes(before)


def test_a_changed_matcher_changes_the_recorded_code_hash(tmp_path, monkeypatch):
    for folder in ("kasauti", "evaluation"):
        shutil.copytree(run.ROOT / folder, tmp_path / folder, ignore=shutil.ignore_patterns("data", "calls", "*.jpg"))
    monkeypatch.setattr(run, "ROOT", tmp_path)
    before = run.code_hash()
    with (tmp_path / "evaluation" / "matcher.py").open("a") as file:
        file.write("\n# changed\n")
    assert run.code_hash() != before
