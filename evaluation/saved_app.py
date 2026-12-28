"""The web app as run.sh starts it. Without a live Patram it also knows Patram's real replies for the 132 pages of the final test.

    .venv/bin/python -m uvicorn evaluation.saved_app:create --factory --host 127.0.0.1 --port 8000

A page of the final test (evaluation/new_final/data/) that is uploaded is read from the saved replies, by the same engine as in the
test. Two of these pages are also offered as samples. The app also has Patram's real replies for a few made-up rent agreements
(evaluation/rent_demo/), a demonstration that counts in no result. Any other picture stays "not read". Nothing in the replies is written by hand.
If one of the two sets of replies is missing, changed or made for another engine, the app starts without it and says so in the log.
"""
import hashlib
import json
import logging
import os
import threading
import time
from collections import OrderedDict
from contextvars import ContextVar
from datetime import datetime, timedelta, timezone
from pathlib import Path

import kasauti.app
from bundle.app import create_app
from evaluation.recordings import RecordingError, Recordings
from kasauti import recorded
from kasauti.models import pixel_hash
from kasauti.readers import LiveReader, ReaderError
from kasauti.samples import SAMPLES, Sample
from pdf.app import TryDocument, draw, with_pdf

ROOT = Path(__file__).resolve().parent.parent
TEST = ROOT / "evaluation" / "new_final"
RENT = ROOT / "evaluation" / "rent_demo"
RENT_DOCUMENTS = (  # the first one is offered as a button
    TryDocument("rent_two_mistakes", "rent_two_mistakes.pdf", "Open our made-up rent agreement (PDF, 2 pages, two mistakes)", "1,2"),
    TryDocument("rent_correct", "rent_correct.pdf", "The same agreement without the mistakes (PDF)", "1,2"),
    TryDocument("rent_photo", "rent_photo.jpg", "Its first page as a blurred photo"),
)
INDIA = timezone(timedelta(hours=5, minutes=30))
SHEETS, TYPED = TEST / "data" / "handwriting" / "images", TEST / "data" / "handwriting" / "typed" / "all.csv"
# As in the test, each is checked against the typed file. tests/test_saved_app.py checks every word of the descriptions.
TEST_SAMPLES = (
    Sample("test_two_misreads", "Handwritten marks, two misread",
           "Real handwritten digits. Patram read the mark 19 as 14, and the roll number 8887 as 8897. Kasauti accepts neither.",
           SHEETS / "hand-NA03-1.png", TYPED),
    Sample("test_wrong_total", "Handwritten marks, wrong total",
           "Real handwritten digits. The marks add up to 43, but the total says 42.",
           SHEETS / "hand-NA01-2.png", TYPED),
)
_page_day: ContextVar[str | None] = ContextVar("page_day", default=None)  # each request has its own
_words: ContextVar[list | None] = ContextVar("words", default=None)  # a new, empty list for each question; see PatramsWords


class TestPagesReader(recorded.SavedReader):
    """SavedReader whose name says on which day Patram read the page that is being checked."""

    def __init__(self, replies: dict, days: dict[str, str], has_test: bool = True):
        super().__init__(replies)
        self._days, self._other = days, "saved answers, with the final test" if has_test else "saved answers"

    @property
    def name(self) -> str:
        day = _page_day.get()
        return f"Patram 1.5 (answers saved on {day})" if day else f"Patram 1.5 ({self._other})"

    def read(self, document):
        _page_day.set(self._days.get(recorded._reading_of(document)[0]))
        return super().read(document)


