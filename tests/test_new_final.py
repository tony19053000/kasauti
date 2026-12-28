"""The new final test must give its saved result again, and must refuse to call anything else its result."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

FOLDER = Path(__file__).resolve().parents[1] / "evaluation" / "new_final"
sys.path.insert(0, str(FOLDER))
import reproduce  # noqa: E402


def test_the_saved_result_comes_out_again():
    done = subprocess.run([sys.executable, "-B", str(FOLDER / "reproduce.py"), "--plan"], capture_output=True, text=True)
    assert done.returncode == 0, done.stdout + done.stderr
    assert done.stdout.startswith("THE RESULT OF KASAUTI")
    for words in ("25 of 2,037", "0 of 25", "0 of 1,052", "read right 405, misread 13", "after the verdict", "partly by hand", "Without it, Kasauti accepted 1 of the 25 misread values, among 1,045", "No reply was missing", "1,016 of 1,715", "22 of 67", "6 of 46", "9 of 72", "4 of 16"):
        assert words in done.stdout
    assert "96 of" not in done.stdout and "1,918" not in done.stdout  # rightly read values are in that number
    assert done.stdout.endswith((FOLDER / "result" / "comparison.txt").read_text())


def test_an_engine_that_was_not_locked_gives_no_result(tmp_path, monkeypatch, capsys):
    assert reproduce.changed_files() == []
    frozen = json.loads((FOLDER / "FROZEN.json").read_text())
    frozen["files"]["kasauti/rules.py"] = "0" * 64
    del frozen["files"]["kasauti/tables.py"]  # as if this file had been added later
    (tmp_path / "FROZEN.json").write_text(json.dumps(frozen))
    moved = reproduce.changed_files(frozen=tmp_path / "FROZEN.json")
    assert moved == ["kasauti/rules.py", "kasauti/tables.py"]
    monkeypatch.setattr(reproduce, "changed_files", lambda: moved)
    monkeypatch.setattr(reproduce, "run_again", lambda: pytest.fail("nothing may be worked out"))
    assert reproduce.main([]) == 2
    text = capsys.readouterr().out
    assert text.startswith("NO RESULT") and "kasauti/rules.py" in text and "THE RESULT" not in text


def test_one_other_number_on_one_page_gives_no_result(monkeypatch, capsys):
    rows = reproduce.saved_pages("v2")
    rows[3] = rows[3] | {"accepted": rows[3]["accepted"] + 1}
    monkeypatch.setattr(reproduce, "run_again", lambda: {"v2": rows})
    assert reproduce.main([]) == 2
    text = capsys.readouterr().out
    assert rows[3]["id"] in text and "THE RESULT" not in text


def test_an_audit_that_does_not_fit_the_replies_gives_no_result(monkeypatch, capsys, tmp_path):
    from audit import count
    saved = json.loads(count.DECISIONS.read_text(encoding="utf-8"))
    saved["decisions"] = [d for d in saved["decisions"] if d["page"] != "new-060"]
    (tmp_path / "decisions.json").write_text(json.dumps(saved))
    monkeypatch.setattr(reproduce, "comparison", lambda v1, v2: (FOLDER / "result" / "comparison.txt").read_text(encoding="utf-8"))
    monkeypatch.setattr(count, "DECISIONS", tmp_path / "decisions.json")
    assert reproduce.main([]) == 2
    text = capsys.readouterr().out
    assert text.startswith("NO RESULT") and "new-060" in text and "THE RESULT" not in text
