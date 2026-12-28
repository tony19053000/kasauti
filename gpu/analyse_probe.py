"""Check gpu/patram_probe_results.json against the engine's real parser and the true values.

    .venv/bin/python gpu/analyse_probe.py [folder for box drawings]
Only reads; the raw results are never changed.
"""
import json
import re
import sys
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from kasauti import readers  # noqa: E402

DATA = json.loads((ROOT / "gpu/patram_probe_results.json").read_text(encoding="utf-8"))
RESULTS = DATA["results"]
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else None

# True positions in fractions of the page (pages are 1000 x 1000), measured from the pixels.
TRUE = {("3_marks_clear.png", "Section B"): (.617, .526, .652, .551), ("3_marks_clear.png", "Total row"): (.619, .656, .648, .679),
        ("1_certificate_problem.png", "date of birth"): (.501, .457, .654, .481),
        ("5_letter_problem.png", "after the word Dear"): (.140, .379, .343, .403)}


def show(title):
    print("\n" + "=" * 8, title)


def page(name):
    return Image.open(ROOT / "test_documents" / name).convert("RGB")


show("structured")
for r in (r for r in RESULTS if r["test"] == "structured"):
    print("\n---", r["image"], r["seconds"], "s", r["output_tokens"], "tokens, cut off:", r["cut_off"])
    try:
        got = readers.parse_reading(r["answer"])
    except readers.ReaderError as e:
        print("PARSE FAILED:", e)
        try:
            json.loads(re.sub(r"^\s*```(?:json)?|```\s*$", "", r["answer"].strip()))
            print("(valid JSON, wrong shape)")
        except ValueError as why:
            print("(invalid JSON:", why, ")")
        print(r["answer"])
        continue
    print("parsed:", got.type, "|", got.summary)
    image = page(r["image"])
    draw = ImageDraw.Draw(image)
    for f in got.fields:
        print(f"  {f.key} | {f.label} | {f.value!r} | {f.kind} | quote {f.quote!r} | box {f.box}")
        if f.box:
            draw.rectangle([n * 1000 for n in f.box], outline="red", width=2)
            draw.text((f.box[0] * 1000, f.box[1] * 1000 - 11), f.key, fill="red")
    print("  relations kept:", [(x.type, x.keys) for x in got.relations])
    raw = readers._parse_json(r["answer"])
    print("  relations raw :", raw.get("relations"))
    print("  boxes dropped :", [(f.get("key"), f.get("box")) for f in raw["fields"] if f.get("box") and not readers._box(f["box"])])
    if OUT:
        image.save(OUT / f"structured_{Path(r['image']).stem}.png")

show("boxes and points")
for r in (r for r in RESULTS if r["test"] in ("box", "point")):
    truth = next(v for (n, words), v in TRUE.items() if n == r["image"] and words in r["prompt"])
    print(r["test"], "|", r["image"], "|", r["prompt"][:70], "\n    said:", repr(r["answer"]), "\n    true:", truth, "|", r["seconds"], "s")

show("close-ups")
for r in (r for r in RESULTS if r["test"] == "closeup"):
    try:
        value = readers._text(readers._parse_json(r["answer"]).get("value"))
    except readers.ReaderError as e:
        value = f"PARSE FAILED {e}"
    print(r["image"], "|", repr(r["answer"]), "->", repr(value), "|", r["seconds"], "s")

show("degraded")
for r in (r for r in RESULTS if r["test"] == "degraded"):
    print(r["image"], "| cut off", r["cut_off"], "|", r["seconds"], "s |", re.sub(r"\s+", " ", r["answer"]))

show("time per call type")
for test in dict.fromkeys(r["test"] for r in RESULTS):
    rows = [r for r in RESULTS if r["test"] == test]
    s, t, i = ([r[k] for r in rows] for k in ("seconds", "output_tokens", "input_tokens"))
    print(f"{test}: {len(rows)} calls, seconds {min(s)}-{max(s)} (sum {sum(s):.0f}), output tokens {min(t)}-{max(t)}, "
          f"input tokens {min(i)}-{max(i)}, cut off {sum(r['cut_off'] for r in rows)}, looks bad {sum(r['looks_bad'] for r in rows)}")
print(len(RESULTS), "calls,", round(sum(r["seconds"] for r in RESULTS)), "s; revision", DATA["revision"], DATA["dtype"], DATA["versions"])