class RememberingReader(LiveReader):
    """A live Patram that is not asked exactly the same again: for every question about a page, the engine reads the whole page once more.

    Kept are only Patram's replies, by the exact pixels, the whole prompt and the token limit, in the memory of this process: at most MOST of
    them, and none is used after KEEP seconds. A reply that failed, could not be understood or gave no usable point is not kept, so trying again asks Patram again.

    This cannot fake that Patram "read it the same way twice". The second reading is a close-up with another prompt (REGION_PROMPT or
    SPELL_PROMPT, never READ_PROMPT), so it never finds the first reading here. Within one investigation the engine repeats itself only by chance,
    when two lines have the same label and it asks where that label stands (POINT_PROMPT). That is no reading of a value."""
    MOST, KEEP = 200, 30 * 60

    def __init__(self, live: LiveReader, clock=time.monotonic):
        self._live, self._clock = live, clock
        self._kept: OrderedDict[str, tuple[float, tuple[str, bool]]] = OrderedDict()  # the oldest first
        self._lock = threading.Lock()
        self._last = threading.local()  # what this thread asked last

    def _ask(self, image, prompt, max_tokens):
        key = self._last.key = hashlib.sha256(f"{pixel_hash(image)} {max_tokens} {prompt}".encode()).hexdigest()
        with self._lock:
            while self._kept and self._clock() - next(iter(self._kept.values()))[0] >= self.KEEP:
                self._kept.popitem(last=False)
            if key in self._kept:
                return self._kept[key][1]
        reply = self._live._ask(image, prompt, max_tokens)  # not under the lock, so others need not wait
        with self._lock:
            self._kept.pop(key, None)
            self._kept[key] = self._clock(), reply
            while len(self._kept) > self.MOST:
                self._kept.popitem(last=False)
        return reply

    def _usable(self, ask, *about):
        """Each of these asks Patram once. If its reply was of no use, it is forgotten."""
        try:
            return ask(*about)
        except ReaderError:
            self._forget_last()
            raise

    def _forget_last(self):
        with self._lock:
            self._kept.pop(self._last.key, None)

    def read(self, document):
        return self._usable(super().read, document)

    def answer(self, document, question, reading):
        return self._usable(super().answer, document, question, reading)

    def point(self, document, label, kind):
        place = self._usable(super().point, document, label, kind)
        if place is None:
            self._forget_last()
        return place

    def read_region(self, document, box, kind):
        return self._usable(super().read_region, document, box, kind)

    def spell(self, document, box):
        return self._usable(super().spell, document, box)


def _india_day(moment: str) -> str:
    day = datetime.fromisoformat(moment).astimezone(INDIA)
    return f"{day:%B} {day.day}, {day.year}"


class NotUsable(RuntimeError):
    """These replies are not offered. The message goes to the log."""


def _by_question(records: list[dict]) -> dict:
    return {(r["image"], r["prompt"]): (r["reply"], r["cut_off"]) for r in records}


def _check_files(expected: dict[str, tuple[Path, str]]) -> None:
    for name, (path, digest) in expected.items():
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise NotUsable(f"{name} is not the file that was saved")


def test_replies(test: Path) -> list[dict]:
    """Patram's replies for the 132 pages of the final test, if they and the engine are those of the test."""
    files = json.loads((test / "FROZEN.json").read_text(encoding="utf-8"))["files"]
    _check_files({name: (test / name.removeprefix("evaluation/new_final/") if "/new_final/" in name else ROOT / name, digest)
                  for name, digest in files.items() if name.startswith("kasauti/") or "/recordings/" in name})
    saved = Recordings.load(test / "recordings")
    if saved.simulated:
        raise NotUsable("they are simulated")
    records = [r for r in saved._by_id.values() if not r["sample"]]
    known = _by_question(records)
    for sample in TEST_SAMPLES:
        if recorded._reading_of(kasauti.app.load_image(sample.image.name, sample.image.read_bytes())) not in known or not sample.records.is_file():
            raise NotUsable(f"the reply for {sample.image.name} is missing")
    return records


def rent_replies(rent: Path) -> list[dict]:
    """Patram's replies for the made-up rent agreements (rent_demo/README.md). They are a demonstration and count in no result."""
    saved = json.loads((rent / "FILES.json").read_text(encoding="utf-8"))
    if saved["engine"] != recorded.engine():
        raise NotUsable("they were made for another engine")
    _check_files({name: (rent / name, digest) for name, digest in saved["files"].items()})
    records = [json.loads(line) for line in (rent / "replies.jsonl").read_text(encoding="utf-8").splitlines()]
    if any(r["revision"] != recorded.REVISION or r["status"] != 200 for r in records):
        raise NotUsable("not all of them are replies of this Patram")
    known = _by_question(records)
    for document in RENT_DOCUMENTS:  # a page is only found again if it is drawn with exactly the same pixels here
        data = (rent / "documents" / document.name).read_bytes()
        pages = [p["picture"] for p in draw(data, "pages", document.pages)["pages"]] if document.pages else [data]
        if any(recorded._reading_of(kasauti.app.load_image(document.name, page)) not in known for page in pages):
            raise NotUsable(f"on this computer, the pages of {document.name} do not look exactly as they did for Patram")
    return records


