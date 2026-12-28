"""PDFs: pages become pictures (pdf/), and each picture is then an ordinary image. All PDFs are made here."""
import base64
import io
import threading
import time
import zlib
from concurrent.futures import ThreadPoolExecutor

import kasauti.app
import pypdfium2 as pdfium
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from conftest import OncePerPage
from evaluation import saved_app
from kasauti import samples
from pdf import app as pdf_app
from pdf import worker

DATA = saved_app.TEST / "data"


def raw_pdf(objects: list[bytes], trailer: bytes = b"") -> bytes:
    """Object 1 is the catalogue. For files that a library would not make."""
    out, places = bytearray(b"%PDF-1.7\n"), []
    for number, body in enumerate(objects, 1):
        places.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    start = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1) + b"".join(b"%010d 00000 n \n" % p for p in places)
    return bytes(out + b"trailer\n<< /Size %d /Root 1 0 R %s >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, trailer, start))


def stream(data: bytes, more: bytes = b"") -> bytes:
    return b"<< /Length %d %s >>\nstream\n%s\nendstream" % (len(data), more, data)


def one_page(content: bytes = b"", box: bytes = b"0 0 595 842", page: bytes = b"", catalogue: bytes = b"", extra: list[bytes] = (), trailer: bytes = b"") -> bytes:
    return raw_pdf([b"<< /Type /Catalog /Pages 2 0 R %s >>" % catalogue, b"<< /Type /Pages /Count 1 /Kids [3 0 R] >>",
                    b"<< /Type /Page /Parent 2 0 R /MediaBox [%s] /Contents 4 0 R %s >>" % (box, page), stream(content), *extra], trailer)


def blank(pages: int, size=(595, 842)) -> bytes:
    document, out = pdfium.PdfDocument.new(), io.BytesIO()
    for _ in range(pages):
        document.new_page(*size)
    document.save(out)
    return out.getvalue()


def scanned(image: Image.Image, points: float = 0.5) -> bytes:
    """The picture as a page, without any loss."""
    image = image.convert("RGB")
    picture = stream(zlib.compress(image.tobytes()), b"/Type /XObject /Subtype /Image /Width %d /Height %d /BitsPerComponent 8 /ColorSpace /DeviceRGB /Filter /FlateDecode" % image.size)
    width, height = (side * points for side in image.size)
    return one_page(b"q %f 0 0 %f 0 0 cm /P Do Q" % (width, height), b"0 0 %f %f" % (width, height), b"/Resources << /XObject << /P 5 0 R >> >>", extra=[picture])


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(kasauti.app, "SAMPLES", samples.SAMPLES)
    monkeypatch.delenv("PATRAM_URL", raising=False)
    return TestClient(saved_app.create(ocr=OncePerPage()))


def send(client, data, name="rent.pdf", **form):
    return client.post("/api/pdf", files={"file": (name, data, "application/pdf")}, data=form)


def picture(page) -> tuple[bytes, Image.Image]:
    data = base64.b64decode(page["image"].split(",")[1])
    return data, Image.open(io.BytesIO(data)).convert("RGB")


def test_previews_first_then_the_chosen_pages_in_full_size(client):
    look = send(client, blank(8), "C:\\papers\\rent.pdf").json()
    assert (look["name"], look["page_count"], look["most_at_once"], len(look["pages"])) == ("rent.pdf", 8, 6, 8)
    assert max(look["pages"][0]["width"], look["pages"][0]["height"]) <= worker.PREVIEW
    full = send(client, blank(8), pages="7,2,7").json()
    assert [(p["number"], p["width"], p["height"]) for p in full["pages"]] == [(2, 1240, 1755), (7, 1240, 1755)]
    assert picture(full["pages"][0])[1].size == (1240, 1755)


@pytest.mark.parametrize("page", ["handwriting/images/hand-NA03-1.png", "final/images/new-002.png", "final/images/new-046.png"])
def test_a_scan_without_loss_keeps_every_pixel_so_a_page_of_the_final_test_is_recognised(client, page):
    original = Image.open(DATA / page).convert("RGB")
    data, image = picture(send(client, scanned(original), pages="1").json()["pages"][0])
    assert image.size == original.size and image.tobytes() == original.tobytes()
    result = client.post("/api/investigate", files={"file": ("rent.pdf, page 1", data, "image/png")}).json()
    assert result["document"] ["type"] != "Unknown" and result["document"]["name"] == "rent.pdf, page 1" and "December 24, 2026" in result["reader"]["name"]


def test_the_usual_pdf_with_a_jpeg_inside_is_another_picture_and_stays_not_read(client):
    out = io.BytesIO()
    original = Image.open(DATA / "handwriting/images/hand-NA03-1.png").convert("RGB")
    original.save(out, "PDF")
    data, image = picture(send(client, out.getvalue(), pages="1").json()["pages"][0])
    assert image.size == original.size and image.tobytes() != original.tobytes()
    result = client.post("/api/investigate", files={"file": ("page.png", data, "image/png")}).json()
    assert result["document"]["type"] == "Unknown" and result["counts"] == {"accept": 0, "review": 0, "abstain": 1}


ENCRYPTED = one_page(trailer=b"/Encrypt 5 0 R /ID [<00><00>]", extra=[b"<< /Filter /Standard /V 1 /R 2 /P -4 /O <%s> /U <%s> >>" % (b"11" * 32, b"22" * 32)])


@pytest.mark.parametrize("data, status, code, words", [
    (b"", 400, "pdf_empty", "is empty"),
    (b"only words", 415, "not_a_pdf", "not a PDF"),
    (b"\x89PNG\r\n\x1a\n" + b"0" * 2000, 415, "not_a_pdf", "not a PDF"),
    (blank(1)[:120], 400, "pdf_damaged", "damaged"),
    (b"%PDF-1.7\n" + bytes(range(256)) * 50, 400, "pdf_damaged", "damaged"),
    (raw_pdf([b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Count 0 /Kids [] >>"]), 400, "pdf_no_pages", "No pages"),
    (ENCRYPTED, 400, "pdf_password", "password"),
    (blank(worker.MOST_PAGES + 1), 413, "pdf_too_many_pages", "more than 50 pages"),
    (one_page(box=b"0 0 2 14400"), 400, "pdf_page_shape", "narrow"),
    (b"%PDF-1.7\n" + b"0" * (15 * 1024 * 1024 + 1), 413, "pdf_too_large", "15 MB"),
    (b"%PDF-1.7\n" + b"0" * (17 * 1024 * 1024), 413, "pdf_too_large", "15 MB"),
], ids=["empty", "text", "a picture", "cut off", "rubbish", "no pages", "password", "too many pages", "narrow", "too large", "far too large"])
def test_a_file_that_cannot_be_used_gives_a_plain_reason(client, data, status, code, words):
    reply = send(client, data)
    assert (reply.status_code, reply.json()["error"]["code"]) == (status, code) and words in reply.json()["error"]["message"]


@pytest.mark.parametrize("pages, code", [("0", "pdf_no_such_page"), ("3", "pdf_no_such_page"), ("one", "pdf_no_such_page"), ("1;rm", "pdf_no_such_page"), ("1,2,3,4,5,6,7", "pdf_too_many_chosen")])
def test_pages_that_cannot_be_chosen(client, pages, code):
    reply = send(client, blank(2), pages=pages)
    assert reply.status_code == 400 and reply.json()["error"]["code"] == code


def test_huge_and_tiny_pages_get_a_sensible_size(client):
    for size, longest in (((14400, 14400), worker.LONGEST), ((200, 300), worker.SHORTEST)):
        page = send(client, blank(1, size), pages="1").json()["pages"][0]
        assert abs(max(page["width"], page["height"]) - longest) <= 1
    page = send(client, scanned(Image.new("RGB", (4000, 5000), "white")), pages="1").json()["pages"][0]
    assert abs(page["height"] - worker.SCAN[1]) <= 1


def bomb() -> bytes:
    side = 60_000
    pixels = zlib.compressobj(1)
    data = b"".join(pixels.compress(bytes(side * 100)) for _ in range(side // 100)) + pixels.flush()
    return one_page(b"q 595 0 0 842 0 0 cm /P Do Q", page=b"/Resources << /XObject << /P 5 0 R >> >>",
                    extra=[stream(data, b"/Type /XObject /Subtype /Image /Width %d /Height %d /BitsPerComponent 8 /ColorSpace /DeviceGray /Filter /FlateDecode" % (side, side))])


def test_a_small_file_that_unpacks_to_gigabytes_does_no_harm(client):
    reply = send(client, bomb(), pages="1")
    assert reply.status_code in (200, 400, 413) and client.get("/api/health").json()["ok"]


def test_a_slow_file_is_stopped(monkeypatch, client):
    draw = pdf_app.draw
    monkeypatch.setattr(pdf_app, "draw", lambda data, *words: draw(data, *words, seconds=0.001))
    reply = send(client, blank(1))
    assert reply.status_code == 413 and reply.json()["error"]["code"] == "pdf_too_slow"


def test_when_all_places_are_taken_others_hear_busy_and_the_app_goes_on(monkeypatch, client):
    """Two slow PDFs are being drawn, and as many others wait as the app has threads for everything else."""
    go_on, draw = threading.Event(), pdf_app.draw
    monkeypatch.setattr(pdf_app, "WAIT", 1.0)
    monkeypatch.setattr(pdf_app, "draw", lambda data, *words: go_on.wait(30) and draw(data, *words))
    with client, ThreadPoolExecutor(50) as pool:  # one server for all requests
        slow = [pool.submit(send, client, blank(1)) for _ in range(pdf_app.PLACES)]
        time.sleep(0.3)
        others = [pool.submit(send, client, blank(1)) for _ in range(44)]
        time.sleep(0.2)
        for path in ("/api/health", "/api/samples", "/"):
            started = time.monotonic()
            assert client.get(path).status_code == 200 and time.monotonic() - started < 0.7
        assert {(r.status_code, r.json()["error"]["code"]) for r in (o.result() for o in others)} == {(503, "pdf_busy")}
        go_on.set()
        assert [s.result().status_code for s in slow] == [200, 200]
        assert send(client, blank(1)).status_code == 200  # the places are free again


def test_a_place_is_free_again_after_a_failure(client):
    for _ in range(pdf_app.PLACES + 1):
        assert send(client, b"%PDF-1.7\nrubbish").status_code == 400
    assert send(client, blank(1)).status_code == 200


def test_the_process_can_die_and_never_learns_the_key(monkeypatch, tmp_path, client):
    monkeypatch.setenv("PATRAM_KEY", "not for the worker")
    spy = tmp_path / "worker.py"
    spy.write_text("import os, sys\nsys.exit(3) if 'PATRAM_KEY' not in os.environ else print('{\"page_count\": 1, \"pages\": []}')")
    monkeypatch.setattr(pdf_app, "WORKER", spy)
    reply = send(client, blank(1))
    assert reply.status_code == 400 and reply.json()["error"]["code"] == "pdf_damaged"


def black(image: Image.Image) -> int:
    return image.convert("L").histogram()[0]


def test_what_a_form_was_filled_in_with_is_on_the_picture():
    field = (b"<< /Type /Annot /Subtype /Widget /FT /Tx /T (rent) /V (x) /F 4 /Rect [100 100 300 200] /P 3 0 R /AP << /N 6 0 R >> >>")
    look = stream(b"0 0 0 rg 0 0 200 100 re f", b"/Type /XObject /Subtype /Form /BBox [0 0 200 100]")
    data = one_page(page=b"/Annots [5 0 R]", catalogue=b"/AcroForm << /Fields [5 0 R] >>", extra=[field, look])
    assert black(Image.open(io.BytesIO(pdf_app.draw(data, "pages", "1")["pages"][0]["picture"]))) > 50_000


def test_scripts_and_links_are_not_run():
    """The script would add nothing visible. What counts: this PDFium has no JavaScript, and the page is drawn as if they were not there."""
    actions = b"/OpenAction << /S /JavaScript /JS (app.alert\\(1\\); this.getField\\('a'\\).value='x') >> /AA << /WC << /S /URI /URI (http://127.0.0.1:9/) >> >>"
    assert not {"V8", "XFA"} & set(pdfium.PDFIUM_INFO.flags)
    drawing = b"0 0 0 rg 100 100 200 100 re f"
    assert pdf_app.draw(one_page(drawing, catalogue=actions), "pages", "1") == pdf_app.draw(one_page(drawing), "pages", "1")


def test_a_live_patram_can_read_pdfs_too(monkeypatch):
    monkeypatch.setattr(kasauti.app, "SAMPLES", samples.SAMPLES)
    monkeypatch.setenv("PATRAM_URL", "http://127.0.0.1:9/v1")
    monkeypatch.setenv("PATRAM_MODEL", "patram")
    live = TestClient(saved_app.create())
    assert live.get("/api/health").json()["reader"]["mode"] == "live" and send(live, blank(2)).json()["page_count"] == 2


def test_the_other_addresses_are_as_before(client):
    assert client.get("/api/pdf").status_code == 404 and client.post("/api/pdf").status_code == 422
    assert client.get("/").status_code == client.get("/api/samples").status_code == client.get("/api/bundle/samples").status_code == 200
    assert client.get("/api/nothing").json()["error"]["code"] == "not_found"
