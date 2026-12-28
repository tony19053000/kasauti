"""Draws a page and records the truth in the same step, so the two cannot drift apart.

Every string goes through Page.put. It refuses text that leaves the page, touches other text,
or uses a character the font does not have.
"""
from dataclasses import dataclass, replace
from functools import lru_cache

from PIL import Image, ImageDraw, ImageFont

TRUETYPE = "/usr/share/fonts/truetype/"
GYRE = "/usr/share/texmf/fonts/opentype/public/tex-gyre/texgyre"
# family: (regular, bold, size factor). All are free fonts.
FONTS = {
    "liberation-sans": (TRUETYPE + "liberation/LiberationSans-Regular.ttf", TRUETYPE + "liberation/LiberationSans-Bold.ttf", 1),
    "liberation-serif": (TRUETYPE + "liberation/LiberationSerif-Regular.ttf", TRUETYPE + "liberation/LiberationSerif-Bold.ttf", 1.06),
    "liberation-mono": (TRUETYPE + "liberation/LiberationMono-Regular.ttf", TRUETYPE + "liberation/LiberationMono-Bold.ttf", 0.9),
    "dejavu-serif": (TRUETYPE + "dejavu/DejaVuSerif.ttf", TRUETYPE + "dejavu/DejaVuSerif-Bold.ttf", 0.87),
    "lato": (TRUETYPE + "lato/Lato-Regular.ttf", TRUETYPE + "lato/Lato-Bold.ttf", 1),
    "noto-sans": (TRUETYPE + "noto/NotoSans-Regular.ttf", TRUETYPE + "noto/NotoSans-Bold.ttf", 0.92),
    "pagella": (GYRE + "pagella-regular.otf", GYRE + "pagella-bold.otf", 1),
    "adventor": (GYRE + "adventor-regular.otf", GYRE + "adventor-bold.otf", 0.9),
    # Fonts that look a little like handwriting. They are NOT real handwriting.
    "hand-karumbi": (TRUETYPE + "malayalam/Karumbi-Regular.ttf",) * 2 + (2.15,),
    "hand-chilanka": ("/usr/share/fonts/opentype/malayalam/Chilanka-Regular.otf",) * 2 + (1.1,),
    "hand-chorus": (GYRE + "chorus-mediumitalic.otf",) * 2 + (1.2,),
}
HAND_FONTS = tuple(f for f in FONTS if f.startswith("hand-"))
DEVANAGARI = (TRUETYPE + "noto/NotoSansDevanagari-Regular.ttf", TRUETYPE + "noto/NotoSansDevanagari-Bold.ttf")
EDGE = 14  # smallest distance in pixels between any text and the edge of the page


class LayoutError(ValueError):
    """Text would be cut off, overlap or show an empty box."""


@dataclass(frozen=True)
class Value:
    """One detail printed on the page. `names` are other fair ways to say what it is."""
    id: str
    label: str
    text: str
    kind: str = "text"
    names: tuple[str, ...] = ()
    also: tuple[str, ...] = ()  # other texts that mean exactly the same here, such as 72/100 for 72
    hand: bool = False


@lru_cache(maxsize=None)
def _font(path: str, size: int):
    return ImageFont.truetype(path, size)


@lru_cache(maxsize=None)
def has_glyph(path: str, char: str) -> bool:
    font = _font(path, 40)
    return char.isspace() or bytes(font.getmask(char)) != bytes(font.getmask("\u0378"))  # an unassigned character


def _is_devanagari(char: str) -> bool:
    return "\u0900" <= char <= "\u097f" or char in "\u200c\u200d"


