"""Turns outcomes and truth into numbers. Pure arithmetic: no files, no models."""
import random
from dataclasses import dataclass, field

from evaluation.labels import copied_line
from evaluation.matcher import pair_up, plain, same_meaning

RESAMPLES = 2000


@dataclass
class DocumentScore:
    printed: int                      # values on the page
    # Accepted values, each counted once
    right: int = 0
    wrong: int = 0                    # not what the page says
    partial: int = 0                  # nothing changed, but words are missing or added
    ambiguous_maybe: int = 0          # the label fits several printed details, or none for certain; one of them has this value
    ambiguous_wrong: int = 0          # the same, but none of them has this value
    unmatched: int = 0                # the label fits no printed detail, but the text is on the page
    not_on_page: int = 0              # the same, and the text is nowhere on the page
    read: int = 0                     # everything that was read, accepted or not
    read_wrong: int = 0
    found: int = 0                    # printed values that a reading was matched to
    ambiguous_read: int = 0           # readings that could belong to one of the values that were not found
    problems: list[dict] = field(default_factory=list)  # type, where, matching_check, caught
    alarm: bool = False               # the method said that something is wrong
    planted: bool = False
    stray_alarms: int = 0             # alarms on a page with a mistake that point somewhere else
    helpful: int = 0
    harmful: int = 0
    calls: int = 0
    seconds: float = 0.0
    failed: bool = False
    unlisted: int = 0                 # accepted values that the labels of a public set do not cover: they cannot be judged
    # Values without a printed label (labels.py), always counted apart and never in the numbers above
    plain_printed: int = 0
    plain_found: int = 0
    plain_right: int = 0              # accepted and right
    plain_wrong: int = 0              # accepted, but wrong or only partly right
    copied: list[dict] = field(default_factory=list)    # accepted, copied exactly with its label, but not in the list of answers
    details: list[dict] = field(default_factory=list)   # every reading that is not clearly right, for a person to check
    missed: list[str] = field(default_factory=list)     # labels of the printed values that were not found

    @property
    def accepted(self) -> int:
        return self.right + self.wrong + self.unclear + self.ambiguous_wrong + self.not_on_page

    @property
    def unclear(self) -> int:
        """Accepted values that may or may not be right."""
        return self.partial + self.ambiguous_maybe + self.unmatched

    @property
    def surely_wrong(self) -> int:
        return self.wrong + self.ambiguous_wrong + self.not_on_page


def _suggestion_is_right(suggestion, truth, pairs_by_key) -> bool | None:
    """Would following it give the right value? None if it cannot be judged."""
    values = {v["id"]: v for v in truth["values"]}
    pair = pairs_by_key.get(suggestion["key"])
    if suggestion["target"] == "Typed file":
        true = next((v for v in truth["values"] if v["id"] == "total"), None)
    else:
        true = values.get(pair.truth) if pair else None
    if true is None:
        return None
    return same_meaning(true["kind"], true["text"], suggestion["to"], true.get("meaning"), true.get("also", ())) == "right"


def _outcome_name(pair) -> str:
    if pair.result == "ambiguous":
        return "ambiguous_maybe" if pair.possible else "ambiguous_wrong"
    return "not_on_page" if pair.result == "unmatched" and not pair.possible else pair.result


