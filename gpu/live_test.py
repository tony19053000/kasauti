"""The whole app with live Patram, inside one private notebook. make_live_test.py packs it; dry_run_live.py tries it without a GPU.

Everything talks over 127.0.0.1: app -> a small recorder -> gpu/serve.py -> Patram. The recorder changes nothing. It only keeps
every raw reply, because the app itself does not show them.
"""
import base64
import hashlib
import json
import os
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

APP, SERVE, RECORDER = 8310, 8311, 8312
SET = ("1_electricity_bill.png", "5_library_card.jpg", "6_join_letter.png")


def set_up_app(app: Path) -> None:
    """With the project's own setup.sh, in an environment of its own, so that Kaggle's torch and numpy stay as they are."""
    subprocess.run(["bash", "-c", ". ./setup.sh"], cwd=app, check=True)
    subprocess.run([".venv/bin/python", "-c", "import bundle.app, sys; print('The app is ready on Python', sys.version.split()[0])"], cwd=app, check=True)


def call(url: str, data: bytes | None = None, kind="application/json", timeout=600.0) -> tuple[int, dict]:
    request = urllib.request.Request(url, data, {"Content-Type": kind} if data is not None else {})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as reply:
            return reply.status, json.loads(reply.read())
    except urllib.error.HTTPError as error:
        body = error.read()
        try:
            return error.code, json.loads(body)
        except ValueError:
            return error.code, {"not json": body.decode(errors="replace")[:500]}


def upload(field: str, files: list[Path]) -> tuple[bytes, str]:
    """An ordinary form with files, as a browser sends it."""
    mark, body = uuid.uuid4().hex, b""
    for path in files:
        kind = "image/png" if path.suffix == ".png" else "image/jpeg"
        body += (f'--{mark}\r\nContent-Disposition: form-data; name="{field}"; filename="{path.name}"\r\nContent-Type: {kind}\r\n\r\n').encode()
        body += path.read_bytes() + b"\r\n"
    return body + f"--{mark}--\r\n".encode(), f"multipart/form-data; boundary={mark}"


def start(command: list[str], url: str, log: Path, seconds: float, **options) -> subprocess.Popen:
    """Starts a server and waits until it answers."""
    process = subprocess.Popen(command, stdout=log.open("w"), stderr=subprocess.STDOUT, **options)
    began = time.time()
    while time.time() - began < seconds:
        if process.poll() is not None:
            break
        try:
            if call(url, timeout=5)[0] == 200:
                print(f"{url} answers after {time.time() - began:.0f} s", flush=True)
                return process
        except OSError:
            time.sleep(1)
    process.kill()
    raise RuntimeError(f"{url} did not start:\n{log.read_text()[-3000:]}")


def recorder(raw: list[dict]) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            data, began = self.rfile.read(int(self.headers["Content-Length"])), time.time()
            status, answer = call(f"http://127.0.0.1:{SERVE}{self.path}", data)
            asked = json.loads(data)
            parts = {p["type"]: p for p in asked["messages"][0]["content"]}
            picture = base64.b64decode(parts["image_url"]["image_url"]["url"].partition(",")[2])
            raw.append({"prompt": parts["text"]["text"], "max_tokens": asked["max_tokens"], "picture_sha256": hashlib.sha256(picture).hexdigest(),
                        "status": status, "answer": answer, "seconds": round(time.time() - began, 2)})
            body = json.dumps(answer, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", RECORDER), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def run(package: Path, serve_command: list[str], output: Path, stop_at: float, about: dict) -> dict:
    """Saves after every step. An error in one step is noted and the next one still runs."""
    raw: list[dict] = []
    result = {"about": about, "same_text_as_recorded": [], "single": {}, "set": {}, "raw_replies": raw, "errors": []}
    logs, processes, server = output.parent, [], None

    def save():
        result["logs"] = {n: (logs / f"{n}.log").read_text()[-4000:] for n in ("serve", "app") if (logs / f"{n}.log").exists()}
        output.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")

    def step(name: str, action):
        left = stop_at - time.time()
        if left < 30:
            result["errors"].append(f"{name}: not started, no time left")
        else:
            try:
                began = time.time()
                action(left)
                print(f"{name}: {time.time() - began:.1f} s", flush=True)
            except Exception as error:
                result["errors"].append(f"{name}: {type(error).__name__}: {error}")
                print(name, "FAILED:", error, flush=True)
        save()

    def recorded(n: int, asked: dict):
        def action(left):
            picture = base64.b64encode((package / "dev" / asked["file"]).read_bytes()).decode()
            body = {"model": "patram", "temperature": 0, "max_tokens": asked["max_new_tokens"], "messages": [{"role": "user", "content": [
                {"type": "image_url", "image_url": {"url": "data:image/png;base64," + picture}}, {"type": "text", "text": asked["prompt"]}]}]}
            status, answer = call(f"http://127.0.0.1:{SERVE}/v1/chat/completions", json.dumps(body).encode(), timeout=left)
            result["same_text_as_recorded"].append({"call": asked["call"], "kind": asked["kind"], "status": status, "answer": answer})
        step(f"recorded call {n} ({asked['kind']})", action)

    def app(name: str, path: str, field: str, files: list[Path], keep):
        def action(left):
            began, before = time.time(), len(raw)
            status, answer = call(f"http://127.0.0.1:{APP}{path}", *upload(field, files), timeout=left)
            keep({"status": status, "seconds": round(time.time() - began, 1), "patram_calls": len(raw) - before, "answer": answer})
        step(name, action)

    try:
        processes.append(start(serve_command, f"http://127.0.0.1:{SERVE}/v1/models", logs / "serve.log", min(900, stop_at - time.time())))
        server = recorder(raw)
        env = os.environ | {"PATRAM_URL": f"http://127.0.0.1:{RECORDER}/v1", "PATRAM_MODEL": "patram", "PORT": str(APP)}
        processes.append(start(["bash", "run.sh"],
                               f"http://127.0.0.1:{APP}/api/health", logs / "app.log", 120, cwd=package / "app", env=env))
        result["health"] = call(f"http://127.0.0.1:{APP}/api/health")[1]
        for n, asked in enumerate(json.loads((package / "dev/calls.json").read_text(encoding="utf-8")), 1):
            recorded(n, asked)
        pages = sorted(p for p in (package / "pages").iterdir())
        for page in pages:
            app(page.name, "/api/investigate", "file", [page], lambda found, name=page.name: result["single"].update({name: found}))
        app("set", "/api/bundle", "files", [package / "pages" / name for name in SET], lambda found: result["set"].update({"files": SET} | found))
    except Exception as error:
        result["errors"].append(f"start: {type(error).__name__}: {error}")
        print("FAILED:", error, flush=True)
    finally:
        for process in processes:
            process.terminate()
        for process in processes:
            process.wait(20)
        if server:
            server.shutdown()
            server.server_close()
        save()
    print("LIVE TEST ENDED,", len(result["single"]), "pages,", len(raw), "Patram calls,", len(result["errors"]), "errors", flush=True)
    return result