class Page:
    def __init__(self, size, family: str, hand_family: str = HAND_FONTS[0], base=24, ink=(25, 25, 30), paper="white",
                 pen=(20, 40, 120)):
        self.image = Image.new("RGB", size, paper)
        self.draw = ImageDraw.Draw(self.image)
        self.width, self.height = size
        self.family, self.hand_family, self.base, self.ink, self.pen = family, hand_family, base, ink, pen
        self.lines: list[tuple[str, tuple]] = []   # every string drawn, with its box in pixels
        self.text: list[str] = []  # the same words as whole lines
        self.values: list[tuple[Value, tuple]] = []
        self.used_fonts: set[str] = set()

    # --- text ---

    def _runs(self, text, size, bold, hand):
        """Hindi and English need different fonts, so the text is split where the script changes."""
        *paths, factor = FONTS[self.hand_family if hand else self.family]
        latin = paths[bold]
        runs = []
        for char in text:
            path = DEVANAGARI[bold] if _is_devanagari(char) else latin
            if char.isspace() and runs:
                path = runs[-1][0]
            if not has_glyph(path, char):
                raise LayoutError(f"{path} has no {char!r}")
            if runs and runs[-1][0] == path:
                runs[-1][1] += char
            else:
                runs.append([path, char])
        self.used_fonts |= {p for p, _ in runs}
        size = size or self.base
        return [(_font(p, round(size * (factor if p == latin else 0.95))), t) for p, t in runs]

    def measure(self, text, size=None, bold=False, hand=False) -> float:
        return sum(f.getlength(t) for f, t in self._runs(text, size, bold, hand))

    def put(self, x, y, item, size=None, bold=False, align="left", color=None, limit=None):
        """Draw a string or a Value with its line top at y. Returns the box of its ink."""
        text, hand = (item.text, item.hand) if isinstance(item, Value) else (item, False)
        size = size or self.base
        while limit and size > 13 and self.measure(text, size, bold, hand) > limit:
            size -= 1
        runs = self._runs(text, size, bold, hand)
        width = sum(f.getlength(t) for f, t in runs)
        if limit and width > limit:
            raise LayoutError(f"{text!r} does not fit in {limit} pixels")
        x -= {"left": 0, "center": width / 2, "right": width}[align]
        baseline = y + size * 0.95
        box = None
        for font, part in runs:
            ink = self.draw.textbbox((x, baseline), part, font=font, anchor="ls")
            box = ink if box is None else (box[0], min(box[1], ink[1]), ink[2], max(box[3], ink[3]))
            self.draw.text((x, baseline), part, font=font, anchor="ls", fill=color or (self.pen if hand else self.ink))
            x += font.getlength(part)
        if box[0] < EDGE or box[1] < EDGE or box[2] > self.width - EDGE or box[3] > self.height - EDGE:
            raise LayoutError(f"{text!r} leaves the page")
        slack = 6 if text in ",.;:)" else 1  # a comma may sit under the slant of the letter before it
        for other, seen in self.lines:
            if box[0] < seen[2] - slack and seen[0] < box[2] - slack and box[1] < seen[3] - 1 and seen[1] < box[3] - 1:
                raise LayoutError(f"{text!r} overlaps {other!r}")
        self.lines.append((text, box))
        self.text.append(text)
        if isinstance(item, Value):
            self.values.append((item, box))
        return box

    def para(self, x, y, width, parts, size=None, leading=1.5, align="left"):
        """Wrap text and Values into lines. A Value is never split over two lines. Returns the next free y."""
        size = size or self.base
        tokens, gap = [], True  # (item, needs a space before it)
        for part in [parts] if isinstance(parts, (str, Value)) else parts:
            if isinstance(part, Value):
                tokens.append((part, gap))
                gap = False
            else:
                for i, word in enumerate(part.split()):
                    tokens.append((word, i > 0 or gap or part[0].isspace()))
                gap = part[-1:].isspace()
        space = self.measure("n", size) * 0.55
        rows, row, used = [], [], 0
        for item, spaced in tokens:
            hand = isinstance(item, Value) and item.hand
            length = self.measure(item.text if isinstance(item, Value) else item, size, False, hand)
            step = (space if spaced and row else 0) + length
            if row and used + step > width and spaced:
                rows.append((row, used))
                row, used, step = [], 0, length
            row.append((item, used + step - length))
            used += step
        rows.append((row, used))
        for row, used in rows:
            start = x + (width - used) / 2 if align == "center" else x
            words, already = [], len(self.text)
            for item, offset in row:
                if isinstance(item, Value):
                    self._flush(words, start, y, size)
                    self.put(start + offset, y, item, size)
                else:
                    words.append((item, offset))
            self._flush(words, start, y, size)
            pieces = [(o, i.text if isinstance(i, Value) else i) for i, o in row]
            ends = [o + self.measure(t, size, False, isinstance(i, Value) and i.hand) for (o, t), (i, _) in zip(pieces, row)]
            self.text[already:] = ["".join((" " if n and o > ends[n - 1] + 1 else "") + t for n, (o, t) in enumerate(pieces))]
            y += round(size * leading)
        return y

    def _flush(self, words, start, y, size):
        for word, offset in words:
            self.put(start + offset, y, word, size)
        words.clear()

    def pair(self, x, y, value: Value, gap=None, size=None, bold=False, limit=None, sep=":"):
        """'Label: value' on one line. gap puts the value in its own column."""
        box = self.put(x, y, value.label + sep, size, bold)
        start = x + gap if gap else box[2] + (size or self.base) * 0.45
        return self.put(start, y, value, size, limit=limit or self.width - EDGE - 20 - start)

    # --- shapes ---

    def line(self, x1, y1, x2, y2, width=2, color=None):
        self.draw.line((x1, y1, x2, y2), color or self.ink, width)

    def rect(self, x1, y1, x2, y2, width=2, color=None, fill=None):
        self.draw.rectangle((x1, y1, x2, y2), fill, color or self.ink, width)

    def table(self, x, y, widths, rows, height=46, size=None, grid=True, head=None, bold_last=False, align=None):
        """Cells are strings, Values or None. The first row is the heading. Returns the next free y."""
        size = size or self.base - 2
        right = x + sum(widths)
        for r, row in enumerate(rows):
            top = y + r * height
            if r == 0 and head:
                self.draw.rectangle((x, top, right, top + height), head)
            left = x
            for c, (cell, width) in enumerate(zip(row, widths, strict=True)):
                if cell is not None:
                    side = align[c] if align else ("left" if c == 0 else "center")
                    at = {"left": left + 12, "center": left + width / 2, "right": left + width - 12}[side]
                    self.put(at, top + (height - size * 1.25) / 2, cell, size, r == 0 or (bold_last and r == len(rows) - 1),
                             side, limit=width - 20)
                left += width
            if grid or r in (0, len(rows) - 1):
                self.line(x, top, right, top, 1)
            if r in (0, len(rows) - 1):
                self.line(x, top + height, right, top + height, 1 if grid else 2)
        bottom = y + len(rows) * height
        if grid:
            left = x
            for width in [*widths, 0]:
                self.line(left, y, left, bottom, 1)
                left += width
        return bottom


def with_hand(value: Value, hand: bool) -> Value:
    return replace(value, hand=hand)
