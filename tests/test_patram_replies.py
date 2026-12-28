"""The engine against what Patram really wrote on the GPU (gpu/patram_probe_results.json and gpu/patram_probe2_results.json).

Where a test needs a reply that was never recorded, it says so. Nothing here is a result.
"""
import io
import json

import pytest
from conftest import FakeReader, OncePerPage, letters, png
from fastapi.testclient import TestClient
from PIL import Image

from evaluation import run_calls
from kasauti import app, recorded, tools
from kasauti.investigator import MAX_CLOSE_UPS, NOT_COMPLETE, investigate
from kasauti.lines import parse_lines
from kasauti.links import find_links
from kasauti.models import Document, Field, Reading, Relation, pixel_hash
from kasauti.ink import written_at
from kasauti.readers import (RULES, POINT_PROMPT, READ_PROMPT, REGION_PROMPT, SPELL_PROMPT, LiveReader, ReaderError, close_up,
                             parse_point, parse_reading)
from kasauti.records import Record
from kasauti.straighten import level_copy
from kasauti.samples import ROOT, SAMPLES

FIRST, SECOND = (json.loads((ROOT / "gpu" / name).read_text())["results"] for name in ("patram_probe_results.json", "patram_probe2_results.json"))


def real(test, image, probe=SECOND):
    found, = (r for r in probe if r["test"] == test and r["image"].startswith(image))
    return found.get("reply", found.get("answer"))


def value_in(reply):
    return json.loads(reply)["value"]


def sample(name):
    return app.load_image(name, SAMPLES[name].image.read_bytes())


class Replies(LiveReader):
    """The live reader with fixed replies. small(kind, box) gives the text of a close-up; a name is spelled."""
    def __init__(self, page, small, cut_off=False):
        self.page, self.small, self.cut_off, self.asked = page, small, cut_off, []

    def _ask(self, image, prompt, max_tokens):
        self.asked.append(prompt)
        return (self.page, self.cut_off) if prompt == READ_PROMPT else ("?", False)

    def read_region(self, document, box, kind):
        self.asked.append(kind)
        return self.small(kind, box)

    def spell(self, document, box):
        self.asked.append("spell")
        return self.small("name", box)


def by_label(report):
    return {f["label"]: f for f in report["findings"]}


# --- numbers from one reading are not independent ---

WRONG = json.loads(real("degraded", "3_marks_clear_120px", FIRST))  # the page says 21, 24, 27 and 72
WRONG_PAGE = "Section | Marks given\n" + "\n".join(f"{name} | {mark}" for name, mark in WRONG.items())
NOTHING = value_in(real("alone", "marks_120_row0"))


@pytest.mark.parametrize("alone", ["nothing", "the truth", "error"])
def test_balanced_wrong_marks_are_not_accepted(alone):
    """Patram gave 27, 24, 27 and a total of 78, which fits. OCR is left out, so nothing else could catch it."""
    assert list(WRONG.values()) == [27, 24, 27, 78]
    reading = parse_reading(WRONG_PAGE)
    placed = tuple(Field(f.key, f.label, f.value, f.kind, f.quote, (0.6, y, 0.7, y + 0.03)) for f, y in zip(reading.fields, (0.46, 0.52, 0.59, 0.65)))

    def small(kind, box):
        if alone == "error":
            raise ReaderError("down")
        return NOTHING if alone == "nothing" else {0.46: "21", 0.52: "24", 0.59: "27", 0.65: "72"}[box[1]]
    reader = Replies("", small)
    reader.read = lambda document: Reading(reading.type, "", placed)
    report = investigate(sample("marks_clear"), reader)
    assert reader.asked == ["number"] * 4 and report["counts"]["accept"] == 0
    assert any("27 + 24 + 27 = 78" in s["detail"] for f in report["findings"] for s in f["steps"])
    assert not any(s["confirms"] for f in report["findings"] for s in f["steps"])
    if alone != "the truth":  # then the close-up itself says that 78 is wrong
        assert "not independently checked" in by_label(report)["Total"]["reason"]


def test_the_real_reply_for_the_clear_sheet_is_accepted_with_the_real_close_ups():
    rows = {n: value_in(real("alone", f"marks_None_row{n}")) for n in range(4)}

    def small(kind, box):
        if kind == "name":
            return "A s h a V e r m a"  # not recorded
        return rows.get(round((box[1] - 0.46) / 0.065)) if box[0] > 0.5 else None
    report = investigate(sample("marks_clear"), Replies(real("read_lines", "3_marks_clear"), small), ocr=OncePerPage())
    found = by_label(report)
    for label in ("Section A", "Section B", "Section C", "Total"):
        assert found[f"{label}, Marks given"]["status"] == "accept"
        assert found[f"{label}, Maximum"]["status"] == "review"  # these add up to 100 too, but were not read alone here
    assert found["Student"]["status"] == "accept"  # spelled alike, and the text reader agrees


