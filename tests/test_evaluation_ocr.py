"""The saved OCR words, the OCR baseline and the way both enter the evaluation."""
import json
from dataclasses import replace

import pytest
from conftest import OncePerPage, make_reading, png
from test_ocr import FakeOcr, page

from evaluation import calls, dataset, measure_ocr, methods, ocr_words, run
from evaluation.methods import Item
from evaluation.ocr_baseline import OcrReader
from evaluation.ocr_words import SavedPage
from evaluation.recordings import MissingReply, Recordings
from evaluation.run_calls import pixel_hash
from evaluation.scoring import score_document
from kasauti.investigator import investigate
from kasauti.models import Document
from kasauti.records import load_records


@pytest.fixture(scope="module")
def dev():
    return {truth["id"]: (truth, item) for truth, item in dataset.load("dev")}


@pytest.fixture
def blank():
    return Document.from_bytes("blank", png())


def saved(document, *rows):
    words = [[w.text, w.confidence, w.box, w.line, w.flat] for n, w in enumerate(page(*rows))]
    return SavedPage({"tool": "Fake 1", "seconds": 1.5, "image": pixel_hash(document.image), "words": words})


def read(document, *rows):
    return OcrReader(saved(document, *rows)).read(document)


# --- saved words ---

def test_every_development_page_has_its_saved_words(dev):
    assert ocr_words.missing("dev", dev.values()) is None and len(ocr_words.digest("dev")) == 64
    truth, item = dev["dev-001"]
    assert "Ritu" in [w.text for w in item.ocr.words(item.document.image)]


def test_saved_words_are_what_the_tool_reads(dev):
    """If this fails, another version of the tool or its models is installed."""
    _, item = dev["dev-010"]
    live = [w.text for w in OncePerPage().words(item.document.image)]
    kept = [w.text for w in item.ocr.words(item.document.image)]
    assert len(set(live) & set(kept)) >= 0.95 * len(set(kept))


def test_words_are_never_used_for_another_page(dev, blank):
    with pytest.raises(ValueError, match="another page"):
        dev["dev-001"][1].ocr.words(blank.image)


def test_saving_twice_reads_every_page_once(tmp_path, blank):
    tool, documents = FakeOcr(page("Total 72")), [({"id": "a"}, Item(blank, None))]
    assert ocr_words.save("dev", documents, tool, tmp_path) == 1
    assert ocr_words.save("dev", documents, tool, tmp_path) == 0
    loaded = ocr_words.load("dev", tmp_path)[pixel_hash(blank.image)]
    assert loaded.words(blank.image) == tool.found
    assert ocr_words.load("final", tmp_path) == {} and ocr_words.digest("final", tmp_path) is None


def test_no_results_without_the_saved_words(dev, monkeypatch, capsys, tmp_path):
    """Kasauti without its outside reader is another product, so its numbers are not printed."""
    truth, item = dev["dev-004"]
    few = [(truth, replace(item, ocr=None))]
    with pytest.raises(MissingReply):
        methods.run("ocr", few[0][1], Recordings())
    monkeypatch.setattr(dataset, "load", lambda split: few)
    monkeypatch.setattr(calls, "RECORDINGS", tmp_path)
    monkeypatch.setattr(run, "RESULTS", tmp_path / "results")
    monkeypatch.setattr(run, "evaluate", lambda *_: {"methods": {"kasauti": {}}})
    assert run.main(["--split", "dev"]) == 2
    assert "ocr_words.py --split dev" in capsys.readouterr().out and not (tmp_path / "results").exists()


# --- the baseline ---

def test_a_table_gives_marks_maximums_and_their_sums(blank):
    reading = read(blank, "Paper Maximum Scored", "Physics 50 21", "History 50 24", "Total 100 45")
    found = {f.key: (f.label, f.value) for f in reading.fields}
    assert found["physics_scored"] == ("Physics, Scored", "21") and found["total_marks"] == ("Total, Scored", "45")
    kinds = [(r.type, r.keys) for r in reading.relations]
    assert ("sum", ("physics_scored", "history_scored", "total_marks")) in kinds
    assert ("max", ("physics_scored", "physics_maximum")) in kinds


