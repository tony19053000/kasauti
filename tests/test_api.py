import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from conftest import OncePerPage, png
from kasauti import app as app_module
from kasauti.app import create_app
from kasauti.readers import ReaderError
from kasauti.samples import SAMPLES
from kasauti.standin import StandInReader

client = TestClient(create_app(StandInReader(), ocr=OncePerPage()))


def post(**data):
    files = {k: data.pop(k) for k in ("file", "records") if k in data}
    return client.post("/api/investigate", data=data, files=files)


def findings(**data):
    response = post(**data)
    assert response.status_code == 200, response.text
    check_shape(response.json())
    return {f["label"]: f for f in response.json()["findings"]}


def check_shape(result):
    assert set(result) == {"id", "reader", "document", "question", "records_name", "counts", "findings",
                           "seconds"}
    assert result["id"].startswith("inv_") and set(result["reader"]) == {"name", "mode"}
    assert set(result["document"]) == {"name", "type", "summary", "width", "height", "complete"}
    assert set(result["counts"]) == {"accept", "review", "abstain"}
    assert sum(result["counts"].values()) == len(result["findings"]) > 0
    order = {"review": 0, "abstain": 1, "accept": 2}
    ranks = [(f["impact"] != "high", order[f["status"]]) for f in result["findings"]]
    assert ranks == sorted(ranks)
    for f in result["findings"]:
        assert set(f) == {"id", "label", "answer", "status", "reason", "impact", "independently_checked", "proof",
                          "conflict", "suggestion", "steps", "outcome", "action", "cause", "field_keys", "unclear"}
        assert isinstance(f["unclear"], bool)
        allowed = {"accept": ["accepted"], "abstain": ["unreadable"], "review": ["problem", "unchecked"]}
        assert f["outcome"] in allowed[f["status"]]
        # Exactly the problems say what to do and what they belong to.
        assert bool(f["action"]) is bool(f["cause"]) is (f["outcome"] == "problem")
        assert any(s["confirms"] for s in f["steps"]) or f["outcome"] != "accepted"
        assert f["impact"] in ("high", "normal") and f["reason"] and isinstance(f["independently_checked"], bool)
        assert f["conflict"] is None or set(f["conflict"]) == {"left_label", "left", "right_label", "right"}
        assert f["suggestion"] is None or set(f["suggestion"]) == {"target", "from", "to"}
        for proof in f["proof"]:
            assert set(proof) == {"source", "text", "box"}
            assert proof["box"] is None or (len(proof["box"]) == 4 and all(0 <= n <= 1 for n in proof["box"]))
        for step in f["steps"]:
            assert set(step) == {"tool", "result", "detail", "confirms", "source"}
            assert step["source"] in ("document", "typed_file")
            assert not step["confirms"] or (step["result"], step["tool"] in ("read", "find_proof", "zoom_in")) == ("agrees", False)
            assert step["tool"] in ("read", "find_proof", "check_logic", "compare", "zoom_in", "second_reader")
            assert step["result"] in ("agrees", "disagrees", "cannot_tell", "info")


def assert_error(response, status, code):
    assert (response.status_code, response.json()["error"]["code"]) == (status, code)
    assert set(response.json()) == {"error"} and response.json()["error"]["message"]


def test_health_and_samples():
    assert client.get("/api/health").json() == {"ok": True, "reader": {"name": "Sample answers", "mode": "standin"}}
    samples = client.get("/api/samples").json()["samples"]
    assert len(samples) == 5 and [s["id"] for s in samples if s["has_records"]] == ["marks_clear"]
    for sample in samples:
        assert set(sample) == {"id", "title", "description", "image_url", "has_records"}
        assert client.get(sample["image_url"]).headers["content-type"].startswith("image/")


def test_certificate_problem():
    found = findings(sample_id="certificate_problem")
    for label in ("Date of birth", "Graduation date"):
        assert (found[label]["status"], found[label]["impact"]) == ("review", "high")
        assert "age of 6" in found[label]["reason"] and found[label]["suggestion"] is None


def test_certificate_correct_claims_no_problem():
    for finding in findings(sample_id="certificate_correct").values():
        assert finding["conflict"] is None and finding["impact"] == "normal" and finding["outcome"] in ("accepted", "unchecked")
        assert all(s["result"] != "disagrees" for s in finding["steps"])


def test_marks_clear():
    found = findings(sample_id="marks_clear")
    total = found.pop("Total marks")
    assert (total["status"], total["impact"]) == ("review", "high")
    assert (total["conflict"]["left"], total["conflict"]["right"]) == ("72", "28")
    assert total["suggestion"] == {"target": "Typed file", "from": "28", "to": "72"}
    assert {f["status"] for f in found.values()} == {"accept"}


