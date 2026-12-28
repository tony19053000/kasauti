"""Practice numbers: the engine alone on every old set, with Patram's recorded replies. The result is evaluation/new_final/.

    python tools/measure.py                 all sets, and what changed since the saved base
    python tools/measure.py final dev       only these
    python tools/measure.py --save NAME     keep this state as a base (in ~/.cache/kasauti_fresh/measure/)
    python tools/measure.py --against NAME  compare with it (default: v1)
    python tools/measure.py --echo          NOT A RESULT, an upper limit: every close-up that was never recorded is taken to repeat
                                            the first reading, also when that reading is wrong. No real run can accept more, right
                                            or wrong, on these pages.

The old test pages are development data now, so nothing printed here is a test result. A close-up that was never recorded gives
no reading: it can only lose an accepted value, never win one. How many were missing is printed."""
import json
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from evaluation import calls, dataset, methods  # noqa: E402
from evaluation.recordings import MissingReply, RecordedReader, Recordings  # noqa: E402
from evaluation.scoring import score_document, summarise  # noqa: E402

SETS = ("dev", "final", "handwriting", "cord_dev", "cord_final")
STORE = Path.home() / ".cache/kasauti_fresh/measure"
_shared = None
ECHO = "--echo" in sys.argv


class EchoReader(RecordedReader):
    """Repeats the first reading where no reply was recorded. Only for the upper limit."""
    first = None

    def _small(self, call, *args, **about):
        before = len(self.wanted)
        reply = super()._small(call, *args, **about)
        return reply if len(self.wanted) == before or about.get("label") else self.first

    @staticmethod
    def watch():
        from kasauti import tools

        def wrap(look, spelled):
            def inner(reader, document, field, *more):
                reader.first = " ".join(tools.squeezed(field.value)) if spelled else field.value
                return look(reader, document, field, *more)
            return inner
        tools.squeezed = lambda text: "".join(tools.words(text))
        tools.zoom_in, tools.spell = wrap(tools.zoom_in, False), wrap(tools.spell, True)


def _page(number: int) -> dict:
    truth, item, recordings = *_shared[0][number], _shared[1]
    reports, real, wanted = [], methods.investigate, []

    def watched(*args, **kw):
        reports.append(real(*args, **kw))
        return reports[-1]
    methods.investigate = watched
    try:
        outcome = methods.kasauti(item, (EchoReader if ECHO else RecordedReader)(recordings, wanted=wanted))
    except MissingReply:
        return {"id": truth["id"], "missing": "the page itself"}
    finally:
        methods.investigate = real
    score = score_document(truth, outcome)
    details = {(d["label"], d["read"]): d["result"] for d in score.details}
    report = reports[-1] if reports else {"findings": []}
    return {"id": truth["id"], "type": truth["type"], "score": score, "calls": len({c.id for c in wanted}), "truth_problems": [p["type"] for p in truth["problems"]],
            "caught": [p["caught"] for p in score.problems], "alarms": [a.get("texts") or a["keys"] for a in outcome.alarms],
            "values": [[v["label"], v["value"], v["status"], details.get((v["label"], v["value"]), "right")] for v in outcome.values],
            "findings": [[f["label"], f["answer"], f["status"], f["outcome"], f["reason"]] for f in report["findings"]]}


def measure(split: str, recordings: Recordings) -> list[dict]:
    global _shared
    documents = dataset.load(split)
    _shared = documents, recordings
    with ProcessPoolExecutor(3, get_context("fork")) as pool:
        return list(pool.map(_page, range(len(documents)), chunksize=2))


def show(split: str, pages: list[dict]) -> dict:
    done = [p for p in pages if "score" in p]
    s = summarise([p["score"] for p in done], False)

    def part(name):
        return f"{s[name]['count']}/{s[name]['of']}" if isinstance(s.get(name), dict) and "of" in s[name] else str(s.get(name))
    return {"set": split, "accepted": part("accepted_of_printed"), "wrong among accepted": part("wrong_among_accepted"), "best case": part("wrong_among_accepted_best_case"),
            "mistakes named": part("problems_caught"), "false alarms": part("correct_documents_flagged"), "alarms elsewhere": str(s.get("alarms_in_the_wrong_place")),
            "missing calls": sum(p["calls"] for p in done), "pages": len(done)}


def changes(old: list[dict], new: list[dict]) -> None:
    before = {p["id"]: p for p in old}
    for page in new:
        was = before.get(page["id"])
        if not was or "score" not in page or "score" not in was:
            continue
        a, b = (Counter((v[0], v[1], v[3]) for v in p["values"] if v[2] == "accept") for p in (was, page))
        lines = [f"+ {x}" for x in (b - a)] + [f"- {x}" for x in (a - b)]
        if was["alarms"] != page["alarms"] or was["caught"] != page["caught"]:
            lines.append(f"alarms {was['alarms']} -> {page['alarms']}; planted {page['truth_problems']} caught {was['caught']} -> {page['caught']}")
        if lines:
            print(page["id"], *(lines if "-v" in sys.argv else lines[-3:]), sep="\n   ")


def main() -> None:
    import pickle
    args = [a for a in sys.argv[1:] if a != "--echo"]
    if ECHO:
        EchoReader.watch()
        print("UPPER LIMIT, NOT A RESULT: missing close-ups repeat the first reading, right or wrong.")
    save = args.pop(args.index("--save") + 1) if "--save" in args else None
    against = args.pop(args.index("--against") + 1) if "--against" in args else "v1"
    wanted = [a for a in args if a in SETS] or SETS
    recordings, rows = Recordings.load(calls.RECORDINGS), []
    STORE.mkdir(parents=True, exist_ok=True)
    for split in wanted:
        pages = measure(split, recordings)
        base = STORE / f"{against}_{split}.pickle"
        if base.exists() and not save:
            old = pickle.loads(base.read_bytes())
            rows.append(show(split, old) | {"set": f"{split} ({against})"})
            changes(old, pages)
        rows.append(show(split, pages))
        (STORE / f"{save or 'now'}_{split}.pickle").write_bytes(pickle.dumps(pages))
    for row in rows:
        print(" | ".join(f"{k} {v}" if n else f"{v:<18}" for n, (k, v) in enumerate(row.items())))


if __name__ == "__main__":
    main()