def test_a_subtotal_closes_one_sum_and_opens_the_next(blank):
    reading = read(blank, "Item Amount", "Door 30", "Lamp 70", "Subtotal 100", "GST 12", "Payable 112")
    sums = [r.keys for r in reading.relations if r.type == "sum"]
    assert sums == [("door_amount", "lamp_amount", "subtotal_amount"), ("subtotal_amount", "gst_amount", "payable_amount")]


def test_an_empty_page_and_loose_words_give_no_answer(blank):
    assert read(blank).fields == ()
    outcome = methods.ocr_alone(Item(blank, None, ocr=saved(blank)))
    assert outcome.values == [] and outcome.calls == 0


def test_the_baseline_uses_the_same_rules_and_does_not_confirm_itself(dev):
    truth, item = dev["dev-015"]
    outcome = methods.run("ocr", item, Recordings())
    status = {v["key"]: v["status"] for v in outcome.values}
    assert status["economics_awarded"] == "accept" and status["roll_number"] == "accept"  # the sum, and the typed file
    assert status["held_on"] == "review"  # nothing but OCR itself supports it
    assert outcome.alarms and outcome.calls == 0 and outcome.seconds > 0
    assert score_document(truth, outcome).problems[0]["caught"]
    assert {v["status"] for v in methods.run("ocr_alone", item, Recordings()).values} == {"accept"}


def test_the_baseline_catches_a_wrong_total_on_a_tilted_page(dev):
    truth, item = dev["dev-009"]
    assert [p["type"] for p in truth["problems"]] == ["total_wrong"]
    assert score_document(truth, methods.run("ocr", item, Recordings())).problems[0]["caught"]


# --- inside Kasauti ---

class Prepared:
    """A reader for one page with prepared values. Not Patram."""
    name, mode, calls, seconds = "Prepared", "recorded", 0, 0.0

    def __init__(self, truth, **changes):
        self.reading = make_reading({v["id"]: changes.get(v["id"], v["text"]) for v in truth["values"]},
                                    kinds={v["id"]: v["kind"] for v in truth["values"]})
        labels = {v["id"]: v["label"] for v in truth["values"]}
        self.reading = replace(self.reading, fields=tuple(
            replace(f, label=labels[f.key], quote=f"{labels[f.key]} {f.value}", box=None) for f in self.reading.fields))

    def read(self, document):
        return self.reading

    def read_region(self, document, box, kind):
        return None  # these tests are about the outside reader only

    def spell(self, document, box):
        return None

    def point(self, document, label, kind):
        return None


def test_correct_values_never_raise_a_problem_on_any_development_page(dev):
    """Weak OCR, handwriting fonts, blur, tilt and shadow must not flood the user with false problems."""
    for truth, item in dev.values():
        assert methods.kasauti(item, Prepared(truth)).alarms == [], truth["id"]


def test_a_wrong_digit_is_pointed_at(dev):
    truth, item = dev["dev-001"]
    outcome = methods.kasauti(item, Prepared(truth, account="867585461"))
    assert [a["keys"] for a in outcome.alarms] == [["account"]]
    assert methods.kasauti(item, Prepared(truth, account="867585461"), "outside_reader").alarms == []


def test_nothing_is_accepted_without_close_ups(dev):
    """OCR agrees with most of these values, but Patram has read them only once."""
    truth, item = dev["dev-001"]
    assert not any(v["status"] == "accept" for v in methods.kasauti(item, Prepared(truth)).values)


def test_remembered_places_equal_fresh_ones(dev):
    truth, item = dev["dev-009"]
    remembered = methods.kasauti(item, Prepared(truth)).values
    fresh = investigate(item.document, Prepared(truth), records=load_records(item.typed), ocr=item.ocr)["findings"]
    assert {v["key"]: v["status"] for v in remembered} == {f["field_keys"][0]: f["status"] for f in fresh}


def test_the_measuring_script_marks_invented_replies(dev, monkeypatch, capsys):
    monkeypatch.setattr(dataset, "load", lambda split: [dev["dev-001"], dev["dev-002"]])
    assert measure_ocr.main() == 0
    assert "SIMULATED Patram, real OCR. NOT A RESULT" in capsys.readouterr().out
    assert json.dumps(ocr_words.missing("dev", [({}, replace(dev["dev-001"][1], ocr=None))])).startswith('"1 pages')
