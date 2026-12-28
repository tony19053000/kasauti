"""60 mark summaries with MNIST test digits that the first handwriting set did not use, on three table layouts.

    python -m hand.make_hand <folder with the two MNIST test files>     (run inside version2/new_final)

REAL HANDWRITTEN DIGITS ON MADE-UP SHEETS. Never call them real exam sheets or real photos. Digits are picked at random with a
fixed seed; none is skipped for being hard to read. Needs google-chrome, pdftotext and pdftoppm.
"""
import csv
import gzip
import io
import json
import random
import subprocess
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

from make.build import pixel_hash, sheets as contact
from make import consistency
from . import photos as p
from .forms import cut_out, find_forms

HERE = Path(__file__).resolve().parent.parent
MAIN = HERE.parent.parent
DATA = HERE / "data" / "handwriting"
SEED = "kasauti-v2-new-final-hand-2026-12-23"
FIRST = "Anil Bina Chitra Deepak Ekta Firoz Gauri Hemant Indu Jai Kavita Lalit Mira Naresh Ojha Pankaj Reena Sunil Tara Vimal".split()
LAST = "Arora Bansal Chawla Desai Goel Jain Kapoor Lal Malik Negi Pandey Roy Suri Tandon Vyas".split()
MAXIMA = {"A": (10, 10, 20, 20, 40), "B": (25, 25, 25, 25), "C": (10, 10, 20, 20, 20, 20)}
CSS = """@page{size:A4;margin:0}*{box-sizing:border-box}body{margin:0;font:12pt/1.3 Arial,"Liberation Sans",sans-serif;color:#000}
.p{width:210mm;height:297mm;padding:9mm;page-break-after:always;position:relative}
.g{display:grid;grid-template-columns:1fr 1fr;grid-template-rows:1fr 1fr;gap:7mm;height:268mm}
.c{border:1.2pt solid #000;padding:5mm}.c h2{font-size:13pt;margin:0;text-align:center}.c p{margin:0 0 2mm;text-align:center;font-size:9pt}
.l{display:flex;align-items:flex-end;height:11mm;font-size:11pt}.l i{flex:1;border-bottom:.8pt solid #000;margin-left:2mm;height:9mm}
table{width:100%;border-collapse:collapse}.c table{margin-top:4mm}td,th{border:.8pt solid #000;padding:1.5mm 2mm;text-align:left}
.c td{height:11.5mm}.c td:nth-child(3){width:26mm}.id{font-size:8pt;text-align:right;margin-top:3mm}
.B table{table-layout:fixed}.B td{height:13mm;text-align:center;padding:1mm;font-size:10.5pt}.B td:nth-child(3){width:auto}.B th{font-size:10.5pt;text-align:center;padding:1mm}.B th:first-child{width:19mm}
.C td{height:8.6mm;padding:.6mm 2mm}.C td:nth-child(2){width:28mm}.C td:nth-child(3){width:22mm}
.C .box{display:flex;justify-content:space-between;border:1.6pt solid #000;height:15mm;padding:4mm 3mm;margin-top:2mm;font-weight:bold}"""


