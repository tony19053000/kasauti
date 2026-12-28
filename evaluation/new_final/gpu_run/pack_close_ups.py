"""Packs the close-ups and points that version 1 and version 2 still need for the new pages (PLAN.md, step 2).

    .venv/bin/python -B version2/new_final/gpu_run/pack_close_ups.py DEST newclose1 --minutes 60 [--parts 2]

DEST was made by setup_copy.py. Each version works out its own calls with its own unchanged copy, in processes of its own.
A question that both need is asked once. New reply files in new_final/recordings are first copied to DEST/recordings.
Only counts are printed. If a worker fails, only the kind of error and its place are shown, never its text.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import traceback
import zipfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
NEW = HERE.parent
WORK = NEW.parent / "work"  # only its GPU tools are used here
SPLITS = ("final", "handwriting")
PURPOSES = ("read", "close_up", "point")
PROCESSES = 3


def worker(root: Path, shard: int, target: Path) -> None:
    sys.path.insert(0, str(root))
    from evaluation import calls, dataset
    from evaluation.recordings import Recordings
    documents = [d for split in SPLITS for d in dataset.load(split)]
    if any(item.ocr is None for _, item in documents):
        raise SystemExit(3)
    mine = documents[shard::PROCESSES]
    todo = calls.needed(mine, Recordings.load(calls.RECORDINGS), PURPOSES)
    calls.pack(todo, target)
    print(json.dumps({"pages": len(mine), "calls": len(todo)}))


def run_worker(dest: Path, engine: str, shard: int, target: Path) -> int:
    done = subprocess.run([sys.executable, "-B", __file__, str(dest), "-", "--worker", engine, str(shard), str(target)],
                          capture_output=True, text=True, env=os.environ | {"OMP_NUM_THREADS": "1"})
    if done.returncode:
        sys.exit(f"STOP: {engine}, part {shard} failed with code {done.returncode}: {done.stderr.strip().splitlines()[-1:]}")
    return json.loads(done.stdout.splitlines()[-1])["pages"]


def main(dest: Path, name: str, minutes: int, parts: int) -> None:
    for file in sorted((NEW / "recordings").glob("*.jsonl")):
        copy = dest / "recordings" / file.name
        if not copy.exists():
            shutil.copyfile(file, copy)
        elif copy.read_bytes() != file.read_bytes():
            sys.exit(f"STOP: {file.name} is not the same in both places.")
    if {p.name for p in (dest / "recordings").glob("*.jsonl")} != {p.name for p in (NEW / "recordings").glob("*.jsonl")}:
        sys.exit("STOP: DEST/recordings holds other files than new_final/recordings.")
    sys.path.insert(0, str(WORK))
    from gpu import make_batch, plan_round

    with tempfile.TemporaryDirectory() as folder:
        jobs = [(engine, shard, Path(folder) / f"{engine}_{shard}.zip") for shard in range(PROCESSES) for engine in ("v1", "v2")]
        with ThreadPoolExecutor(PROCESSES) as pool:
            pages = list(pool.map(lambda job: run_worker(dest, *job), jobs))
        found, wanted, pictures = {}, {"v1": {}, "v2": {}}, {}
        for engine, _, path in jobs:
            with zipfile.ZipFile(path) as z:
                for line in z.read("calls.jsonl").decode().splitlines():
                    if not line:
                        continue
                    call = json.loads(line)
                    wanted[engine][call["call"]] = call["purpose"]
                    old = found.setdefault(call["call"], call)
                    if old["max_new_tokens"] != call["max_new_tokens"]:
                        sys.exit("STOP: one question has two token limits.")
                    pictures[call["image"]] = path
        for engine in wanted:
            read = sum(n for n, job in zip(pages, jobs) if job[0] == engine)
            print(f"{engine}: {read} pages, {len(wanted[engine])} calls missing {dict(Counter(wanted[engine].values()))}")
        print(f"Asked by both: {len(wanted['v1'].keys() & wanted['v2'].keys())}. Together: {len(found)} "
              f"{dict(Counter(c['purpose'] for c in found.values()))}")
        if not found:
            print("Nothing is missing.")
            return
        todo = [(c["document"], c["purpose"], c) for c in found.values()]
        shares = plan_round.share(todo, parts)
        for letter, items in zip("ab", shares):
            stem = f"{name}{letter}" if len(shares) > 1 else name
            packed = HERE / f"{stem}.zip"
            with zipfile.ZipFile(packed, "w", zipfile.ZIP_STORED) as target:
                target.writestr("calls.jsonl", "".join(json.dumps(c, ensure_ascii=False) + "\n" for _, _, c in items))
                target.write(WORK / "evaluation/run_calls.py", "run_calls.py")
                for image in dict.fromkeys(c["image"] for _, _, c in items):
                    with zipfile.ZipFile(pictures[image]) as z:
                        target.writestr(f"images/{image}.png", z.read(f"images/{image}.png"))
            seconds = sum(plan_round.SECONDS[p] for _, p, _ in items)
            print(f"{packed.name}: {len(items)} calls, about {seconds / 60:.0f} minutes and 5 for loading")
            make_batch.build(packed, minutes, HERE, NEW / "recordings")
    print("Fetch into version2/new_final/recordings, not evaluation/recordings.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("dest", type=Path)
    parser.add_argument("name")
    parser.add_argument("--minutes", type=int, default=60)
    parser.add_argument("--parts", type=int, default=1, choices=(1, 2))
    parser.add_argument("--worker", nargs=3, help=argparse.SUPPRESS)
    a = parser.parse_args()
    if a.worker:
        try:
            worker(a.dest.resolve() / a.worker[0], int(a.worker[1]), Path(a.worker[2]))
        except Exception as error:
            place = traceback.extract_tb(error.__traceback__)[-1]
            sys.exit(f"{type(error).__name__} at {Path(place.filename).name}:{place.lineno}")
    else:
        main(a.dest.expanduser().resolve(), a.name, a.minutes, a.parts)
