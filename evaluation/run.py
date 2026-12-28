"""Scores every method on the OLD sets from the recorded Patram replies. No GPU is needed.

The result of Kasauti is the new final test: python evaluation/new_final/reproduce.py. The pages here were used to improve
version 2, so its numbers on them are practice. The real result of version 1 on them is in results/version1/.

    python evaluation/run.py                  every set whose replies are complete, and which sets are missing
    python evaluation/run.py --split final    one set only, with all details
    python evaluation/run.py --self-test      tests this program with SIMULATED replies; never a result

A method is reported only if every reply it needs is there and up to date. The others are listed as missing.
"""
import argparse
import hashlib
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from evaluation import build_set, calls, cord, dataset, fingerprint, methods, ocr_words, simulate  # noqa: E402
from evaluation.methods import NAMES  # noqa: E402
from evaluation.recordings import REVISION, MissingReply, RecordingError, Recordings  # noqa: E402
from evaluation import chart  # noqa: E402
from evaluation.scoring import score_document, summarise  # noqa: E402

HERE = Path(__file__).resolve().parent
RESULTS = HERE / "results"
SELF_TEST = HERE / "self_test"
MAIN = [n for n in NAMES if not n.startswith("without_")]
# Which ability each number is about. If a method does not have it, the number is left out and shown as "-".
ABOUT = {
    "accept": ("wrong_among_accepted", "wrong_among_accepted_best_case", "accepted_wrong", "accepted_partial", "accepted_ambiguous", "accepted_not_judged", "accepted_copied_not_listed",
               "accepted_ambiguous_surely_wrong", "accepted_unmatched_on_page", "accepted_not_on_page", "accepted_of_printed",
               "no_label_accepted", "no_label_wrong_among_accepted",
               "correct_documents_with_nothing_accepted"),
    "alarm": ("problems_caught", "problems_caught_with_evidence", "problems_caught_with_matching_check",
              "problems_caught_without_matching_check", "problems_by_type", "correct_documents_flagged",
              "flagged_after_a_misreading", "alarms_in_the_wrong_place"),
    "fix": ("helpful_suggestions", "harmful_suggestions"),
    "read": ("no_label_found", "values_read", "values_read_wrong", "printed_values_missed", "ambiguous_readings"),
}


def summary(method: str, scores, intervals=True) -> dict:
    found = summarise(scores, intervals)
    for ability in methods.EVERYTHING - methods.ABILITIES.get(method, methods.EVERYTHING):
        found |= dict.fromkeys(ABOUT[ability])
    return found


def groups(truth) -> list[tuple[str, str]]:
    held_out = build_set.HELD_OUT.get(truth["type"]) == truth.get("layout")
    return [("type", truth["type"]), ("condition", truth["condition"]["name"]),
            ("instruction to the AI", "yes" if truth.get("instruction_to_ai") else "no"),
            ("layout", "never seen in development" if held_out else "also in development"),
            ("handwriting", truth["handwriting"] if truth["handwriting"] != "none" else
             "font only" if any(v.get("handwriting_font") for v in truth["values"]) else "none")]


def code_hash() -> str:
    """One hash for the engine, matcher, scoring, methods and prompts together."""
    return hashlib.sha256(json.dumps(fingerprint.code(ROOT), sort_keys=True).encode()).hexdigest()


PROCESSES, MANY = 4, 40  # fewer pages than MANY are quicker without the other processes
_shared = None  # documents and recordings, for the other processes


def score_methods(document, recordings: Recordings) -> dict:
    """The score of every method on one document, or None if a reply is missing."""
    truth, item = document
    scores = {}
    for method in NAMES:
        try:
            scores[method] = score_document(truth, methods.run(method, item, recordings))
        except MissingReply:
            scores[method] = None
    return scores


def _score_page(number: int) -> dict:
    documents, recordings = _shared
    return score_methods(documents[number], recordings)


def on_every_page(work, documents, recordings: Recordings) -> list:
    """work(number of the page) for all pages, in several processes if there are many. The pages do not depend on each other."""
    global _shared
    _shared = documents, recordings
    try:
        if len(documents) < MANY:
            return list(map(work, range(len(documents))))
        with ProcessPoolExecutor(PROCESSES, get_context("fork")) as pool:
            return list(pool.map(work, range(len(documents))))
    finally:
        _shared = None