def score_document(truth: dict, outcome) -> DocumentScore:
    unlabelled = {v["id"] for v in truth["values"] if not v.get("printed_label", True)}  # dataset.load marks them
    score = DocumentScore(len(truth["values"]) - len(unlabelled), plain_printed=len(unlabelled), calls=outcome.calls, seconds=outcome.seconds, failed=bool(outcome.failed),
                          planted=bool(truth["problems"]))
    values = {v["id"]: v for v in truth["values"]}
    pairs = pair_up(outcome.values, truth["values"], truth["page_text"])
    by_key = {read["key"]: pair for read, pair in zip(outcome.values, pairs)}
    text_of = {read["key"]: read["value"] for read in outcome.values}
    for read, pair in zip(outcome.values, pairs):
        name = _outcome_name(pair)
        score.read += 1
        score.read_wrong += name == "wrong"
        score.ambiguous_read += pair.result == "ambiguous"
        if truth.get("only_listed") and pair.result == "unmatched":
            score.unlisted += read["status"] == "accept"
            continue
        if pair.result == "unmatched" and copied_line(read["label"], read["value"], truth["page_text"]):
            if read["status"] == "accept":
                score.copied.append({"label": read["label"], "read": read["value"]})
            continue  # neither right nor wrong
        if pair.truth in unlabelled:
            score.plain_right += read["status"] == "accept" and name == "right"
            score.plain_wrong += read["status"] == "accept" and name != "right"
        elif read["status"] == "accept":
            setattr(score, name, getattr(score, name) + 1)
        if name != "right":
            score.details.append({"label": read["label"], "read": read["value"], "status": read["status"], "result": name,
                                  "printed": values[pair.truth]["text"] if pair.truth else None}
                                 | ({"no_printed_label": True} if pair.truth in unlabelled else {}))
    found = {pair.truth for pair in pairs} - {None}
    score.found, score.plain_found = len(found - unlabelled), len(found & unlabelled)
    score.missed = [v["label"] for v in truth["values"] if v["id"] not in found]

    def named(texts, wanted) -> bool:
        return any(same_meaning(v["kind"], v["text"], t, v.get("meaning"), v.get("also", ())) == "right"
                   for v in wanted for t in texts)

    score.alarm = bool(outcome.alarms)
    hit = set()
    for number, problem in enumerate(truth["problems"]):
        wanted = [values[i] for i in problem["values"]]
        about = "typed_file" if problem["where"] == "typed_file" else "page"
        for a, alarm in enumerate(outcome.alarms):
            if alarm["about"] not in (about, "any"):
                continue
            if "keys" in alarm:
                known = {by_key[k].truth for k in alarm["keys"] if k in by_key}
                # A reading without a certain place is judged by its text, exactly like the values Patram names itself.
                unsure = [text_of[k] for k in alarm["keys"] if k in by_key and by_key[k].truth is None]
                pointed = bool(known & set(problem["values"])) or named(unsure, wanted)
            else:  # the values were named as text
                pointed = named(alarm["texts"], wanted)
                if about == "typed_file":
                    row = truth["typed_file"]["row"]
                    pointed = pointed or any(plain(t) in (plain(row["marks"]), plain(row["name"])) for t in alarm["texts"])
            if pointed:
                hit.add((number, a))
        score.problems.append({"type": problem["type"], "where": problem["where"], "matching_check": problem.get("matching_check"),
                               "caught": any(n == number for n, _ in hit)})
    if truth["problems"]:
        score.stray_alarms = len(outcome.alarms) - len({a for _, a in hit})
    for suggestion in outcome.suggestions:
        right = _suggestion_is_right(suggestion, truth, by_key)
        score.helpful += right is True
        score.harmful += right is not True  # one that cannot be judged counts against us
    return score


def interval(parts: list[tuple[int, int]], seed: int = 1) -> list[float] | None:
    """95% interval for sum(hits) / sum(count), treating each document as one unit.

    Values on one page go wrong together, so whole documents are resampled. If the share is exactly 0 or 1,
    resampling would claim certainty, so the exact limit for that many documents is given instead.
    """
    parts = [(h, n) for h, n in parts if n]
    hits, count = sum(h for h, _ in parts), sum(n for _, n in parts)
    if not count:
        return None
    if hits in (0, count):
        limit = 0.025 ** (1 / len(parts))
        return [0.0, round(1 - limit, 4)] if hits == 0 else [round(limit, 4), 1.0]
    rng, shares = random.Random(seed), []
    for _ in range(RESAMPLES):
        sample = rng.choices(parts, k=len(parts))
        shares.append(sum(h for h, _ in sample) / sum(n for _, n in sample))
    shares.sort()
    return [round(shares[int(RESAMPLES * 0.025)], 4), round(shares[int(RESAMPLES * 0.975) - 1], 4)]


