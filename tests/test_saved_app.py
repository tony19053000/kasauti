"""The app that run.sh starts: without a live Patram it also has Patram's real replies for the pages of the final test."""
import io
import json
import re
import shutil
import time
from concurrent.futures import ThreadPoolExecutor

import kasauti.app
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image

from conftest import OncePerPage
from evaluation import saved_app
from kasauti import samples
from kasauti.models import Document
from kasauti.readers import ReaderError

OWN = list(samples.SAMPLES)
SHEETS = saved_app.SHEETS


@pytest.fixture(autouse=True)
def as_before(monkeypatch):
    monkeypatch.setattr(kasauti.app, "SAMPLES", samples.SAMPLES)  # create() changes it, so it is put back
    monkeypatch.delenv("PATRAM_URL", raising=False)


@pytest.fixture
def client():
    return TestClient(saved_app.create(ocr=OncePerPage()))


def names(client):
    return [s["id"] for s in client.get("/api/samples").json()["samples"]]


def upload(client, path, name="scan.png"):
    return client.post("/api/investigate", files={"file": (name, path.read_bytes(), "image/png")}).json()


def found(result):
    return {f["label"]: f for f in result["findings"]}


def test_the_pages_of_the_test_come_first_and_each_has_its_files(client):
    assert names(client) == ["test_two_misreads", "test_wrong_total", *OWN]
    for sample in names(client)[:2]:
        assert client.get(f"/api/samples/{sample}/image").status_code == client.get(f"/api/samples/{sample}/records").status_code == 200


def test_two_misreads_says_what_happened_and_accepts_neither(client):
    result = client.post("/api/investigate", data={"sample_id": "test_two_misreads"}).json()
    by = found(result)
    truth = {v["id"]: v["text"] for d in json.loads((saved_app.TEST / "data/handwriting/truth.json").read_text())["documents"] if d["id"] == "hand-NA03-1" for v in d["values"]}
    assert (truth["part4"], truth["roll_number"]) == ("19", "8887")  # the words of the description
    assert (by["Question 4, Marks"]["answer"], by["Question 4, Marks"]["suggestion"]["to"], by["Question 4, Marks"]["status"]) == ("14", "19", "review")
    assert (by["Roll number"]["answer"], by["Roll number"]["status"]) == ("8897", "review")
    assert result["reader"] == {"name": "Patram 1.5 (answers saved on December 24, 2026)", "mode": "recorded"}


def test_the_wrong_total_is_named(client):
    result = client.post("/api/investigate", data={"sample_id": "test_wrong_total"}).json()
    total = found(result)["Total, Marks"]
    assert (total["answer"], total["outcome"]) == ("42", "problem") and "3 + 4 + 5 + 20 + 11 = 43, but the total says 42" in total["reason"]


@pytest.mark.parametrize("sample", saved_app.TEST_SAMPLES, ids=lambda s: s.id)
def test_a_sample_gives_what_the_test_gave(client, sample):
    """As many accepted values as on this page in the saved result of the test."""
    page = next(p for p in json.loads((saved_app.TEST / "result/v2_pages.json").read_text()) if p["id"] == sample.image.stem)
    assert client.post("/api/investigate", data={"sample_id": sample.id}).json()["counts"]["accept"] == page["accepted"]


def test_an_uploaded_page_of_the_test_is_read_whatever_its_name(client):
    result = upload(client, SHEETS / "hand-NC11-4.png", "my photo.png")
    assert found(result)["Register"]["answer"] == "2813" and "December 24, 2026" in result["reader"]["name"]


def test_an_unknown_picture_is_not_read_and_gets_no_day(client, tmp_path):
    image = Image.open(SHEETS / "hand-NC11-4.png").convert("RGB")
    image.putpixel((3, 3), (255, 0, 0))  # one other pixel is another picture
    image.save(tmp_path / "other.png")
    upload(client, SHEETS / "hand-NC11-4.png")
    result = upload(client, tmp_path / "other.png")
    assert result["document"]["type"] == "Unknown" and result["counts"] == {"accept": 0, "review": 0, "abstain": 1}
    assert "saved on" not in result["reader"]["name"]


def test_two_requests_do_not_share_the_day(client):
    upload(client, SHEETS / "hand-NC11-4.png")
    assert "December 23, 2026" in client.post("/api/investigate", data={"sample_id": "letter_problem"}).json()["reader"]["name"]
    assert "saved on" not in client.get("/api/health").json()["reader"]["name"]


def copied(tmp_path):
    tmp_path.mkdir()
    shutil.copytree(saved_app.TEST / "recordings", tmp_path / "recordings")
    shutil.copyfile(saved_app.TEST / "FROZEN.json", tmp_path / "FROZEN.json")
    return tmp_path


def changed_reply(folder):
    path = folder / "recordings" / "newreads_1.jsonl"
    path.write_text(path.read_text(encoding="utf-8").replace("8897", "8887"), encoding="utf-8")  # a nicer answer written by hand


