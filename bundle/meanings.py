"""Which details can be compared across documents, and which labels mean them. A small fixed table: nothing is guessed.

A label is looked up in full, then without remarks such as "(DD/MM/YYYY)" or "of the candidate". If it is only in "maybe", or
only holds the key word of a detail, or two documents use wordings of different groups ("Roll number" and "Seat number"), it is
not certain that both mean the same. Such a difference is shown, but never called a problem.

A plain "Address" is only a "maybe": on most certificates and mark sheets it is the address of the school, not of the person."""
import re
from dataclasses import dataclass

from kasauti.models import Field
from kasauti.tools import is_maximum, words

PERSON = r"(?:student|candidate|applicant|pupil|examinee|holder|certificate holder|learner)"
NO = r"(?:no|number|num)"
DATED = r"(?: (?:date|on|in))?"
OF = r"(?:name of (?:the )?)?"


@dataclass(frozen=True)
class Meaning:
    key: str
    label: str
    kind: str
    sure: tuple[str, ...]      # groups of wordings; inside one group the meaning is certainly the same
    maybe: str | None = None
    word: str | None = None    # a label that holds this may mean it too, so it is never left out without a word
    # When may it rightly differ between two documents of one person?
    # "no": never. "course": in another course or examination. "always": such a difference proves nothing.
    varies: str = "no"
    unique: bool = False       # a number that belongs to one person


MEANINGS = (
    Meaning("name", "Name", "name",
            (rf"(?:full )?name(?: (?:of (?:the )?)?{PERSON})?|{PERSON}(?: s)?(?: full)?(?: name)?|awarded to|नाम|(?:छात्र|विद्यार्थी) का नाम",),
            rf"to|dear|addressed to|recipient|entered in register as|account holder|employee(?: name)?|(?:customer|consumer|member)(?: s)?(?: name)?|name in the greeting"
            rf"|signed {PERSON}|signature(?: of (?:the )?{PERSON})?|certified that|this is to certify that|certify that",
            rf"^(?:full )?name\b(?! of)|\b{PERSON}(?: s)? (?:full )?name\b"),
    Meaning("birth_date", "Date of birth", "date", (r"(?:date of birth|birth ?date|dob|d o b|born(?: on)?)|जन्म ?तिथि|जन्म की तारीख",), r"birth|birthday",
            r"\b(?:birth|dob|born)\b"),
    Meaning("father", "Father's name", "name", (rf"{OF}father(?: s)?(?: full)?(?: name)?|पिता का नाम",),
            r"parent(?: s)?(?: name)?|s o|d o|(?:son|daughter) of", r"\bfather\b"),
    Meaning("mother", "Mother's name", "name", (rf"{OF}mother(?: s)?(?: full)?(?: name)?|माता का नाम",), None, r"\bmother\b"),
    Meaning("guardian", "Guardian's name", "name", (rf"{OF}guardian(?: s)?(?: name)?",), None, r"\bguardian\b"),
    Meaning("registration", "Registration number", "id", (rf"(?:university )?(?:registration|regn|reg) {NO}", rf"enrol?lment {NO}"),
            r"registration|enrol?lment|reg|regn", r"\b(?:registration|regn|enrol?lment)\b", "course", True),
    Meaning("admission", "Admission number", "id", (rf"admission {NO}",), None, rf"\badmission {NO}\b", "course", True),
    Meaning("application", "Application number", "id", (rf"application (?:form )?{NO}",), None, rf"\bapplication (?:form )?{NO}\b", "always", True),
    Meaning("roll", "Roll number", "id", (rf"(?:exam(?:ination)? )?roll(?: {NO})?|अनुक्रमांक|रोल नंबर", rf"seat {NO}", rf"(?:admit card|hall ticket) {NO}",
                                       rf"candidate (?:{NO}|id)"), None, rf"\broll\b|\b(?:seat|admit card|hall ticket) {NO}\b", "course", True),
    Meaning("certificate", "Certificate number", "id", (rf"(?:degree )?certificate (?:serial )?{NO}",),
            r"serial(?: (?:no|number))?|register entry|certificate", rf"\bcertificate (?:serial )?{NO}\b", "always"),
    Meaning("course", "Course", "text", (rf"{OF}(?:course|programme|program|degree)(?: (?:name|completed|of study))?|पाठ्यक्रम",),
            r"qualification", r"\b(?:course|programme|degree) (?:name|title|applied)\b", "course"),  # "Class" is a year at school, not a course
    Meaning("institution", "Institution", "text", (rf"{OF}(?:institution|institute|college|school|university)(?: name)?|विद्यालय|विश्वविद्यालय",),
            r"issued by|board|organisation|organization|issuer", r"\bname of (?:the )?(?:last )?(?:institution|institute|college|school|university)\b(?! s\b)", "course"),
    Meaning("address", "Address", "text", (r"permanent address", r"(?:present|current|correspondence|postal|mailing) address",
                                           rf"(?:residential|home) address|address of (?:the )?{PERSON}|{PERSON}(?: s)? address"), r"address|पता",
            r"\baddress\b", "always"),
    Meaning("total", "Total marks", "number", (r"(?:grand )?total marks(?: (?:obtained|awarded|scored|secured|given))?|aggregate marks",),
            r"marks (?:obtained|awarded|scored|secured)|aggregate", r"\btotal\b.*\bmarks\b", "course"),
    Meaning("total_amount", "Total amount", "number", (r"(?:grand )?total (?:amount|fees?|bill|payable|due)|(?:total )?amount (?:payable|due)|net payable",),
            None, None, "always"),
    Meaning("amount_paid", "Amount paid", "number", (r"(?:total )?(?:amount|fees?) (?:paid|received)",), None, None, "always"),
    Meaning("net_pay", "Net pay", "number", (r"net (?:pay|salary)|take home(?: pay)?",), None, None, "always"),
    Meaning("completion", "Completion date", "date",
            (rf"(?:completion|graduation)(?: date)?|date of (?:completion|graduation)|(?:completed|graduated|finished){DATED}",),
            r"(?:year|date) of passing|passing (?:year|date)|passed(?: on| in)?", r"\b(?:completion|graduation|passing)\b", "course"),
    Meaning("start", "Course start", "date", (r"course (?:start(?:ed)?|began)(?: (?:date|on))?|date course (?:started|began)",
                                              r"(?:admission date|date of admission|admitted on)"), r"joined(?: on)?|date of joining",
            r"\b(?:admission date|date of (?:admission|joining))\b", "course"),
)
ORDER = {m.key: n for n, m in enumerate(MEANINGS)}
BY_KEY = {m.key: m for m in MEANINGS}
OTHER = re.compile(r"\b(?:occupation|profession|phone|mobile|e ?mail|income|qualification|age|place|tongue|fees?|signed|signature|principal|teacher|registrar|card|bank"
                   r"|account|subject|maximum|percentage|status)\b")  # another detail that only holds the same key word
