"""Finding and straightening the four forms of a page, as in evaluation/handwriting.py."""
from PIL import Image, ImageChops, ImageFilter, ImageOps


class DataError(RuntimeError):
    pass


SEARCH_SIZE = 1400   # the page is made this high for finding the borders
FORM_SIZE = 1400     # the longer side of a cut-out form


# --- finding the four printed borders ---

def _dark_shapes(grey: Image.Image):
    """Connected dark lines, as lists of (x, y). Dark means darker than its surroundings, so a shadow does not matter."""
    around = grey.filter(ImageFilter.GaussianBlur(20))
    mask = ImageChops.subtract(around, grey).point(lambda v: 255 if v > 18 else 0).filter(ImageFilter.MaxFilter(3))
    width, height = mask.size
    left = bytearray(mask.tobytes())
    for start in range(len(left)):
        if not left[start]:
            continue
        left[start] = 0
        shape, queue = [], [start]
        while queue:
            at = queue.pop()
            x, y = at % width, at // width
            shape.append((x, y))
            for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
                if 0 <= nx < width and 0 <= ny < height and left[ny * width + nx]:
                    left[ny * width + nx] = 0
                    queue.append(ny * width + nx)
        yield shape


def _corners(shape) -> tuple:
    """Top left, top right, bottom right and bottom left of a frame that is roughly upright."""
    return (min(shape, key=lambda p: p[0] + p[1]), max(shape, key=lambda p: p[0] - p[1]),
            max(shape, key=lambda p: p[0] + p[1]), min(shape, key=lambda p: p[0] - p[1]))


def _is_frame(shape, corners) -> bool:
    """Dark points follow all four sides, almost without a gap."""
    points, near = set(shape), range(-6, 7)
    for (x1, y1), (x2, y2) in zip(corners, corners[1:] + corners[:1]):
        steps = [(round(x1 + (x2 - x1) * i / 100), round(y1 + (y2 - y1) * i / 100)) for i in range(101)]
        if sum(any((x + dx, y + dy) in points for dx in near for dy in near) for x, y in steps) < 90:
            return False
    return True


def find_forms(photo: Image.Image) -> list[tuple]:
    """The corners of the four forms: top left, top right, bottom left, bottom right."""
    scale = SEARCH_SIZE / photo.height
    small = ImageOps.grayscale(photo.resize((round(photo.width * scale), SEARCH_SIZE), Image.Resampling.LANCZOS))
    frames = []
    for shape in _dark_shapes(small):
        if len(shape) < SEARCH_SIZE // 2:
            continue
        across, down = ([p[i] for p in shape] for i in (0, 1))
        # The table inside a form is a frame too, but it is much lower than the form.
        if 0.25 < (max(across) - min(across)) / small.width < 0.6 and 0.3 < (max(down) - min(down)) / small.height < 0.6:
            corners = _corners(shape)
            if _is_frame(shape, corners):
                frames.append(corners)
    if len(frames) != 4:
        raise DataError(f"found {len(frames)} of 4 printed borders")
    frames.sort(key=lambda c: sum(y for _, y in c))
    ordered = [f for row in (frames[:2], frames[2:]) for f in sorted(row, key=lambda c: sum(x for x, _ in c))]
    return [tuple((x / scale, y / scale) for x, y in f) for f in ordered]


def cut_out(photo: Image.Image, corners) -> Image.Image:
    """One form, made straight, with a little of the paper around its border."""
    cx, cy = (sum(p[i] for p in corners) / 4 for i in (0, 1))
    a, b, c, d = [(cx + (x - cx) * 1.03, cy + (y - cy) * 1.02) for x, y in corners]

    def length(p, q):
        return ((p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2) ** 0.5
    width, height = (length(a, b) + length(d, c)) / 2, (length(a, d) + length(b, c)) / 2
    shrink = min(1, FORM_SIZE / max(width, height))
    return photo.transform((round(width * shrink), round(height * shrink)), Image.Transform.QUAD, (*a, *d, *c, *b),
                           Image.Resampling.BICUBIC)


# --- the truth ---
