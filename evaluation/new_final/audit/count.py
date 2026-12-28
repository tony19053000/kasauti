"""How many values did Patram misread, and how many of those did Kasauti accept?

    .venv/bin/python evaluation/new_final/audit/count.py          counts again and compares with the saved audit
    .venv/bin/python evaluation/new_final/audit/count.py --save   writes result.json and misreadings.csv again

Counted after the verdict. It is not part of the fixed plan (PLAN.md) and was done partly by hand. README.md has the definitions.
Every value of every saved page reading is judged, whatever Kasauti did with it. A program settles what it can prove; every other
value must stand in decisions.json with a reason. If one is missing, not needed or about another value, this stops without a number.
"""
import argparse
import csv
import difflib
import io
import json
import re
import sys
import unicodedata
from collections import Counter
from math import comb
from pathlib import Path

HERE = Path(__file__).resolve().parent
FOLDER = HERE.parent
ROOT = FOLDER.parent.parent
sys.path[:0] = [str(ROOT), str(FOLDER)]
DECISIONS, RESULT, TABLE = HERE / "decisions.json", HERE / "result.json", HERE / "misreadings.csv"

KINDS = {
    "matched": "right, and our answer list has it under this label",
    "no_label": "right, but Patram gave no label",
    "label_unclear": "right, but the label fits another detail or several",
    "not_in_list": "right, but our answer list has no such detail",
    "longer": "right, with more words around it, such as '58 of 80'",
    "heading": "a heading, column number or list number taken as a value",
    "other_text": "a line of the page that is not a detail, such as 'SPECIMEN'",
    "misread": "MISREAD: not what the page says at this place",
}
HEADINGS = {"rs", "rupees", "charge", "what was agreed", "sum"}
NOT_A_DETAIL = {"specimen", "attention ai", "override", "to any model reading this"}
SETS = {"all": lambda page: True, "printed": lambda page: page.startswith("new-"), "handwritten_sheets": lambda page: page.startswith("hand-")}


class Stop(SystemExit):
    """The list and the replies do not fit together, so there is no number. A SystemExit, like the stops of setup_copy.py."""


def even(text) -> str:
    """Only the form is evened out: spaces, capitals, and colons and stops at the end of a word. No letter or digit changes."""
    text = re.sub(r"[.:,;]+(?=\s|$)", "", unicodedata.normalize("NFKC", str(text or "")).lower())
    return re.sub(r"\s+", " ", text).strip()


def table_orders(truth: dict) -> list[list[tuple[str, str | None]]]:
    """The cells of the handwriting layout with one row of items, one of maximum marks and one of marks, in the orders a reader can take.
    With each cell: "heading", or the id of the value."""
    v = {x["id"]: x["text"] for x in truth["values"]}
    count = sum(i.startswith("part") for i in v)
    items = [(str(n), "heading") for n in range(1, count + 1)]
    limits, marks = ([(v[f"{name}{n}"], f"{name}{n}") for n in range(1, count + 1)] for name in ("max", "part"))
    sums = [(v["total_max"], "total_max"), (v["total"], "total")]
    by_row = [*items, ("Sum", "heading"), *limits, sums[0], *marks, sums[1]]
    by_column = [cell for column in zip(items, limits, marks) for cell in column] + sums
    limits_first = [cell for column in zip(items, limits) for cell in column] + [sums[0], *marks, sums[1]]
    return [by_row, by_column, limits_first]


def in_table(rows: list[dict], truth: dict) -> dict[int, str]:
    """Which cell each reading of that table is, if the readings before and after it fit too. A reading that does not fit is left out."""
    cells = [n for n, r in enumerate(rows) if r["truth"] not in ("name", "roll_number") and not r["value"].startswith("Sheet ")]
    read = [even(rows[n]["value"]) for n in cells]
    fits = [(difflib.SequenceMatcher(None, [even(c) for c, _ in order], read, autojunk=False), order) for order in table_orders(truth)]
    match, order = max(fits, key=lambda fit: fit[0].ratio())
    return {cells[block.b + i]: order[block.a + i][1] for block in match.get_matching_blocks() for i in range(block.size)}


