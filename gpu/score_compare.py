"""Score the prompt comparison with the project's own parser and scorer.

    .venv/bin/python gpu/score_compare.py gpu/compare_prompts_1.jsonl [--show]
"""
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from evaluation import cord, dataset, scoring  # noqa: E402
from evaluation.matcher import tokens  # noqa: E402
from evaluation.methods import Outcome, _value  # noqa: E402
from evaluation.run_calls import pixel_hash  # noqa: E402
from gpu.make_compare import DEV, GOOD, LOOPED, PROMPTS, pages  # noqa: E402
from kasauti import tools  # noqa: E402
from kasauti.readers import READ_PROMPT, ReaderError, parse_reading  # noqa: E402

PROMPTS = PROMPTS | {"now": READ_PROMPT}

# Everything printed on the two clear pages, checked by eye. A number moved to another row is not noticed: read those replies too.
CLEAR = {"1_certificate_problem": "Northfield Institute DEGREE CERTIFICATE This is to certify that Meera Joshi born on Date of birth 12 May 2015 has "
         "completed the three-year degree of Bachelor of Commerce on Graduation date 30 June 2021 Certificate number NI-20418 Registrar Fictional document "
         "created for software testing",
         "3_marks_clear": "Northfield College ANSWER BOOKLET: MARKS SUMMARY Student name Asha Verma Roll number 14 Subject Mathematics Section Maximum Marks "
         "given Section A 30 21 Section B 35 24 Section C 35 27 Total 100 72 Fictional document created for software testing"}


def outcome(reply: dict) -> Outcome:
    try:
        fields = parse_reading(reply["reply"], reply["cut_off"]).fields
    except ReaderError as error:
        return Outcome(failed=str(error))
    return Outcome([_value(f, "accept") for f in fields if not tools.unreadable(f.value)])


def main(path: str, show: bool) -> None:
    replies = {(r["image"], r["prompt"]): r for r in map(json.loads, open(path, encoding="utf-8"))}
    for file in (ROOT / "evaluation/recordings").glob("*.jsonl"):  # the prompt in use now, on the same pages, where it is recorded
        for r in map(json.loads, open(file, encoding="utf-8")):
            replies.setdefault((r["image"], r["prompt"]), r)
    truths = {t["id"]: t for name in ("cord_dev", "dev") for t, _ in dataset.load(name)}
    groups = {f"receipt_{n:03}": "receipts that looped" for n in LOOPED} | {f"receipt_{n:03}": "other receipts" for n in GOOD} \
        | {name: "tilted or hard dev" if n < 5 else "other dev" for n, name in enumerate(DEV)}
    total, invented = defaultdict(Counter), defaultdict(list)
    for name, image in pages().items():
        for letter, prompt in PROMPTS.items():
            r = replies.get((pixel_hash(image), prompt))
            if not r:
                total[letter, "ALL"]["not run"] += 1
                continue
            count = Counter(calls=1, cut=r["cut_off"], seconds=r["seconds"])
            if name in truths:
                s = scoring.score_document(truths[name], outcome(r))
                count += Counter(printed=s.printed, right=s.right, missing=s.printed - s.found, failed=s.failed,
                                 wrong=s.wrong + s.ambiguous_wrong + s.not_on_page, unclear=s.unclear)
                if show or s.wrong or s.ambiguous_wrong or s.not_on_page:
                    print(f"{letter} {name}: right {s.right} of {s.printed}, missing {s.printed - s.found}, "
                          f"{r['seconds']} s{', CUT' if r['cut_off'] else ''}")
                    for d in s.details:
                        if d["result"] in ("wrong", "ambiguous_wrong", "not_on_page"):
                            print(f"     {d['result']}: {d['label']} | {d['read']} | printed {d['printed']}")
                group = groups[name]
            else:
                known = set(tokens(CLEAR[name.rsplit("_", 1)[0]]))
                group = "blurred"
                for line in r["reply"].splitlines():
                    extra = [w for w in tokens(line) if w not in known]
                    if any(any(c.isdigit() for c in w) for w in extra):
                        invented[letter].append(f"{name}: {line.strip()}")
                    count["lines"] += bool(line.strip())
            for key in (group, "ALL"):
                total[letter, key] += count
    for letter in PROMPTS:
        for group in ("receipts that looped", "other receipts", "tilted or hard dev", "other dev", "blurred", "ALL"):
            c = total[letter, group]
            print(f"{letter} {group:<22}" + "  ".join(f"{k} {round(c[k], 1)}" for k in
                  ("calls", "printed", "right", "wrong", "unclear", "missing", "failed", "cut", "seconds", "lines", "not run") if c[k]))
        print(f"{letter} lines with an invented number on the blurred pages: {len(invented[letter])}", *invented[letter], sep="\n     ")


if __name__ == "__main__":
    main(sys.argv[1], "--show" in sys.argv)
