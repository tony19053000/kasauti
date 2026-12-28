"""Cuts the pages in handwriting/photos/ into single forms for the evaluation.

    python evaluation/handwriting.py      writes data/handwriting/ and contact sheets

What they are: REAL HANDWRITTEN DIGITS ON MADE-UP SHEETS. The digits come from MNIST. The pages, the light, the tilt
and the names (a computer font) are made by a program. Never call them real exam sheets or real photos.
A page is found by its file name (A1.jpg) and a form by its place on the page. The results stay apart from the made-up set.
"""
import csv
import io
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps, UnidentifiedImageError  # noqa: E402

from evaluation.dataset import DATA, DataError  # noqa: E402
from evaluation.run_calls import pixel_hash  # noqa: E402

KIT = ROOT / "handwriting"
SHEETS = Path(__file__).resolve().parent / "contact_sheets"
WHAT = "real handwritten digits on made-up sheets"
SEARCH_SIZE = 1400   # the page is made this high for finding the borders
FORM_SIZE = 1400     # the longer side of a cut-out form


# --- finding the four printed borders ---

def _dark_shapes(grey: Image.Image):
    """Connected dark lines, as lists of (x, y). Dark means darker than its surroundings, so a shadow does not matter."""
    around = grey.filter(ImageFilter.GaussianBlur(20))
    mask = ImageChops.subtract(around, grey).point(lambda v: 255 if v > 18 else 0).filter(ImageFilter.MaxFilter(3))
    width, height = mask.size
    left = bytearray(mask.tobytes())
    for start in range(len(left)):
        if not left[start]:
            continue
        left[start] = 0
        shape, queue = [], [start]
        while queue:
            at = queue.pop()
            x, y = at % width, at // width
            shape.append((x, y))
            for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
                if 0 <= nx < width and 0 <= ny < height and left[ny * width + nx]:
                    left[ny * width + nx] = 0
                    queue.append(ny * width + nx)
        yield shape


def _corners(shape) -> tuple:
    """Top left, top right, bottom right and bottom left of a frame that is roughly upright."""
    return (min(shape, key=lambda p: p[0] + p[1]), max(shape, key=lambda p: p[0] - p[1]),
            max(shape, key=lambda p: p[0] + p[1]), min(shape, key=lambda p: p[0] - p[1]))


def _is_frame(shape, corners) -> bool:
    """Dark points follow all four sides, almost without a gap."""
    points, near = set(shape), range(-6, 7)
    for (x1, y1), (x2, y2) in zip(corners, corners[1:] + corners[:1]):
        steps = [(round(x1 + (x2 - x1) * i / 100), round(y1 + (y2 - y1) * i / 100)) for i in range(101)]
        if sum(any((x + dx, y + dy) in points for dx in near for dy in near) for x, y in steps) < 90:
            return False
    return True


def find_forms(photo: Image.Image) -> list[tuple]:
    """The corners of the four forms: top left, top right, bottom left, bottom right."""
    scale = SEARCH_SIZE / photo.height
    small = ImageOps.grayscale(photo.resize((round(photo.width * scale), SEARCH_SIZE), Image.Resampling.LANCZOS))
    frames = []
    for shape in _dark_shapes(small):
        if len(shape) < SEARCH_SIZE // 2:
            continue
        across, down = ([p[i] for p in shape] for i in (0, 1))
        # The table inside a form is a frame too, but it is much lower than the form.
        if 0.25 < (max(across) - min(across)) / small.width < 0.6 and 0.3 < (max(down) - min(down)) / small.height < 0.6:
            corners = _corners(shape)
            if _is_frame(shape, corners):
                frames.append(corners)
    if len(frames) != 4:
        raise DataError(f"found {len(frames)} of 4 printed borders")
    frames.sort(key=lambda c: sum(y for _, y in c))
    ordered = [f for row in (frames[:2], frames[2:]) for f in sorted(row, key=lambda c: sum(x for x, _ in c))]
    return [tuple((x / scale, y / scale) for x, y in f) for f in ordered]


