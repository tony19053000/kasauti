"""Builds the new final test of 72 printed pages. The same seed always gives the same pages.

    python -m make.build            (run inside version2/new_final)
    python -m make.build --check    rebuild and compare with the files
"""
import csv
import hashlib
import io
import json
import random
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from PIL import Image, ImageDraw, PngImagePlugin

from . import conditions, consistency, documents, layouts, wording
from .matcher import label_words
from .names import extra_names
from .page import LayoutError

HERE = Path(__file__).resolve().parent.parent
DATA = HERE / "data" / "final"
SEED = "kasauti-v2-new-final-tester-2026-12-23"

M, N, S, A, I = "typed_mark_differs", "typed_name_differs", "total_wrong", "above_max", "impossible_date"
NAMES, LAST, SUMS, BACK, AGE = "names_differ", "deadlines_conflict", "amounts_conflict", "reversed_dates", "age_impossible"
WORDS, LINE, TAX, DAY, NAME, DATE = "words_differ", "line_amount_wrong", "tax_wrong", "wrong_weekday", "wrong_name", "wrong_date"
H = "hindi"
# type: (layout, mistakes, Hindi)
PLAN = {
    "mark_sheet": [(5, (M,), H), (4, (S,)), (1, (A,)), (4, (N,)), (5, (S, I)), (2, (WORDS,)),
                   (1, ()), (3, ()), (4, ()), (4, ()), (5, ()), (5, (), H)],
    "bill": [(5, (S,)), (4, (SUMS,)), (3, (LINE,)), (5, (TAX,)), (1, (WORDS,)), (4, (LAST, S), H),
             (1, ()), (2, ()), (3, ()), (4, ()), (5, ()), (4, ())],
    "salary_slip": [(4, (S,)), (1, (WORDS,)), (5, (NAMES,)), (2, (BACK,)), (4, (NAMES, I)), (5, (S,)),
                    (1, ()), (3, ()), (4, ()), (4, ()), (5, ()), (5, ())],
    "certificate": [(4, (AGE,)), (5, (NAMES,), H), (1, (BACK,)), (5, (NAME,)), (2, (DATE,)), (4, (AGE, NAMES)),
                    (1, ()), (3, ()), (4, ()), (5, ()), (5, ()), (3, ())],
    "letter": [(1, (NAMES,)), (5, (LAST,), H), (5, (SUMS,)), (4, (DAY,)), (2, (NAME,)), (4, (NAMES, LAST)),
               (4, ()), (5, ()), (1, ()), (3, ()), (4, ()), (2, ())],
    "agreement_or_notice": [(6, (BACK,), H), (5, (NAMES, S)), (4, (SUMS,)), (1, ("period_differs",)), (3, (DAY, LAST)), (4, (WORDS,)),
                            (1, ()), (2, ()), (3, ()), (4, ()), (5, ()), (5, ())],
}
NEW_FROM = 4  # layouts 4, 5 and 6 are new
CAN_CARRY = documents.CAN_CARRY | layouts.CARRY


def recipes() -> list[dict]:
    rng = random.Random(f"{SEED}:plan")
    out = []
    for with_mistake in (True, False):
        group = []
        for kind, rows in PLAN.items():
            for row in rows:
                layout, wanted, hindi = row[0], row[1], len(row) > 2
                if bool(wanted) != with_mistake:
                    continue
                assert set(wanted) <= set(CAN_CARRY.get((kind, layout), CAN_CARRY[kind, 1])), (kind, layout, wanted)
                assert not any(clash <= set(wanted) for clash in documents.CLASHES), wanted
                assert not (hindi and (WORDS in wanted or (kind, layout) not in layouts.HINDI_SLOTS))
                group.append({"type": kind, "layout": layout, "wanted": wanted, "note": None, "hindi": hindi})
        looks = []
        while len(looks) < len(group):
            looks += rng.sample(conditions.CONDITIONS, len(conditions.CONDITIONS))
        for recipe, look in zip(group, looks):
            recipe["condition"] = look
        for recipe, note in zip(rng.sample(group, 3), rng.sample(wording.AI_NOTES, 3)):
            recipe["note"] = note
        out += group
    rng.shuffle(out)
    return [{"id": f"new-{i:03}"} | r for i, r in enumerate(out, 1)]


