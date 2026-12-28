"""The web app with one more page of the API: several documents together. kasauti/app.py stays as it is and is mounted inside.

    .venv/bin/python -m uvicorn bundle.app:app --host 127.0.0.1 --port 8000
"""
import secrets
import time

from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse
from starlette.exceptions import HTTPException

from kasauti.app import (MAX_RECORDS_BYTES, MB, ROOT, ApiError, _display_name, _error, create_app as create_single_app, load_image,
                         pass_mark_from_environment, reader_from_environment)
from kasauti.investigator import investigate
from kasauti.models import pixel_hash
from kasauti.ocr import OcrTool, RapidOcr
from kasauti.readers import Reader, ReaderError
from kasauti.records import RecordsError, load_records

from .compare import compare
from . import samples as sets
from .samples import IMAGES, SETS, SetReader

LEAST, MOST = 2, 6
MAX_BODY_BYTES = MOST * 15 * MB + 3 * MB  # every picture may be as large as one alone, plus a typed file


def create_app(reader: Reader | None = None, web=ROOT / "web", ocr: OcrTool | None = None) -> FastAPI:
    reader = reader or reader_from_environment()
    ocr = ocr or RapidOcr()
    pass_mark = pass_mark_from_environment()
    saved = sets.load()  # Patram's real answers for the sample sets, only if they are complete
    app = FastAPI(title="Kasauti")

    @app.middleware("http")
    async def limit_body(request: Request, call_next):
        if request.method == "POST" and request.url.path == "/api/bundle":
            length = request.headers.get("content-length", "")
            if not length.isdecimal():
                return _error(411, "length_required", "The upload did not state its size.")
            if int(length) > MAX_BODY_BYTES:
                return _error(413, "upload_too_large", f"The upload is too large. Up to {MOST} images of 15 MB and one typed file of 2 MB can be sent.")
        return await call_next(request)

    @app.exception_handler(ApiError)
    async def api_error(_, error: ApiError):
        return _error(error.status, error.code, error.message)

    @app.exception_handler(HTTPException)
    async def http_error(_, error: HTTPException):
        code, message = {404: ("not_found", "This was not found."), 405: ("method_not_allowed", "This action is not supported here.")}.get(
            error.status_code, ("bad_request", "The request could not be understood."))
        return _error(error.status_code, code, message, error.headers)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(*_):
        return _error(422, "invalid_request", "The form was not filled in correctly.")

    @app.exception_handler(Exception)
    async def unexpected(*_):
        return _error(500, "internal_error", "Something went wrong inside Kasauti.")

    def find_set(set_id: str):
        if set_id not in SETS:
            raise ApiError(404, "unknown_sample", "There is no set of samples with this name.")
        return SETS[set_id]

    @app.get("/api/bundle/samples")
    def sample_sets():
        return {"samples": [{"id": s.id, "title": s.title, "description": s.description,
                             "documents": [{"name": f, "image_url": f"/api/bundle/samples/{s.id}/{n}/image"} for n, f in enumerate(s.files)]}
                            for s in SETS.values()]}

    @app.get("/api/bundle/samples/{set_id}/{number}/image")
    def sample_image(set_id: str, number: int):
        files = find_set(set_id).files
        if not 0 <= number < len(files):
            raise ApiError(404, "unknown_sample", "This set has no document with this number.")
        return FileResponse(IMAGES / files[number])

    @app.post("/api/bundle")
    def run_bundle(files: list[UploadFile] | None = File(None), sample_id: str | None = Form(None), records: UploadFile | None = File(None)):
        started = time.monotonic()
        files = files or []
        if bool(files) == bool(sample_id):
            raise ApiError(400, "choose_one", "Please send either files or a set of samples, and only one of them.")
        if files and not LEAST <= len(files) <= MOST:
            raise ApiError(400, "wrong_number", f"Please choose {LEAST} to {MOST} documents. You sent {len(files)}.")
        if sample_id:
            sent = [(name, (IMAGES / name).read_bytes()) for name in find_set(sample_id).files]
        else:
            sent = [(_display_name(f.filename), f.file.read()) for f in files]
        documents = []
        for name, data in sent:  # all files are checked before the first one is investigated
            try:
                documents.append(load_image(name, data))
            except ApiError as error:
                raise ApiError(error.status, error.code, f"{name}: {error.message}") from None
        rows = records_name = None
        if records:
            typed, records_name = records.file.read(), _display_name(records.filename, "typed file")
            if len(typed) > MAX_RECORDS_BYTES:
                raise ApiError(413, "records_too_large", "The typed results file is larger than 2 MB.")
            try:
                rows = load_records(typed)
            except RecordsError as error:
                raise ApiError(400, "bad_records", str(error)) from None
        first: dict[str, int] = {}
        copies = {n: earlier for n, d in enumerate(documents) if (earlier := first.setdefault(pixel_hash(d.image), n)) != n}
        if len(first) < LEAST:
            raise ApiError(400, "same_file", "These files are all the same picture. Please choose at least two different documents.")
        # Without Patram, a set gets Patram's saved answers. Until they are complete it gets the prepared ones, and SetReader
        # says "standin", so nobody can mistake them.
        used = reader
        if sample_id and reader.mode != "live":
            used = saved or SetReader()
        elif reader.mode == "standin":
            used = SetReader()
        entries, results = [], []
        for n, document in enumerate(documents):
            result = error = None
            if n in copies:
                pass
            else:
                try:
                    result = investigate(document, used, None, rows, pass_mark, records_name=records_name, ocr=ocr)
                except ReaderError as failed:  # the other documents can still be compared
                    error = {"code": "reader_failed", "message": str(failed)}
            results.append(result)
            entries.append({"name": document.name, "same_as": copies.get(n), "error": error, "result": result})
        if all(e["error"] for e in entries if e["same_as"] is None):
            raise ApiError(502, "reader_failed", next(e["error"]["message"] for e in entries if e["error"]))
        return {"id": f"set_{secrets.token_hex(4)}", "reader": {"name": used.name, "mode": used.mode}, "sample_id": sample_id,
                "records_name": records_name, "documents": entries, **compare(results, [d.name for d in documents], copies),
                "seconds": round(time.monotonic() - started, 2)}

    app.mount("/", create_single_app(reader, web, ocr), name="single")
    return app


app = create_app()
