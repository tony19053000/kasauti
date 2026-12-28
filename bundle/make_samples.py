"""Draws the sample sets and writes their prepared answers. Everything on the pages is made up.

    .venv/bin/python -m bundle.make_samples

One description gives both the page and the answers, so they always fit together. The answers are a stand-in for Patram until
it has really read these pages. The pictures are saved in bundle/samples/: do not draw them again without need, because
saved replies of Patram belong to these exact pictures."""
import hashlib
import io
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .samples import ANSWERS, IMAGES

FONTS = [Path("/usr/share/fonts/truetype") / p for p in ("msttcorefonts/georgia", "liberation/LiberationSerif-Regular")]
PAPER, INK, GREY, LINE = "#fffef9", "#1c1c1c", "#666666", "#7a5c1e"
NOTE = "Fictional document created for software testing"

PERSON = {"name": "Kiran Deshpande", "father": "Suresh Deshpande", "mother": "Lata Deshpande", "birth": "14 March 2003",
          "registration": "NC-2021-04586", "course": "Bachelor of Commerce", "institution": "Northfield College"}
MARKS = (("Accounting", 71), ("Economics", 64), ("Statistics", 78), ("Business Law", 69))


class Page:
    def __init__(self, type_: str, summary: str):
        self.image = Image.new("RGB", (1000, 1000), PAPER)
        self.draw = ImageDraw.Draw(self.image)
        self.type, self.summary, self.fields, self.relations = type_, summary, [], []

    def text(self, x, y, text, size=25, bold=False, middle=False, fill=INK) -> tuple:
        """Draws it and gives its box as fractions of the page."""
        font = _font(size, bold)
        if middle:
            x -= self.draw.textlength(text, font=font) / 2
        self.draw.text((x, y), text, font=font, fill=fill)
        left, top, right, bottom = self.draw.textbbox((x, y), text, font=font)
        return tuple(round(v / 1000, 4) for v in (left - 3, top - 4, right + 3, bottom + 4))

    def value(self, key, label, value, kind, box, quote=None):
        self.fields.append({"key": key, "label": label, "value": value, "kind": kind, "quote": quote or f"{label}: {value}", "box": box})

    def line(self, y, key, label, value, kind, x=110, bold=True, column=None):
        """One line "Label: value"."""
        self.text(x, y, f"{label}:")
        self.value(key, label, value, kind, self.text(column or x + self.draw.textlength(f"{label}: ", font=_font(25, False)), y, value, bold=bold))

    def save(self, name: str, note_at: int = 930) -> tuple[str, dict]:
        self.text(500, note_at, NOTE, 17, middle=True, fill=GREY)
        data = io.BytesIO()
        self.image.save(data, "PNG", optimize=True)
        (IMAGES / name).write_bytes(data.getvalue())
        return hashlib.sha256(data.getvalue()).hexdigest(), {"file": name, "type": self.type, "summary": self.summary, "fields": self.fields,
                                                           "relations": self.relations}


def _font(size: int, bold: bool) -> ImageFont.FreeTypeFont:
    for path in FONTS:
        file = Path(f"{path}b.ttf" if bold else f"{path}.ttf") if path.name == "georgia" else Path(str(path).replace("Regular", "Bold") + ".ttf" if bold else f"{path}.ttf")
        if file.is_file():
            return ImageFont.truetype(str(file), size)
    raise SystemExit("STOP: neither Georgia nor Liberation Serif is installed.")


def certificate() -> Page:
    p, who = Page("Degree certificate", "Northfield College certifies that Kiran Deshpande completed a Bachelor of Commerce."), PERSON
    for inset in (60, 66):
        p.draw.rectangle((inset, inset, 1000 - inset, 1000 - inset), outline=LINE, width=2)
    p.value("institution", "College", who["institution"], "text", p.text(500, 115, who["institution"], 42, True, True), who["institution"])
    p.text(500, 195, "DEGREE CERTIFICATE", 26, middle=True)
    p.text(500, 265, "This is to certify that the student named below has completed the degree.", 21, middle=True)
    y = 340
    for key, label, value, kind in (("name", "Name of student", who["name"], "name"), ("birth_date", "Date of birth", who["birth"], "date"),
                                    ("father", "Father's name", who["father"], "name"), ("registration", "Registration no", who["registration"], "id"),
                                    ("course", "Degree", who["course"], "text"), ("completed", "Completed on", "30 June 2024", "date"),
                                    ("certificate_number", "Certificate no", "NC-77120", "id"), ("issued", "Issued on", "12 August 2024", "date")):
        p.line(y, key, label, value, kind, x=170, column=460)
        y += 58
    p.text(700, 855, "Registrar")
    p.relations.append({"type": "age", "keys": ["birth_date", "completed"]})
    return p


