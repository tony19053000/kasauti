"""Works out the new final test again from Patram's saved replies. No GPU and no downloads are needed.

    .venv/bin/python evaluation/new_final/reproduce.py            all numbers, compared with the saved ones
    .venv/bin/python evaluation/new_final/reproduce.py --plan     also the table of the fixed plan, version 1 against version 2
    .venv/bin/python evaluation/new_final/reproduce.py --save     also writes result/after_the_verdict.json again

The pages, truth, scorer and measures are the ones that were fixed before the test (PLAN.md). The engine must be the one that
was locked before anybody read a reply (FROZEN.json). Version 2 and Patram alone are worked out again. For version 1 the
saved numbers are used. If anything is not the same, this stops and shows no result.
"""
import argparse
import hashlib
import io
import json
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
RESULT = HERE / "result"
AFTER = RESULT / "after_the_verdict.json"
PARTS = 4
NOTE = ("Looked at after the verdict, with the same scorer. It is not part of the rule. patram_alone: every value Patram reads is accepted. "
        "handwritten_numbers: only the marks, totals and roll numbers written by hand, version 2. "
        "not_clearly_right: the values that version 2 accepted and that are counted in the worst case.")


class Stop(RuntimeError):
    """The numbers must not be shown as the result."""


def changed_files(root: Path = ROOT, frozen: Path = HERE / "FROZEN.json") -> list[str]:
    files = json.loads(frozen.read_text(encoding="utf-8"))["files"]
    new = {p.relative_to(root).as_posix() for p in (root / "kasauti").glob("*.py")} - set(files)
    return sorted(new | {name for name, digest in files.items()
                         if not (root / name).is_file() or hashlib.sha256((root / name).read_bytes()).hexdigest() != digest})


def check_files() -> None:
    import setup_copy
    with redirect_stdout(io.StringIO()):
        setup_copy.check_pages()  # every file that PLAN.md lists
    if moved := changed_files():
        raise Stop("these files are not the ones of the test, so their numbers would not be its result: " + ", ".join(moved[:6]))


def set_up(dest: Path) -> None:
    """The same folders as in the test: this engine with the new pages, the scorer of this test and its replies."""
    shutil.copytree(ROOT / "kasauti", dest / "kasauti", ignore=shutil.ignore_patterns("__pycache__"))
    (dest / "evaluation" / "data").mkdir(parents=True)
    for file in [*(ROOT / "evaluation").glob("*.py"), *(HERE / "scorer").glob("*.py")]:  # the scorer comes last and replaces the other one
        shutil.copyfile(file, dest / "evaluation" / file.name)
    for split in ("final", "handwriting"):
        (dest / "evaluation" / "data" / split).symlink_to(HERE / "data" / split, target_is_directory=True)
    for name in ("recordings", "ocr_recordings"):
        (dest / "evaluation" / name).symlink_to(HERE / name, target_is_directory=True)


def score_part(root: Path, part: int) -> dict:
    """Every PARTS-th page. Runs in a process of its own, because it imports the copy in root."""
    sys.path.insert(0, str(root))
    from evaluation import dataset, methods, scoring
    from evaluation.recordings import Recordings
    import measure

    pages, load, score = {}, dataset.load, scoring.score_document
    kept, alone, by_hand, readings = [], [], [], []

    def load_part(split):
        pages[split] = pages.get(split) or load(split)[part::PARTS]
        return pages[split]

    def handwritten(truth, values):
        """Of the numbers written by hand: how many are accepted and right, accepted, and on the page. The scorer's own matching."""
        ids = {v["id"] for v in truth["values"] if v["id"].startswith("part") or v["id"] in ("total", "roll_number")}
        taken = [p.result for v, p in zip(values, scoring.pair_up(values, truth["values"], truth["page_text"])) if p.truth in ids and v["status"] == "accept"]
        return {"right": taken.count("right"), "accepted": len(taken), "written": len(ids)}

    def watched(truth, outcome):
        found = score(truth, outcome)
        for value, pair in zip(outcome.values, scoring.pair_up(outcome.values, truth["values"], truth["page_text"])):  # for audit/count.py
            readings.append({"page": truth["id"]} | {k: value[k] for k in ("key", "label", "value", "quote", "status")} | {"scored": pair.result, "truth": pair.truth})
        if truth["split"] == "handwriting":
            by_hand.append({"id": truth["id"], "new_layout": truth["new_layout"]} | handwritten(truth, outcome.values))
        kept.extend({"page": truth["id"]} | {k: d[k] for k in ("label", "read", "printed", "result")}
                    for d in found.details if d["status"] == "accept" and not d.get("no_printed_label"))
        return found

    with patch.object(dataset, "load", load_part), patch.object(scoring, "score_document", watched):
        rows = measure.one_engine(root, False)
    recordings = Recordings.load(root / "evaluation" / "recordings")
    for split, documents in pages.items():
        for truth, item in documents:
            outcome = methods.run("patram_alone", item, recordings)
            if [(v["key"], v["value"]) for v in outcome.values] != [(r["key"], r["value"]) for r in readings if r["page"] == truth["id"]]:
                raise Stop(f"{truth['id']}: Patram alone and Kasauti do not hand over the same values")
            s = score(truth, outcome)
            alone.append({"id": truth["id"], "split": split, "new_layout": truth.get("new_layout"), "accepted": s.accepted, "wrong_best": s.surely_wrong,
                          "accepted_labelled": s.right + s.wrong + s.partial, "labelled": s.printed})
            # Kasauti again, as if nobody had given a typed results file. For audit/count.py. A close-up that this way needs and that was
            # never recorded gives no second reading, and it is counted.
            missing = []
            without = methods.run("without_typed_file", item, recordings, wanted=missing).values if item.typed else outcome.values
            mine = [r for r in readings if r["page"] == truth["id"]]
            if [(v["key"], v["value"]) for v in without] != [(r["key"], r["value"]) for r in mine]:
                raise Stop(f"{truth['id']}: without the typed file, Kasauti does not hand over the same values")
            for r, v in zip(mine, without):
                r |= {"typed_file": bool(item.typed), "status_without_file": v["status"] if item.typed else r["status"], "replies_missing_without_file": len(missing)}
    return {"v2": rows, "patram_alone": alone, "not_clearly_right": kept, "handwritten_numbers": by_hand, "readings": readings}


