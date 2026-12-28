"""Start a private Patram run on Kaggle and fetch its small result files.

    .venv/bin/python gpu/kaggle_run.py check                                      would a run be allowed now?
    .venv/bin/python gpu/kaggle_run.py push gpu/patram_probe.ipynb patram-probe   start one run (uses GPU hours)
    .venv/bin/python gpu/kaggle_run.py fetch patram-probe patram_probe_results.json gpu

    .venv/bin/python gpu/kaggle_run.py upload gpu/batches/NAME.bin                a large batch, as a PRIVATE dataset

The time limit and dataset come from the notebook (make_batch.py writes them); otherwise the limit is 45 minutes.
It never opens a session, never shows a login, and never downloads the 16 GB model.
"""
import argparse
import csv
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

KAGGLE = Path(__file__).resolve().parent.parent / ".venv-gpu/bin/kaggle"
MODEL = "patram-model"
OURS = re.compile(r"(patram|kasauti)[a-z0-9-]*")
KEEP_HOURS = 6  # left for the final demo and fixes
FINISHED = ("COMPLETE", "ERROR", "CANCEL_ACKNOWLEDGED")
LARGEST = 50_000_000


def kaggle(*words, allow_failure=False) -> str:
    """Arguments go as a list, so spaces in the project path are safe."""
    asks_only = words[0] == "quota" or words[1] in ("list", "status", "files", "metadata", "pull", "output")
    for wait in (45, 60, 90, 120, 180, *[240] * 12, None) if asks_only else (None,):  # an upload or a push is never repeated
        done = subprocess.run([str(KAGGLE), *map(str, words)], capture_output=True, text=True, timeout=600)
        if wait is None or not (done.returncode and "429" in done.stdout + done.stderr):
            break
        print(f"Kaggle asks us to wait (429). Asking again in {wait} s.", flush=True)
        time.sleep(wait)
    if done.returncode and not allow_failure:
        sys.exit(f"STOP: kaggle {words[0]} {words[1] if len(words) > 1 else ''} failed: {(done.stderr or done.stdout).strip()[:500]}")
    return done.stdout + done.stderr


def table(text: str) -> list[dict]:
    lines = text.splitlines()
    start = next((i for i, line in enumerate(lines) if line.startswith(("ref,", "resource,", "name,"))), len(lines))
    return list(csv.DictReader(io.StringIO("\n".join(lines[start:]))))


def our_notebooks() -> list[str]:
    refs = [row["ref"] for row in table(kaggle("kernels", "list", "--mine", "--page-size", 100, "-v"))]
    return [ref for ref in refs if OURS.fullmatch(ref.split("/")[1])]


def state(ref: str) -> str:
    text = kaggle("kernels", "status", ref, allow_failure=True)
    if found := re.search(r"KernelWorkerStatus\.(\w+)", text):
        return found[1]
    return "NEVER RUN" if "404" in text else "UNKNOWN"


def hours_left() -> float:
    gpu = next((row for row in table(kaggle("quota", "-v")) if row["resource"] == "GPU"), None)
    if not gpu:
        sys.exit("STOP: the GPU quota could not be read.")
    print(f"GPU quota: {gpu['used']} used, {gpu['remaining']} left")
    return float(gpu["remaining"].rstrip("h"))


def check(minutes: int, alongside: str | None = None) -> str:
    """Stops unless a run is allowed. Returns the model notebook to attach. alongside names one run that may still be going."""
    refs, problems = our_notebooks(), []
    for ref in refs:
        now = state(ref)
        print(f"{ref.split('/')[1]}: {now}")
        if alongside and ref.split("/")[1] == alongside and now in ("QUEUED", "RUNNING"):
            minutes += 60  # what that run may still use
        elif now not in (*FINISHED, "NEVER RUN"):
            problems.append(f"{ref.split('/')[1]} is {now}")
    model = next((ref for ref in refs if ref.endswith("/" + MODEL)), None)
    if not model or not any(row["name"].endswith("patram_copy.json") for row in
                            table(kaggle("kernels", "files", model, "--page-size", 200, "-v"))):
        problems.append(f"the output of {MODEL} has no patram_copy.json yet")
    if hours_left() - minutes / 60 < KEEP_HOURS:
        problems.append(f"less than {KEEP_HOURS} GPU hours would be left")
    if problems:
        sys.exit("STOP: " + "; ".join(problems))
    print("A run is allowed.")
    return model


def is_private(dataset: str) -> bool:
    """True only when Kaggle itself says so."""
    with tempfile.TemporaryDirectory() as folder:
        kaggle("datasets", "metadata", dataset, "-p", folder, allow_failure=True)
        path = Path(folder) / "dataset-metadata.json"
        info = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    if isinstance(info, str):  # some versions of the tool save JSON inside JSON
        info = json.loads(info)
    return info.get("isPrivate", info.get("info", {}).get("isPrivate")) is True


def ready(dataset: str) -> bool:
    return kaggle("datasets", "status", dataset, allow_failure=True).strip().lower().startswith("ready")


def owner() -> str:
    refs = our_notebooks()
    return refs[0].split("/")[0] if refs else sys.exit("STOP: no notebook of ours was found on Kaggle.")


