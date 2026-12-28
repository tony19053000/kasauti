"""A level copy of a page that was photographed or scanned at an angle, for Patram's first reading only.

On strongly tilted pages Patram loses and mixes the rows of tables. Everything else (OCR, close-ups, points, what the user
sees) stays on the original page. The same page always gives the same pixels, because saved replies are found by them.
NumPy is loaded only when a page is read, so that the app starts quickly.
"""
from __future__ import annotations

from PIL import Image, ImageFilter

LEVEL = 1.5     # degrees. Patram reads pages that are tilted less than this without trouble
STEEPEST = 15   # a page that seems to be tilted more was not understood
STEP = 0.25     # the angle is rounded to this, so that small differences in measuring change nothing
SIDE = 1000     # the page is measured in this size
CONTRAST = 20   # ink is this much darker than its surroundings, out of 255
MIN_INK = 500   # points. With less, there is too little print to measure
CLEAR = 1.5     # lines must stand out this many times better at the angle found than on the page as it is
AGREE = 1.0     # degrees. The upper and lower half and the left and right half must give the same angle to this


def level_copy(image: Image.Image) -> Image.Image:
    """The page turned level, or the very same picture if it is level or its tilt is not clear."""
    angle = tilt(image)
    if angle is None or abs(angle) < LEVEL:
        return image
    import numpy
    paper = tuple(int(v) for v in numpy.median(numpy.asarray(image.convert("RGB")), axis=(0, 1)))
    # expand: nothing on the page may be cut off
    return image.convert("RGB").rotate(angle, Image.Resampling.BICUBIC, expand=True, fillcolor=paper)


def tilt(image: Image.Image) -> float | None:
    """How far the lines of print are turned clockwise, in degrees. None if that is not certain."""
    import numpy
    x, y = _ink(image)
    if len(x) < MIN_INK:
        return None
    angle, gain = _best_angle(x, y)
    if abs(angle) >= STEEPEST or abs(angle) >= LEVEL and gain < CLEAR:
        return None
    for side in (x, y):
        middle = numpy.median(side)
        for half in (side <= middle, side > middle):
            if half.sum() < MIN_INK / 4 or abs(_best_angle(x[half], y[half])[0] - angle) > AGREE:
                return None
    return angle


def _ink(image: Image.Image) -> tuple[numpy.ndarray, numpy.ndarray]:
    """The points that are clearly darker than what is around them, so that shadows and dark tables do not count."""
    import numpy
    grey = image.convert("L")
    if max(grey.size) > SIDE:
        grey = grey.resize([max(1, round(side * SIDE / max(grey.size))) for side in grey.size], Image.Resampling.BOX)
    around = numpy.asarray(grey.filter(ImageFilter.BoxBlur(12)), dtype=numpy.int32)
    y, x = numpy.nonzero(around - numpy.asarray(grey, dtype=numpy.int32) > CONTRAST)
    return x, y


def _best_angle(x: numpy.ndarray, y: numpy.ndarray) -> tuple[float, float]:
    """The angle at which the ink falls into the sharpest rows, and how much sharper they are than without turning."""
    import numpy
    def sharpness(angle: float) -> float:
        rows = numpy.floor(y - x * numpy.tan(numpy.radians(angle)) + 0.5).astype(numpy.int64)
        counts = numpy.bincount(rows - rows.min())
        return float((numpy.diff(counts) ** 2).sum())

    angles = numpy.arange(-STEEPEST, STEEPEST + STEP / 2, STEP)
    found = [sharpness(a) for a in angles]
    best = int(numpy.argmax(found))
    return float(angles[best]), found[best] / max(sharpness(0), 1)