def saved_pages(version: str) -> list[dict]:
    return json.loads((RESULT / f"{version}_pages.json").read_text(encoding="utf-8"))


def run_again() -> dict:
    with tempfile.TemporaryDirectory(prefix="kasauti_new_final_") as folder:
        root = Path(folder)
        set_up(root)

        def one(part):
            done = subprocess.run([sys.executable, "-B", str(Path(__file__).resolve()), "--part", str(part), "--root", str(root)], capture_output=True, text=True)
            if done.returncode:
                raise Stop(f"part {part} failed: {(done.stderr or done.stdout).strip()[-600:]}")
            return json.loads(done.stdout)
        with ThreadPoolExecutor(PARTS) as pool:
            parts = list(pool.map(one, range(PARTS)))
    # Back in the order of the saved pages, because the 95% ranges depend on it.
    order = {page["id"]: n for n, page in enumerate(saved_pages("v2"))}
    return {name: sorted((row for p in parts for row in p[name]), key=lambda r: order[r.get("id") or r["page"]]) for name in parts[0]}


def differences(now: list[dict], saved: list[dict]) -> list[str]:
    """The pages on which two lists of numbers are not the same."""
    a, b = ({r["id"]: r for r in rows} for rows in (now, saved))
    return sorted(i for i in a.keys() | b.keys() if a.get(i) != b.get(i))


def comparison(v1: list[dict], v2: list[dict]) -> str:
    """The table and the verdict, printed by the unchanged measure.py from these rows."""
    import measure
    out = io.StringIO()
    with tempfile.TemporaryDirectory(prefix="kasauti_new_final_") as folder:
        for name, rows in (("v1", v1), ("v2", v2)):
            (Path(folder) / f"{name}_pages.json").write_text(json.dumps(rows), encoding="utf-8")
        with patch.object(measure.subprocess, "run"), patch.object(sys, "argv", ["measure.py", folder]), redirect_stdout(out):
            measure.main()
    return out.getvalue()


def summary(v2: list[dict], misread: str) -> str:
    def total(rows, *keys):
        return sum(r[k] for r in rows for k in keys)

    def of(a, b):
        return f"{a:,} of {b:,} ({a / b:.1%})"

    good = [r for r in v2 if r["correct"]]
    new = [r for r in v2 if r["new_layout"]]
    named, planted = ("named_check", "named_no_check"), ("of_check", "of_no_check")
    lines = [("Labelled values accepted; a person checks the rest", of(total(v2, "accepted_labelled"), total(v2, "labelled"))),
             ("Planted mistakes named", of(total(v2, *named), total(v2, *planted))),
             ("  on layouts it had never seen", of(total(new, *named), total(new, *planted))),
             ("Correct pages with a false problem", of(total(good, "alarm_shown"), len(good))),
             ("Wrong totals accepted: read rightly, the wrong sum not noticed", of(total(v2, "wrong_totals_accepted"), total(v2, "wrong_totals")))]
    return "\n".join([f"THE RESULT OF KASAUTI (version 2): new final test, {len(v2)} pages, run once on December 24, 2026", "", "MISREAD VALUES", misread,
                      "", "THE PRICE AND THE WEAK SIDE", *(f"  {name:<64}{value}" for name, value in lines), "  No shop receipts were in this test."])


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--save", action="store_true")
    parser.add_argument("--plan", action="store_true", help="also print the table of the fixed plan, version 1 against version 2")
    parser.add_argument("--part", type=int, help=argparse.SUPPRESS)
    parser.add_argument("--root", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.root:
        print(json.dumps(score_part(args.root, args.part), ensure_ascii=False))
        return 0
    try:
        check_files()
        now = run_again()
        if wrong := differences(now["v2"], saved_pages("v2")):
            raise Stop(f"version 2 does not give its saved numbers on {len(wrong)} pages, such as {', '.join(wrong[:5])}")
        table = comparison(saved_pages("v1"), now["v2"])
        if table != (RESULT / "comparison.txt").read_text(encoding="utf-8"):
            raise Stop("the comparison is not the saved one")
        after = json.dumps({"note": NOTE, "patram_alone": now["patram_alone"], **{k: now[k] for k in ("handwritten_numbers", "not_clearly_right")}}, ensure_ascii=False, indent=1) + "\n"
        if args.save:
            AFTER.write_text(after, encoding="utf-8")
        elif AFTER.read_text(encoding="utf-8") != after:
            raise Stop("Patram alone, or the list of values that are not clearly right, is not the saved one")
        from audit import count
        audit = count.count_again(now["readings"])
        count.check_saved(audit)
    except (Stop, SystemExit) as error:
        print(f"NO RESULT. {error}")
        return 2
    print(summary(now["v2"], count.summary(audit)))
    print("\nWorked out again just now, and the same as the saved result on every page.\n"
          "By the plan fixed before the test, version 2 replaces version 1. Its table, with the scorer's worst case: --plan, or evaluation/new_final/README.md.")
    if args.plan:
        print(table, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