@pytest.mark.parametrize("size", [160, 120])
def test_invented_certificate_details_are_never_accepted(size):
    reply = real("blurred_lines", f"1_certificate_problem.png_{size}")
    image = sample("certificate_problem").image
    blurred = io.BytesIO()
    image.resize((size, size)).resize(image.size).save(blurred, "PNG")
    for tool in (None, OncePerPage()):
        report = investigate(Document.from_bytes("x.png", blurred.getvalue()), Replies(reply, lambda *_: NOTHING), ocr=tool)
        invented = [f for f in report["findings"] if f["answer"] in ("01 May 2005", "51-000000", "01 May 2000", "123456789")]
        assert len(invented) == 2 and report["counts"]["accept"] == 0


# --- names ---

GREETING, ADDRESS = real("spelling_letters", "greeting"), real("spelling_letters", "address")


@pytest.mark.parametrize("tool", [None, "ocr"])
def test_a_repaired_name_is_found_by_spelling(tool):
    """The letter says Sharma, then Sharna. Patram read Sharma twice, and spelled the second one correctly."""
    page = real("read_lines", "5_letter_problem")
    assert "Sharna" not in page and GREETING == "R a h u l S h a r n a"
    reader = Replies(page, lambda kind, box: (GREETING if 0.3 < box[1] < 0.5 else ADDRESS if box[1] < 0.3 else "K a v i t a R a o") if kind == "name" else None)
    reader.point = lambda document, label, kind: {"To": (0.14, 0.22), "Dear": (0.242, 0.391)}.get(label)  # as in the probe
    report = investigate(sample("letter_problem"), reader, ocr=OncePerPage() if tool else None)
    assert by_label(report)["Date"]["outcome"] == "unchecked"  # "The last date to confirm" is not the place of this date
    found = by_label(report)["To"]
    assert (found["status"], found["outcome"]) == ("review", "problem") and set(found["field_keys"]) == {"to", "dear"}
    assert (found["conflict"]["left"], found["conflict"]["right"]) == ("Mr. Rahul Sharma", "Mr. Rahul Sharna")
    dates = by_label(report)["Reply by"]
    assert (dates["conflict"]["left"], dates["conflict"]["right"]) == ("28 August 2025", "25 August 2025")


@pytest.mark.parametrize("spelled, result, text", [
    (ADDRESS, "agrees", "Mr. Rahul Sharma"), ("R-a-h-u-l S-h-a-r-m-a", "agrees", "Mr. Rahul Sharma"),
    (GREETING, "disagrees", "Mr. Rahul Sharna"), ("R a h u l S h a r m a a", "disagrees", "Mr. Rahul Sharmaa"),
    (value_in(real("spelling", "greeting")), "cannot_tell", None),  # written as a whole, so its spelling may be repaired
    ("R a h u l S h ? r m a", "cannot_tell", None), (NOTHING, "cannot_tell", None), (None, "cannot_tell", None),
])
def test_spelling_letter_by_letter(document, spelled, result, text):
    field = Field("a", "Name", "Mr. Rahul Sharma", "name", "", (0, 0, 1, 1), "ocr")
    check, shown = tools.spell(Replies("", lambda *_: spelled), document, field)
    assert (check.result, shown) == (result, text)


def test_a_name_that_was_spelled_differently_does_not_let_the_typed_file_confirm(document):
    fields = tuple(Field(k, k, v, kind, f"{k} {v}", (0.1, y, 0.3, y + 0.02)) for k, v, kind, y in (
        ("name", "Rahul Sharma", "name", 0.1), ("roll_number", "14", "id", 0.2), ("total_marks", "72", "number", 0.3)))
    records = [Record("14", "Rahul Sharma", "72")]
    good = investigate(document, FakeReader(Reading("", "", fields)), records=records)
    assert good["counts"]["accept"] == 3
    for wrong in ({"name": "Rahul Sharna"}, {"roll_number": "19"}):
        assert investigate(document, FakeReader(Reading("", "", fields), wrong), records=records)["counts"]["accept"] == 0
    blurred = tuple(Field(**f.__dict__ | {"unclear": f.key == "total_marks"}) for f in fields)
    assert by_label(investigate(document, FakeReader(Reading("", "", blurred)), records=records))["total_marks"]["status"] == "review"


# --- Patram's marks for unclear text ---

