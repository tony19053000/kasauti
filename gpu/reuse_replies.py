"""Use replies of the prompt comparison again for the practice pages, instead of asking the same thing twice.

    .venv/bin/python gpu/reuse_replies.py            only shows what fits
    .venv/bin/python gpu/reuse_replies.py --save     writes evaluation/recordings/reused_from_prompt_compare.jsonl

A reply is taken only if picture, prompt, token limit, sample, temperature and model revision are exactly what the engine
asks now. The lines are copied unchanged.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from evaluation.recordings import REVISION, Call, Recordings  # noqa: E402
from gpu.plan_round import plan  # noqa: E402

SOURCE = ROOT / "gpu/prompt_compare_results.jsonl"
TARGET = ROOT / "evaluation/recordings/reused_from_prompt_compare.jsonl"
PRACTICE = ("dev", "samples", "cord_dev")


def fits(call: Call, r: dict) -> bool:
    return (call.image, call.prompt, call.max_new_tokens, call.sample, float(call.temperature), REVISION) == (
        r["image"], r["prompt"], r["max_new_tokens"], r["sample"], float(r["temperature"]), r["revision"])


if __name__ == "__main__":
    wanted = {call.id: (name, call) for name, _, call in plan(PRACTICE, ("read",))}
    lines = [line for line in SOURCE.read_text(encoding="utf-8").splitlines()
             if (r := json.loads(line))["call"] in wanted and fits(wanted[r["call"]][1], r)]
    print(f"{len(wanted)} readings are missing, {len(lines)} of them are in the prompt comparison")
    print(*sorted(wanted[json.loads(line)["call"]][0] for line in lines), sep=" ")
    if "--save" in sys.argv and lines:
        if TARGET.exists():
            sys.exit(f"STOP: {TARGET.name} already exists. Raw replies are never overwritten.")
        TARGET.write_text("".join(line + "\n" for line in lines), encoding="utf-8")
        print("Saved", TARGET.name, "- total replies now:", len(Recordings.load(TARGET.parent)))
