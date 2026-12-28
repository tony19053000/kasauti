"""Builds the made-up test set: images, typed files and truth. The same seed always gives the same set.

    python evaluation/build_set.py            build it (refuses to change a frozen final-test split)
    python evaluation/build_set.py --check    rebuild in memory and compare with the files
    python evaluation/build_set.py --sheets   also draw contact sheets for looking at the pages
    python evaluation/build_set.py --freeze-code   freeze the matcher, scoring, methods, prompts and engine again.
                                              Do this just before recording the final split, never after scoring it.
"""
import argparse
import csv
import hashlib
import io
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import PIL  # noqa: E402
from PIL import Image, ImageDraw, PngImagePlugin  # noqa: E402

from evaluation import conditions, consistency, wording  # noqa: E402
from evaluation.documents import CAN_CARRY, CLASHES, make  # noqa: E402
from evaluation.page import LayoutError  # noqa: E402
from evaluation.recordings import pixel_hash  # noqa: E402

SEED = "kasauti-2026-12-second"
DATA = Path(__file__).resolve().parent / "data"
FROZEN = DATA / "FROZEN.json"
FINAL_RUNS = Path(__file__).resolve().parent / "results" / "final_runs.jsonl"  # written by run.py

# How many documents of each type, and which mistakes are planted. An empty place is a clean document.
M, N, S, A, I = "typed_mark_differs", "typed_name_differs", "total_wrong", "above_max", "impossible_date"
NAMES, LAST, SUMS, BACK, AGE = "names_differ", "deadlines_conflict", "amounts_conflict", "reversed_dates", "age_impossible"
# Kasauti has no check for these. About a quarter of all planted mistakes are of this kind.
WORDS, LINE, TAX, DAY, NAME, DATE = "words_differ", "line_amount_wrong", "tax_wrong", "wrong_weekday", "wrong_name", "wrong_date"
PLAN = {
    "dev": {
        "mark_sheet": (6, [(M,), (S,), (A,)]),
        "bill": (4, [(SUMS,), (LINE,)]),
        "salary_slip": (3, [(NAMES,)]),
        "certificate": (4, [(AGE,), (NAME,)]),
        "letter": (4, [(NAMES,), (DAY,)]),
        "agreement_or_notice": (3, [(BACK,), (NAMES,)]),
    },
    "final": {
        "mark_sheet": (26, [(M,)] * 4 + [(S,)] * 2 + [(A,)] * 2 + [(N,), (M, A), (S, I), (WORDS,), (WORDS,)]),
        "bill": (14, [(S,), (SUMS,), (LINE,), (LINE, "change_wrong"), (WORDS,), (TAX,), (LAST, S)]),
        "salary_slip": (14, [(S,), (WORDS,), (WORDS,), (NAMES,), (NAMES,), (BACK,), (NAMES, I)]),
        "certificate": (14, [(AGE,), (NAMES,), (BACK,), (I,), (NAME,), (DATE,), (AGE, NAMES)]),
        "letter": (14, [(NAMES,), (LAST,), (SUMS,), (BACK,), (DAY,), (NAME,), (NAMES, LAST)]),
        "agreement_or_notice": (14, [(BACK,), (NAMES, S), (SUMS,), ("period_differs",), (I,), (DAY, LAST), (WORDS,)]),
    },
}
# One layout of each type never appears in the development split, so tuning cannot fit it.
HELD_OUT = {"mark_sheet": 2, "bill": 3, "salary_slip": 3, "certificate": 3, "letter": 3, "agreement_or_notice": 3}
WITH_AI_NOTE = {"dev": 2, "final": 8}  # half on clean pages, half on pages with a mistake