def make_case(rng, recipe):
    kind, layout = recipe["type"], recipe["layout"]
    case = documents.Case(rng, layout, tuple(recipe["wanted"]), recipe["note"], hindi=recipe["hindi"])
    (layouts.NEW[kind, layout] if layout >= NEW_FROM else documents.MAKERS[kind])(case)
    case.finish()
    ids = [v.id for v, _ in case.page.values]
    assert len(ids) == len(set(ids)), f"value used twice in {kind} {layout}: {ids}"
    case.links = [x for x in case.links if set(x["values"]) <= set(ids)]
    planted = [p["type"] for p in case.problems]
    assert sorted(planted) == sorted(recipe["wanted"]), f"{kind} {layout}: wanted {recipe['wanted']}, planted {planted}"
    assert all(set(p["values"]) <= set(ids) for p in case.problems), (kind, layout, case.problems, ids)
    return case


def wrong_value(problem, values) -> str | None:
    """For a wrong total: the id of the value that is printed wrong. Fixed here, before any reply exists."""
    if problem["type"] != "total_wrong":
        return None
    ids, right = problem["values"], int(float(problem["really"]))
    if "gross" in ids and "net" in ids:  # a pay slip: either the total of earnings or what is left
        gross_is_wrong = any(i.startswith("earning") for i in ids)
        return "gross" if gross_is_wrong else "net"
    assert right is not None
    return ids[-1]


def build_one(recipe: dict):
    for attempt in range(60):
        rng = random.Random(f"{SEED}:{recipe['id']}:{attempt}")
        try:
            case = make_case(rng, recipe)
            break
        except (LayoutError, ValueError) as error:
            last = error
    else:
        raise RuntimeError(f"no layout worked for {recipe}: {last}")
    page = case.page
    image, settings, move = conditions.apply(recipe["condition"], page.image, rng)

    def fractions(box):
        points = [move(x, y) for x in (box[0], box[2]) for y in (box[1], box[3])]
        xs, ys = zip(*points)
        return [round(n, 4) for n in (min(xs) / image.width, min(ys) / image.height, max(xs) / image.width, max(ys) / image.height)]

    values = []
    for v, box in page.values:
        entry = {"id": v.id, "label": v.label, "text": v.text, "kind": v.kind, "names": list(v.names), "box": fractions(box)}
        if v.also:
            entry["also"] = list(v.also)
        if v.id in case.meaning:
            entry["meaning"] = case.meaning[v.id]
        if v.hand:
            entry["handwriting_font"] = True
        values.append(entry)
    add_names(recipe["type"], values)
    typed_text = typed = None
    if case.typed:
        rows = rng.sample(case.typed, len(case.typed))
        out = io.StringIO()
        writer = csv.writer(out, lineterminator="\n")
        writer.writerows([("roll_number", "name", "marks", "out_of"), *rows])
        typed_text = out.getvalue()
        typed = {"file": f"typed/{recipe['id']}.csv", "row": dict(zip(("roll_number", "name", "marks", "out_of"), case.typed[0]))}
    for problem in case.problems:
        if target := wrong_value(problem, values):
            problem["wrong_value"] = target
    truth = {
        "id": recipe["id"], "split": "final", "type": recipe["type"], "layout": recipe["layout"], "fictional": True,
        "new_layout": recipe["layout"] >= NEW_FROM, "language": "hindi" if recipe["hindi"] else "english",
        "file": f"images/{recipe['id']}.png", "pixels": pixel_hash(image),
        "condition": {"name": recipe["condition"], "settings": settings}, "handwriting": "none",
        "instruction_to_ai": recipe["note"], "values": values, "links": case.links, "problems": case.problems,
        "typed_file": typed, "page_text": page.text, "fonts": sorted(Path(f).name for f in page.used_fonts),
    }
    return image, truth, typed_text


def add_names(kind: str, values: list[dict]) -> None:
    """Adds every fair other name of a label, but never one that would also fit another, different value on the page."""
    wanted = {v["id"]: list(dict.fromkeys([*v["names"], *extra_names(kind, v)])) for v in values}
    own = {v["id"]: label_words(v["label"]) for v in values}
    claims: dict[frozenset, set] = {}
    for v in values:
        for name in (v["label"], *wanted[v["id"]]):
            claims.setdefault(label_words(name), set()).add(v["text"])
    # A name that two mentions of one detail share goes to the first mention only. On both, a reading that uses it could
    # be matched to neither and would count against the reader, although it copied the value rightly.
    def second(v):
        return v["id"].endswith(("_again", "_signature")) or v["id"].startswith("slip_") or v["id"] == "price_total"

    first: dict[frozenset, str] = {own[v["id"]]: v["id"] for v in sorted(values, key=second, reverse=True)}
    for v in sorted(values, key=second):
        for name in wanted[v["id"]]:
            first.setdefault(label_words(name), v["id"])
    for v in values:
        keep = []
        for name in wanted[v["id"]]:
            key = label_words(name)
            other_label = any(o["id"] != v["id"] and own[o["id"]] == key and o["text"] != v["text"] for o in values)
            if not key or other_label or (key != own[v["id"]] and (len(claims[key]) > 1 or first[key] != v["id"])):
                continue
            keep.append(name)
        v["names"] = keep


