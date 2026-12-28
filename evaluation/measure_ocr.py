"""Measures the outside reader (OCR) on the 24 development pages, in about half a minute. It uses the saved OCR words.

    python evaluation/measure_ocr.py

Part 1 and 2 are real: real OCR on the pages, compared with the truth. The value and quote that Patram would give are
taken from the truth, or changed by one digit or letter. Part 3 runs the whole engine, but Patram's replies in it are
SIMULATED: their mistakes are random, so they never coincide with OCR's. Real mistakes may. Part 3 is not a result.
"""
import json
import random
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from evaluation import dataset, methods, simulate  # noqa: E402
from evaluation.matcher import tokens  # noqa: E402
from evaluation.scoring import score_document, summarise  # noqa: E402
from kasauti import tools  # noqa: E402
from kasauti.models import Field  # noqa: E402
from kasauti.places import Layout  # noqa: E402
from kasauti.readers import parse_point, parse_reading  # noqa: E402

QUOTES = {"label and value": lambda truth, v, shown: f"{v['label']} {shown}",
          "line of the page": lambda truth, v, shown: next(
              (line.replace(v["text"], shown) for line in truth["page_text"] if v["text"] in line and line != v["text"]),
              f"{v['label']} {shown}"),
          "no quote": lambda truth, v, shown: None}


def words_found(documents) -> tuple[int, int]:
    """How many of the printed words OCR reads exactly, wherever they are."""
    found = printed = 0
    for truth, item in documents:
        page = Counter(tokens(" ".join(truth["page_text"])))
        read = Counter(tokens(" ".join(w.text for w in item.ocr.words(item.document.image))))
        found, printed = found + (page & read).total(), printed + page.total()
    return found, printed


def on_spot(box, truth) -> bool:
    """The middle of the found box is on the printed value, with a little room at the edges."""
    x, y = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    side, top = (truth[2] - truth[0]) * 0.15 + 0.004, (truth[3] - truth[1]) * 0.4
    return truth[0] - side <= x <= truth[2] + side and truth[1] - top <= y <= truth[3] + top


def copies(truth, value) -> list:
    """Every place where the page prints this same text. A box on another copy is still on the wrong detail."""
    return [v["box"] for v in truth["values"] if v["text"] == value["text"] and v is not value]


def places(documents, quote, changed: bool) -> Counter:
    count = Counter()
    for truth, item in documents:
        layout, rng = Layout(item.ocr.words(item.document.image)), random.Random(1)
        for v in truth["values"]:
            shown = simulate._misread(rng, v) if changed else v["text"]
            field = Field(v["id"], v["label"], shown, v["kind"], quote(truth, v, shown))
            place = layout.find(field)
            count[tools.second_reader(field, place).result] += 1
            if not place or not place.box:
                count["no box"] += 1
            else:
                where = "right" if on_spot(place.box, v["box"]) else "copy" if any(on_spot(place.box, b) for b in copies(truth, v)) else "wrong"
                count[f"{'certain' if place.certain else 'likely'} box, {where}"] += 1
    return count


class Invented:
    """SIMULATED Patram. With points=False it can never say where anything is."""
    name, mode, calls, seconds = "SIMULATED", "recorded", 0, 0.0

    def __init__(self, truth, points):
        self.truth, self.points, self.reading = truth, points, None

    def read(self, document):
        self.reading = parse_reading(simulate._reading(self.truth, 0))
        return self.reading

    def _look(self, box, spelled):
        reply = simulate.close_up(self.truth, box, spelled, random.Random(f"{self.truth['id']}{box}"))
        return reply if spelled else json.loads(reply)["value"]

    def read_region(self, document, box, kind):
        return self._look(box, False)

    def spell(self, document, box):
        return self._look(box, True)

    def point(self, document, label, kind):
        return parse_point(simulate._point(self.truth, label, random.Random(f"{self.truth['id']}{label}"))) if self.points else None


def engine(documents, points: bool, **how) -> dict:
    scores, planted = [], 0
    for truth, item in documents:
        outcome = methods.kasauti(item, Invented(truth, points), **how)
        scores.append(score_document(truth, outcome))
        wrong = {i for p in truth["problems"] for i in p["values"]} | (
            {"total_marks"} if any("total" in p["values"] for p in truth["problems"]) else set())
        planted += sum(v["status"] == "accept" and v["key"] in wrong for v in outcome.values)
    s = summarise(scores, intervals=False)
    return {"accepted": s["accepted_of_printed"], "wrong among accepted": s["wrong_among_accepted"],
            "planted mistakes caught": s["problems_caught"], "correct pages flagged": s["correct_documents_flagged"],
            "of those, really misread": s["flagged_after_a_misreading"], "accepted parts of a planted mistake": planted}


def main() -> int:
    documents = dataset.load("dev")
    seconds = [item.ocr.seconds for _, item in documents]
    found, printed = words_found(documents)
    print(f"1. {len(documents)} development pages, {sum(seconds) / len(seconds):.2f} seconds a page (slowest {max(seconds):.2f}). "
          f"Words read exactly: {found} of {printed} ({found / printed:.1%})")
    print("\n2. Where OCR finds a value and what the second reader says")
    for name, quote in QUOTES.items():
        for changed in (False, True):
            print(f"   {name}, {'one character wrong' if changed else 'value right'}: "
                  + json.dumps(dict(sorted(places(documents, quote, changed).items()))))
    print("\n3. *** SIMULATED Patram, real OCR. NOT A RESULT ***")
    for points in (True, False):
        for name, how in {"OCR says nothing": {"switched_off": "outside_reader"}, "with OCR": {}}.items():
            shown = {k: f"{v['share']:.1%} ({v['count']}/{v['of']})" if isinstance(v, dict) and v["of"] else v
                     for k, v in engine(documents, points, **how).items()}
            print(f"   Patram {'can point' if points else 'cannot point'}, {name}: {json.dumps(shown)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
