"""Runs a batch of Patram calls next to the GPU. Copy this file there with the batch; it needs nothing else from Kasauti.

    from run_calls import run_batch
    run_batch('batch', 'replies.jsonl', ask, revision=REVISION, versions=VERSIONS, stop_after=11 * 3600)

ask(image, prompt, max_new_tokens, temperature, seed) must return a dict with
reply, cut_off, seconds, input_tokens and output_tokens. temperature 0 means do_sample=False.

It can be stopped at any time. Run it again with the same output file and it does only what is left.
"""
import hashlib
import json
import time
from pathlib import Path

from PIL import Image

ANSWER_KEYS = ("reply", "cut_off", "seconds", "input_tokens", "output_tokens")


def pixel_hash(image) -> str:
    """The same for the same picture, however the file was compressed."""
    image = image.convert("RGB")
    return hashlib.sha256(f"{image.width}x{image.height}:".encode() + image.tobytes()).hexdigest()


def finished_ids(path: Path) -> set[str]:
    """Calls already answered. A last line cut off by a crash is removed so it is asked again."""
    if not path.exists():
        return set()
    done, good = set(), []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            done.add(json.loads(line)["call"])
            good.append(line)
        except (ValueError, KeyError):
            print("Dropped a damaged line; that call will be asked again.")
    path.write_text("".join(line + "\n" for line in good), encoding="utf-8")
    return done


def run_batch(folder, output, ask, revision: str, versions: dict, stop_after: float | None = None) -> int:
    """Returns how many calls are still left."""
    folder, output, started = Path(folder), Path(output), time.monotonic()
    calls = [json.loads(line) for line in (folder / "calls.jsonl").read_text(encoding="utf-8").splitlines()]
    done = finished_ids(output)
    left = [c for c in calls if c["call"] not in done]
    print(f"{len(calls)} calls, {len(left)} left")
    with output.open("a", encoding="utf-8") as out:
        for n, call in enumerate(left):
            if stop_after and time.monotonic() - started > stop_after:
                print(f"Time limit reached. {len(left) - n} calls left.")
                return len(left) - n
            image = Image.open(folder / "images" / f"{call['image']}.png").convert("RGB")
            if pixel_hash(image) != call["image"]:
                raise ValueError(f"The image for call {call['call']} is not the one that was asked for.")
            answer = ask(image, call["prompt"], call["max_new_tokens"], call["temperature"], call["sample"])
            record = {k: call[k] for k in ("call", "image", "prompt", "max_new_tokens", "temperature", "sample")}
            record |= {k: answer[k] for k in ANSWER_KEYS}
            record |= {"revision": revision, "versions": versions,
                       "finished_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
            out.write(json.dumps(record, ensure_ascii=False) + "\n")
            out.flush()
            print(f"{n + 1}/{len(left)} {call['purpose']} {answer['seconds']} s")
    return 0
