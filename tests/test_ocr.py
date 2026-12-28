"""The outside reader: the OCR tool, finding places, and what the engine does with both."""
import socket
import subprocess
import sys
import time
from dataclasses import replace

import pytest
from conftest import FakeReader, OncePerPage, letters, make_reading, png
from PIL import Image

from kasauti import app, ocr
from kasauti.investigator import investigate
from kasauti.models import Document, Field, Reading, Relation
from kasauti.ocr import OcrUnavailable, RapidOcr, Word, make_words
from kasauti.places import Layout, one_slip_apart
from kasauti.samples import ROOT

MARKS = ["Paper Max Marks", "Physics 50 21", "History 50 24", "Biology 40 27", "Total 140 72"]


def page(*rows, sure=1.0, columns=20):
    """Words as the tool would give them. Each word of a row stands in its own column, 0.05 wide."""
    found = []
    for y, row in enumerate(rows):
        for x, text in enumerate(row.split()):
            box = tuple(round(v, 4) for v in (x / columns, y / 50, (x + 0.8) / columns, (y + 0.6) / 50))
            found.append(Word(text, sure, box, y * 100 + x, tuple(v * 1000 for v in box)))
    return found


class CloseUp(FakeReader):
    """Close-ups of MARKS, by the row that was asked for. The page itself is right."""
    def read_region(self, document, box, kind):
        self.requests.append(box)
        return {1: "21", 2: "24", 3: "27", 4: "72"}[round((box[1] + box[3] - 0.012) / 0.04)]


class OnPage(FakeReader):
    """Close-ups show what the page has in that area, as real ones do."""
    def __init__(self, reading, *rows, **kw):
        super().__init__(reading, **kw)
        self.words = page(*rows)

    def shown(self, box):
        inside = [w.text for w in self.words if box[0] <= (w.box[0] + w.box[2]) / 2 <= box[2] and box[1] <= (w.box[1] + w.box[3]) / 2 <= box[3]]
        return " ".join(inside) or None


class FakeOcr:
    name, version = "Fake", "1"

    def __init__(self, found):
        self.found, self.pages = found, 0

    def words(self, image):
        self.pages += 1
        if isinstance(self.found, Exception):
            raise self.found
        return self.found


def field(key, label, value, quote=None, kind="number", box=None):
    return Field(key, label, value, kind, quote, box)


def marks(values=("21", "24", "27", "72"), **changes):
    names = ("Physics", "History", "Biology", "Total")
    fields = [replace(field(n.lower(), f"{n} marks", v, f"{n} {most} {v}"), column="Marks") for n, v, most in zip(names, values, (50, 50, 40, 140))]
    fields = [changes.get(f.key, f) for f in fields]
    return Reading("Test", "", tuple(fields), (Relation("sum", tuple(f.key for f in fields)),))


def by_label(report):
    return {f["label"]: f for f in report["findings"]}


def step(finding, tool="second_reader"):
    return next(s for s in finding["steps"] if s["tool"] == tool)


# --- the tool itself ---

def test_starting_the_app_does_not_load_the_tool():
    # numpy may be there: with Patram's saved answers, the tilt of the sample pages is measured at the start.
    code = "import sys, kasauti.app; sys.exit(any(m in sys.modules for m in ('rapidocr', 'onnxruntime', 'cv2')))"
    assert subprocess.run([sys.executable, "-c", code], cwd=ROOT).returncode == 0


@pytest.mark.parametrize("gone", ["rapidocr", "onnxruntime"])
def test_a_missing_tool_is_reported_and_the_engine_still_works(monkeypatch, document, gone):
    real = ocr.util.find_spec
    monkeypatch.setattr(ocr.util, "find_spec", lambda name: None if name == gone else real(name))
    with pytest.raises(OcrUnavailable, match="not installed"):
        RapidOcr().words(document.image)
    without = investigate(document, FakeReader(marks()))
    report = investigate(document, FakeReader(marks()), ocr=RapidOcr())
    assert [(f["status"], f["reason"]) for f in report["findings"]] == [(f["status"], f["reason"]) for f in without["findings"]]
    assert all(step(f)["result"] == "cannot_tell" for f in report["findings"])


def test_a_missing_model_file_is_never_downloaded(monkeypatch, document):
    monkeypatch.setitem(ocr.MODELS, "Rec", "not_there.onnx")
    with pytest.raises(OcrUnavailable, match="not installed completely"):
        RapidOcr().words(document.image)


