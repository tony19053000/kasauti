"""How a close-up is prepared, and what a "partly unclear" one is worth. The replies are Patram's real ones
(gpu/crop_compare_results.jsonl): variant 0 is the old preparation, variant 1 the one in use."""
import json

import pytest
from conftest import FakeReader
from test_the_rule import Printed, Seen, draw

from evaluation import dataset, methods
from evaluation.matcher import same_meaning
from evaluation.recordings import Call
from evaluation.run_calls import pixel_hash
from kasauti import rules, tools
from kasauti.investigator import investigate
from kasauti.models import Check, Document, Evidence, Field, Reading
from kasauti.readers import (CLOSE_UP_SHEET, REGION_KINDS, REGION_PROMPT, REGION_TOKENS, SPELL_PROMPT, SPELL_TOKENS, LiveReader,
                             ReaderError, close_up)
from kasauti.records import Record
from kasauti.samples import ROOT


@pytest.fixture(scope="module")
def areas():
    replies = {r["call"]: r["reply"] for r in map(json.loads, (ROOT / "gpu/crop_compare_results.jsonl").read_text(encoding="utf-8").splitlines())}
    found = json.loads((ROOT / "gpu/crop_compare_areas.json").read_text(encoding="utf-8"))
    return [a | {"replies": {v: replies.get(call) for v, call in a["calls"].items()}} for a in found]


class Says(LiveReader):
    """The real reader with one fixed reply."""
    def __init__(self, reply):
        self.reply = reply

    def _ask(self, image, prompt, max_tokens):
        return self.reply, False


def looked_at(area, variant, value):
    """What the engine makes of the real reply, if the first reading was this value."""
    from PIL import Image
    if area["replies"][variant] is None:  # not every old picture was asked
        return None, None
    field = Field("a", "A", value, area["kind"], value, (0, 0, 1, 1), "ocr")
    look = tools.spell if area["how"] == "spelled" else tools.zoom_in
    try:
        return look(Says(area["replies"][variant]), Document("x", "", Image.new("RGB", (9, 9))), field)
    except ReaderError:
        return None, None


def test_the_pictures_are_the_ones_that_patram_was_shown(areas):
    pages = {truth["id"]: item.document.image for truth, item in dataset.load("dev")}
    same = 0
    for a in (a for a in areas if a["page"] in pages):
        prompt, tokens = (SPELL_PROMPT, SPELL_TOKENS) if a["how"] == "spelled" else (REGION_PROMPT % REGION_KINDS.get(a["kind"], a["kind"]), REGION_TOKENS)
        assert Call(pixel_hash(close_up(pages[a["page"]], a["box"])), prompt, tokens).id == a["calls"]["1"], (a["page"], a["box"])
        same += 1
    assert same == 100


def test_a_small_close_up_is_not_blown_up():
    from PIL import Image
    page = Image.new("RGB", (1000, 1000), "white")
    page.paste((0, 0, 0), (500, 500, 540, 520))
    small, wide = close_up(page, (0.48, 0.48, 0.56, 0.54)), close_up(page, (0, 0.4, 1, 0.9))
    assert small.size == CLOSE_UP_SHEET and sum(p < 100 for p in small.convert("L").tobytes()) <= 80 * 40 * 1.05
    assert wide.size == (1000, 500)


def confident_wrong(areas, variant):
    """Clear, unmarked replies that differ from what is printed."""
    found = []
    for a in areas:
        check, text = looked_at(a, variant, a["printed"]["text"])
        printed = a["printed"]
        if check and check.result == "disagrees" and same_meaning(printed["kind"], printed["text"], text or "", printed.get("meaning"), printed.get("also", ())) == "wrong":
            found.append((a["set"], printed["text"], text))
    return found


def test_the_new_preparation_gave_no_confident_wrong_number(areas):
    old, new = ([w for w in confident_wrong(areas, v) if w[1].isdigit()] for v in "01")
    assert {("21", "20"), ("72", "22"), ("27", "20")} <= {(printed, read) for _, printed, read in old} and new == []


def test_an_area_that_nobody_can_read_gives_no_text(areas):
    unreadable = [a for a in areas if a["set"] == "unreadable"]
    assert len(unreadable) == 41
    for a in unreadable:
        check, _ = looked_at(a, "1", a["printed"]["text"])
        assert not check or check.detail != tools.PARTLY and check.result != "agrees", a


def test_every_partly_unclear_text_was_right(areas):
    partly = [a for a in areas if a["how"] == "read" and tools.partly_unclear(json.loads(a["replies"]["1"]).get("value"))]
    texts = [(a["printed"], tools.unmark(json.loads(a["replies"]["1"])["value"])[0]) for a in partly]
    assert len(partly) >= 60
    assert all(same_meaning(p["kind"], p["text"], t, p.get("meaning"), p.get("also", ())) == "right" for p, t in texts)


