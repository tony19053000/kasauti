""".venv/bin/python -m pytest tools/test_make_results_json.py"""
import json
import shutil

import make_results_json as tool
import pytest


@pytest.fixture
def files(tmp_path, monkeypatch):
    """The real files, copied so that a test can change one."""
    for folder in ("result", "audit"):
        shutil.copytree(tool.NEW / folder, tmp_path / "new" / folder)
    for split in ("final", "handwriting"):
        (tmp_path / "new" / "data" / split).mkdir(parents=True)
        shutil.copyfile(tool.NEW / "data" / split / "truth.json", tmp_path / "new" / "data" / split / "truth.json")
    shutil.copyfile(tool.RECEIPTS, tmp_path / "cord_final.json")
    build = tool.build
    monkeypatch.setattr(tool, "ROOT", tmp_path)
    monkeypatch.setattr(tool, "OUTPUT", tmp_path / "web.json")
    monkeypatch.setattr(tool, "build", lambda: build(tmp_path / "new", tmp_path / "cord_final.json"))

    def change(name, edit):
        path = tmp_path / name
        data = json.loads(path.read_text())
        edit(data)
        path.write_text(json.dumps(data))
    return change


def test_the_page_shows_the_numbers_of_the_saved_result(files):
    assert tool.main() == 0
    written = json.loads(tool.OUTPUT.read_text())
    assert written == json.loads((tool.NEW.parents[1] / "web" / "results.json").read_text()), "run tools/make_results_json.py again"
    test, receipts = written["test"], written["receipts"]

    def pair(part):
        return part["count"], part["of"]
    groups = test["groups"]
    assert [pair(groups["all"][k]) for k in ("accepted", "named", "false_alarms", "wrong_totals_accepted")] == [(1016, 1715), (22, 67), (9, 72), (4, 16)]
    assert pair(groups["new_layouts"]["named"]) == (6, 46) and pair(groups["known_layouts"]["named"]) == (16, 21)
    assert [(m["misread"], m["of"]) for g in ("all", "printed", "handwriting") for m in groups[g]["misread"].values()] == [(25, 2037), (0, 1052), (10, 1052), (0, 545), (15, 985), (0, 507)]
    without = test["without_typed_file"]
    assert {g: (s["misread"], s["of"]) for g, s in without["sets"].items()} == {"all": (1, 1045), "printed": (0, 545), "handwritten_sheets": (1, 500)}
    assert without["pages_with_a_file"] == {"all": 72, "printed": 12, "handwritten_sheets": 60} and without["replies_missing"] == 0
    assert len(test["misreadings"]) == 25 and len(test["wrong_totals"]) == 4
    assert receipts["practice"] is True and [pair(receipts[k]) for k in ("accepted", "not_the_answer", "false_alarms")] == [(120, 292), (6, 125), (2, 80)]


def drop(name):
    return lambda data: data.pop(name)


@pytest.mark.parametrize("name, edit", [
    ("cord_final.json", lambda d: d.update(simulated=True)),
    ("cord_final.json", lambda d: d.update(simulated=None)),
    ("cord_final.json", lambda d: d.update(mock=True)),
    ("cord_final.json", lambda d: d.update(split="dev")),
    ("cord_final.json", lambda d: d.update(changed_since_frozen=["engine"])),
    ("cord_final.json", lambda d: d["hashes"].update(engine="0" * 64)),             # another version, such as version 1
    ("cord_final.json", drop("methods")),
    ("new/result/v2_pages.json", lambda d: d.pop()),                               # a page is missing
    ("new/result/v2_pages.json", lambda d: d[0].update(accepted=d[0]["accepted"] + 9)),
    ("new/audit/result.json", lambda d: d["misreadings"].pop()),
    ("new/audit/result.json", lambda d: d["misreadings"][0].update(kasauti="accept")),
    ("new/audit/result.json", lambda d: d["misreadings"][0].update(read="another value")),
    ("new/audit/result.json", lambda d: d["sets"]["all"]["patram_alone"].update(misread=96)),
    ("new/audit/result.json", lambda d: d["written_by_hand"]["kasauti"].update(of=420)),
    ("new/audit/result.json", lambda d: d["without_typed_file"]["sets"]["all"].update(misread=0)),     # the one that is accepted without a typed file
    ("new/audit/result.json", drop("without_typed_file")),
    ("new/audit/decisions.json", lambda d: d["decisions"].clear()),
    ("new/result/after_the_verdict.json", lambda d: d["handwritten_numbers"].pop()),
])
def test_nothing_is_written_from_files_that_are_wrong_or_do_not_fit(files, name, edit):
    files(name, edit)
    assert tool.main() == 2 and not tool.OUTPUT.exists()


def test_nothing_is_written_without_the_result(files, tmp_path):
    (tmp_path / "new" / "result" / "v2_pages.json").unlink()
    assert tool.main() == 2 and not tool.OUTPUT.exists()