@pytest.mark.parametrize("written, value", [
    (value_in(real("closeup", "crop0_4_marks_blurred", FIRST)), "24"), ("<partial_blur>24</partial_blur>", "24"),
    ("<heavy_blur>", None), (NOTHING, None), ("<illegible_partial>2", "2"),
])
def test_unclear_text_is_kept_but_never_confirms_and_its_marks_are_never_shown(document, written, value):
    reading = parse_reading(f"Section A | 21\nSection B | {written}\nSection C | 27\nTotal | 72")
    field = reading.fields[1]
    assert (field.value, field.unclear) == (value, True)
    placed = tuple(Field(**f.__dict__ | {"box": (0.1, n / 10, 0.2, n / 10 + 0.03)}) for n, f in enumerate(reading.fields))
    report = investigate(document, FakeReader(Reading("Mark sheet", "", placed)))
    assert report["counts"]["accept"] == 0 and "<" not in json.dumps(report)
    found = by_label(report)["Section B"]
    assert (found["status"], found["answer"]) == (("review", value) if value else ("abstain", None))
    assert [f["label"] for f in report["findings"] if f["unclear"]] == ["Section B"]
    assert all(f["outcome"] != "problem" for f in report["findings"])


# --- the plain lines ---

def test_every_real_reply_gives_its_details():
    found = {f.key: f.value for f in parse_reading(real("read_lines", "3_marks_clear")).fields}
    assert found["section_b_maximum"] == "35" and found["section_b_marks_given"] == "24" and found["total_marks"] == "72"
    letter = {f.label: (f.value, f.kind) for f in parse_reading(real("read_lines", "dev_1")).fields}
    assert letter["Reply by"] == letter["Replies close on"] == ("26 June 2025", "date")
    assert letter["Fee"] == letter["Amount to pay"] == ("3850.00", "number") and letter["Addressed to"] == ("Ms. Ishita Rathore", "name")
    sideways = {f.key: f.value for f in parse_reading(real("read_lines", "dev_2")).fields}
    assert (sideways["q4_full_marks"], sideways["q4_marks"], sideways["total_marks"]) == ("20", "18", "57")


def test_a_table_that_cannot_be_put_together_has_no_total_and_is_not_called_complete():
    lines = [x for x in real("read_lines", "dev_2").split("\n") if x != "15 | 8"]
    reading = parse_reading("\n".join(lines))
    assert reading.incomplete and "total_marks" not in {f.key for f in reading.fields}


def test_untidy_replies():
    reading = parse_lines("```\nHere is the page:\nName | Asha\n\nFee | 20\nFee | 20\n|---|---|\n| Roll no | 7 |\nTotal: 40\nno label here\nSeat | ?\n```")
    assert [(f.key, f.value, f.kind) for f in reading.fields] == [
        ("name", "Asha", "name"), ("fee", "20", "number"), ("fee_2", "20", "number"), ("roll_number", "7", "id"),
        ("total_marks", "40", "number"), ("seat", None, "text")]
    assert not reading.incomplete


def test_a_reply_that_was_cut_off_keeps_its_complete_details(document):
    whole = real("read_lines", "3_marks_clear")
    cut = whole[:whole.index("Section C | 35 | 27") + len("Section C | 35 | 2")]
    reading = parse_reading(cut, cut_off=True)
    assert reading.incomplete and [f.value for f in reading.fields][-1] == "24"  # half a line is not a detail
    report = investigate(document, Replies(cut, lambda *_: None, cut_off=True))
    assert report["document"]["complete"] is False
    assert by_label(report)["Rest of the document"]["reason"] == NOT_COMPLETE
    assert investigate(document, Replies(whole, lambda *_: None))["document"]["complete"] is True
    # A missing part must not look like a wrong total.
    report = investigate(document, Replies("A | 20\nB | 30\nTotal | 90\nA | 20\nB | 3", lambda *_: None, cut_off=True))
    assert all(f["outcome"] != "problem" for f in report["findings"])
    # Only complete lines count: with none, there is no answer at all.
    nothing = parse_reading("Total | 7", cut_off=True)
    assert nothing.fields == () and nothing.incomplete


# --- links ---

def links(text):
    reading = parse_reading(text)
    return {(r.type, r.keys): r.sure for r in find_links(reading.type, reading.fields)}


