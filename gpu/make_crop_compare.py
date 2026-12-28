"""Pack a comparison of four ways to prepare a close-up, on practice pages only. Expected answers stay out of the batch.

    .venv/bin/python gpu/make_crop_compare.py        writes evaluation/calls/compare_crops.zip and gpu/crop_compare_areas.json

It needs the round 2 replies of dev, because the areas are the ones the engine really looked at.
"""
import contextlib
import io
import json
import math
import sys
from collections import defaultdict
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from evaluation import calls, dataset  # noqa: E402
from evaluation.recordings import Call  # noqa: E402
from evaluation.run_calls import pixel_hash  # noqa: E402
from gpu import check_close_ups  # noqa: E402
from gpu.make_compare import blurred  # noqa: E402
from kasauti.readers import GRID, REGION_KINDS, REGION_PROMPT, REGION_TOKENS, SPELL_PROMPT, SPELL_TOKENS, close_up  # noqa: E402

CANVAS = (768, 384)
AREAS = ROOT / "gpu/crop_compare_areas.json"
# Very blurred pages of the first probe: (kind, printed value, box). Checked by eye on the clear pages.
MARK_ROWS = {"A": (0.45, 0.505, "30", "21"), "B": (0.515, 0.57, "35", "24"), "C": (0.58, 0.635, "35", "27"), "Total": (0.645, 0.70, "100", "72")}
PROBE = {"3_marks_clear": [("number", text, (left, top, right, bottom)) for top, bottom, most, given in MARK_ROWS.values()
                           for left, right, text in ((0.325, 0.40, most), (0.605, 0.68, given))] + [("id", "14", (0.22, 0.262, 0.30, 0.312))],
         "1_certificate_problem": [("date", "12 May 2015", (0.485, 0.445, 0.665, 0.488)), ("date", "30 June 2021", (0.50, 0.59, 0.695, 0.633)),
                                   ("id", "NI-20418", (0.28, 0.69, 0.41, 0.733))]}
# Looked at before any reply was seen: a person can still read or half guess these, so they are counted apart.
STILL_READABLE = {("3_marks_clear_160px", t) for t in ("21", "24", "27", "72", "100", "14")} | {
    ("3_marks_clear_120px", t) for t in ("21", "24", "27", "72")} | {("1_certificate_problem_160px", t) for t in ("12 May 2015", "30 June 2021")}
SMALL_PAGES = ("dev-001", "dev-009", "dev-013", "dev-016", "dev-019", "dev-022")
LETTER_HEIGHT = 1.9  # pixels that a line of print keeps on the reduced development pages. At 3.2 a person could read many


def cut(image, box):
    """The same area as close_up() cuts, before it is enlarged."""
    width, height = image.size
    left, top, right, bottom = (round(v * GRID) / GRID for v in box)
    x, y = min(int(left * width), width - 1), min(int(top * height), height - 1)
    return image.crop((x, y, max(math.ceil(right * width), x + 1), max(math.ceil(bottom * height), y + 1))).convert("RGB")


