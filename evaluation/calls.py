"""Lists the Patram calls that are still needed, in the order they should run, and packs the next batch for the GPU.

    python evaluation/calls.py                    pack the next batch that is not finished
    python evaluation/calls.py --batch final      pack this batch instead; only its own pages are looked at
    python evaluation/calls.py --plan             show all batches with their expected calls and hours (some minutes)

Save the replies in evaluation/recordings/ and run it again. A batch takes at most three rounds: the readings; then the
close-ups of everything OCR can place, and the points for the rest; then the close-ups around those points.
"""
import argparse
import io
import json
import sys
import zipfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from evaluation import dataset, methods, ocr_words  # noqa: E402
from evaluation.recordings import Call, MissingReply, RecordedReader, RecordingError, Recordings  # noqa: E402
from evaluation.run_calls import pixel_hash  # noqa: E402

HERE = Path(__file__).resolve().parent
RECORDINGS = HERE / "recordings"
ORDER = ("read", "direct", "close_up", "point", "repeat")  # the most useful calls first, in case GPU time runs out
MAIN = ORDER[:4]  # a close_up is a number read alone or a name spelled
FIRST_LOOK = ("mark_sheet", "bill", "salary_slip", "certificate", "letter")  # one development page of each
# name: (split, how many pages or None for all, which calls). Run in this order.
BATCHES = {
    "dev_5": ("dev", 5, MAIN),
    "dev": ("dev", None, MAIN),
    "final": ("final", None, MAIN),
    "cord_dev": ("cord_dev", None, ("read", "close_up", "point")),  # public receipts have no planted mistakes to ask about
    "cord_final": ("cord_final", None, ("read", "close_up", "point")),
    "final_repeats": ("final", None, ("repeat",)),
    "samples": ("samples", None, ("close_up", "point")),  # the five documents in the app, so that it can show real answers
    "handwriting": ("handwriting", None, MAIN),  # only when the photos are there; reported apart
}

# Seconds per call on Kaggle 2x T4, measured in gpu/PROBE_REPORT.md: about 12 tokens a second. A page read as lines took 13
# tokens for every printed value. The direct question has not been measured, so its length is a guess.
SECONDS_BEFORE_WRITING, TOKENS_PER_SECOND, TOKENS_PER_VALUE = 2, 12, 13
MEASURED_SECONDS = {"close_up": 1.2, "point": 4.0}
DIRECT_TOKENS = 300


def needed_for(item: methods.Item, recordings: Recordings, purposes=ORDER) -> list[tuple[str, Call]]:
    """The missing calls of one document, as far as they can be known now."""
    found: dict[str, tuple[str, Call]] = {}

    def attempt(purpose, *names):
        for name in names:
            wanted = []
            try:
                methods.run(name, item, recordings, wanted)
            except MissingReply:
                pass
            for call in wanted:
                found.setdefault(call.id, ("point" if call.label else purpose, call))

    attempt("read", "patram_alone")
    if "direct" in purposes:
        attempt("direct", "patram_asked")
    if "repeat" in purposes:
        attempt("repeat", "patram_repeated")
    if any(purpose == "read" for purpose, _ in found.values()):
        return list(found.values())  # the rest depends on the first reading
    if "close_up" in purposes:
        attempt("close_up", "kasauti", *(f"without_{name}" for name in methods.SWITCHES))
    return list(found.values())


def needed(documents, recordings: Recordings, purposes=ORDER) -> list[tuple[str, str, Call]]:
    """(document id, purpose, call) for everything missing."""
    calls = {}
    for truth, item in documents:
        for purpose, call in needed_for(item, recordings, purposes):
            calls.setdefault(call.id, (truth["id"], purpose, call))
    return sorted(calls.values(), key=lambda c: ORDER.index(c[1]))


def samples() -> list:
    """The sample documents of the app. They have no truth here, so nothing is ever scored on them."""
    from kasauti.app import load_image
    from kasauti.ocr import RapidOcr
    from kasauti.samples import SAMPLES
    tool, found = RapidOcr(60), []
    for sample in SAMPLES.values():
        document = load_image(sample.image.name, sample.image.read_bytes())
        words = tool.words(document.image)
        page = ocr_words.SavedPage({"tool": tool.version, "seconds": 0, "image": pixel_hash(document.image),
                                    "words": [[w.text, w.confidence, w.box, w.line, w.flat] for w in words]})
        typed = sample.records.read_bytes() if sample.records else None
        found.append(({"id": sample.id, "values": [None] * 15}, methods.Item(document, typed, ocr=page)))
    return found


def save_samples(recordings: Recordings) -> int:
    """Copies the real replies for the samples into the app. Refuses unless all of them are there."""
    from kasauti import recorded
    documents = samples()
    missing = needed(documents, recordings, BATCHES["samples"][2])
    if recordings.simulated or missing or not len(recordings):
        print(f"Nothing was saved: {len(missing)} real replies for the samples are missing.")
        return 1
    used: list[dict] = []
    for _, item in documents:
        reader = RecordedReader(recordings)
        methods.kasauti(item, reader)
        used += reader.used
    recorded.save(used)
    print(f"Saved {len(used)} real replies in kasauti/sample_data/{recorded.FILE.name}. The app now shows them.")
    return 0


