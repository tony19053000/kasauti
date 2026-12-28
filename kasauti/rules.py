"""Fixed decision rules. Pure code: no reader, no files, no AI opinion."""
from dataclasses import dataclass

from .models import Check, Evidence

INDEPENDENT_TOOLS = ("check_logic", "compare", "second_reader")
SORT_ORDER = {"review": 0, "abstain": 1, "accept": 2}


@dataclass(frozen=True)
class Decision:
    status: str
    reason: str
    impact: str
    independently_checked: bool


# "Partly unclear" close-ups. Patram marks some of them with <illegible_partial>. In gpu/crop_compare_results.jsonl all 65 texts
# inside this mark were right, and areas that nobody can read gave no text at all. If the text is the same as the first
# reading, it counts as the second reading ONLY IF the ordinary text reader, at the certain place of this value, reads the
# same too. A typed file, a sum or a second mention is not enough then. Everything else that is marked, or differs, does not
# count, and a first reading that is marked is never accepted. Set this to False to switch the whole rule off.
PARTLY_UNCLEAR_COUNTS = True


def partly_unclear_counts(checks: list[Check]) -> bool:
    """checks: those of the one value whose close-up is partly unclear."""
    return PARTLY_UNCLEAR_COUNTS and any(c.tool == "second_reader" and is_confirmation(c) for c in checks)


def is_confirmation(check: Check) -> bool:
    """Independent evidence for the value itself."""
    return check.result == "agrees" and check.confirms and check.tool in INDEPENDENT_TOOLS


def by_weight(checks: list[Check]) -> list[Check]:
    """Disagreements, with the one that matters most first."""
    return sorted((c for c in checks if c.result == "disagrees"), key=lambda c: (c.settled, not c.serious))


def outcome(status: str, evidence: Evidence) -> str:
    """What the page groups and counts by. Review covers two cases: something is wrong, or nothing confirms it."""
    if status != "review":
        return {"accept": "accepted", "abstain": "unreadable"}[status]
    return "problem" if evidence.repair_note or by_weight(evidence.checks) else "unchecked"


def may_accept(evidence: Evidence) -> bool:
    """THE RULE. A value is accepted only when Patram read it twice, on the page and alone in its own close-up, with the same
    result; at least one separate source agrees (a complete sum or a second mention whose numbers were all read alone, the
    typed file, or the ordinary text reader); it is certain where it stands and what it is; and nothing disagrees or is unclear.

    Each part alone can fail: Patram may repeat its own mistake, OCR may misread the same blur, and a sum may fit by chance."""
    checks = evidence.checks
    return (evidence.value is not None and evidence.read_alone
            and any(is_confirmation(c) for c in checks)
            and evidence.place_sure and evidence.label_sure
            and not evidence.unclear and not evidence.repair_note and not any(c.doubt or c.result == "disagrees" for c in checks))


def decide(evidence: Evidence) -> Decision:
    checks = evidence.checks
    disagreements = by_weight(checks)
    impact = "high" if any(c.serious for c in disagreements) else "normal"
    checked = any(c.tool in INDEPENDENT_TOOLS for c in disagreements)

    def review(reason: str) -> Decision:
        return Decision("review", f"{reason} So this was not independently checked.", impact, False)

    if evidence.value is None:
        return Decision("abstain", "This could not be read from the document.", impact, False)
    if may_accept(evidence):
        return Decision("accept", next(c for c in checks if is_confirmation(c)).detail, impact, True)
    # From here on it is about the reason that helps a person most.
    if evidence.repair_note:
        return Decision("review", evidence.repair_note, impact, checked)
    if disagreements:
        return Decision("review", " ".join(filter(None, [disagreements[0].detail, disagreements[0].note])), impact, checked)
    if doubt := next((c for c in checks if c.doubt), None):
        return review(doubt.detail)
    if evidence.unclear:
        return review("This is hard to read on the page.")
    if not evidence.label_sure:
        return review("The label of this value is not certain, so it may belong to something else.")
    confirmed = next((c for c in checks if is_confirmation(c)), None)
    if confirmed and not evidence.place_sure:
        return review(f"{confirmed.detail} But it is not certain where on the page this value stands.")
    if confirmed:
        return review(f"{confirmed.detail} But it could not be read again on its own.")
    unclear = next((c for c in checks if c.result == "cannot_tell" and c.tool in ("check_logic", "compare")), None)
    if unclear:
        return review(unclear.detail)
    held = next((c for c in checks if c.result == "agrees" and c.note), None)
    if held:
        return review(f"{held.detail} {held.note}")
    return Decision("review", "No problem was found, but this was not independently checked.", impact, False)


def sort_key(finding: dict):
    """High impact, then status. Within those, findings with a suggestion or a mismatch come first."""
    return (finding["impact"] != "high", SORT_ORDER[finding["status"]],
            finding["suggestion"] is None, finding["conflict"] is None)
