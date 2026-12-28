"""Values with and without a printed label, the short tables, and the chart."""
import json
import re
from xml.etree import ElementTree

import pytest

from evaluation import calls, chart, dataset, run, simulate
from evaluation.labels import copied_line, has_printed_label, mark
from evaluation.methods import Outcome
from evaluation.recordings import REVISION
from evaluation.scoring import score_document, summarise

PAGE = ["Hill Gate School", "5 Mill Lane, Pune", "Report", "Pupil's name:", "Asha Verma", "Remarks written here:", "Good",
        "The fee is Rs. 500 for a year, and the course begins on 1 May 2025.", "Subject", "Marks", "Physics", "41", "Meera Rao", "Principal"]


def value(label, text, kind="text", names=()):
    return {"id": label, "label": label, "text": text, "kind": kind, "names": list(names)}


@pytest.mark.parametrize("wanted, labelled", [
    (value("Pupil's name", "Asha Verma", "name"), True), (value("Note", "Good"), True),         # the line before; any line with a colon
    (value("Fee", "Rs. 500", "number"), True), (value("Principal", "Meera Rao", "name"), True),   # in the sentence; the role below
    (value("Signed, Principal", "Meera Rao", "name"), True), (value("Physics, Marks", "41", "number"), True),
    (value("Issued by", "Hill Gate School"), False), (value("Title", "Report"), False), (value("Issuer address", "5 Mill Lane, Pune"), False),
    (value("Start date", "1 May 2025", "date"), False), (value("To", "1 May 2025", "date", ["on"]), False),  # other words, or too short
    (value("Chemistry, Marks", "41", "number"), False), (value("Total", "Not there"), False)])
def test_the_rule_for_a_printed_label(wanted, labelled):
    assert has_printed_label(wanted, PAGE) is labelled


def test_every_set_marks_its_values_and_nothing_a_reader_says_can_change_it():
    counts = {}
    for split in ("dev", "cord_dev"):
        marks = [v["printed_label"] for truth, _ in dataset.load(split) for v in truth["values"]]
        counts[split] = marks.count(True), marks.count(False)
    assert counts["dev"] == (313, 114) and sum(counts["cord_dev"]) == 80  # the numbers in the README


def outcome(*rows):
    return Outcome([{"key": label, "label": label, "value": text, "quote": None, "status": "accept"} for label, text in rows])


def test_both_counts_are_kept_and_never_mixed():
    truth = mark({"values": [value("Fee", "Rs. 500", "number"), value("Pupil's name", "Asha Verma", "name"), value("Issued by", "Hill Gate School"),
                             value("Title", "Report")], "problems": [], "page_text": PAGE})
    score = score_document(truth, outcome(("Fee", "Rs. 500"), ("Pupil's name", "Asha Varma"), ("Issued by", "Mill Gate School")))
    found = summarise([score], intervals=False)

    def pair(name):
        return found[name]["count"], found[name]["of"]
    assert pair("wrong_among_accepted") == (1, 2) and pair("accepted_of_printed") == (2, 2) and pair("printed_values_missed") == (0, 2)
    assert pair("no_label_wrong_among_accepted") == (1, 1) and pair("no_label_found") == (1, 2) and pair("no_label_accepted") == (1, 2)
    assert score.missed == ["Title"]  # still listed for a person to see
    assert [d.get("no_printed_label", False) for d in score.details] == [False, True]


@pytest.fixture
def folders(tmp_path, monkeypatch):
    monkeypatch.setattr(calls, "RECORDINGS", tmp_path / "recordings")
    monkeypatch.setattr(run, "RESULTS", tmp_path / "results")
    monkeypatch.setattr(run, "ROOT", tmp_path)
    (tmp_path / "recordings").mkdir()
    return tmp_path


def test_without_arguments_every_complete_set_is_shown_and_the_others_are_named(folders, monkeypatch, capsys):
    """Invented replies with the real revision, only in this test's temporary folder."""
    load = dataset.load
    sets = {"dev": load("dev")[6:8], "cord_dev": load("cord_dev")[:2]}
    monkeypatch.setattr(dataset, "load", lambda split: sets[split] if split in sets else pytest.fail("not needed"))
    monkeypatch.setattr(run, "SETS", {k: v for k, v in run.SETS.items() if k in sets})
    replies = simulate.recordings_for(sets["dev"])._by_id.values()
    (folders / "recordings" / "a.jsonl").write_text("".join(json.dumps(r | {"revision": REVISION}) + "\n" for r in replies))
    assert run.main([]) == 0
    text = capsys.readouterr().out
    assert "DEVELOPMENT: used while building, not a result: 2 documents" in text and "has a check" in text and "no check" in text
    assert "Counted apart: printed values that have no label" in text and "SIMULATED" not in text
    assert "Copied correctly, but not in our list of answers" in text
    missing = text[text.index("SETS THAT ARE MISSING"):]
    assert "(cord_dev): Patram's replies for Kasauti are missing for 2 of 2 documents." in missing and "(dev)" not in missing
    assert sorted(p.name for p in (folders / "results").iterdir()) == ["dev.json", "dev.svg"]


def test_without_any_replies_no_number_is_shown(folders, monkeypatch, capsys):
    few = dataset.load("dev")[:1]
    monkeypatch.setattr(dataset, "load", lambda split: few)
    monkeypatch.setattr(run, "SETS", {"dev": run.SETS["dev"]})
    assert run.main([]) == 2
    text = capsys.readouterr().out
    assert "NO RESULTS" in text and not re.search(r"\d%", text) and not (folders / "results").exists()


