"""Test the GPU code here, without a GPU, a token or Kaggle. Every model answer is a stub, never a result.

    .venv/bin/python gpu/dry_run.py                                  with a tiny batch made on the spot
    .venv/bin/python gpu/dry_run.py evaluation/calls/round1.zip      the same with a real batch, before pushing it
"""
import contextlib
import importlib.util
import io
import json
import subprocess
import sys
import tempfile
import types
import zipfile
from pathlib import Path
from unittest import mock

GPU = Path(__file__).resolve().parent
PIN = "02bef1fe7f87ee19288aacca852a7314567e3d96"
OWNER = "someone"


class Tokens:
    """A tiny stand-in for a tensor of token numbers."""
    device = "cuda:0"
    def __init__(self, row): self.row, self.shape = row, (1, len(row))
    def __getitem__(self, key): return Tokens(self.row[key[1]]) if isinstance(key[1], slice) else self.row[key[1]]


class Inputs(dict):
    def to(self, device): return self


PIECES = {20: "? | ?", 21: "\n", 22: "Total | 5", 23: " \n\n"}


def stubs(version="4.57.6", gpus=2, new=(5, 6, 9)):
    asked = []
    torch = types.ModuleType("torch")
    torch.__version__, torch.version, torch.float16 = "stub", types.SimpleNamespace(cuda="stub"), "float16"
    torch.cuda = types.SimpleNamespace(device_count=lambda: gpus)
    torch.manual_seed = lambda seed: asked.append(("seed", seed))
    torch.inference_mode, torch.bool = contextlib.nullcontext, "bool"
    torch.full = lambda shape, value, **_: [value] * shape[0]

    class Model:
        device, hf_device_map = "cuda:0", {"a": 0, "b": 1}
        generation_config = types.SimpleNamespace(eos_token_id=[9])
        def eval(self): return self
        def generate(self, input_ids, max_new_tokens, stopping_criteria=(), **how):
            asked.append((max_new_tokens, how))
            row = list(input_ids.row)
            for token in list(new)[:max_new_tokens]:  # one token at a time, like the real one
                row.append(token)
                if any(all(stop(Tokens(row), None)) for stop in stopping_criteria):
                    break
            return Tokens(row)

    class Processor:
        tokenizer = types.SimpleNamespace(apply_chat_template=lambda m, **k: m[0]["content"][1]["text"],
                                          decode=lambda tokens: "".join(PIECES.get(t, "x") for t in tokens.row))
        def __call__(self, text, images, return_tensors):
            images[0].load()
            return Inputs(input_ids=Tokens([1, 2, 3]))
        def post_process_image_text_to_text(self, tokens): return [" STUB "]

    tf = types.ModuleType("transformers")
    tf.__version__, tf.StoppingCriteriaList = version, list
    tf.AutoProcessor = types.SimpleNamespace(from_pretrained=lambda *a, **k: Processor())
    tf.AutoModelForImageTextToText = types.SimpleNamespace(from_pretrained=lambda *a, **k: Model())
    others = {name: types.ModuleType(name) for name in ("accelerate", "torchvision")}
    for module in others.values():
        module.__version__ = "stub"
    return {"torch": torch, "transformers": tf, **others}, asked


def make_copy(folder: Path, revision=PIN, drop=None, extra=0):
    model = folder / "input/notebooks/x/patram-model/patram"
    model.mkdir(parents=True)
    (model / "model.safetensors.index.json").write_text('{"weight_map": {"a": "one.safetensors", "b": "two.safetensors"}}')
    for name in ("one.safetensors", "two.safetensors", "config.json", "tokenizer.json"):
        (model / name).write_text("stub")
    size = sum(f.stat().st_size for f in model.iterdir()) + extra
    if drop:
        (model / drop).unlink()
    (model.parent / "patram_copy.json").write_text(json.dumps({"revision": revision, "bytes": size}))


def run_cells(cells, folder: Path, **options):
    """Runs notebook cells with the Kaggle folders moved into a temporary one."""
    modules, asked = stubs(**options)
    pips, scope = [], {}
    (folder / "working").mkdir(exist_ok=True)
    with mock.patch.dict(sys.modules, modules), mock.patch.object(subprocess, "run", lambda *a, **k: pips.append(a[0])), \
            contextlib.redirect_stdout(io.StringIO()):
        for cell in cells:
            for old, new in (("/tmp/", f"{folder}/"), ("/kaggle/", f"{folder}/")):
                cell = cell.replace(old, new)
            exec(compile(cell, "cell", "exec"), scope)
    return scope, asked, pips


