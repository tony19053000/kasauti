"""Score the four ways to prepare a close-up.

    .venv/bin/python gpu/score_crop_compare.py gpu/crop_compare_results.jsonl
"""
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from evaluation.matcher import plain, same_meaning  # noqa: E402
from evaluation.recordings import Call  # noqa: E402
from kasauti import tools  # noqa: E402
from kasauti.readers import ReaderError, _parse_json, _text  # noqa: E402

RESULTS = ("clear and right", "clear and WRONG", "unclear", "no answer", "not run")


def judge(area: dict, record: dict | None) -> tuple[str, str]:
    if record is None:
        return "not run", ""
    printed, reply = area["printed"], record["reply"]
    if area["how"] == "spelled":
        value = reply
    else:
        try:
            value = _text(_parse_json(reply).get("value"))
        except ReaderError:
            return "no answer", reply
    if record["cut_off"] or not value:
        return "no answer", reply
    value, unclear = tools.unmark(value)
    if unclear:
        return "unclear", reply
    if tools.unreadable(value):
        return "no answer", reply
    if area["how"] == "spelled":
        right = re.sub(r"\W", "", plain(value)) == re.sub(r"\W", "", plain(printed["text"]))
    else:
        right = same_meaning(printed["kind"], printed["text"], value, printed.get("meaning"), printed.get("also", ())) == "right"
    return ("clear and right" if right else "clear and WRONG"), reply


def main(path: str) -> None:
    records = {}
    for file in (Path(path), *(ROOT / "evaluation/recordings").glob("*.jsonl")):
        for r in map(json.loads, open(file, encoding="utf-8")):
            records[Call(r["image"], r["prompt"], r["max_new_tokens"], r["sample"], r["temperature"]).id] = r
    count, seconds, wrong = defaultdict(Counter), defaultdict(list), []
    for area in json.loads((ROOT / "gpu/crop_compare_areas.json").read_text(encoding="utf-8")):
        for variant, id in area["calls"].items():
            result, reply = judge(area, records.get(id))
            for group in (area["set"], f"{area['set']}: {area['kind']}"):
                count[group, variant][result] += 1
            if id in records:
                seconds[variant].append(records[id]["seconds"])
            if result == "clear and WRONG":
                wrong.append(f"v{variant} {area['set']} {area['page']} {area['kind']}: Patram {reply!r} | printed {area['printed']['text']}")
    for group in sorted({g for g, _ in count}):
        for variant in "0123":
            print(f"{group:<22} v{variant}  " + "  ".join(f"{r} {count[group, variant][r]}" for r in RESULTS if count[group, variant][r]))
    print(*sorted(wrong), sep="\n")
    print({v: (len(s), round(sum(s) / len(s), 2), max(s)) for v, s in sorted(seconds.items())}, "calls, mean and longest seconds")


if __name__ == "__main__":
    main(sys.argv[1])
