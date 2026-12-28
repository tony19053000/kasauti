"""Pack the missing calls of several batches into one zip, so that Patram is loaded only once. Prompts come from the engine.

    .venv/bin/python gpu/plan_round.py round1 dev samples cord_dev --only read direct
    .venv/bin/python gpu/make_batch.py evaluation/calls/round1.zip --minutes 30

With --parts 2 the calls are shared between two zips (NAME_a, NAME_b) of about the same length, for two runs at once.
"""
import argparse
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from evaluation import calls  # noqa: E402
from evaluation.recordings import Recordings  # noqa: E402


def missing(job) -> list:
    batch, number, only = job
    purposes = [p for p in calls.BATCHES[batch][2] if p in only]
    document = calls.pages(batch)[number]
    found = calls.needed([document], Recordings.load(calls.RECORDINGS), purposes)
    return [(f"{batch}/{name}", purpose, call) for name, purpose, call in found if purpose in only]


def plan(batches, only=calls.MAIN) -> list:
    jobs = [(batch, number, tuple(only)) for batch in batches for number in range(len(calls.pages(batch)))]
    found = {}
    with ProcessPoolExecutor(4) as pool:  # every process loads whole sets; with 8 the memory of a 16 GB computer can run out
        for part in pool.map(missing, jobs):
            for item in part:
                found.setdefault(item[2].id, item)
    return sorted(found.values(), key=lambda item: calls.ORDER.index(item[1]))


SECONDS = {"read": 17, "direct": 23, "close_up": 1.7, "point": 4.7, "repeat": 17}  # measured on December 23, 2026


def share(todo: list, parts: int) -> list[list]:
    """The same number of seconds in each part. All calls of one page stay together."""
    pages, sums, out = {}, [0.0] * parts, [[] for _ in range(parts)]
    for item in todo:
        pages.setdefault(item[0], []).append(item)
    for items in sorted(pages.values(), key=lambda items: -sum(SECONDS[i[1]] for i in items)):
        part = sums.index(min(sums))
        sums[part] += sum(SECONDS[i[1]] for i in items)
        out[part] += items
    return [sorted(items, key=lambda item: calls.ORDER.index(item[1])) for items in out if items]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("name", help="name of the zip, and so of the recordings")
    parser.add_argument("batches", nargs="+", choices=calls.BATCHES)
    parser.add_argument("--only", nargs="+", choices=calls.ORDER, default=calls.MAIN)
    parser.add_argument("--parts", type=int, default=1, choices=(1, 2))
    a = parser.parse_args()
    todo = plan(a.batches, a.only)
    for (batch, purpose), count in sorted(Counter((name.split("/")[0], purpose) for name, purpose, _ in todo).items()):
        print(f"{batch:<12} {purpose:<9} {count}")
    if len(todo) < 30:
        print(*(f"{name} {purpose}" for name, purpose, _ in todo), sep="\n")
    if not todo:
        print("Nothing is missing.")
    parts = share(todo, a.parts)
    for letter, items in zip("ab", parts):
        name = f"{a.name}_{letter}" if len(parts) > 1 else a.name
        calls.pack(items, ROOT / "evaluation/calls" / f"{name}.zip")
        print(f"Packed {len(items)} calls in {name}.zip, about {sum(SECONDS[i[1]] for i in items) / 60:.0f} minutes and 5 for loading")
