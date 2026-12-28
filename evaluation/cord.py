"""The public CORD receipts (public_benchmark/README.md) in the form that the rest of the evaluation uses.

Only the lines below the articles are scored: subtotal, discount, tax, service, other charges, total, cash, card, change.
There is no typed file and no planted mistake, so nothing here says anything about finding problems.

The rule for numbers, from the 20 development receipts: a dot or comma followed by exactly three digits separates
thousands, so 60.000 and 60,000 are both sixty thousand. Followed by one or two digits it is a decimal point, so 2.00 is two.
A discount counts as right with or without its minus sign or brackets. If a receipt prints an amount twice under two
names, each of them is a value of its own.
"""
import hashlib
import json
import re
from pathlib import Path

from evaluation import ocr_words
from evaluation.methods import Item
from evaluation.run_calls import pixel_hash
from kasauti.models import Document

ROOT = Path(__file__).resolve().parent.parent / "public_benchmark" / "cord_v2"
FROZEN = Path(__file__).resolve().parent / "data" / "CORD_FROZEN.json"
SPLITS = {"cord_dev": "dev", "cord_final": "final"}
SCORED = {  # category of the labels: what it is called here
    "sub_total.subtotal_price": "Subtotal", "sub_total.discount_price": "Discount", "sub_total.tax_price": "Tax",
    "sub_total.service_price": "Service", "sub_total.othersvc_price": "Other service", "sub_total.etc": "Other charges",
    "total.total_price": "Total", "total.total_etc": "Other payment", "total.cashprice": "Cash", "total.creditcardprice": "Card",
    "total.emoneyprice": "E-money", "total.changeprice": "Change"}


def _files(split: str) -> list[Path]:
    name = SPLITS[split]
    return [ROOT / f"{name}_truth.json", *sorted((ROOT / name).glob("*.png"))]


def digest(split: str) -> str:
    """One hash for the labels and every picture of a split."""
    whole = hashlib.sha256()
    for path in _files(split):
        whole.update(path.name.encode() + b"\0" + hashlib.sha256(path.read_bytes()).digest())
    return whole.hexdigest()


def changed(split: str) -> bool:
    return json.loads(FROZEN.read_text(encoding="utf-8")).get(split) != digest(split) if FROZEN.exists() else True


def _box(words: list[dict], size) -> list[float]:
    xs, ys = ([w["quad"][f"{axis}{n}"] for w in words for n in range(1, 5)] for axis in "xy")
    def part(value, side): return min(max(value / side, 0), 1)
    return [part(min(xs), size[0]), part(min(ys), size[1]), part(max(xs), size[0]), part(max(ys), size[1])]


def _text(words: list[dict]) -> str:
    return " ".join(w["text"] for w in words)


def truth_of(entry: dict) -> dict:
    values, others, rows, articles = [], [], [], {}
    names = {(line["group_id"], line["sub_group_id"]): _text(line["words"]) for line in entry["valid_line"] if line["category"] == "menu.nm"}
    for number, line in enumerate(entry["valid_line"]):
        printed = [w for w in line["words"] if not w["is_key"]]
        label = _text([w for w in line["words"] if w["is_key"]])
        if not any(c.isdigit() for c in _text(printed)):
            continue
        text = _text(printed)
        cell = {"id": f"v{number}", "text": text, "kind": "number", "box": _box(printed, entry["size"])}
        if what := SCORED.get(line["category"]):
            plain = re.sub(r"[()\s-]", "", text)
            values.append(cell | {"label": label or what, "printed_label": bool(label), "names": [], "what": what,
                                   "also": [plain, f"-{plain}"] if what == "Discount" else [plain]})
            rows.append([label or what, [cell["id"]]])
        elif line["category"] in ("menu.cnt", "menu.unitprice", "menu.price", "menu.sub_cnt", "menu.sub_price"):
            others.append(cell | {"label": label, "names": []})
            place = line["group_id"], line["sub_group_id"]
            articles.setdefault(place, []).append(cell["id"])
    labels = {" ".join(re.findall(r"\w+", v["label"].casefold())) for v in values}
    for v in values:  # the plain English name also fits, unless the receipt uses it for something else
        if v["what"].casefold() not in labels and sum(o["what"] == v["what"] for o in values) == 1:
            v["names"] = [v["what"]]
    rows = [[names.get(place) or names.get((place[0], 0)) or "Article", ids] for place, ids in articles.items()] + rows
    return {"id": entry["file"].removesuffix(".png"), "file": entry["file"], "type": "receipt", "values": values, "others": others,
            "rows": rows, "problems": [], "links": [], "page_text": [_text(line["words"]) for line in entry["valid_line"]],
            "condition": {"name": "real photo"}, "handwriting": "none", "only_listed": True}


def load(split: str) -> list[tuple[dict, Item]]:
    read_by_ocr, found = ocr_words.load(split), []
    for entry in json.loads(_files(split)[0].read_text(encoding="utf-8")):
        data = (ROOT / SPLITS[split] / entry["file"]).read_bytes()
        if hashlib.sha256(data).hexdigest() != entry["sha256"]:
            raise ValueError(f"{entry['file']} is not the picture its labels were written for.")
        document = Document.from_bytes(entry["file"].removesuffix(".png"), data)
        found.append((truth_of(entry), Item(document, None, ocr=read_by_ocr.get(pixel_hash(document.image)))))
    return found


def freeze() -> None:
    FROZEN.write_text(json.dumps({split: digest(split) for split in SPLITS}, indent=1) + "\n", encoding="utf-8")
