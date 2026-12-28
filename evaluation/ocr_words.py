"""Saves what the OCR tool reads on every page, so that the results are the same on every computer and need no OCR.

    python evaluation/ocr_words.py --split dev      about 1.5 seconds a page; pages that are saved already are skipped

One page is one line of JSON in evaluation/ocr_recordings/<split>.jsonl, found again by the hash of its pixels.
These are real OCR readings. Never edit them.
"""
import argparse
import hashlib
import json
import sys
import time
from functools import cached_property
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from evaluation.run_calls import pixel_hash  # noqa: E402
from kasauti.ocr import RapidOcr, Word  # noqa: E402
from kasauti.places import Layout  # noqa: E402

FOLDER = Path(__file__).resolve().parent / "ocr_recordings"
TIME_LIMIT = 120  # only for saving: a busy computer must not leave a page out


class RememberedLayout(Layout):
    """The engine runs many times on the same page here, so places that were found before are not searched again."""
    def __init__(self, found):
        super().__init__(found)
        self._found, self._seen = {}, {}

    def find(self, field):
        if field not in self._found:
            self._found[field] = super().find(field)
        return self._found[field]

    def sees(self, field):
        if field not in self._seen:
            self._seen[field] = super().sees(field)
        return self._seen[field]


class SavedPage:
    """The OCR tool as the engine sees it, for one page."""
    name = "RapidOCR (saved)"

    def __init__(self, record: dict):
        self.version, self.seconds, self._image = record["tool"], record["seconds"], record["image"]
        self._words = [Word(text, sure, tuple(box), line, tuple(flat)) for text, sure, box, line, flat in record["words"]]

    @cached_property
    def layout(self) -> "RememberedLayout":
        return RememberedLayout(self._words)

    def words(self, image) -> list[Word]:
        if pixel_hash(image) != self._image:
            raise ValueError("these words belong to another page")
        return self._words


def load(split: str, folder: Path = FOLDER) -> dict[str, SavedPage]:
    """By pixel hash. Empty if nothing was saved."""
    path = folder / f"{split}.jsonl"
    records = map(json.loads, path.read_text(encoding="utf-8").splitlines()) if path.exists() else ()
    return {r["image"]: SavedPage(r) for r in records}


def missing(split: str, documents) -> str | None:
    """What to do if some pages have no saved words."""
    count = sum(item.ocr is None for _, item in documents)
    return f"{count} pages of {split} have no saved OCR words. First run: python evaluation/ocr_words.py --split {split}" if count else None


def digest(split: str, folder: Path = FOLDER) -> str | None:
    path = folder / f"{split}.jsonl"
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None


def save(split: str, documents, tool=None, folder: Path = FOLDER) -> int:
    """Reads the pages that are not saved yet. Returns how many that were."""
    tool, saved = tool or RapidOcr(TIME_LIMIT), load(split, folder)
    folder.mkdir(exist_ok=True)
    count = 0
    with (folder / f"{split}.jsonl").open("a", encoding="utf-8") as out:
        for truth, item in documents:
            image = item.document.image
            if pixel_hash(image) in saved:
                continue
            if not count:
                tool.words(image)  # the first page also loads the models, which is not part of its time
            started = time.monotonic()
            words = tool.words(image)
            record = {"document": truth["id"], "image": pixel_hash(image), "tool": tool.version,
                      "seconds": round(time.monotonic() - started, 2),
                      "words": [[w.text, w.confidence, w.box, w.line, w.flat] for w in words]}
            out.write(json.dumps(record, ensure_ascii=False) + "\n")
            count += 1
    return count


def main(argv=None) -> int:
    from evaluation import dataset
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--split", choices=dataset.SPLITS, required=True)
    split = parser.parse_args(argv).split
    print(f"Read {save(split, dataset.load(split))} pages. They are in evaluation/ocr_recordings/{split}.jsonl")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