def on_canvas(image, box, most):
    """Enlarged at most `most` times and centred on a plain sheet in the colour of its own border."""
    crop = cut(image, box)
    scale = max(1, min(most, CANVAS[0] / crop.width, CANVAS[1] / crop.height))
    if scale > 1:
        crop = crop.resize((round(crop.width * scale), round(crop.height * scale)), Image.Resampling.LANCZOS)
    w, h = crop.size
    border = [crop.getpixel((x, y)) for x in range(w) for y in (0, h - 1)] + [crop.getpixel((x, y)) for y in range(h) for x in (0, w - 1)]
    paper = tuple(sorted(p[i] for p in border)[len(border) // 2] for i in range(3))
    sheet = Image.new("RGB", (max(CANVAS[0], w), max(CANVAS[1], h)), paper)
    sheet.paste(crop, ((sheet.width - w) // 2, (sheet.height - h) // 2))
    return sheet


VARIANTS = {"0": close_up, "1": lambda image, box: on_canvas(image, box, 2), "2": lambda image, box: on_canvas(image, box, 3), "3": cut}


def pick(groups: dict, count: int) -> list:
    """One from each group in turn, so that every kind and page condition is there."""
    groups, chosen = [list(groups[k]) for k in sorted(groups)], []
    while len(chosen) < count and any(groups):
        chosen += [g.pop(0) for g in groups if g]
    return chosen[:count]


def reduce(image, size):
    out = io.BytesIO()
    image.convert("RGB").resize(size, Image.BILINEAR).resize(image.size, Image.BILINEAR).save(out, "JPEG", quality=60)
    return Image.open(io.BytesIO(out.getvalue())).convert("RGB")


def areas() -> list[dict]:
    """set, page, kind, how, box, printed and picture of every area."""
    with contextlib.redirect_stdout(io.StringIO()):
        check_close_ups.main("dev")
    dev, groups, found = {t["id"]: (t, i.document.image) for t, i in dataset.load("dev")}, defaultdict(lambda: defaultdict(list)), []

    def area(name, page, kind, how, box, image, printed): return {"set": name, "page": page, "kind": kind, "how": how, "box": list(box),
                                                                  "printed": printed, "picture": image}
    for (page, box, how), (kind, answer, raw) in sorted(check_close_ups.seen.items()):
        truth, image = dev[page]
        inner = [v for v in truth["values"] if check_close_ups.inside(v, box) > 0.6]
        if answer in ("MISSING", "UNUSABLE") or len(inner) != 1:
            continue
        name = "spelled" if how == "spelled" else "was unclear" if "illegible" in raw else "was clear"
        v = inner[0]
        printed = {k: v[k] for k in ("kind", "text", "meaning", "also") if k in v}
        groups[name][kind, truth["condition"]["name"]].append(area(name, page, kind, how, box, image, printed))
    for name, count in (("was unclear", 60), ("was clear", 30), ("spelled", 10)):
        found += pick(groups[name], count)
    if not any(a["printed"]["text"] == "Mansi Kamlbe" for a in found):  # the planted misspelling must be among the names
        spelled = [a for g in groups["spelled"].values() for a in g if a["printed"]["text"] == "Mansi Kamlbe"]
        found[-1:] = spelled
    for page in SMALL_PAGES:
        truth, image = dev[page]
        height = sorted((v["box"][3] - v["box"][1]) * image.height for v in truth["values"] if v["kind"] == "number" or v["kind"] == "date")
        part = LETTER_HEIGHT / height[len(height) // 2]
        small = reduce(image, (round(image.width * part), round(image.height * part)))
        by_kind = defaultdict(list)
        for a in (a for name in ("was unclear", "was clear") for g in groups[name].values() for a in g):
            if a["page"] == page and a["kind"] in ("number", "date", "id"):
                by_kind[a["kind"]].append(a)
        found += [a | {"set": "unreadable", "page": f"{page} reduced", "picture": small} for a in pick(by_kind, 5)]
    for name, image in blurred().items():
        found += [area("hard" if (name, text) in STILL_READABLE else "unreadable", name, kind, "read", box, image, {"kind": kind, "text": text}) for kind, text, box in PROBE[name.rsplit("_", 1)[0]]]
    return found


def call(area: dict, variant: str) -> Call:
    picture = VARIANTS[variant](area["picture"], area["box"])
    if area["how"] == "spelled":
        return Call(pixel_hash(picture), SPELL_PROMPT, SPELL_TOKENS, picture=picture)
    return Call(pixel_hash(picture), REGION_PROMPT % REGION_KINDS.get(area["kind"], area["kind"]), REGION_TOKENS, picture=picture)


if __name__ == "__main__":
    every = areas()
    batch = {}
    for variant in ("1", "2", "0", "3"):  # the very small pictures last, in case Patram cannot take them
        for area in every:
            made = call(area, variant)
            area.setdefault("calls", {})[variant] = made.id
            batch.setdefault(made.id, (f"{area['page']} v{variant}", "close_up", made))
    calls.pack(batch.values(), ROOT / "evaluation/calls/compare_crops.zip")
    AREAS.write_text(json.dumps([{k: v for k, v in a.items() if k != "picture"} for a in every], ensure_ascii=False, indent=1), encoding="utf-8")
    counts = defaultdict(int)
    for a in every:
        counts[a["set"], a["kind"]] += 1
    print(dict(counts), len(every), "areas,", len(batch), "calls")
