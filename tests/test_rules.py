import pytest

from kasauti.models import Check, Evidence
from kasauti.rules import decide, may_accept

PROOF = Check("find_proof", "agrees", "found")
SUM = Check("check_logic", "agrees", "adds up", confirms=True)
POSSIBLE = Check("check_logic", "agrees", "is a real date")
BAD = Check("compare", "disagrees", "differs", serious=True)
CLOSE_UP = Check("zoom_in", "agrees", "same", confirms=True)


OCR = Check("second_reader", "agrees", "reads the same", confirms=True)
DOUBT = Check("check_logic", "cannot_tell", "maybe not", doubt=True)


def sure(value, checks, **changes):
    return Evidence(value, checks, **({"read_alone": True, "place_sure": True, "label_sure": True} | changes))


@pytest.mark.parametrize("missing", ["read_alone", "place_sure", "label_sure", "unclear", "repair_note"])
def test_every_part_of_the_rule_is_needed(missing):
    assert may_accept(sure("72", [PROOF, SUM, OCR]))
    changed = sure("72", [PROOF, SUM, OCR], **{missing: {"unclear": True, "repair_note": "misread"}.get(missing, False)})
    assert not may_accept(changed) and decide(changed).status == "review"
    assert "not independently checked" in decide(changed).reason or missing == "repair_note"


def test_a_lost_label_is_not_called_hard_to_read():
    reason = decide(sure("72", [PROOF, OCR], label_sure=False)).reason
    assert "label of this value is not certain" in reason and "hard to read" not in reason


@pytest.mark.parametrize("value, checks, status, checked", [
    (None, [], "abstain", False),
    ("72", [PROOF, SUM], "accept", True),
    ("72", [PROOF, OCR], "accept", True),        # the ordinary text reader is a separate source too
    ("72", [PROOF, SUM, DOUBT], "review", False),
    ("72", [PROOF], "review", False),            # nothing independent
    ("72", [PROOF, POSSIBLE], "review", False),  # possible is not confirmed
    ("72", [PROOF, CLOSE_UP], "review", False),  # Patram agreeing with itself, even if marked wrongly
    ("72", [PROOF, SUM, BAD], "review", True),
])
def test_status(value, checks, status, checked):
    decision = decide(sure(value, checks))
    assert (decision.status, decision.independently_checked) == (status, checked)


def test_uncovered_answer_says_so():
    assert "not independently checked" in decide(Evidence("72", [PROOF])).reason


def test_impact_and_repair():
    assert decide(Evidence("72", [PROOF, BAD])).impact == "high"
    repaired = decide(Evidence("29", [PROOF, SUM], repair_note="Close-up reads 24."))
    assert (repaired.status, repaired.reason) == ("review", "Close-up reads 24.")


def test_an_unclear_check_is_named_instead_of_saying_no_problem():
    decision = decide(sure("61#", [PROOF, Check("compare", "cannot_tell", "61# could not be compared.")]))
    assert decision.status == "review" and "61# could not be compared." in decision.reason
    assert "No problem" not in decision.reason
