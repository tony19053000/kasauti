"""The measures of PLAN.md for version 1 and version 2 on the new pages, and the rule of version2/README.md.

    python -B measure.py DEST                 DEST made by setup_copy.py, with real replies in DEST/recordings
    python -B measure.py DEST --simulated     only checks that this program runs; invented replies, NEVER a result
"""
import argparse
import hashlib
import json
import random
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
SPLITS = ("final", "handwriting")
RESAMPLES, SEED = 10000, 20261223


# --- inside one engine's copy ---

def one_engine(root: Path, simulated: bool) -> list[dict]:
    sys.path.insert(0, str(root))
    from evaluation import dataset, methods, ocr_words, simulate
    from evaluation.matcher import pair_up, same_meaning
    from evaluation.recordings import MissingReply, Recordings
    from evaluation.scoring import score_document
    from kasauti import tools

    for file in ("scoring.py", "matcher.py", "labels.py"):
        if (root / "evaluation" / file).read_bytes() != (HERE / "scorer" / file).read_bytes():
            raise SystemExit(f"STOP: {root}/evaluation/{file} is not the frozen scorer")
    documents = [(split, truth, item) for split in SPLITS for truth, item in dataset.load(split)]
    if without := sum(item.ocr is None for _, _, item in documents):
        raise SystemExit(f"STOP: {without} pages have no saved OCR words")
    if simulated:
        recordings = simulate.recordings_for([(truth, item) for _, truth, item in documents])
    else:
        recordings = Recordings.load(root / "evaluation" / "recordings")
        if recordings.simulated:
            raise SystemExit("STOP: the replies are simulated")

    rows, lost, real = [], [], methods.investigate
    for split, truth, item in documents:
        seen = {}

        def capture(document, reader, *args, **kwargs):
            seen["report"], seen["reader"] = real(document, reader, *args, **kwargs), reader
            return seen["report"]

        try:
            with patch.object(methods, "investigate", capture):
                outcome = methods.run("kasauti", item, recordings)
        except MissingReply:
            lost.append(truth["id"])
            continue
        # The same conversion for both versions, so that a change in methods.py cannot change the counting.
        findings = seen.get("report", {}).get("findings", [])
        fields = {f.key: f for f in seen["reader"].reading.fields} if seen and seen["reader"].reading else {}
        values, alarms = [], []
        for finding in findings:
            keys = finding["field_keys"]
            for key in keys:
                f = fields.get(key)
                text = f.value if f else finding["answer"]
                if not tools.unreadable(text):
                    values.append({"key": key, "label": f.label if f else finding["label"], "value": text,
                                   "quote": f.quote if f else None, "status": finding["status"]})
            doubts = {s["source"] for s in finding["steps"] if s["result"] == "disagrees" and s["tool"] in ("check_logic", "compare", "second_reader")}
            alarms += [{"keys": keys, "about": "typed_file" if source == "typed_file" else "page"} for source in sorted(doubts)]
        order = list(fields)
        values.sort(key=lambda v: order.index(v["key"]) if v["key"] in order else len(order))
        mine = methods.Outcome(values, alarms, [], outcome.calls, outcome.seconds, outcome.failed)
        score = score_document(truth, mine)

        # What the app shows (web/app.js): a problem that is only a corrected reading is called "misread", not a problem.
        problems = [f for f in findings if f["outcome"] == "problem"]
        causes: dict = {}
        for n, f in enumerate(problems):
            causes.setdefault(f.get("cause") or n, []).append(f)
        shown = []
        for group in causes.values():
            lead = next((f for f in group if f.get("suggestion")), group[0])
            suggestion = lead.get("suggestion")
            if not (suggestion and str(suggestion.get("target")) != "Typed file" and not lead.get("conflict")):
                shown += group

        pairs = pair_up(values, truth["values"], truth["page_text"])
        by_id = {v["id"]: v for v in truth["values"]}
        wrong_totals = {p["wrong_value"] for p in truth["problems"] if p.get("wrong_value")}
        passed = 0
        for total in wrong_totals:
            wanted = by_id[total]
            passed += any(read["status"] == "accept" and (pair.truth == total or pair.truth is None and same_meaning(
                wanted["kind"], wanted["text"], read["value"], wanted.get("meaning"), wanted.get("also", ())) == "right")
                for read, pair in zip(values, pairs))
        rows.append({
            "id": truth["id"], "split": split, "new_layout": truth.get("new_layout"), "correct": not truth["problems"],
            "accepted": score.accepted, "wrong_worst": score.surely_wrong + score.unclear, "wrong_best": score.surely_wrong,
            "accepted_labelled": score.right + score.wrong + score.partial, "labelled": score.printed,
            "named_check": sum(p["caught"] for p in score.problems if p["matching_check"] is not None),
            "named_no_check": sum(p["caught"] for p in score.problems if p["matching_check"] is None),
            "of_check": sum(p["matching_check"] is not None for p in score.problems),
            "of_no_check": sum(p["matching_check"] is None for p in score.problems),
            "alarm_shown": bool(shown), "alarm_shown_or_misread": bool(problems), "alarm_frozen_scoring": score.alarm,
            "wrong_totals": len(wrong_totals), "wrong_totals_accepted": passed, "failed": bool(score.failed)})
    if lost:
        raise SystemExit(f"STOP: replies are missing for {len(lost)} pages, such as {lost[:5]}")
    return rows


