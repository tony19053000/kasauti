"""Patram's real answers for the sample documents, saved earlier. Used only if they exist and are complete.

evaluation/calls.py --save-samples writes the file from real replies. Nothing in it may ever be written by hand.
"""
import hashlib
import json
from pathlib import Path

from .models import Answer, pixel_hash
from .readers import LiveReader, READ_PROMPT, ReaderError
from .samples import SAMPLES
from .standin import asked_words
from .straighten import level_copy

FILE = Path(__file__).parent / "sample_data" / "recorded.jsonl"
REVISION = "02bef1fe7f87ee19288aacca852a7314567e3d96"  # the exact model that was tested (gpu/GPU_REPORT.md)
MISSING = "This was not asked when Patram's answers were saved."


def _reading_of(document) -> tuple[str, str]:
    """Where the reply to the first reading is found. Patram reads a level copy of a tilted page (see LiveReader.read)."""
    return pixel_hash(level_copy(document.image)), READ_PROMPT


class SavedReader(LiveReader):
    """LiveReader with only the network request replaced: same questions, same close-ups, same parser."""
    name = "Patram 1.5 (saved answers)"
    mode = "recorded"

    def __init__(self, replies: dict[tuple[str, str], tuple[str, bool]]):
        self._replies = replies

    def read(self, document):
        """None for a page that was never shown to Patram, like the stand-in reader."""
        return super().read(document) if _reading_of(document) in self._replies else None

    def answer(self, document, question, reading):
        """Patram was not asked this question. A detail it did read is given if the question names exactly that one."""
        asked = asked_words(question)
        named = [f for f in reading.fields if f.value and asked and asked_words(f.label) == asked]
        return Answer(named[0].value, named[0].key, named[0].kind, named[0].quote, unclear=named[0].unclear) if len(named) == 1 else None

    def _ask(self, image, prompt, max_tokens):
        found = self._replies.get((pixel_hash(image), prompt))
        if found is None:
            raise ReaderError(MISSING)  # inside an investigation this only means "cannot tell"
        return found


def engine() -> str:
    """Another engine may ask for other close-ups, so the saved replies are only complete for the one they were saved with."""
    files = sorted(Path(__file__).parent.glob("*.py"))
    return hashlib.sha256(b"\0".join(f.name.encode() + f.read_bytes() for f in files)).hexdigest()


def _digest(lines: list[str]) -> str:
    return hashlib.sha256("\n".join(lines).encode()).hexdigest()


def save(records: list[dict], path: Path | None = None) -> None:
    """Called only when no reply is missing (evaluation/calls.py). The first line lets load() check that nothing was lost."""
    lines = [json.dumps(r, ensure_ascii=False) for r in records]
    first = json.dumps({"complete_for_engine": engine(), "replies": len(lines), "digest": _digest(lines)})
    (path or FILE).write_text("\n".join([first, *lines]) + "\n", encoding="utf-8")


def load(path: Path | None = None) -> SavedReader | None:
    """None unless every real reply that the five samples need is there: the readings, the close-ups, the spellings and the
    points. Then the samples stay in stand-in mode."""
    try:
        first, *lines = (path or FILE).read_text(encoding="utf-8").splitlines()
        if json.loads(first) != {"complete_for_engine": engine(), "replies": len(lines), "digest": _digest(lines)}:
            return None
        records = [json.loads(line) for line in lines]
        if any(r["revision"] != REVISION for r in records):
            return None
        replies = {(r["image"], r["prompt"]): (r["reply"], r["cut_off"]) for r in records if not r["sample"]}
    except (OSError, ValueError, KeyError, TypeError):
        return None
    from .app import load_image
    pages = [load_image(s.image.name, s.image.read_bytes()) for s in SAMPLES.values()]
    return SavedReader(replies) if all(_reading_of(p) in replies for p in pages) else None