def make_sheets():
    rng = random.Random(SEED)
    names = rng.sample([f"{a} {b}" for a in FIRST for b in LAST], 60)
    rolls = rng.sample(range(1001, 9999), 60)
    layouts = ["A"] * 20 + ["B"] * 20 + ["C"] * 20
    wrong_total = set()
    for start in (0, 20, 40):
        wrong_total |= set(rng.sample(range(start, start + 20), 3))
    typo = set()
    for start in (0, 20, 40):
        typo |= set(rng.sample([i for i in range(start, start + 20) if i not in wrong_total], 5))
    out = []
    for i, (name, roll, kind) in enumerate(zip(names, rolls, layouts)):
        marks = [rng.randint(m // 4, m) for m in MAXIMA[kind]]
        total = written = sum(marks)
        if i in wrong_total:
            written = rng.choice([t for t in (total + 10, total - 10, total + 1, total - 1) if 0 <= t <= 100 and t != total])
        typed = written
        if i in typo:
            swapped = int(str(written)[::-1])
            typed = swapped if swapped != written and written % 10 and swapped <= 100 else rng.choice(
                [t for t in (written - 30, written - 20, written + 20, written + 10) if 0 <= t <= 100])
        out.append({"id": f"N{kind}{i // 4 + 1:02}-{i % 4 + 1}", "layout": kind, "name": name, "roll_number": roll, "marks": marks,
                    "maximum": list(MAXIMA[kind]), "written_total": written, "true_sum": total, "typed_total": typed})
    return out


def card(s) -> str:
    kind, sheet = s["layout"], s["id"]
    if kind == "A":
        rows = "".join(f"<tr><td>{q}<td>{m}<td></tr>" for q, m in enumerate(MAXIMA["A"], 1))
        return (f"<div class=c><h2>Greenfield College</h2><p>Answer booklet: marks summary</p><div class=l>Name<i></i></div><div class=l>Roll number<i></i></div>"
                f"<table><tr><th>Question<th>Maximum<th>Marks</tr>{rows}<tr><td><b>Total</b><td>100<td></tr></table><div class=id>Sheet {sheet}</div></div>")
    if kind == "B":
        head = "".join(f"<th>{n}" for n in range(1, 5))
        return (f"<div class=\"c B\"><h2>Lakeview College</h2><p>Internal assessment record</p><div class=l>Candidate<i></i></div><div class=l>Seat number<i></i></div>"
                f"<table><tr><th>Item{head}<th>Sum</tr><tr><td>Out of" + "<td>25" * 4 + "<td>100</tr><tr><td>Scored" + "<td>" * 5 +
                f"</tr></table><p style='margin-top:6mm'>Sum is out of one hundred.</p><div class=id>Sheet {sheet}</div></div>")
    rows = "".join(f"<tr><td>{letter}<td><td>{m}</tr>" for letter, m in zip("KLMNPR", MAXIMA["C"]))
    return (f"<div class=\"c C\"><h2>Riverside Polytechnic</h2><p>Practical examination slip</p><div class=l>Student<i></i></div><div class=l>Register<i></i></div>"
            f"<div class=box><span>Awarded in all</span><span style='font-weight:normal'>out of 100</span></div>"
            f"<table><tr><th>Station<th>Awarded<th>Limit</tr>{rows}</table><div class=id>Sheet {sheet}</div></div>")


def places(words, width, height, four):
    """Where to write on each of the four forms, found from the printed words. Returns points (left edge, middle) in points."""
    out = []
    for q, sheet in enumerate(four):
        x0, y0 = width / 2 * (q % 2), height * 0.475 * (q // 2)
        mine = [(float(a), float(b), float(c), float(d), t) for a, b, c, d, t in words
                if x0 <= float(a) < x0 + width / 2 and y0 <= float(b) < y0 + height * 0.475]

        def find(text, after=None):
            return next(w for w in mine if w[4] == text and (after is None or after(w)))
        mid = lambda w: (w[1] + w[3]) / 2  # noqa: E731
        kind = sheet["layout"]
        if kind == "A":
            left, marks = find("Question")[0], find("Marks")[0]
            rows = [find(str(n), lambda w: abs(w[0] - left) < 2) for n in range(1, 6)]
            cells = [(marks + 6, mid(r)) for r in [*rows, find("Total")]]
            name, roll = (find("Name")[2] + 10, find("Name")[3]), (find("number")[2] + 12, find("number")[3])
            size = 21
        elif kind == "B":
            item = find("Item")
            heads = [find(str(n), lambda w: abs(mid(w) - mid(item)) < 3) for n in range(1, 5)] + [find("Sum", lambda w: abs(mid(w) - mid(item)) < 3)]
            row = mid(find("Scored"))
            cells = [((h[0] + h[2]) / 2 - (10 if n == 4 else 9), row) for n, h in enumerate(heads)]
            name, roll = (find("Candidate")[2] + 10, find("Candidate")[3]), (find("number")[2] + 12, find("number")[3])
            size = 16
        else:
            awarded = find("Awarded", lambda w: find("Station")[1] - 3 < w[1] < find("Station")[1] + 3)
            rows = [find(letter, lambda w: abs(w[0] - find("Station")[0]) < 3) for letter in "KLMNPR"]
            box = find("all")
            cells = [(awarded[0] + 8, mid(r)) for r in rows] + [(box[2] + 16, mid(box))]
            name, roll = (find("Student")[2] + 10, find("Student")[3]), (find("Register")[2] + 12, find("Register")[3])
            size = 15
        out.append({"name": name, "roll": roll, "cells": cells, "size": size})
    return out


def write_number(page, number, x, middle, digits, rng, ink, size_pt, used):
    size = rng.uniform(size_pt - 1.5, size_pt + 1.5) * p.PT
    for char in str(number):
        index, image = rng.choice(digits[int(char)])
        used.append(index)
        mask = image.resize((round(size), round(size)), Image.LANCZOS).filter(p.ImageFilter.GaussianBlur(0.8))
        mask = mask.point(lambda v: max(0, min(255, int((v - 70) * 2.1)))).rotate(rng.uniform(-6, 6), Image.BICUBIC)
        spot = (round(x * p.PT), round(middle * p.PT - size / 2 + rng.uniform(-3, 3)))
        page.paste(ink, (*spot, spot[0] + mask.width, spot[1] + mask.height), mask)
        x += size / p.PT * rng.uniform(0.56 if size_pt < 18 else 0.60, 0.66 if size_pt < 18 else 0.70)


def unused_digits(folder: Path):
    images = gzip.open(folder / "t10k-images-idx3-ubyte.gz").read()
    labels = gzip.open(folder / "t10k-labels-idx1-ubyte.gz").read()
    assert int.from_bytes(images[4:8], "big") == 10000 and len(images) == 16 + 10000 * 784 and len(labels) == 10008
    used = set(json.loads((MAIN / "handwriting" / "photos_source.json").read_text(encoding="utf-8"))["indexes"])
    digits = defaultdict(list)
    for i in range(10000):
        if i not in used:
            digits[labels[8 + i]].append((i, Image.frombytes("L", (28, 28), images[16 + i * 784:16 + (i + 1) * 784])))
    return digits, used


def truth_for(s, image):
    name, total, right, kind = f"hand-{s['id']}", str(s["written_total"]), s["true_sum"], s["layout"]
    n = len(s["marks"])
    college = {"A": "Greenfield College", "B": "Lakeview College", "C": "Riverside Polytechnic"}[kind]
    title = {"A": "Answer booklet: marks summary", "B": "Internal assessment record", "C": "Practical examination slip"}[kind]
    values = [("issuer", "College", college, "text", ["institution", "issued by", "school", "polytechnic"]),
              ("title", "Title", title, "text", ["document title", "document type", "heading"])]
    if kind == "A":
        values += [("name", "Name", s["name"], "name", ["student name", "candidate name"]),
                   ("roll_number", "Roll number", str(s["roll_number"]), "id", ["roll no", "roll"])]
    elif kind == "B":
        values += [("name", "Candidate", s["name"], "name", ["name", "student name", "candidate name", "student"]),
                   ("roll_number", "Seat number", str(s["roll_number"]), "id", ["roll number", "seat no", "roll no", "candidate number"])]
    else:
        values += [("name", "Student", s["name"], "name", ["name", "student name", "candidate name"]),
                   ("roll_number", "Register", str(s["roll_number"]), "id", ["register number", "roll number", "registration number", "register no", "roll no"])]
    page = [college, title, f"{values[2][1]} {s['name']}", f"{values[3][1]} {s['roll_number']}"]
    for i, (mark, limit) in enumerate(zip(s["marks"], s["maximum"]), 1):
        if kind == "A":
            values += [(f"max{i}", f"Question {i}, Maximum", str(limit), "number", [f"{i} maximum", f"q{i} max marks"]),
                       (f"part{i}", f"Question {i}, Marks", str(mark), "number", [f"question {i}", f"q{i} marks"])]
        elif kind == "B":
            values += [(f"max{i}", f"Item {i}, Out of", str(limit), "number", [f"{i} maximum", f"item {i} maximum", f"out of {i}", f"{i} out of", f"question {i} maximum"]),
                       (f"part{i}", f"Item {i}, Scored", str(mark), "number", [f"item {i}", f"{i} scored", f"scored {i}", f"item {i} marks", f"question {i} marks", f"question {i}", f"{i}"])]
        else:
            letter = "KLMNPR"[i - 1]
            values += [(f"max{i}", f"Station {letter}, Limit", str(limit), "number", [f"{letter} maximum", f"station {letter} maximum", f"{letter} limit", f"{letter} out of"]),
                       (f"part{i}", f"Station {letter}, Awarded", str(mark), "number", [f"{letter} awarded", f"station {letter}", f"{letter} marks", f"station {letter} marks", letter])]
    if kind == "A":
        values += [("total_max", "Total, Maximum", "100", "number", ["maximum total marks", "maximum marks", "total maximum marks"]),
                   ("total", "Total", total, "number", ["total marks", "total marks obtained"])]
        page += ["Question Maximum Marks", *(f"{i} {m} {mk}" for i, (mk, m) in enumerate(zip(s["marks"], s["maximum"]), 1)), f"Total 100 {total}"]
    elif kind == "B":
        values += [("total_max", "Sum, Out of", "100", "number", ["maximum total marks", "maximum marks", "total maximum", "out of sum", "sum maximum", "total out of"]),
                   ("total", "Sum, Scored", total, "number", ["sum", "total", "total marks", "scored sum", "sum scored", "grand total", "total scored"])]
        page += ["Item " + " ".join(str(i) for i in range(1, n + 1)) + " Sum", "Out of " + " ".join(str(m) for m in s["maximum"]) + " 100",
                 "Scored " + " ".join(str(m) for m in s["marks"]) + f" {total}", "Sum is out of one hundred."]
    else:
        values += [("total_max", "out of", "100", "number", ["maximum total marks", "maximum marks", "total maximum", "maximum", "awarded in all out of"]),
                   ("total", "Awarded in all", total, "number", ["total", "total marks", "total awarded", "awarded", "grand total", "in all"])]
        page += [f"Awarded in all {total} out of 100", "Station Awarded Limit",
                 *(f"{'KLMNPR'[i]} {mk} {m}" for i, (mk, m) in enumerate(zip(s["marks"], s["maximum"])))]
    values.append(("sheet", "Sheet", s["id"], "id", ["sheet number", "sheet id"]))
    page.append(f"Sheet {s['id']}")
    typed = {"roll_number": str(s["roll_number"]), "name": s["name"], "marks": str(s["typed_total"]), "out_of": "100"}
    problems = []
    if s["written_total"] != right:
        problems.append({"type": "total_wrong", "values": [*(f"part{i}" for i in range(1, n + 1)), "total"], "where": "page", "matching_check": "sum",
                         "expected": f"The marks add up to {right}, not {total}.", "really": str(right), "wrong_value": "total"})
    if typed["marks"] != total:
        problems.append({"type": "typed_mark_differs", "values": ["total"], "where": "typed_file", "matching_check": "typed file",
                         "expected": f"The paper says {total}, the typed file {typed['marks']}.", "really": total})
    return {"id": name, "split": "handwriting", "type": "mark_sheet", "layout": f"handwriting layout {kind}", "new_layout": kind != "A", "language": "english",
            "file": f"images/{name}.png", "pixels": pixel_hash(image), "condition": {"name": "photo-like page", "settings": {}},
            "handwriting": "real handwritten digits on made-up sheets", "instruction_to_ai": None,
            "values": [dict(zip(("id", "label", "text", "kind", "names"), v)) for v in values], "links": [], "problems": problems,
            "typed_file": {"file": "typed/all.csv", "row": typed}, "page_text": page}


def main(mnist: str) -> None:
    digits, old = unused_digits(Path(mnist))
    sheets = make_sheets()
    rng = random.Random(SEED + ":photos")
    used: list[int] = []
    html = "".join(f"<div class=p><div class=g>{''.join(card(s) for s in sheets[i:i + 4])}</div></div>" for i in range(0, 60, 4))
    forms = []
    with tempfile.TemporaryDirectory(dir=Path.home() / ".cache" / "kasauti_fresh" / "tester") as tmp:
        page = Path(tmp) / "page.html"
        page.write_text(f"<!DOCTYPE html><meta charset=utf-8><style>{CSS}</style>{html}", encoding="utf-8")
        pdf = HERE / "hand" / "blank_sheets.pdf"
        subprocess.run(["google-chrome", "--headless=new", "--disable-gpu", f"--user-data-dir={tmp}/chrome", "--no-pdf-header-footer",
                        f"--print-to-pdf={pdf}", page.as_uri()], check=True, capture_output=True, timeout=90)
        boxes = subprocess.run(["pdftotext", "-bbox", str(pdf), "-"], check=True, capture_output=True, text=True).stdout
        bodies = p.re.findall(r'<page width="([\d.]+)" height="([\d.]+)">(.*?)</page>', boxes, p.re.S)
        subprocess.run(["pdftoppm", "-r", str(p.DPI), "-png", str(pdf), f"{tmp}/p"], check=True)
        for n, (path, (width, height, body)) in enumerate(zip(sorted(Path(tmp).glob("p*.png")), bodies, strict=True)):
            image = Image.open(path).convert("RGB")
            draw, ink = ImageDraw.Draw(image), rng.choice(p.INKS)
            font = ImageFont.truetype(rng.choice(p.FONTS), round(15 * p.PT))
            four = sheets[n * 4:n * 4 + 4]
            for sheet, spot in zip(four, places(p.WORD.findall(body), float(width), float(height), four), strict=True):
                draw.text((spot["name"][0] * p.PT, spot["name"][1] * p.PT), sheet["name"], font=font, fill=ink, anchor="ls")
                write_number(image, sheet["roll_number"], spot["roll"][0], spot["roll"][1] - 8, digits, rng, ink, 19, used)
                for value, (x, y) in zip([*sheet["marks"], sheet["written_total"]], spot["cells"], strict=True):
                    write_number(image, value, x, y, digits, rng, ink, spot["size"], used)
            photo = p.photograph(image, rng)
            packed = io.BytesIO()
            photo.save(packed, "JPEG", quality=rng.randint(70, 88))
            photo = ImageOps.exif_transpose(Image.open(packed)).convert("RGB")
            for place, quad in enumerate(find_forms(photo)):
                cut = cut_out(photo, quad)
                forms.append((cut, truth_for(four[place], cut)))
    assert not set(used) & old, "a digit of the first set was used again"
    truths = [t for _, t in forms]
    if wrong := [w for t in truths for w in consistency.wrong_with(t)]:
        raise SystemExit("\n".join(["STOP:", *wrong]))
    for name in ("images", "typed"):
        (DATA / name).mkdir(parents=True, exist_ok=True)
        for f in (DATA / name).iterdir():
            f.unlink()
    with (DATA / "typed" / "all.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, ("roll_number", "name", "marks", "out_of"), lineterminator="\n")
        writer.writeheader()
        writer.writerows(sorted((t["typed_file"]["row"] for t in truths), key=lambda r: r["roll_number"]))
    for image, truth in forms:
        image.save(DATA / truth["file"], optimize=True)
    (DATA / "truth.json").write_text(json.dumps({"made_by": "version2/new_final/hand/make_hand.py", "seed": SEED,
                                                 "note": "Real handwritten digits on made-up sheets.", "documents": truths}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (HERE / "hand" / "digits_used.json").write_text(json.dumps({"digits": "MNIST test set (t10k files)", "indexes": used}), encoding="utf-8")
    contact([(i, t, None) for i, t in forms], HERE / "contact_sheets", 5, 2, "hand")
    print(len(truths), "forms,", len(used), "digits,", len(set(used)), "different,", sum(any(q["type"] == "total_wrong" for q in t["problems"]) for t in truths),
          "wrong totals,", sum(any(q["type"] == "typed_mark_differs" for q in t["problems"]) for t in truths), "typing mistakes")


if __name__ == "__main__":
    main(sys.argv[1])