def test_the_tool_needs_no_network(monkeypatch):
    def refuse(*_):
        raise AssertionError("network used")
    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    with Image.open(ROOT / "test_documents" / "3_marks_clear.png") as image:
        texts = [w.text for w in RapidOcr(60).words(image)]
    assert {"Asha", "Verma", "21", "24", "27", "72"} <= set(texts)


def test_an_empty_page_has_no_words(document):
    blank = Document.from_bytes("blank.png", png((600, 600)))
    assert OncePerPage().words(blank.image) == []
    report = investigate(blank, FakeReader(marks()), ocr=OncePerPage())
    assert {step(f)["result"] for f in report["findings"]} == {"cannot_tell"}
    assert all(p["box"] is None for f in report["findings"] for p in f["proof"])


def test_a_slow_page_is_given_up(monkeypatch, document):
    tool = RapidOcr(0.05)
    monkeypatch.setattr(tool, "_read", lambda image: time.sleep(0.5))
    started = time.monotonic()
    report = investigate(document, FakeReader(marks()), ocr=tool)
    assert time.monotonic() - started < 0.4
    assert {(s["result"], s["detail"]) for s in map(step, report["findings"])} == {("cannot_tell", "The outside reader took too long.")}


def test_a_crash_in_the_tool_does_not_stop_the_investigation(monkeypatch, document):
    tool = RapidOcr()
    monkeypatch.setattr(tool, "_read", lambda image: 1 / 0)
    report = investigate(document, FakeReader(marks()), ocr=tool)
    assert "could not read this page" in step(report["findings"][0])["detail"]


@pytest.mark.parametrize("angle", [0, 6, -6])
def test_a_tilted_page_gives_the_right_places(angle):
    with Image.open(ROOT / "test_documents" / "3_marks_clear.png") as image:
        turned = image.convert("RGB").rotate(angle, expand=True, fillcolor="white")
    layout = Layout(OncePerPage().words(turned))
    boxes = []
    for section, most, mark in (("A", 30, "21"), ("B", 35, "24"), ("C", 35, "27")):
        place = layout.find(field("x", f"Section {section} marks", mark, f"Section {section} {most} {mark}"))
        assert place.certain and place.same and place.text == mark
        boxes.append(place.box)
    assert boxes[0][3] < boxes[1][1] and boxes[1][3] < boxes[2][1]  # one below the other
    wrong = layout.find(field("x", "Section B marks", "29", "Section B 35 29"))
    assert wrong.certain and not wrong.same and wrong.text == "24" and wrong.box == boxes[1]


def test_a_label_and_value_without_a_space_become_two_words():
    def characters(text):
        return [(c, 0.9, [[i, 0], [i + 1, 0], [i + 1, 9], [i, 9]]) for i, c in enumerate(text)]
    corners = [[0, 0], [20, 0], [20, 9], [0, 9]]
    found = make_words([("Total:72", characters("Total:72")), ("10:30", characters("10:30"))], [corners] * 2, (100, 100))
    assert [w.text for w in found] == ["Total:", "72", "10:30"]
    assert found[1].box[0] == 0.06


# --- places ---

def test_a_repeated_value_has_no_place_unless_the_quote_or_label_settles_it():
    layout = Layout(page(*MARKS))
    assert layout.find(field("x", "Amount", "50")) is None
    by_quote = layout.find(field("x", "Maximum", "50", "History 50 24"))
    assert layout.find(field("x", "Amount", "50", "History 50 24")) is None  # this column holds the maximums
    by_name = layout.find(field("x", "History max", "50"))
    assert by_quote.certain and by_quote == by_name and by_quote.box[1] == 0.04


def test_a_value_only_found_by_its_text_is_not_certain():
    place = Layout(page("Registered under NI-20418")).find(field("x", "Certificate", "NI-20418", kind="id"))
    assert place.box and not place.certain


def test_a_short_value_is_not_placed_by_its_text_alone():
    assert Layout(page("Pages 7")).find(field("x", "Question two", "7")) is None


def test_a_quote_and_label_that_disagree_are_not_certain():
    """In one stream of text the first value follows the last heading, so the quote points to the wrong cell."""
    layout = Layout(page("Start End Used", "8478 8732 254"))
    right = layout.find(field("x", "Used", "254", "Used 254"))
    assert right.text == "254" and not right.certain
    assert layout.find(field("x", "Used", "8479", "Used 8479")) is None