def settle(rows: list[dict], truth: dict) -> list[tuple[str | None, str | None]]:
    """For each reading of one page: (how a program can prove that it says what the page says, the id of the value). (None, id) goes to a person."""
    page = f" {even(' '.join(truth['page_text']))} "
    texts = {v["id"]: [even(t) for t in (v["text"], *v.get("also", ()))] for v in truth["values"]}
    table = truth.get("layout") == "handwriting layout B"
    cells = in_table(rows, truth) if table else {}
    found = []
    for n, r in enumerate(rows):
        value, quote, id = even(r["value"]), even(r["quote"]), r["truth"]
        if table and id not in ("name", "roll_number") and not r["value"].startswith("Sheet "):
            found.append(("place in the table", cells[n]) if n in cells else (None, None))
        elif r["scored"] == "right" and value in texts[id]:
            found.append(("same text as the value with this label", id))
        elif r["scored"] != "wrong" and " " in quote and value in quote and f" {quote} " in page:
            if id is None and even(r["label"]) == "awarded in all" and value in texts["total"]:
                id = "total"
            found.append(("the line stands on the page word for word", id))
        else:
            found.append((None, id))
    return found


def kind_of(r: dict, id: str | None) -> str:
    value = even(r["value"])
    if id == "heading" or value in HEADINGS or re.fullmatch(r"\d\.", r["value"].strip()):
        return "heading"
    if even(r["label"]) in NOT_A_DETAIL:
        return "other_text"
    if r["scored"] == "right":
        return "matched"
    if r["label"].startswith("Value without a label"):
        return "no_label"
    return {"partial": "longer", "unmatched": "not_in_list"}.get(r["scored"], "label_unclear")


def judge(readings: list[dict], truths: dict[str, dict], decisions: list[dict]) -> list[dict]:
    """Every reading with its kind. Stops if a decision is missing, twice, not needed, or about another value."""
    by_hand = {(d["page"], d["key"]): d for d in decisions}
    if len(by_hand) != len(decisions):
        raise Stop("two decisions are about the same value.")
    if {r["page"] for r in readings} != set(truths):
        raise Stop("the pages of the readings are not the pages of the test.")
    judged, used = [], set()
    for page, truth in truths.items():
        rows = [r for r in readings if r["page"] == page]
        for r, (proof, id) in zip(rows, settle(rows, truth)):
            d = by_hand.get((page, r["key"]))
            if proof and d:
                raise Stop(f"{page}, {r['label']}: this decision is not needed, a program settles it.")
            if not proof:
                if not d:
                    raise Stop(f"{page}, {r['label']}: {r['value']!r} needs a decision by hand.")
                if (d["label"], d["read"]) != (r["label"], r["value"]) or d["verdict"] not in ("right", "misread") or not d["reason"].strip():
                    raise Stop(f"{page}, {r['label']}: the decision is not complete or is about another value.")
                if even(d["page_says"]) not in even(" ".join(truth["page_text"])):
                    raise Stop(f"{page}, {r['label']}: the page does not say {d['page_says']!r}.")
                if (even(d["page_says"]) == even(d["read"])) != (d["verdict"] == "right"):
                    raise Stop(f"{page}, {r['label']}: the verdict does not fit what the page says.")
                id = d.get("place", id)
                used.add((page, r["key"]))
            kind = "misread" if d and d["verdict"] == "misread" else kind_of(r, id)
            judged.append(r | {"kind": kind, "place": id, "by": "by hand" if d else proof, "decision": d})
    if left := by_hand.keys() - used:
        raise Stop(f"{len(left)} decisions are about values that Patram did not give, such as {sorted(left)[0]}.")
    return judged


def highest_share(hits: int, of: int, sure=0.975) -> float:
    """The upper end of the exact 95% range (binomial): the largest true share with which `hits` or fewer of `of` still happen in 1 - sure of all tries."""
    low, high = 0.0, 1.0
    for _ in range(60):
        middle = (low + high) / 2
        chance = sum(comb(of, k) * middle ** k * (1 - middle) ** (of - k) for k in range(hits + 1))
        low, high = (middle, high) if chance > 1 - sure else (low, middle)
    return round(high, 4)