def evaluate(split: str, documents, recordings: Recordings) -> dict:
    found = on_every_page(_score_page, documents, recordings)
    # method: pages without a usable reply
    missing = {m: count for m in NAMES if (count := sum(page[m] is None for page in found))}
    scores = {m: [page[m] for page in found] for m in NAMES if m not in missing}
    grouped: dict[str, dict[str, dict[str, list]]] = {}
    details = []
    for n, (truth, _) in enumerate(documents):
        for method, all_scores in scores.items():
            score = all_scores[n]
            for kind, name in groups(truth):
                grouped.setdefault(kind, {}).setdefault(name, {}).setdefault(method, []).append(score)
            if method in ("kasauti", "patram_alone", "patram_asked"):
                details.append({"document": truth["id"], "method": method, "failed": score.failed, "alarm": score.alarm,
                                "problems": score.problems, "not_right": score.details, "copied_not_listed": score.copied}
                               | ({"missed": score.missed} if method == "patram_alone" else {}))
    return {
        "simulated": recordings.simulated, "split": split, "documents": len(documents),
        "model_revision": "SIMULATED" if recordings.simulated else REVISION, "versions": recordings.versions,
        "engine_code": code_hash(), "replies": recordings.digest(), "ocr_words": ocr_words.digest(split),
        "hashes": {"set": fingerprint.of_set(split)} | fingerprint.code(ROOT),
        "changed_since_frozen": fingerprint.changes(ROOT),
        "missing_methods": missing,
        "methods": {m: summary(m, s) for m, s in scores.items()},
        "breakdown": {kind: {name: {m: summary(m, s, intervals=False) for m, s in by.items()} for name, by in sorted(names.items())}
                      for kind, names in grouped.items()},
        "details": details,
    }


# --- printing ---

def percent(part: dict | None, short=False) -> str:
    if part is None or part["share"] is None:
        return "-"
    text = f"{part['share']:.1%} ({part['count']}/{part['of']})"
    if part.get("interval95") and not short:
        low, high = part["interval95"]
        text += f" [{low:.0%}-{high:.0%}]" if high - low > 0.05 else f" [{low:.1%}-{high:.1%}]"
    return text


def table(title: str, head: list[str], rows: list[list[str]], simulated: bool) -> None:
    widths = [max(len(str(r[i])) for r in [head, *rows]) for i in range(len(head))]
    print(f"\n{'*** SIMULATED, NOT A RESULT *** ' if simulated else ''}{title}")
    for row in (head, ["-" * w for w in widths], *rows):
        print("  ".join(str(cell).ljust(w) for cell, w in zip(row, widths)).rstrip())


def number(value) -> str:
    return "-" if value is None else str(value)


def worst_and_best(s: dict) -> str:
    """The worst case first, because that is the headline."""
    worst, best = s["wrong_among_accepted"], s["wrong_among_accepted_best_case"]
    if worst is None or worst["share"] is None or worst["count"] == best["count"]:
        return percent(worst)
    return f"{percent(worst)}, best case {best['share']:.1%} ({best['count']})"


PRACTICE = "FIRST TEST, later used for improving version 2: not a result for version 2"
SETS = {"final": f"Made-up pages, {PRACTICE}", "cord_final": f"Public receipts, {PRACTICE}",
        "handwriting": f"Real handwritten digits on made-up sheets, {PRACTICE}", "dev": "Made-up pages, DEVELOPMENT: used while building, not a result",
        "cord_dev": "Public receipts, DEVELOPMENT: used while building, not a result"}
NOT_DRAWN = {"patram_repeated"}  # the weaker way to repeat; it is in the tables
OCR_ONLY = {"typed_file_only", "ocr_alone", "ocr"}


def show_summary(result: dict) -> None:
    """The few numbers that matter, one row for each method."""
    found, planted = result["methods"], any(m["problems_by_type"] for m in result["methods"].values() if m["problems_by_type"])
    names = [n for n in MAIN if n in found]
    table(f"{SETS[result['split']]}: {result['documents']} documents",
          ["Method", "Wrong among accepted [95% range]", "Accepted of all labelled values", "Mistakes caught: has a check",
           "Mistakes caught: no check", "False alarms on correct pages"],
          [[NAMES[n], percent(s["wrong_among_accepted"]), percent(s["accepted_of_printed"], True),
            percent(s["problems_caught_with_matching_check"], True), percent(s["problems_caught_without_matching_check"], True),
            percent(s["correct_documents_flagged"], True)] for n in names for s in (found[n],)], result["simulated"])
    if not planted:
        print("No mistakes were planted in this set, so none can be caught.")
    show_unlabelled(result)
    for method, count in result["missing_methods"].items():
        if method in MAIN:
            print(f"Not reported: {NAMES[method]}, because replies are missing for {count} of {result['documents']} pages.")