def temporary():
    return tempfile.TemporaryDirectory(prefix="kasauti dry run ")  # spaces on purpose, like the project path


def test_probe():
    cells = ["".join(c["source"]) for c in json.loads((GPU / "patram_probe.ipynb").read_text())["cells"] if c["cell_type"] == "code"]
    assert not any(word in cell for cell in cells for word in ("HF_TOKEN", "UserSecretsClient", "snapshot_download"))
    with temporary() as t:
        make_copy(Path(t))
        run_cells(cells, Path(t))
        saved = json.loads((Path(t) / "working/patram_probe_results.json").read_text())
    kinds = [r["test"] for r in saved["results"]]
    assert {k: kinds.count(k) for k in set(kinds)} == {"structured": 5, "box": 4, "point": 4, "closeup": 6, "degraded": 15}
    assert saved["revision"] == PIN and all(r["answer"] == "STUB" for r in saved["results"])


def test_loader_stops_early():
    load = (GPU / "patram_load.py").read_text()
    cases = {"no patram_copy.json": None, "wrong model revision": {"revision": "other"},
             "files are missing": {"drop": "two.safetensors"}, "bytes, expected": {"extra": 1}}
    for words, copy in cases.items():
        with temporary() as t:
            (Path(t) / "input").mkdir()
            if copy is not None:
                make_copy(Path(t), **copy)
            with mock.patch.object(subprocess, "run", side_effect=AssertionError("installed too early")):
                try:
                    exec(compile(load.replace("/kaggle/", f"{t}/").replace("/tmp/patram", f"{t}/local"), "load", "exec"), {})
                except RuntimeError as error:
                    assert words in str(error), error
                else:
                    raise AssertionError(f"did not stop: {words}")
    for words, options in {"GPUs found": {"gpus": 1}, "is loaded, 4.57.6": {"version": "5.20.2"}}.items():
        with temporary() as t:
            make_copy(Path(t))
            try:
                run_cells([load], Path(t), **options)
            except RuntimeError as error:
                assert words in str(error), error
            else:
                raise AssertionError(f"did not stop: {words}")


def test_slow_copy_stops():
    """A copy that would take 700 s or more ends after its first minute, before anything is installed."""
    load = (GPU / "patram_load.py").read_text()
    with temporary() as t:
        make_copy(Path(t))
        clock = iter(range(0, 10**6, 700))
        with mock.patch.object(subprocess, "run", side_effect=AssertionError("installed too early")), \
                mock.patch("time.time", lambda: next(clock)):
            try:
                exec(compile(load.replace("/kaggle/", f"{t}/").replace("/tmp/patram", f"{t}/local"), "load", "exec"), {})
            except RuntimeError as error:
                assert "copying is too slow" in str(error), error
            else:
                raise AssertionError("did not stop")


def test_ask():
    load = (GPU / "patram_load.py").read_text()
    from PIL import Image
    image = Image.new("RGB", (8, 8))
    with temporary() as t:
        make_copy(Path(t))
        scope, asked, _ = run_cells([load], Path(t))
        assert scope["ask"](image, "q", 3)["cut_off"] is False        # ended by itself exactly at the limit
        assert scope["ask"](image, "q", 2)["cut_off"] is True
        with mock.patch.dict(sys.modules, stubs()[0]):
            scope["ask"](image, "q", 9, 0.7, 4)
        assert asked[0] == (3, {"do_sample": False}) and asked[2:] == [("seed", 4), (9, {"do_sample": True, "temperature": 0.7})]


def test_loops_end_early():
    """Twelve identical lines stop the writing. Eleven, or twelve that are not in a row, change nothing."""
    from PIL import Image
    load, image = (GPU / "patram_load.py").read_text(), Image.new("RGB", (8, 8))
    cases = {"loop": ([22, 21] + [20, 21] * 500, True), "loop with empty lines": ([20, 23] * 500, True),
             "eleven": ([20, 21] * 11 + [22, 21] * 3 + [9], False), "broken up": (([20, 21] * 11 + [22, 21]) * 9 + [9], False),
             "different lines": ([20, 21, 22, 21] * 40 + [9], False), "one unfinished": ([20, 21] * 11 + [20] * 30 + [9], False)}
    for name, (new, loops) in cases.items():
        with temporary() as t:
            make_copy(Path(t))
            answer = run_cells([load], Path(t), new=new)[0]["ask"](image, "q", 1100)
        assert answer["cut_off"] is loops, name
        assert (answer["output_tokens"] < 60) if loops else (answer["output_tokens"] == len(new)), (name, answer)


