"""Third independent test: a value may be confirmed only by its own place on the page and by all the parts of a sum.

The page readings here are made up (some wrong on purpose). A close-up answers with what is really printed in it, and OCR is
real. A failing test shows a real problem; do not weaken it to pass.
"""
import random
import re
from dataclasses import replace

import pytest
from conftest import FakeReader
from PIL import Image

from evaluation import dataset, simulate
from evaluation.matcher import pair_up
from evaluation.methods import Item, _value
from evaluation.ocr_words import RememberedLayout
from kasauti import investigator, tools
from kasauti.investigator import investigate
from kasauti.links import find_links
from kasauti.models import Document, Field, Reading
from kasauti.places import shared
from kasauti.readers import parse_reading
from kasauti.records import Record
from kasauti.tools import words


@pytest.fixture(scope="module")
def dev():
    return {truth["id"]: (truth, item) for truth, item in dataset.load("dev")}


class Page(FakeReader):
    """Reads the page as told, but every close-up shows what is printed there. Points are exact, or lead to `astray`."""
    def __init__(self, truth, shown=None, astray=None):
        texts = {v["id"]: v["text"] for v in truth["values"]} | (shown or {})
        super().__init__(parse_reading(simulate.lines(truth, texts)))
        fields = [f for f in self.reading.fields if f.value]
        pairs = pair_up([_value(f, "accept") for f in fields], truth["values"], truth["page_text"])
        self.true = {f.key: p.truth for f, p in zip(fields, pairs)}
        self.printed, self.astray, self.areas = {v["id"]: v for v in truth["values"]}, astray or {}, []

    def inside(self, box):
        """The printed values of which more than a third shows in this area."""
        def part(v):
            left, top, right, bottom = v["box"]
            width, height = min(right, box[2]) - max(left, box[0]), min(bottom, box[3]) - max(top, box[1])
            return max(width, 0) * max(height, 0) / ((right - left) * (bottom - top))
        return [(part(v), v) for v in self.printed.values() if part(v) > 0.33]

    def shown(self, box):
        self.areas.append(box)
        return max(self.inside(box), key=lambda x: x[0])[1]["text"] if self.inside(box) else None

    def point(self, document, label, kind):
        ids = {self.true.get(f.key) for f in self.reading.fields if f.label == label} - {None}
        if len(ids) != 1:
            return None
        id = ids.pop()
        box = self.printed[self.astray.get(id, id)]["box"]
        return (box[0] + box[2]) / 2, (box[1] + box[3]) / 2


def look(truth, item, reader, monkeypatch, typed=None):
    monkeypatch.setattr(investigator, "Layout", lambda found: item.ocr.layout)
    return investigate(item.document, reader, records=typed, ocr=item.ocr)


def wrongly_accepted(report, reader):
    fields = {f.key: f for f in reader.reading.fields}
    return [k for f in report["findings"] if f["status"] == "accept" for k in f["field_keys"] if reader.true.get(k)
            and tools.same_value(fields[k].kind, fields[k].value, reader.printed[reader.true[k]]["text"]) is False]


SHEETS = ["dev-003", "dev-006", "dev-009", "dev-015", "dev-016", "dev-021"]


@pytest.mark.parametrize("points", ["right", "astray"])
@pytest.mark.parametrize("seen", ["every row", "not the marks"])
@pytest.mark.parametrize("name", SHEETS)
def test_maximums_read_as_the_marks_are_not_accepted(dev, monkeypatch, name, seen, points):
    """Patram copies the row of the maximums into the row of the marks. It adds up, and OCR may have missed the marks."""
    truth, item = dev[name]
    printed = {v["id"]: v for v in truth["values"]}
    copy = {i: i.replace("part", "max") for i in printed if re.fullmatch(r"part\d+", i)} | {"total": "total_max"}
    reader = Page(truth, {i: printed[top]["text"] for i, top in copy.items()}, copy if points == "astray" else None)
    if seen == "not the marks":
        left = [w for w in item.ocr.layout.words if not any(shared(w.box, tuple(printed[i]["box"])) > 0 for i in copy)]
        item = Item(item.document, None, ocr=type("Seen", (), {
            "layout": RememberedLayout(left), "name": "x", "version": "x", "words": lambda self, image: left})())
    report = look(truth, item, reader, monkeypatch)
    assert wrongly_accepted(report, reader) == []