def test_links_of_the_real_replies():
    slip = links(real("read_lines", "dev_0"))
    # Two tables side by side, given row by row. Which column a row belongs to is not printed, so these are not certain.
    assert slip[("sum", ("basic_pay", "house_rent", "travel", "night_duty", "total_earnings"))] is False
    assert slip[("sum", ("provident_fund", "income_tax", "uniform", "taken_off"))] is False and slip[("same", ("staff_member", "account_name"))]
    certificate = links(real("read_lines", "dev_4"))
    assert certificate[("age", ("date_of_birth", "course_completion_date"))]
    bill = links(real("read_lines", "dev_3"))
    assert bill[("order", ("period_from", "period_to"))] and bill[("same", ("amount_to_be_paid", "to_pay"))]
    assert links(real("read_lines", "3_marks_clear"))[("max", ("section_b_marks_given", "section_b_maximum"))]


def test_an_uncertain_link_is_never_called_a_problem(document):
    reading = parse_reading("Previous balance | 500\nTea | 20\nRice | 30\nTotal | 50.50\nCertificate\nBorn on | 1 May 2015\nPassed on | 1 May 2021")
    made = find_links(reading.type, reading.fields)
    assert any(not r.sure for r in made)
    fields = {f.key: f for f in reading.fields}
    for relation in made:
        if not relation.sure:
            assert tools.check_relation(relation, fields).result == "cannot_tell"


# --- positions ---

def test_points():
    assert parse_point(real("point", "5_letter_problem", FIRST)) == (0.242, 0.391)
    assert parse_point(real("points", "3_marks_clear")) is None  # several points come back in another order
    for bad in ("?", "", '<points coords="1 1 640">x</points>', '<points coords="1 1 1640 541">x</points>', '<points coords="1 1 . 5">x</points>'):
        assert parse_point(bad) is None


@pytest.mark.parametrize("name, image, label, truth", [
    ("marks_clear", "3_marks_clear", "marks given for Section B", (610, 521, 660, 557)), ("marks_clear", "3_marks_clear", "total marks", (610, 651, 656, 687))])
def test_a_real_point_leads_to_the_writing_of_one_value(name, image, label, truth):
    """Without OCR. The box holds the value and nothing else."""
    reply, = (r["answer"] for r in FIRST if r["test"] == "point" and r["image"].startswith(image) and f">{label}<" in r["answer"])
    left, top, right, bottom = (v * 1000 for v in written_at(sample(name).image, parse_point(reply)))
    assert left < (truth[0] + truth[2]) / 2 < right and top < (truth[1] + truth[3]) / 2 < bottom
    assert truth[0] - 25 < left and right < truth[2] + 25 and truth[1] - 20 < top and bottom < truth[3] + 20


def test_a_point_is_asked_for_only_without_ocr_and_never_with_the_value(document):
    fields = (Field("a", "Total", "72", "number", "Total 72"), Field("roll_number", "No. 14", "14", "id", "No. 14"))
    reader = FakeReader(Reading("", "", fields, (Relation("same", ("a", "roll_number")),)))
    report = investigate(document, reader)
    assert reader.pointed == [("Total", "number")] or reader.pointed == []
    assert all("14" not in label for label, _ in reader.pointed) and report["counts"]["accept"] == 0


def test_a_different_value_beside_a_point_proves_nothing(document):
    field = Field("a", "Total", "72", "number", "Total 72", (0.48, 0.49, 0.6, 0.51), "point")
    check, _ = tools.zoom_in(Replies("", lambda *_: "85"), document, field)
    assert check.result == "cannot_tell" and not check.confirms


def test_no_question_tells_patram_an_answer():
    for prompt in (REGION_PROMPT % "number", SPELL_PROMPT, POINT_PROMPT % ("number", "Total")):
        assert not any(c.isdigit() for c in prompt)
    asked = {r["prompt"] for r in SECOND}
    assert {SPELL_PROMPT, REGION_PROMPT % "number"} <= asked  # exactly the wording that was tried
    assert READ_PROMPT.startswith(RULES) and "%s" not in READ_PROMPT


def test_the_number_of_calls_for_one_document_is_limited(document):
    page = "\n".join(f"Item {n} | {n}.50" for n in range(1, 60)) + "\nTotal | 1799.50"
    reader = Replies(page, lambda *_: None)
    investigate(document, reader)
    assert len(reader.asked) == 1 + MAX_CLOSE_UPS


# --- photos that lie on their side ---

def photo(orientation, broken=False):
    upright = Image.open(ROOT / "test_documents" / "3_marks_clear.png").convert("RGB").crop((0, 0, 1000, 700))
    turned = upright.transpose({6: Image.Transpose.ROTATE_90, 3: Image.Transpose.ROTATE_180, 1: None}[orientation]) if orientation != 1 else upright
    exif = Image.Exif()
    exif[0x0112] = orientation
    data = io.BytesIO()
    turned.save(data, "JPEG", quality=95, exif=b"Exif\0\0broken" if broken else exif)
    return data.getvalue(), upright