def load(test: Path = TEST, rent: Path = RENT) -> tuple[TestPagesReader | None, bool, bool]:
    """A reader with the replies for the app's own samples and what else is usable, and whether that is the final test and the rent agreements."""
    if not (own := recorded.load()):
        return None, False, False
    found = {}
    for name, folder, read in (("pages of the final test", test, test_replies), ("rent agreements", rent, rent_replies)):
        try:
            found[name] = read(folder)
        except (OSError, ValueError, KeyError, TypeError, AttributeError, NotUsable, RecordingError, kasauti.app.ApiError) as error:
            logging.getLogger("uvicorn.error").warning("The %s are not offered: %s", name, error)
    if not found:
        return None, False, False
    records = [*found.get("rent agreements", ()), *found.get("pages of the final test", ())]  # the final test comes last, so nothing can replace its replies
    lines = recorded.FILE.read_text(encoding="utf-8").splitlines()[1:]
    days = {r["image"]: _india_day(r["finished_at"]) for r in [*map(json.loads, lines), *records] if r["prompt"] == recorded.READ_PROMPT}
    has_test = "pages of the final test" in found
    return TestPagesReader(_by_question(records) | own._replies, days, has_test), has_test, "rent agreements" in found


class PatramsWords:
    """Adds "patrams_words" to the reply about a question: the answer as the engine got it from the reader, letter by letter.

    The engine takes "not Rs. 1,000" for the value Rs. 1,000 that stands on the page, and its reply does not say what the answer really was.
    Nothing else in the reply changes, so no status depends on this. Without a question, or without an answer, the reply stays as it is."""

    def __init__(self, app):
        self._app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] != "POST" or scope["path"] != "/api/investigate":
            return await self._app(scope, receive, send)
        _words.set(words := [])  # the thread that answers gets a copy of the context, but with this same list in it
        start, body = None, []

        async def later(message):
            nonlocal start
            if message["type"] == "http.response.start":
                start = message
                return
            body.append(message.get("body", b""))
            if message.get("more_body"):
                return
            data = b"".join(body)
            if words and start["status"] == 200:
                data = json.dumps(json.loads(data) | {"patrams_words": words[-1]}, ensure_ascii=False, separators=(",", ":")).encode()
                start["headers"] = [(k, v) for k, v in start["headers"] if k.lower() != b"content-length"] + [(b"content-length", str(len(data)).encode())]
            await send(start)
            await send({"type": "http.response.body", "body": data})
        await self._app(scope, receive, later)


def _note_words(reader):
    """The same reader. What it answers to a question is also noted for the request that asked."""
    answer = reader.answer

    def noting(document, question, reading):
        found = answer(document, question, reading)
        if found and found.value and (words := _words.get()) is not None:
            words.append(found.value)
        return found
    reader.answer = noting
    return reader


def create(test: Path = TEST, rent: Path = RENT, **options):
    """The app of bundle/app.py, which can also open PDFs. A live Patram gets a short memory (RememberingReader). Only without a live Patram are the pages of the final test added, first in the
    list, and the made-up rent agreements beside the upload."""
    live = bool(os.environ.get("PATRAM_URL"))
    reader, has_test, has_rent = (RememberingReader(kasauti.app.reader_from_environment()), False, False) if live else load(test, rent)
    reader = _note_words(reader or kasauti.app.reader_from_environment())
    kasauti.app.SAMPLES = ({s.id: s for s in TEST_SAMPLES} if has_test else {}) | SAMPLES  # the app looks here for its samples
    app = with_pdf(create_app(reader, **options), {d.id: (d, rent / "documents" / d.name) for d in RENT_DOCUMENTS} if has_rent else {})
    app.add_middleware(PatramsWords)
    return app
