"""The public receipts: numbers, links between amounts, labels, and the two splits. Only development receipts are looked at here."""
import json
import re

import pytest
from PIL import Image

from conftest import png
from evaluation import calls, cord, dataset, ocr_words, run, simulate
from evaluation.matcher import as_number, pair_up, same_meaning
from evaluation.methods import Outcome, _value
from evaluation.recordings import Recordings
from evaluation.scoring import score_document, summarise
from kasauti import tools
from kasauti.lines import parse_lines
from kasauti.links import find_links
from kasauti.models import MAX_SIDE, Document, Field


@pytest.fixture(scope="module")
def dev():
    return {truth["id"]: (truth, item) for truth, item in dataset.load("cord_dev")}


@pytest.mark.parametrize("text, number", [
    ("60.000", 60000), ("60,000", 60000), ("Rp. 111,000", 111000), ("IDR 1.250.000", 1250000), ("-60.000", -60000), ("2.00", 2),
    ("28.5", 28.5), ("0.500", 0.5), ("91000", 91000), ("1234.567", 1234.567), ("60.00.000", None), ("60.0000.000", None)])
def test_a_dot_before_three_digits_separates_thousands(text, number):
    for found in (tools.parse_number(text), as_number(text)):
        assert (None if found is None else float(found)) == number


def sums(text):
    reading = parse_lines(text)
    fields = {f.key: Field(**f.__dict__ | {"box": (0.5, n / 40, 0.6, n / 40 + 0.01)}) for n, f in enumerate(reading.fields)}
    return {tuple(fields[k].value for k in r.keys): tools.check_relation(r, fields).result
            for r in find_links(reading.type, reading.fields) if r.type == "sum"}


@pytest.mark.parametrize("text, link", [
    ("Nasi | 30.000\nTeh | 6.000\nSubtotal | 36.000\nPB1 | 3.600\nTotal | 39.600", ("36.000", "3.600", "39.600")),
    ("Nasi | 30.000\nTeh | 6.000\nSubtotal | 36.000\nPB1 | 3.600\nTotal | 39.600", ("30.000", "6.000", "36.000")),
    ("Total | 14.000\nTunai | 50.000\nKembalian | 36.000", ("14.000", "36.000", "50.000")),
    ("SUB TOTAL | 194,000\nDISCOUNT | 19,400\nTOTAL | 174,600\nCASH | 200,000", ("194,000", "19,400", "174,600")),
    ("Subtotal | 100\nService | 10\nTax | 11\nTotal | 121", ("100", "10", "11", "121")),
])
def test_amounts_that_belong_together(text, link):
    assert sums(text)[link] == "agrees"


@pytest.mark.parametrize("text", [
    "Subtotal | 60.000\nTOTAL DISC $ | -60.000\nTAX | 5.455\nTOTAL | 60.000\nCash | 60.000",  # receipt_000: the tax is inside the price
    "Tea | 20.000\nRice | 40.000\nTax | 5.455\nTotal | 60.000",                              # the same without a payment line
    "Total | 30.000\nTunai | 50.000\nKembalian | 10.000", "Tea | 2 | 9.000\nTea | 1 | 4.000\nTotal | 14.000\nCash | 14.000"])
def test_a_receipt_that_does_not_add_up_is_never_called_wrong(text):
    reading = parse_lines(text)
    fields = {f.key: f for f in reading.fields}
    assert all(tools.check_relation(r, fields).result != "disagrees" for r in find_links(reading.type, reading.fields))


def test_a_wrong_total_on_an_ordinary_bill_is_still_a_problem():
    assert sums("Tea | 200\nRice | 400\nSub-total | 600\nGST | 30\nNet payable | 680")[("600", "30", "680")] == "disagrees"


def test_an_article_in_brackets_is_not_json():
    assert parse_lines("[LG] BLACK SAKURA | 59,091\nTotal | 59,091").fields[0].label == "[LG] BLACK SAKURA"
    for bad in ('{"a": 1}', '[{"a": 1}]', "[]", '```json\n["a"]\n```', "[[1]]"):
        assert parse_lines(bad) is None


