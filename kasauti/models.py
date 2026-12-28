"""Plain data shared by every part of the engine."""
import hashlib
import io
from dataclasses import dataclass, field

from PIL import Image, ImageOps

KINDS = ("text", "name", "number", "date", "id")

MAX_SIDE = 2048  # pixels. Patram makes every page smaller than this by itself, and huge photos only cost time and memory

Box = tuple[float, float, float, float]


@dataclass(frozen=True)
class Document:
    name: str
    sha256: str
    image: Image.Image

    @classmethod
    def from_bytes(cls, name: str, data: bytes) -> "Document":
        """Data must already have been checked by the caller (see app.load_image)."""
        image = Image.open(io.BytesIO(data))
        image.load()
        try:
            # A phone saves many photos lying down, with a note how to turn them. Browsers follow the note, so everything
            # here must do so too, before anything is measured, or the marked places would be wrong.
            image = ImageOps.exif_transpose(image)
        except Exception:  # a damaged note must not make the picture unusable
            pass
        image = image.convert("RGB")
        if max(image.size) > MAX_SIDE:
            scale = MAX_SIDE / max(image.size)
            image = image.resize(tuple(max(1, round(side * scale)) for side in image.size), Image.Resampling.LANCZOS)
        return cls(name, hashlib.sha256(data).hexdigest(), image)


def pixel_hash(image: Image.Image) -> str:
    """The same for the same picture, however the file was compressed. evaluation/run_calls.py has its own copy, because
    it must run without Kasauti."""
    image = image.convert("RGB")
    return hashlib.sha256(f"{image.width}x{image.height}:".encode() + image.tobytes()).hexdigest()


@dataclass(frozen=True)
class Field:
    key: str
    label: str
    value: str | None
    kind: str = "text"
    quote: str | None = None
    box: Box | None = None
    # "reader" for the prepared samples, "ocr" if the OCR tool found it, "ocr_unsure" if that may be another place with
    # the same text, or "point" for the area around a point given by Patram. Boxes written by Patram are never used.
    box_from: str = "reader"
    unclear: bool = False  # Patram marked it as hard to read. Such a value can never confirm anything
    column: str | None = None  # the heading Patram gave for this column of a table (or this row, if the table lies on its side)
    # None: Patram itself wrote this label with this value on one line, or in a table. Otherwise our own code made the label:
    # "joined" from two lines or cells, "sentence" from the words of a sentence that holds only one value of this kind, "made"
    # if the words could mean several values, "invented" if the page has no wording for it, such as an address on its own. Only the places that OCR sees can clear it (places.py).
    derived: str | None = None
    label_sure: bool = True  # False: the row or the column of the value is lost, so nobody can say what it is


@dataclass(frozen=True)
class Relation:
    """Details that belong together. sum: parts first, total last. max: value, maximum. order: earlier, later.
    age: birth date, graduation date. same: the same detail in two places."""
    type: str
    keys: tuple[str, ...]
    sure: bool = True  # False: they may not belong together, so a mismatch is not called a problem
    limit: Field | None = None  # for max: the maximum, if it was only seen in the quoted table row
    complete: bool = True  # False: a part may be missing, so the sum says nothing, whether it fits or not
    unplaced: bool = False  # nobody knows where the total stands: then the sum confirms nothing, but a mismatch is still shown
    explained: bool = False  # a note on the page says that some parts are not counted in the total
    closed: bool = False  # it has these parts and no others, such as total + change = cash, so a page that was not read to its end changes nothing
    shown: bool = False  # not sure, but a mismatch must still be shown to a person


@dataclass(frozen=True)
class Reading:
    type: str
    summary: str
    fields: tuple[Field, ...]
    relations: tuple[Relation, ...] | None = None  # None: worked out by links.py. Patram is never asked for them
    incomplete: bool = False  # the reply was cut off, so details may be missing
    notes: tuple[str, ...] = ()  # lines that gave no detail, such as headings and remarks


@dataclass(frozen=True)
class Answer:
    """Reply to one question. key names the field it came from, when known."""
    value: str
    key: str | None = None
    kind: str = "text"
    quote: str | None = None
    box: Box | None = None
    unclear: bool = False


@dataclass(frozen=True)
class Check:
    """What one tool found."""
    tool: str
    result: str  # agrees, disagrees, cannot_tell or info
    detail: str
    # True only if agreement confirms the value itself. A date being possible or a
    # mark being below its maximum does not: a wrong reading often passes too.
    confirms: bool = False
    serious: bool = False  # a disagreement here has a high impact
    conflict: dict | None = None
    source: str = "document"  # what the answer was checked against: "document" or "typed_file"
    action: str | None = None  # for a disagreement: what a person should do about it
    note: str | None = None  # what looking closer showed, or why an agreement does not confirm the value
    doubt: bool = False  # not certain enough to be called a problem, but the value must not be accepted
    settled: bool = False  # a disagreement that is explained by a corrected reading


@dataclass
class Evidence:
    """Everything the decision rules may look at for one answer."""
    value: str | None
    checks: list[Check] = field(default_factory=list)
    repair_note: str | None = None
    unclear: bool = False  # Patram marked the value as hard to read
    # The three facts below come from the investigator. The rule that uses them is in rules.py and nowhere else.
    read_alone: bool = False  # read again from its own close-up, with the same result
    place_sure: bool = False  # it is certain where it stands, and that the close-up showed nothing else
    label_sure: bool = False  # it is certain what it is: its label, and in a table also its row and column