def tiny_batch(folder: Path) -> Path:
    """Six calls on three small pictures, packed by the program that packs the real batches."""
    from PIL import Image
    from evaluation import calls
    from evaluation.recordings import Call
    from evaluation.run_calls import pixel_hash
    from kasauti.readers import READ_PROMPT
    pictures = [Image.new("RGB", (40, 30 + n), "white") for n in range(3)]
    calls.pack([(f"page-{n}", purpose, Call(pixel_hash(p), prompt, tokens, picture=p)) for n, p in enumerate(pictures)
                for purpose, prompt, tokens in (("read", READ_PROMPT, 1100), ("direct", "Is there a mistake?", 1024))],
               folder / "tiny.zip")
    return folder / "tiny.zip"


def test_batch_and_resume(real: Path | None = None):
    """A packed batch: stopped by an error, stopped by time, then finished. No call is asked twice."""
    sys.path.insert(0, str(GPU.parent))
    from evaluation.recordings import Recordings
    from gpu import make_batch
    for dataset in (True,) if real else (False, True):
        with temporary() as t, contextlib.redirect_stdout(io.StringIO()):
            folder, recordings = Path(t), Path(t) / "recordings"
            recordings.mkdir()
            make_copy(folder)
            packed = real or tiny_batch(folder)
            total, asked = len(zipfile.ZipFile(packed).read("calls.jsonl").splitlines()), []

            def run(change=lambda cell: cell):
                path = make_batch.build(packed, 45, folder / "batches", recordings, dataset)
                notebook = json.loads(path.read_text())
                assert bool(notebook["metadata"]["kasauti"]["dataset"]) == dataset
                if dataset:
                    (folder / "input/datasets").mkdir(exist_ok=True)
                    (folder / "input/datasets/batch.bin").write_bytes(
                        (folder / "batches" / f"{notebook['metadata']['kasauti']['dataset']}.bin").read_bytes())
                sys.modules.pop("run_calls", None)
                run_cells([change("".join(c["source"])) for c in notebook["cells"]], folder)
                sys.path.pop(0)
                saved = folder / "working" / f"{path.stem}.jsonl"
                asked.append([json.loads(line)["call"] for line in saved.read_text().splitlines()])
                (recordings / saved.name).write_bytes(saved.read_bytes())

            crash = "ask, n = (lambda real, seen: lambda *a: real(*a) if seen.append(1) or len(seen) < 3 else 1 / 0)(ask, []), 0\n"
            with contextlib.redirect_stderr(io.StringIO()):
                run(lambda cell: crash + cell if "run_batch" in cell else cell)
            assert len(asked[0]) == 2
            run(lambda cell: cell.replace("stop_after=max(1,", "stop_after=min(1e-9,"))
            assert len(asked[1]) == 0
            run()
            assert len(asked[2]) == total - 2 and len(set(sum(asked, []))) == total
            assert len(Recordings.load(recordings)) == total
            try:
                make_batch.build(packed, 45, folder / "batches", recordings)
            except SystemExit as stop:
                assert "Nothing is left" in str(stop)
            else:
                raise AssertionError("asked again")
            assert sorted(p.name for p in recordings.iterdir()) == [f"{packed.stem}_{n}.jsonl" for n in (1, 2, 3)]


