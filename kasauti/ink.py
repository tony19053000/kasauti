"""Finds the one piece of writing that a point stands on, for handwriting that the OCR tool does not see."""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING

from PIL import Image, ImageFilter

from .models import Box
from .places import shared
from .readers import GRID, pixels

if TYPE_CHECKING:  # loaded only when a page needs it, so that the app starts quickly
    import numpy

AROUND = (0.07, 0.13, 0.03)  # how far to look to the left, to the right, and up or down, as fractions of the page
WIDER = 0.25                 # to both sides, for a name or another text of several words
CONTRAST = 25                # ink is this much darker than its surroundings, out of 255
REACH = 0.05                 # a point may stand this far before the value


def _runs(filled: numpy.ndarray, gap: float) -> list[tuple[int, int]]:
    """Stretches with ink. A break longer than gap ends one."""
    import numpy
    at = numpy.nonzero(filled)[0]
    if not len(at):
        return []
    cuts = numpy.nonzero(numpy.diff(at) > gap)[0]
    return list(zip(at[numpy.r_[0, cuts + 1]].tolist(), (at[numpy.r_[cuts, len(at) - 1]] + 1).tolist()))


def written_at(image: Image.Image, point: tuple[float, float], several_words: bool = False) -> Box | None:
    """The box of the number at the point, or of the words, with clear paper on both sides. None if it cannot be told apart."""
    import numpy
    width, height = image.size
    before, after = (WIDER, WIDER) if several_words else AROUND[:2]
    left, top = max(int((point[0] - before) * width), 0), max(int((point[1] - AROUND[2]) * height), 0)
    part = image.crop((left, top, min(int((point[0] + after) * width), width), min(int((point[1] + AROUND[2]) * height), height))).convert("L")
    if min(part.size) < 8:
        return None
    grey = numpy.asarray(part, dtype=numpy.int32)
    ink = numpy.asarray(part.filter(ImageFilter.BoxBlur(max(part.height // 3, 4))), dtype=numpy.int32) - grey > CONTRAST
    ink = ink & (ink.mean(axis=1) < 0.7)[:, None] & (ink.mean(axis=0) < 0.8)[None, :]  # without the lines of a table
    x, y = point[0] * width - left, point[1] * height - top
    rows = [(a, b) for a, b in _runs(ink.sum(axis=1) > 0, 1) if b - a > part.height / 12]
    row = min(rows, key=lambda r: max(r[0] - y, y - r[1], 0), default=None)
    if row is None or max(row[0] - y, y - row[1], 0) > part.height / 8 or row[0] == 0 or row[1] == part.height:
        return None
    high = row[1] - row[0]
    pieces = [(a, b) for a, b in _runs(ink[row[0]:row[1]].sum(axis=0) > 0, high * (1.2 if several_words else 0.6)) if b - a > high / 8]
    piece = min(pieces, key=lambda p: max(p[0] - x, (x - p[1]) * 3, 0), default=None)
    if piece is None or max(piece[0] - x, x - piece[1]) > REACH * width or piece[0] == 0 or piece[1] == part.width:
        return None
    room = high * 0.2
    return (max((left + piece[0] - room) / width, 0), max((top + row[0] - room) / height, 0),
            min((left + piece[1] + room) / width, 1), min((top + row[1] + room) / height, 1))


# --- the edges of a close-up ---

FAINTER = 0.13     # on dark paper, ink differs less: by this part of the brightness around it
SPECK = 0.15       # smaller than this part of the text height: a dot of dirt
LINE = 2.5, 1.5    # wider or higher than this many text heights, and thin: a line of a table
WORD_GAP = 0.1     # letters of one word stand closer than this
OUTWARDS, INWARDS = (0.8, 0.3), (0.35, 0.4)  # how far a word may really end from where the text reader says, sideways and up or
# down, in text heights


@dataclass(frozen=True)
class Edges:
    area: Box | None         # None: there is no white gap around the value
    start: bool = False      # ink touches the left edge, so a letter may be cut or a part of another one may show
    end: bool = False        # the same for the right edge


def _pieces(image: Image.Image, window: tuple[int, int, int, int], high: float) -> tuple[numpy.ndarray, list[tuple[int, int, int, int]]]:
    """The ink in a part of the page without dirt and the lines of tables, and the box of every connected piece of it."""
    import cv2
    import numpy
    part = image.crop(window).convert("L")
    grey = numpy.asarray(part, dtype=numpy.int32)
    around = numpy.asarray(part.filter(ImageFilter.BoxBlur(max(int(high), 4))), dtype=numpy.int32)
    ink = (around - grey > numpy.minimum(CONTRAST, around * FAINTER)).astype(numpy.uint8)
    wide, tall = (max(int(high * part), 3) for part in LINE)
    lines = [cv2.dilate(cv2.morphologyEx(ink, cv2.MORPH_OPEN, numpy.ones(shape, numpy.uint8)), numpy.ones(edge, numpy.uint8))
             for shape, edge in (((1, wide), (7, 1)), ((tall, 1), (1, 7)))]  # with the soft edges that a line has in a blurred scan
    ink[(lines[0] | lines[1]) > 0] = 0
    count, piece, about, _ = cv2.connectedComponentsWithStats(ink, connectivity=8)
    kept = []
    for n in range(1, count):
        x, y, w, h, size = (int(v) for v in about[n])
        if h < high * SPECK and (w < high * SPECK or w > high / 2) or (w > wide or h > tall) and _is_line(piece[y:y + h, x:x + w] == n, high):
            ink[piece == n] = 0
        else:
            kept.append((x, y, x + w, y + h))
    return ink, kept


def _is_line(shape: numpy.ndarray, high: float) -> bool:
    """Thin and straight, or several such lines that meet. The page may be tilted."""
    import numpy
    crossed = min(shape.shape) > high * LINE[0]
    if shape.sum() > (sum(shape.shape) if crossed else max(shape.shape)) * high * 0.3:
        return False
    if crossed:
        return True
    y, x = numpy.nonzero(shape)
    if shape.shape[0] > shape.shape[1]:
        x, y = y, x
    slope, start = numpy.polyfit(x, y, 1)
    return float(numpy.std(y - slope * x - start)) < high * 0.12


def _through(ink: numpy.ndarray, crop: list[int], side: int) -> bool:
    """Does ink go on from one side of this edge to the other?"""
    import numpy
    at = crop[side]
    lines, low, high = (ink.T, crop[1], crop[3]) if side % 2 == 0 else (ink, crop[0], crop[2])
    if not 0 < at < len(lines):
        return False
    one, two = lines[at - 1][low:high], lines[at][low:high]
    return int((one & (two | numpy.append(two[1:], 0) | numpy.insert(two[:-1], 0, 0))).sum()) > 1


def _gap(pieces: list[tuple[int, int]], first: bool, own: float, passed: list[float], least: float, out: float, into: float,
         size: int) -> tuple[int, int] | None:
    """The widest stretch without ink where the value can end. first: it is the left or the top edge.
    own: where the text reader says that the value ends. passed: the middles of other words, which must stay outside."""
    blocks: list[list[int]] = []
    for low, high in sorted(pieces):
        if blocks and low <= blocks[-1][1]:
            blocks[-1][1] = max(blocks[-1][1], high)
        else:
            blocks.append([low, high])
    ends = [0, *(b[1] for b in blocks)]
    starts = [*(b[0] for b in blocks), size]
    found = []
    for low, high in zip(ends, starts):
        letter, away = (high, own - high) if first else (low, low - own)  # the outermost letter that would be shown
        if high - low >= least and -into <= away <= out and not any(letter < p < own if first else own < p < letter for p in passed):
            found.append((high - low, low, high))
    return max(found)[1:] if found else None


def _nearest(gap: tuple[int, int], edge: int, moved: int, size: int, first: bool) -> tuple[float, int] | None:
    """The place in the gap nearest to the old edge, as a fraction of the page and in pixels. close_up() rounds fractions, so
    only places that it keeps are used."""
    room = min(3, (gap[1] - gap[0]) // 2)
    low, high = gap[0] + room, gap[1] - room
    wanted = min(max(edge, low), high)
    middle = round((wanted + moved) / size * GRID)
    spots = []
    for n in range(max(middle - 3, 0), min(middle + 3, GRID) + 1):
        at = (int if first else math.ceil)(n / GRID * size) - moved
        if low <= at <= high:
            spots.append((abs(at - wanted), n / GRID, at))
    return min(spots)[1:] if spots else None


def clean_edges(image: Image.Image, area: Box, box: Box, words: list[Box]) -> Edges:
    """The area of a close-up with every edge in the white space around the value, never through ink. An edge that is clean
    already is not moved at all. box: the value. words: the places of all words that the text reader found."""
    width, height = image.size
    own = [box, *(w for w in words if shared(w, box) > 0.5 and (w[3] - w[1]) < 2 * (box[3] - box[1]))]
    others = [w for w in words if w not in own]
    sides = [min(b[0] for b in own) * width, min(b[1] for b in own) * height, max(b[2] for b in own) * width, max(b[3] for b in own) * height]
    high = max(min((b[3] - b[1]) * height for b in own), 6.0)
    far = int(high * 3) + 2
    crop = pixels(area, image.size)
    window = (max(crop[0] - far, 0), max(crop[1] - far, 0), min(crop[2] + far, width), min(crop[3] + far, height))
    ink, pieces = _pieces(image, window, high)
    move = (window[0], window[1], window[0], window[1])
    crop, sides = [c - m for c, m in zip(crop, move)], [s - m for s, m in zip(sides, move)]
    area = list(area)

    def through(side: int) -> bool:
        return _through(ink, crop, side)

    for side in (0, 2, 1, 3):  # the left and the right edge first, then the top and the bottom one
        if not through(side):
            continue
        across, along = side % 2, 1 - side % 2  # the direction in which this edge moves, and the other one
        first = side < 2
        beside = [p for p in pieces if p[along] < crop[along + 2] and p[along + 2] > crop[along]]
        if across == 0:  # only what stands in the row of the value
            beside = [p for p in beside if min(p[3], sides[3]) - max(p[1], sides[1]) > (p[3] - p[1]) / 2]
        # The middles of the other words beside the value, or above and below it. They must stay outside.
        passed = [(w[across] + w[across + 2]) / 2 * image.size[across] - move[across] for w in others
                  if min(w[along + 2], box[along + 2]) - max(w[along], box[along]) > (min(w[along + 2] - w[along], box[along + 2] - box[along])) / 4]
        gap = _gap([(p[across], p[across + 2]) for p in beside], first, sides[side], passed, high * WORD_GAP if across == 0 else 2,
                   high * OUTWARDS[across], high * INWARDS[across], ink.shape[1 - across])
        spot = gap and _nearest(gap, crop[side], move[side], image.size[across], first)
        if not spot:
            return Edges(None)
        area[side], crop[side] = spot
    if any(map(through, range(4))) or crop[0] >= crop[2] or crop[1] >= crop[3]:
        return Edges(None)
    rows = ink[crop[1]:crop[3]]
    return Edges(tuple(area), bool(rows[:, max(crop[0] - 2, 0):crop[0] + 2].any()) and crop[0] + move[0] > 0,
                 bool(rows[:, max(crop[2] - 2, 0):crop[2] + 2].any()) and crop[2] + move[2] < width)
