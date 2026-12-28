"""Pack a comparison of page-reading prompts on practice pages. No expected answer is in the batch, and no final page is used.

    .venv/bin/python gpu/make_compare.py
    .venv/bin/python gpu/make_batch.py evaluation/calls/compare_prompts.zip --minutes 40
"""
import io
import json
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from evaluation import calls, cord, dataset  # noqa: E402
from evaluation.recordings import Call  # noqa: E402
from evaluation.run_calls import pixel_hash  # noqa: E402
from kasauti.readers import READ_TOKENS, RULES  # noqa: E402
from kasauti.straighten import level_copy  # noqa: E402

LIST = "List what is printed on this page, from top to bottom, one detail per line, as: label | value. If a line has no label, write only its text. "
CELLS = "In a table, give each number its own line, with the row and column in the label. "
ROWS = "In a table, write the heading row once, then each row on one line with its cells separated by |. "
TWICE = "If something is printed in two places, list it twice, each copied from its own place. "
SKIP = "Skip anything that is blurred or hidden. "
UNCLEAR = "If a value is blurred or hidden, write unclear once and go on to the next line. "
END = "Write nothing else."
PROMPTS = {"A": RULES + LIST + CELLS + TWICE + SKIP + END, "B": RULES + LIST + ROWS + TWICE + SKIP + END,
           "C": RULES + LIST + CELLS + TWICE + UNCLEAR + END}
LOOPED = [0, 1, 2, 3, 6, 8, 10, 11, 13, 15, 16, 17]  # receipts whose reading in round1b_1.jsonl was cut off
GOOD = [4, 5, 14, 19]
DEV = ["dev-009", "dev-013", "dev-017", "dev-021", "dev-024", "dev-002", "dev-005", "dev-006", "dev-007", "dev-022"]
BLURRED = {"1_certificate_problem.png": (160, 120), "3_marks_clear.png": (160, 120)}


def blurred() -> dict[str, Image.Image]:
    """The same very blurred pages as in the first probe."""
    import base64
    cells = json.loads((ROOT / "gpu/patram_kaggle.ipynb").read_text(encoding="utf-8"))["cells"]
    line = next(x for x in "".join(cells[8]["source"]).split("\n") if x.startswith("IMAGES = "))
    images, found = json.loads(line.removeprefix("IMAGES = ").replace("'", '"')), {}
    for name, sizes in BLURRED.items():
        page = Image.open(io.BytesIO(base64.b64decode(images[name]))).convert("RGB")
        for size in sizes:
            out = io.BytesIO()
            page.resize((size, size), Image.BILINEAR).resize(page.size, Image.BILINEAR).save(out, "JPEG", quality=60)
            found[f"{name.split('.')[0]}_{size}px"] = Image.open(io.BytesIO(out.getvalue())).convert("RGB")
    return found


def pages() -> dict[str, Image.Image]:
    receipts, dev = (dict((t["id"], i.document.image) for t, i in load) for load in (cord.load("cord_dev"), dataset.load("dev")))
    found = {f"receipt_{n:03}": receipts[f"receipt_{n:03}"] for n in LOOPED + GOOD} | {name: dev[name] for name in DEV}
    return {name: level_copy(image) for name, image in found.items()} | blurred()


if __name__ == "__main__":
    batch = [(name, "read", Call(pixel_hash(image), prompt, READ_TOKENS, picture=image))
             for name, image in pages().items() for prompt in PROMPTS.values()]
    calls.pack(batch, ROOT / "evaluation/calls/compare_prompts.zip")
    print(len(batch), "calls")