BARE_TOTAL = re.compile(r"(?:grand )?total|aggregate|sum")
MARKS = re.compile(r"mark|result|grade|score|report card|answer", re.I)
MONEY = re.compile(r"bill|invoice|receipt|slip|payment|salary|challan|voucher", re.I)
REMARK = re.compile(r"\([^)]*\)|\[[^\]]*\]")
TAIL = re.compile(rf" (?:of (?:the |a )?{PERSON}|in (?:block |capital )?(?:letters|capitals|words|figures)|as (?:in|per|on) .*|(?:dd|mm|yyyy|yy)(?: (?:dd|mm|yyyy|yy))*)$")


def meaning_of(label: str, document: str = "", value: str = "") -> tuple[Meaning, int | None] | None:
    """The meaning of a printed label and its group of wordings. None as the group: it is not certain. None: not compared.
    document: the type of the document. A bare "Total" means marks on a mark sheet and money on a bill."""
    if is_maximum(Field("", label, None)):
        return None
    full, short = " ".join(words(label)), " ".join(words(REMARK.sub(" ", label)))
    while (cut := TAIL.sub("", short)) != short:
        short = cut
    for says in dict.fromkeys((full, short)):
        if BARE_TOTAL.fullmatch(says):
            money = re.search(r"₹|\b(?:rs|inr|rupees)\b", value, re.I) or MONEY.search(document) and not MARKS.search(document)
            return (BY_KEY["total_amount"], 0) if money else (BY_KEY["total"], 0 if MARKS.search(document) else None)
        for meaning in MEANINGS:
            for group, pattern in enumerate(meaning.sure):
                if says and re.fullmatch(pattern, says):
                    return meaning, group
    for says in (full, short):
        for meaning in MEANINGS:
            if says and meaning.maybe and re.fullmatch(meaning.maybe, says):
                return meaning, None
    if not OTHER.search(full):
        for meaning in sorted(MEANINGS, key=lambda m: m.key == "name"):  # "Father's name" before "Name"
            if meaning.word and re.search(meaning.word, full):
                return meaning, None
    return None