def upload(batch: Path) -> None:
    """Only the batch file is sent. make_batch.py names it after its content, so it is never replaced."""
    if not re.fullmatch(r"kasauti-batch-[a-z0-9-]+", batch.stem) or batch.suffix != ".bin":
        sys.exit("STOP: only a .bin file made by make_batch.py can be uploaded.")
    if len(batch.stem) > 50:
        sys.exit("STOP: Kaggle allows 50 characters in a dataset name.")
    dataset = f"{owner()}/{batch.stem}"
    with tempfile.TemporaryDirectory() as folder:
        shutil.copy(batch, Path(folder) / "batch.bin")
        (Path(folder) / "dataset-metadata.json").write_text(json.dumps(
            {"id": dataset, "title": batch.stem, "licenses": [{"name": "other"}]}))
        print(kaggle("datasets", "create", "-p", folder).strip())  # private unless --public is given
    for _ in range(20):
        if ready(dataset):
            break
        time.sleep(15)
    if not is_private(dataset):
        sys.exit(f"STOP: Kaggle does not confirm that {batch.stem} is private. Open it on Kaggle and check now.")
    print("Uploaded, and Kaggle confirms it is private.")


def push(notebook: Path, name: str, minutes: int | None = None, alongside: str | None = None) -> None:
    if name == alongside:
        sys.exit("STOP: a second run needs its own name.")
    if not OURS.fullmatch(name) or name in (MODEL, "patram-kaggle"):
        sys.exit("STOP: use a new name starting with patram- or kasauti-. patram-model and patram-kaggle were made by hand and must not be touched.")
    wanted = json.loads(notebook.read_text(encoding="utf-8"))["metadata"].get("kasauti", {})
    minutes = minutes or wanted.get("minutes", 45)
    if minutes < wanted.get("minutes", 0):
        sys.exit("STOP: the notebook was built for a longer run. Build it again with fewer minutes.")
    model = check(minutes, alongside)
    ref = f"{model.split('/')[0]}/{name}"
    datasets = [f"{model.split('/')[0]}/{wanted['dataset']}"] if wanted.get("dataset") else []
    if datasets and not (ready(datasets[0]) and is_private(datasets[0])):
        sys.exit("STOP: the batch dataset is not uploaded, not ready or not confirmed private.")
    with tempfile.TemporaryDirectory() as folder:
        shutil.copy(notebook, Path(folder) / "notebook.ipynb")
        (Path(folder) / "kernel-metadata.json").write_text(json.dumps({
            "id": ref, "title": name, "code_file": "notebook.ipynb", "language": "python", "kernel_type": "notebook",
            "is_private": True, "enable_gpu": True, "enable_internet": True, "kernel_sources": [model],
            "dataset_sources": datasets, "competition_sources": [], "model_sources": []}))
        answer = kaggle("kernels", "push", "-p", folder, "--accelerator", "NvidiaTeslaT4", "-t", minutes * 60)
        print(answer.strip())
        if "successfully pushed" not in answer or "not valid" in answer:
            sys.exit("STOP: Kaggle did not accept everything. Check the run on Kaggle.")
        kaggle("kernels", "pull", "-m", "-p", folder, ref)
        saved = json.loads((Path(folder) / "kernel-metadata.json").read_text())
    if saved.get("is_private") is not True or model not in saved.get("kernel_sources", []) \
            or not set(datasets) <= set(saved.get("dataset_sources", [])):
        sys.exit("STOP: the pushed notebook is not private, or the model or dataset is not attached. Fix it on Kaggle now.")
    print(f"Private and queued, at most {minutes} minutes. Do not push again until it has ended.")


def fetch(name: str, file: str, target: Path) -> None:
    if name == MODEL or not re.fullmatch(r"[\w.-]+\.(json|jsonl)", file):
        sys.exit("STOP: only one .json or .jsonl result file can be fetched, and never the model.")
    ref = next((r for r in our_notebooks() if r.endswith("/" + name)), None) or sys.exit(f"STOP: no notebook {name}")
    now = state(ref)
    print(f"{name}: {now}")
    if now not in FINISHED:
        sys.exit("STOP: the run has not ended.")
    target.mkdir(parents=True, exist_ok=True)
    if (target / file).exists():
        sys.exit(f"STOP: {target / file} already exists. Raw results are never overwritten.")
    with tempfile.TemporaryDirectory() as folder:
        kaggle("kernels", "output", ref, "-p", folder, "--page-size", 200, "--file-pattern", f"^{re.escape(file)}$")
        log = Path(folder) / f"{name}.log"
        if log.exists():
            shutil.copy(log, target / f"{Path(file).stem}.log")
        got = Path(folder) / file
        if not got.exists():
            sys.exit(f"STOP: the run saved no {file}. Read the log in {target}.")
        if got.stat().st_size > LARGEST:
            sys.exit("STOP: the file is too large to be a result file.")
        shutil.copy(got, target / file)
    print("Saved", target / file)
    hours_left()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    todo = parser.add_subparsers(dest="todo", required=True)
    todo.add_parser("check").add_argument("--minutes", type=int, default=45)
    p = todo.add_parser("push")
    p.add_argument("notebook", type=Path)
    p.add_argument("name")
    p.add_argument("--minutes", type=int)
    p.add_argument("--alongside", help="the one run that may still be going")
    todo.add_parser("upload").add_argument("batch", type=Path)
    f = todo.add_parser("fetch")
    f.add_argument("name")
    f.add_argument("file")
    f.add_argument("folder", type=Path)
    a = parser.parse_args()
    if a.todo == "check":
        check(a.minutes)
    elif a.todo == "push":
        push(a.notebook, a.name, a.minutes, a.alongside)
    elif a.todo == "upload":
        upload(a.batch)
    else:
        fetch(a.name, a.file, a.folder)
