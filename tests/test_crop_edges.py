"""The edges of a close-up stand in the white space around the value, never in a letter."""
import pytest
from PIL import Image, ImageDraw, ImageFont

from evaluation import dataset
from kasauti import tools
from kasauti.ink import _pieces, _through, clean_edges
from kasauti.models import Field
from kasauti.places import Layout
from kasauti.readers import close_up, pixels

SIZE = (1000, 400)
FONT = ImageFont.load_default(30)


def page(*texts, paper="white", ink="black"):
    """texts: (left, text). Gives the picture and the exact box of every text, as fractions."""
    image = Image.new("RGB", SIZE, paper)
    draw, boxes = ImageDraw.Draw(image), []
    for left, text in texts:
        draw.text((left, 150), text, fill=ink, font=FONT)
        x, _, r, _ = draw.textbbox((left, 150), text, font=FONT)
        boxes.append((x / SIZE[0], 150 / SIZE[1], r / SIZE[0], 186 / SIZE[1]))
    return image, boxes


def around(box, left=0.0, right=0.0):
    return box[0] - left, box[1] - 0.01, box[2] + right, box[3] + 0.01


def cut(image, area, high=36):
    """The sides of this area that go through ink."""
    x, y, r, b = pixels(area, image.size)
    window = (max(x - 110, 0), max(y - 110, 0), min(r + 110, image.width), min(b + 110, image.height))
    ink, _ = _pieces(image, window, high)
    return [side for side in range(4) if _through(ink, [x - window[0], y - window[1], r - window[0], b - window[1]], side)]


def width_of(text):
    return ImageDraw.Draw(Image.new("L", (1, 1))).textlength(text, font=FONT)


@pytest.mark.parametrize("paper, ink", [("white", "black"), ((110, 105, 100), (70, 66, 62))])
def test_a_part_of_the_next_word_is_left_out(paper, ink):
    start = 300 + width_of("Sunita Varma, ")
    image, (value, other) = page((300, "Sunita Varma,"), (start, "born"), paper=paper, ink=ink)
    area = around(value, 0.005, (start + 8) / 1000 - value[2])
    assert cut(image, area) == [2]
    edges = clean_edges(image, area, value, [value, other])
    assert not cut(image, edges.area) and value[2] - 0.002 <= edges.area[2] <= other[0] + 0.003
    assert edges.area[:2] == area[:2] and edges.area[3] == area[3]


def test_a_part_of_the_word_before_is_left_out():
    image, (other, value) = page((300, "by"), (300 + width_of("by "), "June 2026"))
    area = around(value, value[0] - other[2] + 0.006, 0.01)
    assert cut(image, area) == [0]
    edges = clean_edges(image, area, value, [value, other])
    assert not cut(image, edges.area) and other[2] - 0.003 <= edges.area[0] <= value[0] + 0.003


def test_a_word_of_the_value_stays_whole():
    """The place ended in the middle of the last word, as on dev-023."""
    first = 200 + width_of("Aditi ")
    image, words = page((200, "Aditi"), (first, "Gokhale"))
    box = (words[0][0], words[0][1], words[1][2] - 0.022, words[0][3])
    area = around(box, 0.01, 0.012)
    assert cut(image, area) == [2]
    edges = clean_edges(image, area, box, words)
    assert not cut(image, edges.area) and edges.area[2] >= words[1][2] - 0.002


def test_an_area_with_clean_edges_is_not_changed_at_all():
    image, (value, other) = page((300, "Sunita Varma"), (560, "born"))
    area = around(value, 0.01, 0.01)
    edges = clean_edges(image, area, value, [value, other])
    assert edges.area == area and not edges.start and not edges.end
    assert close_up(image, edges.area).tobytes() == close_up(image, area).tobytes()


def test_the_line_of_a_table_is_not_writing():
    image, (value,) = page((300, "4,390.00"))
    draw = ImageDraw.Draw(image)
    for y in (140, 196):
        draw.line((50, y, 900, y), fill="black", width=3)
    draw.line((440, 20, 440, 380), fill="black", width=3)
    area = value[0] - 0.01, 141 / 400, 0.4405, 196 / 400
    assert clean_edges(image, area, value, [value]).area == area


def test_without_a_gap_there_is_no_close_up():
    image, (value, other) = page((300, "Varma"), (300 + width_of("Varma") - 2, "born"))
    ImageDraw.Draw(image).line((value[2] * 1000 - 14, 172, value[2] * 1000 + 14, 172), fill="black", width=4)
    area = around(value, 0.01, 0.01)
    assert cut(image, area)
    assert clean_edges(image, area, value, [value, other]).area is None


class Spelled:
    mode, name = "live", "x"

    def __init__(self, letters):
        self.letters = letters

    def spell(self, document, box):
        return " ".join(self.letters)


@pytest.mark.parametrize("letters, touched, result", [
    ("SunitaVarmak", (False, True), "cannot_tell"), ("SunitaVarm", (False, True), "cannot_tell"), ("unitaVarma", (True, False), "cannot_tell"),
    ("tSunitaVarma", (True, True), "cannot_tell"),
    ("SunitaVarmak", (False, False), "disagrees"), ("SunitaVarmak", (True, False), "disagrees"), ("unitaVarma", (False, True), "disagrees"),
    ("SunitaVarmakb", (True, True), "disagrees"), ("SunitaVerma", (True, True), "disagrees"), ("SunitaVama", (True, True), "disagrees"),
    ("SunitaVarmo", (True, True), "disagrees"), ("SunitaVarma", (True, True), "agrees")])
def test_one_letter_at_an_edge_with_ink_is_no_proof_of_a_misspelling(letters, touched, result):
    field = Field("n", "Name", "Sunita Varma", "name", "Sunita Varma", (0.1, 0.1, 0.3, 0.2))
    check, text = tools.spell(Spelled(letters), None, field, touched)
    assert check.result == result
    if result == "cannot_tell":
        assert check.doubt and text is None  # it is not accepted either


@pytest.mark.parametrize("name", ["dev-007", "dev-010", "dev-013", "dev-018", "dev-020", "dev-023", "dev-024"])
def test_every_word_of_real_pages_gets_clean_edges_or_no_close_up(name):
    item = next(i for t, i in dataset.load("dev") if t["id"] == name)
    layout = Layout(item.ocr.words(item.document.image))
    boxes, image, moved = [w.box for w in layout.words], item.document.image, 0
    for box in boxes:
        area = layout.alone(box)
        edges = area and clean_edges(image, area, box, boxes)
        if edges and edges.area:
            assert not cut(image, edges.area, (box[3] - box[1]) * image.height), box
            changed = [abs(a - b) * image.size[i % 2] for i, (a, b) in enumerate(zip(edges.area, area))]
            assert max(changed) <= 1.6 * (box[3] - box[1]) * image.height
            moved += edges.area != area
    assert moved
