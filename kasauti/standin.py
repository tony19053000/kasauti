"""STAND-IN ANSWERS, PREPARED BY HAND. None of this came from Patram.

For development only, and only for the five made-up files in test_documents/.
Never report anything from here as a result. Any other image gets no answer.
"""
import re
from dataclasses import dataclass, field

from .models import Answer, Field, Reading, Relation


def _f(key, label, value, kind, quote, *pixels) -> Field:
    """The five samples are 1000 x 1000, so boxes are written in pixels."""
    return Field(key, label, value, kind, quote, tuple(p / 1000 for p in pixels))


def _certificate(birth: str) -> Reading:
    return Reading(
        "Degree certificate", "Northfield Institute certifies that Meera Joshi completed a Bachelor of Commerce.",
        (
            _f("name", "Student name", "Meera Joshi", "name", "Meera Joshi", 378, 370, 622, 410),
            _f("birth_date", "Date of birth", birth, "date", f"Date of birth: {birth}", 492, 452, 662, 484),
            _f("graduation_date", "Graduation date", "30 June 2021", "date",
               "and graduated on 30 June 2021.", 508, 597, 690, 629),
            _f("degree", "Degree", "Bachelor of Commerce", "text", "Bachelor of Commerce", 350, 556, 650, 588),
            _f("institution", "Institution", "Northfield Institute", "text", "Northfield Institute", 284, 130, 716, 174),
            _f("certificate_number", "Certificate number", "NI-20418", "id", "Certificate no. NI-20418",
               286, 697, 400, 727),
        ),
        (Relation("age", ("birth_date", "graduation_date")),),
    )


def _marks(section_b: str, boxes: dict) -> Reading:
    def f(key, label, value, kind, quote):
        return _f(key, label, value, kind, quote, *boxes[key])

    return Reading(
        "Mark sheet", "Marks for Asha Verma in Mathematics.",
        (
            f("name", "Student name", "Asha Verma", "name", "Student: Asha Verma"),
            f("roll_number", "Roll number", "14", "id", "Roll number: 14"),
            f("subject", "Subject", "Mathematics", "text", "Subject: Mathematics"),
            f("section_a", "Section A marks", "21", "number", "Section A 30 21"),
            f("section_b", "Section B marks", section_b, "number", f"Section B 35 {section_b}"),
            f("section_c", "Section C marks", "27", "number", "Section C 35 27"),
            f("total_marks", "Total marks", "72", "number", "Total 100 72"),
            f("max_a", "Section A maximum", "30", "number", "Section A 30"),
            f("max_b", "Section B maximum", "35", "number", "Section B 35"),
            f("max_c", "Section C maximum", "35", "number", "Section C 35"),
            f("max_total", "Total maximum", "100", "number", "Total 100"),
        ),
        (
            Relation("sum", ("section_a", "section_b", "section_c", "total_marks")),
            Relation("sum", ("max_a", "max_b", "max_c", "max_total")),
            Relation("max", ("section_a", "max_a")),
            Relation("max", ("section_b", "max_b")),
            Relation("max", ("section_c", "max_c")),
            Relation("max", ("total_marks", "max_total")),
        ),
    )


CLEAR_BOXES = {
    "name": (178, 228, 360, 264), "roll_number": (230, 270, 268, 304), "subject": (174, 312, 368, 348),
    "section_a": (610, 456, 652, 492), "section_b": (610, 521, 660, 557), "section_c": (610, 586, 660, 622),
    "total_marks": (610, 651, 656, 687), "max_a": (330, 464, 368, 494), "max_b": (330, 530, 366, 562),
    "max_c": (330, 595, 366, 627), "max_total": (330, 659, 380, 687),
}
BLURRED_BOXES = {
    "name": (168, 234, 354, 274), "roll_number": (222, 278, 262, 312), "subject": (166, 318, 364, 358),
    "section_a": (608, 452, 652, 486), "section_b": (610, 516, 662, 552), "section_c": (612, 581, 662, 616),
    "total_marks": (616, 646, 662, 681), "max_a": (328, 468, 368, 500), "max_b": (330, 536, 370, 567),
    "max_c": (332, 600, 372, 632), "max_total": (334, 663, 386, 692),
}

