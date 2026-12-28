"""SIMULATED replies for testing the evaluation itself. They are invented from the truth and are not Patram.

Nothing from here may ever be reported as a result. Every record carries revision "SIMULATED".
"""
import json
import random
import re

from evaluation.calls import MEASURED_SECONDS, ORDER, needed
from evaluation.recordings import SIMULATED, Call, Recordings
from kasauti.readers import READ_PROMPT, SPELL_PROMPT
from kasauti.tools import words

MISREADS = {"clean": 0.01, "mild_blur": 0.04, "low_resolution": 0.09, "tilt": 0.03, "photocopy": 0.04, "shadow": 0.04}


def _misread(rng, value: dict) -> str:
    """One digit or letter changed."""
    text = value["text"]
    places = [i for i, c in enumerate(text) if c.isdigit()] or [i for i, c in enumerate(text) if c.isalpha() and i]
    i = rng.choice(places)
    new = rng.choice([d for d in ("0123456789" if text[i].isdigit() else "aeionrs") if d != text[i]])
    return text[:i] + new + text[i + 1:]


def _boxes(truth: dict) -> list:
    """The handwriting pages have no known positions, so each value gets its own invented strip of the page."""
    count = len(truth["values"])
    return [v.get("box") or [0.1, i / count, 0.9, (i + 1) / count] for i, v in enumerate(truth["values"])]


def _printed_at(truth: dict, area) -> dict:
    """The printed value that a close-up of this area shows. The area may come from the OCR tool."""
    def shared(box):
        sides = [min(area[i + 2], box[i + 2]) - max(area[i], box[i]) for i in (0, 1)]
        return max(sides[0], 0) * max(sides[1], 0) / ((box[2] - box[0]) * (box[3] - box[1]))
    values = zip(truth["values"] + truth.get("others", []), _boxes(truth) + [v["box"] for v in truth.get("others", [])])
    return max(values, key=lambda x: shared(x[1]))[0]


def _paragraphs(page_text: list[str]) -> list[str]:
    """Patram writes a sentence that runs over several printed lines as one."""
    found = []
    for line in page_text:
        if found and len(found[-1]) > 45 and found[-1][-1] not in ".:," and not line.endswith(":"):
            found[-1] += " " + line
        else:
            found.append(line)
    return found


def _tables(truth: dict) -> dict[str, list[tuple[str, str]]]:
    """Row name: [(column, id of the value)], for cells that share a row."""
    found: dict[str, list[tuple[str, str]]] = {}
    for v in (v for v in truth["values"] if v["kind"] == "number"):
        name, _, column = v["label"].partition(", ")
        if total := re.fullmatch(r"(.+) \((.+)\)", v["label"]) if found else None:
            name, column = total[1], total[2]
        if column or name in found:
            found.setdefault(name, []).append((column, v["id"]))
    return {name: cells for name, cells in found.items() if len(cells) > 1}


def lines(truth: dict, shown: dict[str, str] | None = None) -> str:
    """The page in the form Patram uses (gpu/patram_probe2_results.json). shown: what it reads for each value."""
    shown = shown or {v["id"]: v["text"] for v in truth["values"]}
    if "rows" in truth:  # a public receipt
        shown = {v["id"]: v["text"] for v in truth["others"]} | shown
        return "\n".join(" | ".join([name, *(shown[i] for i in ids)]) for name, ids in truth["rows"])
    tables, paragraphs, out = _tables(truth), _paragraphs(truth["page_text"]), []
    cells = {i for row in tables.values() for _, i in row}
    left = [v for v in truth["values"] if v["id"] not in cells]
    cell_texts, printed_table = {v["text"] for v in truth["values"] if v["id"] in cells}, False

    def table():
        rows, columns = list(tables.items()), [column for column, _ in next(iter(tables.values()))]
        if "Question" in paragraphs:  # it lies on its side
            yield " | ".join(["Question", *(name for name, _ in rows)])
            for n, column in enumerate(columns):
                yield " | ".join([column.capitalize(), *(shown[row[n][1]] for _, row in rows)])
        else:
            numbered = any("Question " + column in p for p in paragraphs for column in columns)  # rows named 1, 2, 3
            yield " | ".join(["Question" if numbered else "Item", *columns])
            for name, row in rows:
                yield " | ".join([name.removeprefix("Question ") if numbered else name, *(shown[i] for _, i in row)])

    for n, text in enumerate(paragraphs):
        v = next((v for v in left if v["text"] == text), None)
        named = next((v for v in left if text == f"{v['label']} {v['text']}"), None)
        if named:
            left.remove(named)
            out.append(f"{named['label']} | {shown[named['id']]}")
        elif (text in cell_texts or tables and text.startswith("Question Maximum")) and not printed_table:
            printed_table = True
            out += table()
        elif v:
            left.remove(v)
            before = paragraphs[n - 1] if n else ""
            if v["id"].startswith("signed_by") or v["id"].endswith("_signature"):
                out.append(f"{shown[v['id']]} | {v['label'].removeprefix('Signed, ')}")
            elif v["kind"] == "number":
                out.append(f"{v['label']} | {shown[v['id']]}")
            elif before.endswith(":") or before.casefold() in {x.casefold() for x in (v["label"], *v["names"])}:
                out.append(f"{before} | {shown[v['id']]}")
            else:
                out.append(shown[v["id"]])
        elif len(text.split()) > 6 or text.startswith("Dear") or text.endswith(","):
            for i, v in enumerate(list(left)):
                if v["text"] in text:
                    text = text.replace(v["text"], f"\0{i}\0", 1)
                    left.remove(v)
                    shown = shown | {f"\0{i}\0": shown[v["id"]]}
            out.append(re.sub(r"\0\d+\0", lambda m: shown[m[0]], text))
    return "\n".join(out)