@pytest.mark.parametrize("orientation", [1, 3, 6])
def test_a_photo_is_turned_before_anything_else(orientation):
    data, upright = photo(orientation)
    document = app.load_image("p.jpg", data)
    assert document.image.size == (1000, 700) and "Total" in [w.text for w in OncePerPage().words(document.image)]
    spot = close_up(document.image, (0.61, 0.744, 0.66, 0.796))
    assert OncePerPage().words(spot) and "24" in [w.text for w in OncePerPage().words(spot)]
    client = TestClient(app.create_app(app.StandInReader(), ocr=OncePerPage()))
    shown = client.post("/api/investigate", files={"file": ("p.jpg", data)}).json()["document"]
    assert (shown["width"], shown["height"]) == (1000, 700)


def test_a_damaged_note_about_turning_does_not_stop_a_photo():
    assert app.load_image("p.jpg", photo(1, broken=True)[0]).image.size == (1000, 700)


# --- saved answers for the samples ---

def saved(folder, revision=recorded.REVISION, pages=5):
    """Not real: made only inside this test's temporary folder."""
    path = folder / "recorded.jsonl"
    recorded.save([{"image": pixel_hash(level_copy(sample(name).image)), "prompt": READ_PROMPT, "reply": "Total | 72", "cut_off": False,
                    "sample": 0, "revision": revision} for name in list(SAMPLES)[:pages]], path)
    return path


def test_samples_stay_in_stand_in_mode_without_all_real_saved_answers(tmp_path, monkeypatch):
    monkeypatch.delenv("PATRAM_URL", raising=False)
    path = saved(tmp_path)
    assert recorded.load(path)
    whole = path.read_text().splitlines()
    for lines in (whole[1:],                       # readings alone, without the word of calls.py that nothing is missing
                  whole[:-1], ["{broken"], []):    # a lost reply, a damaged file, an empty file
        path.write_text("\n".join(lines))
        assert recorded.load(path) is None
    assert recorded.load(tmp_path / "none") is None
    assert recorded.load(saved(tmp_path, pages=4)) is None and recorded.load(saved(tmp_path, revision="SIMULATED")) is None
    path = saved(tmp_path)
    monkeypatch.setattr(recorded, "engine", lambda: "another engine, which may need other close-ups")
    assert recorded.load(path) is None
    if not recorded.FILE.exists():
        assert app.reader_from_environment().mode == "standin"


def test_saved_answers_are_used_only_for_what_was_asked(tmp_path, document):
    reader = recorded.load(saved(tmp_path))
    report = investigate(sample("marks_clear"), reader)
    assert report["reader"]["mode"] == "recorded" and report["findings"][0]["answer"] == "72"
    assert report["counts"]["accept"] == 0
    unknown, = investigate(document, reader)["findings"]
    assert unknown["status"] == "abstain"
    assert unknown["reason"] == "Only the sample documents have saved answers, so this document could not be read."
    assert investigate(sample("marks_clear"), reader, "What is the total?")["findings"][0]["answer"] == "72"
    assert investigate(sample("marks_clear"), reader, "Who signed?")["findings"][0]["status"] == "abstain"


def test_both_ways_of_naming_a_picture_agree(document):
    assert pixel_hash(document.image) == run_calls.pixel_hash(document.image)
    assert letters("As V.") == "A s V" and png()


@pytest.mark.parametrize("page, part", [
    ("Question | Maximum | Marks\n1 | 10 | 5\n2 | 10 | 3\nTotal | 20 | 8", "question_1_marks"),
    ("Question | Marks\n1 | 5\n2 | 3\nTotal | 8", "question_1")])
def test_rows_that_are_named_only_by_a_number(page, part):
    """The handwriting forms look like this."""
    reading = parse_reading("Mark sheet\n" + page)
    found = {f.key: f.value for f in reading.fields}
    assert found[part] == "5" and found["total_marks"] == "8" and not reading.incomplete
    assert any(r.type == "sum" and r.sure and r.keys[-1] == "total_marks" for r in find_links(reading.type, reading.fields))


def test_a_tilted_sample_finds_its_saved_answer(tmp_path):
    """Patram reads a level copy of the blurred sample, so its reply is saved under other pixels than the page itself."""
    page = sample("marks_blurred")
    assert pixel_hash(level_copy(page.image)) != pixel_hash(page.image)
    report = investigate(page, recorded.load(saved(tmp_path)))
    assert report["findings"][0]["answer"] == "72"