def test_kaggle_run():
    """A stub in place of the Kaggle command."""
    spec = importlib.util.spec_from_file_location("kaggle_run", GPU / "kaggle_run.py")
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    world, sent = {}, []

    def fake(command, **_):
        words, out = command[1:], ""
        if words[:2] == ["kernels", "list"]:
            out = f"ref,title\n{OWNER}/patram-model,x\n{OWNER}/patram-probe,x\n{OWNER}/unrelated,x\n"
        elif words[:2] == ["kernels", "status"]:
            assert "unrelated" not in words[2]
            out = f'has status "KernelWorkerStatus.{world["states"].get(words[2].split("/")[1], "COMPLETE")}"'
        elif words[:2] == ["kernels", "files"]:
            out = "name,size\npatram_copy.json,90\n" if world["ready"] else "name,size\n"
        elif words[0] == "quota":
            out = f"resource,used,remaining,total\nGPU,1h,{world['hours']}h,30h\n"
        elif words[:2] == ["kernels", "push"]:
            sent.append((words, json.loads((Path(words[3]) / "kernel-metadata.json").read_text())))
            out = "Kernel version 1 successfully pushed."
        elif words[:2] == ["kernels", "pull"]:
            path = Path(words[4]) / "kernel-metadata.json"
            path.write_text(json.dumps(json.loads(path.read_text()) | {"is_private": world["private"]}))
        elif words[:2] == ["datasets", "create"]:
            assert "--public" not in words and "-u" not in words
            assert sorted(p.name for p in Path(words[3]).iterdir()) == ["batch.bin", "dataset-metadata.json"]
            world["uploaded"] = True
        elif words[:2] == ["datasets", "status"]:
            out = "ready" if world.get("uploaded") else "404"
        elif words[:2] == ["datasets", "metadata"]:
            (Path(words[4]) / "dataset-metadata.json").write_text(json.dumps(world["dataset"]))
        elif words[:2] == ["kernels", "output"]:
            assert words[-2:] == ["--file-pattern", r"^a\.json$"]
            (Path(words[4]) / "a.json").write_text("{}")
        return types.SimpleNamespace(returncode=0, stdout=out, stderr="")

    def attempt(action, **changes):
        world.update({"states": {}, "ready": True, "hours": 28, "private": True, "dataset": {"isPrivate": True}} | changes)
        with mock.patch.object(subprocess, "run", fake), contextlib.redirect_stdout(io.StringIO()):
            try:
                action()
            except SystemExit as stop:
                return str(stop)

    def push(name="patram-probe"): return lambda: tool.push(GPU / "patram_probe.ipynb", name)
    for state in ("QUEUED", "RUNNING", "CANCEL_REQUESTED", "ODD"):
        assert state in attempt(push(), states={"patram-probe": state})
    assert "no patram_copy.json" in attempt(push(), ready=False)
    assert "GPU hours" in attempt(push(), hours=6.5)
    assert "made by hand" in attempt(push("patram-kaggle")) and "made by hand" in attempt(push("unrelated"))
    def second(name): return lambda: tool.push(GPU / "patram_probe.ipynb", name, alongside="patram-probe")
    assert "its own name" in attempt(second("patram-probe"))
    assert "is ODD" in attempt(second("patram-two"), states={"patram-probe": "ODD"})
    assert "is RUNNING" in attempt(second("patram-two"), states={"patram-model": "RUNNING"})
    assert "GPU hours" in attempt(second("patram-two"), hours=7.5, states={"patram-probe": "RUNNING"})
    assert not sent
    assert attempt(second("patram-two"), states={"patram-probe": "RUNNING"}) is None and sent.pop()
    assert attempt(push()) is None
    words, settings = sent[0]
    assert words[4:] == ["--accelerator", "NvidiaTeslaT4", "-t", "2700"]
    assert settings["is_private"] is True and settings["enable_internet"] is True and settings["kernel_sources"] == [f"{OWNER}/patram-model"]
    assert "not private" in attempt(push(), private=False)
    with temporary() as t:
        batch, notebook = Path(t) / "kasauti-batch-x-12345678.bin", Path(t) / "x.ipynb"
        batch.write_text("stub")
        notebook.write_text(json.dumps({"metadata": {"kasauti": {"minutes": 90, "dataset": batch.stem}}}))
        assert "not uploaded" in attempt(lambda: tool.push(notebook, "patram-x"))
        for unclear in ({}, {"isPrivate": False}, {"info": {}}):
            assert "does not confirm" in attempt(lambda: tool.upload(batch), dataset=unclear)
            assert "not confirmed private" in attempt(lambda: tool.push(notebook, "patram-x"), dataset=unclear)
        assert attempt(lambda: tool.upload(batch)) is None
        assert "longer run" in attempt(lambda: tool.push(notebook, "patram-x", 45))
        assert attempt(lambda: tool.push(notebook, "patram-x")) is None
        assert sent[-1][0][-1] == "5400" and sent[-1][1]["dataset_sources"] == [f"{OWNER}/{batch.stem}"]
        assert "only a .bin" in attempt(lambda: tool.upload(GPU / "make_batch.py"))
    with temporary() as t:
        def fetch(name="patram-probe", file="a.json"): return lambda: tool.fetch(name, file, Path(t))
        assert "has not ended" in attempt(fetch(), states={"patram-probe": "RUNNING"})
        assert "never the model" in attempt(fetch("patram-model")) and "never the model" in attempt(fetch(file="x.safetensors"))
        assert attempt(fetch()) is None and (Path(t) / "a.json").exists()
        assert "never overwritten" in attempt(fetch())


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok", name)
    for path in sys.argv[1:]:
        test_batch_and_resume(Path(path).resolve())
        print("ok", path)
