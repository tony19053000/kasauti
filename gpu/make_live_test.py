"""Pack the live test of the whole app: gpu/live_test.py, gpu/serve.py, the app as the public repository holds it, the unfamiliar
pages and five recorded practice calls. Expected values and recorded replies are never packed.

    .venv/bin/python gpu/make_live_test.py
    .venv/bin/python gpu/dry_run_live.py                 the same package with an invented Patram, no GPU
"""
import hashlib
import io
import json
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from evaluation import calls, dataset, methods  # noqa: E402
from evaluation.recordings import RecordedReader, Recordings  # noqa: E402
from evaluation.run_calls import pixel_hash  # noqa: E402
from gpu.make_batch import GET_BATCH  # noqa: E402

MINUTES = 40
APP = ("kasauti", "bundle", "web", "test_documents")
KEEP = {".py", ".json", ".jsonl", ".csv", ".png", ".jpg", ".jpeg", ".svg", ".html", ".css", ".js", ".md", ".txt", ".woff2", ".ico"}
SET_UP = '''
# 2 - The app in its own environment. If this fails, nothing slow has started yet.
import pathlib
sys.path.insert(0, '/tmp/batch')
import live_test
PACKAGE = pathlib.Path('/tmp/batch')
live_test.set_up_app(PACKAGE / 'app')
'''
RUN = f'''
# 4 - serve.py and the app as two processes, then the uploads. It stops by itself before the time limit.
live_test.run(PACKAGE, [sys.executable, '/tmp/batch/serve.py', '--model', MODEL_DIR, '--port', str(live_test.SERVE)],
              pathlib.Path('/kaggle/working/live_test_results.json'), STARTED + {MINUTES - 4} * 60, {{'revision': REVISION, 'versions': VERSIONS}})
'''


class Camera(RecordedReader):
    """The normal reader of the evaluation, which also keeps the picture of every call."""
    def _ask(self, image, prompt, max_tokens):
        reply = super()._ask(image, prompt, max_tokens)
        self.seen.append((image, self.used[-1]))
        return reply


def practice_calls() -> list[tuple]:
    """Two page readings (one of a tilted page), a number, a name spelled and a point, from the recorded practice pages."""
    recordings, wanted = Recordings.load(calls.RECORDINGS), {}
    for truth, item in dataset.load("dev"):
        reader = Camera(recordings)
        reader.seen = []
        methods.kasauti(item, reader)
        for image, record in reader.seen:
            prompt = record["prompt"]
            kind = "point" if prompt.startswith("Point") else "spelled name" if prompt.startswith("Spell") else \
                "number close-up" if "with the number written" in prompt else \
                {"dev-002": "page reading", "dev-013": "tilted page reading"}.get(truth["id"]) if record["max_new_tokens"] == 1100 else None
            if kind:
                wanted.setdefault(kind, (kind, image, record))
    return list(wanted.values())


def package() -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as target:
        def add(name, data): target.writestr(zipfile.ZipInfo(name), data)
        for path in sorted(p for folder in APP for p in (ROOT / folder).rglob("*") if p.is_file()):
            place = path.relative_to(ROOT)
            if any(part.startswith((".", "__pycache__")) for part in place.parts) or "unfamiliar" in place.parts or place.parts[:2] == ("bundle", "calls"):
                continue
            if path.suffix not in KEEP:
                print("left out:", place)
                continue
            add(f"app/{place}", path.read_bytes())
        for name in ("requirements.txt", "setup.sh", "run.sh"):
            add(f"app/{name}", (ROOT / name).read_bytes())
        for name in ("serve.py", "live_test.py"):
            add(name, (ROOT / "gpu" / name).read_bytes())
        pages = [p for p in sorted((ROOT / "test_documents/unfamiliar").iterdir()) if p.suffix in (".png", ".jpg")]
        for page in pages:
            add(f"pages/{page.name}", page.read_bytes())
        asked = []
        for kind, image, record in practice_calls():
            assert pixel_hash(image) == record["image"]
            png = io.BytesIO()
            image.save(png, "PNG")
            add(f"dev/{record['call']}.png", png.getvalue())
            asked.append({"call": record["call"], "kind": kind, "file": f"{record['call']}.png", "prompt": record["prompt"],
                          "max_new_tokens": record["max_new_tokens"]})
        add("dev/calls.json", json.dumps(asked, ensure_ascii=False))
    names = zipfile.ZipFile(out).namelist()
    assert not any("expected" in n or n.endswith(".env") or "recordings" in n for n in names)
    print(len(names), "files,", len(pages), "pages, practice calls:", [a["kind"] for a in asked])
    return out.getvalue()


def build(folder: Path) -> None:
    packed = package()
    digest = hashlib.sha256(packed).hexdigest()
    slug = f"kasauti-batch-live-test-{digest[:8]}"
    load = (ROOT / "gpu/patram_load.py").read_text(encoding="utf-8")
    prepare, found, _ = load.partition("\nfrom transformers import AutoModelForImageTextToText")
    assert found and "MODEL_DIR = copy_to_local" in prepare and "transformers==4.57.6" in prepare  # the model is loaded by serve.py only
    cells = [GET_BATCH.format(embedded="", digest=digest), SET_UP, prepare, RUN]
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{slug}.bin").write_bytes(packed)
    (folder / "live_test.ipynb").write_text(json.dumps({"nbformat": 4, "nbformat_minor": 5, "metadata": {
        "kernelspec": {"name": "python3", "display_name": "Python 3", "language": "python"},
        "kasauti": {"minutes": MINUTES, "dataset": slug}}, "cells": [
        {"cell_type": "code", "id": f"cell{n}", "metadata": {}, "execution_count": None, "outputs": [],
         "source": text.strip("\n").splitlines(keepends=True)} for n, text in enumerate(cells, 1)]}), encoding="utf-8")
    print(f"gpu/kaggle_run.py upload {folder / slug}.bin  ({len(packed) / 1e6:.1f} MB)")
    print(f"gpu/kaggle_run.py push {folder / 'live_test.ipynb'} patram-live-test\ngpu/kaggle_run.py fetch patram-live-test live_test_results.json gpu")


if __name__ == "__main__":
    build(ROOT / "gpu/batches")
