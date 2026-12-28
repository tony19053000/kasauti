"""What the recorded replies give on a practice set: every accept that is not clearly right, the values accepted only thanks to
partly unclear close-ups, the alarms, and why values went to review. It changes nothing.

    .venv/bin/python gpu/practice_report.py dev        or cord_dev
"""
import re
import sys
from collections import Counter
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from evaluation import calls, dataset, methods  # noqa: E402
from evaluation.recordings import MissingReply, Recordings  # noqa: E402
from evaluation.scoring import score_document, summarise  # noqa: E402

REASONS = (("could not be read again on its own", "confirmed, but no clear second reading alone"),
           ("not certain where on the page", "confirmed, but the place is not certain"),
           ("label of this value is not certain", "label not certain"), ("hard to read on the page", "reading or close-up unclear"),
           ("No problem was found", "nothing confirms it"))


def why(finding: dict) -> str:
    if finding["outcome"] == "problem":
        return "a check found a problem"
    return next((name for words, name in REASONS if words in finding["reason"]), "other: " + re.sub(r"[\"“'].*?[\"”']|\d[\d.,/-]*", "_", finding["reason"])[:90])


def main(split: str) -> None:
    if split not in ("dev", "cord_dev"):
        sys.exit("STOP: only practice pages.")
    recordings, real, reports = Recordings.load(calls.RECORDINGS), methods.investigate, []

    def watched(*args, **kw):
        reports.append(real(*args, **kw))
        return reports[-1]

    scores, reasons, by_mark, missing = {"on": [], "off": []}, Counter(), [], 0
    with patch.object(methods, "investigate", watched):
        for truth, item in dataset.load(split):
            reports.clear()  # a document that could not be read gives no report
            try:
                on = methods.run("kasauti", item, recordings)
                findings = reports[-1]["findings"] if reports else []
                outcomes = {"on": on, "off": methods.run("without_partly_unclear", item, recordings)}
            except MissingReply:
                missing += 1
                print(truth["id"], "NOT COUNTED: replies are missing")
                continue
            for way, outcome in outcomes.items():
                scores[way].append(score_document(truth, outcome))
            for finding in findings:
                if finding["status"] != "accept" and finding["field_keys"]:
                    reasons["unreadable" if finding["status"] == "abstain" else why(finding)] += len(finding["field_keys"])
            before = {v["key"] for v in outcomes["off"].values if v["status"] == "accept"}
            only = [v for v in outcomes["on"].values if v["status"] == "accept" and v["key"] not in before]
            bad = {(d["label"], d["read"]): d for d in scores["on"][-1].details if d["status"] == "accept"}
            by_mark += [(truth["id"], v["label"], v["value"], bad.get((v["label"], v["value"]))) for v in only]
            for d in bad.values():
                print(f"{truth['id']} ACCEPTED, NOT CLEARLY RIGHT: {d['result']}: {d['label']} | {d['read']} | printed {d['printed']}")
            s = scores["on"][-1]
            if s.problems or s.alarm:
                print(f"{truth['id']} planted {[(p['type'], 'caught' if p['caught'] else 'MISSED') for p in s.problems]}"
                      f"{' ALARM' if s.alarm else ''}{'' if s.problems else ' = FALSE ALARM'} alarms elsewhere {s.stray_alarms}")
    for way, found in scores.items():
        if found:
            t = summarise(found, False)
            print(f"\npartly unclear rule {way}: {len(found)} documents ({missing} not counted)")
            for key in ("wrong_among_accepted", "wrong_among_accepted_best_case", "accepted_of_printed", "problems_caught",
                        "problems_caught_with_matching_check", "correct_documents_flagged", "correct_documents_with_nothing_accepted"):
                print(f"  {key}: {t[key]['count']} of {t[key]['of']}")
            print(f"  calls {t['calls_per_document']}, seconds {t['seconds_per_document']}, fixes good/bad {t['helpful_suggestions']}/{t['harmful_suggestions']}")
    print(f"\naccepted only thanks to partly unclear close-ups: {len(by_mark)}, not clearly right: {sum(b is not None for *_, b in by_mark)}")
    print(*(f"  {page} {label} | {value}{'  <-- ' + str(bad) if bad else ''}" for page, label, value, bad in by_mark), sep="\n")
    print("\nvalues not accepted, by main reason:", *(f"  {n:>4}  {reason}" for reason, n in reasons.most_common()), sep="\n")


if __name__ == "__main__":
    main(sys.argv[1])