def test_text_unlike_the_value_is_not_its_place():
    layout = Layout(page("Class teacher SPECIMEN page"))
    assert layout.find(field("x", "Class teacher", "Rohan Varma", "Class teacher Rohan Varma", "name")) is None


def test_no_words_and_no_value_have_no_place():
    assert Layout([]).find(field("x", "Total", "72")) is None
    assert Layout(page(*MARKS)).find(field("x", "Total", None)) is None


@pytest.mark.parametrize("a, b, slip", [("24", "29", True), ("7", "1", True), ("24", "24", False), ("24", "249", False),
                                        ("38500", "738500", False), ("sharma", "sharna", True), ("24", "97", False)])
def test_one_slip_apart(a, b, slip):
    assert one_slip_apart(a, b) is slip


# --- the second reader inside the engine ---

def test_the_page_is_read_once_and_only_when_needed(document):
    tool = FakeOcr(page(*MARKS))
    investigate(document, CloseUp(marks(("21", "29", "27", "72"))), ocr=tool)
    assert tool.pages == 1
    investigate(document, FakeReader(make_reading({"a": None})), ocr=tool)
    investigate(document, FakeReader(None), ocr=tool)
    assert tool.pages == 1


def test_agreement_counts_only_together_with_a_close_up(document):
    reading = Reading("Test", "", (replace(field("t", "Total marks", "72", "Total 140 72"), column="Marks"),))
    tool = FakeOcr(page(*MARKS))
    good = investigate(document, OnPage(reading, *MARKS), ocr=tool)["findings"][0]
    assert (good["status"], good["independently_checked"]) == ("accept", True) and step(good)["confirms"]
    for close_up in (None, "77", "<heavy_blur>72</heavy_blur>", "<illegible_partial>77</illegible_partial>", "72 27"):  # partly unclear: test_close_ups.py
        reader = OnPage(reading, *MARKS)
        reader.shown = lambda box: close_up
        assert investigate(document, reader, ocr=tool)["findings"][0]["status"] == "review"


def test_an_uncertain_place_is_never_accepted(document):
    reading = Reading("Test", "", (field("n", "Certificate", "NI-20418", "No. NI-20418", "id"),))
    report = investigate(document, FakeReader(reading), ocr=FakeOcr(page("Registered under NI-20418")))
    assert report["findings"][0]["status"] == "review" and step(report["findings"][0])["result"] == "cannot_tell"


def test_a_wrong_digit_leads_to_review(document):
    reading = Reading("Test", "", (field("t", "Total marks", "77", "Total 140 77"),))
    found = investigate(document, FakeReader(reading), ocr=FakeOcr(page(*MARKS)))["findings"][0]
    assert (found["status"], found["outcome"], found["answer"]) == ("review", "problem", "77")
    assert found["action"] == "Check on the paper whether Total marks is 77 or 72." and found["suggestion"] is None


@pytest.mark.parametrize("value", ["72", "77"])
def test_a_reading_the_tool_is_unsure_of_says_nothing(document, value):
    reading = Reading("Test", "", (field("t", "Total marks", value, f"Total 140 {value}"),))
    found = investigate(document, FakeReader(reading), ocr=FakeOcr(page(*MARKS, sure=0.6)))["findings"][0]
    assert found["outcome"] == "unchecked" and step(found)["result"] == "cannot_tell"


def test_the_tool_never_supplies_an_answer(document):
    reading = Reading("Test", "", (field("t", "Total marks", None, "Total 140 72"), field("p", "Physics marks", "21")))
    found = by_label(investigate(document, FakeReader(reading), ocr=FakeOcr(page(*MARKS))))["Total marks"]
    assert found["status"] == "abstain" and found["answer"] is None


# --- positions from the tool ---

def test_places_found_by_the_tool_let_a_real_sum_confirm(document):
    report = investigate(document, OnPage(marks(), *MARKS), ocr=FakeOcr(page(*MARKS)))
    assert {f["status"] for f in report["findings"]} == {"accept"}
    assert by_label(report)["History marks"]["proof"][0]["box"] == [0.1, 0.04, 0.14, 0.052]
    assert "outside reader found its position" in step(report["findings"][0], "find_proof")["detail"]