def _reading(truth: dict, sample: int) -> str:
    base = random.Random(f"{truth['id']}:reading")
    again = random.Random(f"{truth['id']}:reading:{sample}")
    if base.random() < 0.02:
        return "Sorry"  # an unusable reply
    rate, shown = MISREADS.get(truth["condition"]["name"], 0.1), {}
    for v in truth["values"]:
        wrong, text = base.random() < rate, _misread(base, v)
        if sample:
            wrong = again.random() < (0.6 if wrong else rate)
        shown[v["id"]] = text if wrong else v["text"]
    return lines(truth, shown)


def _point(truth: dict, label: str, rng) -> str:
    """The middle of the value with this label. Now and then Patram points to another one, or to nothing."""
    from evaluation.matcher import alike, label_words
    fit, place = max((max(alike(label_words(label), label_words(n)) for n in (v["label"], *v["names"])), i) for i, v in enumerate(truth["values"]))
    if not fit or rng.random() < 0.05:
        return "?"
    box = _boxes(truth)[place if rng.random() < 0.95 else rng.randrange(len(truth["values"]))]
    x, y = (round(1000 * (box[i] + box[i + 2]) / 2) for i in (0, 1))
    return f'<points coords="1 1 {x} {y}">{label}</points>'


def close_up(truth: dict, box, spelled: bool, rng) -> str:
    value = _printed_at(truth, box)
    text = value["text"] if rng.random() < 0.96 else _misread(rng, value)
    return " ".join("".join(words(text))) if spelled else json.dumps({"value": text}, ensure_ascii=False)


def _direct(truth: dict) -> str:
    rng = random.Random(f"{truth['id']}:direct")
    says = rng.random() < (0.6 if truth["problems"] else 0.3)
    texts = {v["id"]: v["text"] for v in truth["values"]}
    involved = truth["problems"][0]["values"] if truth["problems"] and rng.random() < 0.8 else [rng.choice(list(texts))]
    return json.dumps({"checks": "", "problem": says, "values": [texts[i] for i in involved] if says else []}, ensure_ascii=False)


def _record(call: Call, reply: str, seconds: float | None = None) -> dict:
    tokens = len(reply) // 3 + 1
    return {"image": call.image, "prompt": call.prompt, "max_new_tokens": call.max_new_tokens, "sample": call.sample,
            "temperature": call.temperature, "reply": reply, "cut_off": False, "seconds": seconds or round(2 + tokens / 12, 2),
            "input_tokens": 2040, "output_tokens": tokens, "revision": SIMULATED, "versions": {"simulated": True}}


def recordings_for(documents) -> Recordings:
    return rounds(documents)[0]


def answer(documents, recordings: Recordings, missing) -> None:
    """Adds an invented reply for every missing call."""
    truths = {truth["id"]: truth for truth, _ in documents}
    for document, purpose, call in missing:
        truth = truths[document]
        if call.prompt == READ_PROMPT:
            reply = _reading(truth, call.sample)
        elif purpose == "direct":
            reply = _direct(truth)
        elif purpose == "point":
            reply = _point(truth, call.label, random.Random(call.id))
        else:
            reply = close_up(truth, call.box, call.prompt == SPELL_PROMPT, random.Random(call.id))
        recordings.add(_record(call, reply, MEASURED_SECONDS.get(purpose)))


def rounds(documents, purposes=ORDER) -> tuple[Recordings, list[tuple[str, str]]]:
    """Answers every call the evaluation asks for, round by round, as the GPU would.
    Also returns (document, purpose) of every call."""
    recordings, asked = Recordings(), []
    for _ in range(6):
        missing = needed(documents, recordings, purposes)
        if not missing:
            return recordings, asked
        asked += [(document, purpose) for document, purpose, _ in missing]
        answer(documents, recordings, missing)
    raise RuntimeError("the list of needed calls never became empty")