def cut_out(photo: Image.Image, corners) -> Image.Image:
    """One form, made straight, with a little of the paper around its border."""
    cx, cy = (sum(p[i] for p in corners) / 4 for i in (0, 1))
    a, b, c, d = [(cx + (x - cx) * 1.03, cy + (y - cy) * 1.02) for x, y in corners]

    def length(p, q):
        return ((p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2) ** 0.5
    width, height = (length(a, b) + length(d, c)) / 2, (length(a, d) + length(b, c)) / 2
    shrink = min(1, FORM_SIZE / max(width, height))
    return photo.transform((round(width * shrink), round(height * shrink)), Image.Transform.QUAD, (*a, *d, *c, *b),
                           Image.Resampling.BICUBIC)


# --- the truth ---

def truth_for(sheet: dict, typed: dict, image: Image.Image, what: str) -> dict:
    name, marks, limits = f"hand-{sheet['id']}", sheet["marks"], sheet["maximum"]
    total, right = str(sheet["written_total"]), sum(marks)
    values = [("issuer", "College", "Greenfield College", "text", ["institution", "issued by", "school"]),
              ("title", "Title", "Answer booklet: marks summary", "text", ["document title", "document type", "heading"]),
              ("name", "Name", sheet["name"], "name", ["student name", "candidate name"]),
              ("roll_number", "Roll number", str(sheet["roll_number"]), "id", ["roll no"])]
    for n, (mark, limit) in enumerate(zip(marks, limits, strict=True), 1):
        values += [(f"max{n}", f"Question {n}, Maximum", str(limit), "number", [f"{n} maximum", f"q{n} max marks"]),
                   (f"part{n}", f"Question {n}, Marks", str(mark), "number", [f"question {n}", f"q{n} marks"])]
    values += [("total_max", "Total, Maximum", "100", "number", ["maximum total marks", "maximum marks", "total maximum marks"]),
               ("total", "Total", total, "number", ["total marks", "total marks obtained"]),
               ("sheet", "Sheet", sheet["id"], "id", ["sheet number", "sheet id"])]
    problems = []
    if sheet["written_total"] != right:
        problems.append({"type": "total_wrong", "values": [*(f"part{n}" for n in range(1, len(marks) + 1)), "total"], "where": "page",
                         "matching_check": "sum", "expected": f"The marks add up to {right}, not {total}.", "really": str(right)})
    if typed["marks"] != total:
        problems.append({"type": "typed_mark_differs", "values": ["total"], "where": "typed_file", "matching_check": "typed file",
                         "expected": f"The paper says {total}, the typed file {typed['marks']}.", "really": total})
    return {
        "id": name, "split": "handwriting", "type": "mark_sheet", "layout": "handwriting kit",
        "file": f"images/{name}.png", "pixels": pixel_hash(image), "condition": {"name": "photo-like page", "settings": {}},
        "handwriting": what, "instruction_to_ai": None,
        "values": [dict(zip(("id", "label", "text", "kind", "names"), v)) for v in values], "links": [], "problems": problems,
        "typed_file": {"file": "typed/all.csv", "row": dict(typed)},
        "page_text": ["Greenfield College", "Answer booklet: marks summary", f"Name {sheet['name']}",
                      f"Roll number {sheet['roll_number']}", "Question Maximum Marks",
                      *(f"{n} {limit} {mark}" for n, (mark, limit) in enumerate(zip(marks, limits), 1)),
                      f"Total 100 {total}", f"Sheet {sheet['id']}"],
    }


# --- everything together ---

def import_pages(kit: Path = KIT, data: Path = DATA, what: str = WHAT) -> list[tuple[Image.Image, dict]]:
    """Writes data/handwriting/. `what` names the pages in every result; tests with drawn pages must change it."""
    sheets = {(f"{s['writer']}{s['page']}", s["place"]): s
              for s in json.loads((kit / "answer_key.json").read_text(encoding="utf-8"))}
    with (kit / "typed_results.csv").open(newline="", encoding="utf-8") as file:
        typed = {row["roll_number"]: row | {"out_of": "100"} for row in csv.DictReader(file)}  # 100 is printed on every form
    for sheet in sheets.values():
        row = typed.get(str(sheet["roll_number"]), {})
        if (row.get("name"), row.get("marks")) != (sheet["name"], str(sheet["typed_total"])):
            raise DataError(f"typed_results.csv and answer_key.json do not agree about sheet {sheet['id']}")
    photos = {p.stem: p for p in sorted((kit / "photos").glob("*.*"))}
    if set(photos) != {page for page, _ in sheets}:
        raise DataError(f"the pages do not match the answer key: {sorted(set(photos) ^ {page for page, _ in sheets})}")

    forms = []
    for page, path in photos.items():
        try:
            photo = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
            corners = find_forms(photo)
        except (UnidentifiedImageError, OSError):
            raise DataError(f"{path.name} cannot be opened as a picture") from None
        except DataError as error:
            raise DataError(f"{path.name}: {error}") from None
        for place, quad in enumerate(corners, 1):
            image, sheet = cut_out(photo, quad), sheets[page, place]
            forms.append((image, truth_for(sheet, typed[str(sheet["roll_number"])], image, what)))

    out = data / "handwriting"
    for name in ("images", "typed"):
        (out / name).mkdir(parents=True, exist_ok=True)
        for old in (out / name).iterdir():
            old.unlink()
    table = io.StringIO()
    writer = csv.DictWriter(table, ("roll_number", "name", "marks", "out_of"), lineterminator="\n")
    writer.writeheader()
    writer.writerows(typed.values())
    (out / "typed" / "all.csv").write_text(table.getvalue(), encoding="utf-8")
    for image, truth in forms:
        image.save(out / truth["file"], optimize=True)
    (out / "truth.json").write_text(json.dumps({"made_by": "evaluation/handwriting.py", "note": what[0].upper() + what[1:] + ".",
                                                "documents": [t for _, t in forms]}, ensure_ascii=False, indent=1) + "\n",
                                    encoding="utf-8")
    return forms


def contact_sheets(forms, folder: Path = SHEETS, across=5, down=4) -> None:
    """Each form under the text it should show, for checking by eye."""
    folder.mkdir(parents=True, exist_ok=True)
    width, height, per = 430, 630, across * down
    for n in range(0, len(forms), per):
        sheet = Image.new("RGB", (width * across, height * down), (90, 90, 90))
        draw = ImageDraw.Draw(sheet)
        for i, (image, truth) in enumerate(forms[n:n + per]):
            x, y = i % across * width, i // across * height
            text = {v["id"]: v["text"] for v in truth["values"]}
            draw.text((x + 6, y + 3), f"{text['sheet']}  {text['name']}  {text['roll_number']}", "white", font_size=19)
            draw.text((x + 6, y + 25), " ".join(text[f"part{k}"] for k in range(1, 6)) + f" = {text['total']}", "yellow", font_size=19)
            small = image.copy()
            small.thumbnail((width - 12, height - 54), Image.Resampling.LANCZOS)
            sheet.paste(small, (x + 6, y + 50))
        sheet.save(folder / f"handwriting_{n // per + 1:02}.jpg", quality=85)


if __name__ == "__main__":
    try:
        made = import_pages()
    except DataError as error:
        raise SystemExit(f"STOP: {error}")
    contact_sheets(made)
    print(f"{len(made)} forms ({WHAT}) were cut out into {(DATA / 'handwriting').relative_to(ROOT)}. "
          "Check them in contact_sheets/handwriting_*.jpg.")