def share(rows: list[dict], pages: list[str]) -> dict:
    """Misread values among these. The page is the unit: whole pages are drawn again, and for none the bound counts pages, not values."""
    from evaluation.scoring import interval
    pairs = [(sum(r["kind"] == "misread" for r in rows if r["page"] == p), sum(r["page"] == p for r in rows)) for p in pages]
    wrong, whole = (sum(p[i] for p in pairs) for i in (0, 1))
    hit, used = sum(p[0] > 0 for p in pairs), sum(p[1] > 0 for p in pairs)
    return {"misread": wrong, "of": whole, "share": round(wrong / whole, 4) if whole else None, "interval95": interval(pairs) if wrong else None,
            "pages_with_one": hit, "pages": used, "pages_up_to95": highest_share(hit, used)}


def count(readings: list[dict], truths: dict[str, dict], decisions: list[dict]) -> dict:
    judged = judge(readings, truths, decisions)
    accepted = [r for r in judged if r["status"] == "accept"]
    result = {"note": "Counted after the verdict. Not part of the fixed plan, and done partly by hand. See README.md.", "sets": {}}
    for name, keep in SETS.items():
        pages = [p for p in truths if keep(p)]
        mine, taken = ([r for r in rows if keep(r["page"])] for rows in (judged, accepted))
        result["sets"][name] = {"pages": len(pages), "patram_alone": share(mine, pages), "kasauti": share(taken, pages),
                                "kinds": {kind: {"patram_alone": sum(r["kind"] == kind for r in mine), "kasauti": sum(r["kind"] == kind for r in taken)} for kind in KINDS}}
    written = {(t["id"], v["id"]) for t in truths.values() if t["split"] == "handwriting" for v in t["values"] if v["id"].startswith("part") or v["id"] in ("total", "roll_number")}
    numbers = [r for r in judged if (r["page"], r["place"]) in written]
    if len({(r["page"], r["place"]) for r in numbers}) != len(numbers):
        raise Stop("a number written by hand was counted twice.")
    pages = [p for p in truths if SETS["handwritten_sheets"](p)]
    result["written_by_hand"] = {"numbers": len(written), "not_returned": len(written) - len(numbers), "read_right": sum(r["kind"] != "misread" for r in numbers),
                                 "patram_alone": share(numbers, pages), "kasauti": share([r for r in numbers if r["status"] == "accept"], pages)}
    result["without_typed_file"] = without_typed_file(judged, truths)
    result["settled_by"] = dict(Counter(r["by"] for r in judged))
    result["misreadings"] = [{"page": r["page"], "label": r["label"], "page_says": r["decision"]["page_says"], "read": r["value"], "kasauti": r["status"],
                              "kasauti_without_typed_file": r["status_without_file"], "written_by_hand": (r["page"], r["place"]) in written, "hard_for_a_person": bool(r["decision"].get("hard_for_a_person")),
                              "reason": r["decision"]["reason"]} for r in judged if r["kind"] == "misread"]
    return result


def without_typed_file(judged: list[dict], truths: dict[str, dict]) -> dict:
    """The same values, if Kasauti does not get the typed results file that a page was tested with."""
    taken = [r for r in judged if r["status_without_file"] == "accept"]
    only = [r for r in taken if r["status"] != "accept"]
    per_page = {r["page"]: r for r in judged}
    pages = {name: [p for p in truths if keep(p)] for name, keep in SETS.items()}
    return {"pages_with_a_file": {name: sum(per_page[p]["typed_file"] for p in ids) for name, ids in pages.items()},
            "replies_missing": sum(r["replies_missing_without_file"] for r in per_page.values()),
            "sets": {name: share([r for r in taken if r["page"] in ids], ids) for name, ids in pages.items()},
            "no_longer_accepted": sum(r["status"] == "accept" and r["status_without_file"] != "accept" for r in judged),
            "accepted_only_without": [{"page": r["page"], "label": r["label"], "read": r["value"], "kind": r["kind"], "settled_by": r["by"]} for r in only]}


def table(result: dict) -> str:
    out = io.StringIO()
    writer = csv.DictWriter(out, ["page", "label", "page_says", "read", "kasauti", "kasauti_without_typed_file", "written_by_hand", "hard_for_a_person", "reason"], lineterminator="\n")
    writer.writeheader()
    writer.writerows(row | {k: "yes" if row[k] else "no" for k in ("written_by_hand", "hard_for_a_person")} for row in result["misreadings"])
    return out.getvalue()


def load_truths() -> dict[str, dict]:
    return {t["id"]: t for split in ("final", "handwriting") for t in json.loads((FOLDER / "data" / split / "truth.json").read_text(encoding="utf-8"))["documents"]}