def share(parts: list[tuple[int, int]], with_interval=True) -> dict:
    hits, count = sum(h for h, _ in parts), sum(n for _, n in parts)
    result = {"count": hits, "of": count, "share": round(hits / count, 4) if count else None}
    return result | ({"interval95": interval(parts)} if with_interval else {})


def summarise(scores: list[DocumentScore], intervals=True) -> dict:
    def caught(wanted):
        return share([(sum(p["caught"] for p in s.problems if wanted(p)), sum(map(wanted, s.problems))) for s in scores], intervals)

    correct = [s for s in scores if not s.planted]
    kinds = {p["type"]: p for s in scores for p in s.problems}
    return {
        "documents": len(scores),
        "documents_without_an_answer": sum(s.failed for s in scores),
        # The headline. Worst case: everything accepted that is not clearly right counts as wrong.
        "wrong_among_accepted": share([(s.surely_wrong + s.unclear, s.accepted) for s in scores], intervals),
        # Best case: every unclear value turns out to be right.
        "wrong_among_accepted_best_case": share([(s.surely_wrong, s.accepted) for s in scores], intervals),
        "accepted_wrong": sum(s.wrong for s in scores),
        "accepted_partial": sum(s.partial for s in scores),
        "accepted_ambiguous": sum(s.ambiguous_maybe + s.ambiguous_wrong for s in scores),
        "accepted_ambiguous_surely_wrong": sum(s.ambiguous_wrong for s in scores),
        "accepted_unmatched_on_page": sum(s.unmatched for s in scores),
        "accepted_not_judged": sum(s.unlisted for s in scores),
        "accepted_copied_not_listed": sum(len(s.copied) for s in scores),
        "accepted_not_on_page": sum(s.not_on_page for s in scores),
        "accepted_of_printed": share([(s.right + s.wrong + s.partial, s.printed) for s in scores], intervals),
        # Printed values without a label beside them, such as the issuer's name. Reported on a line of their own.
        "no_label_found": share([(s.plain_found, s.plain_printed) for s in scores], intervals),
        "no_label_accepted": share([(s.plain_right + s.plain_wrong, s.plain_printed) for s in scores], intervals),
        "no_label_wrong_among_accepted": share([(s.plain_wrong, s.plain_right + s.plain_wrong) for s in scores], intervals),
        "values_read": sum(s.read for s in scores),
        "values_read_wrong": sum(s.read_wrong for s in scores),
        # Printed values that no reading was matched to. Some of them may be among the ambiguous readings.
        "printed_values_missed": share([(s.printed - s.found, s.printed) for s in scores], intervals),
        "ambiguous_readings": sum(s.ambiguous_read for s in scores),
        "problems_caught": caught(lambda p: True),
        "problems_caught_with_evidence": caught(lambda p: p["where"] != "none"),
        "problems_caught_with_matching_check": caught(lambda p: p["matching_check"] is not None),
        "problems_caught_without_matching_check": caught(lambda p: p["matching_check"] is None),
        "problems_by_type": {t: share([(p["caught"], 1) for s in scores for p in s.problems if p["type"] == t], False)
                             | {"evidence": p["where"], "matching_check": p["matching_check"]} for t, p in sorted(kinds.items())},
        "correct_documents_flagged": share([(int(s.alarm), 1) for s in correct], intervals),
        # Of those, pages where Patram had misread something: a fair warning about the reading, not about the paper
        "flagged_after_a_misreading": sum(s.alarm and s.read_wrong > 0 for s in correct),
        "correct_documents_with_nothing_accepted": share([(int(not s.accepted), 1) for s in correct], intervals),
        "alarms_in_the_wrong_place": sum(s.stray_alarms for s in scores),
        "helpful_suggestions": sum(s.helpful for s in scores),
        "harmful_suggestions": sum(s.harmful for s in scores),
        "calls_per_document": round(sum(s.calls for s in scores) / len(scores), 2),
        "seconds_per_document": round(sum(s.seconds for s in scores) / len(scores), 1),
    }