def show_unlabelled(result: dict) -> None:
    found = result["methods"]
    table("Counted apart: printed values that have no label beside them, such as the issuer's name",
          ["Method", "Found", "Accepted", "Wrong among accepted"],
          [[NAMES[n], percent(found[n]["no_label_found"], True), percent(found[n]["no_label_accepted"], True),
            percent(found[n]["no_label_wrong_among_accepted"])] for n in MAIN if n in found], result["simulated"])
    table("Left out of both right and wrong: accepted values that our list of answers does not hold",
          ["Method", "Copied correctly, but not in our list of answers", "Not judged (articles on public receipts)"],
          [[NAMES[n], number(found[n]["accepted_copied_not_listed"]), number(found[n]["accepted_not_judged"])] for n in MAIN if n in found],
          result["simulated"])


def show(result: dict) -> None:
    fake, found, missing = result["simulated"], result["methods"], result["missing_methods"]
    if result["changed_since_frozen"]:
        print("WARNING: not the frozen version: " + ", ".join(result["changed_since_frozen"]))
    if missing:
        print("NOT REPORTED, because Patram replies are missing or out of date:")
        for method, count in missing.items():
            print(f"  {NAMES[method]}: {count} of {result['documents']} pages")
    head = ["Method", "Wrong among accepted", "Accepted of all labelled", "Problems caught", "...with evidence", "...without a matching check",
            "Correct pages flagged", "Correct pages, nothing accepted", "Labelled values missed", "Fixes good/bad", "Calls", "Seconds"]

    def rows(names):
        for name in names:
            if name not in found:
                yield [NAMES[name], "replies missing"] + [""] * (len(head) - 2)
                continue
            s = found[name]
            fixes = "-" if s["helpful_suggestions"] is None else f"{s['helpful_suggestions']}/{s['harmful_suggestions']}"
            yield [NAMES[name], worst_and_best(s), percent(s["accepted_of_printed"], True),
                   percent(s["problems_caught"], True), percent(s["problems_caught_with_evidence"]),
                   percent(s["problems_caught_without_matching_check"], True), percent(s["correct_documents_flagged"]),
                   percent(s["correct_documents_with_nothing_accepted"], True), percent(s["printed_values_missed"], True), fixes,
                   s["calls_per_document"], s["seconds_per_document"]]

    source = "public photos of real receipts" if result["split"] in cord.SPLITS else "real handwritten digits on made-up sheets" if result["split"] == "handwriting" else "made-up pages"
    table(f"Methods on {result['documents']} documents ({result['split']}, {source})", head, list(rows(MAIN)), fake)
    table("Kasauti with one check switched off", head, list(rows(["kasauti", *(n for n in NAMES if n not in MAIN)])), fake)
    table("Accepted values that are not clearly right, and pages without an answer",
          ["Method", "Wrong", "Ambiguous", "...of them surely wrong", "No matching detail, text on page", "Text not on page",
           "Only part of a text", "Pages without an answer"],
          [[NAMES[n], *(number(found[n][k]) for k in (
              "accepted_wrong", "accepted_ambiguous", "accepted_ambiguous_surely_wrong", "accepted_unmatched_on_page",
              "accepted_not_on_page", "accepted_partial", "documents_without_an_answer"))] for n in MAIN if n in found], fake)

    show_unlabelled(result)

    def of(by, method, key):
        return percent((by.get(method) or {}).get(key), True)

    for kind, names in result["breakdown"].items():
        table(f"By {kind}", ["", "Pages", "Patram alone: wrong", "Kasauti: wrong", "Kasauti: accepted", "Caught, with evidence",
                             "Correct pages flagged"],
              [[name, next(iter(by.values()))["documents"], of(by, "patram_alone", "wrong_among_accepted"),
                of(by, "kasauti", "wrong_among_accepted"), of(by, "kasauti", "accepted_of_printed"),
                of(by, "kasauti", "problems_caught_with_evidence"), of(by, "kasauti", "correct_documents_flagged")]
               for name, by in names.items()], fake)
    caught = {n: found[n]["problems_by_type"] for n in ("kasauti", "patram_asked") if n in found}
    if caught:
        kinds = next(iter(caught.values()))
        table("Caught, by planted mistake", ["", "Evidence", "Matching check", "Kasauti", "Patram asked"],
              [[t, k["evidence"], k["matching_check"] or "none", percent(caught.get("kasauti", {}).get(t), True),
                percent(caught.get("patram_asked", {}).get(t), True)] for t, k in kinds.items()], fake)
    print("\n'Wrong among accepted' is the worst case: accepted values that are only partly right, or that could not be matched "
          "to one printed detail, count as wrong. '-' means the method cannot do this at all.")
    print("[a-b] is a 95% range that treats each document as one unit. Definitions and limits: evaluation/README.md")


def note_final_run(result: dict) -> None:
    """Every different engine that was ever scored on the final split stays visible."""
    log, line = RESULTS / "final_runs.jsonl", json.dumps({k: result[k] for k in ("split", "engine_code", "hashes", "replies", "ocr_words") if k in result})
    lines = log.read_text().splitlines() if log.exists() else []
    if line not in lines:
        log.write_text("\n".join([*lines, line]) + "\n")
    if (count := len({json.loads(x)["engine_code"] for x in {*lines, line}})) > 1:
        print(f"\nNOTE: {count} versions of the engine or the scoring have been scored on the older set 'final'. It is practice for all but the first of them.")