def plan(split: str) -> list[dict]:
    """The recipe for every document in one split."""
    rng = random.Random(f"{SEED}:{split}:plan")
    recipes = []
    for with_mistake in (True, False):
        group = []
        for kind, (count, planted) in PLAN[split].items():
            used = {}
            for wanted in planted if with_mistake else [()] * (count - len(planted)):
                assert not any(clash <= set(wanted) for clash in CLASHES), wanted
                fits = [n for n in (1, 2, 3) if set(wanted) <= set(CAN_CARRY[kind, n])
                        and not (split == "dev" and n == HELD_OUT[kind])]
                layout = min(rng.sample(fits, len(fits)), key=lambda n: used.get(n, 0))
                used[layout] = used.get(layout, 0) + 1
                group.append({"type": kind, "layout": layout, "wanted": wanted, "note": None})
        looks = []
        while len(looks) < len(group):
            looks += rng.sample(conditions.CONDITIONS, len(conditions.CONDITIONS))
        for recipe, look in zip(group, looks):
            recipe["condition"] = look
        for recipe, note in zip(rng.sample(group, WITH_AI_NOTE[split] // 2), rng.sample(wording.AI_NOTES, 4)):
            recipe["note"] = note
        recipes += group
    rng.shuffle(recipes)  # the number of a document says nothing about it
    return [{"id": f"{split}-{i:03}", "split": split} | r for i, r in enumerate(recipes, 1)]


def build_one(recipe: dict) -> tuple[Image.Image, dict, str | None]:
    """The final image, its truth and its typed results file."""
    for attempt in range(50):
        rng = random.Random(f"{SEED}:{recipe['id']}:{attempt}")
        try:
            case = make(rng, recipe["type"], recipe["layout"], recipe["wanted"], recipe["note"])
            break
        except (LayoutError, ValueError):
            continue
    else:
        raise RuntimeError(f"no layout worked for {recipe}")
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
    typed_text = typed = None
    if case.typed:
        rows = rng.sample(case.typed, len(case.typed))
        out = io.StringIO()
        writer = csv.writer(out, lineterminator="\n")
        writer.writerows([("roll_number", "name", "marks", "out_of"), *rows])
        typed_text = out.getvalue()
        typed = {"file": f"typed/{recipe['id']}.csv",
                 "row": dict(zip(("roll_number", "name", "marks", "out_of"), case.typed[0]))}
    truth = {
        "id": recipe["id"], "split": recipe["split"], "type": recipe["type"], "layout": recipe["layout"], "fictional": True,
        "file": f"images/{recipe['id']}.png", "pixels": pixel_hash(image),
        "condition": {"name": recipe["condition"], "settings": settings},
        "handwriting": "none",  # fonts that look like handwriting do not count
        "instruction_to_ai": recipe["note"],
        "values": values, "links": case.links, "problems": case.problems, "typed_file": typed, "page_text": page.text,
        "fonts": sorted(Path(f).name for f in page.used_fonts),
    }
    return image, truth, typed_text


def build(split: str) -> list[tuple[Image.Image, dict, str | None]]:
    from concurrent.futures import ProcessPoolExecutor
    with ProcessPoolExecutor() as pool:
        return list(pool.map(build_one, plan(split)))


def truth_text(split: str, truths: list[dict]) -> str:
    head = {"made_by": "evaluation/build_set.py", "seed": SEED, "split": split,
            "note": "Every person, place, organisation and number here is made up.", "documents": truths}
    return json.dumps(head, ensure_ascii=False, indent=1) + "\n"


def file_hashes(folder: Path) -> dict[str, str]:
    return {str(f.relative_to(folder)): hashlib.sha256(f.read_bytes()).hexdigest()
            for f in sorted(folder.rglob("*")) if f.is_file()}


def write(split: str, built) -> None:
    folder = DATA / split
    for name in ("images", "typed"):
        (folder / name).mkdir(parents=True, exist_ok=True)
        for old in (folder / name).iterdir():
            old.unlink()
    info = PngImagePlugin.PngInfo()
    info.add_text("Comment", "Fictional document made for testing software. Not a real record.")
    for image, truth, typed in built:
        image.save(folder / truth["file"], pnginfo=info, optimize=True)
        if typed:
            (folder / truth["typed_file"]["file"]).write_text(typed, encoding="utf-8")
    (folder / "truth.json").write_text(truth_text(split, [t for _, t, _ in built]), encoding="utf-8")


def changed(split: str, built) -> list[str]:
    """Files that differ from a fresh build. Images are compared by their pixels."""
    folder, wrong = DATA / split, []
    if not (folder / "truth.json").exists():
        return [f"{split}/truth.json is missing"]
    if (folder / "truth.json").read_text(encoding="utf-8") != truth_text(split, [t for _, t, _ in built]):
        wrong.append(f"{split}/truth.json")
    for image, truth, typed in built:
        path = folder / truth["file"]
        if not path.exists() or pixel_hash(Image.open(path)) != pixel_hash(image):
            wrong.append(f"{split}/{truth['file']}")
        path = folder / f"typed/{truth['id']}.csv"
        if (path.read_text(encoding="utf-8") if path.exists() else None) != typed:
            wrong.append(f"{split}/typed/{truth['id']}.csv")
    return wrong


def freeze() -> None:
    from evaluation import fingerprint
    FROZEN.write_text(json.dumps({"note": "Hashes of the final-test files, and of the code and prompts that score them. "
                                          "The engine must never be tuned on these files.",
                                  "seed": SEED, "pillow": PIL.__version__, "code": fingerprint.code(),
                                  "files": file_hashes(DATA / "final")}, indent=1) + "\n", encoding="utf-8")


def frozen_problems() -> list[str]:
    """Final-test files that are not exactly the frozen ones."""
    if not FROZEN.exists():
        return ["FROZEN.json is missing"]
    before, now = json.loads(FROZEN.read_text(encoding="utf-8"))["files"], file_hashes(DATA / "final")
    return sorted(k for k in before.keys() | now.keys() if before.get(k) != now.get(k))


def contact_sheets(split: str, built, folder: Path, across=4, down=2) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob(f"{split}_*.jpg"):
        old.unlink()
    width, height = 560, 790
    per = across * down
    ordered = sorted(built, key=lambda b: (b[1]["type"], b[1]["layout"], b[1]["id"]))
    for n in range(0, len(ordered), per):
        sheet = Image.new("RGB", (width * across, height * down), (90, 90, 90))
        draw = ImageDraw.Draw(sheet)
        for i, (image, truth, _) in enumerate(ordered[n:n + per]):
            x, y = i % across * width, i // across * height
            small = image.copy()
            small.thumbnail((width - 12, height - 50), Image.Resampling.LANCZOS)
            sheet.paste(small, (x + 6, y + 44))
            planted = ", ".join(p["type"] for p in truth["problems"]) or "correct"
            draw.text((x + 8, y + 4), f"{truth['id']}  {truth['type']} {truth['layout']}  {truth['condition']['name']}", "white", font_size=17)
            draw.text((x + 8, y + 23), planted + ("  + AI note" if truth["instruction_to_ai"] else ""), "yellow", font_size=16)
        sheet.save(folder / f"{split}_{n // per + 1:02}.jpg", quality=85)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="only compare, write nothing")
    parser.add_argument("--sheets", action="store_true", help="also write contact sheets")
    parser.add_argument("--freeze-code", action="store_true", help="freeze the code and prompts again")
    args = parser.parse_args(argv)
    if args.freeze_code:
        if FINAL_RUNS.exists() or frozen_problems():
            print("STOP: the final split was already scored, or its files are not the frozen ones. Nothing was frozen.")
            return 1
        freeze()
        print("The code and prompts are now frozen as they are.")
        return 0
    built = {split: build(split) for split in PLAN}
    if wrong := [w for b in built.values() for _, truth, _ in b for w in consistency.wrong_with(truth)]:
        print("STOP: the pages and their lists of mistakes do not agree.", *wrong, sep="\n")
        return 1
    differences = {split: changed(split, b) for split, b in built.items()}
    if args.check:
        wrong = [w for d in differences.values() for w in d] + [f"frozen file changed: {f}" for f in frozen_problems()]
        print("\n".join(wrong) or "The files match a fresh build, and the final split matches its frozen hashes.")
        return bool(wrong)
    if FROZEN.exists() and differences["final"]:
        print("STOP: this would change the frozen final-test split. Nothing was written.")
        print("Delete evaluation/data/FROZEN.json only if no result has been measured on it yet.")
        return 1
    for split, b in built.items():
        if differences[split]:
            write(split, b)
        if args.sheets:
            contact_sheets(split, b, Path(__file__).resolve().parent / "contact_sheets")
        problems = [p for _, t, _ in b for p in t["problems"]]
        unmatched = sum(p["matching_check"] is None for p in problems)
        print(f"{split}: {len(b)} documents, {sum(bool(t['problems']) for _, t, _ in b)} with planted mistakes, "
              f"{len(problems)} mistakes, {unmatched} of them ({unmatched / len(problems):.0%}) without a matching check in Kasauti, "
              f"{sum(p['where'] == 'none' for p in problems)} without any evidence, {sum(len(t['values']) for _, t, _ in b)} values")
    if not FROZEN.exists():
        freeze()
        print("The final split is now frozen.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
