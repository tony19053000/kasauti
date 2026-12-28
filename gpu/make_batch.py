"""Turn a packed evaluation batch into a notebook that records Patram's replies.

    .venv/bin/python gpu/make_batch.py evaluation/calls/dev_5.zip [--minutes 45] [--dataset]

Calls already answered in evaluation/recordings/ are left out, so after a stopped run just fetch, build and push again.
A small batch goes inside the notebook. A larger one (or --dataset) is saved as a .bin file for kaggle_run.py upload.
Nothing is sent anywhere by this program.
"""
import argparse
import base64
import hashlib
import io
import json
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from evaluation.recordings import Call, MissingReply, Recordings  # noqa: E402

EMBED_LIMIT = 1_000_000  # bytes of the finished notebook; 438 KB is known to work, more is untested

GET_BATCH = '''
# 1 - The batch: pictures, prompts and run_calls.py. Checked before anything slow starts.
import base64, hashlib, io, os, sys, time, traceback, zipfile
STARTED = time.time()
EMBEDDED = {embedded!r}
if EMBEDDED:
    packed = [base64.b64decode(EMBEDDED)]
else:
    packed = [open(os.path.join(d, f), 'rb').read() for d, _, fs in os.walk('/kaggle/input', followlinks=True) for f in fs if f == 'batch.bin']
packed = [p for p in packed if hashlib.sha256(p).hexdigest() == {digest!r}]
if not packed:
    raise RuntimeError('STOP: the right batch was not found. Attach its private dataset.')
zipfile.ZipFile(io.BytesIO(packed[0])).extractall('/tmp/batch')
'''
RUN = '''
# 3 - Ask. Every reply is saved at once. An error ends the asking but keeps the replies.
sys.path.insert(0, '/tmp/batch')
from run_calls import run_batch
try:
    left = run_batch('/tmp/batch', '/kaggle/working/{output}', ask, revision=REVISION, versions=VERSIONS,
                     stop_after=max(1, {seconds} - (time.time() - STARTED)))
    print('BATCH ENDED,', left, 'calls left')
except Exception:
    traceback.print_exc()
    print('BATCH STOPPED BY AN ERROR. The replies before it are saved.')
'''


def still_needed(batch: Path, recordings: Path) -> tuple[bytes, list[dict], int]:
    """The batch without the calls that already have a usable reply."""
    done = Recordings.load(recordings)
    with zipfile.ZipFile(batch) as source:
        calls = [json.loads(line) for line in source.read("calls.jsonl").decode().splitlines()]
        left = []
        for c in calls:
            try:
                done.find(Call(c["image"], c["prompt"], c["max_new_tokens"], c["sample"], c["temperature"]))
            except MissingReply:
                left.append(c)
        packed = io.BytesIO()
        with zipfile.ZipFile(packed, "w", zipfile.ZIP_STORED) as target:
            def add(name, data): target.writestr(zipfile.ZipInfo(name), data)  # fixed date: same batch, same hash
            add("calls.jsonl", "".join(json.dumps(c, ensure_ascii=False) + "\n" for c in left))
            add("run_calls.py", source.read("run_calls.py"))
            for image in dict.fromkeys(c["image"] for c in left):
                add(f"images/{image}.png", source.read(f"images/{image}.png"))
    return packed.getvalue(), left, len(calls)


def build(batch: Path, minutes: int, folder: Path, recordings: Path, dataset=False) -> Path:
    if not 15 <= minutes <= 700:
        sys.exit("STOP: choose 15 to 700 minutes. Kaggle allows 12 hours.")
    packed, left, total = still_needed(batch, recordings)
    if not left:
        sys.exit("Nothing is left: every call of this batch already has a reply.")
    number = 1
    while (recordings / f"{batch.stem}_{number}.jsonl").exists():
        number += 1
    output, digest = f"{batch.stem}_{number}.jsonl", hashlib.sha256(packed).hexdigest()
    # Stop early enough to finish the longest possible answer (12 tokens a second) and save the output.
    seconds = minutes * 60 - max(c["max_new_tokens"] for c in left) // 12 - 120
    slug = f"kasauti-batch-{batch.stem.replace('_', '-')}-{digest[:8]}"

    def notebook(embedded, needs):
        cells = [GET_BATCH.format(embedded=embedded, digest=digest), (ROOT / "gpu/patram_load.py").read_text(encoding="utf-8"),
                 RUN.format(output=output, seconds=seconds)]
        return json.dumps({"nbformat": 4, "nbformat_minor": 5, "metadata": {
            "kernelspec": {"name": "python3", "display_name": "Python 3", "language": "python"},
            "kasauti": {"minutes": minutes, "dataset": needs}}, "cells": [
            {"cell_type": "code", "id": f"cell{n}", "metadata": {}, "execution_count": None, "outputs": [],
             "source": text.strip("\n").splitlines(keepends=True)} for n, text in enumerate(cells, 1)]})

    text = notebook(base64.b64encode(packed).decode(), None)
    outside = dataset or len(text) > EMBED_LIMIT
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{Path(output).stem}.ipynb"
    print(f"{total} calls, {total - len(left)} already answered, {len(left)} to ask")
    if outside:
        text = notebook("", slug)
        (folder / f"{slug}.bin").write_bytes(packed)
        print(f"Upload first: gpu/kaggle_run.py upload {folder / slug}.bin  ({len(packed) / 1e6:.1f} MB)")
    path.write_text(text, encoding="utf-8")
    name = f"patram-{batch.stem.replace('_', '-')}"
    print(f"Wrote {path} ({len(text) / 1e6:.2f} MB). Asking stops after {seconds // 60} of {minutes} minutes.")
    print(f"Then: gpu/kaggle_run.py push {path} {name}\nThen: gpu/kaggle_run.py fetch {name} {output} evaluation/recordings")
    return path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("batch", type=Path)
    parser.add_argument("--minutes", type=int, default=45)
    parser.add_argument("--dataset", action="store_true")
    a = parser.parse_args()
    build(a.batch, a.minutes, ROOT / "gpu/batches", ROOT / "evaluation/recordings", a.dataset)
