"""POST /api/pdf: the pages of a PDF as pictures. Everything else goes to the app of bundle/app.py, unchanged."""
import asyncio
import base64
import json
import os
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from threading import BoundedSemaphore

from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException
from starlette.responses import FileResponse, Response

from kasauti.app import MB, ApiError, _display_name, _error

from .worker import MOST_PAGES

MAX_PDF_BYTES = 15 * MB
MOST_AT_ONCE = 6  # pages that are checked in one go
SECONDS = 25
WORKER = Path(__file__).with_name("worker.py")
SAFE = "PATH", "LANG", "LC_ALL", "LD_LIBRARY_PATH", "SYSTEMROOT"  # what the worker gets to know. Never Patram's key
REFUSED = {
    "not_a_pdf": (415, "This file is not a PDF, although it may be named so."),
    "password": (400, "This PDF is protected with a password. Save a copy without the password, then choose that."),
    "damaged": (400, "This PDF could not be opened. It may be damaged. Try to save it again, or choose a picture of the page."),
    "no_pages": (400, "No pages were found in this PDF."),
    "too_many_pages": (413, f"This PDF has more than {MOST_PAGES} pages. Save the pages you need as a smaller PDF."),
    "page_shape": (400, "A page of this PDF is extremely narrow, so it cannot be shown. Choose a picture of the page instead."),
    "no_such_page": (400, "This PDF does not have that page."),
    "too_slow": (413, "Drawing the pages of this PDF takes too long. Save the pages you need as a smaller PDF, or as pictures."),
}
PLACES, WAIT = 2, 3.0  # so many PDFs are drawn at the same time; how long another one waits for a place, in seconds
_places = BoundedSemaphore(PLACES)
_drawers = ThreadPoolExecutor(PLACES, thread_name_prefix="pdf")  # own threads, so that a slow PDF never takes one from the rest of the app


def draw(data: bytes, *words: str, seconds: float = SECONDS) -> dict:
    """The answer of worker.py, with each picture under "picture". ApiError if there is none."""
    try:
        done = subprocess.run([sys.executable, "-I", str(WORKER), *words], input=data, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=seconds,
                              env={k: os.environ[k] for k in SAFE if k in os.environ})
    except subprocess.TimeoutExpired:
        raise ApiError(REFUSED["too_slow"][0], "pdf_too_slow", REFUSED["too_slow"][1]) from None
    first, _, pictures = done.stdout.partition(b"\n")
    try:
        head = json.loads(first)
    except ValueError:  # the process ended in the middle of its work
        head = {"refused": "damaged"}
    if code := head.get("refused"):
        raise ApiError(REFUSED[code][0], code if code == "not_a_pdf" else f"pdf_{code}", REFUSED[code][1])
    at = 0
    for page in head["pages"]:
        size = page.pop("bytes")
        page["picture"], at = pictures[at:at + size], at + size
    return head


async def in_turn(work):
    """Runs this in one of the few places. Waiting blocks nobody else, and after a short while the answer is "busy"."""
    until = time.monotonic() + WAIT
    while not _places.acquire(blocking=False):
        if time.monotonic() > until:
            raise ApiError(503, "pdf_busy", "Other PDFs are being opened right now. Please try again in a moment.")
        await asyncio.sleep(0.05)
    try:
        job = _drawers.submit(work)
    except BaseException:
        _places.release()
        raise
    job.add_done_callback(lambda _: _places.release())  # the place is free when the work is over, also if nobody waits for it any more
    return await asyncio.wrap_future(job)


@dataclass(frozen=True)
class TryDocument:
    """A document that a visitor can put into the upload box with one click."""
    id: str
    name: str
    title: str
    pages: str = ""  # the pages of a PDF, such as "1,2"; empty for a picture


def with_pdf(app: FastAPI, documents: dict[str, tuple[TryDocument, Path]] | None = None) -> FastAPI:
    """The same app with the addresses for PDFs and for the documents to try."""
    documents = documents or {}
    outer = FastAPI(title="Kasauti", docs_url=None, redoc_url=None, openapi_url=None)

    @outer.middleware("http")
    async def limit_body(request: Request, call_next):
        if request.method == "POST" and request.url.path == "/api/pdf":
            length = request.headers.get("content-length", "")
            if not length.isdecimal():
                return _error(411, "length_required", "The upload did not state its size.")
            if int(length) > MAX_PDF_BYTES + MB // 16:
                return _error(413, "pdf_too_large", "The PDF is larger than 15 MB. Save the pages you need as a smaller PDF.")
        return await call_next(request)

    @outer.exception_handler(ApiError)
    async def api_error(_, error: ApiError):
        return _error(error.status, error.code, error.message)

    @outer.exception_handler(HTTPException)
    async def http_error(_, error: HTTPException):
        return _error(error.status_code, "bad_request", "The request could not be understood.", error.headers)

    @outer.exception_handler(RequestValidationError)
    async def invalid_request(*_):
        return _error(422, "invalid_request", "The form was not filled in correctly.")

    @outer.post("/api/pdf")
    async def pages_of_pdf(file: UploadFile = File(), pages: str | None = Form(None)):
        data = await file.read()
        if not data:
            raise ApiError(400, "pdf_empty", "This file is empty.")
        if len(data) > MAX_PDF_BYTES:
            raise ApiError(413, "pdf_too_large", "The PDF is larger than 15 MB. Save the pages you need as a smaller PDF.")
        if pages is None:
            words, kind = ("look",), "jpeg"
        else:
            if not re.fullmatch(r"[0-9]{1,4}(,[0-9]{1,4})*", pages):
                raise ApiError(400, "pdf_no_such_page", REFUSED["no_such_page"][1])
            chosen = sorted({int(n) for n in pages.split(",")})
            if len(chosen) > MOST_AT_ONCE:
                raise ApiError(400, "pdf_too_many_chosen", f"Choose up to {MOST_AT_ONCE} pages at a time.")
            words, kind = ("pages", ",".join(map(str, chosen))), "png"

        def work() -> bytes:
            answer = draw(data, *words)
            pages = [{k: p[k] for k in ("number", "width", "height")} | {"image": f"data:image/{kind};base64,{base64.b64encode(p['picture']).decode()}"} for p in answer["pages"]]
            return json.dumps({"name": _display_name(file.filename), "page_count": answer["page_count"], "most_at_once": MOST_AT_ONCE, "pages": pages}).encode()
        return Response(await in_turn(work), media_type="application/json")

    @outer.get("/api/try")
    def documents_to_try():
        return {"documents": [{"id": d.id, "name": d.name, "title": d.title, "url": f"/api/try/{d.id}"} for d, _ in documents.values()]}

    @outer.get("/api/try/{document_id}")
    def document_to_try(document_id: str):
        if document_id not in documents:
            raise ApiError(404, "unknown_document", "There is no document with this name.")
        document, path = documents[document_id]
        return FileResponse(path, filename=document.name)

    outer.mount("/", app)
    return outer