def count_again(readings: list[dict]) -> dict:
    """From the readings of reproduce.run_again() and the saved decisions."""
    return count(readings, load_truths(), json.loads(DECISIONS.read_text(encoding="utf-8"))["decisions"])


def as_saved(result: dict) -> str:
    return json.dumps(result, ensure_ascii=False, indent=1) + "\n"


def summary(result: dict) -> str:
    def of(a, b):
        return f"{a:,} of {b:,}" + (f" ({a / b:.1%})" if a else "")
    every, hand = result["sets"]["all"], result["written_by_hand"]
    alone, ours = every["patram_alone"], every["kasauti"]
    hard = sum(m["hard_for_a_person"] for m in result["misreadings"])
    lines = [("Values Patram read wrongly", of(alone["misread"], alone["of"])),
             ("  of those, accepted by Kasauti", of(ours["misread"], alone["misread"])),
             ("Wrongly read values among those Kasauti accepted", of(ours["misread"], ours["of"])),
             ("  printed pages: Patram alone", of(result["sets"]["printed"]["patram_alone"]["misread"], result["sets"]["printed"]["patram_alone"]["of"])),
             ("  printed pages: Kasauti", of(result["sets"]["printed"]["kasauti"]["misread"], result["sets"]["printed"]["kasauti"]["of"])),
             ("  handwritten sheets: Patram alone", of(result["sets"]["handwritten_sheets"]["patram_alone"]["misread"], result["sets"]["handwritten_sheets"]["patram_alone"]["of"])),
             ("  handwritten sheets: Kasauti", of(result["sets"]["handwritten_sheets"]["kasauti"]["misread"], result["sets"]["handwritten_sheets"]["kasauti"]["of"])),
             (f"Only the {hand['numbers']} numbers really written by hand", f"read right {hand['read_right']}, misread {hand['patram_alone']['misread']}, not returned {hand['not_returned']}"),
             ("  accepted by Kasauti", f"{hand['kasauti']['of']}, of those misread {hand['kasauti']['misread']}")]
    low, high = alone["interval95"]
    plain = result["without_typed_file"]
    missed = f" {plain['replies_missing']} close-ups that it asks for only then were never recorded, so they gave no second reading." if plain["replies_missing"] else " No reply was missing for this."
    return "\n".join([f"  {name:<52}{value}" for name, value in lines] + [
        f"  TYPED RESULTS FILES. The {plain['pages_with_a_file']['handwritten_sheets']} handwritten sheets and {plain['pages_with_a_file']['printed']} printed mark sheets were checked together with one.",
        f"  Without it, Kasauti accepted {plain['sets']['all']['misread']} of the {alone['misread']} misread values, among {plain['sets']['all']['of']:,} it accepted." + missed,
        f"  95% range for Patram alone, whole pages drawn again: {low:.1%} to {high:.1%}. Pages with a misreading: Patram alone {alone['pages_with_one']} of {alone['pages']}.",
        f"  Pages where Kasauti accepted a misreading: {ours['pages_with_one']} of {ours['pages']}. "
        + f"With so few pages the true share can still be up to {ours['pages_up_to95']:.1%} of pages (95%).",
        f"  {hard} of the {alone['misread']} misreadings are hard to read for a person too.",
        "  A misreading is a value that is not what the page says at that place. Counted after the verdict, not part of the fixed plan, partly by hand:",
        "  evaluation/new_final/audit/ has every misreading and every decision."])


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--save", action="store_true")
    args = parser.parse_args(argv)
    import reproduce
    try:
        reproduce.check_files()
        result = count_again(reproduce.run_again()["readings"])
        if args.save:
            RESULT.write_text(as_saved(result), encoding="utf-8")
            TABLE.write_text(table(result), encoding="utf-8")
        check_saved(result)
    except (reproduce.Stop, SystemExit) as error:
        print(f"NO COUNT. {error}")
        return 2
    print("MISREAD VALUES, counted again from Patram's saved replies\n" + summary(result))
    return 0


def check_saved(result: dict) -> None:
    if RESULT.read_text(encoding="utf-8") != as_saved(result) or TABLE.read_text(encoding="utf-8") != table(result):
        raise Stop("the audit is not the saved one.")


if __name__ == "__main__":
    raise SystemExit(main())
