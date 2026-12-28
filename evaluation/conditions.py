"""Photo conditions added to a clean page. Each returns the new image, its settings and how points moved."""
import io
import math

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps

CONDITIONS = ("clean", "mild_blur", "low_resolution", "tilt", "photocopy", "shadow")


def _stay(x, y):
    return x, y


def _clean(image, rng):
    return image, {}, _stay


def _mild_blur(image, rng):
    radius = round(rng.uniform(1.2, 1.9), 2)
    return image.filter(ImageFilter.GaussianBlur(radius)), {"radius": radius}, _stay


def _low_resolution(image, rng):
    # Below about 0.48, small handwriting such as 37 or 44 can no longer be read with certainty by a person either.
    scale, quality = round(rng.uniform(0.48, 0.56), 2), rng.randint(35, 55)
    small = image.resize((round(image.width * scale), round(image.height * scale)), Image.Resampling.BILINEAR)
    packed = io.BytesIO()
    small.save(packed, "JPEG", quality=quality)
    small = Image.open(packed).convert("RGB")
    return small.resize(image.size, Image.Resampling.BICUBIC), {"scale": scale, "jpeg_quality": quality}, _stay


def _tilt(image, rng):
    angle = round(rng.choice((-1, 1)) * rng.uniform(4.0, 8.0), 2)
    turned = image.rotate(angle, Image.Resampling.BICUBIC, expand=True, fillcolor=(126, 120, 112))
    a, (cx, cy), (nx, ny) = math.radians(angle), (image.width / 2, image.height / 2), (turned.width / 2, turned.height / 2)

    def move(x, y):
        x, y = x - cx, y - cy
        return nx + x * math.cos(a) + y * math.sin(a), ny - x * math.sin(a) + y * math.cos(a)
    return turned, {"degrees": angle}, move


def _photocopy(image, rng):
    """A copy of a copy: hard edges, dirt, streaks and a strip where the toner ran low."""
    contrast, specks = round(rng.uniform(1.9, 2.6), 2), rng.randint(900, 1700)
    grey = ImageOps.grayscale(image).filter(ImageFilter.GaussianBlur(1.1))
    # Around 210, not the page's average, or thin white letters on a dark band would vanish completely.
    grey = grey.point(lambda v: round(210 + (v - 210) * contrast)).filter(ImageFilter.GaussianBlur(0.6))
    faded, left, width = round(rng.uniform(0.45, 0.6), 2), rng.randrange(grey.width * 3 // 4), rng.randint(170, 300)
    strip = Image.new("L", grey.size, 0)
    ImageDraw.Draw(strip).rectangle((left, 0, left + width, grey.height), fill=round(255 * faded))
    grey = Image.composite(Image.new("L", grey.size, 255), grey, strip.filter(ImageFilter.GaussianBlur(40)))
    draw = ImageDraw.Draw(grey)
    for _ in range(specks):
        x, y, size = rng.randrange(grey.width), rng.randrange(grey.height), rng.choice((0, 0, 0, 1, 1, 2))
        draw.ellipse((x, y, x + size, y + size), fill=rng.randint(30, 150))
    for _ in range(3):  # scratches on the glass
        x = rng.randrange(grey.width)
        draw.line((x, 0, x + rng.randint(-8, 8), grey.height), fill=rng.randint(130, 180), width=1)
    draw.rectangle((0, 0, rng.randint(8, 13), grey.height), fill=60)  # a dark edge
    return grey.convert("RGB"), {"contrast": contrast, "specks": specks, "faded": faded}, _stay


def _shadow(image, rng):
    darkest, angle = rng.randint(75, 110), rng.randint(0, 359)
    ramp = Image.linear_gradient("L").rotate(angle, Image.Resampling.BILINEAR).crop((40, 40, 216, 216))
    ramp = ImageOps.autocontrast(ramp).point(lambda v: darkest + v * (235 - darkest) // 255)
    ramp = ramp.resize(image.size, Image.Resampling.BICUBIC)
    # the edge of a hand or phone across one corner
    hand = Image.new("L", image.size, 255)
    x, y = rng.randint(image.width // 3, image.width), rng.randint(image.height // 3, image.height)
    ImageDraw.Draw(hand).ellipse((x - 330, y - 330, x + 520, y + 600), fill=150)
    shade = ImageChops.multiply(ramp, hand.filter(ImageFilter.GaussianBlur(30)))
    warm = Image.merge("RGB", (shade, shade.point(lambda v: v * 98 // 100), shade.point(lambda v: v * 93 // 100)))
    photo = ImageChops.multiply(image, warm).filter(ImageFilter.GaussianBlur(0.8))
    # the grain of a phone camera in poor light
    grain = Image.frombytes("L", image.size, rng.randbytes(image.width * image.height)).filter(ImageFilter.GaussianBlur(0.7))
    grain = Image.merge("RGB", (grain,) * 3)
    return Image.blend(photo, grain, 0.07), {"darkest": darkest, "direction": angle}, _stay


def apply(name: str, image: Image.Image, rng):
    if name not in CONDITIONS:
        raise ValueError(f"unknown condition {name}")
    return globals()[f"_{name}"](image, rng)
