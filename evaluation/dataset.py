"""Loads documents with their truth, and checks that the two belong together."""
import json
from pathlib import Path

from evaluation import cord, labels, ocr_words
from evaluation.matcher import plain
from evaluation.methods import Item
from evaluation.run_calls import pixel_hash
from kasauti.models import KINDS, Document

DATA = Path(__file__).resolve().parent / "data"
SPLITS = ("dev", "final", "handwriting", *cord.SPLITS)  # handwriting is made by handwriting.py
PLACES = ("page", "typed_file", "none")


class DataError(RuntimeError):
    """The documents or their truth are not usable."""


def check_truth(truth: dict) -> list[str]:
    """What is wrong with one truth entry."""
    wrong = []
    for name in ("id", "file", "type", "condition", "values", "problems", "page_text"):
        if name not in truth:
            wrong.append(f"'{name}' is missing")
    if wrong:
        return wrong
    ids = [v.get("id") for v in truth["values"]]
    if len(ids) != len(set(ids)) or not ids:
        wrong.append("every value needs its own id")
    page = plain(" ".join(truth["page_text"]))
    for v in truth["values"]:
        if v.get("kind") not in KINDS or not v.get("label") or not v.get("text"):
            wrong.append(f"value {v.get('id')} needs a label, a text and a kind from {KINDS}")
        elif plain(v["text"]) not in page:
            wrong.append(f"value {v['id']} ({v['text']}) is not in page_text")
    for p in truth["problems"]:
        if p.get("where") not in PLACES or not p.get("values") or not set(p["values"]) <= set(ids):
            wrong.append(f"problem {p.get('type')} needs 'where' from {PLACES} and the ids of its values")
    return wrong


def load(split: str, data: Path = DATA) -> list[tuple[dict, Item]]:
    if split in cord.SPLITS:
        try:
            return [(labels.mark(truth), item) for truth, item in cord.load(split)]
        except (OSError, ValueError) as error:
            raise DataError(f"The receipts cannot be used: {error}") from None
    path = data / split / "truth.json"
    if not path.exists():
        raise DataError(f"{path} does not exist.")
    whole = json.loads(path.read_text(encoding="utf-8"))
    loaded, read_by_ocr = [], ocr_words.load(split)
    for truth in whole["documents"]:
        if wrong := check_truth(truth):
            raise DataError(f"{truth.get('id')}: " + "; ".join(wrong))
        document = Document.from_bytes(truth["id"], (data / split / truth["file"]).read_bytes())
        if truth.get("pixels") != pixel_hash(document.image):
            raise DataError(f"{truth['id']}: the image is not the one its truth was written for.")
        typed = truth.get("typed_file")
        item = Item(document, (data / split / typed["file"]).read_bytes() if typed else None, typed and typed["row"]["roll_number"],
                    read_by_ocr.get(truth["pixels"]))
        loaded.append((labels.mark(truth), item))
    return loaded
