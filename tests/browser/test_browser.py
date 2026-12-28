"""Runs check.mjs against a real server and headless Chrome. No GPU is needed: Patram's answers are recorded or prepared.

The parts are independent and run at the same time, at most four Chrome windows at once. One part alone:
    .venv/bin/python -m pytest tests/browser -k answers
"""
import os
import re
import shutil
import socket
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
MOST_WINDOWS = 4
PLAIN, RECORDED, PREPARED = ["evaluation.saved_app:create", "--factory"], ["apps:recorded", "--factory"], ["apps:prepared", "--factory"]
OWN_SERVER = ["apps:recorded", "--factory", "--backlog", "2047"]  # the same app once more: its large pages would hold up the text reader for the other parts
ANSWERS_SERVER = ["apps:recorded", "--factory", "--backlog", "2046"]  # and once more: this part reads a large page of the final test
# The longest first, so that they end at about the same time
PARTS = {"wide": RECORDED, "middle": RECORDED, "narrow": RECORDED, "checks": RECORDED, "trial": RECORDED, "problems": RECORDED, "answers": ANSWERS_SERVER, "prepared": PREPARED, "prepared_sets": PREPARED, "sets": RECORDED,
         "pdf": OWN_SERVER, "start": PLAIN, "results": RECORDED, "intro": RECORDED}


def _node_version() -> int:
    if not shutil.which("node"):
        return 0
    found = re.match(r"v(\d+)", subprocess.run(["node", "--version"], capture_output=True, text=True).stdout)
    return int(found[1]) if found else 0


def _start(app: list[str]) -> tuple[subprocess.Popen, str]:
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        address = f"http://127.0.0.1:{free.getsockname()[1]}"
    private = {"PATRAM_URL", "PATRAM_MODEL", "PATRAM_KEY", "KASAUTI_PASS_MARK"}
    server = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", *app, "--app-dir", str(HERE), "--port", address.rsplit(":", 1)[1]], cwd=ROOT,
        env={k: v for k, v in os.environ.items() if k not in private} | {"PYTHONPATH": str(ROOT)},
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(300):
        try:
            httpx.get(address + "/api/health")
            break
        except httpx.TransportError:
            time.sleep(0.1)
    return server, address


def _check(part: str, address: str, work: Path) -> subprocess.CompletedProcess:
    return subprocess.run(["node", str(HERE / "check.mjs"), address + "/", str(work), str(ROOT / "test_documents" / "3_marks_clear.png"), part],
                          capture_output=True, text=True, timeout=600)


@pytest.fixture(scope="module")
def results(request, tmp_path_factory):
    """Starts every chosen part at once. Each test then waits for its own."""
    chosen = [i.callspec.params["part"] for i in request.session.items if i.module is request.module]
    servers = {app: _start(list(app)) for app in {tuple(PARTS[part]) for part in chosen}}
    with ThreadPoolExecutor(MOST_WINDOWS) as pool:
        yield {part: pool.submit(_check, part, servers[tuple(PARTS[part])][1], tmp_path_factory.mktemp(part)) for part in PARTS if part in chosen}
    for server, _ in servers.values():
        server.terminate()
        server.wait()


@pytest.mark.skipif(not shutil.which("google-chrome"), reason="google-chrome is not installed")
@pytest.mark.skipif(_node_version() < 22, reason="node 22 or newer is not installed")
@pytest.mark.parametrize("part", PARTS)
def test_page_in_a_real_browser(results, part):
    done = results[part].result()
    print(done.stdout)
    assert done.returncode == 0 and "ok   " in done.stdout, "\n".join(
        [line for line in done.stdout.splitlines() if line.startswith("FAIL")] + [done.stderr])
