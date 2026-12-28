"""Packs only the first full-page readings ("read") of the new pages. Uses the unchanged functions of both versions.

    .venv/bin/python -B version2/new_final/gpu_run/pack_reads.py [--minutes 90]

It checks the hashes of PLAN.md, asks version 1 and version 2 which "read" calls they need, stops unless they are the
same, and then builds the notebook. Everything stays in this folder and in new_final/recordings. Only counts are printed.
"""
import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
NEW = HERE.parent
MAIN = NEW.parent.parent
ENGINES = {"v1": MAIN, "v2": MAIN / "version2/work"}
SPLITS = ("final", "handwriting")
NAME = "newreads"


def one_engine(root: Path, target: Path | None) -> None:
    sys.path.insert(0, str(root))
    from evaluation import calls, dataset
    from evaluation.recordings import Recordings
    documents = [d for split in SPLITS for d in dataset.load(split, NEW / "data")]
    todo = calls.needed(documents, Recordings(), ("read",))
    if target:
        calls.pack(todo, target)
    print(json.dumps({"pages": len(documents), "calls": [[name, purpose, c.id, c.image, c.max_new_tokens, c.sample, c.temperature,
          hashlib.sha256(c.prompt.encode()).hexdigest()] for name, purpose, c in todo]}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--minutes", type=int, default=90)
    parser.add_argument("--engine", choices=ENGINES)
    parser.add_argument("--pack", type=Path)
    a = parser.parse_args()
    if a.engine:
        one_engine(ENGINES[a.engine], a.pack)
        sys.exit()
    sys.path.insert(0, str(NEW))
    import setup_copy
    setup_copy.check_pages()
    packed, asked = HERE / f"{NAME}.zip", {}
    for name in ENGINES:
        extra = ["--pack", str(packed)] if name == "v1" else []
        done = subprocess.run([sys.executable, "-B", __file__, "--engine", name, *extra], capture_output=True, text=True, check=True)
        asked[name] = json.loads(done.stdout.splitlines()[-1])
    if asked["v1"] != asked["v2"]:
        packed.unlink()
        sys.exit("STOP: version 1 and version 2 do not ask the same read questions.")
    found = asked["v1"]["calls"]
    print(f"Same in v1 and v2: {asked['v1']['pages']} pages, {len(found)} calls, purposes {sorted({c[1] for c in found})}, "
          f"{len({c[7] for c in found})} prompt, token limits {sorted({c[4] for c in found})}")
    sys.path.insert(0, str(MAIN))
    from gpu import make_batch
    (NEW / "recordings").mkdir(exist_ok=True)
    make_batch.build(packed, a.minutes, HERE, NEW / "recordings")
    print("Use new_final/recordings as the target of the fetch command, not evaluation/recordings.")