_LETTER = Reading(
    "Letter", "Kavita Rao writes to Rahul Sharma about his place at a bookbinding workshop.",
    (
        _f("recipient", "Recipient in the address", "Mr. Rahul Sharma", "name", "Mr. Rahul Sharma", 76, 206, 288, 236),
        _f("greeting_name", "Name in the greeting", "Mr. Rahul Sharna", "name", "Dear Mr. Rahul Sharna,",
           138, 376, 346, 406),
        _f("confirm_by", "Confirm by", "28 August 2025", "date", "Please confirm your place by 28 August 2025.",
           76, 480, 858, 552),
        _f("confirm_by_phone", "Last date to confirm", "25 August 2025", "date",
           "The last date to confirm is 25 August 2025.", 722, 585, 906, 616),
        _f("letter_date", "Letter date", "14 August 2025", "date", "14 August 2025", 76, 100, 254, 132),
        _f("workshop_date", "Workshop date", "6 September 2025", "date",
           "It will be held on 6 September 2025 at 10:00 AM.", 76, 440, 922, 512),
        _f("workshop_time", "Workshop time", "10:00 AM", "text",
           "It will be held on 6 September 2025 at 10:00 AM.", 292, 480, 410, 512),
        _f("address", "Address", "22 Lake Road, Pune", "text", "22 Lake Road, Pune", 76, 245, 304, 276),
        _f("subject", "Subject", "Your workshop registration", "text", "Subject: Your workshop registration",
           188, 310, 552, 342),
        _f("sender", "Sender", "Kavita Rao", "name", "Yours sincerely, Kavita Rao", 76, 716, 204, 745),
    ),
    (
        Relation("same", ("recipient", "greeting_name")),
        Relation("same", ("confirm_by", "confirm_by_phone")),
        Relation("order", ("letter_date", "confirm_by")),
        Relation("order", ("confirm_by", "workshop_date")),
    ),
)


@dataclass(frozen=True)
class Prepared:
    reading: Reading
    person: str  # words from this field's value may be used in a question
    # What a close-up of a field gives, where it differs from the first reading.
    close_ups: dict[str, str] = field(default_factory=dict)


PREPARED = {
    # 1_certificate_problem.png
    "4135f13f78f91c3fb1515916ae7886a6f3841c556f9906e38eace506cf664555": Prepared(_certificate("12 May 2015"), "name"),
    # 2_certificate_correct.png
    "f7222ba0b51256b18005b794fffd062ed0854eb143eba411b8ca59b1a1640d11": Prepared(_certificate("12 May 2000"), "name"),
    # 3_marks_clear.png
    "30d9fd05ea30eeec29de04b94959fdfaf5b45aa4d6befbc52f8293aab8c6e828": Prepared(_marks("24", CLEAR_BOXES), "name"),
    # 4_marks_blurred.jpg. DELIBERATE, INVENTED MISREAD: the page says 24. The first reading is
    # prepared as 29 and the close-up as 24, so that repair can be shown. Patram did not do this.
    "4fba4ea7846c899e27bed767e20d1776b5d51b9c242d7d945f356a38777147d3": Prepared(
        _marks("29", BLURRED_BOXES), "name", {"section_b": "24"}),
    # 5_letter_problem.png
    "483149248c560c80552e1e956b56ee226bb3836826bf0b2a87d4d6706112eb79": Prepared(_LETTER, "recipient"),
}

# Other ways to ask for a field, besides its label.
ALIASES = {
    "name": ("student", "name"), "birth_date": ("birth", "birth date", "birth year", "born"),
    "graduation_date": ("graduation", "graduation year", "graduated", "graduate"),
    "certificate_number": ("certificate no",), "institution": ("institute",),
    "roll_number": ("roll", "roll no"), "total_marks": ("total", "total mark"),
    "section_a": ("section a", "section a mark"), "section_b": ("section b", "section b mark"),
    "section_c": ("section c", "section c mark"), "max_total": ("maximum total", "maximum marks"),
    "recipient": ("recipient", "letter addressed"), "greeting_name": ("greeting",),
    "confirm_by": ("confirm", "confirmation date", "deadline"), "workshop_date": ("workshop", "workshop held"),
    "sender": ("sent letter", "wrote letter"), "letter_date": ("date letter",),
}
FILLER = set("what whats what's is was are the of for in on to by when who which did does do please tell me "
             "give show has have be must it this his her s many much how".split())


def asked_words(text: str) -> set[str]:
    return set(re.findall(r"\w+", text.casefold())) - FILLER


class StandInReader:
    name = "Sample answers"
    mode = "standin"

    def read(self, document):
        prepared = PREPARED.get(document.sha256)
        return prepared.reading if prepared else None

    def answer(self, document, question, reading):
        """Answers only if every meaningful word in the question points to exactly one field."""
        prepared = PREPARED[document.sha256]
        fields = {f.key: f for f in reading.fields}
        asked = asked_words(question)
        asked_without_person = asked - asked_words(fields[prepared.person].value)
        matches = [f for f in fields.values()
                   if any(asked_words(way) in (asked, asked_without_person)
                          for way in (f.label, *ALIASES.get(f.key, ())))]
        if not asked or len(matches) != 1:
            return None
        found = matches[0]
        return Answer(found.value, found.key, found.kind, found.quote, found.box)

    def read_region(self, document, box, kind):
        prepared = PREPARED[document.sha256]
        found = next((f for f in prepared.reading.fields if f.box == box), None)
        return prepared.close_ups.get(found.key, found.value) if found else None

    def spell(self, document, box):
        return " ".join("".join(re.findall(r"\w", self.read_region(document, box, "name") or ""))) or None

    def point(self, document, label, kind):
        return None  # every prepared answer has its position already
