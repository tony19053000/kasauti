"""Compare every recorded close-up with the detail that is printed in it. Only for practice pages: it opens the truth.

    .venv/bin/python gpu/check_close_ups.py dev
"""
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from evaluation import calls, dataset, methods  # noqa: E402
from evaluation.matcher import plain, same_meaning  # noqa: E402
from evaluation.recordings import MissingReply, RecordedReader, Recordings  # noqa: E402

UNCLEAR = re.compile(r"illegible|unclear|not clear|^\?*$", re.I)
seen = {}


class Watcher(RecordedReader):
    """The normal reader of the evaluation. It also notes what every close-up showed and what Patram said."""
    page = None

    def _note(self, method, how, kind, document, box):
        before = len(self.used)
        try:
            answer = getattr(RecordedReader, method)(self, document, box, *([kind] if method == "read_region" else []))
        except MissingReply:
            seen.setdefault((self.page, box, how), (kind, "MISSING", ""))
            raise
        except Exception as error:  # a reply that cannot be used; the engine must see the same error
            seen.setdefault((self.page, box, how), (kind, "UNUSABLE", str(error)))
            raise
        raw = self.used[-1]["reply"] if len(self.used) > before else ""
        seen.setdefault((self.page, box, how), (kind, answer, raw))
        return answer

    def read_region(self, document, box, kind): return self._note("read_region", "read", kind, document, box)
    def spell(self, document, box): return self._note("spell", "spelled", "name", document, box)


def inside(value, crop) -> float:
    """How much of the printed value lies in the close-up."""
    l, t, r, b = value["box"]
    width, height = min(r, crop[2]) - max(l, crop[0]), min(b, crop[3]) - max(t, crop[1])
    return max(width, 0) * max(height, 0) / max((r - l) * (b - t), 1e-9)


def main(split: str) -> None:
    if split not in ("dev", "cord_dev"):
        sys.exit("STOP: only practice pages.")
    recordings, count, shown = Recordings.load(calls.RECORDINGS), Counter(), []
    for truth, item in dataset.load(split):
        Watcher.page = truth["id"]
        for switch in (None, *methods.SWITCHES):
            try:
                methods.kasauti(item, Watcher(recordings), switch)
            except MissingReply:
                pass
    truths = {t["id"]: t for t, _ in dataset.load(split)}
    for (page, box, how), (kind, answer, raw) in seen.items():
        inner = [v for v in truths[page]["values"] + truths[page].get("others", []) if inside(v, box) > 0.6]
        texts = " / ".join(v["text"] for v in inner) or "(no listed detail in the picture)"
        if answer in ("MISSING", "UNUSABLE"):
            result = answer.lower()
        elif answer is None or UNCLEAR.search(answer):
            result = "said unclear"
        elif how == "spelled":
            squeeze = re.sub(r"\W", "", plain(answer))
            result = "right" if any(re.sub(r"\W", "", plain(v["text"])) == squeeze for v in inner) else "different"
        elif any(same_meaning(v["kind"], v["text"], answer, v.get("meaning"), v.get("also", ())) == "right" for v in inner):
            result = "right"
        else:
            result = "different" if inner else "nothing to compare with"
        count[kind if how == "read" else "name, spelled", result] += 1
        if result != "right":
            shown.append(f"{page} {how} {kind}: {result}: Patram {(answer if result == 'different' else raw)!r} | printed {texts}")
    print(*sorted(shown), sep="\n")
    kinds = sorted({k for k, _ in count})
    for kind in kinds:
        print(f"{kind:<16}", dict(sorted((r, n) for (k, r), n in count.items() if k == kind)))
    print("all", len(seen))


if __name__ == "__main__":
    main(sys.argv[1])