def mark_sheet() -> Page:
    p, who = Page("Mark sheet", "Marks of Kiran Deshpande in the final examination."), PERSON
    p.value("institution", "College", who["institution"], "text", p.text(500, 60, who["institution"], 38, True, True), who["institution"])
    p.text(500, 125, "STATEMENT OF MARKS: FINAL EXAMINATION", 24, middle=True)
    y = 190
    for key, label, value, kind in (("name", "Name", who["name"], "name"), ("registration", "Registration no", who["registration"], "id"),
                                    ("birth_date", "Date of birth", who["birth"], "date"), ("father", "Father's name", who["father"], "name"),
                                    ("course", "Course", who["course"], "text")):
        p.line(y, key, label, value, kind, column=370)
        y += 46
    y += 20
    rows = [("Subject", "Maximum", "Marks"), *((s, "100", str(m)) for s, m in MARKS), ("Total", "400", str(sum(m for _, m in MARKS)))]
    for n, (subject, top, mark) in enumerate(rows):
        bold = n in (0, len(rows) - 1)
        p.draw.rectangle((110, y, 890, y + 62), outline=INK, width=2)
        for x in (430, 660):
            p.draw.line((x, y, x, y + 62), fill=INK, width=2)
        p.text(130, y + 15, subject, bold=bold)
        boxes = p.text(450, y + 15, top, bold=bold), p.text(680, y + 15, mark, bold=bold)
        if n:
            key = "total_marks" if subject == "Total" else subject.lower().replace(" ", "_")
            name = "Total marks" if subject == "Total" else f"{subject} marks"
            p.value(key, name, mark, "number", boxes[1], f"{subject} {top} {mark}")
            p.value(f"max_{key}", f"{subject} maximum", top, "number", boxes[0], f"{subject} {top} {mark}")
        y += 62
    keys = [s.lower().replace(" ", "_") for s, _ in MARKS]
    p.relations += [{"type": "sum", "keys": [*keys, "total_marks"]}, {"type": "sum", "keys": [f"max_{k}" for k in keys] + ["max_total_marks"]}]
    p.relations += [{"type": "max", "keys": [k, f"max_{k}"]} for k in (*keys, "total_marks")]
    p.text(700, 870, "Controller")
    return p


def form(birth: str, father: str) -> Page:
    p, who = Page("Application form", "Kiran Deshpande applies for a place in a Master of Commerce."), PERSON
    p.text(500, 70, "Riverbank University", 38, True, True)
    p.text(500, 135, "APPLICATION FORM: MASTER OF COMMERCE", 24, middle=True)
    y = 220
    for key, label, value, kind in (("name", "Name of applicant", who["name"], "name"), ("birth_date", "Date of birth", birth, "date"),
                                    ("father", "Father's name", father, "name"), ("mother", "Mother's name", who["mother"], "name"),
                                    ("address", "Permanent address", "18 Garden Road, Devpura", "text"),
                                    ("degree", "Degree completed", who["course"], "text"), ("college", "Name of college", who["institution"], "text"),
                                    ("registration", "Registration no", who["registration"], "id"),
                                    ("total_marks", "Total marks obtained", str(sum(m for _, m in MARKS)), "number"),
                                    ("signed_on", "Signed on", "2 September 2024", "date")):
        p.draw.line((400, y + 38, 890, y + 38), fill=GREY, width=1)
        p.line(y, key, label, value, kind, column=410, bold=False)
        y += 64
    return p


def main() -> None:
    IMAGES.mkdir(exist_ok=True)
    pages = dict((
        certificate().save("certificate.png", 900), mark_sheet().save("mark_sheet.png"),
        form("14 March 2002", "Suresh Deshponde").save("form_with_mistakes.png"),
        form(PERSON["birth"], PERSON["father"]).save("form_correct.png")))
    ANSWERS.parent.mkdir(exist_ok=True)
    ANSWERS.write_text(json.dumps({"note": "STAND-IN ANSWERS, PREPARED BY HAND. None of this came from Patram. Never report it as a result.",
                                   "pages": pages}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"Drew {len(pages)} pages in {IMAGES} and wrote {ANSWERS.name}.")


if __name__ == "__main__":
    main()
