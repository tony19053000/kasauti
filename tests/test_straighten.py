"""The level copy of a tilted page. Only Patram's first reading uses it."""
import hashlib
import subprocess
import sys

import numpy
import pytest
from PIL import Image

from evaluation import dataset
from kasauti.app import load_image
from kasauti.models import pixel_hash
from kasauti.readers import READ_PROMPT, LiveReader
from kasauti.samples import ROOT, SAMPLES
from kasauti.straighten import LEVEL, level_copy, tilt

GREY = (126, 120, 112)


@pytest.fixture(scope="module")
def dev():
    return {truth["id"]: (-truth["condition"]["settings"].get("degrees", 0), item.document) for truth, item in dataset.load("dev")}


def turned(image, angle):
    return image.rotate(-angle, Image.Resampling.BICUBIC, expand=True, fillcolor=GREY)


def test_the_tilt_of_every_development_page_and_level_pages_stay_untouched(dev):
    tilted = {id for id, (angle, _) in dev.items() if angle}
    assert tilted == {"dev-009", "dev-013", "dev-017", "dev-024"}
    for id, (angle, document) in dev.items():
        assert abs(tilt(document.image) - angle) <= 0.15, id
        level = level_copy(document.image)
        assert (level is document.image) == (id not in tilted), id
        width, height = level.size  # without the slanted edges of the photo around the page
        assert abs(tilt(level.crop((width // 6, height // 6, width * 5 // 6, height * 5 // 6)))) <= 0.25, id


@pytest.mark.parametrize("angle", [-14, -7.3, -3.1, -1.7, -1.2, -0.6, 0.4, 1.2, 1.7, 4.4, 12.6])
def test_other_angles(dev, angle):
    for id in ("dev-001", "dev-004", "dev-007", "dev-014", "dev-022"):  # clean, shadow, low resolution and photocopy
        image = turned(dev[id][1].image, angle)
        assert abs(tilt(image) - angle) <= 0.25, id
        assert (level_copy(image) is image) == (abs(angle) < LEVEL), id


def test_the_same_page_always_gives_the_same_pixels(dev):
    """Saved replies are found by these. If this fails after an update of Pillow or NumPy, tilted pages must be read again."""
    image = dev["dev-009"][1].image
    here = pixel_hash(level_copy(image))
    assert here == pixel_hash(level_copy(image.copy()))
    code = ("from evaluation import dataset; from kasauti.straighten import level_copy; from kasauti.models import pixel_hash;"
            "print(next(pixel_hash(level_copy(i.document.image)) for t, i in dataset.load('dev') if t['id'] == 'dev-009'))")
    other = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, check=True)
    assert other.stdout.strip() == here


def test_a_page_whose_tilt_is_not_clear_is_used_as_it_is(dev):
    page = dev["dev-003"][1].image
    width, height = page.size
    pages = {
        "blank": Image.new("RGB", (800, 900), "white"), "tiny": Image.new("RGB", (1, 1)),
        "noise": Image.fromarray(numpy.random.default_rng(1).integers(0, 255, (900, 700, 3), dtype=numpy.uint8)),
        "lying down": page.rotate(90, expand=True), "too steep": turned(page, 24),
        # photographed from the side: the lines at the top and at the bottom have different angles
        "from the side": page.transform(page.size, Image.Transform.QUAD, (0, 0, 60, height, width, height - 140, width - 60, 120),
                                        Image.Resampling.BICUBIC),
        "two angles": _stacked(page, turned(page, 6))}
    for name, image in pages.items():
        assert level_copy(image) is image, name


def _stacked(above, below):
    both = Image.new("RGB", (max(above.width, below.width), above.height + below.height), "white")
    both.paste(above, (0, 0))
    both.paste(below, (0, above.height))
    return both


def test_nothing_is_cut_off(dev):
    """Print in the very corners of a tilted page is still on the level copy."""
    image = dev["dev-009"][1].image.copy()
    for corner in ((0, 0), (image.width - 12, 0), (0, image.height - 12), (image.width - 12, image.height - 12)):
        image.paste((255, 0, 0), (*corner, corner[0] + 12, corner[1] + 12))
    level = numpy.asarray(level_copy(image)).astype(int)
    red = (level[:, :, 0] > 200) & (level[:, :, 1] < 60)
    assert red.sum() > 4 * 12 * 12 * 0.8


class Looks(LiveReader):
    """Keeps the picture of every question."""
    def __init__(self):
        self.shown = {}

    def _ask(self, image, prompt, max_tokens):
        self.shown[prompt] = image
        return "Name | Asha Rao" if prompt == READ_PROMPT else '{"value": "x"}', False


def test_only_the_page_reading_sees_the_level_copy(dev):
    document = dev["dev-013"][1]
    before = hashlib.sha256(document.image.tobytes()).digest()
    reader = Looks()
    reading = reader.read(document)
    assert pixel_hash(reader.shown.pop(READ_PROMPT)) == pixel_hash(level_copy(document.image)) != pixel_hash(document.image)
    reader.point(document, "Name", "name")
    reader.answer(document, "Name?", reading)
    assert len(reader.shown) == 2 and all(image is document.image for image in reader.shown.values())
    assert hashlib.sha256(document.image.tobytes()).digest() == before


def test_a_level_page_is_shown_as_it_is(dev):
    for document in (dev["dev-001"][1], load_image("x", SAMPLES["marks_clear"].image.read_bytes())):
        reader = Looks()
        reader.read(document)
        assert reader.shown[READ_PROMPT] is document.image