@pytest.mark.parametrize("seed", range(3))
def test_rows_that_were_swapped_or_shifted_are_not_accepted(dev, monkeypatch, seed):
    rng = random.Random(seed)
    for name in (*SHEETS, "dev-008", "dev-013", "dev-012", "dev-022", "dev-023"):
        truth, item = dev[name]
        numbers = [v for v in truth["values"] if v["kind"] == "number"]
        first = rng.randrange(len(numbers) - 1)
        a, b = numbers[first], numbers[first + 1]
        for shown in ({a["id"]: b["text"], b["id"]: a["text"]}, {a["id"]: b["text"]}):
            reader = Page(truth, shown)
            assert wrongly_accepted(look(truth, item, reader, monkeypatch), reader) == [], (name, shown)


def test_one_print_never_supports_two_details(dev, monkeypatch):
    for truth, item in dev.values():
        report = look(truth, item, Page(truth), monkeypatch)
        boxes = [(f["field_keys"], tuple(p["box"])) for f in report["findings"] for p in f["proof"] if p["box"]]
        kinds = {f.key: f.kind for f in Page(truth).reading.fields}
        numbers = [b for keys, b in boxes if kinds[keys[0]] == "number"]
        assert not [1 for i, a in enumerate(numbers) for b in numbers[i + 1:] if shared(a, b) > 0.3], truth["id"]


# --- sums ---

@pytest.mark.parametrize("parts, total", [
    ((30, 40, 50), 90), ((21, 24, 27), 51), ((35, 20, 45, 15), 80), ((45, 38, 22, 30), 83), ((12, 18, 25, 9, 14), 52), ((10, 20, 30, 40), 40)])
@pytest.mark.parametrize("kind", ["Mark sheet", "Invoice"])
def test_no_part_is_left_out_to_make_a_sum_fit(parts, total, kind):
    name = "Subject" if kind == "Mark sheet" else "Article"
    reading = parse_reading(f"{kind} |\n" + "".join(f"{name} {'ABCDE'[i]} | {v}\n" for i, v in enumerate(parts)) + f"Total | {total}")
    link, = (r for r in find_links(reading.type, reading.fields) if r.type == "sum")
    fields = {f.key: f for f in reading.fields}
    assert len(link.keys) == len(parts) + 1 and link.sure
    assert tools.check_relation(link, fields).result == "disagrees"


@pytest.mark.parametrize("lines", [
    "Physics | 40\nHistory | 50\nEnglish | ?\nTotal | 90", "English | AB\nPhysics | 40\nHistory | 50\nTotal | 90",
    "Tea | 2 | 40\nRice | 50\nOil | 1 | 30 | 20\nTotal | 90"])
def test_a_sum_with_a_part_that_cannot_be_read_or_placed_confirms_nothing(lines):
    reading = parse_reading("Mark sheet\n" + lines)
    fields = {f.key: replace(f, box=(0.1, n / 9, 0.2, n / 9 + 0.05)) for n, f in enumerate(reading.fields)}
    checks = [tools.check_relation(r, fields) for r in find_links(reading.type, reading.fields) if r.type == "sum"]
    assert checks and all(c.result == "cannot_tell" and c.doubt and not c.confirms for c in checks)  # so the total is never accepted


def test_the_total_before_the_cash_is_used_even_if_another_one_fits():
    reading = parse_reading("Total | 14.000\nGrand total | 15.400\nTunai | 50.000\nKembalian | 36.000")
    assert not [r for r in find_links(reading.type, reading.fields) if r.type == "sum" and r.keys[0] == "total" and r.keys[-1] == "tunai"]


# --- a close-up that reads something else ---