def other_engine(folder):
    frozen = json.loads((folder / "FROZEN.json").read_text())
    frozen["files"]["kasauti/rules.py"] = "0" * 64
    (folder / "FROZEN.json").write_text(json.dumps(frozen))


@pytest.mark.parametrize("spoil", [lambda f: shutil.rmtree(f), lambda f: shutil.rmtree(f / "recordings"), lambda f: (f / "recordings" / "newclose1_1.jsonl").unlink(), changed_reply, other_engine],
                         ids=["no folder", "no recordings", "a file is missing", "a changed reply", "another engine"])
def test_without_the_real_replies_the_app_starts_with_its_own_samples(tmp_path, spoil, caplog):
    folder = copied(tmp_path / "test")
    spoil(folder)
    client = TestClient(saved_app.create(folder, rent=folder, ocr=OncePerPage()))
    assert names(client) == OWN and "not offered" in caplog.text
    result = client.post("/api/investigate", data={"sample_id": "marks_clear"}).json()
    assert result["reader"]["mode"] == "recorded" and result["counts"]["accept"]
    assert upload(client, SHEETS / "hand-NA03-1.png")["document"]["type"] == "Unknown"


def test_with_a_live_patram_nothing_saved_is_offered(monkeypatch):
    monkeypatch.setenv("PATRAM_URL", "http://127.0.0.1:9/v1")
    monkeypatch.setenv("PATRAM_MODEL", "patram")
    client = TestClient(saved_app.create())
    assert names(client) == OWN and client.get("/api/health").json()["reader"]["mode"] == "live"


# --- a live Patram, and the short memory in front of it ---

class FakePatram(saved_app.LiveReader):
    """Counts what really reaches Patram."""

    def __init__(self, *replies):
        self.replies, self.asked = list(replies), []

    def _ask(self, image, prompt, max_tokens):
        self.asked.append((image.size, prompt, max_tokens))
        reply = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        if isinstance(reply, Exception):
            raise reply
        return reply


def page(colour="white"):
    return Document("page.png", "x", Image.new("RGB", (60, 40), colour))


def test_the_same_page_is_read_once_and_another_page_prompt_or_limit_is_asked():
    patram = FakePatram(("Total | 72", False))
    reader = saved_app.RememberingReader(patram)
    assert (reader.name, reader.mode) == ("Patram 1.5", "live")
    first = reader.read(page())
    assert reader.read(page()) == first and len(patram.asked) == 1
    other = page()
    other.image.putpixel((3, 3), (254, 255, 255))
    reader.read(other)
    assert len(patram.asked) == 2
    for prompt, limit in (("a", 9), ("a", 9), ("b", 9), ("a", 10)):
        reader._ask(page().image, prompt, limit)
    assert [asked[1:] for asked in patram.asked[2:]] == [("a", 9), ("b", 9), ("a", 10)]


def test_the_second_reading_of_a_value_always_reaches_patram():
    """The memory must not make "read the same way twice" out of one reading, not even if the close-up shows the whole page."""
    patram = FakePatram(("Total | 72", False), ('{"value": "27"}', False), ("A s h a", False))
    reader = saved_app.RememberingReader(patram)
    reader.read(page())
    assert reader.read_region(page(), (0, 0, 1, 1), "number") == "27" and reader.spell(page(), (0, 0, 1, 1)) == "A s h a"
    assert len({prompt for _, prompt, _ in patram.asked}) == 3


@pytest.mark.parametrize("bad", [ReaderError("Patram could not be reached."), ("", False)], ids=["no reply", "not understood"])
def test_a_failure_is_not_remembered(bad):
    patram = FakePatram(bad, ("Total | 72", False))
    reader = saved_app.RememberingReader(patram)
    with pytest.raises(ReaderError):
        reader.read(page())
    assert not reader._kept
    assert reader.read(page()).fields[0].value == "72" and len(patram.asked) == 2


def test_a_short_reply_that_was_cut_off_is_not_remembered():
    reader = saved_app.RememberingReader(patram := FakePatram(('{"value": "7', True)))
    for _ in range(2):
        with pytest.raises(ReaderError):
            reader.read_region(page(), (0, 0, 1, 1), "number")
    assert len(patram.asked) == 2


def test_a_reply_without_a_usable_point_is_not_remembered():
    point = '<points coords="1 1 640 541">here</points>'
    reader = saved_app.RememberingReader(patram := FakePatram(("I cannot see it.", False), (point, False)))
    assert reader.point(page(), "Total", "number") is None and not reader._kept
    assert [reader.point(page(), "Total", "number") for _ in range(2)] == [(0.64, 0.541)] * 2 and len(patram.asked) == 2


def test_the_memory_is_small_and_forgets():
    now = [0.0]
    reader = saved_app.RememberingReader(patram := FakePatram(("x", False)), clock=lambda: now[0])
    image = page().image
    for n in range(reader.MOST + 1):
        reader._ask(image, str(n), 9)
    assert len(reader._kept) == reader.MOST == 200
    reader._ask(image, "200", 9)  # still there
    assert len(patram.asked) == 201
    reader._ask(image, "0", 9)  # the oldest one had to go
    assert len(patram.asked) == 202
    now[0] = reader.KEEP
    reader._ask(image, "200", 9)
    assert reader.KEEP == 1800 and len(patram.asked) == 203 and len(reader._kept) == 1