def test_marks_blurred():
    found = findings(sample_id="marks_blurred")
    assert found["Section B marks"]["suggestion"] == {"target": "Section B marks", "from": "29", "to": "24"}
    assert found["Section B marks"]["status"] == "review"
    assert [k for k, f in found.items() if f["suggestion"]] == ["Section B marks"]
    assert next(iter(found)) == "Section B marks"  # the most useful finding is first


def test_letter_problem():
    found = findings(sample_id="letter_problem")
    assert {(f["conflict"]["left"], f["conflict"]["right"]) for f in found.values() if f["conflict"]} == {
        ("Mr. Rahul Sharma", "Mr. Rahul Sharna"), ("28 August 2025", "25 August 2025")}


@pytest.mark.parametrize("sample, question, answer", [
    ("certificate_problem", "What is the date of birth?", "12 May 2015"),
    ("marks_clear", "What is Asha Verma's total?", "72"), ("marks_clear", "roll number", "14"),
    ("marks_clear", "What is the total maximum?", "100"),
    ("marks_clear", "What is the registrar's phone number?", None),
    ("marks_clear", "Is the total correct?", None), ("marks_clear", "Section?", None), ("marks_clear", "???", None),
    ("certificate_problem", "What is the registrar's date of birth?", None),
])
def test_questions(sample, question, answer):
    (finding,) = findings(sample_id=sample, question=question).values()
    assert finding["answer"] == answer and (finding["status"] == "abstain") is (answer is None)


def result(sample_id, **more):
    return post(sample_id=sample_id, **more).json()


def by_label(data):
    return {f["label"]: f for f in data["findings"]}


def step(finding, text):
    return next(s for s in finding["steps"] if text in s["detail"])


def test_typed_file_that_was_used_is_named_and_replaces_the_samples_own():
    assert result("marks_clear")["records_name"] == "3_marks_records.csv"
    assert result("certificate_correct")["records_name"] is None
    typed = b"roll_number,name,marks\n9,B,1\n14,Asha Verma,72"
    own = result("marks_clear", records=("../mine.csv", typed))
    assert own["records_name"] == "mine.csv" and by_label(own)["Total marks"]["outcome"] == "accepted"
    assert by_label(result("marks_clear"))["Total marks"]["conflict"]["right"] == "28"  # nothing was carried over


def test_sample_records():
    response = client.get("/api/samples/marks_clear/records")
    assert response.status_code == 200 and response.headers["content-type"].startswith("text/csv")
    assert response.content == SAMPLES["marks_clear"].records.read_bytes()
    assert_error(client.get("/api/samples/certificate_correct/records"), 404, "no_records")
    assert_error(client.get("/api/samples/nothing/records"), 404, "unknown_sample")


@pytest.mark.parametrize("mark, action", [
    ("28", "Change 28 to 72 in your typed file."), ("45", "Change 45 to 72 in your typed file."),
    ("", "Enter 72 in your typed file, where the mark is empty."), ("72", None), ("72.0", None),
])
def test_changed_typed_mark(mark, action):
    typed = SAMPLES["marks_clear"].records.read_text().replace("Asha Verma,28", f"Asha Verma,{mark}").encode()
    total = by_label(result("marks_clear", records=("r.csv", typed)))["Total marks"]
    assert total["action"] == action and total["outcome"] == ("problem" if action else "accepted")


def test_only_independent_evidence_confirms():
    section = by_label(result("marks_blurred"))["Section B marks"]
    assert section["answer"] == "29" and not any(s["confirms"] for s in section["steps"])
    assert step(section, "within the maximum")["result"] == "agrees"
    for finding in result("certificate_correct")["findings"]:  # a possible date confirms nothing; the text reader does
        assert {s["tool"] for s in finding["steps"] if s["confirms"]} <= {"second_reader"}
    total = by_label(result("marks_clear"))["Total marks"]
    assert step(total, "21 + 24 + 27 = 72.")["confirms"] and not step(total, "within the maximum")["confirms"]
    assert [s["source"] for s in total["steps"] if s["tool"] == "compare"] == ["typed_file"]
    assert {s["source"] for s in total["steps"] if s["tool"] != "compare"} == {"document"}


def test_corrected_misread_is_told_plainly_and_is_not_a_conflict_on_the_paper():
    found = by_label(result("marks_blurred"))
    section = found["Section B marks"]
    assert section["reason"].startswith("The first reading was 29. A closer look shows 24.")
    assert section["action"] == "Confirm on the paper that Section B marks is 24, not 29."
    problem = [f for f in found.values() if f["outcome"] == "problem"]
    assert {f["label"] for f in problem} == {"Section A marks", "Section B marks", "Section C marks", "Total marks"}
    assert len({f["cause"] for f in problem}) == 1 and {f["action"] for f in problem} == {section["action"]}
    assert all(f["conflict"] is None for f in problem)
    # Asked about on its own, a detail still names the correction that explains it.
    (alone,) = result("marks_blurred", question="section a")["findings"]
    assert alone["suggestion"] == section["suggestion"]