# --- the two versions beside each other ---

def numbers(rows: list[dict]) -> list[tuple[str, str]]:
    def total(key, keep=lambda r: True):
        return sum(r[key] for r in rows if keep(r))

    def share(a, b):
        return f"{a}/{b}" + (f" = {a / b:.2%}" if b else "")

    good = [r for r in rows if r["correct"]]
    count = lambda wanted: sum(map(wanted, good))  # noqa: E731
    return [
        ("Wrong among accepted, worst case", share(total("wrong_worst"), total("accepted"))),
        ("Wrong among accepted, best case", share(total("wrong_best"), total("accepted"))),
        ("Accepted, of labelled values", share(total("accepted_labelled"), total("labelled"))),
        ("Mistakes named, with a matching check", share(total("named_check"), total("of_check"))),
        ("Mistakes named, without a matching check", share(total("named_no_check"), total("of_no_check"))),
        ("Correct pages where the app says 'problem'", share(count(lambda r: r["alarm_shown"]), len(good))),
        ("... of those, only from a close-up", share(count(lambda r: r["alarm_shown"] and not r["alarm_frozen_scoring"]), len(good))),
        ("Correct pages with a problem or a 'misread' note", share(count(lambda r: r["alarm_shown_or_misread"]), len(good))),
        ("Correct pages flagged, as scoring.py counts", share(count(lambda r: r["alarm_frozen_scoring"]), len(good))),
        ("Wrong totals accepted", share(total("wrong_totals_accepted"), total("wrong_totals"))),
        ("Pages without an answer", share(total("failed"), len(rows))),
    ]


def gain(one: list[dict], two: list[dict], keys) -> tuple[int, int, int]:
    """Version 2 minus version 1, and its 95% interval over resampled pages."""
    old = {r["id"]: sum(r[k] for k in keys) for r in one}
    differences = [sum(r[k] for k in keys) - old[r["id"]] for r in two]
    rng = random.Random(SEED)
    sums = sorted(sum(rng.choices(differences, k=len(differences))) for _ in range(RESAMPLES))
    return sum(differences), sums[int(RESAMPLES * 0.025)], sums[int(RESAMPLES * 0.975) - 1]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("dest", type=Path)
    parser.add_argument("--simulated", action="store_true")
    parser.add_argument("--engine", help=argparse.SUPPRESS)
    args = parser.parse_args()
    dest = args.dest.resolve()
    if args.engine:
        rows = one_engine(dest / args.engine, args.simulated)
        (dest / f"{args.engine}{'_SIMULATED' if args.simulated else ''}_pages.json").write_text(json.dumps(rows, indent=1), encoding="utf-8")
        return
    found = {}
    for name in ("v1", "v2"):
        subprocess.run([sys.executable, "-B", str(Path(__file__).resolve()), str(dest), "--engine", name, *(["--simulated"] * args.simulated)], check=True)
        found[name] = json.loads((dest / f"{name}{'_SIMULATED' if args.simulated else ''}_pages.json").read_text(encoding="utf-8"))
    if args.simulated:
        print("*** SIMULATED REPLIES: this only shows that the program runs. NOT A RESULT. ***")
    groups = {"ALL PAGES (the rule uses these)": lambda r: True, "Printed": lambda r: r["split"] == "final",
              "Printed, new layouts": lambda r: r["split"] == "final" and r["new_layout"],
              "Printed, earlier layouts": lambda r: r["split"] == "final" and not r["new_layout"],
              "Handwritten digits": lambda r: r["split"] == "handwriting",
              "Handwritten, new layouts": lambda r: r["split"] == "handwriting" and r["new_layout"]}
    for title, keep in groups.items():
        print(f"\n{title}\n{'':<52}{'version 1':<22}version 2")
        for (label, a), (_, b) in zip(*(numbers([r for r in found[v] if keep(r)]) for v in ("v1", "v2"))):
            print(f"  {label:<50}{a:<22}{b}")

    one, two = found["v1"], found["v2"]
    accepted = gain(one, two, ("accepted_labelled",))
    named = gain(one, two, ("named_check", "named_no_check"))
    w1, a1, w2, a2 = (sum(r[k] for r in rows) for rows in (one, two) for k in ("wrong_worst", "accepted"))
    not_higher = w2 * a1 <= w1 * a2 if a2 else True
    clear = accepted[1] > 0 or named[1] > 0
    print(f"\nAccepted, version 2 minus version 1: {accepted[0]:+d} [95% {accepted[1]:+d} to {accepted[2]:+d}]")
    print(f"Mistakes named, version 2 minus version 1: {named[0]:+d} [95% {named[1]:+d} to {named[2]:+d}]")
    print(f"Clearly more of one of them: {'yes' if clear else 'no'}. Share of wrong accepted not higher: {'yes' if not_higher else 'no'}.")
    print(f"BY THE RULE: {'version 2 replaces version 1' if clear and not_higher else 'version 1 is submitted'}"
          + (" (SIMULATED, means nothing)" if args.simulated else ""))


if __name__ == "__main__":
    main()
