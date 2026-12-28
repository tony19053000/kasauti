"""The sample sets of documents, and answers for them that were PREPARED BY HAND. None of these answers came from Patram.

make_samples.py draws the pages and writes the answers, both from one description. They are for development only: never report
anything from here as a result. The reader says "standin", and the page must show that."""
import json
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from kasauti import recorded
from kasauti.models import Document, Field, Reading, Relation
from kasauti.standin import Prepared, StandInReader

HERE = Path(__file__).resolve().parent
IMAGES, ANSWERS = HERE / "samples", HERE / "sample_data" / "prepared.json"


@dataclass(frozen=True)
class SampleSet:
    id: str
    title: str
    description: str
    files: tuple[str, ...]


SETS = {s.id: s for s in (
    SampleSet("application_problem", "Application with two mismatches",
              "A certificate, a mark sheet and an application form of one person. The form gives another birth date and spells the father's name differently.",
              ("certificate.png", "mark_sheet.png", "form_with_mistakes.png")),
    SampleSet("application_correct", "Correct application", "The same certificate and mark sheet with a form that fits them.",
              ("certificate.png", "mark_sheet.png", "form_correct.png")),
)}


@cache
def prepared() -> dict[str, Prepared]:
    """By the hash of the file, like kasauti/standin.py."""
    found = {}
    for sha, page in json.loads(ANSWERS.read_text(encoding="utf-8"))["pages"].items():
        fields = tuple(Field(**f | {"box": tuple(f["box"])}) for f in page["fields"])
        relations = tuple(Relation(r["type"], tuple(r["keys"])) for r in page["relations"])
        found[sha] = Prepared(Reading(page["type"], page["summary"], fields, relations), "name")
    return found


class SetReader(StandInReader):
    """StandInReader that also knows the pages of the sample sets. Any other page gets no answer."""

    def read(self, document):
        own = prepared().get(document.sha256)
        return own.reading if own else super().read(document)

    def read_region(self, document, box, kind):
        own = prepared().get(document.sha256)
        if not own:
            return super().read_region(document, box, kind)
        return next((f.value for f in own.reading.fields if f.box == box), None)


# --- Patram's real answers for the sets ---

RECORDED = HERE / "sample_data" / "recorded.jsonl"


def save(records: list[dict], path: Path | None = None) -> None:
    """Called only when no reply is missing (bundle/calls.py). Never write this file by hand."""
    recorded.save(records, path or RECORDED)


def load(path: Path | None = None) -> recorded.SavedReader | None:
    """Patram's saved answers, or None unless every reply is there for this exact engine. Then the sets stay in stand-in mode."""
    try:
        first, *lines = (path or RECORDED).read_text(encoding="utf-8").splitlines()
        if json.loads(first) != {"complete_for_engine": recorded.engine(), "replies": len(lines), "digest": recorded._digest(lines)}:
            return None
        records = [json.loads(line) for line in lines]
        if any(r["revision"] != recorded.REVISION for r in records):
            return None
        replies = {(r["image"], r["prompt"]): (r["reply"], r["cut_off"]) for r in records if not r["sample"]}
        pages = [Document.from_bytes(f, (IMAGES / f).read_bytes()) for s in SETS.values() for f in s.files]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return recorded.SavedReader(replies) if all(recorded._reading_of(p) in replies for p in pages) else None