def test_many_threads_at_once_get_their_own_replies():
    class Echo(FakePatram):
        def _ask(self, image, prompt, max_tokens):
            time.sleep(0.0005)
            if prompt.endswith("7"):
                raise ReaderError("no")
            return prompt, False

    reader = saved_app.RememberingReader(Echo())
    reader.MOST = 5

    def ask(n):
        prompt = str(n % 20)
        try:
            return reader._whole(page().image, prompt, 9) == prompt
        except ReaderError:
            return prompt.endswith("7")
    with ThreadPoolExecutor(16) as pool:
        assert all(pool.map(ask, range(400)))
    assert len(reader._kept) <= 5


def test_only_a_live_patram_gets_the_memory(monkeypatch):
    given = []
    monkeypatch.setattr(saved_app, "create_app", lambda reader, **_: given.append(reader) or FastAPI())
    saved_app.create()
    monkeypatch.setenv("PATRAM_URL", "http://127.0.0.1:9/v1")
    monkeypatch.setenv("PATRAM_MODEL", "patram")
    saved_app.create()
    assert [type(r) for r in given] == [saved_app.TestPagesReader, saved_app.RememberingReader]


# --- Patram's own words about a question ---

class Answering(FakePatram):
    """Reads one line, and answers every question with the question itself, after a moment."""

    def _ask(self, image, prompt, max_tokens):
        if prompt.startswith("Point to"):
            return "no", False
        if "Question: " not in prompt:
            return ("Repairs above | Rs. 1,000", False) if max_tokens > 500 else ('{"value": null}', False)
        question = prompt.split("Question: ")[-1]
        time.sleep(0.05)
        value = None if question == "nothing" else question
        return json.dumps({"value": value, "line": "x", "label": "Repairs above"}, ensure_ascii=False), False


@pytest.fixture
def answering(monkeypatch):
    monkeypatch.setenv("PATRAM_URL", "http://127.0.0.1:9/v1")
    monkeypatch.setenv("PATRAM_MODEL", "patram")
    monkeypatch.setattr(kasauti.app, "reader_from_environment", lambda: Answering(None))
    return TestClient(saved_app.create(ocr=OncePerPage()))


def ask(client, question=None, colour="white"):
    data = io.BytesIO()
    Image.new("RGB", (300, 200), colour).save(data, "PNG")
    return client.post("/api/investigate", files={"file": ("a.png", data.getvalue(), "image/png")}, data={"question": question} if question else {})


def test_the_reply_has_patrams_own_words_where_the_engine_only_gives_the_value(answering):
    for words in ("not Rs. 1,000", "more than Rs. 1,000", "Rs. 1,000 से अधिक"):
        reply = ask(answering, words)
        data = reply.json()
        assert data["patrams_words"] == words and data["findings"][0]["answer"] == "Rs. 1,000"
        assert int(reply.headers["content-length"]) == len(reply.content)


def test_without_a_question_or_an_answer_there_are_no_words(answering):
    ask(answering, "not Rs. 1,000")
    for question in (None, "nothing"):
        assert "patrams_words" not in ask(answering, question).json()  # nothing is left from the question before
    failed = answering.post("/api/investigate", data={"question": "x"})
    assert failed.status_code == 400 and "patrams_words" not in failed.json()


def test_questions_at_the_same_time_keep_their_own_words(answering):
    questions = [f"not Rs. {n}" for n in range(12)]
    with ThreadPoolExecutor(6) as pool:
        assert [r.json()["patrams_words"] for r in pool.map(lambda q: ask(answering, q), questions)] == questions


def test_saved_answers_have_the_field_too_and_nothing_else_changes(client, monkeypatch):
    asked = {"sample_id": "marks_clear", "question": "Total, Marks given"}
    data = client.post("/api/investigate", data=asked).json()
    assert data["patrams_words"] == data["findings"][0]["answer"] == "72"
    monkeypatch.setattr(saved_app.PatramsWords, "__call__", lambda self, *call: self._app(*call))
    plain = client.post("/api/investigate", data=asked).json()
    changing = ("id", "seconds")
    assert {k: v for k, v in data.items() if k not in (*changing, "patrams_words")} == {k: v for k, v in plain.items() if k not in changing}


def test_the_published_numbers_do_not_go_through_this_app():
    users = [p.relative_to(saved_app.ROOT).as_posix() for folder in ("kasauti", "bundle", "pdf", "evaluation", "tools", "gpu", "version2", "handwriting", "public_benchmark")
             for p in (saved_app.ROOT / folder).rglob("*.py") if re.search(r"^\s*(from|import)\b.*\bsaved_app\b", p.read_text(encoding="utf-8"), re.M)]
    assert users == [] and "saved_app" not in (saved_app.ROOT / "results.sh").read_text()
