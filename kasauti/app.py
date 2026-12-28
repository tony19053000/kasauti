"""The web API described in docs/API_CONTRACT.md."""
import io
import logging
import os
import re
import warnings
from decimal import Decimal, InvalidOperation

from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image
from starlette.exceptions import HTTPException
from starlette.formparsers import MultiPartParser

from . import recorded
from .investigator import DEFAULT_PASS_MARK, investigate
from .models import Document
from .ocr import OcrTool, RapidOcr
from .readers import LiveReader, Reader, ReaderError
from .records import RecordsError, load_records
from .samples import ROOT, SAMPLES
from .standin import StandInReader

MB = 1024 * 1024
MAX_IMAGE_BYTES = 15 * MB
MAX_RECORDS_BYTES = 2 * MB
MAX_BODY_BYTES = 18 * MB
MAX_PIXELS = 40_000_000
MAX_QUESTION = 500
MultiPartParser.spool_max_size = MAX_BODY_BYTES  # keep uploads in memory, never in a temporary file


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str):
        self.status, self.code, self.message = status, code, message


def _error(status: int, code: str, message: str, headers=None) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message}}, status, headers=headers)


def reader_from_environment() -> Reader:
    url, model = os.environ.get("PATRAM_URL"), os.environ.get("PATRAM_MODEL")
    if not url:
        return recorded.load() or StandInReader()
    if not model:
        raise RuntimeError("PATRAM_MODEL must be set when PATRAM_URL is set.")
    return LiveReader(url, model, os.environ.get("PATRAM_KEY"))


def pass_mark_from_environment() -> Decimal:
    try:
        mark = Decimal(os.environ.get("KASAUTI_PASS_MARK") or DEFAULT_PASS_MARK)
        if 0 <= mark <= 100:
            return mark
    except InvalidOperation:
        pass
    raise RuntimeError("KASAUTI_PASS_MARK must be a number from 0 to 100.")


def load_image(name: str, data: bytes) -> Document:
    """Accept only real images that decode fully and are not too large."""
    if len(data) > MAX_IMAGE_BYTES:
        raise ApiError(413, "file_too_large", "The image is larger than 15 MB.")
    too_big = ApiError(413, "image_too_large", "The image has too many pixels. Please use a smaller one.")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data), formats=("PNG", "JPEG", "WEBP")) as image:
                if image.width * image.height > MAX_PIXELS:
                    raise too_big
            return Document.from_bytes(name, data)
    except ApiError:
        raise
    except Image.DecompressionBombError:
        raise too_big from None
    except Exception:  # damaged images raise many kinds of error
        raise ApiError(415, "not_an_image", "This is not a readable PNG, JPEG or WebP image.") from None


def _display_name(name: str | None, other: str = "document") -> str:
    """For showing only. It is never used to open or save a file."""
    return re.sub(r"[\x00-\x1f\x7f]", "", re.split(r"[\\/]", name or "")[-1])[:200] or other


def create_app(reader: Reader | None = None, web=ROOT / "web", ocr: OcrTool | None = None) -> FastAPI:
    reader = reader or reader_from_environment()
    ocr = ocr or RapidOcr()  # loads its models only when a page is first read
    pass_mark = pass_mark_from_environment()
    app = FastAPI(title="Kasauti")

    @app.middleware("http")
    async def limit_body(request: Request, call_next):
        if request.method == "POST":
            length = request.headers.get("content-length", "")
            if not length.isdecimal():
                return _error(411, "length_required", "The upload did not state its size.")
            if int(length) > MAX_BODY_BYTES:
                return _error(413, "file_too_large", "The upload is too large. Images can be up to 15 MB and "
                                                      "typed files up to 2 MB.")
        return await call_next(request)

    @app.exception_handler(ApiError)
    async def api_error(_, error: ApiError):
        return _error(error.status, error.code, error.message)

    @app.exception_handler(HTTPException)
    async def http_error(_, error: HTTPException):
        code, message = {404: ("not_found", "This was not found."),
                         405: ("method_not_allowed", "This action is not supported here.")}.get(
                             error.status_code, ("bad_request", "The request could not be understood."))
        return _error(error.status_code, code, message, error.headers)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(*_):
        return _error(422, "invalid_request", "The form was not filled in correctly.")

    @app.exception_handler(Exception)
    async def unexpected(*_):
        return _error(500, "internal_error", "Something went wrong inside Kasauti.")

    @app.get("/api/health")
    def health():
        return {"ok": True, "reader": {"name": reader.name, "mode": reader.mode}}

    @app.get("/api/samples")
    def samples():
        return {"samples": [{"id": s.id, "title": s.title, "description": s.description,
                             "image_url": f"/api/samples/{s.id}/image", "has_records": s.records is not None}
                            for s in SAMPLES.values()]}

    def find_sample(sample_id: str):
        if sample_id not in SAMPLES:
            raise ApiError(404, "unknown_sample", "There is no sample with this name.")
        return SAMPLES[sample_id]

    @app.get("/api/samples/{sample_id}/image")
    def sample_image(sample_id: str):
        return FileResponse(find_sample(sample_id).image)

    @app.get("/api/samples/{sample_id}/records")
    def sample_records(sample_id: str):
        records = find_sample(sample_id).records
        if not records:
            raise ApiError(404, "no_records", "This sample has no typed file.")
        return FileResponse(records, media_type="text/csv", filename=records.name)

    @app.post("/api/investigate")
    def run_investigation(file: UploadFile | None = File(None), sample_id: str | None = Form(None),
                          question: str | None = Form(None), records: UploadFile | None = File(None)):
        if bool(file) == bool(sample_id):
            raise ApiError(400, "choose_one", "Please send either a file or a sample, and only one of them.")
        if question and len(question) > MAX_QUESTION:
            raise ApiError(400, "question_too_long", f"The question can have up to {MAX_QUESTION} characters.")
        typed = records_name = None
        if sample_id:
            sample = find_sample(sample_id)
            document = load_image(sample.image.name, sample.image.read_bytes())
            if sample.records:
                typed, records_name = sample.records.read_bytes(), sample.records.name
        else:
            document = load_image(_display_name(file.filename), file.file.read())
        if records:
            typed, records_name = records.file.read(), _display_name(records.filename, "typed file")
            if len(typed) > MAX_RECORDS_BYTES:
                raise ApiError(413, "records_too_large", "The typed results file is larger than 2 MB.")
        try:
            rows = load_records(typed) if typed is not None else None
            return investigate(document, reader, question, rows, pass_mark, records_name=records_name,
                               ocr=ocr)
        except RecordsError as error:
            raise ApiError(400, "bad_records", str(error)) from None
        except ReaderError as error:
            raise ApiError(502, "reader_failed", str(error)) from None

    if web.is_dir():
        app.mount("/", StaticFiles(directory=web, html=True), name="web")
    else:
        logging.getLogger("uvicorn.error").warning("web/ is missing: only the API is available.")

        @app.get("/")
        def no_page():
            return PlainTextResponse("Kasauti is running, but its web page is not here yet.")

    return app


app = create_app()