def test_a_sum_does_not_confirm_when_one_print_is_listed_twice(document):
    """The page says 36 once. Listed twice, it seems to add up to the total."""
    rows = ["Physics 50 36", "Total 140 72"]
    twice = (field("a", "Physics marks", "36", "Physics 50 36"), field("b", "Physics marks", "36", "Physics 50 36"),
             field("t", "Total marks", "72", "Total 140 72"))
    report = investigate(document, OnPage(Reading("", "", twice, (Relation("sum", ("a", "b", "t")),)), *rows), ocr=FakeOcr(page(*rows)))
    assert {f["status"] for f in report["findings"]} == {"review"}


def test_a_sum_does_not_confirm_when_a_place_is_a_guess(document):
    """Nothing but its text places the second value, so it may be the first one read again."""
    rows = ["Fee 100000", "Charge 100000", "Total 200000"]
    for quote, status in (("Charge 100000", "accept"), (None, "review")):
        fields = (field("a", "Fee", "100000", "Fee 100000"), field("b", "Charge" if quote else "Other", "100000", quote),
                  field("t", "Total", "200000", "Total 200000"))
        report = investigate(document, OnPage(Reading("", "", fields, (Relation("sum", ("a", "b", "t")),)), *rows),
                             ocr=FakeOcr(page(*rows)))
        added = [step for step in by_label(report)["Total"]["steps"] if step["tool"] == "check_logic"]
        assert any(step["confirms"] for step in added) is (status == "accept")


def test_boxes_from_two_sources_do_not_prove_two_places(document):
    """Patram's box for the one printed 36 is a little off. The tool's exact box for it must not look like another 36."""
    rows = ["Physics 50 36", "Total 140 72"]
    fields = (field("a", "Physics marks", "36", "Physics 50 36", box=(0.1, 0.03, 0.14, 0.042)),
              field("b", "Physics marks", "36", "Physics 50 36"), field("t", "Total marks", "72", "Total 140 72"))
    report = investigate(document, OnPage(Reading("", "", fields, (Relation("sum", ("a", "b", "t")),)), *rows), ocr=FakeOcr(page(*rows)))
    assert {f["status"] for f in report["findings"]} == {"review"}


def test_one_place_read_twice_does_not_confirm_two_mentions(document):
    fields = (field("a", "Name", "Asha Verma", "Name Asha Verma", "name"), field("b", "Name", "Asha Verma", "Name Asha Verma", "name"))
    same = (Relation("same", ("a", "b")),)
    once = investigate(document, OnPage(Reading("", "", fields, same), "Name Asha Verma"), ocr=FakeOcr(page("Name Asha Verma")))
    assert {f["status"] for f in once["findings"]} == {"review"}


def test_patrams_own_box_is_kept(document):
    own = (0.5, 0.5, 0.6, 0.6)
    reading = Reading("", "", (field("t", "Total marks", "72", "Total 140 72", box=own),))
    found = investigate(document, FakeReader(reading), ocr=FakeOcr(page(*MARKS)))["findings"][0]
    assert found["proof"][0]["box"] == list(own)


def test_a_place_found_by_the_tool_makes_a_blind_close_up_and_repair_possible(document):
    reader = CloseUp(marks(("21", "29", "27", "72")))
    found = by_label(investigate(document, reader, ocr=FakeOcr(page(*MARKS))))["History marks"]
    assert len(reader.requests) == 4
    assert found["suggestion"] == {"target": "History marks", "from": "29", "to": "24"}
    assert found["answer"] == "29" and found["status"] == "review"


# --- settings and samples ---

@pytest.mark.parametrize("name", list(app.SAMPLES))
def test_the_tool_finds_no_new_problem_in_the_samples(name):
    sample = app.SAMPLES[name]
    document = app.load_image(sample.image.name, sample.image.read_bytes())
    rows = app.load_records(sample.records.read_bytes()) if sample.records else None

    def shown(tool):
        report = investigate(document, app.StandInReader(), records=rows, ocr=tool)
        return [(f["label"], f["cause"], f["suggestion"], f["conflict"]) for f in report["findings"] if f["outcome"] == "problem"]
    assert shown(OncePerPage()) == shown(None)


def test_the_tool_sees_the_real_mark_on_the_blurred_sample():
    sample = app.SAMPLES["marks_blurred"]
    document = app.load_image(sample.image.name, sample.image.read_bytes())
    found = by_label(investigate(document, app.StandInReader(), ocr=OncePerPage()))["Section B marks"]
    assert step(found)["detail"] == "An outside reader reads 24, not 29."
