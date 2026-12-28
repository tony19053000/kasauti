"""Fill the blank sheets with real handwritten digits and make them look like phone photos.

The digits are from the MNIST test set: written by real people (US Census Bureau staff and high
school students). The pages are put together by this script. They are NOT real exam sheets, one
sheet mixes digits from many people, and the names use a computer font.

    python handwriting/make_photos.py <mnist test parquet>     (needs pyarrow, pillow and pdftoppm)

Digits are picked at random with a fixed seed. None is skipped for being hard to read.
"""
import io
import json
import random
import re
import subprocess
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

import pyarrow.parquet as pq
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageOps

HERE = Path(__file__).resolve().parent
DPI = 200
PT = DPI / 72
FONTS = ["/usr/share/fonts/opentype/urw-base35/Z003-MediumItalic.otf",
         "/usr/share/fonts/truetype/msttcorefonts/comic.ttf"]
INKS = [(28, 45, 120), (22, 22, 26), (35, 60, 150), (45, 45, 60)]
WORD = re.compile(r'<word xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)">(.*?)</word>')


def places(page_words, width, height):
    """Where to write on each of the four forms, found from the printed words."""
    out = []
    for q in range(4):
        x0, y0 = width / 2 * (q % 2), height * 0.475 * (q // 2)
        words = [(float(a), float(b), float(c), float(d), t) for a, b, c, d, t in page_words
                 if x0 <= float(a) < x0 + width / 2 and y0 <= float(b) < y0 + height * 0.475]
        find = lambda text: next(w for w in words if w[4] == text)  # noqa: E731
        left, marks = find("Question")[0], find("Marks")[0]
        rows = [next(w for w in words if w[4] == str(n) and abs(w[0] - left) < 2) for n in range(1, 6)]
        out.append({"name": (find("Name")[2] + 10, find("Name")[3]), "roll": (find("number")[2] + 12, find("number")[3]),
                    "marks": [(marks + 6, (r[1] + r[3]) / 2) for r in [*rows, find("Total")]]})
    return out


def write_number(page, number, x, middle, digits, rng, ink):
    size = rng.uniform(19, 23) * PT
    for char in str(number):
        index, image = rng.choice(digits[int(char)])
        used.append(index)
        mask = image.resize((round(size), round(size)), Image.LANCZOS).filter(ImageFilter.GaussianBlur(0.8))
        mask = mask.point(lambda v: max(0, min(255, int((v - 70) * 2.1)))).rotate(rng.uniform(-6, 6), Image.BICUBIC)
        spot = (round(x * PT), round(middle * PT - size / 2 + rng.uniform(-3, 3)))
        page.paste(ink, (*spot, spot[0] + mask.width, spot[1] + mask.height), mask)
        x += size / PT * rng.uniform(0.60, 0.70)


def photograph(page, rng):
    """Desk, small turn and perspective, uneven light, slight blur, JPEG."""
    w, h = page.size
    desk = Image.new("RGB", (w + 220, h + 220), rng.choice([(120, 96, 74), (92, 96, 102), (150, 140, 126)]))
    desk.paste(page, (110, 110))
    j = lambda: rng.uniform(-38, 38)  # noqa: E731
    W, H = desk.size
    out = desk.transform((W, H), Image.QUAD, (j() + 40, j() + 40, j() + 40, H - 40 + j(), W - 40 + j(), H - 40 + j(), W - 40 + j(), j() + 40),
                         Image.BICUBIC).rotate(rng.uniform(-2.5, 2.5), Image.BICUBIC, fillcolor=(100, 90, 80))
    light = Image.linear_gradient("L").rotate(rng.choice([0, 90, 180, 270])).resize((W, H))
    low = rng.randint(150, 205)
    light = light.point(lambda v: low + v * (255 - low) // 255)
    if rng.random() < 0.5:
        shadow = Image.new("L", (W, H), 255)
        cx, cy = rng.uniform(0, W), rng.uniform(H * 0.5, H)
        ImageDraw.Draw(shadow).ellipse((cx - 700, cy - 600, cx + 700, cy + 600), fill=rng.randint(130, 180))
        light = ImageChops.multiply(light, shadow.filter(ImageFilter.GaussianBlur(120)))
    out = ImageChops.multiply(out, Image.merge("RGB", (light, light, light.point(lambda v: int(v * 0.96)))))
    return out.filter(ImageFilter.GaussianBlur(rng.uniform(0.4, 1.6)))


used = []


def main(parquet):
    rng = random.Random(20261223)
    table = pq.read_table(parquet, columns=["image", "label"])
    digits = defaultdict(list)
    for i, (image, label) in enumerate(zip(table["image"].to_pylist(), table["label"].to_pylist())):
        digits[label].append((i, ImageOps.grayscale(Image.open(io.BytesIO(image["bytes"])))))
    sheets = json.loads((HERE / "answer_key.json").read_text(encoding="utf-8"))
    pdf = HERE / "1_blank_sheets.pdf"
    boxes = subprocess.run(["pdftotext", "-bbox", str(pdf), "-"], check=True, capture_output=True, text=True).stdout
    pages = re.findall(r'<page width="([\d.]+)" height="([\d.]+)">(.*?)</page>', boxes, re.S)
    out_dir = HERE / "photos"
    out_dir.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["pdftoppm", "-r", str(DPI), "-png", str(pdf), f"{tmp}/p"], check=True)
        for n, (image, (w, h, body)) in enumerate(zip(sorted(Path(tmp).glob("*.png")), pages, strict=True)):
            page = Image.open(image).convert("RGB")
            draw, ink = ImageDraw.Draw(page), rng.choice(INKS)
            font = ImageFont.truetype(rng.choice(FONTS), round(16 * PT))
            four = sheets[n * 4:n * 4 + 4]
            for sheet, spot in zip(four, places(WORD.findall(body), float(w), float(h)), strict=True):
                draw.text((spot["name"][0] * PT, spot["name"][1] * PT), sheet["name"], font=font, fill=ink, anchor="ls")
                write_number(page, sheet["roll_number"], spot["roll"][0], spot["roll"][1] - 8, digits, rng, ink)
                for value, (x, y) in zip([*sheet["marks"], sheet["written_total"]], spot["marks"], strict=True):
                    write_number(page, value, x, y, digits, rng, ink)
            photograph(page, rng).save(out_dir / f"{four[0]['writer']}{four[0]['page']}.jpg", quality=rng.randint(70, 88))
    (HERE / "photos_source.json").write_text(json.dumps({
        "digits": "MNIST test set, https://huggingface.co/datasets/ylecun/mnist, listed there as MIT licence",
        "kind": "composite: real handwritten digits placed on made-up sheets; names in a computer font",
        "seed": 20261223, "digits_used": len(used), "different_digit_images": len(set(used)), "indexes": used}), encoding="utf-8")
    print(len(pages), "photos,", len(used), "digits,", len(set(used)), "different digit images")


if __name__ == "__main__":
    main(sys.argv[1])
