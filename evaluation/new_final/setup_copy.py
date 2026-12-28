"""Makes two private copies, version 1 and version 2, that hold the new pages in place of the old final test.

    python -B setup_copy.py DEST          DEST must not exist. Nothing outside DEST is written.

DEST/v1 is a copy of the main folder's engine and evaluation, DEST/v2 of version2/work. Both get the same frozen
scorer (scorer/), the new pages, and one shared folder for Patram's replies (DEST/recordings).
"""
import hashlib
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ENGINES = {"v1": HERE.parent.parent, "v2": HERE.parent / "work"}
NOT_COPIED = ("__pycache__", "recordings", "ocr_recordings", "calls", "results", "data", "contact_sheets", "self_test")


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check_pages() -> None:
    """Every file that PLAN.md lists must still be what it was."""
    listed = [line.split("  ", 1) for line in (HERE / "PLAN.md").read_text(encoding="utf-8").splitlines()
              if len(line) > 66 and line[64:66] == "  " and all(c in "0123456789abcdef" for c in line[:64])]
    moved = [name for digest, name in listed if not (HERE / name).is_file() or sha(HERE / name) != digest]
    if not listed or moved:
        raise SystemExit(f"STOP: {len(listed)} files are listed in PLAN.md; changed or missing: {moved[:8]}")
    print(f"{len(listed)} files are unchanged since PLAN.md was written.")


def main(dest: str) -> None:
    check_pages()
    dest = Path(dest).resolve()
    dest.mkdir(parents=True)
    (dest / "recordings").mkdir()
    python = [sys.executable, "-B"]
    for name, source in ENGINES.items():
        root = dest / name
        for part in ("kasauti", "evaluation"):
            shutil.copytree(source / part, root / part, ignore=shutil.ignore_patterns(*NOT_COPIED))
        for split in ("final", "handwriting"):
            shutil.copytree(HERE / "data" / split, root / "evaluation" / "data" / split)
        for file in ("scoring.py", "matcher.py", "labels.py"):
            shutil.copyfile(HERE / "scorer" / file, root / "evaluation" / file)
        (root / "evaluation" / "recordings").symlink_to(dest / "recordings", target_is_directory=True)
        subprocess.run([*python, "-c", "from evaluation import build_set; build_set.freeze()"], cwd=root, check=True)
    same_ocr = all(sha(dest / "v1" / f) == sha(dest / "v2" / f) for f in ("kasauti/ocr.py", "evaluation/ocr_words.py"))
    for name in ("v1",) if same_ocr else ("v1", "v2"):
        for split in ("final", "handwriting"):
            subprocess.run([*python, "evaluation/ocr_words.py", "--split", split], cwd=dest / name, check=True)
    if same_ocr:
        shutil.copytree(dest / "v1" / "evaluation" / "ocr_recordings", dest / "v2" / "evaluation" / "ocr_recordings")
    print(f"Ready: {dest}. In v1 and then in v2: python evaluation/calls.py --batch final (and --batch handwriting).")


if __name__ == "__main__":
    main(sys.argv[1])