def result(simulated):
    def part(count, of):
        return {"count": count, "of": of, "share": count / of, "interval95": [0.0, 0.3]}
    return {"simulated": simulated, "documents": 9, "methods": {
        "kasauti": {"wrong_among_accepted": part(0, 40), "accepted_of_printed": part(40, 100)},
        "patram_alone": {"wrong_among_accepted": part(9, 90), "accepted_of_printed": part(90, 100)},
        "patram_asked": {"wrong_among_accepted": None, "accepted_of_printed": None}}}


@pytest.mark.parametrize("simulated", [True, False])
def test_the_chart_is_a_picture_with_every_method_that_accepts(simulated):
    drawing = chart.draw(result(simulated), "A <set>", {"kasauti": "KASAUTI", "patram_alone": "Patram & all", "patram_asked": "Asked", "x": "Missing"})
    texts = " ".join(t.text or "" for t in ElementTree.fromstring(drawing).iter() if t.tag.endswith("text"))
    assert "KASAUTI: 0 of 40" in texts and "Patram & all: 9 of 90" in texts and "Asked" not in texts and "A <set>" in texts
    assert ("SIMULATED, NOT A RESULT" in texts) is simulated


def test_a_chart_without_points_is_still_a_picture():
    assert ElementTree.fromstring(chart.draw({"simulated": False, "documents": 0, "methods": {}}, "Empty", {})) is not None


def test_a_page_is_levelled_once_and_the_question_stays_the_same():
    """The call must be the one that the engine makes, or the saved replies would not be found."""
    from evaluation.methods import Item
    from evaluation.recordings import RecordedReader, Recordings, _level_once
    from evaluation.run_calls import pixel_hash
    from kasauti.readers import level_copy
    for truth, item in dataset.load("dev")[7:10]:
        assert isinstance(item, Item)
        image, wanted = item.document.image, []
        for _ in range(2):
            with pytest.raises(Exception, match="No recorded reply"):
                RecordedReader(Recordings(), wanted=wanted).read(item.document)
        assert {call.image for call in wanted} == {pixel_hash(level_copy(image))}
        assert _level_once(image) is _level_once(image)


# --- copied correctly, but not in our list of answers ---

LINES = ["Answer booklet: front page", "Customer desk: 25 Temple Street, Sonbhat", "SPECIMEN. This page was made for research.", "at 9:15 am. It meets here.",
         "1 10 5", "Total 100 74", "The fee is Rs. 500 for a year", "Discount: -60", "Pupil", "Asha Verma"]


@pytest.mark.parametrize("label, text, copied", [
    ("Answer booklet", "front page", True), ("ANSWER BOOKLET:", "Front page", True), ("Customer desk", "25 Temple Street, Sonbhat", True),
    ("SPECIMEN", "This page was made for research", True),
    ("Customer desk", "25 Temple Street", False), ("Customer desk", "26 Temple Street, Sonbhat", False),   # a part; one digit
    ("Answer sheet", "front page", False), ("front page", "Answer booklet", False), ("Booklet", "front page", False),  # another label or order
    ("at 9", "15 am. It meets here.", False), ("1", "10 5", False), ("1", "10", False), ("Total", "100", False),        # a time; table cells
    ("fee", "Rs. 500", False), ("Discount", "60", False), ("Pupil", "Asha Verma", False), ("", "Asha Verma", False)])
def test_the_rule_for_a_correct_copy(label, text, copied):
    assert copied_line(label, text, LINES) is copied


def test_a_correct_copy_is_neither_right_nor_wrong_and_is_never_silent():
    truth = mark({"values": [value("Fee", "Rs. 500", "number")], "problems": [], "page_text": LINES})
    score = score_document(truth, outcome(("Fee", "Rs. 500"), ("Answer booklet", "front page"), ("Motto", "front page"), ("Motto two", "never")))
    found = summarise([score], intervals=False)
    assert (found["wrong_among_accepted"]["count"], found["wrong_among_accepted"]["of"]) == (2, 3)  # the two without a printed label
    assert found["accepted_copied_not_listed"] == 1 and score.copied == [{"label": "Answer booklet", "read": "front page"}]
    assert "front page" not in [d["read"] for d in score.details if d["label"] == "Answer booklet"]


def test_a_listed_answer_is_never_excused():
    """The page says 25 Temple Street twice; the listed detail was read wrongly from another line."""
    truth = mark({"values": [value("Address", "9 Hill Road")], "problems": [], "page_text": ["Address: 25 Temple Street", "Address: 9 Hill Road"]})
    found = summarise([score_document(truth, outcome(("Address", "25 Temple Street")))], intervals=False)
    assert found["wrong_among_accepted"]["count"] == 1 and found["accepted_copied_not_listed"] == 0


@pytest.mark.parametrize("line, detail", [
    ("Answer booklet: front page", False), ("ANSWER BOOKLET: MARKS SUMMARY", False), ("Payment slip: return this part with your payment", False),
    ("Customer desk: 25 Temple Street, Sonbhat", True), ("Remarks: very good", True), ("Subject: request for leave", True),
    ("Bill: MA/2515", True), ("Certificate: Master of Arts", True), ("Notice to leave: three months", True)])
def test_the_title_of_a_paper_is_no_detail(line, detail):
    from kasauti.lines import parse_lines
    reading = parse_lines(line + "\nTotal | 72")
    assert (len(reading.fields) == 2) is detail and (line in reading.notes) is not detail


def test_several_processes_give_the_same_result(monkeypatch):
    few = [d for d in dataset.load("dev") if d[0]["id"] in ("dev-004", "dev-007", "dev-018")]
    replies = simulate.recordings_for(few)
    alone = run.evaluate("dev", few, replies)
    monkeypatch.setattr(run, "MANY", 1)
    assert json.dumps(run.evaluate("dev", few, replies), sort_keys=True) == json.dumps(alone, sort_keys=True)