def test_a_misread_does_not_hide_a_wrong_typed_mark():
    typed = b"roll_number,name,marks\n9,B,1\n14,Asha Verma,28"
    found = by_label(result("marks_blurred", records=("r.csv", typed)))
    total, section = found["Total marks"], found["Section B marks"]
    assert total["cause"] != section["cause"] and total["conflict"]["right"] == "28"
    assert total["reason"] == "The paper says 72, but the typed file says 28."
    assert total["action"] == "Check on the paper whether Total marks is 72 or 28."


def test_the_letter_has_two_separate_problems():
    problems = [f for f in result("letter_problem")["findings"] if f["outcome"] == "problem"]
    assert [f["cause"] for f in problems] == ["problem_1", "problem_2"]
    assert [f["action"] for f in problems] == [
        "Find out which name is right: Mr. Rahul Sharma or Mr. Rahul Sharna.",
        "Find out which date is right: 28 August 2025 or 25 August 2025."]


def test_prepared_answers_never_sound_like_patram():
    for sample in SAMPLES:
        assert "Patram" not in str(result(sample)["findings"])


def test_sample_image_uploaded_by_hand_has_no_typed_file():
    data = SAMPLES["marks_clear"].image.read_bytes()
    assert findings(file=("mine.png", data))["Total marks"]["status"] == "accept"
    typed = b"roll_number,name,marks\n9,B,1\n14,Asha Verma,28"
    assert findings(file=("mine.png", data), records=("r.csv", typed))["Total marks"]["conflict"]["right"] == "28"


@pytest.mark.parametrize("question", ["", "What is the total?"])
def test_unknown_image_gets_no_invented_answer(question):
    (finding,) = findings(file=("../../etc/x.png", png()), question=question).values()
    assert finding["status"] == "abstain" and finding["answer"] is None
    assert finding["reason"] == "Patram is not connected yet, so this document could not be read."
    assert post(file=("../../etc/x.png", png())).json()["document"]["name"] == "x.png"


def test_bad_uploads(monkeypatch):
    gif = io.BytesIO()
    Image.new("RGB", (5, 5)).save(gif, "GIF")
    whole = png((300, 300))
    for data in (b"", b"not an image", gif.getvalue(), whole[:len(whole) // 2], b"<svg/>"):
        assert_error(post(file=("a.png", data)), 415, "not_an_image")
    assert_error(post(file=("a.png", b"0" * (15 * 1024 * 1024 + 1))), 413, "file_too_large")
    assert_error(post(file=("a.png", b"0" * (19 * 1024 * 1024))), 413, "file_too_large")
    monkeypatch.setattr(app_module, "MAX_PIXELS", 100)
    assert_error(post(file=("a.png", png())), 413, "image_too_large")


def test_bad_requests():
    assert_error(post(question="hello"), 400, "choose_one")
    assert_error(post(file=("a.png", png()), sample_id="marks_clear"), 400, "choose_one")
    assert_error(post(sample_id="../README.md"), 404, "unknown_sample")
    assert_error(post(sample_id="marks_clear", question="x" * 501), 400, "question_too_long")
    assert_error(post(sample_id="marks_clear", records=("r.csv", b"a,b\n1,2")), 400, "bad_records")
    large = post(sample_id="marks_clear", records=("r.csv", b"x" * (2 * 1024 * 1024 + 1)))
    assert_error(large, 413, "records_too_large")
    assert "typed" in large.json()["error"]["message"] and "2 MB" in large.json()["error"]["message"]
    assert_error(client.post("/api/investigate", data={"file": "text", "sample_id": "x"}), 422, "invalid_request")
    assert_error(client.get("/api/samples/..%2F..%2FREADME.md/image"), 404, "not_found")
    assert_error(client.get("/api/nothing"), 404, "not_found")
    chunked = client.post("/api/investigate", content=iter([b"x"]))
    assert_error(chunked, 411, "length_required")


def test_reader_failure_is_a_clear_error():
    class Broken(StandInReader):
        def read(self, document):
            raise ReaderError("Patram could not be reached.")

    broken = TestClient(create_app(Broken()))
    assert_error(broken.post("/api/investigate", data={"sample_id": "marks_clear"}), 502, "reader_failed")


def test_starts_without_web_folder(tmp_path):
    assert TestClient(create_app(StandInReader(), web=tmp_path / "none")).get("/").status_code == 200


def test_live_reader_needs_a_model(monkeypatch):
    monkeypatch.setenv("PATRAM_URL", "http://127.0.0.1:1")
    monkeypatch.delenv("PATRAM_MODEL", raising=False)
    with pytest.raises(RuntimeError):
        app_module.reader_from_environment()
