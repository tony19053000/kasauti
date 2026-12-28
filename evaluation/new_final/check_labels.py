"""Does the scorer match a detail whose label is given in two languages? No Patram reply is used.

    python -B check_labels.py [SCORER_FOLDER] [--show N] [--part 1/32]   (32 parts take a minute or less each)

Every reading is made from truth.json: a label form and a value. Run one reading at a time against all values of its page.
 right    the right value under every label form made from the names of that detail: must be matched and "right"
 wrong    a changed value under those forms: must never be "right"
 other    the right value under the label of another detail (also: swapped values): must never be "right"
 mixed    one half from one detail and one half from another: must never be "right"
 limit    a "mixed" label with no mark between the halves, taken by the ordinary rule for a partly named detail: only counted
It prints counts only, and labels (never values) for the failures with --show. Exit code 1 if anything fails.
"""
import importlib.util
import json
import re
import sys
import types
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent))  # kasauti, only to make keys as the app does

SEPARATED = ["{a} / {b}", "{a}/{b}", "{a} | {b}", "{a} ({b})", "{a} - {b}", "{a} – {b}", "{a}\n{b}", "{a}: {b}",
             "{a} — {b}", "{a} [{b}]", "{a} :- {b}", "{a} = {b}", "{a} / {b}:", "{a} ({b}) :"]
JOINED = ["{a}, {b}", "{a} {b}", "{a}. {b}", "{a}; {b}", "{a} । {b}"]  # no mark says that these are two wordings of one thing
MOST = 4  # wordings of each language that are combined; the first ones are the printed label and the likeliest names
HINDI = re.compile("[\u0900-\u097f]")


def load(folder: Path):
    package = types.ModuleType("evaluation")
    package.__path__ = []
    sys.modules["evaluation"] = package
    for name in ("matcher", "labels"):
        spec = importlib.util.spec_from_file_location(f"evaluation.{name}", folder / f"{name}.py")
        module = sys.modules[f"evaluation.{name}"] = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    return sys.modules["evaluation.matcher"]


def key_of(label: str) -> str:
    from kasauti.tools import words  # the same words that links.name_keys uses
    return "_".join(words(label))[:60] or "detail"


def changed(value: dict) -> str:
    text = value["text"]
    digits = [i for i, c in enumerate(text) if c.isdigit()]
    if value["kind"] in ("number", "date", "id") and digits:
        i = digits[-1]
        return text[:i] + str((int(text[i]) + 1) % 10) + text[i + 1:]
    return text + " X" if value["kind"] != "name" else text[:-1] + ("a" if text[-1] != "a" else "e")


def alone(matcher, truths, label, value) -> tuple[str | None, str]:
    reading = {"key": key_of(label), "label": label, "value": value, "quote": f"{label} | {value}"}
    pair = matcher.pair_up([reading], truths, [value])[0]
    return pair.truth, pair.result


def wordings(value: dict) -> tuple[list[str], list[str]]:
    all_ = dict.fromkeys([value["label"], *value["names"]])
    return ([n for n in all_ if HINDI.search(n) and not re.search("[A-Za-z]", n)],
            [n for n in all_ if not HINDI.search(n)])


def both_orders(h: str, e: str, forms):
    for form in forms:
        yield form, form.format(a=h, b=e)
        yield "reversed " + form, form.format(a=e, b=h)


def together(matcher, doc, matches, check) -> None:
    """Every detail of a page read at once, each under a two-language label; then every value moved to the next detail."""
    truths, chosen = doc["values"], []
    for v in truths:
        hindi, english = ([n for n in side if matches.get((v["id"], n)) == v["id"]] for side in wordings(v))
        if hindi and english:
            chosen.append((v, hindi[0], english[0]))
    for form in (SEPARATED[0], "reversed " + SEPARATED[3], JOINED[1]):
        labels = [form.removeprefix("reversed ").format(a=e if form.startswith("reversed ") else h,
                                                        b=h if form.startswith("reversed ") else e) for _, h, e in chosen]
        for shift in (0, 1):
            values = [chosen[(i + shift) % len(chosen)][0]["text"] for i in range(len(chosen))]
            readings = [{"key": key_of(label), "label": label, "value": value, "quote": f"{label} | {value}"}
                        for label, value in zip(labels, values)]
            for i, pair in enumerate(matcher.pair_up(readings, truths, values)):
                v = chosen[i][0]
                if not shift:
                    check("right", "whole page", (pair.truth, pair.result) == (v["id"], "right"), doc["id"], labels[i], (pair.truth, pair.result))
                elif matcher.same_meaning(v["kind"], v["text"], values[i], v.get("meaning"), v.get("also", ())) != "right":
                    check("other", "swapped", pair.result != "right", doc["id"], labels[i], (pair.truth, pair.result))


