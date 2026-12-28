"""Draws pages of a PDF. Runs as a program of its own, so that a slow, huge or damaged file cannot harm the web app.

    worker.py look            small previews of all pages
    worker.py pages 1,3       these pages in full size

The PDF comes on standard input. Out come one line of JSON and then the pictures, one after the other. Nothing is written to disk.
Scripts are never run (this PDFium has no JavaScript), and links are only drawn, never opened. What a form was filled in with is drawn.
"""
import io
import json
import sys

MOST_PAGES = 50
DPI = 150                    # A4 gets 1240 x 1754 pixels
SHORTEST, LONGEST = 1240, 2400    # of the longer side, for a page that was typed
SCAN = 1000, 3500            # a scanned page keeps its own pixels if its longer side is within these
PREVIEW = 360
THINNEST = 1 / 20            # a page narrower than this is no document
MEMORY, SECONDS = 2 * 1024 ** 3, 40


class Refused(Exception):
    """The message is one of the codes in app.py."""


def limit() -> None:
    """A second guard. The web app also stops this process after a while."""
    try:
        import resource
        for what, most in ((resource.RLIMIT_AS, MEMORY), (resource.RLIMIT_CPU, SECONDS), (resource.RLIMIT_CORE, 0)):
            resource.setrlimit(what, (most, most))
    except (ImportError, ValueError, OSError):
        pass  # not every system has these limits


def open_pdf(data: bytes):
    import pypdfium2 as pdfium
    if b"%PDF-" not in data[:1024]:
        raise Refused("not_a_pdf")
    try:
        document = pdfium.PdfDocument(data)
        count = len(document)
    except pdfium.PdfiumError as error:
        # A sound file without any page is an "error" without an error code.
        raise Refused("password" if "password" in str(error).lower() else "no_pages" if error.err_code == 0 else "damaged") from None
    if not count:
        raise Refused("no_pages")
    if count > MOST_PAGES:
        raise Refused("too_many_pages")
    document.init_forms()
    return document


def scan_width(page, width: float, height: float) -> int | None:
    """How many pixels wide the picture is, if the page is one scanned picture. Then it is drawn pixel by pixel, not resized."""
    import pypdfium2.raw as raw
    pictures = list(page.get_objects(filter=[raw.FPDF_PAGEOBJ_IMAGE], max_depth=2))
    if len(pictures) != 1 or page.get_rotation():
        return None
    left, bottom, right, top = pictures[0].get_bounds()
    if right - left < 0.98 * width or top - bottom < 0.98 * height:
        return None
    pixels = pictures[0].get_px_size()
    fits = SCAN[0] <= max(pixels) and abs(pixels[0] * height - pixels[1] * width) <= 0.01 * pixels[0] * height
    return pixels[0] if fits else None


def draw(document, number: int, preview: bool):
    page = document[number]
    width, height = page.get_size()
    longer = max(width, height)
    if not longer > 0 or min(width, height) < THINNEST * longer:
        raise Refused("page_shape")
    if preview:
        scale = PREVIEW / longer
    elif scanned := scan_width(page, width, height):
        scale = min(scanned / width, SCAN[1] / longer)
    else:
        scale = min(max(DPI / 72, SHORTEST / longer), LONGEST / longer)
    return page.render(scale=scale * (1 - 1e-7)).to_pil().convert("RGB")  # a hair less, because the size is rounded up


def run(words: list[str], data: bytes) -> tuple[dict, list[bytes]]:
    document = open_pdf(data)
    preview = words[0] == "look"
    numbers = range(len(document)) if preview else [int(n) - 1 for n in words[1].split(",")]
    if any(not 0 <= n < len(document) for n in numbers):
        raise Refused("no_such_page")
    pages, pictures = [], []
    for n in numbers:
        image, out = draw(document, n, preview), io.BytesIO()
        image.save(out, *(("JPEG",) if preview else ("PNG",)), **({"quality": 80} if preview else {"compress_level": 3}))
        pictures.append(out.getvalue())
        pages.append({"number": n + 1, "width": image.width, "height": image.height, "bytes": len(pictures[-1])})
    return {"page_count": len(document), "pages": pages}, pictures


def main() -> None:
    limit()
    try:
        head, pictures = run(sys.argv[1:], sys.stdin.buffer.read())
    except Refused as refused:
        head, pictures = {"refused": str(refused)}, []
    except MemoryError:
        head, pictures = {"refused": "too_slow"}, []
    except Exception:  # damaged files raise many kinds of error
        head, pictures = {"refused": "damaged"}, []
    sys.stdout.buffer.write(json.dumps(head).encode() + b"\n" + b"".join(pictures))


if __name__ == "__main__":
    main()
