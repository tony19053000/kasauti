"""Builds web/results.json, the one file behind web/results.html, from saved result files.

    ./results.sh
    .venv/bin/python tools/make_results_json.py

The result is the new final test: evaluation/new_final/result/. How many values were misread comes from evaluation/new_final/audit/,
which was counted after the verdict and partly by hand. The scorer's own "wrong" numbers are a worst case for both, so they are not
on the page; evaluation/new_final/README.md explains them. The receipts were not in that test, so their numbers come from
evaluation/results/cord_final.json and are marked as practice. This program only adds up numbers of these files and never makes any.
If a file is simulated, incomplete or does not fit the others, nothing is written.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

NEW = ROOT / "evaluation" / "new_final"
RECEIPTS = ROOT / "evaluation" / "results" / "cord_final.json"
FROZEN = ROOT / "evaluation" / "data" / "FROZEN.json"
OUTPUT = ROOT / "web" / "results.json"
MISREAD_IN = {"all": "all", "printed": "printed", "handwriting": "handwritten_sheets"}  # the name of a group here, and in the audit
GROUPS = {"all": lambda r: True, "known_layouts": lambda r: not r["new_layout"], "new_layouts": lambda r: r["new_layout"],
          "printed": lambda r: r["split"] == "final", "handwriting": lambda r: r["split"] == "handwriting"}


class Refused(RuntimeError):
    """These files must not be shown as results."""


def read(path: Path):
    if not path.exists():
        raise Refused(f"{path.name} is missing. Run ./results.sh first.")
    return json.loads(path.read_text(encoding="utf-8"))


def part(rows: list[dict], hits: tuple[str, ...], of: tuple[str, ...]) -> dict:
    count, whole = (sum(r[k] for r in rows for k in keys) for keys in (hits, of))
    return {"count": count, "of": whole, "share": round(count / whole, 4) if whole else None}


def about_pages(rows: list[dict]) -> dict:
    correct = [r | {"page": 1} for r in rows if r["correct"]]
    return {"accepted": part(rows, ("accepted_labelled",), ("labelled",)), "named": part(rows, ("named_check", "named_no_check"), ("of_check", "of_no_check")),
            "false_alarms": part(correct, ("alarm_shown",), ("page",)), "wrong_totals_accepted": part(rows, ("wrong_totals_accepted",), ("wrong_totals",))}


def checked_audit(folder: Path, pages: list[dict], by_hand: list[dict]) -> dict:
    """The saved audit, if its parts fit each other, the decisions and the saved result."""
    audit = read(folder / "audit" / "result.json")
    sets, listed, written = audit["sets"], audit["misreadings"], audit["written_by_hand"]
    in_set = {"all": lambda m: True, "printed": lambda m: not m["page"].startswith("hand-"), "handwritten_sheets": lambda m: m["page"].startswith("hand-")}
    for name, keep in in_set.items():
        mine = [m for m in listed if keep(m)]
        for method, rows in (("patram_alone", mine), ("kasauti", [m for m in mine if m["kasauti"] == "accept"])):
            if sets[name][method]["misread"] != len(rows) or sum(kind[method] for kind in sets[name]["kinds"].values()) != sets[name][method]["of"]:
                raise Refused(f"the list of misread values does not fit the counts ({name}, {method}).")
    decided = sorted((d["page"], d["label"], d["read"]) for d in read(folder / "audit" / "decisions.json")["decisions"] if d["verdict"] == "misread")
    if decided != sorted((m["page"], m["label"], m["read"]) for m in listed):
        raise Refused("the list of misread values does not fit the decisions.")
    if not {m["page"] for m in listed} <= {r["id"] for r in pages} or sets["all"]["pages"] != len(pages) or sets["all"]["kasauti"]["of"] < sum(r["accepted"] for r in pages):
        raise Refused("the audit is not about these pages.")
    without = audit["without_typed_file"]["sets"]
    if [sum(m["kasauti_without_typed_file"] == "accept" for m in listed if keep(m)) for keep in in_set.values()] != [without[name]["misread"] for name in in_set]:
        raise Refused("the count without the typed files does not fit the list of misread values.")
    if (written["numbers"], written["kasauti"]["of"]) != (sum(r["written"] for r in by_hand), sum(r["accepted"] for r in by_hand)):
        raise Refused("the audit counts other handwritten numbers than the result.")
    return audit


def new_test(folder: Path) -> dict:
    v2, by_hand = read(folder / "result" / "v2_pages.json"), read(folder / "result" / "after_the_verdict.json")["handwritten_numbers"]
    truth = {d["id"]: d for split in ("final", "handwriting") for d in read(folder / "data" / split / "truth.json")["documents"]}
    if sorted(r["id"] for r in v2) != sorted(truth):
        raise Refused("the pages of the result are not the pages of the test.")
    if sorted(r["id"] for r in by_hand) != sorted(r["id"] for r in v2 if r["split"] == "handwriting"):
        raise Refused("the handwritten numbers do not belong to the pages of the test.")
    audit = checked_audit(folder, v2, by_hand)
    totals = []
    for page in (r["id"] for r in v2 if r["wrong_totals_accepted"]):
        mistakes = [p for p in truth[page]["problems"] if p.get("wrong_value")]
        if len(mistakes) != 1:
            raise Refused(f"{page}: it is not clear which wrong total was accepted.")
        totals.append({"page": page, "type": truth[page]["type"], "mistake": mistakes[0]["expected"]})
    return {
        "pages": len(v2), "correct_pages": sum(r["correct"] for r in v2),
        "groups": {name: {"pages": len(rows), **about_pages(rows)} | ({"misread": {m: audit["sets"][MISREAD_IN[name]][m] for m in ("patram_alone", "kasauti")}} if name in MISREAD_IN else {})
                   for name, keep in GROUPS.items() if (rows := [r for r in v2 if keep(r)])},
        "written_by_hand": audit["written_by_hand"], "without_typed_file": {k: v for k, v in audit["without_typed_file"].items() if k != "accepted_only_without"}, "misreadings": audit["misreadings"], "kinds": audit["sets"]["all"]["kinds"], "wrong_totals": totals,
    }


def receipts(path: Path, frozen: Path) -> dict:
    """Version 2 on the receipts of the first test. Practice, because version 2 was improved with them."""
    result = read(path)
    if result.get("simulated") is not False or "SIMULATED" in str(result.get("model_revision")) or result.get("mock") or "self_test" in path.resolve().parts:
        raise Refused(f"{path.name}: this holds simulated replies, not Patram's.")
    if result.get("split") != "cord_final":
        raise Refused(f"{path.name}: this is about the set {result.get('split')!r}, not the receipts.")
    if result["changed_since_frozen"] or result["hashes"]["engine"] != read(frozen)["code"]["engine"]:
        raise Refused(f"{path.name}: these are not the numbers of version 2 as it was locked. Run ./results.sh again.")
    ours = result["methods"]["kasauti"]
    return {"practice": True, "pages": result["documents"], "accepted": ours["accepted_of_printed"], "not_the_answer": ours["wrong_among_accepted"],
            "false_alarms": ours["correct_documents_flagged"], "not_judged": ours["accepted_not_judged"],
            "model_revision": result["model_revision"], "engine_code": result["hashes"]["engine"]}


def build(new: Path = NEW, receipts_file: Path = RECEIPTS, frozen: Path = FROZEN) -> dict:
    return {"test": new_test(new), "receipts": receipts(receipts_file, frozen)}


def main() -> int:
    try:
        data = build()
    except (Refused, KeyError, TypeError, ValueError) as error:
        print(f"NOTHING WRITTEN{', the old web/results.json is unchanged' if OUTPUT.exists() else ''}. {error if isinstance(error, Refused) else f'A result file is not complete: {error!r}'}")
        return 2
    OUTPUT.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"Wrote {OUTPUT.relative_to(ROOT)}: {data['test']['pages']} pages of the new final test, and {data['receipts']['pages']} receipts as practice")
    return 0


if __name__ == "__main__":
    sys.exit(main())