def pages(batch: str) -> list:
    split, count, _ = BATCHES[batch]
    documents = samples() if split == "samples" else dataset.load(split)
    if count is None:
        return documents
    return [next(d for d in documents if d[0]["type"] == kind) for kind in FIRST_LOOK]


def guess_seconds(purpose: str, values: int) -> float:
    if purpose in MEASURED_SECONDS:
        return MEASURED_SECONDS[purpose]
    return SECONDS_BEFORE_WRITING + (DIRECT_TOKENS if purpose == "direct" else TOKENS_PER_VALUE * values) / TOKENS_PER_SECOND


def pack(calls, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_STORED) as batch:
        lines, pictures = [], set()
        for document, purpose, call in calls:
            lines.append(json.dumps({"call": call.id, "document": document, "purpose": purpose, "image": call.image,
                                     "prompt": call.prompt, "max_new_tokens": call.max_new_tokens, "sample": call.sample,
                                     "temperature": call.temperature}, ensure_ascii=False))
            if call.image not in pictures:
                pictures.add(call.image)
                png = io.BytesIO()
                call.picture.save(png, "PNG")
                batch.writestr(f"images/{call.image}.png", png.getvalue())
        batch.writestr("calls.jsonl", "\n".join(lines) + "\n")
        batch.write(HERE / "run_calls.py", "run_calls.py")


def forecast(documents, purposes=ORDER) -> list[tuple[str, str, float]]:
    """(document id, purpose, seconds) of every call from the start. Close-ups and points depend on real replies,
    so their numbers come from the invented replies of the self-test and are only a guess."""
    from evaluation import simulate
    values = {truth["id"]: len(truth["values"]) for truth, _ in documents}
    return [(document, purpose, guess_seconds(purpose, values[document])) for document, purpose in simulate.rounds(documents, purposes)[1]]


def show_plan(recordings: Recordings) -> None:
    print(f"{'Batch':<14} {'Calls for':<10} {'All calls':>9} {'Hours':>6}   Missing now")
    for batch, (split, _, purposes) in BATCHES.items():
        if split == "samples" or split == "handwriting" and not (dataset.DATA / split / "truth.json").exists():
            continue
        documents = pages(batch)
        missing = Counter(p for _, p, _ in needed(documents, recordings, purposes))
        expected = forecast(documents, purposes)
        for purpose in purposes:
            seconds = [s for _, p, s in expected if p == purpose]
            guess = "~" if purpose in ("close_up", "point") else " "
            later = "after the readings" if missing["read"] and purpose in ("close_up", "point") else missing[purpose]
            print(f"{batch:<14} {purpose:<10} {guess}{len(seconds):>8} {sum(seconds) / 3600:>6.1f}   {later}")
        if todo := ocr_words.missing(split, documents):
            print(f"NOTE: {todo}. Until then, close-ups may be missing from this plan.")
    print("Hours use the measured speed. ~ counts are guesses from invented replies. dev includes dev_5, which is not asked twice.")


def next_batch(wanted: str | None, recordings: Recordings) -> tuple[str | None, list]:
    """The batch asked for, or the first one with missing calls. No other batch is loaded."""
    for batch, (split, _, purposes) in BATCHES.items():
        if wanted and batch != wanted or split == "handwriting" and not (dataset.DATA / split / "truth.json").exists():
            continue
        documents = pages(batch)
        if missing := needed(documents, recordings, purposes):
            if todo := split != "samples" and ocr_words.missing(split, documents):
                print(f"NOTE: {todo}. Until then, close-ups may be missing.")
            values = {truth["id"]: len(truth["values"]) for truth, _ in documents}
            for purpose, count in Counter(p for _, p, _ in missing).items():
                seconds = sum(guess_seconds(p, values[document]) for document, p, _ in missing if p == purpose)
                print(f"{batch}: {count} {purpose} calls missing, about {seconds / 60:.0f} minutes")
            return batch, missing
    return wanted, []


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--batch", choices=BATCHES)
    parser.add_argument("--plan", action="store_true", help="show every batch and pack nothing")
    parser.add_argument("--save-samples", action="store_true", help="put the real replies for the sample documents into the app")
    args = parser.parse_args(argv)
    try:
        recordings = Recordings.load(RECORDINGS)
        if args.save_samples:
            return save_samples(recordings)
        if args.plan:
            show_plan(recordings)
            return 0
        batch, missing = next_batch(args.batch, recordings)
    except (dataset.DataError, RecordingError) as error:
        print(f"STOP: {error}")
        return 1
    if batch is None:
        print("Nothing is missing.")
        return 0
    path, split = HERE / "calls" / f"{batch}.zip", BATCHES[batch][0]
    if not missing:
        path.unlink(missing_ok=True)
        print(f"Nothing is missing for {batch}. Now run: python evaluation/"
              + ("calls.py --save-samples" if batch == "samples" else f"run.py --split {split}"))
        return 0
    if split in ("final", "handwriting", "cord_final"):
        from evaluation import fingerprint
        for change in fingerprint.changes():
            print(f"WARNING: {change} is not the frozen version. Freeze it before recording: build_set.py --freeze-code")
    pack(missing, path)
    print(f"Packed {len(missing)} calls of batch {batch} in calls/{path.name}. "
          f"Next: gpu/make_batch.py evaluation/calls/{path.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