def test_every_scored_value_is_matched_by_the_words_the_receipt_uses(dev):
    count = 0
    for truth, _ in dev.values():
        fields = [f for f in parse_lines(simulate.lines(truth)).fields if f.value]
        pairs = pair_up([_value(f, "accept") for f in fields], truth["values"], truth["page_text"])
        assert {v["id"] for v in truth["values"]} == {p.truth for p in pairs if p.result == "right"}, truth["id"]
        count += len(truth["values"])
    assert count == 80 and len(dev) == 20


def test_what_was_not_returned_is_counted_apart_from_what_is_wrong(dev):
    truth, _ = dev["receipt_004"]
    values = [{"key": k, "label": label, "value": value, "quote": None, "status": "accept"} for k, label, value in (
        ("a", "SUB_TOTAL", "194.000"), ("b", "DISCOUNT", "-19,400"), ("c", "TOTAL", "174,000"), ("d", "ICE BLACKCOFFE", "82,000"))]
    score = score_document(truth, Outcome(values))
    assert (score.right, score.wrong, score.unlisted, score.accepted) == (2, 1, 1, 3) and score.missed == ["CASH", "CHANGE"]
    found = summarise([score], intervals=False)
    assert (found["printed_values_missed"]["count"], found["values_read_wrong"], found["accepted_not_judged"]) == (2, 1, 1)
    assert same_meaning("number", "(0)", "0", None, ["0"]) == "right"


def test_changed_receipts_are_noticed(tmp_path, monkeypatch, capsys):
    assert not cord.changed("cord_dev") and not cord.changed("cord_final")
    monkeypatch.setattr(cord, "FROZEN", tmp_path / "none.json")
    assert cord.changed("cord_dev") and run.main(["--split", "cord_dev"]) == 2
    assert "not the frozen ones" in capsys.readouterr().out
    (tmp_path / "dev").mkdir()
    (tmp_path / "dev" / "a.png").write_bytes(png())
    (tmp_path / "dev_truth.json").write_text(json.dumps([{"file": "a.png", "sha256": "0", "size": [50, 50], "valid_line": []}]))
    monkeypatch.setattr(cord, "ROOT", tmp_path)
    with pytest.raises(dataset.DataError, match="not the picture"):
        dataset.load("cord_dev")


def test_the_ocr_words_are_saved_for_both_splits(dev):
    assert ocr_words.missing("cord_dev", dev.values()) is None
    assert len(ocr_words.load("cord_final")) == 80


def test_only_huge_pictures_are_made_smaller(dev):
    assert max(max(item.document.image.size) for _, item in dev.values()) == MAX_SIDE
    assert Document.from_bytes("a", png((1000, 3000))).image.size == (683, 2048)
    same = Image.new("RGB", (1512, 40), "white")
    assert Document.from_bytes("a", png((1512, 40))).image.tobytes() == same.tobytes()  # the largest page of the other splits


def test_no_numbers_for_receipts_without_replies(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(calls, "RECORDINGS", tmp_path)
    assert run.main(["--split", "cord_dev"]) == 2
    text = capsys.readouterr().out
    assert "read: 20 calls" in text and not re.search(r"\d%", text)


def test_only_the_batch_asked_for_is_loaded(tmp_path, monkeypatch, capsys):
    loaded, load = [], dataset.load
    monkeypatch.setattr(dataset, "load", lambda split: loaded.append(split) or load(split))
    monkeypatch.setattr(calls, "RECORDINGS", tmp_path)
    monkeypatch.setattr(calls, "HERE", tmp_path)
    monkeypatch.setattr(calls, "pack", lambda missing, path: None)
    monkeypatch.setattr(calls, "forecast", lambda documents: pytest.fail("planned more than was asked for"))
    assert calls.main(["--batch", "cord_dev"]) == 0 and loaded == ["cord_dev"]
    assert "cord_dev: 20 read calls missing, about" in capsys.readouterr().out


def test_receipts_need_three_rounds_and_no_direct_question(dev):
    documents = [dev["receipt_004"], dev["receipt_016"]]
    purposes, recordings, rounds = calls.BATCHES["cord_dev"][2], Recordings(), []
    while missing := calls.needed(documents, recordings, purposes):
        rounds.append({p for _, p, _ in missing})
        simulate.answer(documents, recordings, missing)
    assert rounds[0] == {"read"} and len(rounds) <= 3 and "direct" not in set().union(*rounds)
