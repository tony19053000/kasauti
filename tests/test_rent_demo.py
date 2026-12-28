"""The made-up rent agreements (evaluation/rent_demo/): Patram's saved replies give what the live run gave, and count in no result."""
import base64
import json
import shutil

import kasauti.app
import pytest
from fastapi.testclient import TestClient

from conftest import OncePerPage
from evaluation import saved_app
from evaluation.recordings import Recordings
from kasauti import samples

RENT = saved_app.RENT
LIVE = json.loads((RENT / "live_results.json").read_text(encoding="utf-8"))["pages"]
TRUTH = json.loads((RENT / "truth.json").read_text(encoding="utf-8"))["pages"]
PAGES = ["rent_two_mistakes.pdf, page 1", "rent_two_mistakes.pdf, page 2", "rent_correct.pdf, page 1", "rent_correct.pdf, page 2", "rent_photo.jpg"]


@pytest.fixture(autouse=True)
def as_before(monkeypatch):
    monkeypatch.setattr(kasauti.app, "SAMPLES", samples.SAMPLES)
    monkeypatch.delenv("PATRAM_URL", raising=False)


@pytest.fixture(scope="module")
def client():
    before = kasauti.app.SAMPLES
    yield TestClient(saved_app.create(ocr=OncePerPage()))
    kasauti.app.SAMPLES = before


def picture(client, page: str) -> bytes:
    """As the web page gets it: from the PDF upload, or the photo itself."""
    name, _, number = page.partition(", page ")
    data = (RENT / "documents" / name).read_bytes()
    if not number:
        return data
    answer = client.post("/api/pdf", files={"file": ("my own name.pdf", data, "application/pdf")}, data={"pages": number}).json()
    return base64.b64decode(answer["pages"][0]["image"].split(",")[1])


def investigate(client, page: str) -> dict:
    return client.post("/api/investigate", files={"file": (page, picture(client, page), "image/png")}).json()


@pytest.mark.parametrize("page", PAGES)
def test_every_finding_is_the_one_of_the_live_run(client, page):
    """Not only the decisions: also reasons, proof, places and every step."""
    now, live = investigate(client, page), LIVE[page]["answer"]
    assert now["findings"] == live["findings"] and now["counts"] == live["counts"] and now["document"] == live["document"]
    assert now["reader"] == {"name": "Patram 1.5 (answers saved on December 24, 2026)", "mode": "recorded"}


def test_what_the_page_and_the_readme_say_is_true(client):
    first, second, photo = (LIVE[p]["answer"]["findings"] for p in (PAGES[0], PAGES[1], PAGES[4]))
    assert any(f["outcome"] == "problem" and "31 December 2026" in f["reason"] and "1 February 2027" in f["reason"] for f in first)
    assert any(f["outcome"] == "problem" and "67,200" in f["reason"] and "76200" in f["reason"].replace(",", "") for f in second)
    address = next(f for f in photo if "Navaon Khurd" in str(f["answer"]))
    assert address["status"] == "review" and any("Navgaon Khurd" in value for _, value in TRUTH["rent_photo.jpg"]["values"])
    assert not [f for p in PAGES[2:4] for f in LIVE[p]["answer"]["findings"] if f["outcome"] == "problem"]
    table = (RENT / "README.md").read_text(encoding="utf-8")
    for page, name in zip(PAGES, ("`rent_two_mistakes.pdf`, page 1", "`rent_two_mistakes.pdf`, page 2", "`rent_correct.pdf`, page 1", "`rent_correct.pdf`, page 2", "`rent_photo.jpg`: page 1")):
        counts = LIVE[page]["answer"]["counts"]
        row = next(line for line in table.splitlines() if line.startswith("| " + name))
        assert f"| {counts['accept']} | {counts['review']} |" in row


def test_the_documents_can_be_fetched_and_are_the_ones_of_the_run(client):
    offered = client.get("/api/try").json()["documents"]
    assert [d["id"] for d in offered] == ["rent_two_mistakes", "rent_correct", "rent_photo"] and "made-up" in offered[0]["title"]
    for one in offered:
        got = client.get(one["url"])
        assert got.content == (RENT / "documents" / one["name"]).read_bytes() and got.headers["content-type"] in ("application/pdf", "image/jpeg")
    assert client.get("/api/try/other").json()["error"]["code"] == "unknown_document"


def test_these_replies_are_in_no_result():
    """No picture is shared, and no program that counts looks into this folder."""
    mine = {json.loads(line)["image"] for line in (RENT / "replies.jsonl").read_text(encoding="utf-8").splitlines()}
    for folder in (saved_app.TEST / "recordings", saved_app.ROOT / "evaluation" / "recordings"):
        assert mine.isdisjoint(Recordings.load(folder)._images)
    readers = [p.relative_to(saved_app.ROOT).as_posix() for part in ("evaluation", "tools", "kasauti", "bundle") for p in (saved_app.ROOT / part).rglob("*.py")
               if "rent_demo" in p.read_text(encoding="utf-8")]
    assert readers == ["evaluation/saved_app.py"]


def nicer_reply(folder):
    path = folder / "replies.jsonl"
    path.write_text(path.read_text(encoding="utf-8").replace("Navaon", "Navgaon"), encoding="utf-8")


def another_engine(folder):
    files = json.loads((folder / "FILES.json").read_text())
    (folder / "FILES.json").write_text(json.dumps(files | {"engine": "0" * 64}))


@pytest.mark.parametrize("spoil", [shutil.rmtree, lambda f: (f / "replies.jsonl").unlink(), lambda f: (f / "documents" / "rent_correct.pdf").write_bytes(b"%PDF-"), nicer_reply, another_engine,
                                   lambda f: (f / "FILES.json").write_text("[]")], ids=["no folder", "no replies", "a damaged PDF", "a changed reply", "another engine", "no list"])
def test_if_the_folder_is_not_right_the_app_starts_without_it_and_the_final_test_still_works(tmp_path, spoil, caplog):
    folder = tmp_path / "rent"
    shutil.copytree(RENT, folder)
    spoil(folder)
    other = TestClient(saved_app.create(rent=folder, ocr=OncePerPage()))
    assert other.get("/api/try").json() == {"documents": []} and "The rent agreements are not offered" in caplog.text
    assert other.get("/api/samples").json()["samples"][0]["id"] == "test_two_misreads"
    assert investigate(other, "rent_photo.jpg")["document"]["type"] == "Unknown"


def test_without_the_final_test_the_rent_agreements_still_work(tmp_path, caplog):
    other = TestClient(saved_app.create(tmp_path / "none", ocr=OncePerPage()))
    assert len(other.get("/api/try").json()["documents"]) == 3 and "pages of the final test are not offered" in caplog.text
    assert "final test" not in other.get("/api/health").json()["reader"]["name"]
    assert other.get("/api/samples").json()["samples"][0]["id"] == next(iter(samples.SAMPLES))


def test_with_a_live_patram_no_saved_reply_is_used(monkeypatch):
    monkeypatch.setenv("PATRAM_URL", "http://127.0.0.1:9/v1")
    monkeypatch.setenv("PATRAM_MODEL", "patram")
    assert TestClient(saved_app.create()).get("/api/try").json() == {"documents": []}