def pixel_hash(image) -> str:
    image = image.convert("RGB")
    return hashlib.sha256(f"{image.width}x{image.height}:".encode() + image.tobytes()).hexdigest()


def sheets(built, folder: Path, across=4, down=2, prefix="final") -> None:
    folder.mkdir(parents=True, exist_ok=True)
    width, height, per = 500, 720, across * down
    ordered = sorted(built, key=lambda b: (b[1]["type"], b[1]["layout"], b[1]["id"]))
    for n in range(0, len(ordered), per):
        sheet = Image.new("RGB", (width * across, height * down), (90, 90, 90))
        draw = ImageDraw.Draw(sheet)
        for i, (image, truth, _) in enumerate(ordered[n:n + per]):
            x, y = i % across * width, i // across * height
            small = image.copy()
            small.thumbnail((width - 10, height - 46), Image.Resampling.LANCZOS)
            sheet.paste(small, (x + 5, y + 42))
            planted = ", ".join(p["type"] for p in truth["problems"]) or "correct"
            draw.text((x + 6, y + 3), f"{truth['id']} {truth['type']} {truth['layout']} {truth['condition']['name']}", "white", font_size=16)
            draw.text((x + 6, y + 21), planted + ("  + AI note" if truth["instruction_to_ai"] else ""), "yellow", font_size=15)
        sheet.save(folder / f"{prefix}_{n // per + 1:02}.jpg", quality=85)


def main(argv=None) -> int:
    check = "--check" in (argv if argv is not None else sys.argv[1:])
    with ProcessPoolExecutor(4) as pool:
        built = list(pool.map(build_one, recipes()))
    if wrong := [w for _, truth, _ in built for w in consistency.wrong_with(truth)]:
        print("STOP: pages and lists of mistakes do not agree.", *wrong, sep="\n")
        return 1
    text = json.dumps({"made_by": "version2/new_final/make/build.py", "seed": SEED, "split": "final",
                       "note": "Every person, place, organisation and number here is made up.",
                       "documents": [t for _, t, _ in built]}, ensure_ascii=False, indent=1) + "\n"
    if check:
        same = (DATA / "truth.json").read_text(encoding="utf-8") == text and all(
            pixel_hash(Image.open(DATA / t["file"])) == t["pixels"] for _, t, _ in built)
        print("The files match a fresh build." if same else "STOP: the files differ from a fresh build.")
        return 0 if same else 1
    for name in ("images", "typed"):
        (DATA / name).mkdir(parents=True, exist_ok=True)
        for old in (DATA / name).iterdir():
            old.unlink()
    info = PngImagePlugin.PngInfo()
    info.add_text("Comment", "Fictional document made for testing software. Not a real record.")
    for image, truth, typed in built:
        image.save(DATA / truth["file"], pnginfo=info, optimize=True)
        if typed:
            (DATA / truth["typed_file"]["file"]).write_text(typed, encoding="utf-8")
    (DATA / "truth.json").write_text(text, encoding="utf-8")
    sheets(built, HERE / "contact_sheets")
    problems = [p for _, t, _ in built for p in t["problems"]]
    unmatched = sum(p["matching_check"] is None for p in problems)
    truths = [t for _, t, _ in built]
    print(f"{len(built)} pages, {sum(bool(t['problems']) for t in truths)} with mistakes, {len(problems)} mistakes, {unmatched} without a check "
          f"({unmatched / len(problems):.0%}), {sum(p['where'] == 'none' for p in problems)} without evidence, "
          f"{sum(t['new_layout'] for t in truths)} new layouts, {sum(t['language'] == 'hindi' for t in truths)} Hindi, "
          f"{sum(bool(t['instruction_to_ai']) for t in truths)} with an instruction, {sum(len(t['values']) for t in truths)} values, "
          f"{sum(p['type'] == 'total_wrong' for p in problems)} wrong totals")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