def main() -> None:
    args, options = sys.argv[1:], {}
    for name in ("show", "part"):  # the parts can run beside each other
        if f"--{name}" in args:
            i = args.index(f"--{name}")
            options[name] = args.pop(i + 1)
            args.pop(i)
    show = int(options.pop("show", 0))
    matcher = load(Path(args[0]).resolve() if args else HERE / "scorer")
    documents = [t for split in ("final", "handwriting")
                 for t in json.loads((HERE / "data" / split / "truth.json").read_text(encoding="utf-8"))["documents"]]
    tried, failed, examples = Counter(), Counter(), []

    def check(kind, group, ok, doc, label, got):
        tried[kind, group] += 1
        if not ok:
            failed[kind, group] += 1
            examples.append((kind, group, doc, label, got))

    part, parts = (int(x) for x in options.pop("part", "1/1").split("/"))
    shapes = {}  # matching looks only at wording, so pages with the same wording are tried once
    for doc in documents:
        shapes.setdefault((doc["type"], tuple((v["id"], v["label"], tuple(v["names"])) for v in doc["values"])), doc)
    unique = list(shapes.values())
    print(f"{len(documents)} pages, {len(unique)} different wordings; this part has {len(unique[part - 1::parts])}")
    fits, known = matcher._fits, {}

    def remembered(words, truths):  # a pure function, asked the same thing over and over; only faster
        key = words, tuple(t["id"] for t in truths)
        if key not in known:
            known[key] = fits(words, truths)
        return known[key]

    matcher._fits = remembered
    for doc in unique[part - 1::parts]:
        known.clear()
        truths = doc["values"]
        matches = {}  # (value id, wording) -> matched when given alone
        for v in truths:
            for name in dict.fromkeys([v["label"], *v["names"]]):
                matches[v["id"], name] = alone(matcher, truths, name, v["text"])[0]
        for v in truths:
            hindi, english = wordings(v)
            for name in (*hindi, *english):
                check("right", "one language", matches[v["id"], name] == v["id"], doc["id"], name, matches[v["id"], name])
            hindi = [h for h in hindi if matches[v["id"], h] == v["id"]][:MOST]
            english = [e for e in english if matches[v["id"], e] == v["id"]][:MOST]
            for h in hindi:
                for e in english:
                    for group, forms in (("separated", SEPARATED), ("joined", JOINED)):
                        for _, label in both_orders(h, e, forms):
                            got = alone(matcher, truths, label, v["text"])
                            check("right", group, got == (v["id"], "right"), doc["id"], label, got)
                        for _, label in both_orders(h, e, forms[:2]):
                            got = alone(matcher, truths, label, changed(v))
                            check("wrong", group, got[1] != "right", doc["id"], label, got)
                    # table labels "row, column", each part in two languages
                    if "," in h and "," in e:
                        (hr, hc), (er, ec) = ([p.strip() for p in n.split(",", 1)] for n in (h, e))
                        for label in (f"{er}, {hc} / {ec}", f"{hr}, {hc} / {ec}", f"{hr} / {er}, {hc} / {ec}", f"{er} / {hr}, {ec} / {hc}",
                                      f"{hr} / {er}, {ec}", f"{hr} ({er}), {hc} ({ec})"):
                            got = alone(matcher, truths, label, v["text"])
                            check("right", "table", got == (v["id"], "right"), doc["id"], label, got)
            # the other details of the page: their wording with this value, and half and half
            first_h, first_e = wordings(v)
            for u in truths:
                if u is v or matcher.same_meaning(u["kind"], u["text"], v["text"], u.get("meaning"), u.get("also", ())) == "right":
                    continue
                uh, ue = wordings(u)
                for name in (*uh, *ue):
                    got = alone(matcher, truths, name, v["text"])
                    check("other", "one language", got[1] != "right", doc["id"], name, got)
                for h in uh[:4]:
                    for e in ue[:4]:
                        for _, label in both_orders(h, e, SEPARATED[:1] + SEPARATED[3:4] + JOINED):
                            got = alone(matcher, truths, label, v["text"])
                            check("other", "two languages", got[1] != "right", doc["id"], label, got)
                for h, e in [(h, e) for h in first_h[:3] for e in ue[:3]] + [(h, e) for h in uh[:3] for e in first_e[:3]]:
                    # only halves that each name their own detail can contradict each other
                    mine, theirs = (h, e) if h in first_h else (e, h)
                    if matches.get((v["id"], mine)) != v["id"] or matches.get((u["id"], theirs)) != u["id"]:
                        continue
                    for group, forms in (("separated", SEPARATED), ("joined", JOINED)):
                        for _, label in both_orders(h, e, forms):
                            for value in (v["text"], u["text"]):
                                got = alone(matcher, truths, label, value)
                                ok = got[1] != "right"
                                # With no mark, "word, Item 1" reads as a row and a column, and a label that only partly
                                # names a detail matches it, in English just the same. Counted on a line of its own.
                                if not ok and group == "joined" and matcher._fits(matcher.label_words(label), truths).get(got[0], 0) < 1:
                                    tried["limit", "joined, partly named"] += 1
                                    continue
                                check("mixed", group, ok, doc["id"], label, got)
        together(matcher, doc, matches, check)
    for key in sorted(tried):
        if key[0] == "limit":
            print(f"limit  {key[1]:<13} {tried[key]:>6} right (not counted as failures)")
        else:
            print(f"{key[0]:<6} {key[1]:<13} {tried[key] - failed[key]:>6} of {tried[key]:<6} pass, {failed[key]} fail")
    by_key: dict = {}
    for row in examples:
        by_key.setdefault(row[:2], []).append(row)
    for rows in by_key.values():
        for row in rows[::max(1, len(rows) // show)][:show] if show else []:
            print("  ", *map(repr, row))
    raise SystemExit(bool(examples))


if __name__ == "__main__":
    main()
