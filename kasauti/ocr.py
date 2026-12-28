"""An ordinary OCR tool, used as a helper beside Patram. It never supplies an answer: only where something is
printed, and whether an outside reader sees the same thing. The rest of the code sees only Word and words().

The tool is RapidOCR (Apache-2.0) with the PP-OCRv6 small models that are inside its package (Apache-2.0, PaddleOCR),
running on the processor through ONNX Runtime (MIT). Nothing is downloaded while Kasauti runs. See THIRD_PARTY.md.
"""
import math
import re
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as TooLate
from dataclasses import dataclass
from functools import cached_property
from importlib import metadata, util
from pathlib import Path
from statistics import median
from typing import Protocol

from PIL import Image

from .models import Box

GLUED = re.compile(r"(?<=[^\W\d]:)(?=\w)")  # "Total:72" is a label and a value; "10:30" is one word
TIME_LIMIT = 20  # seconds for one page; a normal page takes 1 to 2
THREADS = 4
MODELS = {"Det": "PP-OCRv6_det_small.onnx", "Rec": "PP-OCRv6_rec_small.onnx",
          "Cls": "ch_ppocr_mobile_v2.0_cls_mobile.onnx"}


class OcrUnavailable(RuntimeError):
    """The tool gave nothing for this page. The message is safe to show to the user."""


@dataclass(frozen=True)
class Word:
    text: str
    confidence: float  # of its least certain character, 0 to 1
    box: Box           # fractions of the page
    line: int          # words the tool saw as one line of text share a number
    flat: Box          # in pixels, as if the page were not tilted: only for comparing words with each other


class OcrTool(Protocol):
    name: str
    version: str

    def words(self, image: Image.Image) -> list[Word]:
        """Everything printed on the page. An empty page gives an empty list. Raises OcrUnavailable."""


class RapidOcr:
    name = "RapidOCR"

    def __init__(self, time_limit: float = TIME_LIMIT):
        self._time_limit = time_limit
        # One page at a time. A page that takes too long is given up, but its work ends by itself in the background,
        # so this also stops slow pages from piling up. Waiting for another page counts towards the limit.
        self._worker = ThreadPoolExecutor(1, thread_name_prefix="ocr")

    @cached_property
    def version(self) -> str:
        try:
            return f"rapidocr {metadata.version('rapidocr')}, onnxruntime {metadata.version('onnxruntime')}, {MODELS['Rec']}"
        except metadata.PackageNotFoundError:
            return "not installed"

    def words(self, image: Image.Image) -> list[Word]:
        job = self._worker.submit(self._read, image)
        try:
            return job.result(self._time_limit)
        except TooLate:
            job.cancel()
            raise OcrUnavailable("The outside reader took too long.") from None
        except OcrUnavailable:
            raise
        except Exception:  # a helper must never stop an investigation
            raise OcrUnavailable("The outside reader could not read this page.") from None

    @cached_property
    def _engine(self):
        found = util.find_spec("rapidocr")
        if not found or not util.find_spec("onnxruntime"):
            raise OcrUnavailable("The outside reader is not installed.")
        paths = {part: Path(found.origin).parent / "models" / name for part, name in MODELS.items()}
        if not all(p.is_file() for p in paths.values()):  # without a path, RapidOCR would download the model
            raise OcrUnavailable("The outside reader is not installed completely.")
        from rapidocr import RapidOCR
        return RapidOCR(params={f"{part}.model_path": str(p) for part, p in paths.items()} | {
            "Global.log_level": "error", "EngineConfig.onnxruntime.intra_op_num_threads": THREADS,
            "EngineConfig.onnxruntime.inter_op_num_threads": 1})

    def _read(self, image: Image.Image) -> list[Word]:
        engine = self._engine
        import numpy
        found = engine(numpy.asarray(image.convert("RGB"))[:, :, ::-1], return_word_box=True, return_single_char_box=True)
        if not found.txts:
            return []
        lines = [(text, characters) for text, characters in zip(found.txts, found.word_results, strict=True)]
        return make_words(lines, [q.tolist() for q in found.boxes], image.size)


def make_words(lines, corners, size) -> list[Word]:
    """lines: the text, and (character, confidence, four corners) for every character that is not a space.
    corners: the four corners of every line, starting at its top left."""
    angle = _tilt(corners)
    words = []
    for number, (text, characters) in enumerate(lines):
        characters = [c for c in characters if c[0].strip()]
        if len("".join(text.split())) != len(characters):
            continue  # the positions do not belong to this text
        start = 0
        for part in GLUED.sub(" ", text).split():
            own, start = characters[start:start + len(part)], start + len(part)
            points = [p for _, _, box in own for p in box]
            flat = _around([_turn(p, -angle) for p in points])
            words.append(Word(part, round(float(min(c for _, c, _ in own)), 4), _within(_around(points), size), number,
                              tuple(round(v, 1) for v in flat)))
    return words


def _tilt(corners) -> float:
    """The usual angle of the longer lines. Short ones, such as single digits, say little about it."""
    lengths = [math.dist(q[0], q[1]) for q in corners]
    angles = [math.atan2(q[1][1] - q[0][1], q[1][0] - q[0][0])
              for q, length in zip(corners, lengths) if length >= max(lengths) / 3]
    return median(angles) if angles else 0.0


def _turn(point, angle: float) -> tuple[float, float]:
    x, y = point
    return x * math.cos(angle) - y * math.sin(angle), x * math.sin(angle) + y * math.cos(angle)


def _around(points) -> Box:
    xs, ys = zip(*points)
    return min(xs), min(ys), max(xs), max(ys)


def _within(box: Box, size) -> Box:
    """Fractions of the page, rounded so that the same page always gives the same box."""
    return tuple(round(min(max(value / size[i % 2], 0), 1), 4) for i, value in enumerate(box))
