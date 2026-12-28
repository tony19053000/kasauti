import io
import sys
import unicodedata
from pathlib import Path

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from kasauti.models import Document, Field, Reading, Relation  # noqa: E402
from kasauti.ocr import RapidOcr  # noqa: E402


def letters(name):
    """A name as Patram spells it: R a h u l S h a r m a"""
    return " ".join("".join(c for c in name if c.isalnum() or unicodedata.category(c)[0] == "M")) if name else None


class FakeReader:
    """Returns exactly what a test gives it, and records every close-up request."""
    name, mode = "Fake", "live"

    def __init__(self, reading, close_ups=None, answer=None):
        self.reading, self.close_ups, self.reply = reading, close_ups or {}, answer
        self.requests, self.pointed = [], []

    def read(self, document):
        return self.reading

    def answer(self, document, question, reading):
        return self.reply

    def read_region(self, document, box, kind):
        self.requests.append((box, kind))
        return self.shown(box)

    def shown(self, box):
        """What a close-up of this area shows."""
        field = next((f for f in self.reading.fields if f.box == box), None)
        value = self.close_ups.get(field.key, field.value) if field else None
        if isinstance(value, Exception):
            raise value
        return value

    def spell(self, document, box):
        self.requests.append((box, "name"))
        return letters(self.shown(box))

    def point(self, document, label, kind):
        self.pointed.append((label, kind))
        return None


class OncePerPage:
    """The real OCR tool, but every picture is read only once in a test run."""
    name, version, seen = "RapidOCR", "test", {}
    tool = RapidOcr(60)

    def words(self, image):
        key = image.tobytes()
        if key not in self.seen:
            self.seen[key] = self.tool.words(image)
        return self.seen[key]


def make_field(key, value, kind="number", place=0, **kw):
    box = (0.1, place / 50, 0.2, place / 50 + 0.01)
    return Field(key, key, value, kind, **({"quote": f"{key} {value}", "box": box} | kw))


def make_reading(values, relations=(), kinds=None):
    fields = tuple(make_field(k, v, (kinds or {}).get(k, "number"), i) for i, (k, v) in enumerate(values.items()))
    return Reading("Test", "", fields, tuple(Relation(t, tuple(keys)) for t, *keys in relations))


def png(size=(50, 50)):
    buffer = io.BytesIO()
    Image.new("RGB", size, "white").save(buffer, "PNG")
    return buffer.getvalue()


@pytest.fixture
def document():
    return Document.from_bytes("test.png", png())