# --- the rule ---

@pytest.mark.parametrize("reply, partly", [
    ("<illegible_partial>24</illegible_partial>", True), ("2<illegible_partial>4</illegible_partial>", True), ("<ILLEGIBLE_PARTIAL>24</ILLEGIBLE_PARTIAL>", True),
    ("24", False), ("<illegible_complete></illegible_complete>", False), ("<illegible_partial></illegible_partial>", False),
    ("<illegible_complete>24</illegible_complete>", False), ("<heavy_blur>24</heavy_blur>", False), ("<partial_blur>24</partial_blur>", False),
    ("<illegible_partial>24</illegible_partial><heavy_blur>", False), (None, False)])
def test_what_partly_unclear_means(reply, partly):
    assert tools.partly_unclear(reply) is partly


FEE = [(100, 60, "INVOICE"), (100, 200, "Fee"), (600, 200, "24")]
PART = "<illegible_partial>{}</illegible_partial>"


def fee(close_up_reply, reading="24", ocr=None):
    reader = Printed(f"Invoice\nFee | {reading}", FEE)
    reader.shown = lambda box: close_up_reply
    return investigate(draw(FEE), reader, ocr=ocr or Seen())["findings"][0]


def test_it_counts_only_with_the_text_reader(monkeypatch):
    found = fee(PART.format("24"))
    assert found["status"] == "accept"
    assert "A close-up reads the same, but Patram marked it partly unclear. The text reader confirms it." in [s["detail"] for s in found["steps"]]
    assert fee(PART.format("24"), ocr=Seen(lambda w: w.text == "24"))["status"] == "review"
    monkeypatch.setattr(rules, "PARTLY_UNCLEAR_COUNTS", False)
    assert fee(PART.format("24"))["status"] == "review"


@pytest.mark.parametrize("reply, reading", [
    (PART.format("29"), "24"), (PART.format("24"), "29"), (PART.format("24"), PART.format("24")), ("<heavy_blur>24</heavy_blur>", "24"),
    ("<illegible_complete></illegible_complete>", "24"), (PART.format(""), "24"), (None, "24")])
def test_a_difference_or_another_mark_never_counts(reply, reading):
    assert fee(reply, reading)["status"] == "review"


def fields(**kinds):
    return tuple(Field(k, k, v, kind, f"{k} {v}", (0.1, 0.1 * n, 0.3, 0.1 * n + 0.03)) for n, (k, (v, kind)) in enumerate(kinds.items(), 1))


def test_the_typed_file_a_sum_or_a_second_mention_is_not_enough(document):
    student = fields(name=("Asha Verma", "name"), roll_number=("14", "id"), total_marks=("72", "number"))
    report = investigate(document, FakeReader(Reading("", "", student), {"total_marks": PART.format("72")}), records=[Record("14", "Asha Verma", "72")])
    assert {f["label"]: f["status"] for f in report["findings"]} == {"name": "accept", "roll_number": "accept", "total_marks": "review"}
    from kasauti.models import Relation
    marks = Reading("", "", fields(a=("30", "number"), b=("42", "number"), total=("72", "number")), (Relation("sum", ("a", "b", "total")),))
    assert investigate(document, FakeReader(marks))["counts"]["accept"] == 3
    assert investigate(document, FakeReader(marks, {"b": PART.format("42")}))["counts"]["accept"] == 0
    twice = Reading("", "", fields(day=("1 May 2024", "date"), day_again=("1 May 2024", "date")), (Relation("same", ("day", "day_again")),))
    assert investigate(document, FakeReader(twice))["counts"]["accept"] == 1
    assert investigate(document, FakeReader(twice, {"day": PART.format("1 May 2024")}))["counts"]["accept"] == 0


def test_the_other_parts_of_the_rule_still_hold():
    ocr = Check("second_reader", "agrees", "same", confirms=True)
    assert rules.partly_unclear_counts([ocr]) and not rules.partly_unclear_counts([Check("check_logic", "agrees", "sum", confirms=True)])
    good = Evidence("24", [ocr], read_alone=True, place_sure=True, label_sure=True)
    assert rules.may_accept(good) and not rules.may_accept(Evidence("24", [ocr], read_alone=True, place_sure=False, label_sure=True))


def test_the_evaluation_can_switch_it_off():
    assert "without_partly_unclear" in methods.NAMES and rules.PARTLY_UNCLEAR_COUNTS
    with methods.SWITCHES["partly_unclear"][1]():
        assert not rules.PARTLY_UNCLEAR_COUNTS
    assert rules.PARTLY_UNCLEAR_COUNTS
