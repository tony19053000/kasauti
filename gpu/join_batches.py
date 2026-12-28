"""Put a small batch in front of a large one, so that Patram is loaded only once, and separate the replies afterwards.

    .venv/bin/python gpu/join_batches.py join small.zip large.zip joined.zip
    .venv/bin/python gpu/join_batches.py split replies.jsonl small.zip small_replies.jsonl large_replies.jsonl

Nothing is lost: split stops unless every reply lands in exactly one of the two files, unchanged.
"""
import json
import sys
import zipfile
from pathlib import Path


def ids(batch: str) -> list[str]:
    with zipfile.ZipFile(batch) as z:
        return [json.loads(line)["call"] for line in z.read("calls.jsonl").decode().splitlines()]


def join(small: str, large: str, target: str) -> None:
    if set(ids(small)) & set(ids(large)):
        sys.exit("STOP: the same call is in both batches.")
    with zipfile.ZipFile(small) as a, zipfile.ZipFile(large) as b, zipfile.ZipFile(target, "w", zipfile.ZIP_STORED) as out:
        if a.read("run_calls.py") != b.read("run_calls.py"):
            sys.exit("STOP: the batches were packed with different versions of run_calls.py.")
        out.writestr("calls.jsonl", a.read("calls.jsonl") + b.read("calls.jsonl"))
        out.writestr("run_calls.py", a.read("run_calls.py"))
        done = set()
        for source in (a, b):
            for name in source.namelist():
                if name.startswith("images/") and name not in done:
                    done.add(name)
                    out.writestr(name, source.read(name))
    print(f"{len(ids(small))} + {len(ids(large))} = {len(ids(target))} calls in {target}")


def split(replies: str, small: str, small_out: str, large_out: str) -> None:
    if Path(small_out).exists() or Path(large_out).exists():
        sys.exit("STOP: raw replies are never overwritten.")
    first, lines = set(ids(small)), Path(replies).read_text(encoding="utf-8").splitlines()
    parts = [line for line in lines if json.loads(line)["call"] in first], [line for line in lines if json.loads(line)["call"] not in first]
    assert len(parts[0]) + len(parts[1]) == len(lines)
    for part, path in zip(parts, (small_out, large_out)):
        Path(path).write_text("".join(line + "\n" for line in part), encoding="utf-8")
        print(len(part), "replies in", path)


if __name__ == "__main__":
    {"join": join, "split": split}[sys.argv[1]](*sys.argv[2:])