class Incomplete(RuntimeError):
    """This set has no complete Patram replies. The lines say what is missing."""


def _lacks_a_reply(number: int) -> bool:
    documents, recordings = _shared
    try:
        methods.run("kasauti", documents[number][1], recordings)
    except MissingReply:
        return True
    return False


def without_kasauti(documents, recordings: Recordings) -> int:
    """How many documents lack a reply that Kasauti needs. Quick, because it stops at the first one of each document."""
    return sum(on_every_page(_lacks_a_reply, documents, recordings))


def measure(split: str, recordings: Recordings, whole=False) -> dict:
    """The numbers of one set, or an error that says why there are none. whole: only if Kasauti has all of its replies."""
    if split in cord.SPLITS and cord.changed(split):
        raise dataset.DataError("the receipts or their labels are not the frozen ones")
    if split == "final" and (moved := build_set.frozen_problems()):
        raise dataset.DataError("the final-test files are not the frozen ones: " + ", ".join(moved[:5]))
    documents = dataset.load(split)
    if whole and (lost := without_kasauti(documents, recordings)):
        raise Incomplete(f"Patram's replies for Kasauti are missing for {lost} of {len(documents)} documents.")
    result = evaluate(split, documents, recordings)
    if not result or not result["methods"].keys() - OCR_ONLY:
        missing = calls.needed(documents, recordings)
        lines = [f"  {purpose}: {len(here)} calls, for {len({m[0] for m in here})} documents, such as {here[0][0]}"
                 for purpose in calls.ORDER if (here := [m for m in missing if m[1] == purpose])]
        raise Incomplete("\n".join([f"no Patram method has all its replies for the {split} split.", *lines]))
    if todo := ocr_words.missing(split, documents):  # Kasauti without its outside reader is not Kasauti
        raise dataset.DataError(todo)
    return result


def save(result: dict, folder: Path, name: str) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{name}.json").write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    drawing = chart.draw(result, SETS[result["split"]], {n: NAMES[n] for n in MAIN if n not in NOT_DRAWN})
    (folder / f"{name}.svg").write_text(drawing, encoding="utf-8")
    print(f"Saved to {(folder / name).relative_to(ROOT)}.json and .svg (the chart)")


def all_sets(recordings: Recordings) -> int:
    """Every set in which Kasauti itself has all of its replies."""
    absent = {}
    for split in SETS:
        try:
            result = measure(split, recordings, whole=True)
        except (dataset.DataError, Incomplete) as error:
            absent[split] = str(error).splitlines()[0]
            continue
        if result["changed_since_frozen"]:
            print("WARNING: not the frozen version: " + ", ".join(result["changed_since_frozen"]))
        show_summary(result)
        if split in ("final", "cord_final"):
            note_final_run(result)
        save(result, RESULTS, split)
    print("\nSETS THAT ARE MISSING:" if absent else "\nNo set is missing.")
    for split, why in absent.items():
        print(f"  {SETS[split]} ({split}): {why}")
    if len(absent) == len(SETS):
        print("NO RESULTS. Make the next list for the GPU with: python evaluation/calls.py")
        return 2
    print("\n'Wrong among accepted' counts every accepted value that is not clearly right. [a-b] is a 95% range that treats each "
          "document as one unit. '-' means the method cannot do this. Definitions and limits: evaluation/README.md")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--split", choices=dataset.SPLITS, help="only this set, with all details")
    parser.add_argument("--self-test", action="store_true", help="use SIMULATED replies on the development documents")
    args = parser.parse_args(argv)
    try:
        if args.self_test:
            documents = dataset.load("dev")
            result = evaluate("dev", documents, simulate.recordings_for(documents))
            show_summary(result)
            show(result)
            save(result, SELF_TEST, "SIMULATED_dev")
            return 0
        recordings = Recordings.load(calls.RECORDINGS)
        if recordings.simulated:
            raise RecordingError("evaluation/recordings holds SIMULATED replies. Only real ones belong there.")
        if not args.split:
            return all_sets(recordings)
        result = measure(args.split, recordings)
        show_summary(result)
        show(result)
        if args.split in ("final", "cord_final"):
            note_final_run(result)
        save(result, RESULTS, args.split)
    except Incomplete as error:
        print(f"NO RESULTS: {error}\nMake the next list for the GPU with: python evaluation/calls.py")
        return 2
    except (dataset.DataError, RecordingError) as error:
        print(f"NO RESULTS: {error}")
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
