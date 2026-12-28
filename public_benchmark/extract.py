"""Unpacks the public CORD v2 test receipts. Needs pyarrow and pillow, which Kasauti itself does not need.

    python public_benchmark/extract.py

The first 20 receipts are for development, the other 80 are the final test. This was fixed before Patram read any of them.
Images are kept exactly as published. Source, licence and checksum: public_benchmark/README.md.
"""
import hashlib
import io
import json
from pathlib import Path

import pyarrow.parquet as pq
from PIL import Image

HERE = Path(__file__).resolve().parent
FILE = HERE / "cord_v2" / "test-00000-of-00001-9c204eb3f4e11791.parquet"
SHA256 = "51c65f1788faff392abe2a0b55b023eb23e9be551c509138eaa3a832514224e7"
DEV = 20


def main():
    if hashlib.sha256(FILE.read_bytes()).hexdigest() != SHA256:
        raise SystemExit("This is not the published CORD file.")
    truth = {"dev": [], "final": []}
    number = 0
    for batch in pq.ParquetFile(FILE).iter_batches(batch_size=10):
        for row in batch.to_pylist():
            split = "dev" if number < DEV else "final"
            data = row["image"]["bytes"]
            image = Image.open(io.BytesIO(data))
            folder = HERE / "cord_v2" / split
            folder.mkdir(exist_ok=True)
            name = f"receipt_{number:03d}.{image.format.lower()}"
            (folder / name).write_bytes(data)
            labels = json.loads(row["ground_truth"])
            truth[split].append({"file": name, "sha256": hashlib.sha256(data).hexdigest(), "size": image.size,
                                 "gt_parse": labels["gt_parse"], "valid_line": labels["valid_line"]})
            number += 1
    for split, items in truth.items():
        (HERE / "cord_v2" / f"{split}_truth.json").write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")
        print(split, len(items))


if __name__ == "__main__":
    main()
