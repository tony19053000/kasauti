"""Make the handwriting kit: blank sheets, copy lists, the answer key and the typed results file.

    python3 handwriting/make_sheets.py      (needs google-chrome for the PDFs)
"""
import csv
import json
import random
import subprocess
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
WRITERS, PAGES, PER_PAGE, MAX = "ABCDE", 4, 4, (10, 10, 20, 20, 40)
FIRST = "Aarti Bhavesh Charu Dev Esha Farhan Gita Harish Isha Jatin Kiran Lata Manish Neha Omar Pooja Rohan Sana Tarun Usha".split()
LAST = "Bhatt Chopra Dalal Fernandes Gupta Iyer Joshi Khan Mehta Nair Patil Rao Sethi Thomas Yadav".split()
CSS = """@page{size:A4;margin:0}*{box-sizing:border-box}body{margin:0;font:12pt/1.3 Arial,"Liberation Sans",sans-serif;color:#000}
.p{width:210mm;height:297mm;padding:9mm;page-break-after:always;position:relative}
.g{display:grid;grid-template-columns:1fr 1fr;grid-template-rows:1fr 1fr;gap:7mm;height:268mm}
.c{border:1.2pt solid #000;padding:5mm}.c h2{font-size:13pt;margin:0;text-align:center}.c p{margin:0 0 2mm;text-align:center;font-size:9pt}
.l{display:flex;align-items:flex-end;height:11mm;font-size:11pt}.l i{flex:1;border-bottom:.8pt solid #000;margin-left:2mm;height:9mm}
table{width:100%;border-collapse:collapse}.c table{margin-top:4mm}td,th{border:.8pt solid #000;padding:1.5mm 2mm;text-align:left}
.c td{height:11.5mm}.c td:nth-child(3){width:26mm}.id{font-size:8pt;text-align:right;margin-top:3mm}.k td,.k th{font-size:12.5pt;padding:2.6mm 2mm}"""


def make():
    rng = random.Random(20261223)
    names = rng.sample([f"{a} {b}" for a in FIRST for b in LAST], len(WRITERS) * PAGES * PER_PAGE)
    rolls = rng.sample(range(101, 999), len(names))
    wrong_total = set(rng.sample(range(len(names)), 12))
    typo = set(rng.sample([i for i in range(len(names)) if i not in wrong_total], 20))
    out = []
    for i, (name, roll) in enumerate(zip(names, rolls)):
        writer, page, place = WRITERS[i // (PAGES * PER_PAGE)], i // PER_PAGE % PAGES + 1, i % PER_PAGE + 1
        marks = [rng.randint(m // 4, m) for m in MAX]
        total = written = sum(marks)
        if i in wrong_total:
            written = rng.choice([t for t in (total + 10, total - 10, total + 1, total - 1) if 0 <= t <= 100])
        typed = written
        if i in typo:
            swapped = int(str(written)[::-1])
            typed = swapped if swapped != written and written % 10 else rng.choice(
                [t for t in (written - 30, written - 20, written + 20, written + 10) if 0 <= t <= 100])
        out.append({"id": f"{writer}{page}-{place}", "writer": writer, "page": page, "place": place, "name": name,
                    "roll_number": roll, "marks": marks, "maximum": list(MAX), "written_total": written,
                    "true_sum": total, "typed_total": typed})
    return out


def pdf(name, pages):
    with tempfile.TemporaryDirectory() as tmp:
        page = Path(tmp) / "page.html"
        page.write_text(f"<!DOCTYPE html><meta charset=utf-8><style>{CSS}</style>" + "".join(pages), encoding="utf-8")
        subprocess.run(["google-chrome", "--headless=new", "--disable-gpu", f"--user-data-dir={tmp}/chrome",
                        "--no-pdf-header-footer", f"--print-to-pdf={HERE / name}", page.as_uri()],
                       check=True, capture_output=True, timeout=90)


def main():
    sheets = make()
    forms, lists = [], []
    for start in range(0, len(sheets), PER_PAGE):
        cards = "".join(
            f"<div class=c><h2>Greenfield College</h2><p>Answer booklet: marks summary</p>"
            f"<div class=l>Name<i></i></div><div class=l>Roll number<i></i></div>"
            f"<table><tr><th>Question<th>Maximum<th>Marks</tr>"
            + "".join(f"<tr><td>{q}<td>{m}<td></tr>" for q, m in enumerate(MAX, 1))
            + f"<tr><td><b>Total</b><td>100<td></tr></table><div class=id>Sheet {s['id']}</div></div>"
            for s in sheets[start:start + PER_PAGE])
        forms.append(f"<div class=p><div class=g>{cards}</div></div>")
    for w in WRITERS:
        rows = "".join(f"<tr><td>{s['id']}<td>{s['name']}<td>{s['roll_number']}" + "".join(f"<td>{m}" for m in s["marks"])
                       + f"<td><b>{s['written_total']}</b></tr>" for s in sheets if s["writer"] == w)
        lists.append(f"<div class=p><h2>Copy list for person {w}</h2><p>Copy each line onto the sheet with the same number, "
                     "in your normal handwriting. Copy the total exactly, <b>even if it looks wrong</b>. Everyone here is made up.</p>"
                     f"<table class=k><tr><th>Sheet<th>Name<th>Roll no.<th>Q1<th>Q2<th>Q3<th>Q4<th>Q5<th>Total</tr>{rows}</table></div>")
    pdf("1_blank_sheets.pdf", forms)
    pdf("2_copy_lists.pdf", lists)
    (HERE / "answer_key.json").write_text(json.dumps(sheets, indent=1), encoding="utf-8")
    with open(HERE / "typed_results.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["roll_number", "name", "marks"])
        w.writerows([s["roll_number"], s["name"], s["typed_total"]] for s in sorted(sheets, key=lambda s: s["roll_number"]))
    print(len(sheets), "summaries,", sum(s["written_total"] != s["true_sum"] for s in sheets), "wrong totals,",
          sum(s["typed_total"] != s["written_total"] for s in sheets), "typing mistakes")


if __name__ == "__main__":
    main()
