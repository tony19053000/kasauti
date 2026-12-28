"""The Patram calls that the sample sets still need, packed for the GPU like those of evaluation/calls.py.

    python -m bundle.calls                 pack the calls of the next round in bundle/calls/sets.zip
    python -m bundle.calls --save-samples  put the real replies into the app, if none is missing

After packing: gpu/make_batch.py bundle/calls/sets.zip. Its replies come back to evaluation/recordings/. Then run this again:
round 1 is the readings, round 2 the close-ups and points, and round 3 what depends on those replies.
"""
import argparse
from collections import Counter
from pathlib import Path

from evaluation import calls, methods, ocr_words
from evaluation.recordings import Call, MissingReply, RecordedReader, RecordingError, Recordings
from kasauti.app import load_image
from kasauti.models import pixel_hash
from kasauti.ocr import RapidOcr

from .samples import IMAGES, SETS, save

BATCH = Path(__file__).resolve().parent / "calls" / "sets.zip"  # the name makes the replies sets_1.jsonl, sets_2.jsonl, ...


def pages(ocr=None) -> list[tuple[str, methods.Item]]:
    """(name, document) of every page in the sets, once."""
    tool, found = ocr or RapidOcr(60), []
    for name in dict.fromkeys(f for s in SETS.values() for f in s.files):
        document = load_image(name, (IMAGES / name).read_bytes())
        words = tool.words(document.image)
        found.append((f"set_{Path(name).stem}", methods.Item(document, None, ocr=ocr_words.SavedPage(
            {"tool": tool.version, "seconds": 0, "image": pixel_hash(document.image), "words": [[w.text, w.confidence, w.box, w.line, w.flat] for w in words]}))))
    return found


def needed(documents, recordings: Recordings) -> list[tuple[str, str, Call]]:
    """(document, purpose, call) for everything missing, as far as it can be known now."""
    found = {}
    for name, item in documents:
        wanted: list[Call] = []
        try:
            methods.run("kasauti", item, recordings, wanted)
        except MissingReply:  # the page itself was not read yet, so nothing more is known
            pass
        for call in wanted:
            found.setdefault(call.id, (name, "point" if call.label else "close_up" if call.box else "read", call))
    return sorted(found.values(), key=lambda c: calls.ORDER.index(c[1]))


def save_replies(documents, recordings: Recordings, path: Path | None = None) -> int:
    missing = needed(documents, recordings)
    if recordings.simulated or missing or not len(recordings):
        print(f"Nothing was saved: {len(missing)} real replies for the sets are missing.")
        return 1
    used: dict[str, dict] = {}
    for _, item in documents:
        reader = RecordedReader(recordings)
        methods.kasauti(item, reader)
        used |= {f"{r['image']} {r['prompt']}": r for r in reader.used}
    save(list(used.values()), path)
    print(f"Saved {len(used)} real replies. The app now shows them for the sets.")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--save-samples", action="store_true", help="put the real replies into the app")
    args = parser.parse_args(argv)
    try:
        recordings = Recordings.load(calls.RECORDINGS)
    except RecordingError as error:
        print(f"STOP: {error}")
        return 1
    documents = pages()
    if args.save_samples:
        return save_replies(documents, recordings)
    missing = needed(documents, recordings)
    if not missing:
        BATCH.unlink(missing_ok=True)
        print("Nothing is missing. Now run: python -m bundle.calls --save-samples")
        return 0
    calls.pack(missing, BATCH)
    print(f"Packed {dict(Counter(p for _, p, _ in missing))} in {BATCH}. Next: gpu/make_batch.py {BATCH.relative_to(calls.ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
