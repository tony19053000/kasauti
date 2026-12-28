"""Hashes of everything that can change a number: the final set, the matcher, the scoring, the methods, the prompts and
the engine. They show THAT something changed since it was frozen. They cannot prove that nobody looked at the
final results before freezing, because whoever runs this can also freeze again.
"""
import hashlib
import json
from pathlib import Path

from evaluation import build_set, cord, methods
from kasauti import readers

FILES = {"engine": ("kasauti/*.py",), "matcher": ("evaluation/matcher.py",), "scoring": ("evaluation/scoring.py", "evaluation/labels.py"),
         "methods": ("evaluation/methods.py", "evaluation/recordings.py", "evaluation/ocr_baseline.py", "evaluation/ocr_words.py")}


def _digest(*parts: bytes) -> str:
    return hashlib.sha256(b"\0".join(parts)).hexdigest()


def code(root: Path = build_set.ROOT) -> dict[str, str]:
    found = {}
    for name, patterns in FILES.items():
        files = sorted(f for pattern in patterns for f in root.glob(pattern))
        found[name] = _digest(*(part for f in files for part in (f.name.encode(), f.read_bytes())))
    prompts = [readers.READ_PROMPT, readers.REGION_PROMPT, readers.REGION_KINDS, readers.SPELL_PROMPT, readers.POINT_PROMPT, methods.DIRECT_PROMPT, methods.DIRECT_TYPED,
               methods.DIRECT_TOKENS, methods.REPEATS, methods.REPEAT_TEMPERATURE]
    return found | {"prompts": _digest(json.dumps(prompts).encode())}


def of_set(split: str) -> str:
    if split in cord.SPLITS:
        return cord.digest(split)
    return _digest(json.dumps(build_set.file_hashes(build_set.DATA / split), sort_keys=True).encode())


def frozen() -> dict:
    return json.loads(build_set.FROZEN.read_text(encoding="utf-8")) if build_set.FROZEN.exists() else {}


def changes(root: Path = build_set.ROOT) -> list[str]:
    """The parts that are not the frozen ones."""
    before, now = frozen().get("code", {}), code(root)
    return [name for name in now if before.get(name) != now[name]]
