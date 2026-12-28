"""Run every cell of the live test notebook here: the real package, the real app in a fresh environment, the real serve.py with an
invented Patram in place of the model. Nothing in the output is a result.

    .venv/bin/python gpu/dry_run_live.py
"""
import json
import sys
import tempfile
from pathlib import Path

GPU = Path(__file__).resolve().parent
INVENTED = '''
import sys
sys.path.insert(0, {package!r})
import serve
def ask(picture, prompt, limit):
    if prompt.startswith("Spell"): return "M e e n a l T a d v i", False
    if prompt.startswith("Point"): return '<points coords="1 1 500 500">x</points>', False
    if "close-up" in prompt: return '{{"value": "175"}}', False
    return "INVENTED PAGE\\nName | Meenal Tadvi\\nDate of birth | 21-03-1994\\nUnits used | 175\\nTotal | 1,351.90", False
serve.HTTPServer(("127.0.0.1", 8311), serve.handler(ask)).serve_forever()
'''


def main() -> None:
    notebook = json.loads((GPU / "batches/live_test.ipynb").read_text())
    cells = ["".join(c["source"]) for c in notebook["cells"]]
    slug = notebook["metadata"]["kasauti"]["dataset"]
    # A folder on the main disk: the environment of the app needs a few hundred MB.
    with tempfile.TemporaryDirectory(prefix="live dry run ", dir=GPU / "batches") as t:
        folder = Path(t)
        (folder / "input").mkdir()
        (folder / "working").mkdir()
        (folder / "input/batch.bin").write_bytes((GPU / f"batches/{slug}.bin").read_bytes())
        (folder / "invented.py").write_text(INVENTED.format(package=str(folder / "batch")))
        scope = {}
        for number, cell in enumerate(cells, 1):
            compile(cell, f"cell {number}", "exec")
            if number == 3:  # the copy of the 16 GB model and the GPU check are tested in dry_run.py
                scope |= {"MODEL_DIR": "model", "REVISION": "INVENTED", "VERSIONS": {}}
                continue
            cell = cell.replace("/tmp/", f"{folder}/").replace("/kaggle/", f"{folder}/")
            if number == 4:
                cell = cell.replace(f"[sys.executable, '{folder}/batch/serve.py', '--model', MODEL_DIR, '--port', str(live_test.SERVE)]", f"[sys.executable, {str(folder / 'invented.py')!r}]")
                assert "invented.py" in cell
            exec(compile(cell, f"cell {number}", "exec"), scope)
        saved = json.loads((folder / "working/live_test_results.json").read_text())
    print(json.dumps({k: saved[k] for k in ("about", "health", "errors")}, ensure_ascii=False))
    for name, found in {**saved["single"], "SET": saved["set"]}.items():
        print(name, found["status"], found["seconds"], "s", found["patram_calls"], "calls", list(found["answer"]))
    print({r["status"] for r in saved["raw_replies"]}, len(saved["raw_replies"]), "raw replies kept;", [(r["kind"], r["status"]) for r in saved["same_text_as_recorded"]])
    print("app log:", saved["logs"].get("app", "")[-600:])
    assert not saved["errors"] and len(saved["single"]) == 6 and len(saved["same_text_as_recorded"]) == 5
    assert saved["health"]["reader"]["mode"] == "live" and all(f["status"] == 200 for f in [*saved["single"].values(), saved["set"]])
    print("DRY RUN PASSED")


if __name__ == "__main__":
    main()
