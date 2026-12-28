"""Read the results of the live test: the same text as recorded, and what the app said about each unfamiliar page.

    .venv/bin/python gpu/check_live_test.py gpu/live_test_results.json
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RECORDED = {r["call"]: r for f in (ROOT / "evaluation/recordings").glob("*.jsonl") if not f.name.startswith("final")
            for r in map(json.loads, f.open(encoding="utf-8")) if "call" in r}


def findings(result: dict) -> None:
    print("   counts:", result["counts"], "| seconds", result["seconds"])
    for f in result["findings"]:
        print(f"   {f['status']:<8}{f.get('outcome', ''):<11}{f['label']} | {f['answer']} | {f['reason']}")


def main(path: str) -> None:
    saved = json.loads(Path(path).read_text(encoding="utf-8"))
    print(saved["about"], saved.get("health"), "errors:", saved["errors"], sep="\n")
    for r in saved["same_text_as_recorded"]:
        old, choice = RECORDED[r["call"]], (r["answer"].get("choices") or [{}])[0]
        new = (choice.get("message", {}).get("content"), choice.get("finish_reason") == "length")
        print(f"{r['kind']:<22}", "SAME" if new == (old["reply"], old["cut_off"]) else f"DIFFERENT\n--- now\n{new}\n--- recorded\n{old['reply']}")
    for name, found in saved["single"].items():
        print(f"\n== {name}: status {found['status']}, {found['seconds']} s, {found['patram_calls']} Patram calls")
        findings(found["answer"]) if found["status"] == 200 else print("  ", found["answer"])
    if (found := saved["set"]):
        print(f"\n== SET {found['files']}: status {found['status']}, {found['seconds']} s, {found['patram_calls']} Patram calls")
        print(json.dumps({k: v for k, v in found["answer"].items() if k != "documents"}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main(sys.argv[1])