@pytest.mark.parametrize("box_from", ["reader"])  # with a point: see test_the_rule.py
def test_another_value_in_the_close_up_beats_the_typed_file(document, box_from):
    """The page says 72. Patram read 27, and by chance the typed file says 27 too."""
    fields = tuple(Field(k, k, v, kind, f"{k} {v}", (0.1, y, 0.3, y + 0.02), box_from) for k, v, kind, y in (
        ("name", "Asha Verma", "name", 0.1), ("roll_number", "14", "id", 0.2), ("total_marks", "27", "number", 0.3)))
    records = [Record("14", "Asha Verma", "27")]
    report = investigate(document, FakeReader(Reading("", "", fields), {"total_marks": "72"}), records=records)
    total = next(f for f in report["findings"] if f["label"] == "total_marks")
    assert total["status"] == "review" and "72" in total["reason"]
    same = investigate(document, FakeReader(Reading("", "", fields)), records=records)
    assert same["counts"]["accept"] == 3


# --- what a close-up and a proof show ---

def test_no_close_up_shows_a_second_value(dev, monkeypatch):
    count = 0
    for truth, item in dev.values():
        reader = Page(truth)
        look(truth, item, reader, monkeypatch)
        for area in reader.areas:
            assert len(reader.inside(area)) <= 1, (truth["id"], area)
        count += len(reader.areas)
    assert count > 200


def test_text_that_cannot_be_cut_apart_is_not_read_alone():
    from test_ocr import page
    from kasauti.places import Layout
    layout = Layout(page("Total 72"))
    total, mark = layout.words
    assert layout.alone(mark.box)[0] >= total.box[2]
    _, top, right, bottom = mark.box
    assert layout.alone((0.022, top, right, bottom)) is None  # almost half of the word before reaches into this area


def test_a_proof_box_is_only_shown_where_the_value_stands(dev, monkeypatch):
    for truth, item in dev.values():
        reader = Page(truth)
        fields = {f.key: f for f in reader.reading.fields}
        for finding in look(truth, item, reader, monkeypatch)["findings"]:
            for key, proof in zip(finding["field_keys"], finding["proof"]):
                if proof["box"] and reader.true.get(key):
                    assert shared(tuple(proof["box"]), tuple(reader.printed[reader.true[key]]["box"])) > 0.3, (truth["id"], fields[key].label)


def test_a_shorter_label_does_not_claim_a_longer_one(dev):
    """dev-020 prints "The fee is Rs. 4,700." and "Fee to bring: Rs. 4,700"."""
    layout = dev["dev-020"][1].ocr.layout
    assert not layout.find(Field("fee", "Fee", "Rs. 4,700", "number", "The fee is Rs. 4,700.")).certain
    assert layout.find(Field("b", "Fee to bring", "Rs. 4,700", "number", "Fee to bring Rs. 4,700")).certain


# --- a planted mistake that only one check sees ---

def test_an_amount_is_accepted_only_with_a_separate_source(dev, monkeypatch):
    """dev-008 prints 4 x 95 = 180. Quantity x rate sends it to a person (cross_checks.py). It is not called a mistake, because 180 fits the
    printed subtotal, so the lamps may have been sold below their rate. Without that check the sum is the separate source that accepts it. The quantity is part of no sum, so only the text reader can support it."""
    truth, item = dev["dev-008"]
    found = {f["label"]: f for f in look(truth, item, Page(truth), monkeypatch)["findings"]}
    assert "= 380" in found["LED bulb 9W, Line amount"]["reason"] and found["LED bulb 9W, Line amount"]["outcome"] == "unchecked"
    with monkeypatch.context() as m:
        m.setattr("kasauti.investigator.cross_checks.find", lambda fields, page: [])
        found = {f["label"]: f for f in look(truth, item, Page(truth), m)["findings"]}
    assert "= 2,075/-" in found["LED bulb 9W, Line amount"]["reason"] and found["LED bulb 9W, Line amount"]["status"] == "accept"
    assert {s["tool"] for s in found["LED bulb 9W, Qty"]["steps"] if s["confirms"]} <= {"second_reader"}
    for truth, item in dev.values():
        for finding in look(truth, item, Page(truth), monkeypatch)["findings"]:
            assert finding["status"] != "accept" or any(s["confirms"] for s in finding["steps"])


def test_huge_and_empty_areas_do_not_break_a_close_up():
    from kasauti.readers import close_up
    image = Image.new("RGB", (400, 300), "white")
    assert min(close_up(image, (0.5, 0.5, 0.5001, 0.5001)).size) > 0
    assert isinstance(Document("x", "", image).image, Image.Image)
